from app.main import create_app
from fastapi.testclient import TestClient


def test_agent_cards_listed() -> None:
    body = TestClient(create_app()).get("/api/v1/a2a/agents").json()
    assert [i["agent_id"] for i in body["items"]] == [
        "guard",
        "analyzer",
        "data",
        "knowledge",
        "writer",
    ]
    assert all(i["skills"] for i in body["items"])
