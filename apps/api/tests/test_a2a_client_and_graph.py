from pathlib import Path
from unittest.mock import MagicMock

import pytest
from app.a2a.client import A2AClientError, A2AClientGateway
from app.a2a.contracts import A2ATask, A2ATaskStatus, TaskState
from app.agents.contracts import AgentRequest
from app.core.config import Settings
from app.main import create_app
from app.orchestration.graph import MultiAgentGraphOrchestrator


def test_a2a_client_gateway_validation_and_methods():
    # 1. Invalid scheme
    gw = A2AClientGateway()
    with pytest.raises(A2AClientError, match="Invalid endpoint URL scheme"):
        gw.fetch_agent_card("ftp://invalid-scheme")

    # 2. Not in allowed endpoints
    restricted_gw = A2AClientGateway(allowed_endpoints=frozenset({"allowed.com"}))
    with pytest.raises(A2AClientError, match="not in the allowed"):
        restricted_gw.fetch_agent_card("https://forbidden.com")

    # 3. Successful fetch_agent_card via mock client
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "protocol_version": "1.0.0",
        "name": "Remote CRM",
        "description": "Remote CRM Agent",
        "service_endpoint": "https://remote.test/api/v1/a2a",
        "skills": [],
    }
    mock_http_client = MagicMock()
    mock_http_client.get.return_value = mock_resp

    test_gw = A2AClientGateway(client=mock_http_client)
    card = test_gw.fetch_agent_card("https://remote.test")
    assert card.name == "Remote CRM"

    # 4. Successful send_task
    task_resp = MagicMock()
    task_resp.status_code = 200
    task_resp.json.return_value = {
        "jsonrpc": "2.0",
        "id": "t1",
        "result": {
            "id": "t1",
            "status": {"state": "COMPLETED", "message": "Done"},
            "output_messages": [
                {"role": "agent", "parts": [{"mode": "text", "content": "CRM Record Found"}]}
            ],
        },
    }
    mock_http_client.post.return_value = task_resp
    task = test_gw.send_task("https://remote.test/api/v1/a2a", "auth-token", "find account")
    assert task.id == "t1"
    assert task.status.state == TaskState.COMPLETED

    # 5. get_task and cancel_task
    get_task_res = test_gw.get_task("https://remote.test/api/v1/a2a", "auth-token", "t1")
    assert get_task_res.id == "t1"

    cancel_res = test_gw.cancel_task("https://remote.test/api/v1/a2a", "auth-token", "t1")
    assert cancel_res.id == "t1"


def test_langgraph_remote_agent_execution(tmp_path: Path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'orch.db'}"))
    orch = app.state.orchestrator

    mock_gw = MagicMock()
    mock_gw.send_task.return_value = A2ATask(
        id="rem-task-1",
        status=A2ATaskStatus(state=TaskState.COMPLETED, message="Remote CRM completed"),
        output_messages=[
            {"role": "agent", "parts": [{"mode": "text", "content": "Account balance is $500"}]}
        ],
    )

    remote_orch = MultiAgentGraphOrchestrator(
        orchestrator=orch,
        a2a_gateway=mock_gw,
        remote_agent_map={"crm": "https://remote-crm.internal/api/v1/a2a"},
    )

    with app.state.database.session_factory() as db:
        req = AgentRequest(
            prompt="Lookup CRM account details",
            organization_id="org-1",
            user_id="user-1",
            workspace="internal",
            conversation_id="conv-1",
            run_id="run-1",
        )
        res = remote_orch.execute(db, req)
        assert res.agent_id == "crm"
        assert "Account balance is $500" in res.content
        assert res.status.value == "completed"
