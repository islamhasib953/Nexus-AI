"""Isolation, lifecycle and sync tests for the Qdrant retrieval backend."""

from app.rag.vector_store import VectorPoint, build_payload
from tests.rag.conftest import ORG, Env

ALICE_Q = "zebra quartz seventy warranty receipt alice"
BOB_Q = "walnut falcon ninety invoice bob"


def found(result) -> set[str]:
    return {c.document_id for c in result.evidence}


def test_customer_a_cannot_see_customer_b_private_file(env: Env) -> None:
    a = env.add(ALICE_Q, "private:alice", owner="alice")
    b = env.add(BOB_Q, "private:bob", owner="bob")
    assert found(env.find(ALICE_Q, "alice")) == {a.id}
    assert found(env.find(BOB_Q, "bob")) == {b.id}
    assert not env.find(ALICE_Q, "bob").supported
    assert not env.find(BOB_Q, "alice").supported


def test_customer_kb_is_shared_between_customers_only(env: Env) -> None:
    kb = env.add("returns accepted within thirty days sealed box", "customer_kb")
    q = "returns accepted within thirty days"
    assert found(env.find(q, "alice")) == {kb.id}
    assert found(env.find(q, "bob")) == {kb.id}
    # staff roles do not read the customer KB
    assert not env.find(q, "fin-1", role="finance").supported
    assert not env.find(q, "adm-1", role="admin").supported


def test_customer_cannot_read_staff_knowledge(env: Env) -> None:
    env.add("internal margin target forty percent supplier rebate", "company_kb")
    env.add("finance ledger close checklist accruals reversal", "dept:finance")
    for query in ("internal margin target supplier rebate", "finance ledger close accruals"):
        assert not env.find(query, "alice", role="customer").supported
    assert env.find("internal margin target supplier rebate", "s1", role="sales").supported


def test_department_vs_department(env: Env) -> None:
    fin = env.add("refund approval ladder credit note threshold", "dept:finance")
    log = env.add("pallet dock slot carrier cutoff manifest", "dept:logistics")
    assert found(env.find("refund approval credit note threshold", "f1", role="finance")) == {
        fin.id
    }
    assert fin.id not in found(
        env.find("refund approval credit note threshold", "l1", role="logistics")
    )
    assert found(env.find("pallet dock slot carrier manifest", "l1", role="logistics")) == {log.id}
    assert log.id not in found(env.find("pallet dock slot carrier manifest", "f1", role="finance"))
    assert log.id not in found(env.find("pallet dock slot carrier manifest", "s1", role="sales"))


def test_admin_cannot_read_private_files_and_admin_only_scope(env: Env) -> None:
    env.add(ALICE_Q, "private:alice", owner="alice")
    assert not env.find(ALICE_Q, "adm-1", role="admin").supported
    secret = env.add("board only acquisition shortlist codename lantern", "admin_kb")
    q = "board acquisition shortlist codename lantern"
    admin_scopes = ["private:adm-1", "company_kb", "admin_kb"]
    assert found(env.find(q, "adm-1", role="admin", scopes=admin_scopes)) == {secret.id}
    for role, uid in (("finance", "f1"), ("customer", "alice")):
        assert not env.find(q, uid, role=role).supported


def test_other_organization_is_invisible(env: Env) -> None:
    env.add("tenant specific price list cobalt", "company_kb", org="org-2")
    assert not env.find("tenant specific price list cobalt", "s1", role="sales").supported
    assert env.find("tenant specific price list cobalt", "s1", role="sales", org="org-2").supported


def test_forged_scope_list_cannot_reach_other_private_scope(env: Env) -> None:
    env.add(ALICE_Q, "private:alice", owner="alice")
    result = env.find(ALICE_Q, "bob", scopes=["private:alice", "private:bob"])
    assert not result.supported


def test_qdrant_filter_alone_blocks_cross_user_hits(env: Env) -> None:
    """The store-level filter must hold even before the database re-check runs."""
    env.add(ALICE_Q, "private:alice", owner="alice")
    vector = env.service.embedder.embed(ALICE_Q)

    def raw(user, scopes):
        return env.store.search(
            vector, organization_id="org-1", user_id=user, scopes=scopes, limit=5, min_score=0.0
        )

    assert len(raw("alice", ["private:alice"])) >= 1
    assert raw("bob", ["private:alice"]) == []
    assert raw("bob", ["private:alice", "private:bob"]) == []
    assert raw("alice", ["customer_kb"]) == []
    assert raw("alice", []) == []


def test_private_scope_with_wrong_owner_payload_is_not_returned(env: Env) -> None:
    """A private-scope point whose owner is someone else never matches (owner filter)."""
    doc = env.add(ALICE_Q, "private:bob", owner="bob")
    chunk_id = env.db.execute(
        __import__("sqlalchemy").text("select id from document_chunks where document_id=:d"),
        {"d": doc.id},
    ).scalar()
    env.store.upsert(
        [
            VectorPoint(
                chunk_id,
                env.service.embedder.embed(ALICE_Q),
                build_payload(
                    organization_id="org-1",
                    scope="private:bob",
                    owner_user_id="mallory",
                    document_id=doc.id,
                    chunk_id=chunk_id,
                    chunk_index=0,
                    status="ready",
                    version=1,
                    workspace="internal",
                ),
            )
        ],
        env.service.embedder.dimensions,
    )
    assert not env.find(ALICE_Q, "bob").supported  # owner mismatch in payload
    assert not env.find(ALICE_Q, "mallory", scopes=["private:mallory"]).supported


def test_deleted_documents_not_retrievable_and_vectors_removed(env: Env) -> None:
    doc = env.add(ALICE_Q, "private:alice", owner="alice")
    assert env.store.count() > 0
    assert env.service.delete(env.db, document_id=doc.id, organization_id=ORG, owner_id="alice")
    assert not env.find(ALICE_Q, "alice").supported
    assert env.store.count() == 0


def test_delete_still_safe_when_qdrant_delete_fails(env: Env, monkeypatch) -> None:
    doc = env.add(ALICE_Q, "private:alice", owner="alice")
    monkeypatch.setattr(
        env.store, "delete_document", lambda _id: (_ for _ in ()).throw(RuntimeError("down"))
    )
    assert env.service.delete(env.db, document_id=doc.id, organization_id=ORG, owner_id="alice")
    assert env.store.count() > 0  # stale vectors remain in Qdrant...
    assert not env.find(ALICE_Q, "alice").supported  # ...but the DB re-check hides them


def test_wrong_owner_cannot_delete(env: Env) -> None:
    doc = env.add(ALICE_Q, "private:alice", owner="alice")
    assert not env.service.delete(env.db, document_id=doc.id, organization_id=ORG, owner_id="bob")
    assert env.find(ALICE_Q, "alice").supported


def test_reindex_edit_leaves_no_stale_vectors(env: Env) -> None:
    v1 = env.add("old shipping cutoff is noon amber", "customer_kb", title="Shipping")
    chunks_v1 = env.store.count()
    v2 = env.add("new shipping cutoff is four crimson", "customer_kb", title="Shipping")
    assert v2.version == 2 and v1.id != v2.id
    assert env.store.count() == chunks_v1  # old version's points are gone
    new = env.find("new shipping cutoff four crimson", "alice")
    assert found(new) == {v2.id}
    old = env.find(
        "old shipping cutoff noon amber",
        "alice",
    )
    assert v1.id not in found(old)


def test_stale_vector_for_missing_chunk_is_dropped_by_db_recheck(env: Env) -> None:
    doc = env.add("real content about maple syrup shipping", "customer_kb")
    ghost = "00000000-0000-4000-8000-000000000001"
    env.store.upsert(
        [
            VectorPoint(
                ghost,
                env.service.embedder.embed("ghost phantom unicorn manual"),
                build_payload(
                    organization_id="org-1",
                    scope="customer_kb",
                    owner_user_id=None,
                    document_id=doc.id,
                    chunk_id=ghost,
                    chunk_index=9,
                    status="ready",
                    version=1,
                    workspace="customer",
                ),
            )
        ],
        env.service.embedder.dimensions,
    )
    result = env.find("ghost phantom unicorn manual", "alice")
    assert ghost not in {c.chunk_id for c in result.evidence}


def test_payload_fields_are_stored(env: Env) -> None:
    doc = env.add(ALICE_Q, "private:alice", owner="alice")
    points, _ = env.store.client.scroll(env.store.collection, limit=10, with_payload=True)
    payload = points[0].payload
    assert payload["organization_id"] == ORG
    assert payload["scope"] == "private:alice"
    assert payload["owner_user_id"] == "alice"
    assert payload["document_id"] == doc.id
    assert payload["chunk_id"] == str(points[0].id)
    assert payload["chunk_index"] == 0
    assert payload["status"] == "ready" and payload["version"] == 1
    shared = env.add("public shared text pelican", "customer_kb")
    assert shared.id
    owners = {
        p.payload["scope"]: p.payload["owner_user_id"]
        for p in env.store.client.scroll(env.store.collection, limit=10, with_payload=True)[0]
    }
    assert owners["customer_kb"] is None


def test_reindex_all_rebuilds_empty_collection(env: Env) -> None:
    a = env.add(ALICE_Q, "private:alice", owner="alice")
    env.add("kb text about papaya shipping", "customer_kb")
    env.store.recreate(env.service.embedder.dimensions)  # simulate fresh Qdrant volume
    assert env.store.count() == 0
    result = env.service.reindex_all(env.db)
    assert result["documents"] == 2 and result["chunks"] == env.store.count()
    assert found(env.find(ALICE_Q, "alice")) == {a.id}


def test_lazy_sync_on_first_search_when_index_is_empty(env: Env) -> None:
    a = env.add(ALICE_Q, "private:alice", owner="alice")
    env.store.recreate(env.service.embedder.dimensions)
    env.service._synced = False
    assert found(env.find(ALICE_Q, "alice")) == {a.id}
    assert env.store.count() > 0


def test_reindex_skips_deleted_and_superseded(env: Env) -> None:
    env.add("alpha version one text", "customer_kb", title="T")
    env.add("alpha version two text", "customer_kb", title="T")
    gone = env.add(ALICE_Q, "private:alice", owner="alice")
    env.service.delete(env.db, document_id=gone.id, organization_id=ORG, owner_id="alice")
    result = env.service.reindex_all(env.db)
    assert result["documents"] == 1
    assert not env.find(ALICE_Q, "alice").supported


def test_dimension_mismatch_is_loud_and_reindex_reembeds(env: Env) -> None:
    from app.rag.embeddings import HashEmbeddingModel
    from app.rag.service import DocumentService

    doc = env.add(ALICE_Q, "private:alice", owner="alice")
    other = DocumentService(env.store, HashEmbeddingModel(64), backend="qdrant")
    other.ingest(
        env.db,
        organization_id=ORG,
        owner_id="x",
        workspace="internal",
        title="new dim",
        content="dimension probe text",
        scope="company_kb",
    )
    probe = other.ingest(  # collection has 128-dim vectors: indexing fails, doc is held back
        env.db,
        organization_id=ORG,
        owner_id="x",
        workspace="internal",
        title="new dim 2",
        content="dimension probe again",
        scope="company_kb",
    )
    assert probe.status == "index_pending"
    result = other.reindex_all(env.db)
    assert result["reembedded"] >= 1
    assert probe.status == "ready"
    assert found(
        other.search(env.db, organization_id=ORG, user_id="alice", query=ALICE_Q, role="customer")
    ) == {doc.id}


def test_index_failure_marks_document_pending_until_reindex(env: Env, monkeypatch) -> None:
    monkeypatch.setattr(
        env.store, "upsert", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("down"))
    )
    doc = env.add(ALICE_Q, "private:alice", owner="alice")
    assert doc.status == "index_pending"
    monkeypatch.undo()
    env.service._synced = True  # skip the one-time self-heal to show the document is held back
    assert not env.find(ALICE_Q, "alice").supported
    env.service.reindex_all(env.db)
    assert env.find(ALICE_Q, "alice").supported


def test_search_failure_is_reported_not_silently_served_from_db(env: Env, monkeypatch) -> None:
    from app.rag.vector_store import VectorStoreError

    env.add(ALICE_Q, "private:alice", owner="alice")

    def boom(*_a, **_k):
        raise VectorStoreError("down")

    monkeypatch.setattr(env.store, "search", boom)
    result = env.find(ALICE_Q, "alice")
    assert not result.supported and result.reason == "retrieval_backend_unavailable"
