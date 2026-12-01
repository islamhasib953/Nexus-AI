"""A2A JSON-RPC endpoint runs the chat pipeline: memory first, history by context_id, traced."""

import json

from tests.test_pipeline import login, make_client

ANA = "ana.customer@example.test"
OMAR = "omar.customer@example.test"


def rpc(client, headers, text, *, task_id, context_id=None, agent_id=None):
    params = {
        "id": task_id,
        "message": {"role": "user", "parts": [{"mode": "text", "content": text}]},
    }
    if context_id:
        params["context_id"] = context_id
    if agent_id:
        params["agent_id"] = agent_id
    res = client.post(
        "/api/v1/a2a",
        headers=headers,
        json={"jsonrpc": "2.0", "id": task_id, "method": "tasks/send", "params": params},
    )
    assert res.status_code == 200, res.text
    task = res.json()["result"]
    trace = task["output_messages"][-1]["metadata"]["answer_trace"]
    return task["output_messages"][-1]["parts"][0]["content"], trace, task


def test_a2a_answers_from_long_term_memory_with_trace(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    rpc(client, ana, "My name is Islam", task_id="t1", context_id="c1")
    answer, trace, task = rpc(client, ana, "what is my name", task_id="t2", context_id="c-new")
    assert "Islam" in answer
    assert trace["answered_by"] == "memory"
    assert trace["steps"] == ["a2a:orchestrator", "memory:long_term"]
    names = [a["name"] for a in task["artifacts"]]
    assert "answer_trace" in names
    assert json.loads(task["artifacts"][0]["parts"][0]["content"]) == trace


def test_a2a_same_context_keeps_history_and_other_user_is_isolated(tmp_path):
    client = make_client(tmp_path)
    ana, omar = login(client, ANA), login(client, OMAR)
    rpc(client, ana, "My name is Zaynab", task_id="a1", context_id="shared")
    _, trace, _ = rpc(client, omar, "what is my name", task_id="o1", context_id="shared")
    assert trace["answered_by"] != "memory"
    # history row stored for ana's context, none for omar's
    from app.a2a.server import conversation_id_for
    from app.persistence.models import Message
    from sqlalchemy import select

    db = next(client.app.state.database.sessions())
    ana_conv = db.scalar(
        select(Message.conversation_id).where(Message.content == "My name is Zaynab")
    )
    assert ana_conv is not None
    users = {
        m.content for m in db.scalars(select(Message).where(Message.conversation_id == ana_conv))
    }
    assert "My name is Zaynab" in users
    assert conversation_id_for("x", "y", "shared") != conversation_id_for("x", "z", "shared")


def test_a2a_rag_or_tools_step_traced_after_memory(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    _, trace, _ = rpc(client, ana, "What is your return and refund policy?", task_id="p1")
    assert trace["steps"][0] == "a2a:orchestrator"
    assert trace["steps"][1] == "memory:checked"


def test_a2a_specific_agent_is_traced_too(tmp_path):
    client = make_client(tmp_path)
    from tests.test_a2a import auth

    staff = auth(client, "internal")
    _, trace, _ = rpc(client, staff, "calculate 2 + 2", task_id="s1", agent_id="analytics")
    assert trace["steps"][0] == "a2a:analytics"
