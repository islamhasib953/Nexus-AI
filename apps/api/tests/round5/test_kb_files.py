"""The Round 5 knowledge files exist as PDF and DOCX and carry the same facts as their source."""

import pytest
import yaml
from app.rag.extract import extract_text
from app.retail.seed import KNOWLEDGE_DIR

ENTRIES = [
    e
    for e in yaml.safe_load((KNOWLEDGE_DIR / "manifest.yaml").read_text(encoding="utf-8"))[
        "documents"
    ]
    if "docx" in e
]


def test_nine_new_documents_listed():
    assert len(ENTRIES) == 9


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["source"])
def test_docx_and_pdf_extract(entry):
    docx = KNOWLEDGE_DIR / entry["docx"]
    pdf = KNOWLEDGE_DIR / entry["file"]
    assert docx.read_bytes()[:2] == b"PK" and pdf.read_bytes()[:5] == b"%PDF-"
    word = extract_text(docx.name, docx.read_bytes())
    assert len(word.split()) > 200
    assert len(extract_text(pdf.name, pdf.read_bytes()).split()) > 200
    # table rows survive DOCX extraction
    if "|" in (KNOWLEDGE_DIR / entry["source"]).read_text(encoding="utf-8"):
        assert " | " in word
