import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.persistence.models import Base, utcnow


class PolicyRule(Base):
    """One row of the approval policy. A rule triggers when the action's amount > threshold."""

    __tablename__ = "policy_rules"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(String(80), index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    roles: Mapped[str] = mapped_column(String(200), default="*")  # comma list or "*"
    currency: Mapped[str] = mapped_column(String(8), default="")  # "" matches any unit
    threshold: Mapped[float] = mapped_column(Float, default=0.0)
    mode: Mapped[str] = mapped_column(String(20), default="confirm")
    approver_roles: Mapped[str] = mapped_column(String(200), default="")
    allow_self_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str] = mapped_column(String(80), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PolicySetting(Base):
    __tablename__ = "policy_settings"
    organization_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[float] = mapped_column(Float, default=0.0)


class ApprovalExecution(Base):
    """Outcome of an approved action. The primary key makes a second execution impossible."""

    __tablename__ = "approval_executions"
    approval_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
