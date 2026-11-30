"""In-app notifications for approvals. Derived from the approvals table, read state per user."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin_settings.models import NotificationRead
from app.api.routes.approvals import list_approvals
from app.core.auth import Principal, require_principal

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])
OPEN = ("pending", "confirmed")
DONE = ("approved", "declined", "failed", "expired", "invalid", "cancelled")


def get_db(request: Request):
    yield from request.app.state.database.sessions()


def build(db: Session, principal: Principal) -> list[dict]:
    items = []
    for a in list_approvals(principal, db)["items"]:
        status = a["status"]
        if status in OPEN and a.get("can_act"):
            kind = "approval_needed"
        elif a["mine"] and status in OPEN:
            kind = "approval_waiting"
        elif a["mine"] and status in DONE:
            kind = "approval_update"
        else:
            continue
        items.append(
            {
                "key": f"{a['id']}:{status}",
                "kind": kind,
                "approval_id": a["id"],
                "status": status,
                "action": a.get("action") or a["action_type"],
                "summary": a.get("summary") or a["action_type"],
                "amount": a.get("amount"),
                "currency": a.get("currency"),
                "expires_at": a["expires_at"],
            }
        )
    return items


@router.get("")
def notifications(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    items = build(db, principal)
    read = set(
        db.scalars(
            select(NotificationRead.key).where(NotificationRead.user_id == principal.user_id)
        ).all()
    )
    for item in items:
        item["read"] = item["key"] in read
    items = items[:50]
    return {
        "unread": sum(1 for i in items if not i["read"]),
        "action_needed": sum(1 for i in items if i["kind"] == "approval_needed"),
        "items": items,
    }


class ReadBody(BaseModel):
    keys: list[str] = Field(default_factory=list, max_length=100)
    all: bool = False


@router.post("/read")
def mark_read(
    body: ReadBody,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    keys = [i["key"] for i in build(db, principal)] if body.all else body.keys
    have = set(
        db.scalars(
            select(NotificationRead.key).where(NotificationRead.user_id == principal.user_id)
        ).all()
    )
    valid = {i["key"] for i in build(db, principal)}
    added = 0
    for key in dict.fromkeys(keys):
        if key in valid and key not in have:
            db.add(NotificationRead(user_id=principal.user_id, key=key))
            added += 1
    db.commit()
    return {"marked": added}
