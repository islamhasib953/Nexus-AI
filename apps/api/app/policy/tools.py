"""place_order: the customer purchase tool that makes "buy a watch for 600 EGP" real.

Currency handling is explicit. A product has a price in its own currency (the `currency` column
when the catalogue has one, otherwise USD, the currency of the seed catalogue). An order is
placed in one currency, EGP or USD. When it differs from the product's currency the price is
converted with the admin-set `egp_per_usd` rate, and the result says so. Thresholds are never
converted: each rule only sees amounts in its own currency.
"""

import re
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.persistence.models import Order, OrderItem, Product
from app.policy import settings_store
from app.retail.tools import CUSTOMER_ROLES, RetailTool, ToolError, _own_customer
from app.security.audit import record_audit

SUPPORTED_CURRENCIES = ("EGP", "USD")
MAX_QUANTITY = 20
CURRENCY_WORDS = {
    "egp": "EGP",
    "le": "EGP",
    "l.e": "EGP",
    "جنيه": "EGP",
    "جنية": "EGP",
    "usd": "USD",
    "$": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "دولار": "USD",
}


def product_currency(product: Product) -> str:
    return (getattr(product, "currency", None) or "USD").upper()


def convert(amount: float, source: str, target: str, egp_per_usd: float) -> float:
    if source == target:
        return amount
    if (source, target) == ("USD", "EGP"):
        return amount * egp_per_usd
    if (source, target) == ("EGP", "USD"):
        return amount / egp_per_usd
    raise ToolError(f"No explicit conversion from {source} to {target}.")


def _number(raw: object, label: str) -> float:
    try:
        value = float(str(raw).replace(",", "").strip())
    except (TypeError, ValueError):
        raise ToolError(f"{label} must be a number.") from None
    if value <= 0:
        raise ToolError(f"{label} must be above zero.")
    return value


def find_product(
    db: Session, args: dict, expected: float | None, currency: str | None, org: str | None = None
):
    sku = str(args.get("sku") or "").strip()
    if sku:
        product = db.scalar(select(Product).where(func.upper(Product.sku) == sku.upper()))
        if product is None:
            raise ToolError("Product not found.")
        return product
    phrase = str(args.get("product") or "").strip().lower()
    words = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"\w+", phrase)]
    if not words:
        raise ToolError("Say which product to buy (a name or SKU).")
    rows = db.scalars(select(Product).order_by(Product.price)).all()
    found = [
        p for p in rows if all(w in f"{p.name} {p.category} {p.description}".lower() for w in words)
    ]
    if not found:
        raise ToolError(f"I couldn't find a product matching '{phrase}'.")
    if len(found) > 1 and expected is not None and currency:
        # the customer named a price: keep products whose price in that currency matches it
        rate = settings_store.egp_per_usd(db, org)
        close = [
            p
            for p in found
            if abs(convert(p.price, product_currency(p), currency, rate) - expected)
            <= max(1.0, expected * 0.02)
        ]
        if len(close) == 1:
            return close[0]
    if len(found) > 1:
        names = "; ".join(f"{p.name} ({p.sku})" for p in found[:5])
        raise ToolError(f"More than one product matches: {names}. Tell me the SKU.")
    return found[0]


def quote_order(db: Session, principal: Principal, args: dict) -> dict:
    """Price an order from the catalogue right now. Used for the gate and again at execution."""
    expected = args.get("expected_total")
    expected_value = _number(expected, "expected_total") if expected not in (None, "") else None
    wanted = str(args.get("currency") or "").strip().lower()
    currency = CURRENCY_WORDS.get(wanted, wanted.upper()) if wanted else None
    if currency and currency not in SUPPORTED_CURRENCIES:
        raise ToolError("Orders can be placed in EGP or USD.")
    product = find_product(db, args, expected_value, currency, principal.organization_id)
    try:
        quantity = int(args.get("quantity") or 1)
    except (TypeError, ValueError):
        raise ToolError("quantity must be a whole number.") from None
    if not 1 <= quantity <= MAX_QUANTITY:
        raise ToolError(f"quantity must be between 1 and {MAX_QUANTITY}.")
    own = product_currency(product)
    currency = currency or (own if own in SUPPORTED_CURRENCIES else "EGP")
    rate = settings_store.egp_per_usd(db, principal.organization_id)
    unit = round(convert(product.price, own, currency, rate), 2)
    return {
        "product": product,
        "sku": product.sku,
        "name": product.name,
        "quantity": quantity,
        "currency": currency,
        "unit_price": unit,
        "total": round(unit * quantity, 2),
        "product_currency": own,
        "converted": own != currency,
        "rate": rate if own != currency else None,
        "expected_total": expected_value,
    }


def _next_order_number(db: Session) -> str:
    last = db.scalar(
        select(Order.order_number)
        .where(Order.order_number.like("NX-%"))
        .order_by(func.length(Order.order_number).desc(), Order.order_number.desc())
        .limit(1)
    )
    digits = re.sub(r"\D", "", last or "")
    return f"NX-{int(digits) + 1 if digits else 10001}"


def place_order(db, principal, args):
    quote = quote_order(db, principal, args)
    product: Product = quote["product"]
    customer = _own_customer(db, principal)
    expected = quote["expected_total"]
    if expected is not None and quote["total"] > expected + 0.005:
        raise ToolError(
            f"The price is now {quote['total']:.2f} {quote['currency']}, above the "
            f"{expected:.2f} {quote['currency']} you expected. Nothing was ordered."
        )
    if product.stock < quote["quantity"]:
        raise ToolError(f"Only {product.stock} of {product.name} in stock. Nothing was ordered.")
    product.stock -= quote["quantity"]
    order = Order(
        order_number=_next_order_number(db),
        customer_id=customer.id,
        status="processing",
        total=quote["total"],
        currency=quote["currency"],
        placed_at=datetime.now(UTC),
        notes=f"Placed through chat by {principal.role}.",
    )
    db.add(order)
    db.flush()
    db.add(
        OrderItem(
            order_id=order.id,
            product_id=product.id,
            quantity=quote["quantity"],
            unit_price=quote["unit_price"],
        )
    )
    record_audit(
        db,
        principal,
        action="order.placed",
        resource_type="order",
        resource_id=order.id,
        outcome="success",
        details={
            "sku": product.sku,
            "quantity": quote["quantity"],
            "total": quote["total"],
            "currency": quote["currency"],
        },
    )
    db.flush()
    result = {
        "status": "placed",
        "order_number": order.order_number,
        "item": quote["name"],
        "sku": product.sku,
        "quantity": quote["quantity"],
        "unit_price": quote["unit_price"],
        "total": quote["total"],
        "currency": quote["currency"],
        "message": (
            f"Order {order.order_number} placed: {quote['quantity']} x {quote['name']}, "
            f"total {quote['total']:.2f} {quote['currency']}."
        ),
    }
    if quote["converted"]:
        result["conversion"] = (
            f"Catalogue price is in {quote['product_currency']}; converted at "
            f"{quote['rate']} EGP per USD."
        )
    return result


POLICY_TOOLS: dict[str, RetailTool] = {
    "place_order": RetailTool(
        "place_order",
        "Buy a product for the signed-in customer. Use whenever the customer says they want to "
        "buy, order or purchase something. Never say an order was placed unless the result "
        "status is 'placed'; an 'approval_required' result means the customer must confirm first.",
        frozenset(CUSTOMER_ROLES),
        {
            "product": "name or words, e.g. 'watch'",
            "sku": "optional exact SKU",
            "quantity": "default 1",
            "currency": "EGP or USD; default is the product's own currency",
            "expected_total": "price the customer said they would pay, in that currency",
        },
        place_order,
        writes=True,
    )
}
