import json
import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin_settings.models import AgentSettingRow, NotificationPref
from app.persistence.models import AuditLog, User

log = logging.getLogger("nexus.notifications")

# Agent roles shown in the admin page. Other roles (added by the agents worker) are accepted too.
KNOWN_AGENTS = {
    "guard": "Security Guard",
    "analyzer": "Request Analyzer",
    "data": "Data & Tools Agent",
    "knowledge": "Knowledge (RAG) Agent",
    "writer": "Answer Writer",
    # collaboration roles (agents-llm); analyzer/writer settings still apply to analyst/responder
    "analyst": "Analyst (plans, model-backed)",
    "responder": "Responder (drafts the answer)",
    "reviewer": "Reviewer (checks the draft)",
}


@dataclass(frozen=True)
class AgentSetting:
    agent_role: str
    model_id: str
    enabled: bool
    temperature: float | None
    max_tokens: int | None


def _view(row: AgentSettingRow) -> AgentSetting:
    return AgentSetting(row.agent_role, row.model_id, row.enabled, row.temperature, row.max_tokens)


def get_agent_setting(db: Session, org: str, agent_role: str) -> AgentSetting | None:
    row = db.get(AgentSettingRow, (org, agent_role))
    return _view(row) if row else None


def list_agent_settings(db: Session, org: str) -> dict[str, AgentSettingRow]:
    rows = db.scalars(select(AgentSettingRow).where(AgentSettingRow.organization_id == org)).all()
    return {r.agent_role: r for r in rows}


def email_enabled(db: Session, org: str) -> bool:
    row = db.get(NotificationPref, org)
    return bool(row and row.email_enabled)


def set_email_enabled(db: Session, org: str, value: bool) -> None:
    row = db.get(NotificationPref, org)
    if row is None:
        db.add(NotificationPref(organization_id=org, email_enabled=value))
    else:
        row.email_enabled = value


def email_stub(db: Session, org: str, approval_id: str, payload: dict) -> int:
    """Email stub: when enabled, records who would be emailed. Nothing is sent."""
    if not email_enabled(db, org):
        return 0
    roles = [r for r in payload.get("approver_roles", []) if r]
    if not roles:
        return 0
    emails = db.scalars(
        select(User.email).where(
            User.organization_id == org, User.role.in_(roles), User.is_active == 1
        )
    ).all()
    subject = f"Approval needed: {payload.get('summary', '')}"[:200]
    log.info("email stub: %s -> %d recipients", subject, len(emails))
    db.add(
        AuditLog(
            organization_id=org,
            actor_id="system",
            action="notification.email_stub",
            resource_type="approval",
            resource_id=approval_id,
            outcome="stubbed",
            details_json=json.dumps({"subject": subject, "to": list(emails)}),
        )
    )
    return len(emails)
