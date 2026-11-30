"""Admin usage and cost reporting over the shared model/runs telemetry.

Mounted through app.api.routes.accounts (which supplies the /api/v1 prefix). If this
router is ever registered directly in main.py instead, add prefix="/api/v1" there.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.accounts import require_admin
from app.api.routes.workspace import get_db
from app.core.auth import Principal
from app.persistence.models import AgentExecutionMetric, ModelUsage, Run

router = APIRouter(prefix="/admin/usage", tags=["admin-usage"])


@router.get("")
def usage(
    days: int = Query(default=7, ge=1, le=90),
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    since = datetime.now(UTC) - timedelta(days=days)
    org = admin.organization_id
    totals = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(ModelUsage.input_tokens), 0),
            func.coalesce(func.sum(ModelUsage.output_tokens), 0),
        ).where(ModelUsage.organization_id == org, ModelUsage.created_at >= since)
    ).one()
    cost = 0.0
    for (raw,) in db.execute(
        select(ModelUsage.estimated_cost_usd).where(
            ModelUsage.organization_id == org, ModelUsage.created_at >= since
        )
    ):
        try:
            cost += float(raw or 0)
        except (TypeError, ValueError):
            continue
    by_provider = db.execute(
        select(
            ModelUsage.provider,
            func.count(),
            func.coalesce(func.sum(ModelUsage.input_tokens + ModelUsage.output_tokens), 0),
        )
        .where(ModelUsage.organization_id == org, ModelUsage.created_at >= since)
        .group_by(ModelUsage.provider)
    ).all()
    by_model = db.execute(
        select(ModelUsage.model_id, func.count())
        .where(ModelUsage.organization_id == org, ModelUsage.created_at >= since)
        .group_by(ModelUsage.model_id)
    ).all()
    runs_total = db.scalar(
        select(func.count())
        .select_from(Run)
        .where(Run.organization_id == org, Run.created_at >= since)
    )
    runs_failed = db.scalar(
        select(func.count())
        .select_from(Run)
        .where(Run.organization_id == org, Run.created_at >= since, Run.status == "failed")
    )
    agent_calls = db.scalar(
        select(func.count())
        .select_from(AgentExecutionMetric)
        .where(
            AgentExecutionMetric.organization_id == org,
            AgentExecutionMetric.created_at >= since,
        )
    )
    return {
        "window_days": days,
        "generated_at": datetime.now(UTC).isoformat(),
        "model_calls": int(totals[0]),
        "input_tokens": int(totals[1]),
        "output_tokens": int(totals[2]),
        "estimated_cost_usd": round(cost, 6),
        "note": "Free or local models only; cost is the registry estimate.",
        "by_provider": [
            {"provider": p, "calls": int(c), "tokens": int(t)} for p, c, t in by_provider
        ],
        "by_model": [{"model": m, "calls": int(c)} for m, c in by_model],
        "runs": {"total": int(runs_total or 0), "failed": int(runs_failed or 0)},
        "agent_calls": int(agent_calls or 0),
    }
