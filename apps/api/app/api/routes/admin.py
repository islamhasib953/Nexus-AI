import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import Principal, require_principal
from app.persistence.models import Conversation, Document, ModelUsage, Team, TeamMember, User
from app.rag.parsing import extract_text
from app.security.audit import record_audit

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


class UserUpdateRequest(BaseModel):
    role: str | None = Field(
        default=None, pattern="^(admin|internal_member|external_customer|knowledge_manager)$"
    )
    status: str | None = Field(default=None, pattern="^(active|disabled)$")


class DocumentAccessRequest(BaseModel):
    folder_path: str = Field(min_length=1, max_length=300)
    external_access: bool = False
    allowed_user_ids: list[str] = Field(default_factory=list, max_length=500)
    allowed_team_ids: list[str] = Field(default_factory=list, max_length=500)


class TeamRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class TeamMemberRequest(BaseModel):
    user_id: str


def db_session(request: Request):
    yield from request.app.state.database.sessions()


def require_admin(principal: Principal = Depends(require_principal)) -> Principal:
    if principal.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return principal


def user_payload(user: User) -> dict[str, object]:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "organization_id": user.organization_id,
        "role": user.role,
        "workspace": user.workspace,
        "status": user.status,
        "created_at": user.created_at.isoformat(),
    }


@router.get("/users")
def list_users(
    principal: Principal = Depends(require_admin), db: Session = Depends(db_session)
) -> dict[str, object]:
    users = db.scalars(
        select(User)
        .where(User.organization_id == principal.organization_id)
        .order_by(User.created_at)
    ).all()
    return {"items": [user_payload(user) for user in users]}


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    body: UserUpdateRequest,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(db_session),
) -> dict[str, object]:
    user = db.scalar(
        select(User).where(User.id == user_id, User.organization_id == principal.organization_id)
    )
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == principal.user_id and (
        body.status == "disabled"
        or body.role in {"internal_member", "external_customer", "knowledge_manager"}
    ):
        raise HTTPException(
            status_code=422,
            detail="An administrator cannot disable or demote their own account.",
        )
    if body.role is not None:
        user.role = body.role
        user.workspace = (
            "internal"
            if body.role in {"admin", "internal_member", "knowledge_manager"}
            else "customer"
        )
    if body.status is not None:
        user.status = body.status
    record_audit(
        db,
        principal,
        action="user.update",
        resource_type="user",
        resource_id=user.id,
        outcome="success",
    )
    db.commit()
    return user_payload(user)


@router.get("/knowledge/documents")
def list_company_documents(
    principal: Principal = Depends(require_admin), db: Session = Depends(db_session)
) -> dict[str, object]:
    documents = db.scalars(
        select(Document).where(
            Document.organization_id == principal.organization_id,
            Document.deleted_at.is_(None),
        )
    ).all()
    return {
        "items": [
            {
                "id": document.id,
                "title": document.title,
                "folder_path": document.folder_path,
                "scope": document.scope,
                "external_access": document.external_access,
                "allowed_user_ids": json.loads(document.allowed_user_ids_json or "[]"),
                "allowed_team_ids": json.loads(document.allowed_team_ids_json or "[]"),
                "status": document.status,
            }
            for document in documents
        ]
    }


@router.patch("/knowledge/documents/{document_id}/access")
def update_document_access(
    document_id: str,
    body: DocumentAccessRequest,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(db_session),
) -> dict[str, object]:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == principal.organization_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    document.folder_path = body.folder_path
    document.external_access = body.external_access
    document.allowed_user_ids_json = json.dumps(body.allowed_user_ids)
    document.allowed_team_ids_json = json.dumps(body.allowed_team_ids)
    record_audit(
        db,
        principal,
        action="document.access.update",
        resource_type="document",
        resource_id=document.id,
        outcome="success",
    )
    db.commit()
    return {
        "id": document.id,
        "folder_path": document.folder_path,
        "external_access": document.external_access,
        "allowed_user_ids": body.allowed_user_ids,
        "allowed_team_ids": body.allowed_team_ids,
    }


@router.get("/teams")
def list_teams(
    principal: Principal = Depends(require_admin), db: Session = Depends(db_session)
) -> dict[str, object]:
    teams = db.scalars(select(Team).where(Team.organization_id == principal.organization_id)).all()
    return {
        "items": [
            {
                "id": team.id,
                "name": team.name,
                "member_ids": list(
                    db.scalars(
                        select(TeamMember.user_id).where(TeamMember.team_id == team.id)
                    ).all()
                ),
            }
            for team in teams
        ]
    }


@router.post("/teams", status_code=201)
def create_team(
    body: TeamRequest,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(db_session),
) -> dict[str, object]:
    team = Team(organization_id=principal.organization_id, name=body.name.strip())
    db.add(team)
    db.commit()
    return {"id": team.id, "name": team.name, "member_ids": []}


@router.post("/teams/{team_id}/members", status_code=201)
def add_team_member(
    team_id: str,
    body: TeamMemberRequest,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(db_session),
) -> dict[str, object]:
    team = db.scalar(
        select(Team).where(Team.id == team_id, Team.organization_id == principal.organization_id)
    )
    user = db.scalar(
        select(User).where(
            User.id == body.user_id, User.organization_id == principal.organization_id
        )
    )
    if team is None or user is None:
        raise HTTPException(status_code=404, detail="Team or user not found.")
    existing = db.scalar(
        select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == body.user_id)
    )
    if existing is None:
        db.add(TeamMember(team_id=team_id, user_id=body.user_id))
        db.commit()
    return {"team_id": team_id, "user_id": body.user_id, "status": "active"}


@router.delete("/teams/{team_id}/members/{user_id}", status_code=204)
def remove_team_member(
    team_id: str,
    user_id: str,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(db_session),
) -> None:
    team = db.scalar(
        select(Team).where(Team.id == team_id, Team.organization_id == principal.organization_id)
    )
    membership = db.scalar(
        select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == user_id)
    )
    if team is None or membership is None:
        raise HTTPException(status_code=404, detail="Team membership not found.")
    db.delete(membership)
    record_audit(
        db,
        principal,
        action="team.member.remove",
        resource_type="team",
        resource_id=team_id,
        outcome="success",
    )
    db.commit()


@router.post("/knowledge/documents/upload", status_code=201)
async def upload_company_document(
    request: Request,
    file: UploadFile = File(...),
    folder_path: str = Form("company"),
    external_access: bool = Form(False),
    allowed_team_ids: str = Form(""),
    principal: Principal = Depends(require_admin),
    db: Session = Depends(db_session),
) -> dict[str, object]:
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit.")
    try:
        text, source_type = extract_text(file.filename or "document.txt", content)
        document = request.app.state.documents.ingest(
            db,
            organization_id=principal.organization_id,
            owner_id=principal.user_id,
            workspace="internal",
            title=file.filename or "Uploaded document",
            content=text,
            source_type=source_type,
            folder_path=folder_path,
            external_access=external_access,
            allowed_team_ids=[item for item in allowed_team_ids.split(",") if item],
            source_uri=f"upload://{file.filename}",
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
    )
    db.commit()
    return {
        "id": document.id,
        "title": document.title,
        "folder_path": document.folder_path,
        "status": document.status,
    }


@router.get("/analytics")
def get_admin_analytics(
    principal: Principal = Depends(require_admin),
    db: Session = Depends(db_session),
) -> dict[str, object]:
    users = list(
        db.scalars(select(User).where(User.organization_id == principal.organization_id)).all()
    )
    total_users = len(users)
    users_by_role: dict[str, int] = {}
    for u in users:
        users_by_role[u.role] = users_by_role.get(u.role, 0) + 1

    total_conversations = (
        db.scalar(
            select(func.count(Conversation.id)).where(
                Conversation.organization_id == principal.organization_id
            )
        )
        or 0
    )

    total_documents = (
        db.scalar(
            select(func.count(Document.id)).where(
                Document.organization_id == principal.organization_id
            )
        )
        or 0
    )

    total_input = (
        db.scalar(
            select(func.sum(ModelUsage.input_tokens)).where(
                ModelUsage.organization_id == principal.organization_id
            )
        )
        or 0
    )

    total_output = (
        db.scalar(
            select(func.sum(ModelUsage.output_tokens)).where(
                ModelUsage.organization_id == principal.organization_id
            )
        )
        or 0
    )

    return {
        "total_users": total_users,
        "users_by_role": users_by_role,
        "total_conversations": total_conversations,
        "total_documents": total_documents,
        "token_usage": {
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "total_tokens": total_input + total_output,
        },
    }
