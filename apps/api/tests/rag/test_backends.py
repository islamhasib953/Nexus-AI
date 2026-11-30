import json

import pytest
from app.core.config import Settings
from app.main import create_app
from app.rag import reindex
from app.rag.embeddings import HashEmbeddingModel
from app.rag.service import DocumentService
from app.rag.vector_store import QdrantVectorStore, VectorStoreError, build_filter
from fastapi.testclient import TestClient
from tests.rag.conftest import ORG, Env


def test_store_mode_follows_settings(tmp_path) -> None:
    assert QdrantVectorStore.from_settings(Settings()).mode == "local-memory"
    assert QdrantVectorStore.from_settings(Settings(qdrant_path=":memory:")).mode == "local-memory"
    disk = QdrantVectorStore.from_settings(Settings(qdrant_path=str(tmp_path / "q")))
    assert disk.mode == "local-disk"
    assert disk.health()
    server = QdrantVectorStore.from_settings(Settings(qdrant_url="http://127.0.0.1:1"))
    assert server.mode == "server" and not server.health()


def test_local_disk_persists_between_processes(tmp_path) -> None:
    path = str(tmp_path / "q")
    first = QdrantVectorStore("", "c", path=path)
    first.recreate(8)
    from app.rag.vector_store import VectorPoint, build_payload

    payload = build_payload(
        organization_id="o", scope="company_kb", owner_user_id=None, document_id="d",
        chunk_id="c", chunk_index=0, status="ready", version=1, workspace="internal",
    )  # fmt: skip
    first.upsert([VectorPoint("00000000-0000-4000-8000-000000000002", [1.0] * 8, payload)], 8)
    first.client.close()
    again = QdrantVectorStore("", "c", path=path)
    assert again.count() == 1
    again.ensure_collection(8)
    with pytest.raises(VectorStoreError, match="8-dim"):
        again.ensure_collection(16)


def test_upsert_rejects_wrong_vector_size_and_search_on_missing_collection() -> None:
    store = QdrantVectorStore("", "empty")
    assert store.count() == 0
    assert store.search([0.1] * 4, organization_id="o", user_id="u", scopes=["x"], limit=3,
                        min_score=0.0) == []  # fmt: skip
    store.delete_document("nothing")
    from app.rag.vector_store import VectorPoint

    with pytest.raises(VectorStoreError, match="expected 8"):
        store.upsert([VectorPoint("p", [1.0] * 4, {})], 8)
    assert store.upsert([], 8) is None


def test_build_filter_drops_foreign_private_scope() -> None:
    flt = build_filter("org", "alice", ["private:alice", "private:bob", "company_kb"])
    scope_cond = [c for c in flt.must if getattr(c, "key", "") == "scope"][0]
    assert sorted(scope_cond.match.any) == ["company_kb", "private:alice"]


def test_db_backend_only_when_explicit(env: Env) -> None:
    with pytest.raises(ValueError):
        DocumentService(env.store, HashEmbeddingModel(), backend="sqlite")
    assert Settings().rag_backend == "qdrant"
    db_service = DocumentService(env.store, HashEmbeddingModel(), backend="db")
    doc = db_service.ingest(
        env.db, organization_id=ORG, owner_id="alice", workspace="internal", title="t",
        content="zebra quartz seventy receipt", scope="private:alice",
    )  # fmt: skip
    assert env.store.count() == 0  # nothing written to Qdrant in db mode
    hit = db_service.search(
        env.db, organization_id=ORG, user_id="alice", role="customer", query="zebra quartz receipt"
    )
    assert [c.document_id for c in hit.evidence] == [doc.id]
    other = db_service.search(
        env.db, organization_id=ORG, user_id="bob", role="customer", query="zebra quartz receipt"
    )
    assert not other.supported
    assert db_service.reindex_all(env.db)["chunks"] == 0
    assert db_service.delete(env.db, document_id=doc.id, organization_id=ORG, owner_id="alice")


def test_embedding_dimension_check(env: Env) -> None:
    class Broken(HashEmbeddingModel):
        def embed(self, text):
            return [0.1, 0.2, 0.3]

    service = DocumentService(env.store, Broken(128), backend="qdrant")
    with pytest.raises(VectorStoreError, match="3 dimensions"):
        service.ingest(
            env.db, organization_id=ORG, owner_id="a", workspace="internal", title="t",
            content="some text", scope="company_kb",
        )  # fmt: skip


def test_production_requires_qdrant_location() -> None:
    base = dict(
        app_env="production", identity_provider="local", dev_auth_secret="x" * 40,
        dev_auth_enabled=False, embedding_provider="fastembed",
    )  # fmt: skip
    with pytest.raises(ValueError, match="QDRANT_URL"):
        Settings(**base)
    assert Settings(**base, qdrant_url="http://qdrant:6333").qdrant_url
    assert Settings(**base, rag_backend="db").rag_backend == "db"


def test_reindex_command(tmp_path, monkeypatch, capsys) -> None:
    db_url = f"sqlite:///{tmp_path / 'cmd.db'}"
    qpath = str(tmp_path / "qd")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("QDRANT_PATH", "")
    assert reindex.main() == 2  # memory index would be lost: refuse
    monkeypatch.setenv("RAG_BACKEND", "db")
    assert reindex.main() == 0
    monkeypatch.setenv("RAG_BACKEND", "qdrant")
    monkeypatch.setenv("QDRANT_PATH", qpath)
    settings = Settings()
    with TestClient(create_app(settings)) as client:
        service = client.app.state.documents
        with client.app.state.database.session_factory.begin() as db:
            service.ingest(db, organization_id=ORG, owner_id="a", workspace="internal",
                           title="t", content="seeded before qdrant existed",
                           scope="company_kb")  # fmt: skip
        service.qdrant.client.close()
    capsys.readouterr()
    assert reindex.main() == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["chunks"] == 1
