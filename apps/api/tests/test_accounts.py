import pytest
from pathlib import Path

from app.core.config import Settings
from app.core.passwords import hash_password, verify_password
from app.main import create_app
from app.persistence.models import User
from fastapi.testclient import TestClient


pytestmark = pytest.mark.usefixtures("policy_off")


def make_client(tmp_path: Path) -> TestClient:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'acc.db'}", identity_provider="local")
    return TestClient(create_app(settings))


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register(client: TestClient, email: str, password: str = "Str0ngPass1"):
    return client.post(
        "/api/v1/auth/register", json={"email": email, "password": password, "full_name": "T"}
    )


def make_admin(client: TestClient, email: str = "boss@nexus.test") -> str:
    token = register(client, email).json()["access_token"]
    user_id = client.get("/api/v1/account", headers=auth(token)).json()["user_id"]
    with client.app.state.database.session_factory.begin() as session:
        session.get(User, user_id).role = "admin"
    return token


def test_password_hash_roundtrip() -> None:
    stored = hash_password("Str0ngPass1")
    assert verify_password("Str0ngPass1", stored)
    assert not verify_password("wrong", stored)
    assert "Str0ngPass1" not in stored


def test_signup_defaults_to_customer_and_cannot_choose_role(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        response = client.post(
            "/api/v1/auth/register",
            json={"email": "a@b.co", "password": "Str0ngPass1", "role": "admin"},
        )
        assert response.status_code == 201
        assert response.json()["user"]["role"] == "customer"
        assert response.json()["user"]["workspace"] == "customer"


def test_weak_password_duplicate_and_bad_email(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        assert register(client, "x@y.co", "short").status_code == 422
        assert register(client, "not-an-email").status_code == 422
        assert register(client, "x@y.co").status_code == 201
        assert register(client, "X@y.co").status_code == 409


def test_login_lockout_and_generic_errors(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        register(client, "l@y.co")
        ok = client.post("/api/v1/auth/login", json={"email": "l@y.co", "password": "Str0ngPass1"})
        assert ok.status_code == 200
        unknown = client.post("/api/v1/auth/login", json={"email": "no@y.co", "password": "x"})
        assert unknown.status_code == 401
        for _ in range(5):
            bad = client.post("/api/v1/auth/login", json={"email": "l@y.co", "password": "nope"})
            assert bad.status_code == 401
        locked = client.post(
            "/api/v1/auth/login", json={"email": "l@y.co", "password": "Str0ngPass1"}
        )
        assert locked.status_code == 429


def test_admin_can_change_roles_and_customer_cannot(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        admin = make_admin(client)
        cust = register(client, "c@y.co").json()
        cust_headers = auth(cust["access_token"])
        assert client.get("/api/v1/admin/users", headers=cust_headers).status_code == 403
        users = client.get("/api/v1/admin/users", headers=auth(admin)).json()["items"]
        target = next(u for u in users if u["email"] == "c@y.co")
        changed = client.post(
            f"/api/v1/admin/users/{target['user_id']}/role",
            json={"role": "finance"},
            headers=auth(admin),
        )
        assert changed.status_code == 200
        # role applies on the very next request with the same token
        me = client.get("/api/v1/account", headers=cust_headers).json()
        assert me["role"] == "finance" and me["workspace"] == "internal"
        bad = client.post(
            f"/api/v1/admin/users/{target['user_id']}/role",
            json={"role": "root"},
            headers=auth(admin),
        )
        assert bad.status_code == 422
        # customer cannot self-promote
        self_promote = client.post(
            f"/api/v1/admin/users/{target['user_id']}/role",
            json={"role": "admin"},
            headers=cust_headers,
        )
        assert self_promote.status_code == 403
