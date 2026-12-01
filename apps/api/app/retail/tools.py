"""Role-scoped data tools over the retail Postgres/SQL database.

Every tool declares which roles may call it. Scope (which customer's rows) is derived from the
authenticated principal, never from model-supplied arguments, so a prompt cannot widen access.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.persistence.models import (
    Customer,
    Invoice,
    Order,
    OrderIssue,
    OrderItem,
    Product,
    Shipment,
)
from app.security.guard import scrub_object

CUSTOMER_ROLES = frozenset({"customer", "external_customer"})
STAFF = frozenset({"sales", "finance", "support", "logistics", "admin"})
ALL = CUSTOMER_ROLES | STAFF
ISSUE_CATEGORIES = {"damaged", "late", "wrong_item", "missing_item", "refund", "other"}


class ToolDenied(PermissionError):
    pass


class ToolError(ValueError):
    pass


@dataclass(frozen=True)
class RetailTool:
    name: str
    description: str
    roles: frozenset[str]
    params: dict[str, str]
    run: Callable[[Session, Principal, dict], dict]
    writes: bool = False


def _own_customer(db: Session, principal: Principal) -> Customer:
    customer = db.scalar(select(Customer).where(Customer.user_id == principal.user_id))
    if customer is None:
        raise ToolError("No customer profile is linked to this account.")
    return customer


def _is_customer(principal: Principal) -> bool:
    return principal.role in CUSTOMER_ROLES


def _find_customer(db: Session, term: str) -> Customer | None:
    term = (term or "").strip()
    if not term:
        return None
    like = f"%{term.lower()}%"
    return db.scalar(
        select(Customer).where(
            or_(
                func.lower(Customer.email) == term.lower(),
                func.lower(Customer.full_name).like(like),
            )
        )
    )


def _order_row(db: Session, order: Order, principal: Principal) -> dict:
    items = db.execute(
        select(OrderItem, Product)
        .join(Product, Product.id == OrderItem.product_id)
        .where(OrderItem.order_id == order.id)
    ).all()
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    row: dict = {
        "order_number": order.order_number,
        "status": order.status,
        "placed_at": order.placed_at.date().isoformat(),
        "items": [
            {"sku": p.sku, "name": p.name, "quantity": i.quantity}
            | (
                {"unit_price": i.unit_price}
                if principal.role in (CUSTOMER_ROLES | {"finance", "admin"})
                else {}
            )
            for i, p in items
        ],
    }
    if principal.role in (CUSTOMER_ROLES | {"finance"}):
        row["total"] = order.total
        row["currency"] = order.currency
    if shipment:
        row["shipment"] = {
            "carrier": shipment.carrier,
            "tracking_number": shipment.tracking_number,
            "status": shipment.status,
            "last_event": shipment.last_event,
            "eta": shipment.eta.date().isoformat() if shipment.eta else None,
        }
    return row


def _get_order(db: Session, principal: Principal, number: str) -> Order:
    order = db.scalar(
        select(Order).where(func.upper(Order.order_number) == (number or "").strip().upper())
    )
    if order is None:
        raise ToolError("Order not found.")
    if _is_customer(principal):
        # a customer asking for someone else's order gets the same answer as for a missing one
        if order.customer_id != _own_customer(db, principal).id:
            raise ToolError("Order not found.")
    return order


# ---- tools ----------------------------------------------------------------------------------


def order_status(db, principal, args):
    order = _get_order(db, principal, args.get("order_number", ""))
    customer = db.get(Customer, order.customer_id)
    row = _order_row(db, order, principal)
    if not _is_customer(principal):
        row["customer"] = {"name": customer.full_name, "email": customer.email}
    return {"order": row}


def my_orders(db, principal, args):
    customer = _own_customer(db, principal)
    stmt = (
        select(Order)
        .where(Order.customer_id == customer.id)
        .order_by(Order.placed_at.desc())
        .limit(10)
    )
    if args.get("status"):
        stmt = stmt.where(Order.status == args["status"])
    return {"orders": [_order_row(db, o, principal) for o in db.scalars(stmt)]}


def product_lookup(db, principal, args):
    term = (args.get("query") or "").strip()
    if not term:
        raise ToolError("Say which product you mean.")
    words = [w for w in term.lower().split() if len(w) > 2][:5]
    stmt = select(Product)
    if words:
        stmt = stmt.where(
            or_(
                *[func.lower(Product.name).like(f"%{w}%") for w in words],
                *[func.lower(Product.category).like(f"%{w}%") for w in words],
                *[func.lower(Product.sku) == w for w in words],
            )
        )
    rows = db.scalars(stmt.limit(8)).all()
    out = []
    for p in rows:
        item = {
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "price": p.price,
            "currency": "EGP",
            "in_stock": p.stock > 0,
        }
        if principal.role in {"sales", "logistics", "admin", "support"}:
            item["stock"] = p.stock
        if principal.role in {"finance", "admin"}:
            item["cost"] = p.cost
            item["margin_pct"] = round((p.price - p.cost) / p.price * 100, 1) if p.price else None
            item["stock"] = p.stock
        out.append(item)
    return {"products": out}


def report_order_issue(db, principal, args):
    category = (args.get("category") or "other").lower()
    if category not in ISSUE_CATEGORIES:
        category = "other"
    order = _get_order(db, principal, args.get("order_number", ""))
    description = (args.get("description") or "").strip()[:1000]
    if not description:
        raise ToolError("Describe the problem.")
    issue = OrderIssue(
        order_id=order.id, customer_id=order.customer_id, category=category, description=description
    )
    db.add(issue)
    db.flush()
    return {
        "issue_id": issue.id,
        "order_number": order.order_number,
        "category": category,
        "status": "open",
        "message": "Issue recorded; support will follow up within 1 hour of opening.",
    }


def search_orders(db, principal, args):
    stmt = select(Order, Customer).join(Customer, Customer.id == Order.customer_id)
    if args.get("customer"):
        c = _find_customer(db, args["customer"])
        if c is None:
            return {"orders": [], "note": "No matching customer."}
        stmt = stmt.where(Order.customer_id == c.id)
    if args.get("status"):
        stmt = stmt.where(Order.status == args["status"])
    rows = db.execute(stmt.order_by(Order.placed_at.desc()).limit(15)).all()
    result = []
    for order, customer in rows:
        row = _order_row(db, order, principal)
        row["customer"] = {"name": customer.full_name, "email": customer.email}
        result.append(row)
    return {"orders": result}


def customer_profile(db, principal, args):
    c = _find_customer(db, args.get("customer", ""))
    if c is None:
        raise ToolError("Customer not found.")
    orders = db.scalars(
        select(Order).where(Order.customer_id == c.id).order_by(Order.placed_at.desc()).limit(5)
    ).all()
    profile = {
        "name": c.full_name,
        "email": c.email,
        "phone": c.phone,
        "city": c.city,
        "segment": c.segment,
        "orders_count": db.scalar(
            select(func.count()).select_from(Order).where(Order.customer_id == c.id)
        ),
        "recent_orders": [
            {
                "order_number": o.order_number,
                "status": o.status,
                "placed_at": o.placed_at.date().isoformat(),
            }
            for o in orders
        ],
    }
    if principal.role in {"finance", "admin"}:
        profile["lifetime_spend"] = round(
            db.scalar(
                select(func.coalesce(func.sum(Order.total), 0.0)).where(Order.customer_id == c.id)
            ),
            2,
        )
    return {"customer": profile}


def customer_balance(db, principal, args):
    c = _find_customer(db, args.get("customer", ""))
    if c is None:
        raise ToolError("Customer not found.")
    invs = db.scalars(
        select(Invoice).where(Invoice.customer_id == c.id).order_by(Invoice.due_at)
    ).all()
    now = datetime.now(UTC)
    rows = []
    for i in invs:
        due = i.due_at.replace(tzinfo=UTC) if i.due_at and i.due_at.tzinfo is None else i.due_at
        rows.append(
            {
                "invoice": i.invoice_number,
                "amount": i.amount,
                "paid": i.paid,
                "outstanding": round(i.amount - i.paid, 2),
                "status": i.status,
                "due": due.date().isoformat() if due else None,
                "overdue_days": max(0, (now - due).days) if due and i.amount > i.paid else 0,
            }
        )
    return {
        "customer": c.full_name,
        "email": c.email,
        "outstanding_balance": round(sum(r["outstanding"] for r in rows), 2),
        "invoices": rows,
    }


def list_invoices(db, principal, args):
    stmt = select(Invoice, Customer).join(Customer, Customer.id == Invoice.customer_id)
    if args.get("status"):
        stmt = stmt.where(Invoice.status == args["status"])
    totals = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(Invoice.amount), 0.0),
            func.coalesce(func.sum(Invoice.paid), 0.0),
        ).where(*([Invoice.status == args["status"]] if args.get("status") else []))
    ).one()
    rows = db.execute(stmt.order_by(Invoice.due_at).limit(20)).all()
    return {
        "count": totals[0],
        "total_invoiced": round(totals[1], 2),
        "total_outstanding": round(totals[1] - totals[2], 2),
        "note": "Totals cover ALL matching invoices; the list shows at most 20. Quote totals, never add them up.",
        "invoices": [
            {
                "invoice": i.invoice_number,
                "customer": c.full_name,
                "amount": i.amount,
                "outstanding": round(i.amount - i.paid, 2),
                "status": i.status,
            }
            for i, c in rows
        ],
    }


def revenue_summary(db, principal, args):
    total = db.scalar(
        select(func.coalesce(func.sum(Order.total), 0.0)).where(Order.status != "cancelled")
    )
    paid = db.scalar(select(func.coalesce(func.sum(Invoice.paid), 0.0)))
    billed = db.scalar(select(func.coalesce(func.sum(Invoice.amount), 0.0)))
    by_status = dict(db.execute(select(Order.status, func.count()).group_by(Order.status)).all())
    return {
        "orders_value": round(total, 2),
        "invoiced": round(billed, 2),
        "collected": round(paid, 2),
        "outstanding": round(billed - paid, 2),
        "orders_by_status": by_status,
    }


def sales_summary(db, principal, args):
    by_status = dict(db.execute(select(Order.status, func.count()).group_by(Order.status)).all())
    top = db.execute(
        select(Product.name, Product.sku, func.sum(OrderItem.quantity).label("units"))
        .join(OrderItem, OrderItem.product_id == Product.id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status != "cancelled")
        .group_by(Product.id)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(5)
    ).all()
    return {
        "orders_by_status": by_status,
        "top_products_by_units": [{"name": n, "sku": k, "units": int(u)} for n, k, u in top],
    }


def list_open_issues(db, principal, args):
    rows = db.execute(
        select(OrderIssue, Order)
        .join(Order, Order.id == OrderIssue.order_id)
        .where(OrderIssue.status == "open")
        .order_by(OrderIssue.created_at)
        .limit(15)
    ).all()
    return {
        "issues": [
            {
                "issue_id": i.id,
                "order_number": o.order_number,
                "category": i.category,
                "description": i.description,
            }
            for i, o in rows
        ]
    }


def shipments_overview(db, principal, args):
    stmt = select(Shipment, Order).join(Order, Order.id == Shipment.order_id)
    if args.get("status"):
        stmt = stmt.where(Shipment.status == args["status"])
    rows = db.execute(stmt.order_by(Shipment.eta).limit(20)).all()
    return {
        "shipments": [
            {
                "order_number": o.order_number,
                "carrier": s.carrier,
                "tracking": s.tracking_number,
                "status": s.status,
                "last_event": s.last_event,
                "eta": s.eta.date().isoformat() if s.eta else None,
            }
            for s, o in rows
        ]
    }


def low_stock(db, principal, args):
    rows = db.scalars(
        select(Product)
        .where(Product.stock <= int(args.get("threshold", 15)))
        .order_by(Product.stock)
        .limit(20)
    ).all()
    return {"low_stock": [{"sku": p.sku, "name": p.name, "stock": p.stock} for p in rows]}


_EXPR = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*([+\-*/x×÷])\s*(-?\d+(?:\.\d+)?)\s*$")


def calculate(db, principal, args):
    match = _EXPR.match(str(args.get("expression", "")))
    if not match:
        raise ToolError("Give one simple expression such as 12 * 7.")
    a, op, b = float(match.group(1)), match.group(2), float(match.group(3))
    if max(abs(a), abs(b)) > 1e12:
        raise ToolError("Numbers are too large.")
    if op in "/÷" and b == 0:
        raise ToolError("Division by zero is not allowed.")
    from app.memory.tools import _mcp_or_local

    mcp_op = {"x": "*", "×": "*", "÷": "/"}.get(op, op)
    expression = f"{match.group(1)} {mcp_op} {match.group(3)}"
    try:
        out = _mcp_or_local("calculate", {"expression": expression}, lambda: _local_calc(a, op, b))
        value = out["result"]
    except (ValueError, KeyError):
        value = _local_calc(a, op, b)["result"]
    return {
        "expression": args["expression"],
        "result": int(value) if float(value).is_integer() else round(value, 6),
    }


def _local_calc(a: float, op: str, b: float) -> dict:
    if op in "/÷":
        value = a / b
    elif op in "*x×":
        value = a * b
    else:
        value = a + b if op == "+" else a - b
    return {"result": value}


TOOLS: dict[str, RetailTool] = {
    t.name: t
    for t in [
        RetailTool(
            "order_status",
            "Status, items and tracking of one order by order number.",
            ALL,
            {"order_number": "e.g. NX-10042"},
            order_status,
        ),
        RetailTool(
            "calculate",
            "Evaluate one arithmetic expression like 12 * 7.",
            ALL,
            {"expression": "a op b"},
            calculate,
        ),
        RetailTool(
            "my_orders",
            "List the signed-in customer's recent orders.",
            CUSTOMER_ROLES,
            {"status": "optional status filter"},
            my_orders,
        ),
        RetailTool(
            "product_lookup",
            "Find products and their current price/availability.",
            ALL,
            {"query": "product name, category or SKU"},
            product_lookup,
        ),
        RetailTool(
            "report_order_issue",
            "Open an order problem (damaged, late, wrong_item, missing_item, refund, other).",
            CUSTOMER_ROLES | {"support"},
            {
                "order_number": "",
                "category": "damaged|late|wrong_item|missing_item|refund|other",
                "description": "",
            },
            report_order_issue,
            writes=True,
        ),
        RetailTool(
            "search_orders",
            "Search orders by customer name/email and/or status.",
            frozenset({"sales", "support", "logistics", "finance", "admin"}),
            {"customer": "name or email", "status": "optional"},
            search_orders,
        ),
        RetailTool(
            "customer_profile",
            "Customer contact data, segment and recent orders.",
            frozenset({"sales", "support", "finance", "admin"}),
            {"customer": "name or email"},
            customer_profile,
        ),
        RetailTool(
            "customer_balance",
            "Invoices, payments and outstanding balance for one customer.",
            frozenset({"finance"}),
            {"customer": "name or email"},
            customer_balance,
        ),
        RetailTool(
            "list_invoices",
            "List invoices, optionally by status (open, paid, overdue).",
            frozenset({"finance"}),
            {"status": "optional"},
            list_invoices,
        ),
        RetailTool(
            "revenue_summary",
            "Company totals: order value, invoiced, collected, outstanding.",
            frozenset({"finance"}),
            {},
            revenue_summary,
        ),
        RetailTool(
            "sales_summary",
            "Orders by status and best-selling products (units).",
            frozenset({"sales", "admin"}),
            {},
            sales_summary,
        ),
        RetailTool(
            "list_open_issues",
            "Open customer order issues.",
            frozenset({"support", "logistics"}),
            {},
            list_open_issues,
        ),
        RetailTool(
            "shipments_overview",
            "Shipments and carrier status.",
            frozenset({"logistics", "support"}),
            {"status": "optional"},
            shipments_overview,
        ),
        RetailTool(
            "low_stock",
            "Products at or below a stock threshold.",
            frozenset({"logistics", "sales", "finance"}),
            {"threshold": "default 15"},
            low_stock,
        ),
    ]
}


def tools_for(role: str) -> list[RetailTool]:
    return [t for t in TOOLS.values() if role in t.roles]


def execute_tool(db: Session, principal: Principal, name: str, args: dict) -> dict:
    """Run a retail tool without the approval gate (approvals endpoint only)."""
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool: {name}")
    if principal.role not in tool.roles:
        raise ToolDenied(f"Your role cannot use {name}.")
    if not isinstance(args, dict):
        raise ToolError("Invalid tool arguments.")
    clean = {str(k): v for k, v in args.items() if k in tool.params}
    return scrub_object(tool.run(db, principal, clean))


def run_tool(db: Session, principal: Principal, name: str, args: dict) -> dict:
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool: {name}")
    if principal.role not in tool.roles:
        raise ToolDenied(f"Your role cannot use {name}.")
    if not isinstance(args, dict):
        raise ToolError("Invalid tool arguments.")
    clean = {str(k): v for k, v in args.items() if k in tool.params}
    if tool.writes:
        from app.policy.engine import gate_tool  # late import: policy imports this module

        blocked = gate_tool(db, principal, name, clean)
        if blocked is not None:
            return blocked
    return scrub_object(tool.run(db, principal, clean))


from app.retail import (  # noqa: E402,F401  (registers role tools)
    tools_admin,
    tools_customer,
    tools_finance,
    tools_logistics,
    tools_sales,
    tools_support,
)
