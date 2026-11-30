"""Admin knowledge editing: read one shared document, edit it, re-index it.

Complements the list/add/upload/delete admin knowledge API in routes/knowledge.py.
Mounted through app.api.routes.accounts (which supplies the /api/v1 prefix). If this
router is ever registered directly in main.py instead, add prefix="/api/v1" there.

Edits go through DocumentService.ingest: the old version is superseded and the new
content is chunked, embedded and indexed, so an edit is always a re-index. Re-index
rebuilds the index from the stored (already sanitized and redacted) chunks.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.accounts import require_admin
from app.api.routes.knowledge import doc_payload, get_db, get_service
from app.core.auth import Principal
from app.persistence.models import Document, DocumentChunk
from app.policy.rest_actions import enforce_policy
from app.rag.service import DocumentService, workspace_for_scope
from app.security.audit import record_audit
from app.security.guard import find_secrets

router = APIRouter(prefix="/admin/knowledge", tags=["admin-knowledge"])


class KnowledgeEdit(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    content: str | None = Field(default=None, min_length=1, max_length=2_000_000)


def _shared_doc(db: Session, admin: Principal, document_id: str) -> Document:
    doc = db.get(Document, document_id)
    if (
        doc is None
        or doc.organization_id != admin.organization_id
        or doc.scope.startswith("private:")
        or doc.deleted_at is not None
    ):
        raise HTTPException(status_code=404, detail="Document not found.")
    return doc


def _stored_content(db: Session, doc: Document) -> str:
    chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc.id)
        .order_by(DocumentChunk.chunk_index)
    ).all()
    return "\n\n".join(chunk.content for chunk in chunks)


def _reingest(
    db: Session,
    service: DocumentService,
    admin: Principal,
    doc: Document,
    *,
    title: str,
    content: str,
    action: str,
) -> dict:
    document = service.ingest(
        db,
        organization_id=admin.organization_id,
        owner_id=admin.user_id,
        workspace=workspace_for_scope(doc.scope, doc.workspace),
        scope=doc.scope,
        title=title,
        content=content,
        source_uri=doc.source_uri,
        source_type=doc.source_type,
    )
    record_audit(
        db,
        admin,
        action=action,
        resource_type="document",
        resource_id=document.id,
        outcome="success",
        details={"title": document.title, "scope": document.scope, "version": document.version},
    )
    db.commit()
    return {**doc_payload(document), "secrets_redacted": len(find_secrets(content))}


@router.get("/{document_id}")
def admin_get_document(
    document_id: str,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    doc = _shared_doc(db, admin, document_id)
    return {**doc_payload(doc), "content": _stored_content(db, doc)}


@router.patch("/{document_id}", dependencies=[Depends(enforce_policy("knowledge_edit"))])
def admin_edit_document(
    document_id: str,
    body: KnowledgeEdit,
    admin: Principal = Depends(require_admin),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    doc = _shared_doc(db, admin, document_id)
    if body.title is None and body.content is None:
        raise HTTPException(status_code=422, detail="Give a new title, new content, or both.")
    content = body.content if body.content is not None else _stored_content(db, doc)
    if not content.strip():
        raise HTTPException(status_code=422, detail="The document has no readable text.")
    return _reingest(
        db,
        service,
        admin,
        doc,
        title=(body.title or doc.title).strip(),
        content=content,
        action="document.update",
    )


@router.post("/{document_id}/reindex", dependencies=[Depends(enforce_policy("knowledge_reindex"))])
def admin_reindex_document(
    document_id: str,
    admin: Principal = Depends(require_admin),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    doc = _shared_doc(db, admin, document_id)
    content = _stored_content(db, doc)
    if not content.strip():
        raise HTTPException(status_code=422, detail="The document has no readable text.")
    return _reingest(
        db, service, admin, doc, title=doc.title, content=content, action="document.reindex"
    )
