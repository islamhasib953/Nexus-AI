from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.persistence.models import Base, utcnow


class AgentSettingRow(Base):
    __tablename__ = "agent_settings"
    organization_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    agent_role: Mapped[str] = mapped_column(String(60), primary_key=True)
    model_id: Mapped[str] = mapped_column(String(160), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(80), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotificationPref(Base):
    __tablename__ = "notification_prefs"
    organization_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class NotificationRead(Base):
    """A user has seen one notification. The key is `<approval_id>:<status>`."""

    __tablename__ = "notification_reads"
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
