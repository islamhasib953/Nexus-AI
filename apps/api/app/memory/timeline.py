"""Per-order case timeline: customer-safe vs staff-only entries over the shared database."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.memory.models import CUSTOMER_VISIBLE, STAFF_ONLY, OrderCaseNote
from app.persistence.models import Order
from app.security.guard import redact

MAX_NOTE = 1000


def add_entry(
    db: Session,
    order: Order,
    principal: Principal,
    *,
    body: str,
    visibility: str = STAFF_ONLY,
    kind: str = "note",
) -> OrderCaseNote:
    if visibility not in (CUSTOMER_VISIBLE, STAFF_ONLY):
        visibility = STAFF_ONLY  # unknown value fails closed
    entry = OrderCaseNote(
        order_id=order.id,
        author_id=principal.user_id,
        author_role=principal.role,
        visibility=visibility,
        kind=kind,
        body=redact((body or "").strip()[:MAX_NOTE]),
    )
    db.add(entry)
    db.flush()
    return entry


def read_timeline(db: Session, order: Order, *, staff: bool) -> list[dict]:
    stmt = select(OrderCaseNote).where(OrderCaseNote.order_id == order.id)
    if not staff:
        stmt = stmt.where(OrderCaseNote.visibility == CUSTOMER_VISIBLE)
    rows = db.scalars(stmt.order_by(OrderCaseNote.created_at, OrderCaseNote.id)).all()
    out = []
    for r in rows:
        item = {"at": r.created_at.isoformat(), "kind": r.kind, "text": r.body}
        if staff:
            item |= {"visibility": r.visibility, "by_role": r.author_role}
        out.append(item)
    return out
