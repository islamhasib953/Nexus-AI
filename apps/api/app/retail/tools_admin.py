"""Admin retail tools: user management, audit log and usage/cost reporting.

Same rules as app.retail.tools: role checks happen here and scope is derived from the
authenticated principal. All of these are admin-only.

Wiring: merge TOOLS_ADMIN into app.retail.tools.TOOLS (the pipeline registry) to expose
these in chat; run_admin_tool mirrors app.retail.tools.run_tool for direct use and tests.
"""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.persistence.models import AgentExecutionMetric, AuditLog, ModelUsage, Run, User
from app.retail.tools import TOOLS, RetailTool, ToolDenied, ToolError
from app.security.audit import record_audit
from app.security.guard import scrub_object

ADMIN_ONLY = frozenset({"admin"})


def _find_user(db: Session, args: dict) -> User:
    user_id = (args.get("user_id") or "").strip()
    email = (args.get("email") or "").strip().lower()
    user = db.get(User, user_id) if user_id else None
    if user is None and email:
        user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        raise ToolError("User not found.")
    return user


def _user_row(user: User) -> dict:
    locked = user.locked_until
    if locked is not None and locked.tzinfo is None:
        locked = locked.replace(tzinfo=UTC)
    return {
        "user_id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": bool(user.is_active),
        "locked": bool(locked and locked > datetime.now(UTC)),
    }


def _limit(args: dict, default: int, ceiling: int) -> int:
    try:
        return min(max(int(args.get("limit", default) or default), 1), ceiling)
    except (TypeError, ValueError):
        raise ToolError("limit must be a number.") from None


# ---- tools ----------------------------------------------------------------------------------


def admin_list_users(db: Session, principal: Principal, args: dict) -> dict:
    stmt = select(User).order_by(User.created_at)
    if args.get("role"):
        stmt = stmt.where(User.role == args["role"])
    if args.get("q"):
        like = f"%{str(args['q']).strip().lower()}%"
        stmt = stmt.where(
            or_(func.lower(User.email).like(like), func.lower(User.full_name).like(like))
        )
    users = db.scalars(stmt.limit(_limit(args, 50, 200))).all()
    return {"users": [_user_row(u) for u in users]}


def admin_set_user_active(db: Session, principal: Principal, args: dict) -> dict:
    user = _find_user(db, args)
    raw = args.get("active")
    if isinstance(raw, bool):
        active = raw
    elif str(raw).strip().lower() in {"true", "1", "yes", "reactivate"}:
        active = True
    elif str(raw).strip().lower() in {"false", "0", "no", "deactivate"}:
        active = False
    else:
        raise ToolError("active must be true (reactivate) or false (deactivate).")
    if user.id == principal.user_id:
        raise ToolDenied("Admins cannot change their own account status.")
    if bool(user.is_active) == active:
        return {
            "user": _user_row(user),
            "changed": False,
            "note": f"Account already {'active' if active else 'inactive'}.",
        }
    user.is_active = 1 if active else 0
    if active:
        user.failed_logins = 0
        user.locked_until = None
    db.flush()
    record_audit(
        db,
        principal,
        action="user.reactivated" if active else "user.deactivated",
        resource_type="user",
        resource_id=user.id,
        outcome="success",
        details={"email": user.email},
    )
    db.flush()
    return {"user": _user_row(user), "changed": True}


def audit_log_view(db: Session, principal: Principal, args: dict) -> dict:
    stmt = (
        select(AuditLog)
        .where(AuditLog.organization_id == principal.organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(_limit(args, 20, 100))
    )
    if args.get("action"):
        stmt = stmt.where(AuditLog.action.like(f"{args['action']}%"))
    if args.get("outcome"):
        stmt = stmt.where(AuditLog.outcome == args["outcome"])
    rows = db.scalars(stmt).all()
    return {
        "entries": [
            {
                "id": row.id,
                "created_at": row.created_at.isoformat(),
                "actor_id": row.actor_id,
                "action": row.action,
                "resource_type": row.resource_type,
                "resource_id": row.resource_id,
                "outcome": row.outcome,
                "details": json.loads(row.details_json or "{}"),
            }
            for row in rows
        ]
    }


def usage_and_cost(db: Session, principal: Principal, args: dict) -> dict:
    try:
        days = min(max(int(args.get("days", 7) or 7), 1), 90)
    except (TypeError, ValueError):
        raise ToolError("days must be a number.") from None
    since = datetime.now(UTC) - timedelta(days=days)
    org = principal.organization_id
    totals = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(ModelUsage.input_tokens), 0),
            func.coalesce(func.sum(ModelUsage.output_tokens), 0),
        ).where(ModelUsage.organization_id == org, ModelUsage.created_at >= since)
    ).one()
    cost_rows = db.scalars(
        select(ModelUsage.estimated_cost_usd).where(
            ModelUsage.organization_id == org, ModelUsage.created_at >= since
        )
    ).all()
    cost = 0.0
    for raw in cost_rows:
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
            AgentExecutionMetric.organization_id == org, AgentExecutionMetric.created_at >= since
        )
    )
    return {
        "window_days": days,
        "model_calls": int(totals[0]),
        "input_tokens": int(totals[1]),
        "output_tokens": int(totals[2]),
        "estimated_cost_usd": round(cost, 6),
        "note": "Free or local models only; cost is the registry estimate.",
        "by_provider": [
            {"provider": p, "calls": int(c), "tokens": int(t)} for p, c, t in by_provider
        ],
        "runs": {"total": int(runs_total or 0), "failed": int(runs_failed or 0)},
        "agent_calls": int(agent_calls or 0),
    }


TOOLS_ADMIN: dict[str, RetailTool] = {
    t.name: t
    for t in [
        RetailTool(
            "admin_list_users",
            "List accounts with role, active and lock state (admin only).",
            ADMIN_ONLY,
            {"role": "optional filter", "q": "optional email/name search", "limit": "max 200"},
            admin_list_users,
        ),
        RetailTool(
            "admin_set_user_active",
            "Deactivate or reactivate an account, clearing lockout on reactivate (admin only).",
            ADMIN_ONLY,
            {"user_id": "or email", "email": "or user_id", "active": "true|false"},
            admin_set_user_active,
            writes=True,
        ),
        RetailTool(
            "audit_log_view",
            "Recent audit entries, optionally filtered by action prefix or outcome (admin only).",
            ADMIN_ONLY,
            {"action": "optional prefix, e.g. user.", "outcome": "optional", "limit": "max 100"},
            audit_log_view,
        ),
        RetailTool(
            "usage_and_cost",
            "Model usage, token totals, cost estimate and run counts for a window (admin only).",
            ADMIN_ONLY,
            {"days": "default 7, max 90"},
            usage_and_cost,
        ),
    ]
}


def admin_tools_for(role: str) -> list[RetailTool]:
    return [t for t in TOOLS_ADMIN.values() if role in t.roles]


def run_admin_tool(db: Session, principal: Principal, name: str, args: dict) -> dict:
    tool = TOOLS_ADMIN.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool: {name}")
    if principal.role not in tool.roles:
        raise ToolDenied(f"Your role cannot use {name}.")
    if not isinstance(args, dict):
        raise ToolError("Invalid tool arguments.")
    clean = {str(k): v for k, v in args.items() if k in tool.params}
    return scrub_object(tool.run(db, principal, clean))


TOOLS.update(TOOLS_ADMIN)
