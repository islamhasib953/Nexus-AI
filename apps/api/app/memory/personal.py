"""Long-term per-user memory. Built only from the owner's own conversations, read only by them."""

import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.memory.models import UserMemory
from app.persistence.models import Conversation, Message
from app.security.guard import redact

MAX_TURNS = 30
KEEP_RECENT = 6
SNIPPET = 120
ORDER_RE = re.compile(r"\bNX-?\s?(\d{4,6})\b", re.I)
TOPICS = {
    "refund": r"refund|استرجاع",
    "damaged item": r"damag|broken|تالف|مكسور",
    "late delivery": r"late|delay|متأخر",
    "shipping": r"ship|track|carrier|شحن",
    "invoices": r"invoice|balance|فاتورة",
    "stock": r"stock|reorder",
}


def build_summary(user_texts: list[str]) -> str:
    joined = "\n".join(user_texts)
    orders = sorted({f"NX-{m}" for m in ORDER_RE.findall(joined)})
    topics = [name for name, rx in TOPICS.items() if re.search(rx, joined, re.I)]
    lines = []
    if orders:
        lines.append("Orders you mentioned: " + ", ".join(orders[-8:]))
    if topics:
        lines.append("Topics: " + ", ".join(topics))
    recent = [redact(" ".join(t.split())[:SNIPPET]) for t in user_texts[-KEEP_RECENT:]]
    if recent:
        lines.append("Recent requests: " + " | ".join(recent))
    return "\n".join(lines)[:1500]


def refresh_user_memory(db: Session, user_id: str) -> UserMemory:
    """Rebuild this user's summary from the user's own messages only."""
    texts = list(
        reversed(
            db.scalars(
                select(Message.content)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(Conversation.owner_id == user_id, Message.role == "user")
                .order_by(Message.created_at.desc())
                .limit(MAX_TURNS)
            ).all()
        )
    )
    row = db.scalar(select(UserMemory).where(UserMemory.user_id == user_id))
    if row is None:
        row = UserMemory(user_id=user_id)
        db.add(row)
    row.summary = build_summary(texts)
    row.turns_seen = len(texts)
    row.updated_at = datetime.now(UTC)
    db.flush()
    return row


def get_user_memory(db: Session, user_id: str) -> str:
    row = db.scalar(select(UserMemory).where(UserMemory.user_id == user_id))
    return row.summary if row else ""


def forget_user_memory(db: Session, user_id: str) -> bool:
    row = db.scalar(select(UserMemory).where(UserMemory.user_id == user_id))
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True
