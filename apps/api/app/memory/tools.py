"""Tools added by the shared-memory layer, merged with the retail tools.

`run_tool` and `tools_for` here are what the chat pipeline calls. They wrap `app.retail.tools`
so retail tools keep working unchanged and any new tool there stays visible.
"""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.features.tools import FEATURE_TOOLS
from app.memory import personal, timeline
from app.memory.models import CUSTOMER_VISIBLE, STAFF_ONLY
from app.memory.search import SEARCH_ROLES, SearchRefused, web_search
from app.persistence.models import Invoice, Order, OrderIssue, Shipment
from app.policy.tools import POLICY_TOOLS
from app.retail import tools as retail
from app.retail.tools import ALL, STAFF, RetailTool, ToolDenied, ToolError
from app.security.audit import record_audit
from app.security.guard import scrub_object

SHIPMENT_STATUSES = {
    "label_created",
    "in_transit",
    "delayed",
    "out_for_delivery",
    "delivered",
    "returned",
    "lost",
}
NOTE_KINDS = {"note", "refund", "call", "escalation"}
ORDER_ARG = {"order_number": "e.g. NX-10042"}


def _order(db: Session, principal: Principal, number: str) -> Order:
    return retail._get_order(db, principal, number)  # same ownership rule as order_status


def order_timeline(db, principal, args):
    order = _order(db, principal, args.get("order_number", ""))
    staff = principal.role in STAFF
    return {
        "order_number": order.order_number,
        "status": order.status,
        "timeline": timeline.read_timeline(db, order, staff=staff),
    }


def add_case_note(db, principal, args):
    order = _order(db, principal, args.get("order_number", ""))
    text = (args.get("note") or "").strip()
    if not text:
        raise ToolError("Write the note text.")
    visibility = CUSTOMER_VISIBLE if args.get("visibility") == CUSTOMER_VISIBLE else STAFF_ONLY
    kind = args.get("kind") if args.get("kind") in NOTE_KINDS else "note"
    entry = timeline.add_entry(db, order, principal, body=text, visibility=visibility, kind=kind)
    record_audit(
        db,
        principal,
        action="case_note.add",
        resource_type="order",
        resource_id=order.id,
        outcome="success",
        details={"visibility": entry.visibility, "kind": entry.kind},
    )
    return {"order_number": order.order_number, "visibility": entry.visibility, "kind": entry.kind}


def update_shipment(db, principal, args):
    order = _order(db, principal, args.get("order_number", ""))
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    if shipment is None:
        raise ToolError("This order has no shipment.")
    status = (args.get("status") or "").strip().lower()
    if status not in SHIPMENT_STATUSES:
        raise ToolError("Status must be one of: " + ", ".join(sorted(SHIPMENT_STATUSES)) + ".")
    event = " ".join((args.get("event") or "").split())[:240]
    shipment.status = status
    if event:
        shipment.last_event = event
    if status == "delivered":
        order.status = "delivered"
    elif status in {"in_transit", "out_for_delivery", "delayed"} and order.status in {
        "processing",
        "paid",
        "confirmed",
    }:
        order.status = "shipped"
    timeline.add_entry(
        db,
        order,
        principal,
        kind="shipment",
        visibility=CUSTOMER_VISIBLE,
        body=f"Shipment {status.replace('_', ' ')}" + (f": {event}" if event else ""),
    )
    record_audit(
        db,
        principal,
        action="shipment.update",
        resource_type="shipment",
        resource_id=shipment.id,
        outcome="success",
        details={"status": status},
    )
    db.flush()
    return {
        "order_number": order.order_number,
        "shipment_status": status,
        "order_status": order.status,
    }


def finance_order_view(db, principal, args):
    order = _order(db, principal, args.get("order_number", ""))
    invoices = db.scalars(select(Invoice).where(Invoice.order_id == order.id)).all()
    issues = db.scalars(select(OrderIssue).where(OrderIssue.order_id == order.id)).all()
    refund_open = [
        i
        for i in issues
        if i.status == "open" and i.category in {"refund", "damaged", "missing_item", "wrong_item"}
    ]
    return {
        "order_number": order.order_number,
        "status": order.status,
        "total": order.total,
        "currency": order.currency,
        "invoices": [
            {
                "invoice": i.invoice_number,
                "amount": i.amount,
                "paid": i.paid,
                "outstanding": round(i.amount - i.paid, 2),
                "status": i.status,
            }
            for i in invoices
        ],
        "open_issues": [
            {"issue_id": i.id, "category": i.category} for i in issues if i.status == "open"
        ],
        "refund_review_needed": bool(refund_open),
    }


def my_memory(db, principal, args):
    from app.memory.items import live_items

    summary = personal.refresh_user_memory(db, principal.user_id).summary
    saved = [f"- {i.text}" for i in live_items(db, principal.user_id)]
    if saved:
        summary = (summary + "\nSaved items:\n" + "\n".join(saved[:30])).strip()
    return {"memory": summary or "Nothing remembered yet.", "scope": "private to you"}


def forget_my_memory(db, principal, args):
    from app.memory.items import forget_all_items

    n = forget_all_items(db, principal.user_id)
    return {"forgotten": personal.forget_user_memory(db, principal.user_id) or n > 0}


def web_search_tool(db, principal, args):
    try:
        return web_search(db, principal, args.get("query", ""))
    except SearchRefused as error:
        raise ToolError(str(error)) from None


def _mcp_or_local(tool: str, args: dict, local):
    """Run a utility tool on the MCP server when configured, else with the same local code."""
    from app.tools.mcp_client import MCPUnavailable, get_mcp_client

    client = get_mcp_client()
    if client.enabled:
        try:
            return client.call_tool(tool, args)
        except MCPUnavailable:
            pass
    return local()


def convert_units_tool(db, principal, args):
    from app.mcp_server import impl

    try:
        value = float(args.get("value"))
    except (TypeError, ValueError):
        raise ToolError("Give the number to convert.") from None
    frm, to = str(args.get("from_unit", "")), str(args.get("to_unit", ""))
    try:
        return _mcp_or_local(
            "convert_units",
            {"value": value, "from_unit": frm, "to_unit": to},
            lambda: impl.convert_units(value, frm, to),
        )
    except ValueError as error:
        raise ToolError(str(error)) from None


def current_time_tool(db, principal, args):
    from app.mcp_server import impl

    zone = str(args.get("timezone") or "UTC")
    try:
        return _mcp_or_local("current_time", {"timezone": zone}, lambda: impl.current_time(zone))
    except ValueError as error:
        raise ToolError(str(error)) from None


EXTRA: dict[str, RetailTool] = {
    t.name: t
    for t in [
        RetailTool(
            "order_timeline",
            "Case timeline of one order (customers see only customer-safe entries).",
            ALL,
            ORDER_ARG,
            order_timeline,
        ),
        RetailTool(
            "add_case_note",
            "Add a note to an order's case timeline.",
            STAFF,
            ORDER_ARG
            | {
                "note": "text",
                "visibility": "staff (default) or customer",
                "kind": "note|refund|call|escalation",
            },
            add_case_note,
            writes=True,
        ),
        RetailTool(
            "update_shipment",
            "Set a shipment's status and latest event.",
            frozenset({"logistics", "admin"}),
            ORDER_ARG
            | {
                "status": "in_transit|delayed|out_for_delivery|delivered|returned|lost",
                "event": "short customer-safe description",
            },
            update_shipment,
            writes=True,
        ),
        RetailTool(
            "finance_order_view",
            "Invoices, payments and refund-review flag for one order.",
            frozenset({"finance", "admin"}),
            ORDER_ARG,
            finance_order_view,
        ),
        RetailTool(
            "my_memory", "Show your own long-term memory summary (private).", ALL, {}, my_memory
        ),
        RetailTool(
            "forget_my_memory",
            "Erase your own long-term memory summary.",
            ALL,
            {},
            forget_my_memory,
            writes=True,
        ),
        RetailTool(
            "convert_units",
            "Convert length, mass, volume or temperature (MCP tool).",
            ALL,
            {"value": "number", "from_unit": "e.g. km", "to_unit": "e.g. mi"},
            convert_units_tool,
        ),
        RetailTool(
            "current_time",
            "Current date and time in a timezone (MCP tool).",
            ALL,
            {"timezone": "IANA name, e.g. Africa/Cairo (default UTC)"},
            current_time_tool,
        ),
        RetailTool(
            "web_search",
            "Search public web info (not company data). Staff only.",
            SEARCH_ROLES,
            {"query": "public topic, no customer or order data"},
            web_search_tool,
        ),
    ]
}


EXTRA.update(POLICY_TOOLS)
EXTRA.update(FEATURE_TOOLS)


def all_tools() -> dict[str, RetailTool]:
    return retail.TOOLS | EXTRA


_CONVERT = re.compile(
    r"\bconvert\s+(-?\d+(?:\.\d+)?)\s*([a-zA-Z]{1,3})\s+(?:to|into)\s+([a-zA-Z]{1,3})\b", re.I
)
_SEARCH_NAME = re.compile(
    r"^\W*(?:web\s*search|search the web|google|look up online)\b[:\s-]*(.*)$", re.I
)


def tools_for(role: str) -> list[RetailTool]:
    return [t for t in all_tools().values() if role in t.roles]


def execute_tool(db: Session, principal: Principal, name: str, args: dict) -> dict:
    """Run a tool with no policy gate. Only the approvals endpoint calls this, with the stored
    arguments of an approved request; everything else goes through run_tool."""
    if name not in EXTRA:
        result = retail.execute_tool(db, principal, name, args)
        if name == "report_order_issue":
            order = retail._get_order(db, principal, args.get("order_number", ""))
            timeline.add_entry(
                db,
                order,
                principal,
                kind="issue",
                visibility=CUSTOMER_VISIBLE,
                body=f"Issue opened ({result['category']}): {args.get('description', '')}"[:1000],
            )
        return result
    tool = EXTRA[name]
    if principal.role not in tool.roles:
        raise ToolDenied(f"Your role cannot use {name}.")
    if not isinstance(args, dict):
        raise ToolError("Invalid tool arguments.")
    clean = {str(k): v for k, v in args.items() if k in tool.params}
    return scrub_object(tool.run(db, principal, clean))


def run_tool(db: Session, principal: Principal, name: str, args: dict) -> dict:
    """The dispatcher the chat pipeline calls. Write tools pass the approval policy first: a call
    over its threshold is not run; it returns an `approval_required` result instead."""
    if name not in EXTRA:
        # retail.run_tool applies the same gate; this path adds the timeline entry afterwards
        result = retail.run_tool(db, principal, name, args)
        if name == "report_order_issue" and "category" in result:
            order = retail._get_order(db, principal, args.get("order_number", ""))
            timeline.add_entry(
                db,
                order,
                principal,
                kind="issue",
                visibility=CUSTOMER_VISIBLE,
                body=f"Issue opened ({result['category']}): {args.get('description', '')}"[:1000],
            )
        return result
    tool = EXTRA[name]
    if principal.role not in tool.roles:
        raise ToolDenied(f"Your role cannot use {name}.")
    if not isinstance(args, dict):
        raise ToolError("Invalid tool arguments.")
    clean = {str(k): v for k, v in args.items() if k in tool.params}
    if tool.writes:
        from app.policy.engine import gate_tool

        blocked = gate_tool(db, principal, name, clean)
        if blocked is not None:
            return blocked
    return scrub_object(tool.run(db, principal, clean))


_BUY = re.compile(
    r"(?:\b(?:buy|purchase)\b|اشتري|أشتري|اشتريلي|عايز اشتري|عاوز اشتري)\s+"
    r"(?:(\d{1,2})\s+)?(?:(?:a|an|the|some|one)\s+)?"
    r"(.+?)(?=\s+(?:for|at|worth|under|ب|بـ|بسعر)\s*(?:about\s+)?\$?\d|\s+and\b|[.,!?؟]|$)"
    r"(?:\s+(?:for|at|worth|under|ب|بـ|بسعر)\s*(?:about\s+)?\$?(\d[\d,]*(?:\.\d+)?)\s*([^\s.,!?]+)?)?",
    re.I,
)
_CURRENCY_WORDS = {
    "egp": "EGP",
    "le": "EGP",
    "جنيه": "EGP",
    "usd": "USD",
    "$": "USD",
    "dollars": "USD",
}


_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_NUMBERS = {
    "واحد": 1,
    "واحدة": 1,
    "اثنان": 2,
    "اثنين": 2,
    "اثنتان": 2,
    "اثنتين": 2,
    "ثلاثة": 3,
    "ثلاث": 3,
    "أربعة": 4,
    "اربعة": 4,
    "خمسة": 5,
    "ستة": 6,
    "سبعة": 7,
    "ثمانية": 8,
    "تسعة": 9,
    "عشرة": 10,
}
_QUANTITY_WORD = r"(?:quantity|qty|عدد|الكمية|كمية)"
_QUANTITY_TAIL = (
    re.compile(rf"[\s,;:]*{_QUANTITY_WORD}\s*[:=]?\s*(\d{{1,3}})\s*$", re.I),
    re.compile(r"[\s,;:]*[x×]\s*(\d{1,3})\s*$", re.I),
    re.compile(r"[\s,;:]*[x×]\s*(?:" + "|".join(_ARABIC_NUMBERS) + r")\s*$", re.I),
    re.compile(r"[\s,;:]*[x×]?\s*(\d{1,3})\s*(?:[x×]|pcs|pieces|قطع|حبات|وحدة)\s*$", re.I),
    re.compile(
        rf"[\s,;:]*{_QUANTITY_WORD}\s*[:=]?\s*(" + "|".join(_ARABIC_NUMBERS) + r")\s*$",
        re.I,
    ),
    re.compile(r"[\s,;:]+(" + "|".join(_ARABIC_NUMBERS) + r")\s*$", re.I),
)
_LEADING_X = re.compile(r"^\s*[x×]\s*", re.I)
_LEADING_QUANTITY = re.compile(r"^\s*(\d{1,3})\s*[x×]\s*", re.I)
_SKU_LIKE = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)+$")


def split_quantity(product: str) -> tuple[str, int | None]:
    """'NX-WT-001 quantity 3' -> ('NX-WT-001', 3). Handles x3, 3 x, ٣, ثلاثة."""
    text = _LEADING_X.sub("", product.strip(" ,").translate(_ARABIC_DIGITS))
    leading = _LEADING_QUANTITY.match(text)
    if leading:
        return text[leading.end() :].strip(" ,"), int(leading.group(1))
    for pattern in _QUANTITY_TAIL:
        match = pattern.search(text)
        if not match:
            continue
        raw = match.group(1)
        quantity = int(raw) if raw.isdigit() else _ARABIC_NUMBERS.get(raw)
        if quantity:
            return text[: match.start()].strip(" ,"), quantity
    return text, None


def looks_like_sku(text: str) -> bool:
    return bool(_SKU_LIKE.match(text)) and any(char.isdigit() for char in text)


def plan_buy_call(text: str) -> dict | None:
    """'buy a watch for 600 EGP' -> a place_order call. The dispatcher still gates it."""
    m = _BUY.search(text.strip())
    if not m:
        return None
    qty, product, price, cur = m.groups()
    name, trailing = split_quantity(product)
    quantity = int(qty) if qty else (trailing or 1)
    args: dict = {"quantity": quantity}
    if looks_like_sku(name):
        args["sku"] = name.upper()
    else:
        args["product"] = name
    if price:
        args["expected_total"] = price.replace(",", "")
        word = (cur or "").lower()
        if "$" in text and not cur:
            args["currency"] = "USD"
        elif word in _CURRENCY_WORDS:
            args["currency"] = _CURRENCY_WORDS[word]
    return {"name": "place_order", "arguments": args}


def plan_extra_calls(role: str, text: str, number: str | None) -> list[dict]:
    """Rule-based tool planning for the memory tools (used when no live model is available)."""
    low = text.lower()
    calls: list[dict] = []
    allowed = {t.name for t in tools_for(role)}
    if number and re.search(r"timeline|case notes?|history of|updates? (?:on|for)", low):
        calls.append({"name": "order_timeline", "arguments": {"order_number": number}})
    if re.search(r"what do you remember|my memory|remember about me", low):
        calls.append({"name": "my_memory", "arguments": {}})
    if re.search(r"forget (?:everything|my memory|me)", low):
        calls.append({"name": "forget_my_memory", "arguments": {}})
    conv = _CONVERT.search(text)
    if conv and "convert_units" in allowed:
        calls.append(
            {
                "name": "convert_units",
                "arguments": {
                    "value": conv.group(1),
                    "from_unit": conv.group(2),
                    "to_unit": conv.group(3),
                },
            }
        )
    if (
        re.search(r"what time is it|current time|time now|الساعة كام", low)
        and "current_time" in allowed
    ):
        zone = re.search(r"\b(?:in|at)\s+([A-Za-z]+/[A-Za-z_]+)", text)
        calls.append(
            {"name": "current_time", "arguments": {"timezone": zone.group(1) if zone else "UTC"}}
        )
    m = _SEARCH_NAME.match(text)
    if m and "web_search" in allowed:
        calls.append({"name": "web_search", "arguments": {"query": m.group(1).strip()}})
    buy = plan_buy_call(text)
    if buy and "place_order" in allowed:
        calls.append(buy)
    if number and role == "finance" and re.search(r"refund|invoice", low):
        calls.append({"name": "finance_order_view", "arguments": {"order_number": number}})
    return [c for c in calls if c["name"] in allowed]
