from pathlib import Path

from app.a2a.contracts import TaskState
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'a2a.db'}")))


def auth(client: TestClient, profile: str = "internal") -> dict[str, str]:
    token = client.post("/api/v1/auth/dev/session", json={"profile": profile}).json()[
        "access_token"
    ]
    return {"Authorization": f"Bearer {token}"}


def test_agent_card_discovery(tmp_path: Path):
    with make_client(tmp_path) as client:
        # 1. Main well-known agent card
        res = client.get("/.well-known/agent.json")
        assert res.status_code == 200
        card = res.json()
        assert card["protocol_version"] == "1.0.0"
        assert card["name"] == "Nexus-AI Orchestrator"
        assert len(card["skills"]) >= 1

        # 2. Specific specialized agent card
        res_spec = client.get("/api/v1/a2a/knowledge-research/.well-known/agent.json")
        assert res_spec.status_code == 200
        spec_card = res_spec.json()
        assert "Knowledge-Research" in spec_card["name"]


def test_a2a_send_get_and_cancel_task_lifecycle(tmp_path: Path):
    with make_client(tmp_path) as client:
        headers = auth(client, "internal")

        # 1. Send task
        rpc_payload = {
            "jsonrpc": "2.0",
            "id": "req-1",
            "method": "tasks/send",
            "params": {
                "id": "task-test-1",
                "message": {
                    "role": "user",
                    "parts": [{"mode": "text", "content": "What is the policy?"}],
                },
            },
        }
        res = client.post("/api/v1/a2a", headers=headers, json=rpc_payload)
        assert res.status_code == 200
        body = res.json()
        assert body["id"] == "req-1"
        assert "result" in body
        task = body["result"]
        assert task["id"] == "task-test-1"
        assert task["status"]["state"] == TaskState.COMPLETED.value
        assert len(task["output_messages"]) >= 1

        # 2. Get task
        get_payload = {
            "jsonrpc": "2.0",
            "id": "req-2",
            "method": "tasks/get",
            "params": {"id": "task-test-1"},
        }
        res_get = client.post("/api/v1/a2a", headers=headers, json=get_payload)
        assert res_get.status_code == 200
        get_body = res_get.json()
        assert get_body["result"]["id"] == "task-test-1"
        assert get_body["result"]["status"]["state"] == TaskState.COMPLETED.value

        # 3. Cancel task
        cancel_payload = {
            "jsonrpc": "2.0",
            "id": "req-3",
            "method": "tasks/cancel",
            "params": {"id": "task-test-1"},
        }
        res_cancel = client.post("/api/v1/a2a", headers=headers, json=cancel_payload)
        assert res_cancel.status_code == 200
        cancel_body = res_cancel.json()
        # Already completed, remains completed or returned gracefully
        assert cancel_body["result"]["id"] == "task-test-1"


def test_a2a_invalid_requests_and_isolation(tmp_path: Path):
    with make_client(tmp_path) as client:
        headers = auth(client, "internal")

        # Missing method
        res = client.post("/api/v1/a2a", headers=headers, json={"jsonrpc": "2.0", "id": 10})
        assert res.status_code == 400
        assert res.json()["error"]["code"] == -32600

        # Unknown method
        res_unknown = client.post(
            "/api/v1/a2a",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 11, "method": "unsupported/method"},
        )
        assert res_unknown.status_code == 404
        assert res_unknown.json()["error"]["code"] == -32601

        # Missing task
        res_not_found = client.post(
            "/api/v1/a2a",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tasks/get",
                "params": {"id": "non-existent"},
            },
        )
        assert res_not_found.status_code == 404
        assert res_not_found.json()["error"]["code"] == -32004
