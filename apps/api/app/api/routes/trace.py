"""GET /runs/{id}/trace: the multi-agent handoff trace of one run (read-only, owner only)."""

import json

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.collab import HANDOFF_EVENT, ROLES
from app.api.routes.workspace import get_db, require_owned_run
from app.core.auth import Principal, require_principal
from app.persistence.models import RunEvent

router = APIRouter(prefix="/api/v1", tags=["trace"])


def build_trace(run, events: list[RunEvent]) -> dict:
    handoffs = []
    for event in events:
        if event.event_type == HANDOFF_EVENT:
            handoffs.append(json.loads(event.payload))
    handoffs.sort(key=lambda h: h["sequence"])
    models: dict[str, str | None] = {role: None for role in ROLES}
    for h in handoffs:
        if h.get("model") and h["from_role"] in models:
            models[h["from_role"]] = h["model"]
    approvals = [h for h in handoffs if h["kind"] == "approval"]
    return {
        "run_id": run.id,
        "status": run.status,
        "engine": "collab",
        "roles": [{"role": role, "model": models[role]} for role in ROLES],
        "handoffs": handoffs,
        "summary": {
            "handoff_count": len(handoffs),
            "rounds": max((h["round"] for h in handoffs), default=0),
            "approved": bool(approvals) and approvals[-1]["payload"].get("verdict") == "approve",
            "sent_back": sum(1 for h in handoffs if h["kind"] == "revision_request"),
            "approval_required": any(
                r.get("policy") == "approval_required"
                for h in handoffs
                if h["kind"] == "tool_result"
                for r in h["payload"].get("results", [])
            ),
        },
    }


@router.get("/runs/{run_id}/trace")
def get_run_trace(
    run_id: str,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> dict:
    run = require_owned_run(run_id, principal, db)
    events = db.scalars(
        select(RunEvent).where(RunEvent.run_id == run.id).order_by(RunEvent.sequence)
    ).all()
    return build_trace(run, list(events))
