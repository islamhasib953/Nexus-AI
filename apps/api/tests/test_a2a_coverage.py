from pathlib import Path

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'a2a2.db'}")))


def auth(client: TestClient, profile: str = "internal") -> dict[str, str]:
    token = client.post("/api/v1/auth/dev/session", json={"profile": profile}).json()[
        "access_token"
    ]
    return {"Authorization": f"Bearer {token}"}


def test_a2a_server_edge_cases_and_coverage(tmp_path: Path):
    with make_client(tmp_path) as client:
        headers = auth(client, "internal")

        # 1. Non-existent specific agent card
        res_card = client.get("/api/v1/a2a/unknown-agent/.well-known/agent.json")
        assert res_card.status_code == 404

        # 2. Empty prompt / invalid parts
        res_empty = client.post(
            "/api/v1/a2a",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tasks/send",
                "params": {"message": {"role": "user", "parts": []}},
            },
        )
        assert res_empty.status_code == 400

        # 3. Missing ID in get task
        res_missing_id = client.post(
            "/api/v1/a2a",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tasks/get", "params": {}},
        )
        assert res_missing_id.status_code == 400

        # 4. Missing ID in cancel task
        res_missing_cancel = client.post(
            "/api/v1/a2a",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 3, "method": "tasks/cancel", "params": {}},
        )
        assert res_missing_cancel.status_code == 400

        # 5. tasks/sendSubscribe method execution
        res_sub = client.post(
            "/api/v1/a2a",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tasks/sendSubscribe",
                "params": {
                    "id": "sub-1",
                    "message": {"role": "user", "parts": [{"mode": "text", "content": "hello"}]},
                },
            },
        )
        assert res_sub.status_code == 200

        # 6. Cancel non-existent task
        res_cancel_404 = client.post(
            "/api/v1/a2a",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tasks/cancel",
                "params": {"id": "does-not-exist"},
            },
        )
        assert res_cancel_404.status_code == 404
