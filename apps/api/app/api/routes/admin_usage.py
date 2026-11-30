"""Admin usage and cost reporting over the shared model/runs telemetry.

Mounted through app.api.routes.accounts (which supplies the /api/v1 prefix). If this
router is ever registered directly in main.py instead, add prefix="/api/v1" there.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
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
    by_agent = db.execute(
        select(
            AgentExecutionMetric.agent_id,
            func.count(),
            func.coalesce(func.sum(AgentExecutionMetric.input_tokens), 0),
            func.coalesce(func.sum(AgentExecutionMetric.output_tokens), 0),
            func.coalesce(func.avg(AgentExecutionMetric.duration_ms), 0),
            func.sum(case((AgentExecutionMetric.status != "completed", 1), else_=0)),
        )
        .where(
            AgentExecutionMetric.organization_id == org,
            AgentExecutionMetric.created_at >= since,
        )
        .group_by(AgentExecutionMetric.agent_id)
    ).all()
    daily: dict[str, dict[str, int]] = {}
    for created, tin, tout in db.execute(
        select(ModelUsage.created_at, ModelUsage.input_tokens, ModelUsage.output_tokens).where(
            ModelUsage.organization_id == org, ModelUsage.created_at >= since
        )
    ):
        day = created.date().isoformat()
        slot = daily.setdefault(day, {"calls": 0, "tokens": 0})
        slot["calls"] += 1
        slot["tokens"] += int(tin or 0) + int(tout or 0)
    return {
        "by_agent": [
            {
                "agent": a,
                "calls": int(c),
                "tokens": int(i) + int(o),
                "avg_ms": round(float(ms)),
                "not_completed": int(bad or 0),
            }
            for a, c, i, o, ms, bad in by_agent
        ],
        "daily": [{"day": d, **v} for d, v in sorted(daily.items())],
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
