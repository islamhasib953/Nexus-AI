from app.agents import pipeline
from tests.test_pipeline import ask, login, make_client


def test_second_turn_receives_first_turn_and_may_use_it(tmp_path, monkeypatch):
    seen: list[str] = []
    real = pipeline._llm

    def spy(router, ctx, prompt, **kw):
        if kw.get("role") == "responder":
            seen.append(prompt)
            return "Your name is Islam."
        return real(router, ctx, prompt, **kw)

    monkeypatch.setattr(pipeline, "_llm", spy)
    client = make_client(tmp_path)
    from app.retail.seed import STAFF_ACCOUNTS

    email = (
        STAFF_ACCOUNTS[0][0] if isinstance(STAFF_ACCOUNTS[0], tuple) else STAFF_ACCOUNTS[0]["email"]
    )
    h = login(client, email)
    _, _, conv = ask(client, h, "My name is Islam, remember it", None)
    ask(client, h, "What is my name?", conv)
    assert seen, "responder model was not called"
    last = seen[-1]
    assert "My name is Islam" in last.split("Conversation so far:")[1].split("DATA (")[0]
    assert "Facts the user stated about themselves" in last


def test_memory_keeps_stated_name_across_conversations(tmp_path):
    from app.memory.personal import extract_facts

    assert extract_facts(["اسمي اسلام تمام"]) == ["Name the user gave: اسلام"]
    assert extract_facts(["hi", "My name is Sara Ali."]) == ["Name the user gave: Sara Ali"]
    assert extract_facts(["what is my name?"]) == []


def test_all_agents_share_one_context_and_memory_reaches_prompt(tmp_path, monkeypatch):
    seen: list[str] = []
    real = pipeline._llm

    def spy(router, ctx, prompt, **kw):
        if kw.get("role") == "responder":
            seen.append(prompt)
        return real(router, ctx, prompt, **kw)

    monkeypatch.setattr(pipeline, "_llm", spy)
    client = make_client(tmp_path)
    from app.retail.seed import STAFF_ACCOUNTS

    first = STAFF_ACCOUNTS[0]
    email = first[0] if isinstance(first, tuple) else first["email"]
    h = login(client, email)
    ask(client, h, "My name is Islam", None)
    ask(client, h, "who am I?", None)  # a brand-new conversation
    assert seen and "Name the user gave: Islam" in seen[-1]


def test_uploaded_files_appear_in_memory_and_disappear_on_delete(tmp_path):
    from app.memory.personal import get_user_memory, refresh_user_memory
    from app.persistence.models import Document
    from sqlalchemy import select

    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    up = client.post(
        "/api/v1/knowledge/upload",
        headers=ana,
        files={"file": ("gate-notes.txt", b"Leave parcel with Hoda.", "text/plain")},
    )
    assert up.status_code == 201
    ask(client, ana, "hello there")
    with client.app.state.database.session_factory() as db:
        doc = db.scalar(select(Document).where(Document.title == "gate-notes.txt"))
        uid = doc.owner_id
        assert "gate-notes.txt" in get_user_memory(db, uid)
    doc_id = up.json().get("id") or up.json().get("document_id")
    assert client.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=ana).status_code == 204
    ask(client, ana, "hello again")
    with client.app.state.database.session_factory() as db:
        assert "gate-notes.txt" not in refresh_user_memory(db, uid).summary
