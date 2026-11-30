"""Support-desk tools plus the issue helpers shared with the customer and logistics modules.

State lives in existing tables so every role sees the same facts:
- issue status in ``order_issues.status``;
- issue notes, refund requests and decisions as audit rows (``audit_logs``), so every write is
  both history and an audit trail. Internal notes are never shown to customers.
"""

import json
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.persistence.models import AuditLog, Customer, Invoice, Order, OrderIssue
from app.retail.tools import (
    CUSTOMER_ROLES,
    TOOLS,
    RetailTool,
    ToolError,
    _get_order,
    _is_customer,
    _own_customer,
)
from app.security.audit import record_audit
from app.security.guard import redact

SETTABLE_STATUSES = {"open", "in_progress", "waiting_customer", "resolved", "closed"}
TERMINAL_STATUSES = {"resolved", "closed", "refunded", "refund_rejected"}
LOGISTICS_CATEGORIES = {"damaged", "late", "wrong_item", "missing_item", "return"}
FINANCE_CATEGORIES = {"refund", "return"}
FAST_TRACK_REFUND_EGP = 1500.0  # about 30 USD at the default rate; base currency is EGP
STAFF_ISSUE_ROLES = frozenset({"support", "logistics", "finance", "admin"})


def audit(
    db: Session,
    principal: Principal,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict,
    outcome: str = "ok",
) -> None:
    record_audit(
        db,
        principal,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details=details,
    )
    db.flush()


def clean_text(value, limit: int = 1000) -> str:
    return redact(str(value or "").strip()[:limit])


def escalated_to(db: Session, issue: OrderIssue) -> str | None:
    if issue.status != "escalated":
        return None
    row = db.scalar(
        select(AuditLog)
        .where(AuditLog.resource_id == issue.id, AuditLog.action == "issue.escalate")
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(1)
    )
    return json.loads(row.details_json).get("to") if row else None


def role_can_see(db: Session, role: str, issue: OrderIssue) -> bool:
    """Support and admin see every issue; logistics and finance see their own categories
    plus anything escalated to them (finance also sees every refund state)."""
    if role == "logistics":
        return issue.category in LOGISTICS_CATEGORIES or escalated_to(db, issue) == "logistics"
    if role == "finance":
        return (
            issue.category in FINANCE_CATEGORIES
            or issue.status.startswith("refund")
            or issue.status == "refunded"
            or escalated_to(db, issue) == "finance"
        )
    return True


def get_issue(db: Session, principal: Principal, issue_id: str) -> OrderIssue:
    """Find an issue by full id or unique prefix (8+ chars). Customers only see their own."""
    key = (issue_id or "").strip().lower()
    if len(key) < 8:
        raise ToolError("Give the issue id (at least 8 characters).")
    rows = db.scalars(select(OrderIssue).where(func.lower(OrderIssue.id).like(f"{key}%"))).all()
    if _is_customer(principal):
        mine = _own_customer(db, principal).id
        rows = [r for r in rows if r.customer_id == mine]
    rows = [r for r in rows if role_can_see(db, principal.role, r)]
    if not rows:
        raise ToolError("Issue not found.")
    if len(rows) > 1:
        raise ToolError("That id matches more than one issue; give more characters.")
    return rows[0]


def add_note(
    db: Session,
    principal: Principal,
    issue: OrderIssue,
    text: str,
    visible_to_customer: bool = False,
    action: str = "issue.note",
    extra: dict | None = None,
) -> None:
    audit(
        db,
        principal,
        action,
        "order_issue",
        issue.id,
        {
            "text": clean_text(text),
            "visible_to_customer": visible_to_customer,
            "author_role": principal.role,
            "category": issue.category,
            "status": issue.status,
            **(extra or {}),
        },
    )


def notes_for(db: Session, issue: OrderIssue, customer_view: bool) -> list[dict]:
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.resource_type == "order_issue", AuditLog.resource_id == issue.id)
        .where(AuditLog.action.like("issue.%"))
        .order_by(AuditLog.created_at, AuditLog.id)
    ).all()
    out = []
    for row in rows:
        data = json.loads(row.details_json or "{}")
        if not data.get("text"):
            continue
        if customer_view and not data.get("visible_to_customer"):
            continue
        out.append(
            {
                "at": row.created_at.isoformat(timespec="seconds"),
                "by": data.get("author_role", "system"),
                "text": data["text"],
                "internal": not data.get("visible_to_customer", False),
            }
        )
    return out


def issue_row(db: Session, issue: OrderIssue, staff: bool = True) -> dict:
    order = db.get(Order, issue.order_id)
    row = {
        "issue_id": issue.id,
        "short_id": issue.id[:8],
        "order_number": order.order_number if order else None,
        "category": issue.category,
        "status": issue.status,
        "description": issue.description,
        "opened_at": issue.created_at.date().isoformat(),
    }
    if staff:
        customer = db.get(Customer, issue.customer_id)
        row["customer"] = {"name": customer.full_name, "email": customer.email}
    return row


def latest_refund_request(db: Session, issue: OrderIssue) -> dict | None:
    row = db.scalar(
        select(AuditLog)
        .where(AuditLog.resource_id == issue.id, AuditLog.action == "issue.refund_request")
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(1)
    )
    return json.loads(row.details_json) if row else None


def refunded_total(db: Session, order: Order) -> float:
    issue_ids = db.scalars(select(OrderIssue.id).where(OrderIssue.order_id == order.id)).all()
    if not issue_ids:
        return 0.0
    rows = db.scalars(
        select(AuditLog).where(
            AuditLog.action == "issue.refund_approved", AuditLog.resource_id.in_(issue_ids)
        )
    ).all()
    return round(sum(float(json.loads(r.details_json).get("amount", 0)) for r in rows), 2)


def open_refund_request(
    db: Session, principal: Principal, issue: OrderIssue, amount: float, reason: str
) -> dict:
    order = db.get(Order, issue.order_id)
    headroom = round(order.total - refunded_total(db, order), 2)
    if amount <= 0:
        raise ToolError("The refund amount must be greater than zero.")
    if amount > headroom + 1e-9:
        raise ToolError(f"The refund cannot exceed the refundable balance of {headroom:.2f}.")
    issue.status = "refund_pending"
    add_note(
        db,
        principal,
        issue,
        f"Refund of {amount:.2f} {order.currency} requested from finance. {reason}".strip(),
        visible_to_customer=True,
        action="issue.refund_request",
        extra={"amount": round(amount, 2), "currency": order.currency, "reason": reason},
    )
    return {
        "issue_id": issue.id,
        "order_number": order.order_number,
        "amount": round(amount, 2),
        "currency": order.currency,
        "status": issue.status,
        "fast_track": amount <= FAST_TRACK_REFUND_EGP,
    }


# ---- tools ----------------------------------------------------------------------------------


def list_issues(db, principal, args):
    stmt = select(OrderIssue)
    if args.get("status"):
        stmt = stmt.where(OrderIssue.status == str(args["status"]).lower())
    else:
        stmt = stmt.where(OrderIssue.status.notin_(TERMINAL_STATUSES))
    if args.get("category"):
        stmt = stmt.where(OrderIssue.category == str(args["category"]).lower())
    if args.get("order_number"):
        order = db.scalar(
            select(Order).where(
                func.upper(Order.order_number) == str(args["order_number"]).strip().upper()
            )
        )
        if order is None:
            return {"issues": [], "note": "No such order."}
        stmt = stmt.where(OrderIssue.order_id == order.id)
    rows = db.scalars(stmt.order_by(OrderIssue.created_at).limit(500)).all()
    rows = [r for r in rows if role_can_see(db, principal.role, r)][:20]
    return {"issues": [issue_row(db, i) for i in rows]}


def issue_detail(db, principal, args):
    issue = get_issue(db, principal, args.get("issue_id", ""))
    customer_view = _is_customer(principal)
    row = issue_row(db, issue, staff=not customer_view)
    row["notes"] = notes_for(db, issue, customer_view)
    if not customer_view and issue.status == "refund_pending":
        pending = latest_refund_request(db, issue)
        if pending:
            row["refund_request"] = {k: pending.get(k) for k in ("amount", "currency", "reason")}
    return {"issue": row}


def add_issue_note(db, principal, args):
    issue = get_issue(db, principal, args.get("issue_id", ""))
    text = clean_text(args.get("note"))
    if not text:
        raise ToolError("Write the note text.")
    visible = str(args.get("visible_to_customer", "no")).lower() in {"yes", "true", "1"}
    add_note(db, principal, issue, text, visible_to_customer=visible)
    return {"issue_id": issue.id, "noted": True, "visible_to_customer": visible}


def update_issue_status(db, principal, args):
    issue = get_issue(db, principal, args.get("issue_id", ""))
    status = str(args.get("status", "")).strip().lower()
    if status not in SETTABLE_STATUSES:
        raise ToolError(f"Status must be one of: {', '.join(sorted(SETTABLE_STATUSES))}.")
    if issue.status == "refund_pending":
        raise ToolError("A refund is pending with finance; wait for its decision.")
    if issue.status in TERMINAL_STATUSES and status != "open":
        raise ToolError("A closed issue can only be reopened (status open).")
    previous = issue.status
    issue.status = status
    message = clean_text(args.get("customer_message"))
    if message:
        add_note(db, principal, issue, message, visible_to_customer=True)
    internal = clean_text(args.get("note"))
    if internal:
        add_note(db, principal, issue, internal)
    audit(
        db,
        principal,
        "issue.status_change",
        "order_issue",
        issue.id,
        {"from": previous, "to": status},
    )
    return {"issue_id": issue.id, "previous_status": previous, "status": status}


def escalate_issue(db, principal, args):
    issue = get_issue(db, principal, args.get("issue_id", ""))
    target = str(args.get("to", "")).strip().lower()
    if target not in {"logistics", "finance", "security"}:
        raise ToolError("Escalate to logistics, finance or security.")
    reason = clean_text(args.get("reason"))
    if not reason:
        raise ToolError("Give the reason for the escalation.")
    if issue.status in TERMINAL_STATUSES:
        raise ToolError("A closed issue cannot be escalated; reopen it first.")
    issue.status = "escalated"
    add_note(
        db, principal, issue, f"Escalated to {target}: {reason}", extra={"escalated_to": target}
    )
    audit(
        db, principal, "issue.escalate", "order_issue", issue.id, {"to": target, "reason": reason}
    )
    return {"issue_id": issue.id, "status": "escalated", "escalated_to": target}


def request_refund(db, principal, args):
    reason = clean_text(args.get("reason"))
    if not reason:
        raise ToolError("Give the reason for the refund.")
    try:
        amount = round(float(args.get("amount")), 2)
    except (TypeError, ValueError):
        raise ToolError("Give the refund amount as a number.") from None
    if args.get("issue_id"):
        issue = get_issue(db, principal, args["issue_id"])
    else:
        order = _get_order(db, principal, args.get("order_number", ""))
        issue = OrderIssue(
            order_id=order.id,
            customer_id=order.customer_id,
            category="refund",
            description=f"Refund requested by support: {reason}"[:1000],
        )
        db.add(issue)
        db.flush()
    if issue.status == "refund_pending":
        raise ToolError("A refund request is already pending for this issue.")
    if issue.status in TERMINAL_STATUSES:
        raise ToolError("This issue is closed; reopen it before requesting a refund.")
    result = open_refund_request(db, principal, issue, amount, reason)
    audit(
        db,
        principal,
        "refund.request",
        "order_issue",
        issue.id,
        {"amount": amount, "reason": reason},
    )
    return result


def decide_refund(db, principal, args):
    issue = get_issue(db, principal, args.get("issue_id", ""))
    decision = str(args.get("decision", "")).strip().lower()
    if decision not in {"approve", "reject"}:
        raise ToolError("Decision must be approve or reject.")
    if issue.status != "refund_pending":
        raise ToolError("This issue has no pending refund request.")
    request = latest_refund_request(db, issue)
    note = clean_text(args.get("note"))
    amount = float(request["amount"])
    if decision == "approve":
        issue.status = "refunded"
        add_note(
            db,
            principal,
            issue,
            f"Refund of {amount:.2f} {request['currency']} approved. {note}".strip(),
            visible_to_customer=True,
            action="issue.refund_approved",
            extra={"amount": amount},
        )
    else:
        if not note:
            raise ToolError("Give a reason when rejecting a refund.")
        issue.status = "refund_rejected"
        add_note(
            db,
            principal,
            issue,
            f"Refund request was not approved. {note}",
            visible_to_customer=True,
            action="issue.refund_rejected",
        )
    audit(
        db,
        principal,
        f"refund.{decision}",
        "order_issue",
        issue.id,
        {"amount": amount, "note": note},
    )
    invoice = db.scalar(select(Invoice).where(Invoice.order_id == issue.order_id))
    if invoice is not None and decision == "approve":
        invoice.status = "refunded" if amount >= invoice.amount else "partially_refunded"
    return {
        "issue_id": issue.id,
        "status": issue.status,
        "amount": amount,
        "invoice": invoice.invoice_number if invoice else None,
        "invoice_status": invoice.status if invoice else None,
        "decided_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


TOOLS.update(
    {
        t.name: t
        for t in [
            RetailTool(
                "list_issues",
                "List customer issues (default: not yet closed), filtered by status/category/order.",
                STAFF_ISSUE_ROLES,
                {"status": "optional", "category": "optional", "order_number": "optional"},
                list_issues,
            ),
            RetailTool(
                "issue_detail",
                "One issue with its status and notes (customers see only their own, public notes).",
                STAFF_ISSUE_ROLES | CUSTOMER_ROLES,
                {"issue_id": "id or first 8+ characters"},
                issue_detail,
            ),
            RetailTool(
                "add_issue_note",
                "Add a note to an issue; internal unless visible_to_customer is yes.",
                STAFF_ISSUE_ROLES,
                {"issue_id": "", "note": "", "visible_to_customer": "yes|no"},
                add_issue_note,
                writes=True,
            ),
            RetailTool(
                "update_issue_status",
                "Set issue status: open, in_progress, waiting_customer, resolved, closed.",
                frozenset({"support", "admin"}),
                {
                    "issue_id": "",
                    "status": "open|in_progress|waiting_customer|resolved|closed",
                    "customer_message": "optional message shown to the customer",
                    "note": "optional internal note",
                },
                update_issue_status,
                writes=True,
            ),
            RetailTool(
                "escalate_issue",
                "Escalate an issue to logistics, finance or security with a reason.",
                frozenset({"support", "admin"}),
                {"issue_id": "", "to": "logistics|finance|security", "reason": ""},
                escalate_issue,
                writes=True,
            ),
            RetailTool(
                "request_refund",
                "Ask finance to refund an amount on an issue or order (support never pays refunds).",
                frozenset({"support", "admin"}),
                {
                    "issue_id": "optional",
                    "order_number": "if no issue_id",
                    "amount": "",
                    "reason": "",
                },
                request_refund,
                writes=True,
            ),
            RetailTool(
                "decide_refund",
                "Approve or reject a pending refund request.",
                frozenset({"finance", "admin"}),
                {"issue_id": "", "decision": "approve|reject", "note": "required when rejecting"},
                decide_refund,
                writes=True,
            ),
        ]
    }
)
