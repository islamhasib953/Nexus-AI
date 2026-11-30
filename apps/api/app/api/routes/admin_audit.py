"""Admin audit-log read API.

Mounted through app.api.routes.accounts (which supplies the /api/v1 prefix). If this
router is ever registered directly in main.py instead, add prefix="/api/v1" there.
"""

import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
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
    limit: int = Query(default=50, ge=1, le=200),
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = (
        select(AuditLog)
        .where(AuditLog.organization_id == admin.organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    )
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    rows = db.scalars(stmt).all()
    return {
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
        ]
    }
