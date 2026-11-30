"""Seeded Nexus Retail app shared by the company-package tests (hash embeddings, SQLite)."""

from pathlib import Path

import pytest
import yaml
from app.core.config import Settings
from app.main import create_app
from app.retail.seed import KNOWLEDGE_DIR, seed_demo
from fastapi.testclient import TestClient

PASSWORD = "Nexus#Demo2026"
USERS = {
    "customer": "ana.customer@example.test",
    "sales": "sales@nexusretail.test",
    "finance": "finance@nexusretail.test",
    "support": "support@nexusretail.test",
    "logistics": "logistics@nexusretail.test",
    "admin": "admin@nexusretail.test",
}
# manifest audience -> roles that may read it
READERS = {
    "customer_kb": {"customer"},
    "company_kb": {"sales", "finance", "support", "logistics", "admin"},
    "dept_sales": {"sales"},
    "dept_finance": {"finance"},
    "dept_support": {"support"},
    "dept_logistics": {"logistics"},
    "admin_kb": {"admin"},
}


def manifest() -> list[dict]:
    data = yaml.safe_load((KNOWLEDGE_DIR / "manifest.yaml").read_text(encoding="utf-8"))
    return data["documents"]


@pytest.fixture(scope="module")
def kb(tmp_path_factory: pytest.TempPathFactory):
    path = tmp_path_factory.mktemp("company") / "c.db"
    settings = Settings(database_url=f"sqlite:///{path}", identity_provider="local")
    with TestClient(create_app(settings)) as client:
        with client.app.state.database.session_factory() as db:
            counts = seed_demo(db, client.app.state.documents)
        yield Kb(client, counts, Path(path))


class Kb:
    def __init__(self, client: TestClient, counts: dict, path: Path) -> None:
        self.client = client
        self.counts = counts
        self.path = path
        self._tokens: dict[str, dict[str, str]] = {}

    def headers(self, role: str) -> dict[str, str]:
        if role not in self._tokens:
            r = self.client.post(
                "/api/v1/auth/login", json={"email": USERS[role], "password": PASSWORD}
            )
            assert r.status_code == 200, r.text
            self._tokens[role] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return self._tokens[role]

    def search(self, role: str, query: str, limit: int = 8) -> dict:
        r = self.client.post(
            "/api/v1/knowledge/search",
            headers=self.headers(role),
            json={"query": query, "limit": limit},
        )
        assert r.status_code == 200, r.text
        return r.json()

    def titles(self, role: str, query: str, limit: int = 8) -> list[str]:
        result = self.search(role, query, limit)
        return [item["title"] for item in result["citations"]]
