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


NAME_RE = re.compile(
    r"(?:\bmy name is|\bcall me|\bi am called|\bi'm called|اسمي|اسمى|ناديني|نادني)"
    r"\s+"
    r"([^\s,.!?؟،]+(?:\s[^\s,.!?؟،]+)?)",
    re.I,
)
NAME_STOP = {"is", "was", "now", "تمام", "كويس", "ايه", "إيه", "what", "ok", "okay"}


def extract_facts(user_texts: list[str]) -> list[str]:
    """Durable facts the user stated about themselves (rule-based, no model call)."""
    name = None
    for t in user_texts:
        m = NAME_RE.search(t)
        if m:
            words = [w for w in m.group(1).split() if w.lower() not in NAME_STOP]
            if words:
                name = " ".join(words)
    return [f"Name the user gave: {redact(name)[:60]}"] if name else []


def build_summary(
    user_texts: list[str], all_texts: list[str] | None = None, files: list[str] | None = None
) -> str:
    joined = "\n".join(user_texts)
    orders = sorted({f"NX-{m}" for m in ORDER_RE.findall(joined)})
    topics = [name for name, rx in TOPICS.items() if re.search(rx, joined, re.I)]
    lines = extract_facts(all_texts if all_texts is not None else user_texts)
    if files:
        lines.append("Files you uploaded (searchable by you only): " + ", ".join(files[:8]))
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
    all_texts = list(
        reversed(
            db.scalars(
                select(Message.content)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(Conversation.owner_id == user_id, Message.role == "user")
                .order_by(Message.created_at.desc())
                .limit(500)
            ).all()
        )
    )
    row = db.scalar(select(UserMemory).where(UserMemory.user_id == user_id))
    if row is None:
        row = UserMemory(user_id=user_id)
        db.add(row)
    from app.persistence.models import Document

    files = [
        t[:60]
        for t in db.scalars(
            select(Document.title)
            .where(
                Document.owner_id == user_id,
                Document.deleted_at.is_(None),
                Document.source_type == "chat_upload",
            )
            .order_by(Document.created_at.desc())
            .limit(8)
        ).all()
    ]
    row.summary = build_summary(texts, all_texts, files)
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
