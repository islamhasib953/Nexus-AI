from pathlib import Path

import pytest
from app.core.auth import Principal
from app.core.config import Settings
from app.main import create_app
from app.persistence.models import AuditLog, Product, User
from app.retail.seed import seed_demo
from app.retail.tools import ToolDenied, ToolError
from fastapi.testclient import TestClient
from sqlalchemy import select

API = "/api/v1"
PW = "Nexus#Demo2026"
EMAILS = {
    "ana": "ana.customer@example.test",
    "omar": "omar.customer@example.test",
    "support": "support@nexusretail.test",
    "logistics": "logistics@nexusretail.test",
    "finance": "finance@nexusretail.test",
    "admin": "admin@nexusretail.test",
    "sales": "sales@nexusretail.test",
}


class Env:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.tokens: dict[str, dict[str, str]] = {}
        self.emails = dict(EMAILS)
        self.db = client.app.state.database.session_factory()

    def h(self, who: str) -> dict[str, str]:
        if who not in self.tokens:
            r = self.client.post(
                f"{API}/auth/login", json={"email": self.emails[who], "password": PW}
            )
            assert r.status_code == 200, r.text
            self.tokens[who] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return self.tokens[who]

    def principal(self, who: str) -> Principal:
        user = self.db.scalar(select(User).where(User.email == self.emails[who]))
        ws = "customer" if user.role == "customer" else "internal"
        return Principal(user.id, user.organization_id, user.role, ws)

    def tool(self, who: str, name: str, **args):
        from app.memory.tools import run_tool

        try:
            out = run_tool(self.db, self.principal(who), name, args)
            self.db.commit()
            return out
        except (ToolError, ToolDenied):
            self.db.commit()
            raise

    def ask(self, who: str, text: str) -> tuple[str, str]:
        headers = self.h(who)
        conv = self.client.post(f"{API}/conversations", json={}, headers=headers).json()["id"]
        run = self.client.post(
            f"{API}/conversations/{conv}/runs", json={"content": text}, headers=headers
        ).json()
        self.client.get(run["events_url"], headers=headers)
        msgs = self.client.get(f"{API}/conversations/{conv}", headers=headers).json()["messages"]
        return conv, msgs[-1]["content"]

    def approve(self, who: str, approval_id: str):
        return self.client.post(f"{API}/approvals/{approval_id}/approve", headers=self.h(who))

    def decline(self, who: str, approval_id: str):
        return self.client.post(f"{API}/approvals/{approval_id}/decline", headers=self.h(who))

    def product(self, sku: str) -> Product:
        self.db.expire_all()
        return self.db.scalar(select(Product).where(Product.sku == sku))

    def audit_actions(self) -> list[str]:
        self.db.expire_all()
        return [a.action for a in self.db.scalars(select(AuditLog)).all()]


@pytest.fixture()
def env(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'policy.db'}",
        identity_provider="local",
        chat_engine="pipeline",
    )
    with TestClient(create_app(settings)) as client:
        with client.app.state.database.session_factory() as db:
            seed_demo(db, client.app.state.documents)
            db.add(Product(sku="NX-WT-T1", name="Chrono Watch", category="Watches",
                           price=600.0, cost=300.0, stock=5, description="Steel watch."))  # fmt: skip
            db.add(Product(sku="NX-WT-T2", name="Band Watch", category="Watches",
                           price=200.0, cost=90.0, stock=5, description="Budget watch."))  # fmt: skip
            db.commit()
        world = Env(client)
        yield world
        world.db.close()
