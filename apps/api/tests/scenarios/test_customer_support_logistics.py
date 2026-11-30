"""End-to-end scenarios for the customer, support and logistics roles (shared state across roles).

Each scenario walks the steps in docs/scenarios/{customer,support,logistics}.md and the
negative tests prove that role limits are enforced on the server.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.auth import Principal
from app.core.config import Settings
from app.main import create_app
from app.persistence.models import (
    Approval,
    AuditLog,
    Customer,
    Document,
    Invoice,
    Order,
    OrderItem,
    Product,
    Shipment,
    User,
)
from app.retail.seed import seed_demo
from app.retail.tools import ToolDenied, ToolError, run_tool, tools_for
from fastapi.testclient import TestClient
from sqlalchemy import select

pytestmark = pytest.mark.usefixtures("policy_off")


EMAILS = {
    "ana": "ana.customer@example.test",
    "omar": "omar.customer@example.test",
    "support": "support@nexusretail.test",
    "logistics": "logistics@nexusretail.test",
    "finance": "finance@nexusretail.test",
    "admin": "admin@nexusretail.test",
    "sales": "sales@nexusretail.test",
}
NOW = datetime.now(UTC)


class World:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.db = client.app.state.database.session_factory()
        self.counter = 90000

    def principal(self, who: str) -> Principal:
        user = self.db.scalar(select(User).where(User.email == EMAILS[who]))
        workspace = "customer" if user.role == "customer" else "internal"
        return Principal(user.id, user.organization_id, user.role, workspace)

    def run(self, who: str, tool: str, **args):
        try:
            result = run_tool(self.db, self.principal(who), tool, args)
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def order(
        self,
        who="ana",
        status="processing",
        paid=0.0,
        delivered_days_ago=None,
        sku="NX-AC-002",
        qty=1,
    ):
        """Create a fresh order for a seeded customer with one item and an invoice."""
        customer = self.db.scalar(select(Customer).where(Customer.email == EMAILS[who]))
        product = self.db.scalar(select(Product).where(Product.sku == sku))
        self.counter += 1
        order = Order(
            order_number=f"NX-{self.counter}",
            customer_id=customer.id,
            status=status,
            total=round(product.price * qty, 2),
            currency="USD",
            placed_at=NOW - timedelta(days=(delivered_days_ago or 0) + 5),
        )
        self.db.add(order)
        self.db.flush()
        self.db.add(
            OrderItem(
                order_id=order.id, product_id=product.id, quantity=qty, unit_price=product.price
            )
        )
        self.db.add(
            Invoice(
                invoice_number=f"INV-{self.counter}",
                order_id=order.id,
                customer_id=customer.id,
                amount=order.total,
                paid=paid,
                status="paid" if paid else "open",
                due_at=NOW + timedelta(days=30),
            )
        )
        if delivered_days_ago is not None:
            self.db.add(
                Shipment(
                    order_id=order.id,
                    carrier="SwiftShip",
                    tracking_number=f"TRK{self.counter}",
                    status="delivered",
                    last_event="Delivered to recipient",
                    eta=NOW - timedelta(days=delivered_days_ago),
                )
            )
        self.db.commit()
        return order.order_number

    def audit(self, action: str):
        return self.db.scalars(select(AuditLog).where(AuditLog.action == action)).all()


@pytest.fixture()
def w(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'scn.db'}",
        identity_provider="local",
        chat_engine="pipeline",
    )
    with TestClient(create_app(settings)) as client:
        with client.app.state.database.session_factory() as db:
            seed_demo(db, client.app.state.documents)
        world = World(client)
        yield world
        world.db.close()


# ---------------------------------------------------------------- tool catalogue / roles


def test_each_role_gets_its_new_tools_and_no_others(w):
    names = {
        r: {t.name for t in tools_for(r)}
        for r in ("customer", "support", "logistics", "finance", "sales", "admin")
    }
    assert {
        "cancel_order",
        "request_return",
        "my_issues",
        "attach_receipt",
        "add_issue_comment",
    } <= names["customer"]
    assert {"update_issue_status", "escalate_issue", "request_refund", "add_issue_note"} <= names[
        "support"
    ]
    assert {
        "update_shipment_status",
        "create_shipment",
        "request_reorder",
        "request_stock_adjustment",
        "receive_reorder",
    } <= names["logistics"]
    assert "decide_refund" in names["finance"] and "decide_refund" not in names["support"]
    assert "decide_stock_request" in names["admin"]
    for forbidden in (
        "update_shipment_status",
        "decide_refund",
        "update_issue_status",
        "request_reorder",
    ):
        assert forbidden not in names["customer"]
    assert (
        "update_shipment_status" not in names["support"]
        and "update_issue_status" not in names["logistics"]
    )
    assert "request_refund" not in names["logistics"] and "cancel_order" not in names["logistics"]


# ---------------------------------------------------------------- customer scenario


def test_customer_browse_and_policy_in_both_languages(w):
    cats = w.run("ana", "browse_products")
    assert {c["category"] for c in cats["categories"]} >= {"Laptops", "Phones", "Accessories"}
    laptops = w.run("ana", "browse_products", category="laptops", max_price="30000")
    assert [p["sku"] for p in laptops["products"]] == ["NX-LT-001"]
    assert "stock" not in laptops["products"][0] and "cost" not in laptops["products"][0]
    assert w.run("ana", "browse_products", category="Toys")["products"] == []
    with pytest.raises(ToolError):
        w.run("ana", "browse_products", category="Laptops", max_price="cheap")
    assert w.run("ana", "browse_products", category="TVs", in_stock_only="yes")["products"]
    # staff see stock numbers
    assert "stock" in w.run("logistics", "browse_products", category="Phones")["products"][0]
    # policy retrieval works in English and Arabic from the customer knowledge base
    docs = w.client.app.state.documents
    ana = w.principal("ana")
    for query, expected in (
        ("returns refunds opened laptop 14 days", "Returns And Refunds"),
        ("الإرجاع الضمان", "Policies Arabic"),
    ):
        found = docs.search(
            w.db,
            organization_id=ana.organization_id,
            user_id=ana.user_id,
            workspace="customer",
            query=query,
            limit=6,
        )
        assert expected in [e.title for e in found.evidence]


def test_customer_track_order_with_history_and_arabic_message(w):
    number = w.order(status="processing")
    pre = w.run("ana", "track_shipment", order_number=number)
    assert pre["shipment"] is None and pre["message_ar"]
    w.run("logistics", "create_shipment", order_number=number, carrier="swiftship", eta_days=2)
    tracked = w.run("ana", "track_shipment", order_number=number)
    assert tracked["order_status"] == "shipped"
    assert tracked["shipment"]["status"] == "in_transit" and tracked["shipment"]["overdue"] is False
    by_tracking = w.run(
        "ana", "track_shipment", tracking_number=tracked["shipment"]["tracking_number"]
    )
    assert by_tracking["order_number"] == number and len(by_tracking["history"]) == 1
    with pytest.raises(ToolError):
        w.run("ana", "track_shipment")
    with pytest.raises(ToolError):
        w.run("ana", "track_shipment", tracking_number="TRK-NOPE")


def test_customer_cancel_unpaid_order_voids_invoice(w):
    number = w.order(status="processing", paid=0.0)
    out = w.run("ana", "cancel_order", order_number=number, reason="ordered by mistake")
    assert out["status"] == "cancelled" and out["message_ar"] and "refund" not in out
    order = w.db.scalar(select(Order).where(Order.order_number == number))
    assert order.status == "cancelled" and "ordered by mistake" in order.notes
    assert w.db.scalar(select(Invoice).where(Invoice.order_id == order.id)).status == "void"
    assert w.audit("order.cancel")
    with pytest.raises(ToolError, match="already cancelled"):
        w.run("ana", "cancel_order", order_number=number)
    # shared state: support sees the cancelled status
    assert w.run("support", "order_status", order_number=number)["order"]["status"] == "cancelled"


def test_customer_cancel_paid_order_sends_refund_to_finance(w):
    number = w.order(status="processing", paid=89.0)
    out = w.run("ana", "cancel_order", order_number=number)
    assert out["refund"]["amount"] == 89.0 and out["refund"]["fast_track"] is True
    issue_id = out["refund"]["issue_id"]
    pending = w.run("finance", "list_issues", category="refund")["issues"]
    assert issue_id in {i["issue_id"] for i in pending}
    done = w.run("finance", "decide_refund", issue_id=issue_id[:8], decision="approve", note="ok")
    assert done["status"] == "refunded" and done["amount"] == 89.0
    mine = w.run("ana", "my_issues")["issues"]
    assert mine[0]["status"] == "refunded" and "approved" in mine[0]["latest_update"]


@pytest.mark.parametrize("status", ["shipped", "delivered"])
def test_customer_cannot_cancel_after_shipping(w, status):
    number = w.order(status=status, delivered_days_ago=1 if status == "delivered" else None)
    with pytest.raises(ToolError, match="can no longer be cancelled"):
        w.run("ana", "cancel_order", order_number=number)
    assert w.db.scalar(select(Order).where(Order.order_number == number)).status == status


def test_customer_return_flow_and_rules(w):
    number = w.order(status="delivered", delivered_days_ago=3)
    out = w.run(
        "ana", "request_return", order_number=number, reason="keys are too loud", condition="opened"
    )
    assert (
        out["restocking_fee_pct"] == 10 and out["return_shipping_egp"] == 99.0 and out["message_ar"]
    )
    with pytest.raises(ToolError, match="already open"):
        w.run("ana", "request_return", order_number=number, reason="again")
    # support sees it in the queue and the customer sees the public note
    queue = w.run("support", "list_issues", category="return")["issues"]
    assert out["issue_id"] in {i["issue_id"] for i in queue}
    assert w.run("ana", "issue_detail", issue_id=out["short_id"])["issue"]["notes"]


def test_return_negative_cases(w):
    fresh = w.order(status="processing")
    with pytest.raises(ToolError, match="Only delivered"):
        w.run("ana", "request_return", order_number=fresh, reason="x")
    old = w.order(status="delivered", delivered_days_ago=45)
    with pytest.raises(ToolError, match="return window"):
        w.run("ana", "request_return", order_number=old, reason="changed my mind")
    # opened items have a shorter window, defective items a longer one
    mid = w.order(status="delivered", delivered_days_ago=20)
    with pytest.raises(ToolError, match="14 days"):
        w.run("ana", "request_return", order_number=mid, reason="meh", condition="opened")
    assert (
        w.run(
            "ana",
            "request_return",
            order_number=mid,
            reason="dead on arrival",
            condition="defective",
        )["return_shipping_egp"]
        == 0
    )
    ok = w.order(status="delivered", delivered_days_ago=2)
    for args, message in (
        ({"reason": ""}, "why"),
        ({"reason": "x", "condition": "broken"}, "Condition"),
        ({"reason": "x", "sku": "NX-TV-001"}, "not on this order"),
    ):
        with pytest.raises(ToolError, match=message):
            w.run("ana", "request_return", order_number=ok, **args)


def test_customer_reports_problem_follows_up_and_attaches_receipt(w):
    number = w.order(status="delivered", delivered_days_ago=2)
    issue = w.run(
        "ana",
        "report_order_issue",
        order_number=number,
        category="damaged",
        description="Screen cracked, card 4111 1111 1111 1111",
    )
    iid = issue["issue_id"]
    detail = w.run("support", "issue_detail", issue_id=iid)["issue"]
    assert detail["status"] == "open"
    w.run(
        "support",
        "update_issue_status",
        issue_id=iid[:8],
        status="waiting_customer",
        customer_message="Please send a photo description.",
    )
    assert w.run("ana", "my_issues")["issues"][0]["status"] == "waiting_customer"
    reply = w.run(
        "ana", "add_issue_comment", issue_id=iid[:8], comment="The corner of the screen is cracked."
    )
    assert reply["status"] == "in_progress"
    # upload a private receipt through the real endpoint, then attach it
    token = w.client.post(
        "/api/v1/auth/login", json={"email": EMAILS["ana"], "password": "Nexus#Demo2026"}
    ).json()["access_token"]
    up = w.client.post(
        "/api/v1/knowledge/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "receipt-ana.txt",
                f"Receipt for order {number}: Mechanical Keyboard 89 USD".encode(),
                "text/plain",
            )
        },
    )
    assert up.status_code == 201, up.text
    linked = w.run(
        "ana", "attach_receipt", order_number=number, document="receipt-ana", issue_id=iid
    )
    assert linked["attached"] == "receipt-ana.txt"
    notes = w.run("support", "issue_detail", issue_id=iid)["issue"]["notes"]
    assert any("receipt" in n["text"].lower() for n in notes)
    assert w.audit("receipt.attach")


def test_receipt_negative_cases(w):
    number = w.order(status="delivered", delivered_days_ago=2)
    with pytest.raises(ToolError, match="Upload it first"):
        w.run("ana", "attach_receipt", order_number=number, document="nothing-here")
    with pytest.raises(ToolError, match="which uploaded file"):
        w.run("ana", "attach_receipt", order_number=number)
    # a file uploaded by Omar cannot be attached by Ana
    omar = w.principal("omar")
    doc = Document(
        organization_id=omar.organization_id,
        owner_id=omar.user_id,
        workspace="customer",
        scope=f"private:{omar.user_id}",
        title="omar-receipt.txt",
        content_hash="x" * 64,
    )
    w.db.add(doc)
    w.db.commit()
    with pytest.raises(ToolError, match="Upload it first"):
        w.run("ana", "attach_receipt", order_number=number, document="omar-receipt")


def test_customer_cannot_touch_other_customers_data(w):
    omar_order = w.order("omar", status="processing")
    omar_delivered = w.order("omar", status="delivered", delivered_days_ago=2)
    for tool, args in (
        ("cancel_order", {"order_number": omar_order}),
        ("request_return", {"order_number": omar_delivered, "reason": "x"}),
        ("track_shipment", {"order_number": omar_delivered}),
        ("report_order_issue", {"order_number": omar_delivered, "description": "x"}),
        ("attach_receipt", {"order_number": omar_delivered, "document": "x"}),
    ):
        with pytest.raises(ToolError, match="Order not found"):
            w.run("ana", tool, **args)
    assert w.db.scalar(select(Order).where(Order.order_number == omar_order)).status == "processing"
    omar_issue = w.run(
        "omar",
        "report_order_issue",
        order_number=omar_delivered,
        category="late",
        description="late",
    )["issue_id"]
    for tool, args in (("issue_detail", {}), ("add_issue_comment", {"comment": "hi"})):
        with pytest.raises(ToolError, match="Issue not found"):
            w.run("ana", tool, issue_id=omar_issue, **args)
    assert all(i["issue_id"] != omar_issue for i in w.run("ana", "my_issues")["issues"])


def test_customer_denied_staff_tools(w):
    number = w.order()
    for tool, args in (
        ("update_shipment_status", {"order_number": number, "status": "delivered"}),
        ("create_shipment", {"order_number": number, "carrier": "CityRun"}),
        ("update_issue_status", {"issue_id": "12345678", "status": "closed"}),
        ("add_issue_note", {"issue_id": "12345678", "note": "x"}),
        ("request_refund", {"order_number": number, "amount": 1, "reason": "x"}),
        ("decide_refund", {"issue_id": "12345678", "decision": "approve"}),
        ("request_reorder", {"sku": "NX-AC-001", "quantity": 5}),
        ("list_issues", {}),
        ("delayed_shipments", {}),
    ):
        with pytest.raises(ToolDenied):
            w.run("ana", tool, **args)


# ---------------------------------------------------------------- support scenario


def _issue(w, who="ana", category="damaged", status="delivered", paid=0.0, qty=1):
    number = w.order(
        who,
        status=status,
        paid=paid,
        delivered_days_ago=2 if status == "delivered" else None,
        qty=qty,
    )
    out = w.run(
        who,
        "report_order_issue",
        order_number=number,
        category=category,
        description="Item arrived broken",
    )
    return number, out["issue_id"]


def test_support_handles_issue_end_to_end_with_customer_visibility(w):
    number, iid = _issue(w)
    queue = w.run("support", "list_issues")["issues"]
    assert iid in {i["issue_id"] for i in queue} and queue[0]["customer"]["email"]
    w.run(
        "support",
        "update_issue_status",
        issue_id=iid[:8],
        status="in_progress",
        note="checking photos",
    )
    w.run(
        "support", "add_issue_note", issue_id=iid, note="Customer is a premium account, prioritise"
    )
    w.run(
        "support",
        "add_issue_note",
        issue_id=iid,
        note="We will send a replacement.",
        visible_to_customer="yes",
    )
    staff_view = w.run("support", "issue_detail", issue_id=iid)["issue"]
    assert {n["internal"] for n in staff_view["notes"]} == {True, False}
    customer_view = w.run("ana", "issue_detail", issue_id=iid)["issue"]
    texts = " ".join(n["text"] for n in customer_view["notes"])
    assert "replacement" in texts and "prioritise" not in texts and "customer" not in customer_view
    w.run(
        "support",
        "update_issue_status",
        issue_id=iid,
        status="resolved",
        customer_message="Replacement is on its way.",
    )
    assert w.run("ana", "my_issues")["issues"][0]["status"] == "resolved"
    assert iid not in {i["issue_id"] for i in w.run("support", "list_issues")["issues"]}
    resolved = w.run("support", "list_issues", status="resolved")["issues"]
    assert iid in {i["issue_id"] for i in resolved}
    changes = [json.loads(a.details_json) for a in w.audit("issue.status_change")]
    assert {"from": "open", "to": "in_progress"} in changes and {
        "from": "in_progress",
        "to": "resolved",
    } in changes
    # reopen by the customer replying is blocked; support can reopen
    with pytest.raises(ToolError, match="closed"):
        w.run("ana", "add_issue_comment", issue_id=iid, comment="still broken")
    assert w.run("support", "update_issue_status", issue_id=iid, status="open")["status"] == "open"


def test_support_status_rules(w):
    _, iid = _issue(w)
    with pytest.raises(ToolError, match="Status must be"):
        w.run("support", "update_issue_status", issue_id=iid, status="refunded")
    with pytest.raises(ToolError, match="at least 8"):
        w.run("support", "update_issue_status", issue_id="abc", status="closed")
    with pytest.raises(ToolError, match="not found"):
        w.run("support", "update_issue_status", issue_id="ffffffffffff", status="closed")
    w.run("support", "update_issue_status", issue_id=iid, status="closed")
    with pytest.raises(ToolError, match="only be reopened"):
        w.run("support", "update_issue_status", issue_id=iid, status="in_progress")
    with pytest.raises(ToolError, match="Write the note"):
        w.run("support", "add_issue_note", issue_id=iid, note="  ")
    with pytest.raises(ToolError, match="closed issue cannot be escalated"):
        w.run("support", "escalate_issue", issue_id=iid, to="logistics", reason="late")
    # ambiguous prefix: every uuid starts with some hex char, a 1-8 char prefix is too short or unique
    assert w.run("support", "list_issues", order_number="NX-00000")["issues"] == []


def test_support_escalates_late_parcel_to_logistics_who_resolve_it(w):
    number = w.order(status="processing")
    w.run("logistics", "create_shipment", order_number=number, carrier="SwiftShip", eta_days=1)
    iid = w.run(
        "ana",
        "report_order_issue",
        order_number=number,
        category="late",
        description="Not moved for days",
    )["issue_id"]
    with pytest.raises(ToolError, match="Escalate to"):
        w.run("support", "escalate_issue", issue_id=iid, to="marketing", reason="x")
    with pytest.raises(ToolError, match="reason"):
        w.run("support", "escalate_issue", issue_id=iid, to="logistics", reason="")
    out = w.run(
        "support",
        "escalate_issue",
        issue_id=iid,
        to="logistics",
        reason="2 days past ETA, carrier silent",
    )
    assert out["status"] == "escalated"
    # logistics sees it (late issues are theirs) and updates the shipment; both issue and shipment follow
    assert iid in {i["issue_id"] for i in w.run("logistics", "list_issues")["issues"]}
    upd = w.run(
        "logistics",
        "update_shipment_status",
        order_number=number,
        status="delayed",
        reason="Carrier hub backlog",
        new_eta=(NOW + timedelta(days=2)).date().isoformat(),
    )
    assert iid[:8] in upd["issues_notified"]
    notes = w.run("ana", "issue_detail", issue_id=iid)["issue"]["notes"]
    assert any("delayed" in n["text"] for n in notes)  # delay note is customer-visible
    assert not any("Escalated" in n["text"] for n in notes)  # escalation reason is internal


def test_support_refund_flow_with_finance_decision(w):
    number, iid = _issue(w, category="refund", paid=1899.0)
    with pytest.raises(ToolError, match="greater than zero"):
        w.run("support", "request_refund", issue_id=iid, amount=0, reason="x")
    with pytest.raises(ToolError, match="cannot exceed"):
        w.run("support", "request_refund", issue_id=iid, amount=5000, reason="x")
    with pytest.raises(ToolError, match="number"):
        w.run("support", "request_refund", issue_id=iid, amount="lots", reason="x")
    with pytest.raises(ToolError, match="reason"):
        w.run("support", "request_refund", issue_id=iid, amount=10, reason="")
    req = w.run(
        "support",
        "request_refund",
        issue_id=iid,
        amount=60,
        reason="Keyboard arrived broken, photos seen",
    )
    assert req["status"] == "refund_pending" and req["fast_track"] is True
    with pytest.raises(ToolError, match="already pending"):
        w.run("support", "request_refund", issue_id=iid, amount=10, reason="again")
    with pytest.raises(ToolError, match="pending with finance"):
        w.run("support", "update_issue_status", issue_id=iid, status="closed")
    # support cannot decide its own request
    with pytest.raises(ToolDenied):
        w.run("support", "decide_refund", issue_id=iid, decision="approve")
    detail = w.run("finance", "issue_detail", issue_id=iid)["issue"]
    assert detail["refund_request"]["amount"] == 60
    with pytest.raises(ToolError, match="Decision must"):
        w.run("finance", "decide_refund", issue_id=iid, decision="maybe")
    rejected = w.run(
        "finance",
        "decide_refund",
        issue_id=iid,
        decision="reject",
        note="Photos do not show damage",
    )
    assert rejected["status"] == "refund_rejected"
    assert "not approved" in w.run("ana", "my_issues")["issues"][0]["latest_update"]
    with pytest.raises(ToolError, match="no pending"):
        w.run("finance", "decide_refund", issue_id=iid, decision="approve")
    # reopen and request again, approve, and check the cap on total refunds
    w.run("support", "update_issue_status", issue_id=iid, status="open")
    w.run("support", "request_refund", issue_id=iid, amount=60, reason="New evidence")
    assert (
        w.run("finance", "decide_refund", issue_id=iid, decision="approve")["status"] == "refunded"
    )
    w.run("support", "update_issue_status", issue_id=iid, status="open")
    with pytest.raises(ToolError, match="refundable balance of 1839.00"):
        w.run("support", "request_refund", issue_id=iid, amount=1900, reason="more")
    assert len(w.audit("refund.request")) == 2 and len(w.audit("refund.approve")) == 1


def test_finance_must_give_reason_to_reject_and_support_refund_by_order(w):
    number = w.order(status="delivered", delivered_days_ago=2, paid=89.0)
    req = w.run(
        "support",
        "request_refund",
        order_number=number,
        amount=20,
        reason="Goodwill after late delivery",
    )
    with pytest.raises(ToolError, match="reason when rejecting"):
        w.run("finance", "decide_refund", issue_id=req["issue_id"], decision="reject")
    out = w.run("admin", "decide_refund", issue_id=req["issue_id"], decision="approve")
    assert out["invoice"]
    assert out["invoice_status"] in {"partially_refunded", "refunded"}


def test_support_cancels_on_behalf_and_staff_role_limits(w):
    number = w.order(status="processing")
    assert (
        w.run("support", "cancel_order", order_number=number, reason="customer called")["status"]
        == "cancelled"
    )
    for who in ("logistics", "finance", "sales"):
        with pytest.raises(ToolDenied):
            w.run(who, "cancel_order", order_number=w.order())
    # logistics and finance only see their own issue categories
    _, refund_issue = _issue(w, category="refund")
    _, damaged_issue = _issue(w, category="damaged")
    assert refund_issue not in {i["issue_id"] for i in w.run("logistics", "list_issues")["issues"]}
    assert damaged_issue not in {i["issue_id"] for i in w.run("finance", "list_issues")["issues"]}
    with pytest.raises(ToolError, match="Issue not found"):
        w.run("logistics", "add_issue_note", issue_id=refund_issue, note="x")
    with pytest.raises(ToolError, match="Issue not found"):
        w.run("finance", "issue_detail", issue_id=damaged_issue)
    with pytest.raises(ToolDenied):
        w.run("logistics", "update_issue_status", issue_id=damaged_issue, status="closed")
    assert w.run(
        "logistics", "add_issue_note", issue_id=damaged_issue, note="Parcel photos received"
    )["noted"]


def test_secrets_in_notes_are_redacted(w):
    _, iid = _issue(w)
    w.run(
        "support",
        "add_issue_note",
        issue_id=iid,
        note="customer wrote card 4111 1111 1111 1111 in chat",
        visible_to_customer="yes",
    )
    stored = " ".join(a.details_json for a in w.audit("issue.note"))
    assert "4111 1111 1111 1111" not in stored


# ---------------------------------------------------------------- logistics scenario


def test_logistics_dispatch_updates_and_customer_sees_each_step(w):
    number = w.order(status="processing", sku="NX-AC-001", qty=2)
    before = w.run("logistics", "stock_check", sku="NX-AC-001")["stock"]
    out = w.run("logistics", "create_shipment", order_number=number, carrier="CityRun", eta_days=3)
    assert out["stock_deducted"] == {"NX-AC-001": 2} and out["tracking_number"].startswith("TRK")
    assert w.run("logistics", "stock_check", sku="NX-AC-001")["stock"] == before - 2
    assert w.run("ana", "order_status", order_number=number)["order"]["status"] == "shipped"
    with pytest.raises(ToolError, match="Only processing"):
        w.run("logistics", "create_shipment", order_number=number, carrier="CityRun")
    steps = [
        ("out_for_delivery", {}),
        ("exception", {"reason": "Wrong address"}),
        ("in_transit", {"event": "Address corrected"}),
    ]
    for status, extra in steps:
        w.run("logistics", "update_shipment_status", order_number=number, status=status, **extra)
        assert w.run("ana", "track_shipment", order_number=number)["shipment"]["status"] == status
    done = w.run(
        "logistics",
        "update_shipment_status",
        order_number=number,
        status="delivered",
        event="Left with neighbour",
    )
    assert done["order_status"] == "delivered"
    history = w.run("ana", "track_shipment", order_number=number)["history"]
    assert [h["status"] for h in history] == [
        "in_transit",
        "out_for_delivery",
        "exception",
        "in_transit",
        "delivered",
    ]
    assert w.run("support", "shipments_overview", status="delivered")["shipments"]
    ret = w.run("logistics", "update_shipment_status", order_number=number, status="returned")
    assert ret["order_status"] == "returned"
    with pytest.raises(ToolError, match="cannot move"):
        w.run("logistics", "update_shipment_status", order_number=number, status="in_transit")


def test_logistics_negative_cases(w):
    processing = w.order(status="processing")
    shipped = w.order(status="delivered", delivered_days_ago=1)
    with pytest.raises(ToolError, match="no shipment"):
        w.run(
            "logistics",
            "update_shipment_status",
            order_number=processing,
            status="delayed",
            reason="x",
            new_eta="2099-01-01",
        )
    for args, message in (
        ({"carrier": "FedUp"}, "Carrier must"),
        ({"carrier": "CityRun", "eta_days": 99}, "between 1 and 14"),
        ({"carrier": "CityRun", "eta_days": "soon"}, "whole number"),
    ):
        with pytest.raises(ToolError, match=message):
            w.run("logistics", "create_shipment", order_number=processing, **args)
    with pytest.raises(ToolError, match="Only processing"):
        w.run("logistics", "create_shipment", order_number=shipped, carrier="CityRun")
    w.run("logistics", "create_shipment", order_number=processing, carrier="CityRun")
    for args, message in (
        ({"status": "teleported"}, "Status must"),
        ({"status": "delayed", "new_eta": "2099-01-01"}, "reason"),
        ({"status": "delayed", "reason": "x"}, "new ETA"),
        ({"status": "delayed", "reason": "x", "new_eta": "31/12/2099"}, "Dates must"),
        ({"status": "delayed", "reason": "x", "new_eta": "2020-01-01"}, "past"),
        ({"status": "exception"}, "reason"),
    ):
        with pytest.raises(ToolError, match=message):
            w.run("logistics", "update_shipment_status", order_number=processing, **args)
    for who in ("support", "finance", "sales", "ana"):
        with pytest.raises(ToolDenied):
            w.run(who, "update_shipment_status", order_number=processing, status="delivered")
    assert w.db.scalar(select(Order).where(Order.order_number == processing)).status == "shipped"


def test_dispatch_refused_when_stock_is_short(w):
    number = w.order(status="processing", sku="NX-HA-004", qty=2)  # vacuum, stock 4
    product = w.db.scalar(select(Product).where(Product.sku == "NX-HA-004"))
    product.stock = 1
    w.db.commit()
    with pytest.raises(ToolError, match="Not enough stock"):
        w.run("logistics", "create_shipment", order_number=number, carrier="SwiftShip")
    assert w.db.scalar(select(Order).where(Order.order_number == number)).status == "processing"
    assert w.db.scalar(select(Product).where(Product.sku == "NX-HA-004")).stock == 1


def test_delayed_shipments_report(w):
    number = w.order(status="processing")
    w.run("logistics", "create_shipment", order_number=number, carrier="SwiftShip", eta_days=1)
    shipment = w.db.scalar(
        select(Shipment)
        .join(Order, Order.id == Shipment.order_id)
        .where(Order.order_number == number)
    )
    shipment.eta = NOW - timedelta(days=3)
    w.db.commit()
    rows = w.run("support", "delayed_shipments")["shipments"]
    mine = next(r for r in rows if r["order_number"] == number)
    assert mine["days_late"] >= 2 and mine["investigate"] is True
    assert w.run("ana", "track_shipment", order_number=number)["shipment"]["overdue"] is True
    w.run("logistics", "update_shipment_status", order_number=number, status="delivered")
    assert number not in {
        r["order_number"] for r in w.run("logistics", "delayed_shipments")["shipments"]
    }


def test_stock_adjust_reorder_flow_and_limits(w):
    sku = "NX-HA-004"
    check = w.run("logistics", "stock_check", sku=sku)
    assert (
        check["stock"] == 4 and check["below_reorder_point"] is True and check["reorder_point"] == 5
    )
    assert w.run("logistics", "stock_check", sku="NX-AC-001")["reorder_point"] == 15
    adj = w.run(
        "logistics",
        "request_stock_adjustment",
        sku=sku,
        delta=-1,
        reason="One unit damaged in aisle",
    )
    assert (
        w.db.scalar(select(Product).where(Product.sku == sku)).stock == 4
    )  # request changes nothing
    with pytest.raises(ToolError, match="Only an admin"):
        w.run("finance", "decide_stock_request", request_id=adj["request_id"], decision="approve")
    with pytest.raises(ToolDenied):
        w.run("logistics", "decide_stock_request", request_id=adj["request_id"], decision="approve")
    with pytest.raises(ToolError, match="reason when rejecting"):
        w.run("admin", "decide_stock_request", request_id=adj["request_id"], decision="reject")
    approved = w.run(
        "admin", "decide_stock_request", request_id=adj["short_id"], decision="approve"
    )
    assert approved["status"] == "completed" and approved["new_stock"] == 3
    assert w.run("sales", "stock_check", sku=sku)["stock"] == 3  # sales sees the same stock
    with pytest.raises(ToolError, match="already completed"):
        w.run("admin", "decide_stock_request", request_id=adj["request_id"], decision="approve")
    # reorder: logistics asks, finance approves, logistics receives in two parts
    re = w.run("logistics", "request_reorder", sku=sku, quantity=10, reason="Below point")
    assert (
        w.run("finance", "decide_stock_request", request_id=re["request_id"], decision="approve")[
            "status"
        ]
        == "approved"
    )
    with pytest.raises(ToolError, match="Received quantity"):
        w.run("logistics", "receive_reorder", request_id=re["request_id"], quantity=11)
    assert (
        w.run("logistics", "receive_reorder", request_id=re["request_id"], quantity=10)["stock"]
        == 13
    )
    with pytest.raises(ToolError, match="approved reorder"):
        w.run("logistics", "receive_reorder", request_id=re["request_id"])
    listed = w.run("sales", "list_stock_requests", status="completed")["requests"]
    assert {r["type"] for r in listed} == {"stock.adjust", "stock.reorder"}
    assert (
        len(w.audit("stock.request")) == 0
        and w.audit("stock.adjust.request")
        and w.audit("stock.receive")
    )
    # a rejected reorder stays rejected and cannot be received
    r2 = w.run("logistics", "request_reorder", sku=sku, quantity=5)
    assert (
        w.run(
            "admin",
            "decide_stock_request",
            request_id=r2["request_id"],
            decision="reject",
            note="Supplier on hold",
        )["status"]
        == "rejected"
    )
    with pytest.raises(ToolError, match="approved reorder"):
        w.run("logistics", "receive_reorder", request_id=r2["request_id"])


def test_stock_request_validation_and_denials(w):
    sku = "NX-AC-001"
    for args, message in (
        ({"sku": "NX-NOPE", "delta": 1, "reason": "x"}, "Product not found"),
        ({"sku": sku, "delta": "many", "reason": "x"}, "whole number"),
        ({"sku": sku, "delta": 0, "reason": "x"}, "non-zero"),
        ({"sku": sku, "delta": 5000, "reason": "x"}, "at most"),
        ({"sku": sku, "delta": 5, "reason": ""}, "reason"),
        ({"sku": sku, "delta": -9999 + 9000, "reason": "x"}, "below zero"),
    ):
        with pytest.raises(ToolError, match=message):
            w.run("logistics", "request_stock_adjustment", **args)
    for args, message in (
        ({"sku": sku, "quantity": 0}, "between"),
        ({"sku": sku, "quantity": "x"}, "whole number"),
        ({"sku": sku, "quantity": 99999}, "between"),
    ):
        with pytest.raises(ToolError, match=message):
            w.run("logistics", "request_reorder", **args)
    for tool in ("decide_stock_request", "receive_reorder"):
        with pytest.raises(ToolError, match="at least 8"):
            w.run("admin", tool, request_id="x", decision="approve")
        with pytest.raises(ToolError, match="not found"):
            w.run("admin", tool, request_id="deadbeefdeadbeef", decision="approve")
    for who in ("ana", "support", "sales"):
        with pytest.raises(ToolDenied):
            w.run(who, "request_stock_adjustment", sku=sku, delta=1, reason="x")
        with pytest.raises(ToolDenied):
            w.run(who, "request_reorder", sku=sku, quantity=1)
    with pytest.raises(ToolDenied):
        w.run("ana", "list_stock_requests")
    approvals = w.db.scalars(select(Approval)).all()
    assert approvals == []  # nothing was created by the rejected calls


# ---------------------------------------------------------------- cross-role scenario


def test_full_cross_role_story_one_order_three_roles(w):
    """Customer orders, logistics dispatches, parcel is delayed, customer complains, support
    escalates and requests a refund, finance decides: one order, every role sees the same facts."""
    number = w.order("ana", status="processing", paid=89.0)
    w.run("logistics", "create_shipment", order_number=number, carrier="SwiftShip", eta_days=1)
    w.run(
        "logistics",
        "update_shipment_status",
        order_number=number,
        status="delayed",
        reason="Hub flooding",
        new_eta=(NOW + timedelta(days=6)).date().isoformat(),
    )
    assert w.run("ana", "track_shipment", order_number=number)["shipment"]["status"] == "delayed"
    iid = w.run(
        "ana",
        "report_order_issue",
        order_number=number,
        category="late",
        description="I need it this week, cancel please",
    )["issue_id"]
    with pytest.raises(ToolError, match="can no longer be cancelled"):
        w.run("ana", "cancel_order", order_number=number)
    w.run(
        "support",
        "escalate_issue",
        issue_id=iid,
        to="finance",
        reason="Customer wants out, parcel 6 days late",
    )
    w.run(
        "support",
        "request_refund",
        issue_id=iid,
        amount=89,
        reason="Delay over 5 days, customer declined to wait",
    )
    assert (
        w.run(
            "finance",
            "decide_refund",
            issue_id=iid,
            decision="approve",
            note="Approved, delay policy",
        )["status"]
        == "refunded"
    )
    final = w.run("ana", "issue_detail", issue_id=iid)["issue"]
    assert final["status"] == "refunded" and any("approved" in n["text"] for n in final["notes"])
    assert not any("Escalated" in n["text"] for n in final["notes"])
    actors = {a.actor_id for a in w.db.scalars(select(AuditLog)).all()}
    assert {w.principal(r).user_id for r in ("ana", "logistics", "support", "finance")} <= actors


# ---------------------------------------------------------------- chat layer (English and Arabic)


def _chat(w, who: str, text: str) -> tuple[str, str]:
    token = w.client.post(
        "/api/v1/auth/login", json={"email": EMAILS[who], "password": "Nexus#Demo2026"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    conv = w.client.post("/api/v1/conversations", json={}, headers=headers).json()["id"]
    run = w.client.post(
        f"/api/v1/conversations/{conv}/runs", json={"content": text}, headers=headers
    ).json()
    stream = w.client.get(run["events_url"], headers=headers).text
    messages = w.client.get(f"/api/v1/conversations/{conv}", headers=headers).json()["messages"]
    return messages[-1]["content"], stream


def test_chat_tracking_after_logistics_update_in_english_and_arabic(w):
    number = w.order(status="processing")
    w.run("logistics", "create_shipment", order_number=number, carrier="CityRun", eta_days=2)
    w.run(
        "logistics",
        "update_shipment_status",
        order_number=number,
        status="delayed",
        reason="Hub backlog",
        new_eta=(NOW + timedelta(days=4)).date().isoformat(),
    )
    for text in (f"Where is order {number}?", f"فين طلبي {number}؟"):
        answer, stream = _chat(w, "ana", text)
        assert answer.strip()
        assert "tool_result" in stream and number in stream and "delayed" in stream
    # another customer asking about the same order gets no data
    _, other = _chat(w, "omar", f"Where is order {number}?")
    assert "delayed" not in other and "CityRun" not in other
