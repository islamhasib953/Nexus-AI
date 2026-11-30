from pathlib import Path

from app.core.config import Settings
from app.main import create_app
from app.retail.seed import seed_demo
from fastapi.testclient import TestClient

PW = "Nexus#Demo2026"


def make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'p.db'}",
        identity_provider="local",
        chat_engine="pipeline",
    )
    client = TestClient(create_app(settings))
    client.__enter__()
    with client.app.state.database.session_factory() as db:
        seed_demo(db, client.app.state.documents)
    return client


def login(client, email):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def ask(client, headers, text, conversation=None):
    if conversation is None:
        conversation = client.post("/api/v1/conversations", json={}, headers=headers).json()["id"]
    run = client.post(
        f"/api/v1/conversations/{conversation}/runs", json={"content": text}, headers=headers
    ).json()
    stream = client.get(run["events_url"], headers=headers)
    assert "run_completed" in stream.text, stream.text
    conv = client.get(f"/api/v1/conversations/{conversation}", headers=headers).json()
    return conv["messages"][-1]["content"], stream.text, conversation


def first_order(client, email):
    from app.persistence.models import Customer, Order
    from sqlalchemy import select

    with client.app.state.database.session_factory() as db:
        c = db.scalar(select(Customer).where(Customer.email == email))
        return db.scalar(select(Order).where(Order.customer_id == c.id)).order_number


def test_customer_sees_own_order_but_not_others(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    own = first_order(client, "ana.customer@example.test")
    other = first_order(client, "omar.customer@example.test")
    answer, stream, _ = ask(client, ana, f"Where is my order {own}?")
    assert own in answer and "agent_step" in stream
    answer, _, _ = ask(client, ana, f"Where is my order {other}?")
    assert other not in answer.split("Order not found")[0] or "couldn't" in answer
    assert "Omar" not in answer and "omar" not in answer.lower().replace("order not found", "")


def test_customer_policy_question_uses_customer_kb_only(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    answer, _, _ = ask(client, ana, "What is your return policy for electronics?")
    assert "30 days" in answer or "30" in answer
    answer, _, _ = ask(client, ana, "What are the finance refund approval limits for managers?")
    assert "finance manager approval" not in answer.lower()


def test_finance_sees_balance_sales_does_not(tmp_path):
    client = make_client(tmp_path)
    fin = login(client, "finance@nexusretail.test")
    sales = login(client, "sales@nexusretail.test")
    answer, _, _ = ask(client, fin, "What is the outstanding balance for Ana Mostafa?")
    assert "outstanding balance" in answer
    answer, _, _ = ask(client, sales, "What is the outstanding balance for Ana Mostafa?")
    assert "outstanding balance" not in answer


def test_prices_cost_visible_only_to_finance(tmp_path):
    client = make_client(tmp_path)
    cust = login(client, "ana.customer@example.test")
    fin = login(client, "finance@nexusretail.test")
    a, _, _ = ask(client, cust, "What is the price of the AeroBook 14 Laptop?")
    assert "28999" in a and "cost" not in a.lower() and "margin" not in a.lower()
    b, _, _ = ask(client, fin, "What is the price of the AeroBook 14 Laptop?")
    assert "cost 22900" in b


def test_secret_in_message_is_redacted_everywhere(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    answer, stream, conv = ask(client, ana, "my password is Sup3rSecret99 where is my order?")
    assert "Sup3rSecret99" not in answer and "Sup3rSecret99" not in stream
    messages = client.get(f"/api/v1/conversations/{conv}", headers=ana).json()["messages"]
    assert all("Sup3rSecret99" not in m["content"] for m in messages)
    assert "Security note" in answer


def test_order_problem_is_recorded_and_memory_is_kept(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    own = first_order(client, "ana.customer@example.test")
    answer, _, conv = ask(client, ana, f"My order {own} arrived damaged")
    assert "opened issue" in answer

    assert client.get(f"/api/v1/conversations/{conv}", headers=ana).json()["messages"]


def test_rename_and_delete_conversation(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    omar = login(client, "omar.customer@example.test")
    _, _, conv = ask(client, ana, "hello")
    r = client.patch(f"/api/v1/conversations/{conv}", json={"title": "Warranty chat"}, headers=ana)
    assert r.json()["title"] == "Warranty chat"
    assert (
        client.patch(f"/api/v1/conversations/{conv}", json={"title": "x"}, headers=omar).status_code
        == 404
    )
    assert client.delete(f"/api/v1/conversations/{conv}", headers=omar).status_code == 404
    assert client.delete(f"/api/v1/conversations/{conv}", headers=ana).status_code == 204
    assert client.get(f"/api/v1/conversations/{conv}", headers=ana).status_code == 404


def test_uploaded_file_answers_only_for_owner(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    omar = login(client, "omar.customer@example.test")
    up = client.post(
        "/api/v1/knowledge/upload",
        headers=ana,
        files={
            "file": (
                "my-notes.txt",
                b"My delivery gate code note: leave parcel with neighbour Hoda in flat 12.",
                "text/plain",
            )
        },
    )
    assert up.status_code == 201
    a, _, _ = ask(
        client, ana, "In my uploaded file, who should the parcel be left with? neighbour flat"
    )
    assert "Hoda" in a
    o, _, _ = ask(
        client, omar, "In my uploaded file, who should the parcel be left with? neighbour flat"
    )
    assert "Hoda" not in o


def test_calculation_and_unknown_role_tools_denied(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    a, _, _ = ask(client, ana, "calculate 6 * 7")
    assert "42" in a
    import pytest
    from app.core.auth import Principal
    from app.retail.tools import ToolDenied, run_tool

    with client.app.state.database.session_factory() as db:
        with pytest.raises(ToolDenied):
            run_tool(
                db,
                Principal("x", "nexus-retail", "customer", "customer"),
                "customer_balance",
                {"customer": "a"},
            )


def test_stream_has_tool_result_and_citations_and_meta_persists(tmp_path):
    client = make_client(tmp_path)
    headers = login(client, "ana.customer@example.test")
    _, stream, conv = ask(client, headers, "show my orders and what is your return policy")
    assert "event: tool_result" in stream
    assert "event: citations" in stream
    meta = client.get(f"/api/v1/conversations/{conv}", headers=headers).json()["messages"][-1][
        "meta"
    ]
    assert meta["tool_results"][0]["tool"] == "my_orders"
    assert meta["citations"][0]["title"]


def test_offline_planner_routes_delayed_and_top_selling(tmp_path):
    client = make_client(tmp_path)
    tool = lambda stream: "tool_result" in stream  # noqa: E731
    _, stream, _ = ask(
        client, login(client, "logistics@nexusretail.test"), "Which shipments are delayed?"
    )
    assert "delayed_shipments" in stream and tool(stream)
    _, stream, _ = ask(
        client, login(client, "sales@nexusretail.test"), "What are the top selling products?"
    )
    assert "sales_summary" in stream
