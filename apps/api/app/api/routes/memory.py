"""User-visible memory: see, delete one, clear all. Only the signed-in user's own items."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.auth import Principal, require_principal
from app.memory import items
from app.memory.personal import forget_user_memory
from app.security.audit import record_audit

router = APIRouter(prefix="/api/v1/memory", tags=["memory"])


def get_db(request: Request):
    yield from request.app.state.database.sessions()


@router.get("/items")
def list_items(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    rows = items.live_items(db, principal.user_id)
    return {
        "items": [
            {
                "id": r.id,
                "text": r.text,
                "kind": r.kind,
                "source_type": r.source_type,
                "source_ref": r.source_ref,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in rows
        ]
    }


@router.delete("/items/{item_id}", status_code=204)
def delete_item(
    item_id: str, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    ok = items.forget_item(db, principal.user_id, item_id)
    record_audit(
        db,
        principal,
        action="memory.delete",
        resource_type="memory_item",
        resource_id=item_id,
        outcome="success" if ok else "not_found",
    )
    db.commit()
    if not ok:
        raise HTTPException(status_code=404, detail="Memory item not found.")


@router.delete("/items", status_code=204)
def clear_items(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    items.forget_all_items(db, principal.user_id)
    forget_user_memory(db, principal.user_id)
    record_audit(
        db,
        principal,
        action="memory.clear",
        resource_type="memory_item",
        resource_id=principal.user_id,
        outcome="success",
    )
    db.commit()
