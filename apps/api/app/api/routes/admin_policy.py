from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.routes.accounts import require_admin
from app.core.auth import Principal
from app.core.roles import ASSIGNABLE_ROLES, STAFF_ROLES
from app.policy import engine, settings_store
from app.policy.defaults import ACTIONS
from app.policy.models import PolicyRule
from app.policy.rest_actions import enforce_policy
from app.security.audit import record_audit

router = APIRouter(prefix="/api/v1/admin/policy", tags=["admin-policy"])
CURRENCIES = {"", "EGP", "USD", "units", "pct"}
STAFF = sorted(STAFF_ROLES - {"internal_member"})


def get_db(request: Request):
    yield from request.app.state.database.sessions()


class RuleIn(BaseModel):
    action: str
    roles: list[str] = Field(default_factory=lambda: ["*"])
    currency: str = ""
    threshold: float = 0.0
    mode: str
    approver_roles: list[str] = Field(default_factory=list)
    allow_self_approval: bool = False
    enabled: bool = True
    description: str = Field(default="", max_length=300)


class PolicyBody(BaseModel):
    rules: list[RuleIn]
    settings: dict[str, float] | None = None


def rule_out(row: PolicyRule) -> dict:
    return {
        "id": row.id,
        "action": row.action,
        "roles": engine.split(row.roles),
        "currency": row.currency,
        "threshold": row.threshold,
        "mode": row.mode,
        "approver_roles": engine.split(row.approver_roles),
        "allow_self_approval": row.allow_self_approval,
        "enabled": row.enabled,
        "description": row.description,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def snapshot(db: Session, org: str) -> dict:
    engine.ensure_defaults(db, org)
    rows = db.scalars(
        select(PolicyRule)
        .where(PolicyRule.organization_id == org)
        .order_by(PolicyRule.action, PolicyRule.currency, PolicyRule.threshold)
    ).all()
    return {
        "rules": [rule_out(r) for r in rows],
        "settings": {"egp_per_usd": settings_store.egp_per_usd(db, org)},
    }


def validate(body: PolicyBody) -> None:
    known_roles = {"*", *ASSIGNABLE_ROLES, "external_customer"}
    for r in body.rules:
        if r.action not in ACTIONS:
            raise HTTPException(status_code=422, detail=f"Unknown action: {r.action}")
        if r.mode not in engine.MODES:
            raise HTTPException(status_code=422, detail=f"Unknown mode: {r.mode}")
        if r.currency not in CURRENCIES:
            raise HTTPException(status_code=422, detail=f"Unknown currency or unit: {r.currency}")
        if r.threshold < 0:
            raise HTTPException(status_code=422, detail="threshold cannot be negative.")
        if not r.roles or any(role not in known_roles for role in r.roles):
            raise HTTPException(status_code=422, detail="roles must be known roles or '*'.")
        if any(role not in STAFF for role in r.approver_roles):
            raise HTTPException(status_code=422, detail="approver_roles must be staff roles.")
        if r.mode in ("staff_approval", "confirm_staff") and not r.approver_roles:
            raise HTTPException(status_code=422, detail=f"{r.mode} needs approver_roles.")
    rate = (body.settings or {}).get("egp_per_usd")
    if body.settings is not None and (set(body.settings) - {"egp_per_usd"} or (rate or 0) <= 0):
        raise HTTPException(status_code=422, detail="settings: egp_per_usd must be above zero.")


def apply_policy(db: Session, admin: Principal, body: PolicyBody) -> dict:
    validate(body)
    org = admin.organization_id
    before = snapshot(db, org)
    db.execute(delete(PolicyRule).where(PolicyRule.organization_id == org))
    for r in body.rules:
        db.add(
            PolicyRule(
                organization_id=org,
                action=r.action,
                roles=",".join(r.roles),
                currency=r.currency,
                threshold=r.threshold,
                mode=r.mode,
                approver_roles=",".join(r.approver_roles),
                allow_self_approval=r.allow_self_approval,
                enabled=r.enabled,
                description=r.description,
                updated_by=admin.user_id,
            )
        )
    if body.settings and "egp_per_usd" in body.settings:
        settings_store.set_setting(db, org, "egp_per_usd", body.settings["egp_per_usd"])
    db.flush()
    after = snapshot(db, org)

    def key(item):
        return {k: v for k, v in item.items() if k not in ("id", "updated_at", "updated_by")}

    record_audit(
        db,
        admin,
        action="policy.updated",
        resource_type="policy",
        resource_id=org,
        outcome="success",
        details={
            "rules_before": [key(x) for x in before["rules"]],
            "rules_after": [key(x) for x in after["rules"]],
            "settings_before": before["settings"],
            "settings_after": after["settings"],
        },
    )
    db.commit()
    return after


@router.get("")
def get_policy(admin: Principal = Depends(require_admin), db: Session = Depends(get_db)):
    data = snapshot(db, admin.organization_id)
    db.commit()
    return data | {
        "actions": [
            {"action": name, "risk": spec.risk, "description": spec.description}
            for name, spec in ACTIONS.items()
        ],
        "modes": list(engine.MODES),
    }


@router.put("", dependencies=[Depends(enforce_policy("policy_edit"))])
def put_policy(
    body: PolicyBody, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
):
    return apply_policy(db, admin, body)
