"""A2A tasks belong to the user who sent them; ids cannot be hijacked or reused."""

from pathlib import Path

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'own.db'}")))


def auth(client: TestClient, profile: str) -> dict[str, str]:
    token = client.post("/api/v1/auth/dev/session", json={"profile": profile}).json()[
        "access_token"
    ]
    return {"Authorization": f"Bearer {token}"}


def rpc(client: TestClient, headers: dict[str, str], method: str, params: dict):
    return client.post(
        "/api/v1/a2a",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


def send(client: TestClient, headers: dict[str, str], task_id: str):
    message = {"role": "user", "parts": [{"mode": "text", "content": "What is the policy?"}]}
    return rpc(client, headers, "tasks/send", {"id": task_id, "message": message})


def test_other_user_cannot_read_or_cancel_a_task(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        owner, other = auth(client, "internal"), auth(client, "other")
        assert send(client, owner, "own-1").status_code == 200
        assert rpc(client, owner, "tasks/get", {"id": "own-1"}).status_code == 200
        assert rpc(client, other, "tasks/get", {"id": "own-1"}).status_code == 404
        assert rpc(client, other, "tasks/cancel", {"id": "own-1"}).status_code == 404


def test_task_id_cannot_be_reused_or_overlong(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        owner, other = auth(client, "internal"), auth(client, "other")
        assert send(client, owner, "dup-1").status_code == 200
        again = send(client, other, "dup-1")
        assert again.status_code == 400
        assert "already in use" in again.json()["error"]["message"]
        assert send(client, owner, "x" * 50).status_code == 400
        # the original task is untouched
        assert rpc(client, owner, "tasks/get", {"id": "dup-1"}).status_code == 200
