"""Chat tools for the customer and staff features. Writes are mapped in
`app/policy/defaults_features.py`; the dispatcher gates them."""

from app.features import service as svc
from app.retail.tools import ALL, CUSTOMER_ROLES, RetailTool

SALES = frozenset({"sales", "admin"})
SUPPORT = frozenset({"support", "admin"})
LOGISTICS = frozenset({"logistics", "admin"})
FINANCE = frozenset({"finance", "admin"})
ORDER = {"order_number": "e.g. NX-10042"}


def _tracking(db, p, a):
    return svc.order_tracking(db, p, a.get("order_number", ""))


def _compare(db, p, a):
    raw = a.get("skus", "")
    skus = raw if isinstance(raw, list) else str(raw).split(",")
    return svc.compare_products(db, skus)


def _tool(name, desc, roles, params, run, writes=False):
    return name, RetailTool(name, desc, roles, params, run, writes=writes)


FEATURE_TOOLS: dict[str, RetailTool] = dict(
    [
        _tool(
            "order_tracking", "Step by step tracking timeline of one order.", ALL, ORDER, _tracking
        ),
        _tool(
            "compare_products",
            "Compare 2 to 4 products by SKU: price, stock, specs.",
            ALL,
            {"skus": "comma separated SKUs, e.g. NX-PH-001,NX-PH-002"},
            _compare,
        ),
        _tool(
            "my_addresses",
            "Your saved delivery addresses.",
            CUSTOMER_ROLES,
            {},
            lambda db, p, a: {"addresses": svc.list_addresses(db, p)},
        ),
        _tool(
            "my_preferences",
            "Your delivery and contact preferences.",
            CUSTOMER_ROLES,
            {},
            lambda db, p, a: {"preferences": svc.get_preferences(db, p)},
        ),
        _tool(
            "save_address",
            "Save or update one of your delivery addresses.",
            CUSTOMER_ROLES,
            {
                "id": "existing address id to update (optional)",
                "label": "Home, Work...",
                "recipient": "name",
                "line1": "street",
                "line2": "optional",
                "city": "city",
                "governorate": "optional",
                "postal_code": "optional",
                "phone": "optional",
                "is_default": "true to make it the default",
            },
            lambda db, p, a: svc.save_address(db, p, a),
            writes=True,
        ),
        _tool(
            "delete_address",
            "Delete one of your saved addresses.",
            CUSTOMER_ROLES,
            {"id": "address id"},
            lambda db, p, a: svc.delete_address(db, p, a),
            writes=True,
        ),
        _tool(
            "set_preferences",
            "Change your delivery and contact preferences.",
            CUSTOMER_ROLES,
            {
                "language": "en or ar",
                "currency": "EGP or USD",
                "contact_channel": "email, sms, whatsapp",
                "delivery_window": "any, morning, afternoon, evening",
                "notify_orders": "true/false",
                "marketing": "true/false",
            },
            lambda db, p, a: svc.set_preferences(db, p, a),
            writes=True,
        ),
        _tool(
            "request_exchange",
            "Ask to exchange a delivered item for another product.",
            CUSTOMER_ROLES,
            ORDER
            | {
                "sku": "item to send back",
                "exchange_sku": "replacement SKU",
                "reason": "why",
                "condition": "unopened, opened or defective",
            },
            lambda db, p, a: svc.request_exchange(db, p, a),
            writes=True,
        ),
        _tool(
            "quote_pipeline",
            "Quotes by stage with values and win rate.",
            SALES,
            {},
            lambda db, p, a: svc.quote_pipeline(db),
        ),
        _tool(
            "create_quote",
            "Save a draft quote for a customer.",
            SALES,
            {
                "customer": "name or email",
                "items": "e.g. NX-PH-001 x2, NX-AC-003",
                "discount_pct": "0 to the segment cap",
                "notes": "optional",
            },
            lambda db, p, a: svc.create_quote(db, p, a),
            writes=True,
        ),
        _tool(
            "send_quote",
            "Send a draft quote to the customer.",
            SALES,
            {"number": "e.g. Q-2026-0001"},
            lambda db, p, a: svc.send_quote(db, p, a),
            writes=True,
        ),
        _tool(
            "set_quote_outcome",
            "Record that a sent quote was accepted or declined.",
            SALES,
            {"number": "quote number", "outcome": "accepted or declined"},
            lambda db, p, a: svc.set_quote_outcome(db, p, a),
            writes=True,
        ),
        _tool(
            "support_queue",
            "Open tickets ordered by SLA risk.",
            SUPPORT,
            {},
            lambda db, p, a: svc.support_queue(db, p),
        ),
        _tool(
            "triage_ticket",
            "Set ticket priority (P1-P4), take it, or mark first response.",
            SUPPORT,
            {
                "issue_id": "issue id (8+ chars)",
                "priority": "P1, P2, P3 or P4",
                "assign_to_me": "true",
                "first_response": "true",
            },
            lambda db, p, a: svc.triage_ticket(db, p, a),
            writes=True,
        ),
        _tool(
            "shipment_exceptions",
            "Late, delayed or lost shipments with severity.",
            LOGISTICS,
            {},
            lambda db, p, a: svc.shipment_exceptions(db),
        ),
        _tool(
            "resolve_shipment_exception",
            "Record how a shipment exception was handled.",
            LOGISTICS,
            ORDER
            | {
                "resolution": "reship, hold_at_hub, contact_customer, claim_carrier",
                "note": "what was done",
            },
            lambda db, p, a: svc.resolve_shipment_exception(db, p, a),
            writes=True,
        ),
        _tool(
            "finance_queue",
            "Pending refund decisions and open or overdue invoices.",
            FINANCE,
            {},
            lambda db, p, a: svc.finance_queue(db),
        ),
    ]
)
