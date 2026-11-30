"""Customer self-service tools: browse, track, cancel, return, report, comment, receipts.

Every customer tool derives the customer from the signed-in account. Order and issue lookups
for another customer's records answer exactly like a missing record.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime

from sqlalchemy import func, or_, select

from app.persistence.models import (
    AuditLog,
    Document,
    Invoice,
    Order,
    OrderIssue,
    OrderItem,
    Product,
    Shipment,
)
from app.retail.tools import (
    CUSTOMER_ROLES,
    TOOLS,
    RetailTool,
    ToolError,
    _get_order,
    _is_customer,
    _own_customer,
)
from app.retail.tools_support import (
    TERMINAL_STATUSES,
    add_note,
    audit,
    clean_text,
    get_issue,
    issue_row,
    notes_for,
    open_refund_request,
)

RETURN_WINDOW_DAYS = 30
OPENED_WINDOW_DAYS = 14
RESTOCKING_FEE_PCT = 10
RETURN_SHIPPING_EGP = 99.0
CONDITIONS = {"unopened", "opened", "defective"}


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def browse_products(db, principal, args):
    category = (args.get("category") or "").strip().lower()
    if not category:
        rows = db.execute(
            select(Product.category, func.count(), func.min(Product.price), func.max(Product.price))
            .group_by(Product.category)
            .order_by(Product.category)
        ).all()
        return {
            "categories": [
                {"category": c, "products": n, "from_price": lo, "to_price": hi}
                for c, n, lo, hi in rows
            ],
            "note": "Ask for one category to see its products.",
        }
    stmt = select(Product).where(func.lower(Product.category) == category)
    if args.get("max_price") not in (None, ""):
        try:
            stmt = stmt.where(Product.price <= float(args["max_price"]))
        except (TypeError, ValueError):
            raise ToolError("max_price must be a number.") from None
    if str(args.get("in_stock_only", "")).lower() in {"yes", "true", "1"}:
        stmt = stmt.where(Product.stock > 0)
    rows = db.scalars(stmt.order_by(Product.price).limit(20)).all()
    if not rows:
        return {"products": [], "note": "No products match. Try another category or budget."}
    return {
        "products": [
            {
                "sku": p.sku,
                "name": p.name,
                "category": p.category,
                "price": p.price,
                "currency": "EGP",
                "in_stock": p.stock > 0,
            }
            | (
                {"stock": p.stock}
                if not _is_customer(principal) and principal.role != "finance"
                else {}
            )
            for p in rows
        ]
    }


def track_shipment(db, principal, args):
    number = (args.get("order_number") or "").strip()
    tracking = (args.get("tracking_number") or "").strip()
    if not number and not tracking:
        raise ToolError("Give an order number or a tracking number.")
    if tracking and not number:
        found = db.scalar(
            select(Shipment).where(func.upper(Shipment.tracking_number) == tracking.upper())
        )
        if found is None:
            raise ToolError("Order not found.")
        number = db.get(Order, found.order_id).order_number
    order = _get_order(db, principal, number)
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    if shipment is None:
        return {
            "order_number": order.order_number,
            "order_status": order.status,
            "shipment": None,
            "message": "This order has not shipped yet."
            if order.status == "processing"
            else "There is no shipment on this order.",
            "message_ar": "لم يتم شحن الطلب بعد."
            if order.status == "processing"
            else "لا توجد شحنة لهذا الطلب.",
        }
    events = db.scalars(
        select(AuditLog)
        .where(AuditLog.resource_type == "shipment", AuditLog.resource_id == shipment.id)
        .order_by(AuditLog.created_at, AuditLog.id)
    ).all()
    history = []
    for e in events:
        d = json.loads(e.details_json or "{}")
        history.append(
            {
                "at": e.created_at.isoformat(timespec="seconds"),
                "status": d.get("status"),
                "event": d.get("event"),
            }
        )
    eta = _aware(shipment.eta)
    return {
        "order_number": order.order_number,
        "order_status": order.status,
        "shipment": {
            "carrier": shipment.carrier,
            "tracking_number": shipment.tracking_number,
            "status": shipment.status,
            "last_event": shipment.last_event,
            "eta": eta.date().isoformat() if eta else None,
            "overdue": bool(
                eta and shipment.status not in {"delivered", "returned"} and eta < datetime.now(UTC)
            ),
        },
        "history": history,
    }


def cancel_order(db, principal, args):
    order = _get_order(db, principal, args.get("order_number", ""))
    reason = clean_text(args.get("reason"), 300) or "No reason given"
    if order.status == "cancelled":
        raise ToolError("This order is already cancelled.")
    if order.status != "processing":
        raise ToolError(
            f"Order {order.order_number} is {order.status} and can no longer be cancelled. "
            "Delivered orders can be returned under the returns policy."
        )
    order.status = "cancelled"
    stamp = datetime.now(UTC).date().isoformat()
    order.notes = (order.notes + f"\n[{stamp}] cancelled by {principal.role}: {reason}").strip()
    invoice = db.scalar(select(Invoice).where(Invoice.order_id == order.id))
    refund = None
    if invoice is not None and invoice.paid > 0:
        issue = OrderIssue(
            order_id=order.id,
            customer_id=order.customer_id,
            category="refund",
            description=f"Automatic refund for cancelled order. Reason: {reason}"[:1000],
        )
        db.add(issue)
        db.flush()
        refund = open_refund_request(
            db, principal, issue, invoice.paid, "Order cancelled before shipping."
        )
    elif invoice is not None:
        invoice.status = "void"
    audit(
        db,
        principal,
        "order.cancel",
        "order",
        order.id,
        {"order_number": order.order_number, "reason": reason},
    )
    result = {
        "order_number": order.order_number,
        "status": "cancelled",
        "message": "Order cancelled at no charge.",
        "message_ar": "تم إلغاء الطلب بدون أي رسوم.",
    }
    if refund:
        result["refund"] = refund
        result["message"] = (
            "Order cancelled. A refund of what you paid was sent to finance for approval."
        )
        result["message_ar"] = (
            "تم إلغاء الطلب وإرسال طلب استرداد المبلغ المدفوع إلى القسم المالي للموافقة."
        )
    return result


def request_return(db, principal, args):
    order = _get_order(db, principal, args.get("order_number", ""))
    reason = clean_text(args.get("reason"), 500)
    if not reason:
        raise ToolError("Tell us why you want to return the item.")
    condition = str(args.get("condition") or "unopened").strip().lower()
    if condition not in CONDITIONS:
        raise ToolError("Condition must be unopened, opened or defective.")
    if order.status != "delivered":
        raise ToolError(
            f"Only delivered orders can be returned; order {order.order_number} is {order.status}."
        )
    items = db.execute(
        select(OrderItem, Product)
        .join(Product, Product.id == OrderItem.product_id)
        .where(OrderItem.order_id == order.id)
    ).all()
    sku = (args.get("sku") or "").strip().upper()
    chosen = [p for _, p in items if not sku or p.sku.upper() == sku]
    if not chosen:
        raise ToolError("That item is not on this order.")
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    delivered_at = _aware((shipment.eta if shipment else None) or order.placed_at)
    days = (datetime.now(UTC) - delivered_at).days
    window = RETURN_WINDOW_DAYS if condition == "unopened" else OPENED_WINDOW_DAYS
    if condition == "defective":
        window = 365
    if days > window:
        raise ToolError(
            f"The return window for {condition} items is {window} days from delivery; this order was delivered {days} days ago."
        )
    existing = db.scalar(
        select(OrderIssue).where(
            OrderIssue.order_id == order.id,
            OrderIssue.category == "return",
            OrderIssue.status.notin_(TERMINAL_STATUSES),
        )
    )
    if existing is not None:
        raise ToolError(f"A return is already open for this order (issue {existing.id[:8]}).")
    names = ", ".join(p.name for p in chosen)
    issue = OrderIssue(
        order_id=order.id,
        customer_id=order.customer_id,
        category="return",
        description=f"Return request ({condition}): {names}. Reason: {reason}"[:1000],
    )
    db.add(issue)
    db.flush()
    fee = condition == "opened"
    add_note(
        db,
        principal,
        issue,
        "Return requested; prepaid label to follow within 1 business day.",
        True,
    )
    audit(
        db,
        principal,
        "order.return_request",
        "order",
        order.id,
        {"order_number": order.order_number, "issue_id": issue.id, "condition": condition},
    )
    return {
        "issue_id": issue.id,
        "short_id": issue.id[:8],
        "order_number": order.order_number,
        "status": "open",
        "items": [p.name for p in chosen],
        "restocking_fee_pct": RESTOCKING_FEE_PCT if fee else 0,
        "return_shipping_egp": 0 if condition == "defective" else RETURN_SHIPPING_EGP,
        "message": "Return request received. You will get a prepaid label within 1 business day; drop the parcel within 14 days of receiving it.",
        "message_ar": "تم استلام طلب الإرجاع. ستصلك بطاقة شحن مدفوعة مسبقاً خلال يوم عمل واحد، وسلّم الطرد خلال 14 يوماً من استلامها.",
    }


def my_issues(db, principal, args):
    customer = _own_customer(db, principal)
    stmt = select(OrderIssue).where(OrderIssue.customer_id == customer.id)
    if args.get("status"):
        stmt = stmt.where(OrderIssue.status == str(args["status"]).lower())
    rows = db.scalars(stmt.order_by(OrderIssue.created_at.desc()).limit(10)).all()
    out = []
    for issue in rows:
        row = issue_row(db, issue, staff=False)
        notes = notes_for(db, issue, customer_view=True)
        row["latest_update"] = notes[-1]["text"] if notes else None
        out.append(row)
    return {"issues": out}


def add_issue_comment(db, principal, args):
    issue = get_issue(db, principal, args.get("issue_id", ""))
    text = clean_text(args.get("comment"))
    if not text:
        raise ToolError("Write your message.")
    if issue.status in TERMINAL_STATUSES:
        raise ToolError("This issue is closed. Open a new problem report if you need more help.")
    add_note(db, principal, issue, text, visible_to_customer=True)
    if issue.status == "waiting_customer":
        issue.status = "in_progress"
    return {
        "issue_id": issue.id,
        "status": issue.status,
        "message": "Your message was added for the support team.",
    }


def attach_receipt(db, principal, args):
    order = _get_order(db, principal, args.get("order_number", ""))
    key = (args.get("document") or "").strip()
    if not key:
        raise ToolError("Say which uploaded file is the receipt (its title or id).")
    scope = f"private:{principal.user_id}"
    base = select(Document).where(
        Document.scope == scope,
        Document.owner_id == principal.user_id,
        Document.deleted_at.is_(None),
    )
    docs = db.scalars(
        base.where(
            or_(
                func.lower(Document.id).like(f"{key.lower()}%"),
                func.lower(Document.title).like(f"%{key.lower()}%"),
            )
        )
    ).all()
    if not docs:
        raise ToolError("I could not find that file among your uploads. Upload it first.")
    if len(docs) > 1:
        raise ToolError("More than one upload matches; use the exact title or id.")
    doc = docs[0]
    issue = None
    if args.get("issue_id"):
        issue = get_issue(db, principal, args["issue_id"])
        if issue.order_id != order.id:
            raise ToolError("Issue not found.")
    audit(
        db,
        principal,
        "receipt.attach",
        "order",
        order.id,
        {"document_id": doc.id, "title": doc.title, "order_number": order.order_number},
    )
    if issue is not None:
        add_note(db, principal, issue, f"Customer attached receipt: {doc.title}", True)
    return {
        "order_number": order.order_number,
        "attached": doc.title,
        "issue_id": issue.id if issue else None,
        "message": "Receipt linked to your order. Only you and the support team handling it can use it.",
    }


TOOLS.update(
    {
        t.name: t
        for t in [
            RetailTool(
                "browse_products",
                "Browse the catalogue: no category lists categories; give a category to list products.",
                frozenset(CUSTOMER_ROLES | {"sales", "support", "logistics", "finance", "admin"}),
                {"category": "optional", "max_price": "optional EGP", "in_stock_only": "yes|no"},
                browse_products,
            ),
            RetailTool(
                "track_shipment",
                "Shipment status and event history by order number or tracking number.",
                frozenset(CUSTOMER_ROLES | {"sales", "support", "logistics", "finance", "admin"}),
                {"order_number": "", "tracking_number": "alternative"},
                track_shipment,
            ),
            RetailTool(
                "cancel_order",
                "Cancel an order that is still processing; refunds anything already paid via finance.",
                CUSTOMER_ROLES | {"support", "admin"},
                {"order_number": "", "reason": ""},
                cancel_order,
                writes=True,
            ),
            RetailTool(
                "request_return",
                "Request a return for a delivered order (checks the return window).",
                CUSTOMER_ROLES | {"support"},
                {
                    "order_number": "",
                    "sku": "optional",
                    "reason": "",
                    "condition": "unopened|opened|defective",
                },
                request_return,
                writes=True,
            ),
            RetailTool(
                "my_issues",
                "List the signed-in customer's problem reports with their latest public update.",
                CUSTOMER_ROLES,
                {"status": "optional"},
                my_issues,
            ),
            RetailTool(
                "add_issue_comment",
                "Add a message from the customer to one of their own open issues.",
                CUSTOMER_ROLES,
                {"issue_id": "", "comment": ""},
                add_issue_comment,
                writes=True,
            ),
            RetailTool(
                "attach_receipt",
                "Link one of the customer's own uploaded files (receipt) to an order and optional issue.",
                CUSTOMER_ROLES,
                {"order_number": "", "document": "upload title or id", "issue_id": "optional"},
                attach_receipt,
                writes=True,
            ),
        ]
    }
)


def _audited(original: RetailTool) -> RetailTool:
    """Existing write tool kept as is, plus an audit row for who opened which issue."""

    def run(db, principal, args):
        result = original.run(db, principal, args)
        audit(
            db,
            principal,
            "issue.report",
            "order_issue",
            result["issue_id"],
            {"order_number": result["order_number"], "category": result["category"]},
        )
        return result

    return replace(original, run=run)


TOOLS["report_order_issue"] = _audited(TOOLS["report_order_issue"])
