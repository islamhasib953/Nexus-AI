"""Every manifest document exists as Markdown and as a real, text-extractable PDF."""

import pytest
from app.rag.extract import extract_text
from app.retail.seed import KNOWLEDGE_DIR, KNOWLEDGE_SCOPES

from .conftest import READERS, manifest

ENTRIES = manifest()
ARABIC_RANGE = range(0x0600, 0x0700)


def test_manifest_shape_and_unique_titles():
    assert len(ENTRIES) >= 40
    assert len({e["title"] for e in ENTRIES}) == len(ENTRIES)
    assert len({e["file"] for e in ENTRIES}) == len(ENTRIES)
    for entry in ENTRIES:
        assert set(entry) >= {"file", "source", "title", "scope", "language", "version"}
        assert entry["scope"] in KNOWLEDGE_SCOPES and entry["scope"] in READERS
        assert entry["language"] in {"en", "ar", "en+ar"}
        assert entry["file"].endswith(".pdf") and entry["source"].endswith(".md")


def test_every_audience_has_documents():
    assert {e["scope"] for e in ENTRIES} == set(KNOWLEDGE_SCOPES)


def test_required_topics_are_covered():
    sources = {e["source"].rsplit("/", 1)[-1] for e in ENTRIES}
    required = {
        "company-profile-and-mission.md", "org-chart-and-departments.md",
        "product-catalogue-and-pricing.md", "purchase-and-payment-policy.md",
        "exchange-policy.md", "returns-and-refunds.md", "shipping-and-delivery.md",
        "warranty-policy.md", "privacy-and-data-protection.md", "terms-of-use.md", "faqs.md",
        "loyalty-and-discounts.md", "employee-handbook.md", "code-of-conduct.md",
        "hr-leave-attendance-benefits.md", "security-and-data-handling-policy.md",
        "support-sla-and-templates.md", "logistics-sops.md", "finance-approval-matrix.md",
        "month-end-procedures.md", "sales-playbook.md", "quote-and-discount-guide.md",
        "access-control-and-role-policy.md", "incident-response.md",
        "audit-and-retention-policy.md", "vendor-list-and-contracts.md",
    }  # fmt: skip
    assert required <= sources


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["source"])
def test_markdown_and_pdf_exist_and_extract(entry):
    md = KNOWLEDGE_DIR / entry["source"]
    pdf = KNOWLEDGE_DIR / entry["file"]
    assert md.is_file() and pdf.is_file()
    assert pdf.read_bytes()[:5] == b"%PDF-"
    text = extract_text(pdf.name, pdf.read_bytes())
    assert len(text.split()) > 80
    first_line = md.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
    # the English heading survives in the extracted text (whitespace may differ)
    assert " ".join(first_line.split()[:2]).lower() in " ".join(text.split()).lower()


@pytest.mark.parametrize(
    "entry", [e for e in ENTRIES if "ar" in e["language"]], ids=lambda e: e["source"]
)
def test_arabic_text_extracts_in_readable_order(entry):
    md = (KNOWLEDGE_DIR / entry["source"]).read_text(encoding="utf-8")
    pdf = KNOWLEDGE_DIR / entry["file"]
    text = extract_text(pdf.name, pdf.read_bytes())
    arabic_words = [w for w in md.split() if len(w) >= 4 and all(ord(c) in ARABIC_RANGE for c in w)]
    assert arabic_words
    found = sum(1 for w in set(arabic_words) if w in text)
    assert found / len(set(arabic_words)) > 0.7


def test_seed_ingests_every_manifest_entry_idempotently(kb):
    assert kb.counts["documents"] == len(ENTRIES)
    from app.retail.seed import seed_demo

    with kb.client.app.state.database.session_factory() as db:
        again = seed_demo(db, kb.client.app.state.documents)
    assert again["documents"] == 0
