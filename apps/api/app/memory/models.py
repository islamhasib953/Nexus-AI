import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.persistence.database import Base
from app.persistence.models import utcnow

CUSTOMER_VISIBLE = "customer"
STAFF_ONLY = "staff"


class OrderCaseNote(Base):
    """One entry in an order's case timeline. `visibility` decides who may read it."""

    __tablename__ = "order_case_notes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    author_id: Mapped[str] = mapped_column(String(80))
    author_role: Mapped[str] = mapped_column(String(20))
    visibility: Mapped[str] = mapped_column(String(12), default=STAFF_ONLY)
    kind: Mapped[str] = mapped_column(String(24), default="note")
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserMemory(Base):
    """Long-term memory summary of one user's own conversations. Never read for anyone else."""

    __tablename__ = "user_memories"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    turns_seen: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WebSearchLog(Base):
    """Every web search attempt, including blocked and rate-limited ones."""

    __tablename__ = "web_search_log"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(80))
    organization_id: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(20))
    query: Mapped[str] = mapped_column(String(240), default="")
    provider: Mapped[str] = mapped_column(String(40), default="")
    outcome: Mapped[str] = mapped_column(String(24))
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    dropped: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (Index("ix_web_search_log_user_created", "user_id", "created_at"),)


class ConversationSummary(Base):
    """Rolling summary of the older turns of one conversation (short-term memory overflow)."""

    __tablename__ = "conversation_summaries"
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), primary_key=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    covered_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    turns_covered: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MemoryItem(Base):
    """One long-term fact about one user, with an embedding and where it came from."""

    __tablename__ = "memory_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(80), index=True)
    text: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(24), default="fact")
    slot: Mapped[str | None] = mapped_column(String(24), nullable=True)
    source_type: Mapped[str] = mapped_column(String(16), default="chat")  # chat | file
    source_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    embedding_json: Mapped[str] = mapped_column(Text, default="[]")
    embedder: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_memory_items_user_live", "user_id", "deleted_at"),)
