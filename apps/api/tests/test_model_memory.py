"""Model-based memory extraction/summary: lifecycle, validation, and rule-based fallback."""

import json

from app.memory import items, model_memory
from app.memory.window import SUMMARY_MAX_CHARS
from tests.test_pipeline import make_client


class Emb:
    model_id = "fake"

    def embed(self, text):
        return [float(len(text) % 7), 1.0, float(sum(map(ord, text)) % 5)]

    def similarity(self, a, b):
        return 0.0


def session(tmp_path):
    client = make_client(tmp_path)
    return next(client.app.state.database.sessions())


def fake(payload):
    return lambda prompt, tokens: payload if isinstance(payload, str) else json.dumps(payload)


def test_model_add_update_delete_lifecycle(tmp_path):
    db, emb = session(tmp_path), Emb()
    acts, via = model_memory.learn(
        db,
        "u1",
        "I love green tea",
        emb,
        fake({"ops": [{"op": "add", "text": "The user likes green tea"}]}),
    )
    assert via == "model" and acts[0]["action"] == "added"
    item_id = acts[0]["id"]
    acts, via = model_memory.learn(
        db,
        "u1",
        "actually I prefer black tea",
        emb,
        fake({"ops": [{"op": "update", "id": item_id, "text": "The user likes black tea"}]}),
    )
    assert acts[0]["action"] == "updated"
    assert [i.text for i in items.live_items(db, "u1")] == ["The user likes black tea"]
    acts, via = model_memory.learn(
        db, "u1", "please forget that", emb, fake({"ops": [{"op": "delete", "id": item_id}]})
    )
    assert acts[0]["action"] == "deleted" and items.live_items(db, "u1") == []


def test_delete_needs_the_user_to_ask_and_ids_must_be_own(tmp_path):
    db, emb = session(tmp_path), Emb()
    mine = items.remember(db, "u1", "The user likes tea", emb)[1]
    other = items.remember(db, "u2", "The user is Zaynab", emb)[1]
    # model proposes delete but the user never asked to forget: ignored
    ops = model_memory.parse_ops(
        json.dumps({"ops": [{"op": "delete", "id": mine.id}]}), {mine.id}, "I like coffee"
    )
    assert ops == []
    # another user's id is unknown to this user: ignored even when the user says forget
    ops = model_memory.parse_ops(
        json.dumps({"ops": [{"op": "delete", "id": other.id}]}), {mine.id}, "forget it"
    )
    assert ops == []
    assert items.update_item(db, "u1", other.id, "hacked", emb) is None


def test_secrets_and_garbage_are_not_stored_and_fall_back_to_rules(tmp_path):
    db, emb = session(tmp_path), Emb()
    bad = fake({"ops": [{"op": "add", "text": "password is sk-abcdefghijklmnopqrstuvwxyz123456"}]})
    acts, via = model_memory.learn(db, "u1", "My name is Islam", emb, bad)
    assert via == "rules" and "Islam" in acts[0]["text"]
    for raw in ("not json", '{"ops": "x"}', '{"ops":[{"op":"explode"}]}', None):
        acts, via = model_memory.learn(
            db, "u1", "I work at Acme", emb, fake(raw) if raw else (lambda p, t: None)
        )
        assert via == "rules"
    assert all("sk-" not in i.text for i in items.live_items(db, "u1"))


def test_completer_error_falls_back_and_never_raises(tmp_path):
    db, emb = session(tmp_path), Emb()

    def boom(prompt, tokens):
        raise RuntimeError("down")

    acts, via = model_memory.learn(db, "u1", "I live in Cairo", emb, boom)
    assert via == "rules" and acts


def test_model_summary_and_fallback():
    turns = [("user", "hello there"), ("assistant", "hi")]
    text, via = model_memory.summarize(turns, "", lambda p, t: "User greeted the assistant.")
    assert via == "model" and text == "User greeted the assistant."
    text, via = model_memory.summarize(turns, "", lambda p, t: None)
    assert via == "rules" and "user: hello there" in text
    text, via = model_memory.summarize(turns, "", lambda p, t: "x" * (SUMMARY_MAX_CHARS * 3))
    assert via == "rules"
    text, via = model_memory.summarize(
        turns, "", lambda p, t: "key sk-abcdefghijklmnopqrstuvwxyz123456 ok"
    )
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in text


def test_model_is_skipped_for_questions_and_impersonal_text(tmp_path):
    db, emb = session(tmp_path), Emb()
    calls = []

    def spy(prompt, tokens):
        calls.append(prompt)
        return None

    for msg in ("what is my name?", "Where is order NX-10042", "ok", "ما هو اسمي؟"):
        model_memory.learn(db, "u1", msg, emb, spy)
    assert calls == []
    model_memory.learn(db, "u1", "I live in Cairo", emb, spy)
    assert len(calls) == 1
