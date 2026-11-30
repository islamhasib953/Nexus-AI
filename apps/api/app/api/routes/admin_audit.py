"""Admin audit-log read API.

Mounted through app.api.routes.accounts (which supplies the /api/v1 prefix). If this
router is ever registered directly in main.py instead, add prefix="/api/v1" there.
"""

import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.accounts import require_admin
from app.api.routes.workspace import get_db
from app.core.auth import Principal
from app.persistence.models import AuditLog

router = APIRouter(prefix="/admin/audit", tags=["admin-audit"])


@router.get("")
def audit_log(
    action: str | None = Query(default=None, max_length=120),
    outcome: str | None = Query(default=None, max_length=30),
    actor: str | None = Query(default=None, max_length=80),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    base = select(AuditLog).where(AuditLog.organization_id == admin.organization_id)
    if action:
        base = base.where(AuditLog.action.like(f"{action}%"))
    if outcome:
        base = base.where(AuditLog.outcome == outcome)
    if actor:
        base = base.where(AuditLog.actor_id == actor)
    if q:
        term = f"%{q}%"
        base = base.where(
            AuditLog.action.like(term)
            | AuditLog.resource_id.like(term)
            | AuditLog.details_json.like(term)
        )
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(base.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)).all()
    return {
        "total": int(total or 0),
        "offset": offset,
        "items": [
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
        ],
    }
