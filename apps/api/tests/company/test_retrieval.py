"""Audience-scoped retrieval over the seeded company documents.

These run with hash embeddings (the test default), so queries use the document's own words.
"""

import pytest

from .conftest import READERS, USERS, manifest

ENTRIES = manifest()
BY_TITLE = {e["title"]: e for e in ENTRIES}
STAFF_ONLY_TITLES = {e["title"] for e in ENTRIES if e["scope"] != "customer_kb"}

CUSTOMER_QUESTIONS = [
    ("What is the return window for an opened laptop and the restocking fee?", "Returns And Refunds"),
    ("How much is delivery to Alexandria and how many business days does it take?", "Shipping And Delivery"),
    ("How many months of warranty does the refrigerator compressor have?", "Warranty Policy"),
    ("Which payment methods do you accept and is cash on delivery available?", "Purchase And Payment Policy"),
    ("How do I exchange an item for a different model and pay the price difference?", "Exchange Policy"),
    ("Nexus Club loyalty points tiers premium members benefits", "Loyalty And Discounts"),
    ("What personal data do you collect and how long is it kept?", "Privacy And Data Protection"),
    ("NX-LT-001 AeroBook 14 Laptop price EGP 28,999 warranty", "Product Catalogue And Pricing"),
]  # fmt: skip


@pytest.mark.parametrize(("question", "title"), CUSTOMER_QUESTIONS)
def test_customer_gets_policy_answers(kb, question, title):
    assert title in kb.titles("customer", question, limit=20)


def test_customer_arabic_policy_question(kb):
    assert "Policies Arabic" in kb.titles("customer", "الإرجاع الضمان الشحن")


@pytest.mark.parametrize(
    "question",
    [
        "employee handbook working hours annual leave sick leave Eid bonus",
        "finance approval matrix discount authority refund limits finance manager",
        "security and data handling policy data classes restricted confidential",
        "incident response SEV1 containment audit log retention vendor contracts",
        "code of conduct gifts conflicts of interest",
        "month-end close procedures VAT summary reconcile",
    ],
)
def test_customer_cannot_retrieve_staff_documents(kb, question):
    titles = set(kb.titles("customer", question, limit=20))
    assert not titles & STAFF_ONLY_TITLES


def test_sales_cannot_read_finance_or_admin_documents(kb):
    q = "finance approval matrix refund approval limits month-end close admin incident response"
    titles = set(kb.titles("sales", q, limit=20))
    for title in titles:
        assert BY_TITLE[title]["scope"] in {"company_kb", "dept_sales"}
    assert "Finance Approval Matrix And Discount Authority" not in titles
    assert "Access Control And Role Policy" not in titles


def test_support_cannot_read_admin_only_documents(kb):
    q = "access control role policy incident response audit retention vendor contracts SwiftShip"
    titles = set(kb.titles("support", q, limit=20))
    assert titles
    assert not any(BY_TITLE[t]["scope"] == "admin_kb" for t in titles)


def test_admin_can_read_admin_only_documents(kb):
    assert "Incident Response" in kb.titles("admin", "incident response SEV1 containment notify")
    assert "Access Control And Role Policy" in kb.titles(
        "admin", "access control role policy least privilege break-glass", limit=20
    )
    assert "Audit And Retention" not in kb.titles("customer", "audit log retention")


def test_department_staff_read_their_own_documents(kb):
    assert "Finance Approval Matrix And Discount Authority" in kb.titles(
        "finance",
        "finance approval matrix discount authority refund limits 500 EGP assistant confirmation",
    )
    assert "Support SLAs And Templates" in kb.titles(
        "support", "support SLA first response resolution P1 templates"
    )
    assert "Logistics SOPs" in kb.titles(
        "logistics", "logistics standard operating procedures dispatch zones carriers"
    )
    assert "Quote And Discount Guide" in kb.titles(
        "sales", "quote rules discount caps segment draft quote"
    )
    assert "Employee Handbook" in kb.titles(
        "sales", "employee handbook working time expenses equipment"
    )


def test_each_audience_only_returns_allowed_scopes(kb):
    queries = [e["title"] for e in ENTRIES]
    for role in USERS:
        for query in queries:
            for title in kb.titles(role, query, limit=10):
                assert role in READERS[BY_TITLE[title]["scope"]], (role, query, title)


def _own_words(entry: dict) -> str:
    """The title plus the opening words of the document body (what a user would quote)."""
    from app.retail.seed import KNOWLEDGE_DIR

    body = (KNOWLEDGE_DIR / entry["source"]).read_text(encoding="utf-8").splitlines()[1:]
    words = [w for line in body for w in line.replace("|", " ").split() if w[0].isalnum()]
    return entry["title"] + " " + " ".join(words[:25])


def test_every_document_is_retrievable_by_its_audience(kb):
    missed = []
    for entry in ENTRIES:
        role = "sales" if entry["scope"] == "company_kb" else sorted(READERS[entry["scope"]])[0]
        if entry["title"] not in kb.titles(role, _own_words(entry), limit=20):
            missed.append((role, entry["title"]))
    assert not missed


def test_private_uploads_stay_isolated(kb):
    up = kb.client.post(
        "/api/v1/knowledge/upload",
        headers=kb.headers("customer"),
        files={
            "file": (
                "note.txt",
                b"Receipt zebra-quartz-91 warranty claim for my laptop",
                "text/plain",
            )
        },
    )
    assert up.status_code == 201
    assert kb.search("customer", "zebra-quartz-91 receipt warranty claim")["supported"]
    for role in ("sales", "finance", "support", "logistics", "admin"):
        assert "note.txt" not in kb.titles(role, "zebra-quartz-91 receipt warranty claim", limit=20)
