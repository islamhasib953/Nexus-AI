"""REST actions that go through the policy gate, and how an approved one is executed.

`enforce_policy(action)` is a FastAPI dependency. A gated call answers 202 with
{status: "approval_required", approval_id, ...}. When the approval is granted, the approvals
endpoint calls the executor below with the stored (never client-supplied) parameters, as the
original requester.
"""

import json
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

from app.core.auth import Principal, require_principal
from app.policy import engine, service
from app.policy.engine import Check


class ApprovalRequired(Exception):
    def __init__(self, body: dict) -> None:
        self.body = body


ROLES: dict[str, frozenset[str]] = {
    "user_role_change": frozenset({"admin"}),
    "user_deactivate": frozenset({"admin"}),
    "user_reactivate": frozenset({"admin"}),
    "knowledge_edit": frozenset({"admin"}),
    "knowledge_reindex": frozenset({"admin"}),
    "knowledge_delete": frozenset({"admin"}),
    "policy_edit": frozenset({"admin"}),
    "admin_settings_edit": frozenset({"admin"}),
}


def _role_change(request, db, principal, params):
    from app.api.routes import accounts

    out = accounts.change_role(
        params["path"]["user_id"], accounts.RoleChange(**params["body"]), principal, db
    )
    return json.loads(json.dumps(out, default=str))


def _status(request, db, principal, params):
    from app.api.routes import accounts

    out = accounts.set_user_status(
        params["path"]["user_id"], accounts.StatusChange(**params["body"]), principal, db
    )
    return json.loads(json.dumps(out, default=str))


def _knowledge(edit: bool):
    def run(request, db, principal, params):
        from app.api.routes import admin_knowledge

        doc_id = params["path"]["document_id"]
        service_ = request.app.state.documents
        if edit:
            body = admin_knowledge.KnowledgeEdit(**params["body"])
            out = admin_knowledge.admin_edit_document(doc_id, body, principal, service_, db)
        else:
            out = admin_knowledge.admin_reindex_document(doc_id, principal, service_, db)
        return json.loads(json.dumps(out, default=str))

    return run


def _knowledge_delete(request, db, principal, params):
    from app.api.routes import knowledge

    knowledge.admin_delete(
        params["path"]["document_id"], principal, request.app.state.documents, db
    )
    return {"deleted": params["path"]["document_id"]}


def _policy(request, db, principal, params):
    from app.api.routes import admin_policy

    return admin_policy.apply_policy(db, principal, admin_policy.PolicyBody(**params["body"]))


def _agent_settings(request, db, principal, params):
    from app.api.routes import admin_settings

    return admin_settings.apply_settings(
        db, principal, admin_settings.AgentSettingsBody(**params["body"])
    )


def _target_user(db, params):
    """The user a gated account action targets, or None when there is no such row."""
    from app.persistence.models import User

    return db.get(User, str(params["path"].get("user_id", "")))


def _target_document(db, params):
    """The shared document a gated knowledge action targets, or None."""
    from app.persistence.models import Document

    document = db.get(Document, str(params["path"].get("document_id", "")))
    if document is None or document.deleted_at is not None or document.scope.startswith("private:"):
        return None
    return document


# Actions whose target row must belong to the caller's organization before an approval exists.
# A missing target is left to the route and the executor, which answer 404 as before.
TARGETS: dict[str, Callable] = {
    "user_role_change": _target_user,
    "user_deactivate": _target_user,
    "user_reactivate": _target_user,
    "knowledge_edit": _target_document,
    "knowledge_reindex": _target_document,
    "knowledge_delete": _target_document,
}

EXECUTORS: dict[str, Callable] = {
    "user_role_change": _role_change,
    "user_deactivate": _status,
    "user_reactivate": _status,
    "knowledge_edit": _knowledge(True),
    "knowledge_reindex": _knowledge(False),
    "knowledge_delete": _knowledge_delete,
    "policy_edit": _policy,
    "admin_settings_edit": _agent_settings,
}


def enforce_policy(
    action: str | Callable[[dict], str], summary: Callable[[dict], str] | None = None
):
    """Dependency factory. `action` may be a function of {path, body} for body-dependent actions."""

    async def dependency(request: Request, principal: Principal = Depends(require_principal)):
        body = None
        if request.method in ("POST", "PUT", "PATCH"):
            try:
                body = await request.json()
            except ValueError:
                body = None
        params = {"path": dict(request.path_params), "body": body or {}}
        if body is not None and not isinstance(body, dict):
            # A gated route must see the same JSON object the gate inspected. A list or a
            # scalar body would leave the gate with nothing to store, so refuse it here.
            raise HTTPException(status_code=422, detail="The request body must be a JSON object.")
        name = action(params) if callable(action) else action
        if principal.role not in ROLES[name]:
            raise HTTPException(status_code=403, detail="You do not have access to this action.")
        text = summary(params) if summary else name.replace("_", " ")
        check = Check(name, None, "", text)
        with request.app.state.database.session_factory() as db:
            resolve = TARGETS.get(name)
            if resolve is not None:
                target = resolve(db, params)
                if target is not None and target.organization_id != principal.organization_id:
                    # Never open an approval for another organization's row.
                    raise HTTPException(status_code=404, detail="Not found.")
            decision = engine.decide(db, principal.organization_id, principal.role, check)
            out = service.apply_decision(db, principal, "rest", name, params, decision)
            db.commit()
        if out is not None:
            raise ApprovalRequired(out)

    return dependency


class _Unused(BaseModel):
    pass
