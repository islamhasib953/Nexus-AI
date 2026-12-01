"""Long-term memory items: extract, add, dedupe, update, retrieve, delete. Per user only."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.memory.models import MemoryItem
from app.security.guard import redact

DEDUPE_SCORE = 0.92
MIN_RECALL_SCORE = 0.2
MAX_ITEM_CHARS = 240
MAX_ITEMS_PER_USER = 300

_END = r"[^\s,.!?؟،]+(?:\s[^\s,.!?؟،]+){0,2}"
# slot -> (regex, fact template). First capture group is the value.
SLOT_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "name",
        re.compile(
            r"(?:\bmy name is|\bcall me|\bi am called|\bi'm called|اسمي|اسمى|ناديني|نادني)\s+"
            r"([^\s,.!?؟،]+(?:\s[^\s,.!?؟،]+)?)",
            re.I,
        ),
        "Name the user gave: {v}",
    ),
    (
        "workplace",
        re.compile(
            rf"(?:\bi work (?:at|for)|\bi'm working at|أنا شغال في|انا شغال في|بشتغل في)"
            rf"\s+({_END})",
            re.I,
        ),
        "The user works at {v}",
    ),
    (
        "city",
        re.compile(
            rf"(?:\bi live in|\bi'm from|\bi am from|ساكن في|انا ساكن في|أنا من|انا من)\s+({_END})",
            re.I,
        ),
        "The user lives in or is from {v}",
    ),
    (
        "preference",
        re.compile(rf"(?:\bi prefer|\bmy favou?rite \w+ is|بفضل|أفضل|احب|بحب)\s+({_END})", re.I),
        "The user prefers {v}",
    ),
]
NAME_STOP = {"is", "was", "now", "تمام", "كويس", "ايه", "إيه", "what", "ok", "okay"}


@dataclass
class Recalled:
    id: str
    text: str
    kind: str
    source_type: str
    source_ref: str | None
    score: float


def _now() -> datetime:
    return datetime.now(UTC)


def extract_candidates(text: str) -> list[tuple[str, str]]:
    """(slot, fact text) pairs the user stated about themselves. Rule-based, EN and AR."""
    out: list[tuple[str, str]] = []
    for slot, rx, template in SLOT_RULES:
        m = rx.search(text)
        if not m:
            continue
        raw = m.group(1).split()
        if slot == "name" and raw and raw[0].lower() in NAME_STOP:
            continue  # a question like 'اسمي ايه', not a statement
        words = [w for w in raw if w.lower() not in NAME_STOP]
        if slot == "name":
            words = words[:2]
        if not words:
            continue
        value = redact(" ".join(words))[:60]
        out.append((slot, template.format(v=value)))
    return out


def _vec(item: MemoryItem) -> list[float]:
    try:
        return json.loads(item.embedding_json)
    except ValueError:
        return []


def _score(embedder, a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return embedder.similarity(a, b)


def live_items(db: Session, user_id: str) -> list[MemoryItem]:
    return list(
        db.scalars(
            select(MemoryItem)
            .where(MemoryItem.user_id == user_id, MemoryItem.deleted_at.is_(None))
            .order_by(MemoryItem.updated_at.desc())
        ).all()
    )


def remember(
    db: Session,
    user_id: str,
    text: str,
    embedder,
    *,
    kind: str = "fact",
    slot: str | None = None,
    source_type: str = "chat",
    source_ref: str | None = None,
) -> tuple[str, MemoryItem]:
    """Returns (action, item). action is added, updated (slot value changed) or deduped."""
    text = redact(" ".join(text.split()))[:MAX_ITEM_CHARS]
    vector = embedder.embed(text)
    existing = live_items(db, user_id)
    if slot:
        for item in existing:
            if item.slot == slot:
                if item.text == text:
                    item.updated_at = _now()
                    return "deduped", item
                item.text, item.source_type, item.source_ref = text, source_type, source_ref
                item.embedding_json, item.embedder = json.dumps(vector), embedder.model_id
                item.updated_at = _now()
                db.flush()
                return "updated", item
    for item in existing:
        if item.slot is None and slot is None:
            same = item.text.lower() == text.lower()
            if same or (
                item.embedder == embedder.model_id
                and _score(embedder, vector, _vec(item)) >= DEDUPE_SCORE
            ):
                item.updated_at = _now()
                db.flush()
                return "deduped", item
    if len(existing) >= MAX_ITEMS_PER_USER:
        oldest = min(
            (i for i in existing if i.slot is None), key=lambda i: i.updated_at, default=None
        )
        if oldest is not None:
            oldest.deleted_at = _now()
    row = MemoryItem(
        user_id=user_id,
        text=text,
        kind=kind,
        slot=slot,
        source_type=source_type,
        source_ref=source_ref,
        embedding_json=json.dumps(vector),
        embedder=embedder.model_id,
    )
    db.add(row)
    db.flush()
    return "added", row


def learn_from_message(db: Session, user_id: str, text: str, embedder, message_id: str | None):
    """Extract stated facts from one user message and store them. Returns the actions taken."""
    actions = []
    for slot, fact in extract_candidates(text):
        action, item = remember(
            db, user_id, fact, embedder, slot=slot, source_type="chat", source_ref=message_id
        )
        actions.append({"action": action, "id": item.id, "text": item.text})
    return actions


def remember_file(db: Session, user_id: str, document_id: str, title: str, text: str, embedder):
    snippet = " ".join(text.split())[:140]
    fact = f"You uploaded the file '{title[:80]}': {snippet}"
    row = MemoryItem(
        user_id=user_id,
        text=redact(fact)[:MAX_ITEM_CHARS],
        kind="file",
        source_type="file",
        source_ref=document_id,
        embedding_json=json.dumps(embedder.embed(fact)),
        embedder=embedder.model_id,
    )
    db.add(row)
    db.flush()
    return row


def forget_by_source(db: Session, user_id: str, source_ref: str) -> int:
    n = 0
    for item in live_items(db, user_id):
        if item.source_ref == source_ref and item.source_type == "file":
            item.deleted_at = _now()
            n += 1
    db.flush()
    return n


def update_item(db: Session, user_id: str, item_id: str, text: str, embedder) -> MemoryItem | None:
    """Replace the text of one of this user's live items (model-proposed UPDATE)."""
    text = redact(" ".join(text.split()))[:MAX_ITEM_CHARS]
    for item in live_items(db, user_id):
        if item.id == item_id:
            item.text = text
            item.embedding_json = json.dumps(embedder.embed(text))
            item.embedder = embedder.model_id
            item.updated_at = _now()
            db.flush()
            return item
    return None


def forget_item(db: Session, user_id: str, item_id: str) -> bool:
    for item in live_items(db, user_id):
        if item.id == item_id:
            item.deleted_at = _now()
            db.flush()
            return True
    return False


def forget_all_items(db: Session, user_id: str) -> int:
    items = live_items(db, user_id)
    for item in items:
        item.deleted_at = _now()
    db.flush()
    return len(items)


def recall(
    db: Session, user_id: str, query: str, embedder, k: int = 5, min_score: float = MIN_RECALL_SCORE
) -> list[Recalled]:
    """Slot facts (name, workplace...) always come back; the rest by similarity to the query."""
    items = live_items(db, user_id)
    if not items:
        return []
    qv = embedder.embed(query)
    scored: list[Recalled] = []
    for item in items:
        s = (
            1.0
            if item.slot
            else (_score(embedder, qv, _vec(item)) if item.embedder == embedder.model_id else 0.0)
        )
        if item.slot or s >= min_score:
            scored.append(
                Recalled(item.id, item.text, item.kind, item.source_type, item.source_ref, s)
            )
    scored.sort(key=lambda r: r.score, reverse=True)
    chosen = scored[: max(k, 0)]
    ids = {r.id for r in chosen}
    for item in items:
        if item.id in ids:
            item.last_used_at = _now()
    db.flush()
    return chosen


def memory_answer(db: Session, user_id: str, prompt: str) -> tuple[str, str] | None:
    """Direct answer from stored memory for questions about the user (name, workplace, city)."""
    p = prompt.lower()
    asks = {
        "name": r"what(?:'s| is) my name|who am i|ما ?هو اسمي|اسمي ايه|اسمي إيه|انا اسمي ايه",
        "workplace": r"where do i work|اشتغل فين|بشتغل فين|أشتغل فين",
        "city": r"where do i live|where am i from|ساكن فين|انا منين|أنا منين",
    }
    for slot, rx in asks.items():
        if re.search(rx, p):
            for item in live_items(db, user_id):
                if item.slot == slot:
                    return slot, item.text
    return None
