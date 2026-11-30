"""Logistics tools: dispatch, shipment status/delay/exception updates, stock and reorder requests.

Shipment and order changes are visible at once to customers (``order_status``, ``track_shipment``)
and support (``shipments_overview``, issue notes). Stock changes need an approval record; the
approval and the stock change are both audited.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.persistence.models import Approval, Order, OrderIssue, OrderItem, Product, Shipment
from app.retail.tools import TOOLS, RetailTool, ToolError, _get_order
from app.retail.tools_customer import _aware
from app.retail.tools_support import TERMINAL_STATUSES, add_note, audit, clean_text

CARRIERS = {"swiftship": "SwiftShip", "cityrun": "CityRun"}
SHIPMENT_STATUSES = {
    "in_transit",
    "out_for_delivery",
    "delayed",
    "exception",
    "delivered",
    "returned",
}
# allowed next statuses; delivered can only become returned, returned is final
NEXT = {
    "label_created": SHIPMENT_STATUSES - {"returned", "delivered"} | {"delivered"},
    "in_transit": SHIPMENT_STATUSES - {"returned"},
    "out_for_delivery": SHIPMENT_STATUSES - {"returned"},
    "delayed": SHIPMENT_STATUSES - {"returned"},
    "exception": SHIPMENT_STATUSES - {"returned"},
    "delivered": {"returned"},
    "returned": set(),
}
ORDER_STATUS_FOR = {"delivered": "delivered", "returned": "returned"}
FAST_CATEGORIES = {"accessories", "audio", "phones"}
STOCK_ROLES = frozenset({"logistics", "admin"})
MAX_ADJUST = 1000
MAX_REORDER = 5000
REQUEST_TYPES = {"stock.adjust", "stock.reorder"}


def reorder_point(product: Product) -> int:
    return 15 if (product.category or "").lower() in FAST_CATEGORIES else 5


def _parse_date(value: str) -> datetime:
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").replace(tzinfo=UTC)
    except (AttributeError, ValueError):
        raise ToolError("Dates must look like 2026-12-31.") from None


def _find_product(db, sku: str) -> Product:
    product = db.scalar(
        select(Product).where(func.upper(Product.sku) == (sku or "").strip().upper())
    )
    if product is None:
        raise ToolError("Product not found.")
    return product


def create_shipment(db, principal, args):
    order = _get_order(db, principal, args.get("order_number", ""))
    carrier = CARRIERS.get(str(args.get("carrier", "")).strip().lower())
    if carrier is None:
        raise ToolError("Carrier must be SwiftShip or CityRun.")
    if order.status != "processing":
        raise ToolError(f"Only processing orders can be dispatched; this order is {order.status}.")
    if db.scalar(select(Shipment).where(Shipment.order_id == order.id)) is not None:
        raise ToolError("This order already has a shipment.")
    try:
        days = int(args.get("eta_days") or 3)
    except (TypeError, ValueError):
        raise ToolError("eta_days must be a whole number.") from None
    if not 1 <= days <= 14:
        raise ToolError("eta_days must be between 1 and 14.")
    rows = db.execute(
        select(OrderItem, Product)
        .join(Product, Product.id == OrderItem.product_id)
        .where(OrderItem.order_id == order.id)
    ).all()
    short = [p.sku for i, p in rows if p.stock < i.quantity]
    if short:
        raise ToolError(
            f"Not enough stock to dispatch: {', '.join(short)}. Request a reorder or adjustment."
        )
    for item, product in rows:
        product.stock -= item.quantity
    shipment = Shipment(
        order_id=order.id,
        carrier=carrier,
        tracking_number=f"TRK{uuid.uuid4().int % 10**9:09d}",
        status="in_transit",
        last_event="Picked up from warehouse",
        eta=datetime.now(UTC) + timedelta(days=days),
    )
    db.add(shipment)
    order.status = "shipped"
    db.flush()
    audit(
        db,
        principal,
        "shipment.update",
        "shipment",
        shipment.id,
        {"status": "in_transit", "event": shipment.last_event, "order_number": order.order_number},
    )
    return {
        "order_number": order.order_number,
        "tracking_number": shipment.tracking_number,
        "carrier": carrier,
        "status": "in_transit",
        "eta": shipment.eta.date().isoformat(),
        "stock_deducted": {p.sku: i.quantity for i, p in rows},
    }


def update_shipment_status(db, principal, args):
    order = _get_order(db, principal, args.get("order_number", ""))
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    if shipment is None:
        raise ToolError("This order has no shipment yet; dispatch it first.")
    status = str(args.get("status", "")).strip().lower()
    if status not in SHIPMENT_STATUSES:
        raise ToolError(f"Status must be one of: {', '.join(sorted(SHIPMENT_STATUSES))}.")
    if status not in NEXT.get(shipment.status, SHIPMENT_STATUSES):
        raise ToolError(f"A {shipment.status} shipment cannot move to {status}.")
    reason = clean_text(args.get("reason"), 300)
    event = clean_text(args.get("event"), 240)
    if status in {"delayed", "exception"} and not reason:
        raise ToolError(f"Give the reason for the {status} status.")
    if status == "delayed" and not args.get("new_eta"):
        raise ToolError("A delay needs a new ETA (YYYY-MM-DD).")
    if args.get("new_eta"):
        new_eta = _parse_date(args["new_eta"])
        if new_eta < datetime.now(UTC) - timedelta(days=1):
            raise ToolError("The new ETA cannot be in the past.")
        shipment.eta = new_eta
    previous = shipment.status
    shipment.status = status
    shipment.last_event = event or reason or status.replace("_", " ").capitalize()
    shipment.last_event = shipment.last_event[:240]
    if status in ORDER_STATUS_FOR:
        order.status = ORDER_STATUS_FOR[status]
    audit(
        db,
        principal,
        "shipment.update",
        "shipment",
        shipment.id,
        {
            "status": status,
            "event": shipment.last_event,
            "order_number": order.order_number,
            "from": previous,
            "reason": reason,
        },
    )
    notified = []
    open_issues = db.scalars(
        select(OrderIssue).where(
            OrderIssue.order_id == order.id, OrderIssue.status.notin_(TERMINAL_STATUSES)
        )
    ).all()
    for issue in open_issues:
        add_note(
            db,
            principal,
            issue,
            f"Shipment now {status}: {shipment.last_event}",
            visible_to_customer=status in {"delayed", "delivered"},
        )
        notified.append(issue.id[:8])
    return {
        "order_number": order.order_number,
        "status": status,
        "order_status": order.status,
        "eta": _aware(shipment.eta).date().isoformat() if shipment.eta else None,
        "issues_notified": notified,
    }


def delayed_shipments(db, principal, args):
    now = datetime.now(UTC)
    rows = db.execute(select(Shipment, Order).join(Order, Order.id == Shipment.order_id)).all()
    out = []
    for s, o in rows:
        if s.status in {"delivered", "returned"}:
            continue
        eta = _aware(s.eta)
        late = (now - eta).days if eta and eta < now else 0
        if s.status in {"delayed", "exception"} or late > 0:
            out.append(
                {
                    "order_number": o.order_number,
                    "carrier": s.carrier,
                    "tracking": s.tracking_number,
                    "status": s.status,
                    "last_event": s.last_event,
                    "eta": eta.date().isoformat() if eta else None,
                    "days_late": late,
                    "investigate": late >= 2,
                }
            )
    out.sort(key=lambda r: -r["days_late"])
    return {"shipments": out[:20]}


def stock_check(db, principal, args):
    product = _find_product(db, args.get("sku", ""))
    pending = db.scalars(
        select(Approval).where(
            Approval.action_type.in_(REQUEST_TYPES), Approval.status.in_(["pending", "approved"])
        )
    ).all()
    mine = [json.loads(a.payload) for a in pending]
    mine = [p for p in mine if p.get("sku") == product.sku]
    return {
        "sku": product.sku,
        "name": product.name,
        "stock": product.stock,
        "reorder_point": reorder_point(product),
        "below_reorder_point": product.stock <= reorder_point(product),
        "open_requests": len(mine),
    }


def _new_request(db, principal, kind: str, payload: dict) -> Approval:
    request = Approval(
        organization_id=principal.organization_id,
        requested_by=principal.user_id,
        status="pending",
        action_type=kind,
        payload=json.dumps(payload),
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    db.add(request)
    db.flush()
    audit(db, principal, f"{kind}.request", "stock_request", request.id, payload)
    return request


def request_stock_adjustment(db, principal, args):
    product = _find_product(db, args.get("sku", ""))
    try:
        delta = int(args.get("delta"))
    except (TypeError, ValueError):
        raise ToolError("delta must be a whole number such as -3 or 10.") from None
    reason = clean_text(args.get("reason"), 300)
    if delta == 0 or abs(delta) > MAX_ADJUST:
        raise ToolError(f"delta must be non-zero and at most {MAX_ADJUST} either way.")
    if not reason:
        raise ToolError("Give the reason (count correction, damage, found stock...).")
    if product.stock + delta < 0:
        raise ToolError(f"That would take stock below zero (current {product.stock}).")
    req = _new_request(
        db, principal, "stock.adjust", {"sku": product.sku, "delta": delta, "reason": reason}
    )
    return {
        "request_id": req.id,
        "short_id": req.id[:8],
        "sku": product.sku,
        "delta": delta,
        "status": "pending",
        "decider": "admin",
    }


def request_reorder(db, principal, args):
    product = _find_product(db, args.get("sku", ""))
    try:
        qty = int(args.get("quantity"))
    except (TypeError, ValueError):
        raise ToolError("quantity must be a whole number.") from None
    if not 1 <= qty <= MAX_REORDER:
        raise ToolError(f"quantity must be between 1 and {MAX_REORDER}.")
    reason = clean_text(args.get("reason"), 300) or "Below reorder point"
    req = _new_request(
        db,
        principal,
        "stock.reorder",
        {"sku": product.sku, "quantity": qty, "reason": reason, "stock_at_request": product.stock},
    )
    return {
        "request_id": req.id,
        "short_id": req.id[:8],
        "sku": product.sku,
        "quantity": qty,
        "status": "pending",
        "decider": "admin or finance",
    }


def _row(a: Approval) -> dict:
    return {
        "request_id": a.id,
        "short_id": a.id[:8],
        "type": a.action_type,
        "status": a.status,
    } | json.loads(a.payload)


def list_stock_requests(db, principal, args):
    stmt = select(Approval).where(Approval.action_type.in_(REQUEST_TYPES))
    stmt = (
        stmt.where(Approval.status == str(args["status"]).lower()) if args.get("status") else stmt
    )
    rows = db.scalars(stmt.order_by(Approval.created_at.desc()).limit(20)).all()
    return {"requests": [_row(a) for a in rows]}


def _get_request(db, request_id: str) -> Approval:
    key = (request_id or "").strip().lower()
    if len(key) < 8:
        raise ToolError("Give the request id (at least 8 characters).")
    rows = db.scalars(
        select(Approval).where(
            Approval.action_type.in_(REQUEST_TYPES), func.lower(Approval.id).like(f"{key}%")
        )
    ).all()
    if len(rows) != 1:
        raise ToolError(
            "Stock request not found." if not rows else "That id matches more than one request."
        )
    return rows[0]


def decide_stock_request(db, principal, args):
    req = _get_request(db, args.get("request_id", ""))
    decision = str(args.get("decision", "")).strip().lower()
    if decision not in {"approve", "reject"}:
        raise ToolError("Decision must be approve or reject.")
    if req.action_type == "stock.adjust" and principal.role != "admin":
        raise ToolError("Only an admin can decide stock adjustments.")
    if req.status != "pending":
        raise ToolError(f"This request is already {req.status}.")
    data = json.loads(req.payload)
    note = clean_text(args.get("note"), 300)
    if decision == "reject":
        if not note:
            raise ToolError("Give a reason when rejecting.")
        req.status = "rejected"
    else:
        req.status = "approved"
        if req.action_type == "stock.adjust":
            product = _find_product(db, data["sku"])
            if product.stock + data["delta"] < 0:
                req.status = "pending"
                raise ToolError("Stock changed since the request; it would now go below zero.")
            product.stock += data["delta"]
            req.status = "completed"
            data["new_stock"] = product.stock
    req.decided_by = principal.user_id
    req.decided_at = datetime.now(UTC)
    req.payload = json.dumps(data | ({"decision_note": note} if note else {}))
    audit(db, principal, f"stock.{decision}", "stock_request", req.id, data | {"note": note})
    return _row(req)


def receive_reorder(db, principal, args):
    req = _get_request(db, args.get("request_id", ""))
    if req.action_type != "stock.reorder" or req.status != "approved":
        raise ToolError("Only an approved reorder can be received.")
    data = json.loads(req.payload)
    try:
        qty = int(args.get("quantity") or data["quantity"])
    except (TypeError, ValueError):
        raise ToolError("quantity must be a whole number.") from None
    if not 1 <= qty <= data["quantity"]:
        raise ToolError(f"Received quantity must be between 1 and {data['quantity']}.")
    product = _find_product(db, data["sku"])
    product.stock += qty
    req.status = "completed"
    data["received"] = qty
    req.payload = json.dumps(data)
    audit(db, principal, "stock.receive", "stock_request", req.id, data)
    return {
        "request_id": req.id,
        "sku": product.sku,
        "received": qty,
        "stock": product.stock,
        "status": "completed",
    }


TOOLS.update(
    {
        t.name: t
        for t in [
            RetailTool(
                "create_shipment",
                "Dispatch a processing order: assigns tracking, deducts stock, marks it shipped.",
                STOCK_ROLES,
                {"order_number": "", "carrier": "SwiftShip|CityRun", "eta_days": "1-14, default 3"},
                create_shipment,
                writes=True,
            ),
            RetailTool(
                "update_shipment_status",
                "Update a shipment: in_transit, out_for_delivery, delayed, exception, delivered, returned.",
                STOCK_ROLES,
                {
                    "order_number": "",
                    "status": "",
                    "event": "optional",
                    "reason": "required for delayed/exception",
                    "new_eta": "YYYY-MM-DD, required for delayed",
                },
                update_shipment_status,
                writes=True,
            ),
            RetailTool(
                "delayed_shipments",
                "Shipments that are delayed, in exception or past their ETA.",
                frozenset({"logistics", "support", "admin"}),
                {},
                delayed_shipments,
            ),
            RetailTool(
                "stock_check",
                "Stock level of one SKU against its reorder point.",
                frozenset({"logistics", "sales", "finance", "admin"}),
                {"sku": ""},
                stock_check,
            ),
            RetailTool(
                "request_stock_adjustment",
                "Ask an admin to adjust stock by a positive or negative amount, with a reason.",
                STOCK_ROLES,
                {"sku": "", "delta": "e.g. -3 or 10", "reason": ""},
                request_stock_adjustment,
                writes=True,
            ),
            RetailTool(
                "request_reorder",
                "Request a supplier reorder for a SKU.",
                STOCK_ROLES,
                {"sku": "", "quantity": "", "reason": "optional"},
                request_reorder,
                writes=True,
            ),
            RetailTool(
                "list_stock_requests",
                "List stock adjustment and reorder requests.",
                frozenset({"logistics", "sales", "finance", "admin"}),
                {"status": "optional: pending|approved|rejected|completed"},
                list_stock_requests,
            ),
            RetailTool(
                "decide_stock_request",
                "Approve or reject a stock request (admin: adjustments and reorders; finance: reorders).",
                frozenset({"admin", "finance"}),
                {"request_id": "", "decision": "approve|reject", "note": "required when rejecting"},
                decide_stock_request,
                writes=True,
            ),
            RetailTool(
                "receive_reorder",
                "Book received goods against an approved reorder; adds to stock.",
                STOCK_ROLES,
                {"request_id": "", "quantity": "optional, default full"},
                receive_reorder,
                writes=True,
            ),
        ]
    }
)
