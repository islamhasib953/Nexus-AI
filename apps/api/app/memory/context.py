"""Assemble the memory part of one request: short-term window + summary, long-term recall.

Answering order (see docs/memory-design.md): memory first (window, summary, stored items, file
memory), then RAG, then tools. This module is the memory step; the pipeline traces which source
answered.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.memory import items
from app.memory.models import ConversationSummary
from app.memory.window import build_window, estimate_tokens, summarize_turns
from app.persistence.models import Message

LOAD_LIMIT = 200
RECALL_K = 5


@dataclass
class MemoryContext:
    history: list[tuple[str, str]] = field(default_factory=list)
    summary: str = ""
    hits: list[items.Recalled] = field(default_factory=list)
    direct: tuple[str, str] | None = None
    window_tokens: int = 0
    dropped_turns: int = 0
    total_turns: int = 0

    def personal_block(self) -> str:
        if not self.hits:
            return ""
        lines = [
            f"- {h.text} ({'from your file' if h.source_type == 'file' else 'you said'})"
            for h in self.hits
        ]
        return "Remembered items:\n" + "\n".join(lines)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def assemble(
    db: Session,
    *,
    conversation_id: str,
    run_id: str | None,
    user_id: str,
    prompt: str,
    embedder,
    budget: int | None = None,
    summarizer=None,
) -> MemoryContext:
    rows = db.execute(
        select(Message.role, Message.content, Message.created_at)
        .where(
            Message.conversation_id == conversation_id,
            or_(Message.run_id.is_(None), Message.run_id != run_id),
        )
        .order_by(Message.created_at.desc())
        .limit(LOAD_LIMIT)
    ).all()
    rows.reverse()
    turns = [(r, c) for r, c, _ in rows]
    stamps = [_aware(t) for _, _, t in rows]
    stored = db.get(ConversationSummary, conversation_id)
    previous = stored.summary if stored else ""
    # Reserve room for the summary and remembered items so the whole block fits the budget.
    from app.memory.window import history_budget

    total = budget or history_budget()
    reserve = min(estimate_tokens(previous) + 150, total // 2)
    window = build_window(turns, total, reserve=reserve)
    summary = previous
    if window.dropped:
        covered = _aware(stored.covered_until) if stored else None
        fresh = [
            turn
            for turn, ts in zip(window.dropped, stamps[: len(window.dropped)], strict=True)
            if covered is None or (ts is not None and ts > covered)
        ]
        if fresh:
            summary = (summarizer or summarize_turns)(fresh, previous)
            if stored is None:
                stored = ConversationSummary(conversation_id=conversation_id)
                db.add(stored)
            stored.summary = summary
            stored.covered_until = stamps[len(window.dropped) - 1]
            stored.turns_covered = len(window.dropped)
            stored.updated_at = datetime.now(UTC)
            db.flush()
    hits = items.recall(db, user_id, prompt, embedder, k=RECALL_K)
    direct = items.memory_answer(db, user_id, prompt)
    return MemoryContext(
        history=window.kept,
        summary=summary if window.dropped or previous else "",
        hits=hits,
        direct=direct,
        window_tokens=window.tokens,
        dropped_turns=len(window.dropped),
        total_turns=len(turns),
    )
