from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal, require_principal
from app.persistence.models import Conversation, Document, TeamMember
from app.rag.parsing import extract_text
from app.rag.service import DocumentService
from app.security.audit import record_audit

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])


class IngestDocumentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    content: str = Field(min_length=1, max_length=2_000_000)
    source_uri: str | None = Field(default=None, max_length=500)
    source_type: str = Field(default="upload", max_length=40)
    metadata: dict[str, Any] = Field(default_factory=dict)
    scope: str = Field(default="organization", pattern="^(organization|user|conversation)$")
    conversation_id: str | None = Field(default=None, max_length=36)
    external_access: bool = False
    folder_path: str = Field(default="company", min_length=1, max_length=300)
    allowed_user_ids: list[str] = Field(default_factory=list, max_length=500)
    allowed_team_ids: list[str] = Field(default_factory=list, max_length=500)


class SearchKnowledgeRequest(BaseModel):
    query: str = Field(min_length=1, max_length=10_000)
    limit: int = Field(default=5, ge=1, le=20)
    conversation_id: str | None = Field(default=None, max_length=36)


class ReindexDocumentRequest(BaseModel):
    pass


def get_db(request: Request):
    yield from request.app.state.database.sessions()


def get_service(request: Request) -> DocumentService:
    return request.app.state.documents


@router.post("/documents", status_code=201)
def ingest_document(
    body: IngestDocumentRequest,
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    if body.scope == "organization" and principal.role == "external_customer":
        raise HTTPException(
            status_code=403, detail="External users cannot create organization documents."
        )
    if body.external_access and principal.role not in {"admin", "internal_member"}:
        raise HTTPException(
            status_code=403, detail="Only internal users can publish external knowledge."
        )
    if body.scope == "conversation" and not body.conversation_id:
        raise HTTPException(
            status_code=422, detail="conversation_id is required for conversation scope."
        )
    if body.scope == "conversation":
        conversation = db.scalar(
            select(Conversation).where(
                Conversation.id == body.conversation_id,
                Conversation.organization_id == principal.organization_id,
                Conversation.owner_id == principal.user_id,
                Conversation.workspace == principal.workspace,
            )
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
    try:
        document = service.ingest(
            db,
            organization_id=principal.organization_id,
            owner_id=principal.user_id,
            workspace=principal.workspace,
            title=body.title,
            content=body.content,
            scope=body.scope,
            conversation_id=body.conversation_id,
            external_access=body.external_access,
            folder_path=body.folder_path,
            allowed_user_ids=body.allowed_user_ids,
            allowed_team_ids=body.allowed_team_ids,
            source_uri=body.source_uri,
            source_type=body.source_type,
            metadata_value=body.metadata,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    record_audit(
        db,
        principal,
        action="document.ingest",
        resource_type="document",
        resource_id=document.id,
        outcome="success",
        details={"title": document.title},
    )
    db.commit()
    return {
        "id": document.id,
        "title": document.title,
        "version": document.version,
        "status": document.status,
        "content_hash": document.content_hash,
    }


@router.get("/documents")
def list_documents(
    principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    documents = db.scalars(
        select(Document)
        .where(
            Document.organization_id == principal.organization_id,
            Document.deleted_at.is_(None),
            Document.status.in_(
                ("indexed", "indexed_local_fallback", "ready", "ready_local_index")
            ),
        )
        .order_by(Document.updated_at.desc())
    ).all()
    visible_documents = [
        item
        for item in documents
        if (
            item.scope == "organization"
            and (principal.role != "external_customer" or item.external_access)
        )
        or (
            item.scope != "organization"
            and item.owner_id == principal.user_id
            and item.workspace == principal.workspace
        )
    ]
    return {
        "items": [
            {
                "id": item.id,
                "title": item.title,
                "version": item.version,
                "status": item.status,
                "source_type": item.source_type,
                "scope": item.scope,
                "external_access": item.external_access,
                "folder_path": item.folder_path,
            }
            for item in visible_documents
        ]
    }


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
        workspace=principal.workspace,
        query=body.query,
        limit=body.limit,
        conversation_id=body.conversation_id,
        is_external_user=principal.role == "external_customer",
        team_ids=set(
            db.scalars(
                select(TeamMember.team_id).where(TeamMember.user_id == principal.user_id)
            ).all()
        ),
    )
    return result.as_dict()


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    if not service.delete(db, document_id=document_id, organization_id=principal.organization_id):
        record_audit(
            db,
            principal,
            action="document.delete",
            resource_type="document",
            resource_id=document_id,
            outcome="not_found",
        )
        db.commit()
        raise HTTPException(status_code=404, detail="Document not found.")
    record_audit(
        db,
        principal,
        action="document.delete",
        resource_type="document",
        resource_id=document_id,
        outcome="success",
    )
    db.commit()


@router.post("/documents/upload", status_code=201)
async def upload_user_or_conversation_document(
    request: Request,
    file: UploadFile = File(...),
    scope: str = Form("user"),
    conversation_id: str | None = Form(None),
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit.")
    if scope == "conversation" and not conversation_id:
        raise HTTPException(
            status_code=422, detail="conversation_id is required for conversation scope."
        )
    if scope == "organization" and principal.role not in {"admin", "internal_member"}:
        raise HTTPException(
            status_code=403, detail="Only internal members can upload organization documents."
        )

    try:
        text, source_type = extract_text(file.filename or "document.txt", content)
        document = service.ingest(
            db,
            organization_id=principal.organization_id,
            owner_id=principal.user_id,
            workspace=principal.workspace,
            title=file.filename or "Uploaded document",
            content=text,
            scope=scope,
            conversation_id=conversation_id,
            external_access=False,
            folder_path="user_uploads" if scope != "conversation" else "conversations",
            source_uri=f"upload://{file.filename}",
            source_type=source_type,
        )
    except (UnicodeDecodeError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    record_audit(
        db,
        principal,
        action="document.upload",
        resource_type="document",
        resource_id=document.id,
        outcome="success",
        details={"title": document.title, "scope": document.scope},
    )
    db.commit()
    return {
        "id": document.id,
        "title": document.title,
        "status": document.status,
        "scope": document.scope,
        "conversation_id": document.conversation_id,
    }


@router.post("/documents/{document_id}/reindex")
def reindex_document(
    document_id: str,
    _: ReindexDocumentRequest,
    principal: Principal = Depends(require_principal),
    service: DocumentService = Depends(get_service),
    db: Session = Depends(get_db),
):
    document = service.reindex(
        db, document_id=document_id, organization_id=principal.organization_id
    )
    if document is None or document.workspace != principal.workspace:
        raise HTTPException(status_code=404, detail="Document not found.")
    db.commit()
    return {"id": document.id, "status": document.status, "version": document.version}
