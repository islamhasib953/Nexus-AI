"""Sales-department retail tools: order pipeline, top customers and quote drafts.

Same rules as app.retail.tools: every tool declares its roles, and scope (which rows) is
derived from the authenticated principal, never from model-supplied arguments.

Wiring: merge TOOLS_SALES into app.retail.tools.TOOLS (the pipeline registry) to expose
these in chat; run_sales_tool mirrors app.retail.tools.run_tool for direct use and tests.
"""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.persistence.models import Approval, Customer, Order, OrderIssue, Product
from app.retail.tools import TOOLS, RetailTool, ToolDenied, ToolError, _find_customer
from app.security.audit import record_audit
from app.security.guard import scrub_object

SALES_ROLES = frozenset({"sales", "admin"})
# Maximum discount a salesperson may quote per customer segment without an approval.
DISCOUNT_CAPS = {"standard": 10.0, "premium": 15.0, "business": 20.0}
DEFAULT_CAP = 10.0
QUOTE_VALID_DAYS = 14


def _discount_cap(customer: Customer) -> float:
    return DISCOUNT_CAPS.get((customer.segment or "").lower(), DEFAULT_CAP)


def _parse_items(raw: object) -> list[tuple[str, int]]:
    """Accept ["SKU x2", ...], [{"sku":..., "quantity":...}, ...] or "SKU x2, SKU2"."""
    pairs: list[tuple[str, int]] = []
    entries: list[object] = []
    if isinstance(raw, str):
        entries = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, list):
        entries = raw
    for entry in entries:
        if isinstance(entry, dict):
            sku = str(entry.get("sku", "")).strip()
            qty = entry.get("quantity", 1)
        else:
            text = str(entry).strip()
            if " x" in text.lower():
                sku, _, q = text.lower().rpartition(" x")
                sku, qty = sku.strip().upper(), q.strip()
            else:
                sku, qty = text.upper(), 1
        try:
            quantity = int(qty)
        except (TypeError, ValueError):
            raise ToolError(f"Bad quantity for {sku or 'item'}.") from None
        if not sku:
            raise ToolError("Each quote item needs a SKU.")
        if not 1 <= quantity <= 1000:
            raise ToolError("Quantity must be between 1 and 1000.")
        pairs.append((sku, quantity))
    if not pairs:
        raise ToolError("List at least one item, e.g. NX-PH-001 x2.")
    return pairs


def _build_quote(db: Session, customer: Customer, pairs: list[tuple[str, int]], discount: float):
    lines = []
    for sku, quantity in pairs:
        product = db.scalar(select(Product).where(func.upper(Product.sku) == sku.upper()))
        if product is None:
            raise ToolError(f"Unknown product SKU: {sku}")
        line_total = round(product.price * quantity, 2)
        lines.append(
            {
                "sku": product.sku,
                "name": product.name,
                "quantity": quantity,
                "unit_price": product.price,
                "line_total": line_total,
                "in_stock": product.stock >= quantity,
            }
        )
    subtotal = round(sum(line["line_total"] for line in lines), 2)
    discount_amount = round(subtotal * discount / 100, 2)
    return {
        "customer": {"name": customer.full_name, "email": customer.email},
        "lines": lines,
        "subtotal": subtotal,
        "discount_pct": discount,
        "discount_amount": discount_amount,
        "total": round(subtotal - discount_amount, 2),
        "currency": "EGP",
    }


def _parse_discount(raw: object) -> float:
    try:
        discount = float(raw or 0)
    except (TypeError, ValueError):
        raise ToolError("discount_pct must be a number.") from None
    if not 0 <= discount <= 100:
        raise ToolError("discount_pct must be between 0 and 100.")
    return discount


# ---- tools ----------------------------------------------------------------------------------


def sales_pipeline(db: Session, principal: Principal, args: dict) -> dict:
    rows = db.execute(
        select(Order.status, func.count(), func.coalesce(func.sum(Order.total), 0.0)).group_by(
            Order.status
        )
    ).all()
    open_issues = db.scalar(
        select(func.count()).select_from(OrderIssue).where(OrderIssue.status == "open")
    )
    week_ago = datetime.now(UTC) - timedelta(days=7)
    stale = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.status == "processing", Order.placed_at < week_ago)
    )
    stages = {}
    for status, count, value in sorted(rows):
        stage: dict = {"orders": int(count)}
        # Order values stay with admin; sales sees counts (same boundary as order_status).
        if principal.role == "admin":
            stage["total_value"] = round(float(value), 2)
        stages[status] = stage
    return {
        "pipeline": stages,
        "open_issues": int(open_issues or 0),
        "stale_processing_orders": int(stale or 0),
        "note": "stale = still processing after 7 days.",
    }


def top_customers(db: Session, principal: Principal, args: dict) -> dict:
    try:
        limit = min(max(int(args.get("limit", 5) or 5), 1), 20)
    except (TypeError, ValueError):
        raise ToolError("limit must be a number.") from None
    rows = db.execute(
        select(Customer, func.count(Order.id), func.coalesce(func.sum(Order.total), 0.0))
        .join(Order, Order.customer_id == Customer.id)
        .where(Order.status != "cancelled")
        .group_by(Customer.id)
        .order_by(func.count(Order.id).desc(), Customer.full_name)
        .limit(limit)
    ).all()
    customers = []
    for customer, orders, spend in rows:
        entry: dict = {
            "name": customer.full_name,
            "email": customer.email,
            "segment": customer.segment,
            "city": customer.city,
            "orders": int(orders),
        }
        if principal.role == "admin":
            entry["total_spend"] = round(float(spend), 2)
        customers.append(entry)
    return {"top_customers": customers}


def draft_quote(db: Session, principal: Principal, args: dict) -> dict:
    customer = _find_customer(db, args.get("customer", ""))
    if customer is None:
        raise ToolError("Customer not found.")
    discount = _parse_discount(args.get("discount_pct"))
    cap = _discount_cap(customer)
    if discount > cap:
        raise ToolError(
            f"{discount:.0f}% is above the {cap:.0f}% cap for {customer.segment} customers. "
            "Use request_discount_approval for a bigger discount."
        )
    quote = _build_quote(db, customer, _parse_items(args.get("items")), discount)
    quote["segment_discount_cap_pct"] = cap
    return {
        "quote": quote,
        "status": "draft",
        "valid_days": QUOTE_VALID_DAYS,
        "note": "Draft only - no order was placed and stock is not reserved.",
    }


def request_discount_approval(db: Session, principal: Principal, args: dict) -> dict:
    customer = _find_customer(db, args.get("customer", ""))
    if customer is None:
        raise ToolError("Customer not found.")
    reason = (args.get("reason") or "").strip()[:500]
    if not reason:
        raise ToolError("Give a reason for the discount.")
    discount = _parse_discount(args.get("discount_pct"))
    if discount <= 0:
        raise ToolError("discount_pct must be above 0 for an approval request.")
    quote = _build_quote(db, customer, _parse_items(args.get("items")), discount)
    approval = Approval(
        organization_id=principal.organization_id,
        requested_by=principal.user_id,
        status="pending",
        action_type="sales.discount",
        payload=json.dumps(
            {
                "customer": customer.email,
                "discount_pct": discount,
                "reason": reason,
                "quote_total": quote["total"],
            }
        ),
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    db.add(approval)
    db.flush()
    record_audit(
        db,
        principal,
        action="sales.discount_requested",
        resource_type="approval",
        resource_id=approval.id,
        outcome="success",
        details={"customer": customer.email, "discount_pct": discount},
    )
    db.flush()
    return {
        "approval_id": approval.id,
        "status": "pending",
        "expires_in_hours": 24,
        "quote": quote,
        "note": "A finance or admin approver can decide this under /api/v1/approvals.",
    }


TOOLS_SALES: dict[str, RetailTool] = {
    t.name: t
    for t in [
        RetailTool(
            "sales_pipeline",
            "Order pipeline: counts per stage, open issues and stale orders.",
            SALES_ROLES,
            {},
            sales_pipeline,
        ),
        RetailTool(
            "top_customers",
            "Most active customers by order count (spend for admin only).",
            SALES_ROLES,
            {"limit": "default 5, max 20"},
            top_customers,
        ),
        RetailTool(
            "draft_quote",
            "Price a quote for a customer: items plus an optional discount within the segment cap.",
            SALES_ROLES,
            {
                "customer": "name or email",
                "items": "e.g. ['NX-PH-001 x2', 'NX-AC-001']",
                "discount_pct": "optional, within the customer segment cap",
            },
            draft_quote,
        ),
        RetailTool(
            "request_discount_approval",
            "Ask for approval of a discount above the segment cap.",
            frozenset({"sales"}),
            {
                "customer": "name or email",
                "items": "e.g. ['NX-TV-002']",
                "discount_pct": "requested discount",
                "reason": "why the discount is needed",
            },
            request_discount_approval,
            writes=True,
        ),
    ]
}


def sales_tools_for(role: str) -> list[RetailTool]:
    return [t for t in TOOLS_SALES.values() if role in t.roles]


def run_sales_tool(db: Session, principal: Principal, name: str, args: dict) -> dict:
    tool = TOOLS_SALES.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool: {name}")
    if principal.role not in tool.roles:
        raise ToolDenied(f"Your role cannot use {name}.")
    if not isinstance(args, dict):
        raise ToolError("Invalid tool arguments.")
    clean = {str(k): v for k, v in args.items() if k in tool.params}
    return scrub_object(tool.run(db, principal, clean))


TOOLS.update(TOOLS_SALES)
