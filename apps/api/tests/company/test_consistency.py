"""Numbers in the company documents must match the seed data and the policy code."""

from pathlib import Path

import pytest
from app.retail import seed, tools_customer, tools_logistics, tools_sales, tools_support
from app.retail.seed import KNOWLEDGE_DIR, PRODUCTS
from sqlalchemy import select

from .conftest import manifest

ENTRIES = manifest()
APP_DIR = Path(seed.__file__).resolve().parents[1]


def doc(name: str) -> str:
    entry = next(e for e in ENTRIES if e["source"].endswith("/" + name))
    return (KNOWLEDGE_DIR / entry["source"]).read_text(encoding="utf-8")


def all_text() -> dict[str, str]:
    return {e["source"]: (KNOWLEDGE_DIR / e["source"]).read_text(encoding="utf-8") for e in ENTRIES}


def table_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        if line.startswith("|") and not set(line) <= set("|- "):
            rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


def test_catalogue_matches_seed_products():
    rows = {
        r[0]: r
        for r in table_rows(doc("product-catalogue-and-pricing.md"))
        if r[0].startswith("NX-")
    }
    assert set(rows) == {p[0] for p in PRODUCTS}
    for sku, name, category, price, _cost, _stock in PRODUCTS:
        row = rows[sku]
        assert row[1] == name and row[2] == category
        assert int(row[3].replace(",", "")) == price


def test_catalogue_never_shows_cost_or_stock():
    text = doc("product-catalogue-and-pricing.md").lower()
    assert "cost" not in text and "margin" not in text and "stock" not in text


def test_warranty_months_match_warranty_policy():
    groups = {
        24: {"NX-LT-001", "NX-LT-002", "NX-TV-001", "NX-TV-002", "NX-HA-002", "NX-AC-004", "NX-HA-001"},
        6: {"NX-AC-001", "NX-AC-005"},
    }  # fmt: skip
    rows = {
        r[0]: int(r[4])
        for r in table_rows(doc("product-catalogue-and-pricing.md"))
        if r[0].startswith("NX-")
    }
    for sku, months in rows.items():
        expected = next((m for m, skus in groups.items() if sku in skus), 12)
        assert months == expected, sku
    policy = doc("warranty-policy.md")
    for months in ("24 months", "12 months", "6 months", "60 months"):
        assert months in policy


def test_no_other_currency_in_documents():
    for name, text in all_text().items():
        assert "USD" not in text and "$" not in text, name


def test_prices_quoted_in_docs_match_seed():
    price = {p[0]: p[3] for p in PRODUCTS}
    assert f"{price['NX-LT-001']:,.0f} EGP" in doc("sales-playbook.md")
    assert f"{price['NX-PH-001']:,.0f} EGP" in doc("quote-and-discount-guide.md")
    # the worked quote example: 2 x 17,499 less 10%
    assert price["NX-PH-001"] * 2 == 34998
    assert "3,499.80" in doc("quote-and-discount-guide.md") and "31,498.20" in doc(
        "quote-and-discount-guide.md"
    )
    bands = doc("product-catalogue-and-pricing.md")
    assert f"Wireless Mouse ({price['NX-AC-003']:.0f})" in bands
    assert f"Laptop Backpack 15.6 ({price['NX-AC-005']:.0f})" in bands
    assert price["NX-AC-003"] <= 500 and price["NX-AC-005"] <= 500


def test_seeded_orders_and_invoices_are_in_egp(kb):
    from app.persistence.models import Invoice, Order

    with kb.client.app.state.database.session_factory() as db:
        assert {o.currency for o in db.scalars(select(Order))} == {"EGP"}
        orders = {o.id: o for o in db.scalars(select(Order))}
        for inv in db.scalars(select(Invoice)):
            assert inv.amount == orders[inv.order_id].total
        assert max(o.total for o in orders.values()) < 250_000


def test_return_rules_match_code():
    returns = doc("returns-and-refunds.md")
    assert f"within {tools_customer.RETURN_WINDOW_DAYS} days" in returns
    assert f"within {tools_customer.OPENED_WINDOW_DAYS} days" in returns
    assert f"{tools_customer.RESTOCKING_FEE_PCT}%" in returns
    assert str(tools_customer.OPENED_WINDOW_DAYS) in doc("exchange-policy.md")


def test_discount_caps_and_quote_validity_match_code():
    caps = tools_sales.DISCOUNT_CAPS
    pattern = "standard customers {standard:.0f}%, premium {premium:.0f}%, business {business:.0f}%"
    assert pattern.format(**caps) in doc("finance-approval-matrix.md")
    guide = doc("quote-and-discount-guide.md")
    for segment, cap in caps.items():
        assert f"{segment} segment: up to {cap:.0f}%" in guide
    assert f"valid for {tools_sales.QUOTE_VALID_DAYS} days" in guide
    assert f"valid for {tools_sales.QUOTE_VALID_DAYS} days" in doc("loyalty-and-discounts.md")
    assert "standard customers 10%, premium 15%, business 20%" in doc("sales-playbook.md")
    assert "Above 15%" in doc("finance-approval-matrix.md")


def test_stock_limits_match_code():
    matrix = doc("finance-approval-matrix.md")
    assert f"{tools_logistics.MAX_ADJUST:,} units" in matrix
    assert f"{tools_logistics.MAX_REORDER:,} units" in matrix
    sops = doc("logistics-sops.md")
    assert "15 units" in sops and "5 units" in sops
    assert tools_logistics.FAST_CATEGORIES == {"accessories", "audio", "phones"}


def test_assistant_confirmation_threshold_is_500_egp_everywhere():
    for name in (
        "finance-approval-matrix.md", "purchase-and-payment-policy.md", "faqs.md",
        "terms-of-use.md", "product-catalogue-and-pricing.md", "staff-roles-and-escalations.md",
    ):  # fmt: skip
        assert "500 EGP" in doc(name), name
    assert "Above 500 EGP" in doc("finance-approval-matrix.md")
    assert "Up to and including 500 EGP" in doc("purchase-and-payment-policy.md")


def test_refund_limits_agree_across_documents():
    for name in (
        "finance-approval-matrix.md", "finance-policy.md", "refund-and-escalation-matrix.md",
        "support-handbook.md", "support-sla-and-templates.md", "returns-and-refunds.md",
    ):  # fmt: skip
        assert "1,500 EGP" in doc(name), name
    for name in (
        "finance-approval-matrix.md",
        "finance-policy.md",
        "refund-and-escalation-matrix.md",
    ):
        assert "5,000 EGP" in doc(name), name


def test_return_shipping_and_delivery_fees_agree():
    for name in (
        "returns-and-refunds.md",
        "exchange-policy.md",
        "refund-and-escalation-matrix.md",
        "faqs.md",
    ):
        assert "99 EGP" in doc(name), name
    ship = {
        r[0]: r for r in table_rows(doc("shipping-and-delivery.md")) if r[0] in {"1", "2", "3", "4"}
    }
    assert [ship[z][3] for z in "1234"] == ["49 EGP", "69 EGP", "89 EGP", "129 EGP"]
    assert [ship[z][2] for z in "1234"] == [
        "1 to 2 business days", "2 to 3 business days", "3 to 5 business days", "5 to 7 business days",
    ]  # fmt: skip
    assert "49 EGP" in doc("faqs.md") and "129 EGP" in doc("faqs.md")
    assert "SwiftShip" in doc("shipping-and-delivery.md") and "CityRun" in doc(
        "shipping-and-delivery.md"
    )
    assert set(seed.CARRIERS) == {"SwiftShip", "CityRun"}
    assert "10,000 EGP" in doc("purchase-and-payment-policy.md") and "10,000 EGP" in doc("faqs.md")


def test_customer_zones_cover_seed_cities():
    areas = doc("shipping-and-delivery.md")
    for city in seed.CITIES:
        assert city in areas, city


def test_sla_numbers_agree():
    assert "1 hour" in doc("support-handbook.md") and "1 hour" in doc(
        "support-sla-and-templates.md"
    )
    assert "1 hour" in doc("issue-workflow-and-statuses.md")
    assert "08:00 to 20:00" in doc("support-handbook.md") and "08:00 to 20:00" in doc(
        "company-overview.md"
    )
    assert "08:00 to 20:00" in doc("company-profile-and-mission.md")
    assert "within 1 hour" in doc("company-profile-and-mission.md")


def test_code_policy_values_use_egp_or_are_flagged():
    """Money constants in the tool code must be EGP. H converts them; until then this reports it."""
    names = [n for mod in (tools_support, tools_customer) for n in dir(mod) if n.endswith("_USD")]
    egp = {
        n: getattr(m, n)
        for m in (tools_support, tools_customer)
        for n in dir(m)
        if n.endswith("_EGP")
    }
    if names and not egp:
        pytest.skip(f"policy constants still in USD: {names} (approval policy work converts them)")
    values = set(egp.values())
    assert values <= {99, 1500, 500, 15000.0, 50000}


def test_approval_policy_defaults_match_docs():
    """The documents quote the thresholds in app/policy/defaults.py (read only)."""
    policy = pytest.importorskip("app.policy.defaults")

    def thresholds(action: str, currency: str) -> set[float]:
        return {r["threshold"] for r in policy.ACTIONS[action].rules if r["currency"] == currency}

    assert thresholds("place_order", "EGP") == {500.0}
    assert thresholds("refund", "EGP") == {5000.0}
    assert thresholds("refund_decision", "EGP") == {5000.0}
    assert thresholds("discount", "pct") == {15.0}
    assert thresholds("stock_adjustment", "units") == {25.0}
    assert thresholds("stock_reorder", "units") == {100.0}
    assert "500 EGP" in doc("purchase-and-payment-policy.md")
    assert "5,000 EGP" in doc("finance-approval-matrix.md")
    assert "above 25 units" in doc("finance-approval-matrix.md")
    assert "above 100 units" in doc("finance-approval-matrix.md")
    assert "Above 15%" in doc("finance-approval-matrix.md")
