"""Feature logic shared by REST routes and chat tools. Scope (whose rows) always comes from the
principal; every write is reached through `run_tool`, so the approval policy gates it."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.features.catalog import SPECS
from app.features.models import (
    CustomerPreference,
    Quote,
    SavedAddress,
    ShipmentExceptionLog,
    TicketMeta,
)
from app.memory.models import CUSTOMER_VISIBLE, OrderCaseNote
from app.persistence.models import (
    AuditLog,
    Customer,
    Invoice,
    Order,
    OrderIssue,
    Product,
    Shipment,
)
from app.retail.tools import ToolError, _get_order, _own_customer
from app.retail.tools_customer import OPENED_WINDOW_DAYS, RETURN_WINDOW_DAYS
from app.retail.tools_support import TERMINAL_STATUSES, latest_refund_request

STEPS = ["placed", "processing", "shipped", "in_transit", "out_for_delivery", "delivered"]
SHIPMENT_STEP = {
    "label_created": "shipped",
    "in_transit": "in_transit",
    "delayed": "in_transit",
    "out_for_delivery": "out_for_delivery",
    "delivered": "delivered",
}
ORDER_STEP = {"processing": "processing", "shipped": "shipped", "delivered": "delivered"}
PRIORITIES = ("P1", "P2", "P3", "P4")
# Support handbook: first response and target resolution per priority.
SLA = {"P1": (15, 4 * 60), "P2": (60, 24 * 60), "P3": (60, 48 * 60), "P4": (240, 72 * 60)}
CATEGORY_PRIORITY = {
    "damaged": "P2",
    "wrong_item": "P2",
    "late": "P3",
    "missing_item": "P3",
    "return": "P3",
    "exchange": "P3",
    "refund": "P3",
}
CONTACT_CHANNELS = ("email", "sms", "whatsapp")
DELIVERY_WINDOWS = ("any", "morning", "afternoon", "evening")
EXCEPTION_RESOLUTIONS = ("reship", "hold_at_hub", "contact_customer", "claim_carrier")
QUOTE_STATUSES = ("draft", "sent", "accepted", "declined", "expired")
QUOTE_VALID_DAYS = 14


def aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def iso(value: datetime | None) -> str | None:
    value = aware(value)
    return value.isoformat(timespec="seconds") if value else None


def clean(value: object, limit: int = 200) -> str:
    return " ".join(str(value or "").split())[:limit]


# ---- order tracking -----------------------------------------------------------------------------


def order_tracking(db: Session, principal: Principal, number: str) -> dict:
    order = _get_order(db, principal, number)
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    placed = aware(order.placed_at)
    reached = {"placed"}
    exception = None
    if order.status == "cancelled":
        exception = "cancelled"
    else:
        step = ORDER_STEP.get(order.status)
        if shipment is not None:
            step = SHIPMENT_STEP.get(shipment.status, step)
            if shipment.status in ("lost", "returned"):
                exception = shipment.status
        if step is None:
            step = "processing"
        reached |= set(STEPS[: STEPS.index(step) + 1])
    current = next((s for s in STEPS if s not in reached), None)
    steps = []
    for s in STEPS:
        state = (
            "done" if s in reached else ("current" if s == current and not exception else "todo")
        )
        at = iso(placed) if s == "placed" else None
        if s == "delivered" and s in reached and shipment is not None:
            at = iso(shipment.eta)
        steps.append({"key": s, "state": state, "at": at})
    events = [
        {"at": iso(n.created_at), "kind": n.kind, "text": n.body}
        for n in db.scalars(
            select(OrderCaseNote)
            .where(OrderCaseNote.order_id == order.id, OrderCaseNote.visibility == CUSTOMER_VISIBLE)
            .order_by(OrderCaseNote.created_at, OrderCaseNote.id)
        )
    ]
    events.insert(
        0, {"at": iso(placed), "kind": "order", "text": f"Order {order.order_number} placed"}
    )
    if shipment is not None and shipment.last_event:
        events.append({"at": iso(shipment.eta), "kind": "shipment", "text": shipment.last_event})
    row = {
        "order_number": order.order_number,
        "status": order.status,
        "total": order.total,
        "currency": order.currency,
        "placed_at": iso(placed),
        "steps": steps,
        "exception": exception,
        "events": events,
        "shipment": None,
        "return": return_window(db, order, shipment),
    }
    if shipment is not None:
        row["shipment"] = {
            "carrier": shipment.carrier,
            "tracking_number": shipment.tracking_number,
            "status": shipment.status,
            "last_event": shipment.last_event,
            "eta": iso(shipment.eta),
        }
    return row


def return_window(db: Session, order: Order, shipment: Shipment | None) -> dict:
    if order.status != "delivered":
        return {"eligible": False, "reason": "Only delivered orders can be returned."}
    delivered_at = aware((shipment.eta if shipment else None) or order.placed_at)
    days = (datetime.now(UTC) - delivered_at).days
    left = RETURN_WINDOW_DAYS - days
    open_case = db.scalar(
        select(OrderIssue).where(
            OrderIssue.order_id == order.id,
            OrderIssue.category.in_(("return", "exchange")),
            OrderIssue.status.notin_(TERMINAL_STATUSES),
        )
    )
    if open_case is not None:
        return {
            "eligible": False,
            "reason": "A return or exchange is already open.",
            "issue_id": open_case.id[:8],
        }
    if left < 0:
        return {
            "eligible": False,
            "reason": f"The {RETURN_WINDOW_DAYS}-day window ended {-left} days ago.",
        }
    return {
        "eligible": True,
        "days_left": left,
        "opened_days": min(left, OPENED_WINDOW_DAYS - days),
    }


def my_orders(db: Session, principal: Principal) -> list[dict]:
    customer = _own_customer(db, principal)
    orders = db.scalars(
        select(Order)
        .where(Order.customer_id == customer.id)
        .order_by(Order.placed_at.desc())
        .limit(50)
    ).all()
    out = []
    for order in orders:
        t = order_tracking(db, principal, order.order_number)
        out.append(
            {
                k: t[k]
                for k in (
                    "order_number",
                    "status",
                    "total",
                    "currency",
                    "placed_at",
                    "steps",
                    "exception",
                    "shipment",
                    "return",
                )
            }
        )
    return out


def my_cases(db: Session, principal: Principal) -> list[dict]:
    customer = _own_customer(db, principal)
    rows = db.scalars(
        select(OrderIssue)
        .where(
            OrderIssue.customer_id == customer.id, OrderIssue.category.in_(("return", "exchange"))
        )
        .order_by(OrderIssue.created_at.desc())
    ).all()
    return [
        {
            "issue_id": r.id,
            "short_id": r.id[:8],
            "kind": r.category,
            "status": r.status,
            "order_number": db.get(Order, r.order_id).order_number,
            "description": r.description,
            "opened_at": iso(r.created_at),
        }
        for r in rows
    ]


# ---- exchange (a return that names the replacement) -------------------------------------------


def check_exchange(db: Session, args: dict) -> None:
    """Validate the replacement before an approval is created, so the customer is never asked
    to confirm something that cannot work."""
    new = db.scalar(
        select(Product).where(
            func.upper(Product.sku) == clean(args.get("exchange_sku"), 40).upper()
        )
    )
    if new is None:
        raise ToolError("Choose the SKU of the replacement product (exchange_sku).")
    if new.stock < 1:
        raise ToolError(f"{new.name} is out of stock.")


def request_exchange(db: Session, principal: Principal, args: dict) -> dict:
    from app.retail import tools_customer

    new_sku = clean(args.get("exchange_sku"), 40).upper()
    new = db.scalar(select(Product).where(func.upper(Product.sku) == new_sku))
    if new is None:
        raise ToolError("Choose the SKU of the replacement product (exchange_sku).")
    if new.stock < 1:
        raise ToolError(f"{new.name} is out of stock.")
    order = _get_order(db, principal, args.get("order_number", ""))
    sku = clean(args.get("sku"), 40).upper()
    from app.persistence.models import OrderItem

    items = db.execute(
        select(OrderItem, Product)
        .join(Product, Product.id == OrderItem.product_id)
        .where(OrderItem.order_id == order.id)
    ).all()
    old = next((p for _, p in items if not sku or p.sku.upper() == sku), None)
    if old is None:
        raise ToolError("That item is not on this order.")
    base = tools_customer.request_return(
        db,
        principal,
        {**args, "sku": old.sku, "reason": f"Exchange for {new.name}: {args.get('reason', '')}"},
    )
    issue = db.get(OrderIssue, base["issue_id"])
    issue.category = "exchange"
    issue.description = (
        f"Exchange ({args.get('condition') or 'unopened'}): {old.name} for "
        f"{new.name}. Reason: {clean(args.get('reason'), 400)}"
    )[:1000]
    diff = round(new.price - old.price, 2)
    return {
        "issue_id": issue.id,
        "short_id": issue.id[:8],
        "order_number": order.order_number,
        "status": "open",
        "kind": "exchange",
        "from": old.name,
        "to": new.name,
        "price_difference": diff,
        "currency": order.currency,
        "message": (
            "You pay the difference when the new item ships."
            if diff > 0
            else "The difference is refunded after we receive the item."
            if diff < 0
            else "Same price, no payment needed."
        ),
    }


# ---- addresses and preferences -----------------------------------------------------------------


def address_row(a: SavedAddress) -> dict:
    return {
        "id": a.id,
        "label": a.label,
        "recipient": a.recipient,
        "line1": a.line1,
        "line2": a.line2,
        "city": a.city,
        "governorate": a.governorate,
        "postal_code": a.postal_code,
        "phone": a.phone,
        "is_default": a.is_default,
    }


def list_addresses(db: Session, principal: Principal) -> list[dict]:
    c = _own_customer(db, principal)
    rows = db.scalars(
        select(SavedAddress)
        .where(SavedAddress.customer_id == c.id)
        .order_by(SavedAddress.is_default.desc(), SavedAddress.created_at)
    ).all()
    return [address_row(a) for a in rows]


def save_address(db: Session, principal: Principal, args: dict) -> dict:
    c = _own_customer(db, principal)
    existing = None
    if args.get("id"):
        existing = db.get(SavedAddress, str(args["id"]))
        if existing is None or existing.customer_id != c.id:
            raise ToolError("Address not found.")
    fields = {
        k: clean(args.get(k), 200)
        for k in (
            "label",
            "recipient",
            "line1",
            "line2",
            "city",
            "governorate",
            "postal_code",
            "phone",
        )
    }
    if existing is not None:
        fields = {k: v for k, v in fields.items() if k in args}
    for need in ("label", "recipient", "line1", "city") if existing is None else ():
        if not fields[need]:
            raise ToolError(f"Address needs {need.replace('_', ' ')}.")
    count = db.scalar(
        select(func.count()).select_from(SavedAddress).where(SavedAddress.customer_id == c.id)
    )
    if existing is None and count >= 10:
        raise ToolError("You can save up to 10 addresses.")
    addr = existing or SavedAddress(customer_id=c.id, **{k: fields[k] for k in fields})
    for k, v in fields.items():
        setattr(addr, k, v)
    if existing is None:
        db.add(addr)
        db.flush()
    make_default = str(args.get("is_default", "")).lower() in {"1", "true", "yes"} or count == 0
    if make_default:
        for other in db.scalars(select(SavedAddress).where(SavedAddress.customer_id == c.id)):
            other.is_default = other.id == addr.id
    db.flush()
    return {"address": address_row(addr)}


def delete_address(db: Session, principal: Principal, args: dict) -> dict:
    c = _own_customer(db, principal)
    addr = db.get(SavedAddress, str(args.get("id", "")))
    if addr is None or addr.customer_id != c.id:
        raise ToolError("Address not found.")
    was_default = addr.is_default
    db.delete(addr)
    db.flush()
    if was_default:
        nxt = db.scalar(
            select(SavedAddress)
            .where(SavedAddress.customer_id == c.id)
            .order_by(SavedAddress.created_at)
        )
        if nxt is not None:
            nxt.is_default = True
    return {"deleted": True}


def pref_row(p: CustomerPreference | None) -> dict:
    if p is None:
        return {
            "language": "en",
            "currency": "EGP",
            "contact_channel": "email",
            "delivery_window": "any",
            "notify_orders": True,
            "marketing": False,
        }
    return {
        "language": p.language,
        "currency": p.currency,
        "contact_channel": p.contact_channel,
        "delivery_window": p.delivery_window,
        "notify_orders": p.notify_orders,
        "marketing": p.marketing,
    }


def get_preferences(db: Session, principal: Principal) -> dict:
    c = _own_customer(db, principal)
    return pref_row(db.get(CustomerPreference, c.id))


def _flag(value: object) -> bool:
    return value is True or str(value).lower() in {"1", "true", "yes", "on"}


def set_preferences(db: Session, principal: Principal, args: dict) -> dict:
    c = _own_customer(db, principal)
    p = db.get(CustomerPreference, c.id)
    if p is None:
        p = CustomerPreference(customer_id=c.id)
        db.add(p)
    if "language" in args:
        if args["language"] not in ("en", "ar"):
            raise ToolError("Language must be en or ar.")
        p.language = args["language"]
    if "currency" in args:
        if str(args["currency"]).upper() not in ("EGP", "USD"):
            raise ToolError("Currency must be EGP or USD.")
        p.currency = str(args["currency"]).upper()
    if "contact_channel" in args:
        if args["contact_channel"] not in CONTACT_CHANNELS:
            raise ToolError(f"Contact channel must be one of {', '.join(CONTACT_CHANNELS)}.")
        p.contact_channel = args["contact_channel"]
    if "delivery_window" in args:
        if args["delivery_window"] not in DELIVERY_WINDOWS:
            raise ToolError(f"Delivery window must be one of {', '.join(DELIVERY_WINDOWS)}.")
        p.delivery_window = args["delivery_window"]
    if "notify_orders" in args:
        p.notify_orders = _flag(args["notify_orders"])
    if "marketing" in args:
        p.marketing = _flag(args["marketing"])
    p.updated_at = datetime.now(UTC)
    db.flush()
    return {"preferences": pref_row(p)}


# ---- product compare ---------------------------------------------------------------------------


def compare_products(db: Session, skus: list[str]) -> dict:
    keys = []
    for s in skus:
        s = clean(s, 40).upper()
        if s and s not in keys:
            keys.append(s)
    if not 2 <= len(keys) <= 4:
        raise ToolError("Pick 2 to 4 products to compare.")
    products = []
    for k in keys:
        p = db.scalar(select(Product).where(func.upper(Product.sku) == k))
        if p is None:
            raise ToolError(f"Unknown product SKU: {k}")
        products.append(p)
    spec_keys: list[str] = []
    for p in products:
        for name in SPECS.get(p.sku, {}):
            if name not in spec_keys:
                spec_keys.append(name)
    rows = [
        {"spec": name, "values": [SPECS.get(p.sku, {}).get(name, "") for p in products]}
        for name in spec_keys
    ]
    cheapest = min(products, key=lambda p: p.price)
    return {
        "products": [
            {
                "sku": p.sku,
                "name": p.name,
                "category": p.category,
                "price": p.price,
                "currency": "EGP",
                "availability": "out_of_stock"
                if p.stock < 1
                else "low_stock"
                if p.stock < 10
                else "in_stock",
            }
            for p in products
        ],
        "specs": rows,
        "same_category": len({p.category for p in products}) == 1,
        "lowest_price": cheapest.sku,
        "price_gap": round(max(p.price for p in products) - cheapest.price, 2),
    }


def list_products(db: Session, q: str = "") -> list[dict]:
    stmt = select(Product).order_by(Product.category, Product.name)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Product.name).like(like)
            | func.lower(Product.sku).like(like)
            | func.lower(Product.category).like(like)
        )
    return [
        {"sku": p.sku, "name": p.name, "category": p.category, "price": p.price, "stock": p.stock}
        for p in db.scalars(stmt.limit(60))
    ]


# ---- sales: quotes ------------------------------------------------------------------------------


def quote_row(db: Session, q: Quote) -> dict:
    c = db.get(Customer, q.customer_id)
    valid = aware(q.valid_until)
    status = q.status
    if status == "sent" and valid is not None and valid < datetime.now(UTC):
        status = "expired"
    return {
        "id": q.id,
        "number": q.number,
        "status": status,
        "customer": {"name": c.full_name, "email": c.email, "segment": c.segment},
        "lines": json.loads(q.lines_json),
        "subtotal": q.subtotal,
        "discount_pct": q.discount_pct,
        "total": q.total,
        "currency": q.currency,
        "notes": q.notes,
        "valid_until": iso(q.valid_until),
        "created_at": iso(q.created_at),
        "sent_at": iso(q.sent_at),
    }


def create_quote(db: Session, principal: Principal, args: dict) -> dict:
    from app.retail import tools_sales

    result = tools_sales.draft_quote(db, principal, args)["quote"]
    customer = tools_sales._find_customer(db, args.get("customer", ""))
    n = (db.scalar(select(func.count()).select_from(Quote)) or 0) + 1
    number = f"Q-{datetime.now(UTC).year}-{n:04d}"
    while db.scalar(select(Quote.id).where(Quote.number == number)):
        n += 1
        number = f"Q-{datetime.now(UTC).year}-{n:04d}"
    q = Quote(
        number=number,
        customer_id=customer.id,
        created_by=principal.user_id,
        lines_json=json.dumps(result["lines"]),
        subtotal=result["subtotal"],
        discount_pct=result["discount_pct"],
        total=result["total"],
        notes=clean(args.get("notes"), 400),
    )
    db.add(q)
    db.flush()
    return {"quote": quote_row(db, q)}


def get_quote(db: Session, number: str) -> Quote:
    q = db.scalar(select(Quote).where(func.upper(Quote.number) == clean(number, 24).upper()))
    if q is None:
        raise ToolError("Quote not found.")
    return q


def send_quote(db: Session, principal: Principal, args: dict) -> dict:
    q = get_quote(db, args.get("number", ""))
    if q.status not in ("draft", "sent"):
        raise ToolError(f"A {q.status} quote cannot be sent.")
    if principal.role != "admin" and q.created_by != principal.user_id:
        raise ToolError("Only the author or an admin can send this quote.")
    q.status = "sent"
    q.sent_at = datetime.now(UTC)
    q.valid_until = q.sent_at + timedelta(days=QUOTE_VALID_DAYS)
    db.flush()
    return {"quote": quote_row(db, q), "note": f"Quote sent; valid for {QUOTE_VALID_DAYS} days."}


def set_quote_outcome(db: Session, principal: Principal, args: dict) -> dict:
    q = get_quote(db, args.get("number", ""))
    outcome = clean(args.get("outcome"), 12).lower()
    if outcome not in ("accepted", "declined"):
        raise ToolError("Outcome must be accepted or declined.")
    if q.status != "sent":
        raise ToolError("Only a sent quote can be accepted or declined.")
    q.status = outcome
    db.flush()
    return {"quote": quote_row(db, q)}


def quote_pipeline(db: Session) -> dict:
    rows = db.scalars(select(Quote).order_by(Quote.created_at.desc()).limit(200)).all()
    quotes = [quote_row(db, q) for q in rows]
    stages = {s: {"count": 0, "value": 0.0} for s in QUOTE_STATUSES}
    for q in quotes:
        stages[q["status"]]["count"] += 1
        stages[q["status"]]["value"] = round(stages[q["status"]]["value"] + q["total"], 2)
    decided = stages["accepted"]["count"] + stages["declined"]["count"]
    return {
        "stages": stages,
        "quotes": quotes,
        "win_rate": round(stages["accepted"]["count"] / decided, 2) if decided else None,
        "open_value": round(stages["draft"]["value"] + stages["sent"]["value"], 2),
    }


# ---- support: queue and SLA --------------------------------------------------------------------


def ticket_priority(issue: OrderIssue, meta: TicketMeta | None) -> str:
    if meta is not None:
        return meta.priority
    return CATEGORY_PRIORITY.get(issue.category, "P3")


def support_queue(db: Session, principal: Principal) -> dict:
    now = datetime.now(UTC)
    issues = db.scalars(
        select(OrderIssue)
        .where(OrderIssue.status.notin_(TERMINAL_STATUSES))
        .order_by(OrderIssue.created_at)
    ).all()
    items = []
    for i in issues:
        meta = db.get(TicketMeta, i.id)
        pr = ticket_priority(i, meta)
        first_min, resolve_min = SLA[pr]
        opened = aware(i.created_at)
        respond_due = opened + timedelta(minutes=first_min)
        resolve_due = opened + timedelta(minutes=resolve_min)
        responded = meta is not None and meta.first_response_at is not None
        if i.status == "refund_pending":
            state = "with_finance"
        elif now > resolve_due:
            state = "breached"
        elif not responded and now > respond_due:
            state = "response_overdue"
        elif (resolve_due - now) < timedelta(minutes=resolve_min * 0.25):
            state = "at_risk"
        else:
            state = "on_track"
        c = db.get(Customer, i.customer_id)
        o = db.get(Order, i.order_id)
        items.append(
            {
                "issue_id": i.id,
                "short_id": i.id[:8],
                "order_number": o.order_number,
                "customer": {"name": c.full_name, "segment": c.segment},
                "category": i.category,
                "status": i.status,
                "description": i.description,
                "priority": pr,
                "assignee_id": meta.assignee_id if meta else None,
                "responded": responded,
                "respond_due": iso(respond_due),
                "resolve_due": iso(resolve_due),
                "sla": state,
                "age_hours": round((now - opened).total_seconds() / 3600, 1),
            }
        )
    order = {"breached": 0, "response_overdue": 1, "at_risk": 2, "on_track": 3, "with_finance": 4}
    items.sort(key=lambda r: (order[r["sla"]], r["priority"], -r["age_hours"]))
    counts = {k: sum(1 for r in items if r["sla"] == k) for k in order}
    return {
        "tickets": items,
        "counts": counts,
        "targets": {
            p: {"first_response_min": a, "resolution_hours": b // 60} for p, (a, b) in SLA.items()
        },
    }


def triage_ticket(db: Session, principal: Principal, args: dict) -> dict:
    from app.retail.tools_support import get_issue

    issue = get_issue(db, principal, args.get("issue_id", ""))
    meta = db.get(TicketMeta, issue.id)
    if meta is None:
        meta = TicketMeta(issue_id=issue.id, priority=ticket_priority(issue, None))
        db.add(meta)
    if args.get("priority"):
        pr = clean(args["priority"], 3).upper()
        if pr not in PRIORITIES:
            raise ToolError("Priority must be P1, P2, P3 or P4.")
        meta.priority = pr
    if _flag(args.get("assign_to_me")):
        meta.assignee_id = principal.user_id
    if _flag(args.get("first_response")) and meta.first_response_at is None:
        meta.first_response_at = datetime.now(UTC)
    meta.updated_at = datetime.now(UTC)
    db.flush()
    return {
        "issue_id": issue.id,
        "priority": meta.priority,
        "assignee_id": meta.assignee_id,
        "responded": meta.first_response_at is not None,
    }


# ---- logistics: shipment exceptions ------------------------------------------------------------


def shipment_exceptions(db: Session) -> dict:
    now = datetime.now(UTC)
    rows = db.execute(select(Shipment, Order).join(Order, Order.id == Shipment.order_id)).all()
    out = []
    for s, o in rows:
        if s.status in ("delivered", "returned"):
            continue
        eta = aware(s.eta)
        late = (now - eta).days if eta and eta < now else 0
        if s.status not in ("delayed", "lost") and late <= 0:
            continue
        last = db.scalar(
            select(ShipmentExceptionLog)
            .where(ShipmentExceptionLog.shipment_id == s.id)
            .order_by(ShipmentExceptionLog.created_at.desc())
            .limit(1)
        )
        c = db.get(Customer, o.customer_id)
        severity = (
            "critical" if s.status == "lost" or late >= 5 else "high" if late >= 2 else "watch"
        )
        out.append(
            {
                "shipment_id": s.id,
                "order_number": o.order_number,
                "carrier": s.carrier,
                "tracking": s.tracking_number,
                "status": s.status,
                "last_event": s.last_event,
                "eta": iso(eta),
                "days_late": late,
                "severity": severity,
                "customer": {"name": c.full_name, "city": c.city},
                "handled": None
                if last is None
                else {"resolution": last.resolution, "note": last.note, "at": iso(last.created_at)},
            }
        )
    rank = {"critical": 0, "high": 1, "watch": 2}
    out.sort(key=lambda r: (r["handled"] is not None, rank[r["severity"]], -r["days_late"]))
    by_carrier: dict[str, int] = {}
    for r in out:
        by_carrier[r["carrier"]] = by_carrier.get(r["carrier"], 0) + 1
    return {
        "exceptions": out,
        "by_carrier": by_carrier,
        "unhandled": sum(1 for r in out if r["handled"] is None),
    }


def resolve_shipment_exception(db: Session, principal: Principal, args: dict) -> dict:
    order = _get_order(db, principal, args.get("order_number", ""))
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    if shipment is None:
        raise ToolError("This order has no shipment.")
    resolution = clean(args.get("resolution"), 24).lower()
    if resolution not in EXCEPTION_RESOLUTIONS:
        raise ToolError(f"Resolution must be one of: {', '.join(EXCEPTION_RESOLUTIONS)}.")
    note = clean(args.get("note"), 400)
    if not note:
        raise ToolError("Say what was done.")
    db.add(
        ShipmentExceptionLog(
            shipment_id=shipment.id, resolution=resolution, note=note, actor_id=principal.user_id
        )
    )
    from app.memory import timeline

    texts = {
        "reship": "We are sending a replacement parcel.",
        "contact_customer": "Our logistics team contacted you about your delivery.",
        "hold_at_hub": "Your parcel is held safely at the hub while we sort out the delay.",
        "claim_carrier": "We opened a claim with the carrier for your parcel.",
    }
    timeline.add_entry(
        db,
        order,
        principal,
        body=f"{texts[resolution]} {note}",
        visibility=CUSTOMER_VISIBLE,
        kind="shipment",
    )
    db.flush()
    return {"order_number": order.order_number, "resolution": resolution, "note": note}


# ---- finance: refund and invoice queue ---------------------------------------------------------


def finance_queue(db: Session) -> dict:
    now = datetime.now(UTC)
    pending = db.scalars(
        select(OrderIssue)
        .where(OrderIssue.status == "refund_pending")
        .order_by(OrderIssue.created_at)
    ).all()
    refunds = []
    for i in pending:
        req = latest_refund_request(db, i) or {}
        o = db.get(Order, i.order_id)
        c = db.get(Customer, i.customer_id)
        row = db.scalar(
            select(AuditLog)
            .where(AuditLog.resource_id == i.id, AuditLog.action == "issue.refund_request")
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )
        waiting = (now - aware(row.created_at)).total_seconds() / 3600 if row else 0
        refunds.append(
            {
                "issue_id": i.id,
                "short_id": i.id[:8],
                "order_number": o.order_number,
                "customer": c.full_name,
                "amount": req.get("amount"),
                "currency": req.get("currency", o.currency),
                "reason": req.get("reason", ""),
                "category": i.category,
                "waiting_hours": round(waiting, 1),
            }
        )
    invoices = []
    for inv, o in db.execute(
        select(Invoice, Order)
        .join(Order, Order.id == Invoice.order_id)
        .where(Invoice.status.in_(("open", "partially_paid")))
        .order_by(Invoice.due_at)
    ).all():
        due = aware(inv.due_at)
        outstanding = round(inv.amount - inv.paid, 2)
        if outstanding <= 0:
            continue
        c = db.get(Customer, inv.customer_id)
        days = (now - due).days if due and due < now else 0
        invoices.append(
            {
                "invoice_number": inv.invoice_number,
                "order_number": o.order_number,
                "customer": c.full_name,
                "amount": inv.amount,
                "paid": inv.paid,
                "outstanding": outstanding,
                "currency": o.currency,
                "due_at": iso(due),
                "days_overdue": days,
                "overdue": days > 0,
            }
        )
    invoices.sort(key=lambda r: -r["days_overdue"])
    totals: dict[str, float] = {}
    for r in refunds:
        totals[r["currency"]] = round(totals.get(r["currency"], 0) + float(r["amount"] or 0), 2)
    return {
        "refunds": refunds,
        "invoices": invoices[:40],
        "refund_totals": totals,
        "overdue_count": sum(1 for r in invoices if r["overdue"]),
    }
