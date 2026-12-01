"""Idempotent demo data for Nexus Retail: users, customers, catalogue, orders, invoices, knowledge."""

import os
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.passwords import hash_password
from app.persistence.models import (
    Customer,
    Document,
    Invoice,
    Order,
    OrderIssue,
    OrderItem,
    Product,
    Shipment,
    User,
)
from app.rag.extract import extract_text
from app.rag.service import DocumentService, workspace_for_scope

ORG = "nexus-retail"
_EXTRACT_CACHE: dict[tuple[str, int, int], str] = {}


def _cached_extract(filename: str, data: bytes) -> str:
    """PDF text extraction is slow; seeding repeats it, so keep results per process."""
    key = (filename, len(data), hash(data))
    if key not in _EXTRACT_CACHE:
        _EXTRACT_CACHE[key] = extract_text(filename, data)
    return _EXTRACT_CACHE[key]


BASE_CURRENCY = "EGP"  # Nexus Retail base currency; amounts are stored in EGP, never converted.
KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "seed_data" / "knowledge"
# Manifest audience name -> stored document scope (see seed_data/knowledge/manifest.yaml).
KNOWLEDGE_SCOPES = {
    "customer_kb": "customer_kb",
    "company_kb": "company_kb",
    "dept_sales": "dept:sales",
    "dept_finance": "dept:finance",
    "dept_support": "dept:support",
    "dept_logistics": "dept:logistics",
    "admin_kb": "admin_kb",
}
STAFF_ACCOUNTS = [
    ("admin@nexusretail.test", "Nadia Admin", "admin"),
    ("sales@nexusretail.test", "Samir Sales", "sales"),
    ("finance@nexusretail.test", "Farida Finance", "finance"),
    ("support@nexusretail.test", "Salma Support", "support"),
    ("logistics@nexusretail.test", "Laila Logistics", "logistics"),
    ("admin2@nexusretail.test", "Amal Admin", "admin"),
]
CUSTOMER_ACCOUNTS = [
    ("ana.customer@example.test", "Ana Mostafa"),
    ("omar.customer@example.test", "Omar Khaled"),
]
PRODUCTS = [
    ("NX-LT-001", "AeroBook 14 Laptop", "Laptops", 28999.0, 22900.0, 34),
    ("NX-LT-002", "AeroBook Pro 16 Laptop", "Laptops", 54999.0, 44200.0, 12),
    ("NX-PH-001", "Orbit S5 Smartphone", "Phones", 17499.0, 13600.0, 58),
    ("NX-PH-002", "Orbit S5 Max Smartphone", "Phones", 26999.0, 21300.0, 21),
    ("NX-TV-001", "ClearView 55 inch 4K TV", "TVs", 16999.0, 13400.0, 17),
    ("NX-TV-002", "ClearView 65 inch OLED TV", "TVs", 49999.0, 40100.0, 6),
    ("NX-AU-001", "SoundPod Wireless Earbuds", "Audio", 1499.0, 880.0, 140),
    ("NX-AU-002", "SoundBar 2.1 Home Theatre", "Audio", 5499.0, 3900.0, 25),
    ("NX-HA-001", "FrostCool 320L Refrigerator", "Home Appliances", 24999.0, 19700.0, 9),
    ("NX-HA-002", "SpinWash 8kg Washing Machine", "Home Appliances", 17999.0, 14200.0, 14),
    ("NX-HA-003", "AirFry Digital Air Fryer", "Home Appliances", 2499.0, 1500.0, 72),
    ("NX-HA-004", "VacuMax Cordless Vacuum", "Home Appliances", 6999.0, 4800.0, 4),
    ("NX-OF-001", "ErgoChair Office Chair", "Office", 5999.0, 4100.0, 30),
    ("NX-OF-002", "LiftDesk Standing Desk", "Office", 11999.0, 8700.0, 11),
    ("NX-OF-003", "LaserJet Mono Printer", "Office", 5499.0, 3900.0, 19),
    ("NX-AC-001", "USB-C Fast Charger 65W", "Accessories", 699.0, 320.0, 300),
    ("NX-AC-002", "Mechanical Keyboard", "Accessories", 1899.0, 1100.0, 66),
    ("NX-AC-003", "Wireless Mouse", "Accessories", 449.0, 210.0, 210),
    ("NX-AC-004", "27 inch Monitor QHD", "Accessories", 8999.0, 6700.0, 22),
    ("NX-AC-005", "Laptop Backpack 15.6", "Accessories", 399.0, 190.0, 90),
    ("NX-WT-001", "Chrono Smart Watch", "Accessories", 1299.0, 780.0, 85),
]
NAMES = [
    "Ahmed Hassan",
    "Mona Adel",
    "Youssef Ibrahim",
    "Heba Samy",
    "Karim Nabil",
    "Dina Fathy",
    "Tarek Mahmoud",
    "Rania Salah",
    "Mostafa Gamal",
    "Nour Elsayed",
    "Hany Zaki",
    "Yasmin Radwan",
]
CITIES = ["Cairo", "Alexandria", "Giza", "Mansoura", "Tanta", "Luxor"]
CARRIERS = ["SwiftShip", "CityRun"]


def load_manifest() -> list[dict]:
    """Every company document with its title, audience scope, language and version."""
    data = yaml.safe_load((KNOWLEDGE_DIR / "manifest.yaml").read_text(encoding="utf-8"))
    return list(data["documents"])


def _manifest_file(entry: dict) -> tuple[str, bytes]:
    """The Markdown source when it exists, else the PDF.

    PDF text extraction returns Arabic in visual (reversed) order, which breaks retrieval and answers in
    Arabic. The PDF stays the document of record (source_uri); its Markdown source feeds the index.
    """
    md = KNOWLEDGE_DIR / entry["source"]
    path = md if md.is_file() else KNOWLEDGE_DIR / entry["file"]
    return path.name, path.read_bytes()


def _user(db: Session, email: str, name: str, role: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            organization_id=ORG,
            email=email,
            full_name=name,
            role=role,
            password_hash=hash_password(password),
        )
        db.add(user)
        db.flush()
    return user


def seed_demo(db: Session, documents: DocumentService | None = None) -> dict[str, int]:
    password = os.environ.get("SEED_PASSWORD", "Nexus#Demo2026")
    rng = random.Random(42)
    now = datetime.now(UTC)
    for email, name, role in STAFF_ACCOUNTS:
        _user(db, email, name, role, password)
    customers: list[Customer] = []
    for email, name in CUSTOMER_ACCOUNTS:
        user = _user(db, email, name, "customer", password)
        customer = db.scalar(select(Customer).where(Customer.email == email))
        if customer is None:
            customer = Customer(
                email=email,
                full_name=name,
                user_id=user.id,
                city="Cairo",
                phone="+20 100 000 0001",
                segment="premium",
            )
            db.add(customer)
            db.flush()
        customers.append(customer)
    for index, name in enumerate(NAMES):
        email = name.lower().replace(" ", ".") + "@example.test"
        customer = db.scalar(select(Customer).where(Customer.email == email))
        if customer is None:
            customer = Customer(
                email=email,
                full_name=name,
                city=CITIES[index % len(CITIES)],
                phone=f"+20 111 000 {1000 + index}",
                segment=["standard", "premium", "business"][index % 3],
            )
            db.add(customer)
            db.flush()
        customers.append(customer)
    products = []
    for sku, name, category, price, cost, stock in PRODUCTS:
        product = db.scalar(select(Product).where(Product.sku == sku))
        if product is None:
            product = Product(
                sku=sku,
                name=name,
                category=category,
                price=price,
                cost=cost,
                stock=stock,
                description=f"{name} from Nexus Retail.",
            )
            db.add(product)
            db.flush()
        products.append(product)
    if db.scalar(select(Order.id).limit(1)) is None:
        statuses = [
            "processing",
            "shipped",
            "delivered",
            "delivered",
            "delivered",
            "cancelled",
            "shipped",
        ]
        number = 10040
        for customer in customers:
            for _ in range(2 if customer.user_id is None else 3):
                number += 1
                status = rng.choice(statuses)
                placed = now - timedelta(days=rng.randint(1, 60))
                order = Order(
                    order_number=f"NX-{number}",
                    customer_id=customer.id,
                    status=status,
                    placed_at=placed,
                    currency=BASE_CURRENCY,
                )
                db.add(order)
                db.flush()
                total = 0.0
                for product in rng.sample(products, rng.randint(1, 3)):
                    qty = rng.randint(1, 2)
                    db.add(
                        OrderItem(
                            order_id=order.id,
                            product_id=product.id,
                            quantity=qty,
                            unit_price=product.price,
                        )
                    )
                    total += qty * product.price
                order.total = round(total, 2)
                if status in {"shipped", "delivered"}:
                    delivered = status == "delivered"
                    stuck = status == "shipped" and int(number) % 4 == 0
                    db.add(
                        Shipment(
                            order_id=order.id,
                            carrier=rng.choice(CARRIERS),
                            tracking_number=f"TRK{rng.randint(10**8, 10**9 - 1)}",
                            status="delivered"
                            if delivered
                            else "delayed"
                            if stuck
                            else "in_transit",
                            last_event="Delivered to recipient"
                            if delivered
                            else "Held at customs, awaiting clearance"
                            if stuck
                            else "Departed regional hub",
                            eta=placed + timedelta(days=4 if delivered else 6)
                            if delivered
                            else now - timedelta(days=2)
                            if stuck
                            else now + timedelta(days=rng.randint(1, 3)),
                        )
                    )
                if status != "cancelled":
                    paid_in_full = (
                        rng.random() < 0.65 or status == "delivered" and rng.random() < 0.5
                    )
                    db.add(
                        Invoice(
                            invoice_number=f"INV-{number}",
                            order_id=order.id,
                            customer_id=customer.id,
                            amount=order.total,
                            paid=order.total
                            if paid_in_full
                            else round(order.total * rng.choice([0, 0.3]), 2),
                            status="paid" if paid_in_full else "open",
                            due_at=placed + timedelta(days=30),
                        )
                    )
        db.flush()
        late = db.scalar(select(Order).where(Order.status == "shipped"))
        if late is not None:
            db.add(
                OrderIssue(
                    order_id=late.id,
                    customer_id=late.customer_id,
                    category="late",
                    description="Parcel has not moved for three days.",
                )
            )
    from app.features.seed import seed_features

    seed_features(db)
    counts = {"users": len(STAFF_ACCOUNTS) + len(CUSTOMER_ACCOUNTS), "documents": 0}
    if documents is not None:
        admin = db.scalar(select(User).where(User.email == STAFF_ACCOUNTS[0][0]))
        for entry in load_manifest():
            scope = KNOWLEDGE_SCOPES[entry["scope"]]
            exists = db.scalar(
                select(Document.id).where(
                    Document.scope == scope,
                    Document.title == entry["title"],
                    Document.deleted_at.is_(None),
                )
            )
            if exists:
                continue
            filename, data = _manifest_file(entry)
            documents.ingest(
                db,
                organization_id=ORG,
                owner_id=admin.id,
                workspace=workspace_for_scope(scope),
                scope=scope,
                title=entry["title"],
                content=_cached_extract(filename, data),
                source_type="seed",
                source_uri=f"seed_data/knowledge/{entry['file']}",
                metadata_value={
                    "language": entry["language"],
                    "version": str(entry["version"]),
                    "filename": filename,
                },
            )
            counts["documents"] += 1
    db.commit()
    return counts
