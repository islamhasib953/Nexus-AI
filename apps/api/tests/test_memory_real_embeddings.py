"""Real multilingual embeddings (FastEmbed). Opt in: RUN_REAL_EMBEDDINGS=1 (downloads ~220 MB once)."""

import os

import pytest
from app.memory import items
from app.persistence.database import Base
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_REAL_EMBEDDINGS") != "1", reason="set RUN_REAL_EMBEDDINGS=1 to run"
)


def test_semantic_and_cross_language_recall_with_real_model(tmp_path):
    from app.rag.embeddings import FastEmbedModel

    emb = FastEmbedModel()
    engine = create_engine(f"sqlite:///{tmp_path / 'r.db'}")
    import app.persistence.models  # noqa: F401

    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as db:
        items.remember(db, "u", "The user likes green tea", emb)
        items.remember(db, "u", "The user's order arrived with a damaged kettle", emb)
        near, _ = items.remember(db, "u", "the user likes green tea.", emb)
        assert near == "deduped"
        hits = items.recall(db, "u", "what drink does the user prefer", emb, k=2)
        assert hits and "green tea" in hits[0].text
        ar = items.recall(db, "u", "ما هو المشروب المفضل للمستخدم", emb, k=2)
        assert ar and "green tea" in ar[0].text
        assert items.recall(db, "u", "the weather in Cairo", emb, k=2) == []
