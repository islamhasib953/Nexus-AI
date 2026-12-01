import pytest
from app.memory import items
from app.memory.models import MemoryItem
from app.persistence.database import Base
from app.rag.embeddings import HashEmbeddingModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

EMB = HashEmbeddingModel(128)


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    import app.persistence.models  # noqa: F401

    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as s:
        yield s


def test_extract_en_ar_and_ignores_questions():
    assert items.extract_candidates("My name is Sara Ali.") == [
        ("name", "Name the user gave: Sara Ali")
    ]
    assert items.extract_candidates("اسمي اسلام") == [("name", "Name the user gave: اسلام")]
    assert items.extract_candidates("اسمي ايه يا عوكل") == []
    assert items.extract_candidates("what is my name?") == []
    slots = dict(items.extract_candidates("I work at Acme Corp and I live in Cairo"))
    assert "Acme Corp" in slots["workplace"] and "Cairo" in slots["city"]


def test_slot_update_replaces_old_value(db):
    a, first = items.remember(db, "u1", "Name the user gave: Sara", EMB, slot="name")
    b, second = items.remember(db, "u1", "Name the user gave: Laila", EMB, slot="name")
    assert (a, b) == ("added", "updated") and first.id == second.id
    live = items.live_items(db, "u1")
    assert len(live) == 1 and "Laila" in live[0].text


def test_dedupe_same_and_near_duplicate(db):
    items.remember(db, "u1", "The user likes green tea", EMB)
    act, _ = items.remember(db, "u1", "the user likes green tea", EMB)
    assert act == "deduped" and len(items.live_items(db, "u1")) == 1
    act, _ = items.remember(db, "u1", "The user likes black coffee", EMB)
    assert act == "added" and len(items.live_items(db, "u1")) == 2


def test_recall_similarity_and_slots_always_present(db):
    items.remember(db, "u1", "Name the user gave: Sara", EMB, slot="name")
    items.remember(db, "u1", "The user returned a damaged blue kettle", EMB)
    items.remember(db, "u1", "Completely unrelated pineapple", EMB)
    got = [r.text for r in items.recall(db, "u1", "damaged blue kettle refund", EMB, k=3)]
    assert any("Sara" in t for t in got) and any("kettle" in t for t in got)
    assert not any("pineapple" in t for t in got)


def test_users_are_isolated(db):
    items.remember(db, "u1", "Name the user gave: Sara", EMB, slot="name")
    assert items.recall(db, "u2", "name", EMB) == []
    assert items.memory_answer(db, "u2", "what is my name") is None
    assert items.memory_answer(db, "u1", "what is my name")[1].endswith("Sara")
    assert items.memory_answer(db, "u1", "ماهو اسمي")[0] == "name"
    assert items.forget_item(db, "u2", items.live_items(db, "u1")[0].id) is False


def test_delete_one_all_and_file_provenance(db):
    row = items.remember_file(db, "u1", "doc-1", "plan.txt", "Quarterly plan: ship memory", EMB)
    assert row.source_type == "file" and row.source_ref == "doc-1"
    items.remember(db, "u1", "The user likes tea", EMB)
    assert items.forget_by_source(db, "u1", "doc-1") == 1
    assert [i.text for i in items.live_items(db, "u1")] == ["The user likes tea"]
    assert items.forget_all_items(db, "u1") == 1 and items.live_items(db, "u1") == []
    assert db.query(MemoryItem).count() == 2  # soft-deleted rows are kept but never recalled


def test_secrets_are_redacted_before_storage(db):
    _, it = items.remember(db, "u1", "note sk-abcdefghijklmnopqrstuvwx1234 here", EMB)
    assert "sk-abcdefghijklmnopqrstuvwx1234" not in it.text
