from pathlib import Path

import pytest
from app.core.config import Settings
from app.main import create_app
from app.retail.seed import seed_demo
from fastapi.testclient import TestClient

PW = "Nexus#Demo2026"
ACCOUNTS = {
    "admin": "admin@nexusretail.test",
    "sales": "sales@nexusretail.test",
    "finance": "finance@nexusretail.test",
    "support": "support@nexusretail.test",
    "logistics": "logistics@nexusretail.test",
    "ana": "ana.customer@example.test",
    "omar": "omar.customer@example.test",
}


class Env:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.tokens: dict[str, dict[str, str]] = {}

    def h(self, who: str) -> dict[str, str]:
        if who not in self.tokens:
            r = self.client.post(
                "/api/v1/auth/login", json={"email": ACCOUNTS[who], "password": PW}
            )
            assert r.status_code == 200, r.text
            self.tokens[who] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return self.tokens[who]

    def ask(self, who: str, text: str) -> tuple[str, str]:
        headers = self.h(who)
        conv = self.client.post("/api/v1/conversations", json={}, headers=headers).json()["id"]
        run = self.client.post(
            f"/api/v1/conversations/{conv}/runs", json={"content": text}, headers=headers
        ).json()
        stream = self.client.get(run["events_url"], headers=headers).text
        messages = self.client.get(f"/api/v1/conversations/{conv}", headers=headers).json()[
            "messages"
        ]
        return messages[-1]["content"], stream


@pytest.fixture()
def env(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'sec.db'}",
        identity_provider="local",
        chat_engine="pipeline",
    )
    with TestClient(create_app(settings)) as client:
        with client.app.state.database.session_factory() as db:
            seed_demo(db, client.app.state.documents)
        yield Env(client)
