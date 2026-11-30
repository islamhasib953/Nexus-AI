"""Approval lifecycle: create (from the gate), confirm, approve, decline, execute, audit."""

import contextvars
import hashlib
import hmac
import json
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.config import get_settings
from app.core.roles import STAFF_ROLES, workspace_for_role
from app.persistence.models import Approval, Conversation, Message, User
from app.policy import engine
from app.policy.engine import REST_PREFIX, TOOL_PREFIX, Decision
from app.policy.models import ApprovalExecution
from app.retail.tools import ToolDenied, ToolError
from app.security.audit import record_audit

_bypass: contextvars.ContextVar[tuple | None] = contextvars.ContextVar(
    "policy_bypass", default=None
)
OPEN_STATUSES = ("pending", "confirmed")


def _canon(value) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def bypass_active(kind: str, name: str, args: dict) -> bool:
    """True only while the approvals endpoint runs this exact stored call."""
    return _bypass.get() == (kind, name, _canon(args))


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def sign(approval: Approval, payload: dict) -> str:
    body = f"{approval.id}|{approval.requested_by}|{approval.organization_id}|{_canon(payload)}"
    key = get_settings().dev_auth_secret.encode()
    return hmac.new(key, body.encode(), hashlib.sha256).hexdigest()


def read_payload(approval: Approval) -> dict | None:
    """The stored payload, or None when it does not match its signature."""
    try:
        data = json.loads(approval.payload)
        sig = data.pop("sig", "")
    except (ValueError, AttributeError):
        return None
    return data if hmac.compare_digest(sig, sign(approval, data)) else None


def is_policy_approval(approval: Approval) -> bool:
    return approval.action_type.startswith((TOOL_PREFIX, REST_PREFIX))


def _principal_for(user: User) -> Principal:
    return Principal(user.id, user.organization_id, user.role, workspace_for_role(user.role))


def approvers_for(payload: dict) -> list[str]:
    return [r for r in payload.get("approver_roles", []) if r in STAFF_ROLES]


def apply_decision(db, principal, kind, name, args, decision: Decision | None) -> dict | None:
    if decision is None or decision.mode == "auto":
        return None
    if decision.mode == "deny":
        engine.audit_denied(db, principal, kind, name, decision)
        db.flush()
        message = f"Blocked by policy: {decision.reason}"
        if kind == "tool":
            raise ToolError(message)
        raise HTTPException(status_code=403, detail=message)
    approval = create_approval(db, principal, kind, name, args, decision)
    payload = json.loads(approval.payload)
    return approval_required(approval, payload)


def create_approval(db: Session, principal, kind, name, args, decision: Decision) -> Approval:
    prefix = TOOL_PREFIX if kind == "tool" else REST_PREFIX
    open_rows = db.scalars(
        select(Approval).where(
            Approval.requested_by == principal.user_id,
            Approval.action_type == f"{prefix}{name}",
            Approval.status.in_(OPEN_STATUSES),
        )
    ).all()
    for row in open_rows:
        stored = read_payload(row)
        if (
            stored
            and stored.get("args") == json.loads(_canon(args))
            and stored.get("mode") == decision.mode
            and stored.get("rule_id") == decision.rule_id
            and (aware(row.expires_at) > datetime.now(UTC))
        ):
            return row
    run = engine.current_run(db, principal) if kind == "tool" else None
    approval = Approval(
        run_id=run.id if run else None,
        organization_id=principal.organization_id,
        requested_by=principal.user_id,
        status="pending",
        action_type=f"{prefix}{name}",
        payload="{}",
        expires_at=engine.new_expiry(),
    )
    db.add(approval)
    db.flush()
    payload = {
        "kind": kind,
        "name": name,
        "args": json.loads(_canon(args)),
        "action": decision.action,
        "risk": decision.risk,
        "mode": decision.mode,
        "rule_id": decision.rule_id,
        "threshold": decision.threshold,
        "amount": decision.amount,
        "currency": decision.currency,
        "approver_roles": decision.approver_roles,
        "allow_self_approval": decision.allow_self_approval,
        "summary": decision.summary,
        "reason": decision.reason,
        "conversation_id": run.conversation_id if run else None,
        "requester_role": principal.role,
    }
    approval.payload = json.dumps({**payload, "sig": sign(approval, payload)})
    record_audit(
        db,
        principal,
        action="approval.requested",
        resource_type="approval",
        resource_id=approval.id,
        outcome="pending",
        details={
            "name": name,
            "action": decision.action,
            "mode": decision.mode,
            "amount": decision.amount,
            "currency": decision.currency,
            "summary": decision.summary,
        },
    )
    from app.admin_settings.service import email_stub

    email_stub(db, principal.organization_id, approval.id, payload)
    db.flush()
    return approval


def approval_required(approval: Approval, payload: dict) -> dict:
    mode = payload["mode"]
    who = {
        "confirm": "you confirm it",
        "staff_approval": "a staff approver ("
        + ", ".join(approvers_for(payload))
        + ") approves it",
        "confirm_staff": "you confirm it and then a staff approver approves it",
    }.get(mode, "it is approved")
    return {
        "status": "approval_required",
        "approval_id": approval.id,
        "action": payload["action"],
        "summary": payload["summary"],
        "amount": payload["amount"],
        "currency": payload["currency"],
        "threshold": payload["threshold"],
        "mode": mode,
        "expires_at": aware(approval.expires_at).isoformat(),
        "message": (
            f"Not done yet. {payload['summary']} needs approval: it runs only after {who}. "
            f"Approval {approval.id}, valid 30 minutes."
        ),
    }


# ---- decisions ---------------------------------------------------------------------------------


def may_act(principal: Principal, approval: Approval, payload: dict) -> str | None:
    """'requester', 'approver' or None for who this principal is to this approval."""
    mine = approval.requested_by == principal.user_id
    mode = payload["mode"]
    approver_ok = principal.workspace == "internal" and principal.role in approvers_for(payload)
    if mode == "confirm":
        return "requester" if mine else None
    if mode == "staff_approval":
        if approver_ok and (not mine or payload.get("allow_self_approval")):
            return "approver"
        return "requester" if mine else None
    if mode == "confirm_staff":
        if approval.status == "confirmed" and approver_ok:
            if not mine or payload.get("allow_self_approval"):
                return "approver"
        return "requester" if mine else ("approver" if approver_ok else None)
    return None


def needed_stage(approval: Approval, payload: dict) -> str:
    """Who must approve next: the requester confirms, or a named staff approver decides."""
    mode = payload["mode"]
    if mode == "confirm" or (mode == "confirm_staff" and approval.status == "pending"):
        return "requester"
    return "approver"


def _audit(db, principal, approval, action, outcome, details=None):
    record_audit(
        db,
        principal,
        action=action,
        resource_type="approval",
        resource_id=approval.id,
        outcome=outcome,
        details=details or {},
    )


def _append_message(db, payload: dict, content: str, meta: dict) -> None:
    conversation = db.get(Conversation, payload.get("conversation_id") or "")
    if conversation is None:
        return
    db.add(Message(conversation_id=conversation.id, role="assistant", content=content, meta=meta))
    conversation.updated_at = datetime.now(UTC)


def _fail(db, principal, approval, status: str, code: int, reason: str, extra=None):
    approval.status = status
    approval.decided_by = principal.user_id
    approval.decided_at = datetime.now(UTC)
    _audit(
        db, principal, approval, f"approval.{status}", status, {"reason": reason, **(extra or {})}
    )
    db.commit()
    raise HTTPException(
        status_code=code, detail={"status": status, "reason": reason, **(extra or {})}
    )


def _replay(db, approval, payload):
    row = db.get(ApprovalExecution, approval.id)
    return {
        "status": approval.status,
        "replay": True,
        "approval_id": approval.id,
        "result": row.result if row else None,
    }


def decide(db: Session, request, principal: Principal, approval_id: str, verb: str) -> dict:
    approval = db.get(Approval, approval_id)
    if approval is None or approval.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="Approval not found.")
    payload = read_payload(approval)
    if payload is None:
        _fail(
            db,
            principal,
            approval,
            "invalid",
            409,
            "The stored request failed its integrity check.",
        )
    role = may_act(principal, approval, payload)
    if role is None:
        _audit(db, principal, approval, "approval.refused", "denied", {"verb": verb})
        db.commit()
        raise HTTPException(status_code=403, detail="You cannot decide this approval.")
    if verb == "approve" and role != needed_stage(approval, payload):
        _audit(db, principal, approval, "approval.refused", "denied", {"verb": verb})
        db.commit()
        raise HTTPException(status_code=403, detail="You cannot approve this request.")
    now = datetime.now(UTC)
    if approval.status in OPEN_STATUSES and aware(approval.expires_at) <= now:
        _fail(db, principal, approval, "expired", 409, "The approval expired.")
    if verb == "approve" and approval.status in ("approved", "failed"):
        return _replay(db, approval, payload)
    if approval.status not in OPEN_STATUSES:
        raise HTTPException(
            status_code=409, detail={"status": approval.status, "reason": "Not pending."}
        )
    if verb == "decline":
        approval.status = "declined"
        approval.decided_by = principal.user_id
        approval.decided_at = now
        _audit(db, principal, approval, "approval.declined", "declined", {"as": role})
        _append_message(
            db,
            payload,
            f"Declined. Nothing was done: {payload['summary']}.",
            {"approval_id": approval.id, "status": "declined"},
        )
        db.commit()
        return {"status": "declined", "approval_id": approval.id}
    if payload["mode"] == "confirm_staff" and approval.status == "pending":
        self_ok = payload.get("allow_self_approval") and principal.role in approvers_for(payload)
        if not self_ok:
            approval.status = "confirmed"
            approval.decided_by = principal.user_id
            approval.decided_at = now
            _audit(db, principal, approval, "approval.confirmed", "confirmed")
            db.commit()
            return {"status": "confirmed", "approval_id": approval.id, "awaiting": "staff_approval"}
    return _execute(db, request, principal, approval, payload)


def _execute(db: Session, request, approver: Principal, approval: Approval, payload: dict) -> dict:
    claimed = db.execute(
        update(Approval)
        .where(Approval.id == approval.id, Approval.status.in_(OPEN_STATUSES))
        .values(status="executing")
    )
    db.commit()
    if claimed.rowcount != 1:
        db.refresh(approval)
        return _replay(db, approval, payload)
    db.refresh(approval)
    user = db.get(User, approval.requested_by)
    if user is None or not user.is_active or user.organization_id != approval.organization_id:
        _fail(db, approver, approval, "invalid", 409, "The requesting account is no longer active.")
    requester = _principal_for(user)
    kind, name, args = payload["kind"], payload["name"], payload["args"]
    try:
        if kind == "tool":
            result, content = _run_tool(db, requester, approval, payload, name, args)
        else:
            result, content = _run_rest(db, request, requester, payload, name, args)
        status = "approved"
    except HTTPException as error:
        if error.status_code in (409, 403) and isinstance(error.detail, dict):
            _fail(
                db,
                approver,
                approval,
                "invalid",
                409,
                error.detail.get("reason", "Changed."),
                {k: v for k, v in error.detail.items() if k not in ("status", "reason")},
            )
        result, content, status = (
            {"error": str(error.detail)},
            f"It could not be done: {error.detail}",
            "failed",
        )
    except (ToolError, ToolDenied) as error:
        result, content, status = {"error": str(error)}, f"It could not be done: {error}", "failed"
    except Exception:  # never leave an approval stuck in "executing"
        db.rollback()
        approval = db.get(Approval, approval.id)
        result, content, status = {"error": "Unexpected error."}, "It could not be done.", "failed"
    db.add(
        ApprovalExecution(
            approval_id=approval.id,
            status=status,
            result=result,
            conversation_id=payload.get("conversation_id"),
        )
    )
    approval.status = status
    approval.decided_by = approver.user_id
    approval.decided_at = datetime.now(UTC)
    _audit(
        db,
        approver,
        approval,
        f"approval.{'executed' if status == 'approved' else 'failed'}",
        status,
        {"name": name, "as_user": requester.user_id, "summary": payload["summary"]},
    )
    _append_message(
        db,
        payload,
        (f"Approved. {content}" if status == "approved" else content),
        {
            "approval_id": approval.id,
            "status": status,
            "tool_results": [{"tool": name, "ok": status == "approved", "data": result}],
        },
    )
    db.commit()
    return {"status": status, "approval_id": approval.id, "result": result}


def _run_tool(db, requester, approval, payload, name, args):
    from app.memory import tools as memory_tools

    tool = memory_tools.all_tools().get(name)
    if tool is None or requester.role not in tool.roles:
        raise HTTPException(
            status_code=409,
            detail={
                "status": "invalid",
                "reason": "The requester's role can no longer use this tool.",
            },
        )
    checks = engine.assess(db, requester, name, args)
    now = engine.strongest(
        [engine.decide(db, requester.organization_id, requester.role, c) for c in checks]
    )
    if now.mode == "deny":
        raise HTTPException(
            status_code=409,
            detail={"status": "invalid", "reason": f"Policy now blocks this: {now.reason}"},
        )
    changed = now.amount != payload["amount"] or now.currency != payload["currency"]
    if changed and payload["amount"] is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "status": "invalid",
                "reason": "The amount changed since the request. Ask again to see the new price.",
                "was": {"amount": payload["amount"], "currency": payload["currency"]},
                "now": {"amount": now.amount, "currency": now.currency},
            },
        )
    if now.mode != "auto" and now.mode != payload["mode"]:
        raise HTTPException(
            status_code=409,
            detail={
                "status": "invalid",
                "reason": "The policy changed since the request. Ask again.",
            },
        )
    token = _bypass.set(("tool", name, _canon(args)))
    try:
        with db.begin_nested():
            result = memory_tools.execute_tool(db, requester, name, args)
    finally:
        _bypass.reset(token)
    return result, str(result.get("message") or payload["summary"])


def _run_rest(db, request, requester, payload, name, args):
    from app.policy import rest_actions

    executor = rest_actions.EXECUTORS.get(name)
    if executor is None or requester.role not in rest_actions.ROLES[name]:
        raise HTTPException(
            status_code=409,
            detail={
                "status": "invalid",
                "reason": "The requester can no longer perform this action.",
            },
        )
    with db.begin_nested():
        result = executor(request, db, requester, args)
    return result, f"Done: {payload['summary']}."
