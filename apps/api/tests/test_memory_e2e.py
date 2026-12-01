"""End to end memory scenarios through the real API: which source answered, per step."""

import json

from app.agents import pipeline
from tests.test_pipeline import ask, first_order, login, make_client

ANA = "ana.customer@example.test"
OMAR = "omar.customer@example.test"


def sources(stream: str) -> dict:
    """Return the final answer_sources event data from an SSE stream."""
    found = {}
    for block in stream.split("\n\n"):
        if "answer_sources" in block:
            for line in block.splitlines():
                if line.startswith("data:"):
                    payload = json.loads(line[5:])
                    data = payload.get("data", payload)
                    if "answered_by" in data:
                        found = data
    return found


def test_name_from_long_term_memory_in_a_new_chat(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    ask(client, ana, "اسمي اسلام")
    answer, stream, _ = ask(client, ana, "ماهو اسمي")  # new conversation
    assert "اسلام" in answer
    src = sources(stream)
    assert src["answered_by"] == "memory" and src["steps"] == ["memory:long_term"]
    assert 'agent_id": "data"' not in stream or "tool_result" not in stream


def test_slot_update_view_and_delete(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    ask(client, ana, "My name is Islam")
    ask(client, ana, "Actually my name is Sara")
    answer, _, _ = ask(client, ana, "what is my name")
    assert "Sara" in answer and "Islam" not in answer
    listed = client.get("/api/v1/memory/items", headers=ana).json()["items"]
    assert len(listed) == 1 and "Sara" in listed[0]["text"]
    assert client.delete(f"/api/v1/memory/items/{listed[0]['id']}", headers=ana).status_code == 204
    assert client.get("/api/v1/memory/items", headers=ana).json()["items"] == []
    _, stream, _ = ask(client, ana, "what is my name")
    assert sources(stream)["answered_by"] != "memory"
    assert client.delete("/api/v1/memory/items/nope", headers=ana).status_code == 404


def test_other_user_never_gets_it(tmp_path):
    client = make_client(tmp_path)
    ana, omar = login(client, ANA), login(client, OMAR)
    ask(client, ana, "My name is Zaynab")
    answer, stream, _ = ask(client, omar, "what is my name")
    assert "Zaynab" not in answer and sources(stream)["answered_by"] != "memory"
    assert client.get("/api/v1/memory/items", headers=omar).json()["items"] == []


def test_database_and_rag_are_traced_after_memory(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    order = first_order(client, ANA)
    _, stream, _ = ask(client, ana, f"Where is my order {order}?")
    src = sources(stream)
    assert src["answered_by"] == "tools" and src["steps"][0] == "memory:checked"
    assert any(s.startswith("tools:") for s in src["steps"])
    _, stream, _ = ask(client, ana, "What is your return and refund policy?")
    src = sources(stream)
    assert src["steps"][0] == "memory:checked"
    assert any(s.startswith("rag:") for s in src["steps"]) and src["answered_by"] in (
        "rag",
        "tools",
    )


def test_calculator_tool_is_traced(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    _, stream, _ = ask(client, ana, "Convert 5 km to mi")
    src = sources(stream)
    assert src["steps"][0] == "memory:checked" and "tools:mcp" in src["steps"]
    assert src["answered_by"] == "mcp"  # utility tools run on the MCP server (traced as mcp)


def test_file_upload_creates_memory_with_provenance_and_delete_removes_it(tmp_path, monkeypatch):
    seen: list[str] = []
    real = pipeline._llm

    def spy(router, ctx, prompt, **kw):
        if kw.get("role") == "responder":
            seen.append(prompt)
        return real(router, ctx, prompt, **kw)

    monkeypatch.setattr(pipeline, "_llm", spy)
    client = make_client(tmp_path)
    ana = login(client, ANA)
    up = client.post(
        "/api/v1/knowledge/upload",
        headers=ana,
        files={
            "file": (
                "kettle-plan.txt",
                b"Blue kettle warranty claim number WZ-77 filed.",
                "text/plain",
            )
        },
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    listed = client.get("/api/v1/memory/items", headers=ana).json()["items"]
    assert listed[0]["source_type"] == "file" and listed[0]["source_ref"] == doc_id
    ask(client, ana, "What do you know about my blue kettle warranty file?")
    assert (
        "kettle-plan.txt"
        in seen[-1].split("Personal memory (this user only")[1].split("Conversation so far")[0]
    )
    omar = login(client, OMAR)
    assert client.get("/api/v1/memory/items", headers=omar).json()["items"] == []
    assert client.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=ana).status_code == 204
    assert client.get("/api/v1/memory/items", headers=ana).json()["items"] == []


def test_long_conversation_uses_budget_and_rolling_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_HISTORY_TOKEN_BUDGET", "300")
    seen: list[str] = []
    real = pipeline._llm

    def spy(router, ctx, prompt, **kw):
        if kw.get("role") == "responder":
            seen.append(prompt)
        return real(router, ctx, prompt, **kw)

    monkeypatch.setattr(pipeline, "_llm", spy)
    client = make_client(tmp_path)
    ana = login(client, ANA)
    conv = None
    for i in range(14):
        _, _, conv = ask(
            client, ana, f"note number {i}: the project codename is ALPHA{i} " + "pad " * 25, conv
        )
    ask(client, ana, "what was said earlier?", conv)
    prompt = seen[-1]
    block = prompt.split("Conversation so far:")[1].split("DATA (")[0]
    assert "Summary of earlier turns" in prompt
    summary = prompt.split("Summary of earlier turns")[1].split("Conversation so far:")[0]
    assert "note number" in summary and len(summary) <= 1300
    assert "note number 0" not in block  # no longer verbatim
    assert "note number 13" in block  # newest stays verbatim
    from app.memory.window import estimate_tokens

    assert estimate_tokens(block) <= 400
