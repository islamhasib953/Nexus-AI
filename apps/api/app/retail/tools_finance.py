"""Finance-department retail tools: aging, revenue by period and credit notes.

Same rules as app.retail.tools: every tool declares its roles, and scope is derived from
the authenticated principal, never from model-supplied arguments.

Wiring: merge TOOLS_FINANCE into app.retail.tools.TOOLS (the pipeline registry) to expose
these in chat; run_finance_tool mirrors app.retail.tools.run_tool for direct use and tests.

Refunds are the shared issue-based flow in tools_support (support requests, finance or
admin decides). A credit note is an Invoice row with a negative amount, so invoice totals
net correctly in list_invoices and revenue summaries.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.persistence.models import Customer, Invoice, Order
from app.retail.tools import TOOLS, RetailTool, ToolDenied, ToolError, _find_customer
from app.security.audit import record_audit
from app.security.guard import scrub_object

FINANCE_ROLES = frozenset({"finance", "admin"})
AGING_BUCKETS = ("current", "1-30", "31-60", "61-90", "90+")


def _utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _get_invoice(db: Session, number: str) -> Invoice:
    invoice = db.scalar(
        select(Invoice).where(func.upper(Invoice.invoice_number) == (number or "").strip().upper())
    )
    if invoice is None:
        raise ToolError("Invoice not found.")
    return invoice


def _money(raw: object, label: str = "amount") -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ToolError(f"{label} must be a number.") from None
    if value <= 0:
        raise ToolError(f"{label} must be above zero.")
    return round(value, 2)


def _parse_day(raw: object, label: str) -> datetime:
    try:
        return datetime.fromisoformat(str(raw)).replace(tzinfo=UTC)
    except ValueError:
        raise ToolError(f"{label} must be a date like 2026-11-01.") from None


# ---- tools ----------------------------------------------------------------------------------


def aging_report(db: Session, principal: Principal, args: dict) -> dict:
    now = datetime.now(UTC)
    rows = db.execute(
        select(Invoice, Customer).join(Customer, Customer.id == Invoice.customer_id)
    ).all()
    buckets: dict[str, dict] = {name: {"count": 0, "outstanding": 0.0} for name in AGING_BUCKETS}
    per_customer: dict[str, dict] = {}
    for invoice, customer in rows:
        outstanding = round(invoice.amount - invoice.paid, 2)
        if outstanding <= 0.01 or invoice.amount < 0:
            continue
        due = _utc(invoice.due_at)
        days = (now - due).days if due else 0
        if days <= 0:
            bucket = "current"
        elif days <= 30:
            bucket = "1-30"
        elif days <= 60:
            bucket = "31-60"
        elif days <= 90:
            bucket = "61-90"
        else:
            bucket = "90+"
        buckets[bucket]["count"] += 1
        buckets[bucket]["outstanding"] = round(buckets[bucket]["outstanding"] + outstanding, 2)
        entry = per_customer.setdefault(
            customer.email,
            {
                "customer": customer.full_name,
                "email": customer.email,
                "outstanding": 0.0,
                "oldest_overdue_days": 0,
            },
        )
        entry["outstanding"] = round(entry["outstanding"] + outstanding, 2)
        entry["oldest_overdue_days"] = max(entry["oldest_overdue_days"], max(days, 0))
    top = sorted(per_customer.values(), key=lambda e: -e["outstanding"])[:10]
    return {
        "as_of": now.date().isoformat(),
        "buckets": buckets,
        "total_outstanding": round(sum(b["outstanding"] for b in buckets.values()), 2),
        "top_overdue_customers": top,
    }


def revenue_by_period(db: Session, principal: Principal, args: dict) -> dict:
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    end = _parse_day(args["end"], "end") if args.get("end") else today + timedelta(days=1)
    start = _parse_day(args["start"], "start") if args.get("start") else end - timedelta(days=30)
    if end <= start:
        raise ToolError("end must be after start.")
    if (end - start).days > 366:
        raise ToolError("Keep the range to 366 days or less.")
    orders = db.scalars(
        select(Order).where(
            Order.status != "cancelled", Order.placed_at >= start, Order.placed_at < end
        )
    ).all()
    order_ids = [o.id for o in orders]
    invoiced = collected = 0.0
    if order_ids:
        invoiced, collected = db.execute(
            select(
                func.coalesce(func.sum(Invoice.amount), 0.0),
                func.coalesce(func.sum(Invoice.paid), 0.0),
            ).where(Invoice.order_id.in_(order_ids))
        ).one()
    by_day: dict[str, dict] = {}
    for order in orders:
        day = _utc(order.placed_at).date().isoformat()
        slot = by_day.setdefault(day, {"date": day, "orders": 0, "value": 0.0})
        slot["orders"] += 1
        slot["value"] = round(slot["value"] + order.total, 2)
    result: dict = {
        "start": start.date().isoformat(),
        "end": (end - timedelta(days=1)).date().isoformat(),
        "orders": len(orders),
        "orders_value": round(sum(o.total for o in orders), 2),
        "invoiced": round(float(invoiced), 2),
        "collected": round(float(collected), 2),
    }
    if len(by_day) <= 62:
        result["by_day"] = [by_day[d] for d in sorted(by_day)]
    else:
        result["note"] = "Range too long for daily detail; totals only."
    return result


def issue_credit_note(db: Session, principal: Principal, args: dict) -> dict:
    invoice = _get_invoice(db, args.get("invoice", ""))
    outstanding = round(invoice.amount - invoice.paid, 2)
    if invoice.amount < 0:
        raise ToolError("Cannot issue a credit note against another credit note.")
    if outstanding <= 0.01:
        raise ToolError("This invoice has no outstanding balance to credit.")
    amount = _money(args["amount"]) if args.get("amount") is not None else outstanding
    if amount > outstanding:
        raise ToolError(f"Credit cannot exceed the outstanding balance ({outstanding:.2f}).")
    reason = (args.get("reason") or "").strip()[:500]
    if not reason:
        raise ToolError("Give a reason for the credit note.")
    number = f"CN-{invoice.invoice_number}"
    if db.scalar(select(Invoice).where(Invoice.invoice_number == number)):
        raise ToolError(f"A credit note already exists for {invoice.invoice_number} ({number}).")
    credit = Invoice(
        invoice_number=number,
        order_id=invoice.order_id,
        customer_id=invoice.customer_id,
        amount=-amount,
        paid=0.0,
        status="credit_note",
        due_at=None,
    )
    db.add(credit)
    db.flush()
    record_audit(
        db,
        principal,
        action="finance.credit_note_issued",
        resource_type="invoice",
        resource_id=number,
        outcome="success",
        details={"invoice": invoice.invoice_number, "amount": amount, "reason": reason},
    )
    db.flush()
    return {
        "credit_note": number,
        "invoice": invoice.invoice_number,
        "amount": amount,
        "outstanding_after": round(outstanding - amount, 2),
    }


def find_customer_account(db: Session, principal: Principal, args: dict) -> dict:
    """Finance-flavoured customer lookup: contact plus invoice standing, never order totals."""
    customer = _find_customer(db, args.get("customer", ""))
    if customer is None:
        raise ToolError("Customer not found.")
    totals = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(Invoice.amount), 0.0),
            func.coalesce(func.sum(Invoice.paid), 0.0),
        ).where(Invoice.customer_id == customer.id)
    ).one()
    return {
        "customer": {
            "name": customer.full_name,
            "email": customer.email,
            "phone": customer.phone,
            "city": customer.city,
            "segment": customer.segment,
            "invoices": int(totals[0]),
            "invoiced": round(float(totals[1]), 2),
            "collected": round(float(totals[2]), 2),
            "outstanding": round(float(totals[1] - totals[2]), 2),
        }
    }


TOOLS_FINANCE: dict[str, RetailTool] = {
    t.name: t
    for t in [
        RetailTool(
            "aging_report",
            "Outstanding invoices bucketed by days overdue, plus the most overdue customers.",
            FINANCE_ROLES,
            {},
            aging_report,
        ),
        RetailTool(
            "revenue_by_period",
            "Orders, invoiced and collected totals between two dates (default last 30 days).",
            FINANCE_ROLES,
            {"start": "YYYY-MM-DD, optional", "end": "YYYY-MM-DD, optional"},
            revenue_by_period,
        ),
        RetailTool(
            "issue_credit_note",
            "Issue a credit note against the outstanding balance of an invoice.",
            FINANCE_ROLES,
            {
                "invoice": "e.g. INV-10042",
                "amount": "optional, defaults to outstanding",
                "reason": "",
            },
            issue_credit_note,
            writes=True,
        ),
        RetailTool(
            "find_customer_account",
            "Customer contact plus invoice standing (invoiced, collected, outstanding).",
            FINANCE_ROLES,
            {"customer": "name or email"},
            find_customer_account,
        ),
    ]
}


def finance_tools_for(role: str) -> list[RetailTool]:
    return [t for t in TOOLS_FINANCE.values() if role in t.roles]


def run_finance_tool(db: Session, principal: Principal, name: str, args: dict) -> dict:
    tool = TOOLS_FINANCE.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool: {name}")
    if principal.role not in tool.roles:
        raise ToolDenied(f"Your role cannot use {name}.")
    if not isinstance(args, dict):
        raise ToolError("Invalid tool arguments.")
    clean = {str(k): v for k, v in args.items() if k in tool.params}
    return scrub_object(tool.run(db, principal, clean))


TOOLS.update(TOOLS_FINANCE)
