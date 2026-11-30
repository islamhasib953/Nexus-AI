"""Idempotent demo data for the feature pages: addresses, quotes, triage, exceptions."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.models import (
    CustomerPreference,
    Quote,
    SavedAddress,
    ShipmentExceptionLog,
    TicketMeta,
)
from app.persistence.models import Customer, Order, OrderIssue, Product, Shipment, User

ADDRESSES = {
    "ana.customer@example.test": [
        ("Home", "Ana Mostafa", "14 Road 9, Maadi", "Apt 5", "Cairo", "Cairo", "11431", True),
        (
            "Office",
            "Ana Mostafa",
            "Smart Village, Building B12",
            "",
            "Giza",
            "Giza",
            "12577",
            False,
        ),
    ],
    "omar.customer@example.test": [
        (
            "Home",
            "Omar Khaled",
            "22 Mostafa Kamel St, Smouha",
            "",
            "Alexandria",
            "Alexandria",
            "21615",
            True,
        ),
    ],
}
QUOTES = [
    # customer email, items, discount, status, days ago, notes
    (
        "mona.adel@example.test",
        [("NX-LT-001", 5), ("NX-AC-003", 5)],
        8,
        "sent",
        3,
        "Office refresh, delivery to Alexandria.",
    ),
    ("karim.nabil@example.test", [("NX-TV-001", 2)], 5, "accepted", 12, "Showroom order."),
    (
        "heba.samy@example.test",
        [("NX-OF-002", 4), ("NX-OF-001", 4)],
        10,
        "sent",
        20,
        "Co-working space fit-out.",
    ),
    ("tarek.mahmoud@example.test", [("NX-PH-001", 3)], 0, "draft", 1, ""),
    (
        "dina.fathy@example.test",
        [("NX-HA-003", 1), ("NX-AU-001", 2)],
        0,
        "declined",
        9,
        "Found a lower price elsewhere.",
    ),
    (
        "youssef.ibrahim@example.test",
        [("NX-AC-004", 6), ("NX-AC-002", 6)],
        7,
        "draft",
        0,
        "Trading desk monitors.",
    ),
]


def seed_features(db: Session) -> None:
    if db.scalar(select(Quote.id).limit(1)) is not None:
        return
    now = datetime.now(UTC)
    for email, rows in ADDRESSES.items():
        customer = db.scalar(select(Customer).where(Customer.email == email))
        if customer is None:
            continue
        for label, name, line1, line2, city, gov, postal, default in rows:
            db.add(
                SavedAddress(
                    customer_id=customer.id,
                    label=label,
                    recipient=name,
                    line1=line1,
                    line2=line2,
                    city=city,
                    governorate=gov,
                    postal_code=postal,
                    phone=customer.phone,
                    is_default=default,
                )
            )
        db.add(
            CustomerPreference(
                customer_id=customer.id,
                language="ar" if "omar" in email else "en",
                contact_channel="whatsapp" if "omar" in email else "email",
                delivery_window="evening" if "omar" in email else "morning",
                notify_orders=True,
                marketing="ana" in email,
            )
        )
    seller = db.scalar(select(User).where(User.email == "sales@nexusretail.test"))
    for n, (email, items, discount, status, days, notes) in enumerate(QUOTES, 1):
        customer = db.scalar(select(Customer).where(Customer.email == email))
        if customer is None or seller is None:
            continue
        lines = []
        for sku, qty in items:
            p = db.scalar(select(Product).where(Product.sku == sku))
            lines.append(
                {
                    "sku": sku,
                    "name": p.name,
                    "quantity": qty,
                    "unit_price": p.price,
                    "line_total": round(p.price * qty, 2),
                    "in_stock": p.stock >= qty,
                }
            )
        subtotal = round(sum(line["line_total"] for line in lines), 2)
        created = now - timedelta(days=days)
        sent = None if status == "draft" else created + timedelta(hours=2)
        db.add(
            Quote(
                number=f"Q-{now.year}-{n:04d}",
                customer_id=customer.id,
                created_by=seller.id,
                status=status,
                lines_json=json.dumps(lines),
                subtotal=subtotal,
                discount_pct=discount,
                total=round(subtotal * (1 - discount / 100), 2),
                notes=notes,
                created_at=created,
                sent_at=sent,
                valid_until=sent + timedelta(days=14) if sent else None,
            )
        )
    # tickets: backdate a few and triage them so the SLA board shows every state
    support = db.scalar(select(User).where(User.email == "support@nexusretail.test"))
    issues = db.scalars(select(OrderIssue).order_by(OrderIssue.created_at)).all()
    ages = [(30, "P2"), (3, "P3"), (0.2, "P1"), (50, "P4")]
    for issue, (hours, pr) in zip(issues, ages, strict=False):
        issue.created_at = now - timedelta(hours=hours)
        db.add(TicketMeta(issue_id=issue.id, priority=pr, first_response_at=None))
    if issues and support is not None:
        db.get(TicketMeta, issues[0].id).assignee_id = support.id
    # shipment exceptions: one lost, one held at customs two days overdue (seeded by seed_demo)
    shipments = db.scalars(select(Shipment).where(Shipment.status == "in_transit")).all()
    if shipments:
        lost = shipments[0]
        lost.status, lost.last_event = "lost", "No scan for 6 days, carrier trace opened"
        lost.eta = now - timedelta(days=6)
        order = db.get(Order, lost.order_id)
        order.status = "shipped"
    stuck = db.scalars(select(Shipment).where(Shipment.status == "delayed")).first()
    logi = db.scalar(select(User).where(User.email == "logistics@nexusretail.test"))
    if stuck is not None and logi is not None:
        db.add(
            ShipmentExceptionLog(
                shipment_id=stuck.id,
                resolution="claim_carrier",
                note="Customs paperwork resubmitted.",
                actor_id=logi.id,
            )
        )
    db.flush()
