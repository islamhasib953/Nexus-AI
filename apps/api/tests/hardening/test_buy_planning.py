"""Buy planning: SKU plus quantity in one sentence, then the gate, in English and Arabic.

The bug this covers: "I want to buy NX-WT-001 quantity 3" was planned as a product search for
the whole phrase, so the customer was told no product matched.
"""

import pytest
from app.memory.tools import plan_buy_call, split_quantity
from tests.hardening.conftest import API, Env

SKU = "NX-WT-001"  # seeded Chrono Smart Watch, 1,299 EGP
UNIT = 1299.0


@pytest.mark.parametrize(
    "text,sku,quantity",
    [
        ("I want to buy NX-WT-001 quantity 3", SKU, 3),
        ("buy NX-WT-001 quantity: 2", SKU, 2),
        ("buy NX-WT-001 qty 4", SKU, 4),
        ("buy NX-WT-001 x3", SKU, 3),
        ("buy NX-WT-001 x 3", SKU, 3),
        ("buy 3 x NX-WT-001", SKU, 3),
        ("buy 3x NX-WT-001", SKU, 3),
        ("buy NX-WT-001 3 pieces", SKU, 3),
        ("اشتري NX-WT-001 كمية ٣", SKU, 3),
        ("اشتري NX-WT-001 x ٢", SKU, 2),
        ("اشتري NX-WT-001 ثلاثة", SKU, 3),
        ("اشتري ٣ × NX-WT-001", SKU, 3),
    ],
)
def test_sku_and_quantity_are_planned_as_one_order(text: str, sku: str, quantity: int):
    planned = plan_buy_call(text)
    assert planned is not None, text
    assert planned["name"] == "place_order"
    assert planned["arguments"]["sku"] == sku
    assert planned["arguments"]["quantity"] == quantity


@pytest.mark.parametrize(
    "text,product,quantity",
    [
        ("buy a watch for 600 EGP", "watch", 1),
        ("buy 2 watches for 600 EGP", "watches", 2),
        ("اشتري ٢ ساعة بـ 600 جنيه", "ساعة", 2),
    ],
)
def test_product_names_still_plan_as_before(text: str, product: str, quantity: int):
    planned = plan_buy_call(text)
    assert planned is not None
    assert planned["arguments"]["product"] == product
    assert planned["arguments"]["quantity"] == quantity
    assert "sku" not in planned["arguments"]


def test_a_quantity_without_a_product_plans_nothing():
    assert plan_buy_call("hello, what is my order status?") is None


def test_split_quantity_keeps_names_that_contain_digits():
    assert split_quantity("iPhone 15 case") == ("iPhone 15 case", None)
    assert split_quantity("watch quantity 2") == ("watch", 2)


def test_the_planned_order_reaches_the_gate_with_the_right_total(env: Env):
    conversation = env.new_conversation("ana")
    reply = env.ask("ana", "I want to buy NX-WT-001 quantity 3")
    total = f"{UNIT * 3:,.2f}"
    assert "approval" in reply.lower()
    assert "3,897.00" in reply or total in reply, reply
    assert SKU in reply or "Chrono Smart Watch" in reply

    pending = env.client.get(f"{API}/approvals", headers=env.h("ana")).json()["items"]
    assert len(pending) == 1
    assert pending[0]["action"] == "place_order"
    assert pending[0]["amount"] == UNIT * 3
    assert pending[0]["currency"] == "EGP"

    # nothing was bought yet, and confirming buys exactly three
    from app.persistence.models import Order

    with env.db() as db:
        before = len(db.query(Order).all())
    approved = env.client.post(f"{API}/approvals/{pending[0]['id']}/approve", headers=env.h("ana"))
    assert approved.status_code == 200, approved.text
    assert approved.json()["result"]["quantity"] == 3
    assert approved.json()["result"]["total"] == UNIT * 3
    with env.db() as db:
        assert len(db.query(Order).all()) == before + 1
    assert conversation


def test_the_arabic_phrase_reaches_the_same_gate(env: Env):
    reply = env.ask("ana", "اشتري NX-WT-001 كمية ٣")
    assert "approval" in reply.lower(), reply
    pending = env.client.get(f"{API}/approvals", headers=env.h("ana")).json()["items"]
    assert pending and pending[0]["amount"] == UNIT * 3
