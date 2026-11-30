"""Small EN+AR retrieval check over the customer knowledge base.

    uv run python -m app.rag.quality_eval

Compares embeddings (hash vs fastembed), backends (db vs qdrant) and score thresholds.
fastembed needs its model downloaded once (about 220 MB). The query set is small: use it to
catch regressions and compare settings, not as a benchmark.
"""

import tempfile
from pathlib import Path

from app.persistence.database import Database
from app.rag.embeddings import FastEmbedModel, HashEmbeddingModel
from app.rag.service import DocumentService
from app.rag.vector_store import QdrantVectorStore

KB = Path(__file__).resolve().parents[2] / "seed_data" / "knowledge" / "customer_kb"

# (query, expected document title or None when the KB has no answer)
QUERIES: list[tuple[str, str | None]] = [
    ("How many days do I have to return a product?", "Returns And Refunds"),
    ("Can I get a refund for a defective item?", "Returns And Refunds"),
    ("How long does standard shipping take?", "Shipping And Delivery"),
    ("Do you deliver outside Egypt?", "Shipping And Delivery"),
    ("What does the order status 'processing' mean?", "Order Lifecycle And Statuses"),
    ("What is the warranty period for electronics?", "Warranty And Payments"),
    ("Which payment methods do you accept?", "Warranty And Payments"),
    ("How do I clean and take care of the product?", "Product Guide And Care"),
    ("What can the assistant help me with?", "How To Use The Assistant"),
    ("كم يوم عندي لإرجاع المنتج؟", "Policies Arabic"),
    ("هل يمكنني استرداد المبلغ لمنتج تالف؟", "Policies Arabic"),
    ("كم تستغرق مدة الشحن؟", "Policies Arabic"),
    ("ما هي مدة الضمان؟", "Policies Arabic"),
    ("ما هي طرق الدفع المتاحة؟", "Policies Arabic"),
    ("ازاي أرجع طلب؟", "Policies Arabic"),
    ("What is the capital of Australia?", None),
    ("وصفة كيكة الشوكولاتة", None),
    ("Who won the football world cup in 2010?", None),
]


def evaluate(embedder, backend: str, min_score: float) -> dict[str, float]:
    with tempfile.TemporaryDirectory() as tmp:
        database = Database(f"sqlite:///{tmp}/eval.db")
        database.create_schema()
        service = DocumentService(QdrantVectorStore("", "eval"), embedder, backend=backend)
        with database.session_factory.begin() as db:
            for path in sorted(KB.glob("*.md")):
                service.ingest(
                    db,
                    organization_id="o",
                    owner_id="admin",
                    workspace="customer",
                    title=path.stem.replace("-", " ").title(),
                    content=path.read_text(encoding="utf-8"),
                    scope="customer_kb",
                )
            hit1 = hit3 = rr = answered = refused = 0.0
            n_answerable = sum(1 for _, t in QUERIES if t)
            for query, expected in QUERIES:
                result = service.search(
                    db,
                    organization_id="o",
                    user_id="u",
                    role="customer",
                    query=query,
                    min_score=min_score,
                    limit=5,
                )
                titles = []
                for item in result.evidence:
                    if item.title not in titles:
                        titles.append(item.title)
                if expected is None:
                    refused += 0 if titles else 1
                    continue
                if titles[:1] == [expected]:
                    hit1 += 1
                if expected in titles[:3]:
                    hit3 += 1
                if expected in titles:
                    rr += 1 / (titles.index(expected) + 1)
                answered += 1 if titles else 0
        n_off = len(QUERIES) - n_answerable
        return {
            "hit@1": hit1 / n_answerable,
            "hit@3": hit3 / n_answerable,
            "mrr": rr / n_answerable,
            "answered": answered / n_answerable,
            "offtopic_refused": refused / n_off,
        }


def main() -> None:
    runs = [
        ("hash  / db     / 0.12 (old test+dev default)", HashEmbeddingModel(128), "db", 0.12),
        ("fastembed / db     / 0.30 (old default)", FastEmbedModel(), "db", 0.30),
        ("fastembed / qdrant / 0.25 (new default)", FastEmbedModel(), "qdrant", 0.25),
        ("fastembed / qdrant / 0.20", FastEmbedModel(), "qdrant", 0.20),
        ("fastembed / qdrant / 0.40", FastEmbedModel(), "qdrant", 0.40),
        ("hash  / qdrant / 0.12", HashEmbeddingModel(128), "qdrant", 0.12),
    ]
    for label, embedder, backend, threshold in runs:
        scores = evaluate(embedder, backend, threshold)
        print(label, {k: round(v, 2) for k, v in scores.items()})


if __name__ == "__main__":
    main()
