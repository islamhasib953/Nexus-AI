"""Fixtures for the hardening suite: a seeded app whose limits each test can tune.

Every test gets its own database file and its own app, so the in-process rate-limit buckets
and idempotency store start empty.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from app.core.auth import Principal, issue_token
from app.core.config import Settings
from app.main import create_app
from app.persistence.models import User
from app.retail.seed import seed_demo
from fastapi.testclient import TestClient
from sqlalchemy import select

API = "/api/v1"
PW = "Nexus#Demo2026"
EMAILS = {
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

    def h(self, who: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        if who not in self.tokens:
            response = self.client.post(
                f"{API}/auth/login", json={"email": EMAILS[who], "password": PW}
            )
            assert response.status_code == 200, response.text
            self.tokens[who] = {"Authorization": f"Bearer {response.json()['access_token']}"}
        return {**self.tokens[who], **(extra or {})}

    def db(self):
        return self.client.app.state.database.session_factory()

    def user(self, email: str) -> User:
        with self.db() as db:
            row = db.scalar(select(User).where(User.email == email))
            assert row is not None, email
            db.expunge(row)
            return row

    def new_conversation(self, who: str, title: str = "Hardening") -> str:
        response = self.client.post(
            f"{API}/conversations", json={"title": title}, headers=self.h(who)
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def start_run(self, who: str, conversation_id: str, text: str, headers=None):
        return self.client.post(
            f"{API}/conversations/{conversation_id}/runs",
            json={"content": text},
            headers=headers or self.h(who),
        )

    def ask(self, who: str, text: str) -> str:
        conversation = self.new_conversation(who)
        run = self.start_run(who, conversation, text).json()
        self.client.get(run["events_url"], headers=self.h(who))
        messages = self.client.get(
            f"{API}/conversations/{conversation}", headers=self.h(who)
        ).json()["messages"]
        return messages[-1]["content"]

    def token_for(self, email: str) -> dict[str, str]:
        """A bearer token for any user row, including one outside the seeded organization."""
        user = self.user(email)
        principal = Principal(
            user.id,
            user.organization_id,
            user.role,
            "customer" if user.role == "customer" else "internal",
        )
        token = issue_token(principal, self.client.app.state.settings, allow_account_tokens=True)
        return {"Authorization": f"Bearer {token}"}


class Factory:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.clients: list[TestClient] = []
        self.count = 0

    def __call__(self, seed: bool = True, raise_server_exceptions: bool = True, **overrides) -> Env:
        self.count += 1
        settings = Settings(
            database_url=f"sqlite:///{self.root / f'hardening{self.count}.db'}",
            identity_provider="local",
            chat_engine="pipeline",
            **overrides,
        )
        client = TestClient(create_app(settings), raise_server_exceptions=raise_server_exceptions)
        client.__enter__()
        self.clients.append(client)
        if seed:
            with client.app.state.database.session_factory() as db:
                seed_demo(db, client.app.state.documents)
        return Env(client)

    def close(self) -> None:
        for client in self.clients:
            client.__exit__(None, None, None)


@pytest.fixture()
def make_env(tmp_path: Path) -> Iterator[Factory]:
    factory = Factory(tmp_path)
    try:
        yield factory
    finally:
        factory.close()


@pytest.fixture()
def env(make_env: Factory) -> Env:
    return make_env()
