from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.workspace import get_db
from app.core.auth import Principal, issue_token, require_principal
from app.core.passwords import hash_password, password_problems, verify_password
from app.core.roles import ASSIGNABLE_ROLES, CUSTOMER, workspace_for_role
from app.persistence.models import Customer, User
from app.policy.rest_actions import enforce_policy
from app.security.audit import record_audit
from app.security.validation import is_valid_email

router = APIRouter(prefix="/api/v1", tags=["accounts"])
MAX_FAILED = 5
LOCK_MINUTES = 10


class RegisterRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)
    full_name: str = Field(default="", max_length=160)


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


def user_payload(user: User) -> dict[str, object]:
    return {
        "user_id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "workspace": workspace_for_role(user.role),
        "organization_id": user.organization_id,
    }


def _session(user: User, request: Request) -> dict[str, object]:
    principal = Principal(user.id, user.organization_id, user.role, workspace_for_role(user.role))
    token = issue_token(principal, request.app.state.settings, allow_account_tokens=True)
    return {"access_token": token, "token_type": "bearer", "user": user_payload(user)}


@router.post("/auth/register", status_code=201)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if not is_valid_email(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    problems = password_problems(body.password)
    if problems:
        raise HTTPException(status_code=422, detail="Password needs " + ", ".join(problems) + ".")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    # Every sign-up is a customer. Role changes are admin-only.
    user = User(
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=CUSTOMER,
    )
    db.add(user)
    db.flush()
    customer = db.scalar(select(Customer).where(Customer.email == email))
    if customer is None:
        customer = Customer(email=email, full_name=user.full_name or email.split("@")[0])
        db.add(customer)
    if customer.user_id is None:
        customer.user_id = user.id
    db.commit()
    return _session(user, request)


@router.post("/auth/login")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    generic = HTTPException(status_code=401, detail="Incorrect email or password.")
    if user is None:
        raise generic
    now = datetime.now(UTC)
    locked = user.locked_until
    if locked is not None:
        if locked.tzinfo is None:
            locked = locked.replace(tzinfo=UTC)
        if locked > now:
            raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
    if not user.is_active or not verify_password(body.password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
        db.commit()
        raise generic
    user.failed_logins = 0
    user.locked_until = None
    db.commit()
    return _session(user, request)


@router.get("/account")
def account(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    user = db.get(User, principal.user_id)
    if user is None:
        return {
            "user_id": principal.user_id,
            "role": principal.role,
            "workspace": principal.workspace,
            "email": "",
            "full_name": "",
            "organization_id": principal.organization_id,
        }
    return user_payload(user)


def require_admin(principal: Principal = Depends(require_principal)) -> Principal:
    if principal.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return principal


class RoleChange(BaseModel):
    role: str


@router.get("/admin/users")
def list_users(
    q: str | None = Query(default=None, max_length=80),
    role: str | None = Query(default=None, max_length=20),
    is_active: bool | None = None,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    everyone = db.scalars(
        select(User).where(User.organization_id == admin.organization_id).order_by(User.created_at)
    ).all()
    summary = {"total": len(everyone), "inactive": sum(1 for u in everyone if not u.is_active)}
    summary["by_role"] = {}
    for u in everyone:
        summary["by_role"][u.role] = summary["by_role"].get(u.role, 0) + 1
    users = everyone
    if q:
        needle = q.lower()
        users = [u for u in users if needle in u.email.lower() or needle in u.full_name.lower()]
    if role:
        users = [u for u in users if u.role == role]
    if is_active is not None:
        users = [u for u in users if bool(u.is_active) == is_active]
    return {
        "summary": summary,
        "items": [
            user_payload(u)
            | {
                "is_active": bool(u.is_active),
                "created_at": u.created_at.isoformat() if u.created_at else None,
                "locked": bool(
                    u.locked_until and u.locked_until.replace(tzinfo=UTC) > datetime.now(UTC)
                ),
            }
            for u in users
        ],
    }


def org_user(db: Session, user_id: str, admin: Principal) -> User:
    """The target account, only when it belongs to the admin's own organization."""
    user = db.get(User, user_id)
    if user is None or user.organization_id != admin.organization_id:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


@router.post(
    "/admin/users/{user_id}/role", dependencies=[Depends(enforce_policy("user_role_change"))]
)
def change_role(
    user_id: str,
    body: RoleChange,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if body.role not in ASSIGNABLE_ROLES:
        raise HTTPException(status_code=422, detail="Unknown role.")
    user = org_user(db, user_id, admin)
    if user.id == admin.user_id and body.role != "admin":
        raise HTTPException(status_code=409, detail="Admins cannot demote themselves.")
    previous = user.role
    user.role = body.role
    record_audit(
        db,
        admin,
        action="user.role_changed",
        resource_type="user",
        resource_id=user.id,
        outcome="success",
        details={"from": previous, "to": body.role},
    )
    db.commit()
    return user_payload(user)


class StatusChange(BaseModel):
    is_active: bool


@router.post(
    "/admin/users/{user_id}/status",
    dependencies=[
        Depends(
            enforce_policy(
                lambda p: "user_reactivate" if p["body"].get("is_active") else "user_deactivate"
            )
        )
    ],
)
def set_user_status(
    user_id: str,
    body: StatusChange,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = org_user(db, user_id, admin)
    if user.id == admin.user_id:
        raise HTTPException(status_code=409, detail="Admins cannot change their own status.")
    if bool(user.is_active) == body.is_active:
        return user_payload(user) | {"is_active": bool(user.is_active), "changed": False}
    user.is_active = 1 if body.is_active else 0
    if body.is_active:
        # Reactivation also clears any login lockout.
        user.failed_logins = 0
        user.locked_until = None
    record_audit(
        db,
        admin,
        action="user.reactivated" if body.is_active else "user.deactivated",
        resource_type="user",
        resource_id=user.id,
        outcome="success",
        details={"email": user.email},
    )
    db.commit()
    return user_payload(user) | {"is_active": bool(user.is_active), "changed": True}


# Admin routers owned next to accounts. They use /admin/... prefixes and rely on this
# router's /api/v1 prefix; import at the bottom so their import of require_admin (and
# routes/knowledge.py's) resolves after the definitions above.
from app.api.routes import admin_audit, admin_knowledge, admin_usage  # noqa: E402

router.include_router(admin_audit.router)
router.include_router(admin_knowledge.router)
router.include_router(admin_usage.router)
