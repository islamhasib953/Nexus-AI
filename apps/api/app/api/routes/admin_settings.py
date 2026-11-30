"""Admin agent/model settings. Read by the agents worker through app.admin_settings.service."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.admin_settings import service
from app.admin_settings.models import AgentSettingRow
from app.api.routes.accounts import require_admin
from app.core.auth import Principal
from app.llm.registry import default_models
from app.policy.rest_actions import enforce_policy
from app.security.audit import record_audit

router = APIRouter(prefix="/api/v1/admin/agent-settings", tags=["admin-settings"])


def get_db(request: Request):
    yield from request.app.state.database.sessions()


class AgentIn(BaseModel):
    agent_role: str = Field(pattern=r"^[a-z][a-z0-9_]{1,59}$")
    model_id: str = Field(default="", max_length=160)
    enabled: bool = True
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=16, le=32768)


class NotificationsIn(BaseModel):
    email_enabled: bool = False


class AgentSettingsBody(BaseModel):
    agents: list[AgentIn]
    notifications: NotificationsIn | None = None


def free_models() -> dict[str, dict]:
    return {
        m.id: {
            "id": m.id,
            "provider": m.provider,
            "context_window": m.context_window,
            "tools": m.supports_tools,
            "capabilities": list(m.capabilities),
            "test_only": "test_only" in m.capabilities,
        }
        for m in default_models()
        if not m.paid
    }


def snapshot(db: Session, org: str) -> dict:
    rows = service.list_agent_settings(db, org)
    roles = list(service.KNOWN_AGENTS) + sorted(r for r in rows if r not in service.KNOWN_AGENTS)
    agents = []
    for role in roles:
        row = rows.get(role)
        agents.append(
            {
                "agent_role": role,
                "label": service.KNOWN_AGENTS.get(role, role.replace("_", " ").title()),
                "model_id": row.model_id if row else "",
                "enabled": row.enabled if row else True,
                "temperature": row.temperature if row else None,
                "max_tokens": row.max_tokens if row else None,
                "updated_by": row.updated_by if row else None,
                "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
            }
        )
    return {
        "agents": agents,
        "models": list(free_models().values()),
        "notifications": {"email_enabled": service.email_enabled(db, org), "stub": True},
    }


def validate(body: AgentSettingsBody) -> None:
    models = free_models()
    seen = set()
    for a in body.agents:
        if a.agent_role in seen:
            raise HTTPException(status_code=422, detail=f"Duplicate agent: {a.agent_role}")
        seen.add(a.agent_role)
        if a.model_id and a.model_id not in models:
            raise HTTPException(status_code=422, detail=f"Unknown or non-free model: {a.model_id}")
        if not a.enabled and a.agent_role == "guard":
            raise HTTPException(status_code=422, detail="The security guard cannot be disabled.")


def apply_settings(db: Session, admin: Principal, body: AgentSettingsBody) -> dict:
    validate(body)
    org = admin.organization_id
    before = snapshot(db, org)
    for a in body.agents:
        row = db.get(AgentSettingRow, (org, a.agent_role))
        if row is None:
            row = AgentSettingRow(organization_id=org, agent_role=a.agent_role)
            db.add(row)
        row.model_id, row.enabled = a.model_id, a.enabled
        row.temperature, row.max_tokens = a.temperature, a.max_tokens
        row.updated_by, row.updated_at = admin.user_id, datetime.now(UTC)
    if body.notifications is not None:
        service.set_email_enabled(db, org, body.notifications.email_enabled)
    db.flush()
    after = snapshot(db, org)

    def brief(data):
        return {
            "agents": {a["agent_role"]: [a["model_id"], a["enabled"]] for a in data["agents"]},
            "email": data["notifications"]["email_enabled"],
        }

    record_audit(
        db,
        admin,
        action="agent_settings.updated",
        resource_type="agent_settings",
        resource_id=org,
        outcome="success",
        details={"before": brief(before), "after": brief(after)},
    )
    db.commit()
    return after


@router.get("")
def get_settings(admin: Principal = Depends(require_admin), db: Session = Depends(get_db)):
    return snapshot(db, admin.organization_id)


async def prevalidate(request: Request) -> None:
    """Reject bad input before an approval is created."""
    try:
        body = AgentSettingsBody(**await request.json())
    except (ValueError, TypeError, ValidationError) as error:
        raise HTTPException(status_code=422, detail="Invalid agent settings.") from error
    validate(body)


@router.put(
    "",
    dependencies=[Depends(prevalidate), Depends(enforce_policy("admin_settings_edit"))],
)
def put_settings(
    body: AgentSettingsBody,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return apply_settings(db, admin, body)
