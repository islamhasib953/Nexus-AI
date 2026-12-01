from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.accounts import require_admin
from app.core.auth import Principal, require_principal
from app.core.roles import knowledge_scopes_for
from app.persistence.models import Document
from app.policy.rest_actions import enforce_policy
from app.rag.extract import UnsupportedFile, extract_text
from app.rag.service import DocumentService, is_valid_shared_scope, workspace_for_scope
from app.security.audit import record_audit
from app.security.guard import find_secrets

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])
admin_router = APIRouter(prefix="/api/v1/admin/knowledge", tags=["admin-knowledge"])


class IngestDocumentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    content: str = Field(min_length=1, max_length=2_000_000)
    source_uri: str | None = Field(default=None, max_length=500)
    source_type: str = Field(default="upload", max_length=40)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SharedDocumentRequest(IngestDocumentRequest):
    scope: str


class SearchKnowledgeRequest(BaseModel):
    query: str = Field(min_length=1, max_length=10_000)
    limit: int = Field(default=5, ge=1, le=20)


def get_db(request: Request):
    yield from request.app.state.database.sessions()


def get_service(request: Request) -> DocumentService:
    return request.app.state.documents


def doc_payload(item: Document) -> dict[str, object]:
    return {
        "id": item.id,
        "title": item.title,
        "version": item.version,
        "status": item.status,
        "source_type": item.source_type,
        "scope": item.scope,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


def _ingest(
    db, service, principal, *, scope, title, content, source_type, source_uri=None, meta=None
):
    document = service.ingest(
        db,
        organization_id=principal.organization_id,
        owner_id=principal.user_id,
        workspace=workspace_for_scope(scope, principal.workspace),
        scope=scope,
        title=title,
        content=content,
        source_uri=source_uri,
        source_type=source_type,
        metadata_value=meta,
    )
    record_audit(
        db,
        principal,
        action="document.ingest",
        resource_type="document",
        resource_id=document.id,
        outcome="success",
        details={"title": document.title, "scope": scope},
    )
    if scope == f"private:{principal.user_id}":
        from app.memory.items import remember_file

        remember_file(db, principal.user_id, document.id, document.title, content, service.embedder)
    db.commit()
    redacted = len(find_secrets(content))
    return {
        **doc_payload(document),
        "content_hash": document.content_hash,
        "secrets_redacted": redacted,
    }


@router.post("/documents", status_code=201)
def ingest_document(
    body: IngestDocumentRequest,
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    """Private document: retrievable only by the uploading user, whatever their role."""
    return _ingest(
        db,
        service,
        principal,
        scope=f"private:{principal.user_id}",
        title=body.title,
        content=body.content,
        source_type=body.source_type,
        source_uri=body.source_uri,
        meta=body.metadata,
    )


@router.post("/upload", status_code=201)
async def upload_private_file(
    file: UploadFile = File(...),
    conversation_id: str | None = Form(default=None),
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    data = await file.read()
    try:
        text = extract_text(file.filename or "upload.txt", data)
    except UnsupportedFile as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    if not text.strip():
        raise HTTPException(status_code=422, detail="The file has no readable text.")
    return _ingest(
        db,
        service,
        principal,
        scope=f"private:{principal.user_id}",
        title=(file.filename or "upload")[:240],
        content=text,
        source_type="chat_upload",
        meta={"conversation_id": conversation_id, "filename": file.filename},
    )


@router.get("/documents")
def list_documents(
    principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    """The caller's own private files."""
    documents = db.scalars(
        select(Document)
        .where(
            Document.organization_id == principal.organization_id,
            Document.scope == f"private:{principal.user_id}",
            Document.owner_id == principal.user_id,
            Document.deleted_at.is_(None),
            Document.status.in_(["ready", "ready_local_index"]),
        )
        .order_by(Document.updated_at.desc())
    ).all()
    return {"items": [doc_payload(item) for item in documents]}


@router.post("/search")
def search_knowledge(
    body: SearchKnowledgeRequest,
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    result = service.search(
        db,
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        role=principal.role,
        scopes=knowledge_scopes_for(principal.role, principal.user_id),
        query=body.query,
        limit=body.limit,
    )
    return result.as_dict()


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    ok = service.delete(
        db,
        document_id=document_id,
        organization_id=principal.organization_id,
        owner_id=principal.user_id,
        allow_shared=False,
    )
    if ok:
        from app.memory.items import forget_by_source

        forget_by_source(db, principal.user_id, document_id)
    record_audit(
        db,
        principal,
        action="document.delete",
        resource_type="document",
        resource_id=document_id,
        outcome="success" if ok else "not_found",
    )
    db.commit()
    if not ok:
        raise HTTPException(status_code=404, detail="Document not found.")


# ---- admin: shared knowledge per audience -------------------------------------------------


@admin_router.get("")
def admin_list(admin: Principal = Depends(require_admin), db: Session = Depends(get_db)):
    documents = db.scalars(
        select(Document)
        .where(
            Document.organization_id == admin.organization_id,
            ~Document.scope.like("private:%"),
            Document.deleted_at.is_(None),
            Document.status.in_(["ready", "ready_local_index"]),
        )
        .order_by(Document.scope, Document.title)
    ).all()
    return {"items": [doc_payload(item) for item in documents]}


@admin_router.post("", status_code=201)
def admin_add_text(
    body: SharedDocumentRequest,
    admin: Principal = Depends(require_admin),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    if not is_valid_shared_scope(body.scope):
        raise HTTPException(status_code=422, detail="Unknown knowledge audience.")
    return _ingest(
        db,
        service,
        admin,
        scope=body.scope,
        title=body.title,
        content=body.content,
        source_type="admin_text",
        source_uri=body.source_uri,
        meta=body.metadata,
    )


@admin_router.post("/upload", status_code=201)
async def admin_upload(
    scope: str = Form(...),
    file: UploadFile = File(...),
    admin: Principal = Depends(require_admin),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    if not is_valid_shared_scope(scope):
        raise HTTPException(status_code=422, detail="Unknown knowledge audience.")
    data = await file.read()
    try:
        text = extract_text(file.filename or "upload.txt", data)
    except UnsupportedFile as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    if not text.strip():
        raise HTTPException(status_code=422, detail="The file has no readable text.")
    return _ingest(
        db,
        service,
        admin,
        scope=scope,
        title=(file.filename or "upload")[:240],
        content=text,
        source_type="admin_upload",
        meta={"filename": file.filename},
    )


@admin_router.delete(
    "/{document_id}", status_code=204, dependencies=[Depends(enforce_policy("knowledge_delete"))]
)
def admin_delete(
    document_id: str,
    admin: Principal = Depends(require_admin),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    ok = service.delete(
        db,
        document_id=document_id,
        organization_id=admin.organization_id,
        owner_id=admin.user_id,
        allow_shared=True,
    )
    record_audit(
        db,
        admin,
        action="document.delete",
        resource_type="document",
        resource_id=document_id,
        outcome="success" if ok else "not_found",
    )
    db.commit()
    if not ok:
        raise HTTPException(status_code=404, detail="Document not found.")
