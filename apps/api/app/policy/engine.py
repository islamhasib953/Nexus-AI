"""Policy evaluation and the gate used by the tool dispatcher and REST routes."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.policy.defaults import (
    ACTIONS,
    DEFAULT_RULES,
    DEFAULT_SETTINGS,
    RISK_DEFAULTS,
    TOOL_ACTIONS,
)
from app.policy.models import PolicyRule, PolicySetting
from app.retail.tools import ToolError
from app.security.audit import record_audit

MODES = ("auto", "confirm", "staff_approval", "confirm_staff", "deny")
SEVERITY = {mode: i for i, mode in enumerate(MODES)}
APPROVAL_TTL_MINUTES = 30
TOOL_PREFIX = "tool:"
REST_PREFIX = "rest:"


@dataclass
class Check:
    action: str
    amount: float | None
    currency: str
    summary: str


@dataclass
class Decision:
    mode: str
    action: str
    risk: str
    rule_id: str | None
    threshold: float | None
    amount: float | None
    currency: str
    approver_roles: list[str]
    allow_self_approval: bool
    summary: str
    reason: str


def split(value: str) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def ensure_defaults(db: Session, org: str) -> None:
    if db.get(PolicySetting, (org, "defaults_seeded")) is not None:
        return
    db.add(PolicySetting(organization_id=org, key="defaults_seeded", value=1.0))
    for key, value in DEFAULT_SETTINGS.items():
        if db.get(PolicySetting, (org, key)) is None:
            db.add(PolicySetting(organization_id=org, key=key, value=value))
    for item in DEFAULT_RULES:
        db.add(
            PolicyRule(
                organization_id=org,
                action=item["action"],
                roles=",".join(item["roles"]),
                currency=item["currency"],
                threshold=item["threshold"],
                mode=item["mode"],
                approver_roles=",".join(item["approver_roles"]),
                allow_self_approval=item["allow_self_approval"],
                description=item["description"],
            )
        )
    db.flush()


def _applies(rule: PolicyRule, role: str, currency: str) -> bool:
    roles = split(rule.roles)
    if "*" not in roles and role not in roles:
        return False
    return rule.currency in ("", currency)


def _risk_default(check: Check, role: str, reason: str) -> Decision:
    risk = ACTIONS[check.action].risk if check.action in ACTIONS else "medium"
    mode, approvers = RISK_DEFAULTS[risk]
    return Decision(
        mode,
        check.action,
        risk,
        None,
        None,
        check.amount,
        check.currency,
        list(approvers),
        False,
        check.summary,
        reason,
    )


def decide(db: Session, org: str, role: str, check: Check) -> Decision:
    ensure_defaults(db, org)
    rows = db.scalars(
        select(PolicyRule).where(
            PolicyRule.organization_id == org, PolicyRule.action == check.action
        )
    ).all()
    if not rows:
        return _risk_default(check, role, "no rule for this action; risk default applies")
    applicable = [r for r in rows if r.enabled and _applies(r, role, check.currency)]
    if not applicable:
        if all(not r.enabled for r in rows):
            return Decision(
                "auto",
                check.action,
                "low",
                None,
                None,
                check.amount,
                check.currency,
                [],
                False,
                check.summary,
                "all rules for this action are disabled",
            )
        return _risk_default(check, role, "no rule covers this role or currency; risk default")
    risk = ACTIONS[check.action].risk if check.action in ACTIONS else "medium"
    triggered = [r for r in applicable if check.amount is None or check.amount > r.threshold]
    if not triggered:
        return Decision(
            "auto",
            check.action,
            risk,
            None,
            None,
            check.amount,
            check.currency,
            [],
            False,
            check.summary,
            "under every threshold",
        )
    best = max(triggered, key=lambda r: (SEVERITY.get(r.mode, 1), r.threshold))
    return Decision(
        best.mode,
        check.action,
        risk,
        best.id,
        best.threshold,
        check.amount,
        check.currency,
        split(best.approver_roles),
        bool(best.allow_self_approval),
        check.summary,
        best.description or "policy rule",
    )


def strongest(decisions: list[Decision]) -> Decision | None:
    return max(decisions, key=lambda d: SEVERITY.get(d.mode, 1)) if decisions else None


# ---- what each tool call is worth -------------------------------------------------------------


def _money(value: float) -> str:
    return f"{value:,.2f}"


def _order_currency_for_issue(db, principal, args):
    from app.persistence.models import Order
    from app.retail.tools import _get_order
    from app.retail.tools_support import get_issue

    if args.get("issue_id"):
        issue = get_issue(db, principal, args["issue_id"])
        return db.get(Order, issue.order_id).currency, issue
    return _get_order(db, principal, args.get("order_number", "")).currency, None


def assess(db: Session, principal: Principal, name: str, args: dict) -> list[Check]:
    """Checks for one tool call. Parsing errors propagate: the tool would reject them too."""
    from app.retail import tools_finance, tools_sales
    from app.retail.tools import _get_order
    from app.retail.tools_support import latest_refund_request

    action = TOOL_ACTIONS.get(name)
    if action is None:
        return [Check("unmapped_write", None, "", f"Run {name}")]
    if name == "place_order":
        from app.policy.tools import quote_order

        q = quote_order(db, principal, args)
        return [
            Check(
                action,
                q["total"],
                q["currency"],
                f"Buy {q['quantity']} x {q['name']} for {_money(q['total'])} {q['currency']}",
            )
        ]
    if name == "cancel_order":
        order = _get_order(db, principal, args.get("order_number", ""))
        checks = [Check("cancel_order", None, "", f"Cancel order {order.order_number}")]
        if order.status not in ("processing", "cancelled"):
            checks.append(
                Check(
                    "cancel_shipped_order",
                    None,
                    "",
                    f"Cancel order {order.order_number}, which is {order.status}",
                )
            )
        return checks
    if name == "request_return":
        order = _get_order(db, principal, args.get("order_number", ""))
        return [Check(action, None, "", f"Open a return for order {order.order_number}")]
    if name == "request_refund":
        try:
            amount = round(float(args.get("amount")), 2)
        except (TypeError, ValueError):
            raise ToolError("Give the refund amount as a number.") from None
        currency, _ = _order_currency_for_issue(db, principal, args)
        return [Check(action, amount, currency, f"Refund {_money(amount)} {currency}")]
    if name == "decide_refund":
        if str(args.get("decision", "")).strip().lower() != "approve":
            return [Check(action, 0.0, "", "Reject a refund request")]
        from app.persistence.models import Order
        from app.retail.tools_support import get_issue

        issue = get_issue(db, principal, args.get("issue_id", ""))
        req = latest_refund_request(db, issue)
        currency = db.get(Order, issue.order_id).currency
        amount = float(req["amount"]) if req else 0.0
        return [Check(action, amount, currency, f"Approve a refund of {_money(amount)} {currency}")]
    if name == "issue_credit_note":
        from app.persistence.models import Order

        invoice = tools_finance._get_invoice(db, args.get("invoice", ""))
        order = db.get(Order, invoice.order_id)
        currency = order.currency if order else "USD"
        outstanding = round(invoice.amount - invoice.paid, 2)
        amount = (
            tools_finance._money(args["amount"]) if args.get("amount") is not None else outstanding
        )
        return [
            Check(
                action,
                amount,
                currency,
                f"Credit note {_money(amount)} {currency} on {invoice.invoice_number}",
            )
        ]
    if name == "request_stock_adjustment":
        try:
            delta = int(args.get("delta"))
        except (TypeError, ValueError):
            raise ToolError("delta must be a whole number such as -3 or 10.") from None
        return [
            Check(
                action,
                float(abs(delta)),
                "units",
                f"Adjust stock of {args.get('sku', '')} by {delta:+d} units",
            )
        ]
    if name in ("request_reorder", "receive_reorder"):
        try:
            qty = float(int(args.get("quantity")))
        except (TypeError, ValueError):
            qty = None
        return [
            Check(action, qty, "units", f"{name.replace('_', ' ').title()} of {qty or '?'} units")
        ]
    if name == "decide_stock_request":
        return [Check(action, None, "", f"{str(args.get('decision', '')).title()} a stock request")]
    if name == "request_discount_approval":
        pct = tools_sales._parse_discount(args.get("discount_pct"))
        return [
            Check(action, pct, "pct", f"Discount of {pct:g} percent for {args.get('customer', '')}")
        ]
    if name in ("update_shipment", "update_shipment_status"):
        status = str(args.get("status", "")).strip().lower()
        if status in ("lost", "returned"):
            return [
                Check(
                    "shipment_exception",
                    None,
                    "",
                    f"Mark shipment of {args.get('order_number', '')} as {status}",
                )
            ]
        return [Check(action, None, "", f"Shipment update for {args.get('order_number', '')}")]
    if name == "update_issue_status":
        status = str(args.get("status", "")).strip().lower()
        if status in ("resolved", "closed"):
            return [Check("issue_close", None, "", f"Mark an issue {status} and tell the customer")]
        return [Check(action, None, "", "Update an issue")]
    if name == "add_case_note":
        if args.get("visibility") == "customer":
            return [Check("customer_visible_note", None, "", "Add a note the customer can read")]
        return [Check(action, None, "", "Add a staff-only note")]
    if name == "add_issue_note":
        if str(args.get("visible_to_customer", "")).lower() in {"1", "true", "yes", "y"}:
            return [Check("customer_visible_note", None, "", "Add a note the customer can read")]
        return [Check(action, None, "", "Add a staff-only note")]
    if name == "admin_set_user_active":
        on = str(args.get("active", "")).strip().lower() in {"1", "true", "yes", "y", "on"}
        who = args.get("email") or args.get("user_id") or ""
        return [
            Check(
                "user_reactivate" if on else "user_deactivate",
                None,
                "",
                f"{'Reactivate' if on else 'Deactivate'} user {who}",
            )
        ]
    return [Check(action, None, "", f"Run {name}")]


# ---- the gate ---------------------------------------------------------------------------------


def current_run(db: Session, principal: Principal):
    from app.persistence.models import Run

    return db.scalar(
        select(Run)
        .where(Run.requester_id == principal.user_id, Run.status == "running")
        .order_by(Run.created_at.desc())
        .limit(1)
    )


def gate_tool(db: Session, principal: Principal, name: str, args: dict) -> dict | None:
    """None: run it. Dict: tool_result data for an approval. Raises ToolError when denied."""
    from app.policy import service

    if service.bypass_active("tool", name, args):
        return None
    checks = assess(db, principal, name, args)
    decision = strongest([decide(db, principal.organization_id, principal.role, c) for c in checks])
    return service.apply_decision(db, principal, "tool", name, args, decision)


def new_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(minutes=APPROVAL_TTL_MINUTES)


def audit_denied(db: Session, principal: Principal, kind: str, name: str, decision: Decision):
    record_audit(
        db,
        principal,
        action="policy.denied",
        resource_type="policy",
        resource_id=decision.action,
        outcome="denied",
        details={
            "kind": kind,
            "name": name,
            "summary": decision.summary,
            "reason": decision.reason,
        },
    )
