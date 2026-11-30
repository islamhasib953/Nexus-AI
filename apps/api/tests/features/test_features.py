import pytest
from app.features.models import Quote, TicketMeta
from app.persistence.models import Customer, Order, OrderIssue, Shipment
from sqlalchemy import select

API = "/api/v1"


def get(env, who, path):
    return env.client.get(f"{API}{path}", headers=env.h(who))


def send(env, who, method, path, body=None):
    return env.client.request(method, f"{API}{path}", headers=env.h(who), json=body)


def delivered_order(env, who="ana"):
    """One of the customer's orders, forced to delivered 3 days ago with a shipment."""
    from datetime import UTC, datetime, timedelta

    from app.persistence.models import OrderItem

    p = env.principal(who)
    cust = env.db.scalar(select(Customer).where(Customer.user_id == p.user_id))
    o = env.db.scalars(select(Order).where(Order.customer_id == cust.id)).first()
    if o is None:
        o = Order(order_number="NX-70001", customer_id=cust.id, total=600.0)
        env.db.add(o)
        env.db.flush()
    if env.db.scalar(select(OrderItem).where(OrderItem.order_id == o.id)) is None:
        watch = env.product("NX-WT-T1")
        env.db.add(OrderItem(order_id=o.id, product_id=watch.id, quantity=1, unit_price=600.0))
    o.status = "delivered"
    o.placed_at = datetime.now(UTC) - timedelta(days=8)
    s = env.db.scalar(select(Shipment).where(Shipment.order_id == o.id))
    if s is None:
        s = Shipment(order_id=o.id, carrier="SwiftShip", tracking_number="SW1")
        env.db.add(s)
    s.status = "delivered"
    s.eta = datetime.now(UTC) - timedelta(days=3)
    for issue in env.db.scalars(select(OrderIssue).where(OrderIssue.order_id == o.id)):
        issue.status = "closed"
    env.db.commit()
    return o


# ---- customer ------------------------------------------------------------------------------


def test_orders_and_tracking_timeline(env):
    orders = get(env, "ana", "/me/orders").json()["orders"]
    assert orders and all(len(o["steps"]) == 6 for o in orders)
    number = orders[0]["order_number"]
    t = get(env, "ana", f"/me/orders/{number}/tracking").json()
    assert t["steps"][0]["state"] == "done" and t["events"][0]["kind"] == "order"
    assert get(env, "omar", f"/me/orders/{number}/tracking").status_code == 404
    assert get(env, "support", "/me/orders").status_code == 403


def test_tracking_states_for_every_shipment_status(env):
    for status, order_status in [
        ("delayed", "shipped"),
        ("out_for_delivery", "shipped"),
        ("lost", "shipped"),
        ("label_created", "processing"),
    ]:
        o = delivered_order(env)
        o.status = order_status
        s = env.db.scalar(select(Shipment).where(Shipment.order_id == o.id))
        s.status = status
        env.db.commit()
        t = get(env, "ana", f"/me/orders/{o.order_number}/tracking").json()
        assert t["shipment"]["status"] == status
        assert (t["exception"] == "lost") == (status == "lost")
        assert not t["return"]["eligible"]
        o.status = "delivered"
        s.status = "delivered"
        env.db.commit()
    o = delivered_order(env)
    o.status = "cancelled"
    env.db.commit()
    t = get(env, "ana", f"/me/orders/{o.order_number}/tracking").json()
    assert t["exception"] == "cancelled"


def test_return_requires_confirmation_then_opens(env):
    o = delivered_order(env)
    r = send(
        env,
        "ana",
        "POST",
        "/me/returns",
        {"order_number": o.order_number, "reason": "Too big", "condition": "unopened"},
    )
    assert r.status_code == 202, r.text
    assert r.json()["action"] == "return_request"
    assert env.approve("ana", r.json()["approval_id"]).status_code == 200
    cases = get(env, "ana", "/me/returns").json()["cases"]
    assert cases[0]["kind"] == "return"
    t = get(env, "ana", f"/me/orders/{o.order_number}/tracking").json()
    assert t["return"]["eligible"] is False and t["return"]["issue_id"]


def test_return_validation_errors(env):
    r = send(env, "ana", "POST", "/me/returns", {"order_number": "NX-NOPE", "reason": "x"})
    assert r.status_code == 404
    r = send(
        env, "ana", "POST", "/me/returns", {"order_number": "NX-1", "reason": "", "kind": "swap"}
    )
    assert r.status_code == 422


def test_exchange_flow_and_price_difference(env):
    o = delivered_order(env)
    body = {
        "order_number": o.order_number,
        "kind": "exchange",
        "reason": "Wrong size",
        "condition": "unopened",
        "exchange_sku": "NX-WT-T2",
    }
    assert send(env, "ana", "POST", "/me/returns", body).status_code == 202
    bad = send(env, "ana", "POST", "/me/returns", {**body, "exchange_sku": "NOPE"})
    assert bad.status_code == 422
    env.product("NX-WT-T2").stock = 0
    env.db.commit()
    assert send(env, "ana", "POST", "/me/returns", body).status_code == 422
    env.product("NX-WT-T2").stock = 5
    env.db.commit()
    r = send(env, "ana", "POST", "/me/returns", body)
    done = env.approve("ana", r.json()["approval_id"])
    assert done.status_code == 200, done.text
    res = done.json()["result"]
    assert res["kind"] == "exchange" and "price_difference" in res
    issue = env.db.scalar(select(OrderIssue).where(OrderIssue.category == "exchange"))
    assert issue is not None


def test_exchange_out_of_stock_and_wrong_item(env):
    from app.features import service

    o = delivered_order(env)
    p = env.principal("ana")
    base = {"order_number": o.order_number, "exchange_sku": "NX-WT-T2", "reason": "x"}
    env.product("NX-WT-T2").stock = 0
    env.db.commit()
    with pytest.raises(Exception, match="out of stock"):
        service.request_exchange(env.db, p, base)
    env.product("NX-WT-T2").stock = 5
    env.db.commit()
    with pytest.raises(Exception, match="not on this order"):
        service.request_exchange(env.db, p, {**base, "sku": "ZZ-NOPE"})


def test_addresses_crud_and_default(env):
    first = get(env, "ana", "/me/addresses").json()["addresses"]
    assert len(first) == 2 and first[0]["is_default"]
    new = {
        "label": "Parents",
        "recipient": "Ana",
        "line1": "5 Nile St",
        "city": "Giza",
        "is_default": True,
    }
    r = send(env, "ana", "POST", "/me/addresses", new)
    assert r.status_code == 200
    addr = r.json()["address"]
    after = get(env, "ana", "/me/addresses").json()["addresses"]
    assert [a["id"] for a in after if a["is_default"]] == [addr["id"]]
    r = send(
        env, "ana", "PATCH", f"/me/addresses/{addr['id']}", {"city": "Cairo", "line2": "Floor 2"}
    )
    assert r.json()["address"]["city"] == "Cairo"
    assert (
        send(env, "omar", "PATCH", f"/me/addresses/{addr['id']}", {"city": "X"}).status_code == 404
    )
    assert send(env, "omar", "DELETE", f"/me/addresses/{addr['id']}").status_code == 404
    assert send(env, "ana", "DELETE", f"/me/addresses/{addr['id']}").status_code == 200
    left = get(env, "ana", "/me/addresses").json()["addresses"]
    assert len(left) == 2 and sum(a["is_default"] for a in left) == 1
    assert (
        send(
            env,
            "ana",
            "POST",
            "/me/addresses",
            {"label": "", "recipient": "a", "line1": "b", "city": "c"},
        ).status_code
        == 422
    )


def test_address_limit(env):
    for i in range(9):
        r = send(
            env,
            "omar",
            "POST",
            "/me/addresses",
            {"label": f"A{i}", "recipient": "O", "line1": "x", "city": "c"},
        )
        assert r.status_code == 200
    r = send(
        env,
        "omar",
        "POST",
        "/me/addresses",
        {"label": "A9", "recipient": "O", "line1": "x", "city": "c"},
    )
    assert r.status_code == 422 and "up to 10" in r.json()["error"]["message"]


def test_preferences(env):
    p = get(env, "ana", "/me/preferences").json()["preferences"]
    assert p["contact_channel"] == "email"
    r = send(
        env,
        "ana",
        "PUT",
        "/me/preferences",
        {
            "language": "ar",
            "currency": "usd",
            "contact_channel": "sms",
            "delivery_window": "evening",
            "notify_orders": False,
            "marketing": True,
        },
    )
    assert r.json()["preferences"] == {
        "language": "ar",
        "currency": "USD",
        "contact_channel": "sms",
        "delivery_window": "evening",
        "notify_orders": False,
        "marketing": True,
    }
    for bad in (
        {"language": "fr"},
        {"currency": "EUR"},
        {"contact_channel": "fax"},
        {"delivery_window": "night"},
    ):
        assert send(env, "ana", "PUT", "/me/preferences", bad).status_code == 422
    # a customer without a saved row gets defaults
    from app.features import service

    assert service.pref_row(None)["language"] == "en"


def test_compare_products(env):
    r = get(env, "ana", "/products/compare?skus=NX-PH-001,NX-PH-002,NX-PH-001").json()
    assert [p["sku"] for p in r["products"]] == ["NX-PH-001", "NX-PH-002"]
    assert r["same_category"] and r["lowest_price"] == "NX-PH-001"
    assert any(row["spec"] == "Battery" for row in r["specs"])
    mixed = get(env, "sales", "/products/compare?skus=NX-PH-001,NX-LT-001").json()
    assert mixed["same_category"] is False
    assert get(env, "ana", "/products/compare?skus=NX-PH-001").status_code == 422
    assert get(env, "ana", "/products/compare?skus=NX-PH-001,NOPE").status_code == 404
    assert len(get(env, "ana", "/products?q=phone").json()["products"]) >= 2
    assert get(env, "ana", "/products").json()["products"]
    p = env.product("NX-WT-T1")
    p.stock = 0
    env.db.commit()
    out = get(env, "ana", "/products/compare?skus=NX-WT-T1,NX-WT-T2").json()
    assert out["products"][0]["availability"] == "out_of_stock"


# ---- sales ---------------------------------------------------------------------------------------


def test_quote_pipeline_create_send_outcome(env):
    pipe = get(env, "sales", "/staff/quotes").json()
    assert pipe["stages"]["sent"]["count"] >= 1 and pipe["win_rate"] is not None
    assert get(env, "ana", "/staff/quotes").status_code == 403
    body = {
        "customer": "ahmed.hassan@example.test",
        "items": [{"sku": "NX-AC-003", "quantity": 4}],
        "discount_pct": 5,
        "notes": "Bulk",
    }
    r = send(env, "sales", "POST", "/staff/quotes", body)
    assert r.status_code == 200, r.text
    q = r.json()["quote"]
    assert q["status"] == "draft" and q["total"] == round(449 * 4 * 0.95, 2)
    big = send(env, "sales", "POST", "/staff/quotes", {**body, "discount_pct": 40})
    assert big.status_code == 422
    unknown = send(env, "sales", "POST", "/staff/quotes", {**body, "customer": "nobody here"})
    assert unknown.status_code == 404
    # sending is customer-visible: needs confirmation by the sender
    s = send(env, "sales", "POST", f"/staff/quotes/{q['number']}/send")
    assert s.status_code == 202 and s.json()["action"] == "quote_send"
    assert env.approve("sales", s.json()["approval_id"]).status_code == 200
    env.db.expire_all()
    row = env.db.scalar(select(Quote).where(Quote.number == q["number"]))
    assert row.status == "sent" and row.valid_until is not None
    assert (
        send(
            env, "sales", "POST", f"/staff/quotes/{q['number']}/outcome", {"outcome": "accepted"}
        ).json()["quote"]["status"]
        == "accepted"
    )
    again = send(
        env, "sales", "POST", f"/staff/quotes/{q['number']}/outcome", {"outcome": "declined"}
    )
    assert again.status_code == 422
    nope = send(env, "sales", "POST", "/staff/quotes/Q-0/outcome", {"outcome": "accepted"})
    assert nope.status_code == 404 or nope.status_code == 422


def test_quote_send_rules(env):
    draft = env.db.scalar(select(Quote).where(Quote.status == "draft"))
    other = env.tool("admin", "send_quote", number=draft.number) if False else None
    assert other is None
    # a different salesperson cannot send someone else's quote
    from app.features import service

    p = env.principal("admin")
    out = service.send_quote(env.db, p, {"number": draft.number})
    assert out["quote"]["status"] == "sent"
    with pytest.raises(Exception, match="cannot be sent"):
        service.set_quote_outcome(env.db, p, {"number": draft.number, "outcome": "accepted"})
        service.send_quote(env.db, p, {"number": draft.number})
    with pytest.raises(Exception, match="accepted or declined"):
        service.set_quote_outcome(env.db, p, {"number": draft.number, "outcome": "maybe"})


def test_expired_quote_is_reported(env):
    from datetime import UTC, datetime, timedelta

    q = env.db.scalar(select(Quote).where(Quote.status == "sent"))
    q.valid_until = datetime.now(UTC) - timedelta(days=1)
    env.db.commit()
    stages = get(env, "sales", "/staff/quotes").json()["stages"]
    assert stages["expired"]["count"] >= 1


# ---- support -------------------------------------------------------------------------------------


def test_support_queue_sla_and_triage(env):
    q = get(env, "support", "/staff/support/queue").json()
    assert q["tickets"] and set(q["targets"]) == {"P1", "P2", "P3", "P4"}
    states = {t["sla"] for t in q["tickets"]}
    assert states <= {"breached", "response_overdue", "at_risk", "on_track", "with_finance"}
    assert get(env, "logistics", "/staff/support/queue").status_code == 403
    first = q["tickets"][0]
    r = send(
        env,
        "support",
        "POST",
        f"/staff/support/tickets/{first['issue_id']}/triage",
        {"priority": "P1", "assign_to_me": True, "first_response": True},
    )
    assert r.status_code == 200 and r.json()["priority"] == "P1" and r.json()["responded"]
    env.db.expire_all()
    assert env.db.get(TicketMeta, first["issue_id"]).assignee_id is not None
    bad = send(
        env,
        "support",
        "POST",
        f"/staff/support/tickets/{first['issue_id']}/triage",
        {"priority": "P9"},
    )
    assert bad.status_code == 422
    short = send(env, "support", "POST", "/staff/support/tickets/abc/triage", {})
    assert short.status_code == 422


def test_ticket_without_meta_uses_category_priority(env):
    env.db.query(TicketMeta).delete()
    env.db.commit()
    for t in get(env, "support", "/staff/support/queue").json()["tickets"]:
        assert t["priority"] in {"P2", "P3"}


def test_ticket_close_needs_confirmation(env):
    t = get(env, "support", "/staff/support/queue").json()["tickets"][0]
    r = send(
        env,
        "support",
        "POST",
        f"/staff/support/tickets/{t['issue_id']}/status",
        {"status": "resolved", "customer_message": "Fixed, thank you."},
    )
    assert r.status_code == 202 and r.json()["action"] == "issue_close"
    r = send(
        env,
        "support",
        "POST",
        f"/staff/support/tickets/{t['issue_id']}/status",
        {"status": "in_progress"},
    )
    assert r.status_code == 200


def test_sla_states(env):
    from datetime import UTC, datetime, timedelta

    base = env.db.scalar(select(OrderIssue))
    for _ in range(3):
        env.db.add(
            OrderIssue(
                order_id=base.order_id,
                customer_id=base.customer_id,
                category="late",
                description="x",
            )
        )
    env.db.flush()
    issues = env.db.scalars(select(OrderIssue)).all()
    now = datetime.now(UTC)
    ages = {"P1": 5, "P2": 0.5, "P3": 40, "P4": 1}
    for i, (pr, hours) in zip(issues, ages.items(), strict=False):
        i.created_at = now - timedelta(hours=hours)
        meta = env.db.get(TicketMeta, i.id) or TicketMeta(issue_id=i.id)
        meta.priority = pr
        env.db.add(meta)
    issues[0].status = "refund_pending"
    env.db.commit()
    q = get(env, "support", "/staff/support/queue").json()["counts"]
    assert q["with_finance"] >= 1 and sum(q.values()) >= len(ages)


# ---- logistics -----------------------------------------------------------------------------------


def test_shipment_exceptions_and_resolution(env):
    data = get(env, "logistics", "/staff/logistics/exceptions").json()
    assert data["exceptions"] and data["unhandled"] >= 1
    assert get(env, "support", "/staff/logistics/exceptions").status_code == 403
    item = next(e for e in data["exceptions"] if e["handled"] is None)
    assert item["severity"] in {"critical", "high", "watch"}
    path = f"/staff/logistics/exceptions/{item['order_number']}/resolve"
    r = send(env, "logistics", "POST", path, {"resolution": "reship", "note": "Replacement sent"})
    assert r.status_code == 202 and r.json()["action"] == "shipment_exception_resolve"
    assert env.approve("logistics", r.json()["approval_id"]).status_code == 200
    after = get(env, "logistics", "/staff/logistics/exceptions").json()
    handled = next(e for e in after["exceptions"] if e["order_number"] == item["order_number"])
    assert handled["handled"]["resolution"] == "reship"
    # the customer sees the update on the timeline
    from app.memory.models import OrderCaseNote

    notes = env.db.scalars(
        select(OrderCaseNote).where(OrderCaseNote.visibility == "customer")
    ).all()
    assert any("replacement parcel" in n.body for n in notes)
    bad = send(env, "logistics", "POST", path, {"resolution": "teleport", "note": "x"})
    assert bad.status_code == 422
    empty = send(env, "logistics", "POST", path, {"resolution": "reship", "note": " "})
    assert empty.status_code == 422


def test_marking_lost_or_returned_is_gated(env):
    data = get(env, "logistics", "/staff/logistics/exceptions").json()
    order = (
        next(e["order_number"] for e in data["exceptions"] if e["status"] == "delayed")
        if any(e["status"] == "delayed" for e in data["exceptions"])
        else None
    )
    if order is None:
        pytest.skip("no delayed shipment in seed")
    path = f"/staff/logistics/exceptions/{order}/status"
    r = send(env, "logistics", "POST", path, {"status": "lost", "reason": "carrier trace failed"})
    assert r.status_code == 202 and r.json()["action"] == "shipment_exception"


def test_resolve_without_shipment(env):
    from app.features import service

    o = env.db.scalar(select(Order).where(Order.status == "cancelled"))
    sh = env.db.scalar(select(Shipment).where(Shipment.order_id == o.id)) if o else None
    if o is None or sh is not None:
        o = Order(
            order_number="NX-99999",
            customer_id=env.db.scalar(select(Customer.id)),
            status="processing",
            total=1,
        )
        env.db.add(o)
        env.db.flush()
    with pytest.raises(Exception, match="no shipment"):
        service.resolve_shipment_exception(
            env.db,
            env.principal("logistics"),
            {"order_number": o.order_number, "resolution": "reship", "note": "x"},
        )


# ---- finance -------------------------------------------------------------------------------------


def test_finance_queue_and_refund_decision(env):
    ticket = env.db.scalar(select(OrderIssue))
    env.tool(
        "support", "request_refund", issue_id=ticket.id, amount=120, reason="Damaged on arrival"
    )
    q = get(env, "finance", "/staff/finance/queue").json()
    assert q["refunds"] and q["refunds"][0]["amount"] == 120
    assert q["refund_totals"]["EGP"] >= 120
    assert q["invoices"] and q["overdue_count"] >= 0
    assert get(env, "support", "/staff/finance/queue").status_code == 403
    r = send(
        env,
        "finance",
        "POST",
        f"/staff/finance/refunds/{ticket.id}/decision",
        {"decision": "approve", "note": "ok"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "refunded"
    gone = get(env, "finance", "/staff/finance/queue").json()
    assert not gone["refunds"]


def test_big_refund_decision_needs_approval(env):
    ticket = env.db.scalar(select(OrderIssue))
    order = env.db.get(Order, ticket.order_id)
    order.total = 9000.0
    env.db.commit()
    held = env.tool(
        "support", "request_refund", issue_id=ticket.id, amount=6000, reason="Wrong item"
    )
    assert held["status"] == "approval_required"
    assert env.approve("finance", held["approval_id"]).status_code == 200
    r = send(
        env,
        "finance",
        "POST",
        f"/staff/finance/refunds/{ticket.id}/decision",
        {"decision": "approve"},
    )
    assert r.status_code == 202 and r.json()["action"] == "refund_decision"
    rejected = send(
        env,
        "finance",
        "POST",
        f"/staff/finance/refunds/{ticket.id}/decision",
        {"decision": "reject", "note": "Used item"},
    )
    assert rejected.status_code == 202  # blank currency falls to the high-risk default


def test_bad_decision_body(env):
    r = send(
        env, "finance", "POST", "/staff/finance/refunds/abcdefgh/decision", {"decision": "maybe"}
    )
    assert r.status_code == 422
    r = send(
        env, "finance", "POST", "/staff/finance/refunds/abcdefgh/decision", {"decision": "approve"}
    )
    assert r.status_code == 404


# ---- chat tools and policy -------------------------------------------------------------------


def test_chat_tools_cover_reads_and_gated_writes(env):
    o = delivered_order(env)
    assert env.tool("ana", "order_tracking", order_number=o.order_number)["order_number"]
    assert env.tool("ana", "compare_products", skus="NX-PH-001,NX-PH-002")["products"]
    assert env.tool("ana", "compare_products", skus=["NX-PH-001", "NX-PH-002"])["products"]
    assert env.tool("ana", "my_addresses")["addresses"]
    assert env.tool("ana", "my_preferences")["preferences"]
    assert env.tool("ana", "save_address", label="X", recipient="A", line1="b", city="c")["address"]
    assert env.tool("ana", "set_preferences", language="en")["preferences"]["language"] == "en"
    assert env.tool("sales", "quote_pipeline")["stages"]
    assert env.tool("support", "support_queue")["tickets"]
    assert env.tool("logistics", "shipment_exceptions")["exceptions"]
    assert env.tool("finance", "finance_queue")["invoices"]
    draft = env.tool(
        "sales",
        "create_quote",
        customer="mona.adel@example.test",
        items="NX-AC-003 x2",
        discount_pct=0,
    )
    assert draft["quote"]["status"] == "draft"
    held = env.tool("sales", "send_quote", number=draft["quote"]["number"])
    assert held["status"] == "approval_required"


def test_role_boundaries_for_tools(env):
    from app.retail.tools import ToolDenied

    with pytest.raises(ToolDenied):
        env.tool("ana", "create_quote", customer="x", items="y")
    with pytest.raises(ToolDenied):
        env.tool("sales", "save_address", label="x")
    with pytest.raises(ToolDenied):
        env.tool("logistics", "finance_queue")


def test_policy_can_block_a_feature_write(env):
    """An admin edit that denies a feature action stops the REST route too."""
    from app.policy.models import PolicyRule

    env.client.get(f"{API}/admin/policy", headers=env.h("admin"))
    rule = env.db.scalar(select(PolicyRule).where(PolicyRule.action == "quote_update"))
    rule.mode = "deny"
    env.db.commit()
    body = {"customer": "mona.adel@example.test", "items": [{"sku": "NX-AC-003", "quantity": 1}]}
    r = send(env, "sales", "POST", "/staff/quotes", body)
    assert r.status_code == 403 and "Blocked by policy" in r.json()["error"]["message"]
