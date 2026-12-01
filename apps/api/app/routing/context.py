from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.persistence.memory import MemoryService
from app.persistence.models import Message

SYSTEM_INSTRUCTION = (
    "You are Nexus-AI, a helpful enterprise assistant. "
    "Use the user profile and memory facts provided to give personalized answers. "
    "If the user's name, role, or preferences are listed in the memory section, "
    "reference them naturally in your response. "
    "Answer in the same language the user uses (Arabic or English)."
)


@dataclass(frozen=True)
class SelectedContext:
    prompt: str
    mode: str
    message_count: int


class ContextSelectionService:
    def __init__(self, max_chars: int = 12000) -> None:
        self.max_chars = max_chars

    def select(
        self,
        db: Session,
        conversation_id: str,
        prompt: str,
        include_history: bool,
        user_id: str | None = None,
        organization_id: str | None = None,
    ) -> SelectedContext:
        parts: list[str] = []
        message_count = 0

        # 1. Long-Term Memory (Across conversations)
        if organization_id and user_id:
            memory_str = MemoryService.format_memory_context(db, organization_id, user_id)
            if memory_str:
                parts.append(memory_str)

        # 2. Short-Term Memory (Current conversation messages)
        if include_history:
            all_messages = list(
                db.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.created_at)
                ).all()
            )
            prior_messages = all_messages[:-1] if len(all_messages) > 1 else []
            message_count = len(prior_messages)
            if prior_messages:
                lines = [f"{message.role}: {message.content}" for message in prior_messages]
                parts.append("Conversation context:\n" + "\n".join(lines))

        # If no memory and no prior messages, keep prompt clean
        if not parts:
            return SelectedContext(prompt, "none", 0)

        # Build enriched prompt with system instruction + memory + context
        header = f"System: {SYSTEM_INSTRUCTION}\n\n"

        # 3. Current User Request
        parts.append(f"User request:\n{prompt}")
        combined = header + "\n\n".join(parts)

        if len(combined) <= self.max_chars:
            mode = "recent" if include_history else "none"
            return SelectedContext(combined, mode, message_count)

        prefix = "Conversation summary (older context compacted):\n"
        tail = combined[-max(0, self.max_chars - len(prefix)) :]
        summary = f"{prefix}{tail}"
        return SelectedContext(summary, "summarized", message_count)
