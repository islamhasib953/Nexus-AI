"""Memory flow on a real Postgres. Opt in: NEXUS_TEST_PG_URL=postgresql+psycopg://..."""

import os

import pytest
from app.core.config import Settings
from app.main import create_app
from app.retail.seed import seed_demo
from fastapi.testclient import TestClient
from tests.test_pipeline import ask, login

PG = os.environ.get("NEXUS_TEST_PG_URL", "")
pytestmark = pytest.mark.skipif(not PG, reason="set NEXUS_TEST_PG_URL to run")


def test_name_recall_summary_and_delete_on_postgres():
    settings = Settings(database_url=PG, identity_provider="local", chat_engine="pipeline")
    client = TestClient(create_app(settings))
    client.__enter__()
    with client.app.state.database.session_factory() as db:
        seed_demo(db, client.app.state.documents)
    ana = login(client, "ana.customer@example.test")
    ask(client, ana, "اسمي اسلام")
    answer, stream, _ = ask(client, ana, "ماهو اسمي")
    assert "اسلام" in answer and "memory:long_term" in stream
    items = client.get("/api/v1/memory/items", headers=ana).json()["items"]
    assert len(items) == 1
    assert client.delete("/api/v1/memory/items", headers=ana).status_code == 204
    assert client.get("/api/v1/memory/items", headers=ana).json()["items"] == []
