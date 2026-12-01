from pathlib import Path

from app.a2a.client import A2AClientGateway
from app.agents.contracts import AgentRequest
from app.core.config import Settings
from app.main import create_app
from app.orchestration.graph import MultiAgentGraphOrchestrator
from app.orchestration.state import LangGraphAgentState
from fastapi.testclient import TestClient


def test_langgraph_multiagent_orchestration_flow(tmp_path: Path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'orchestration.db'}"))
    with TestClient(app):
        # Get active orchestrator
        orch = app.state.orchestrator
        graph_orch = MultiAgentGraphOrchestrator(orchestrator=orch)

        # 1. Test state graph compilation
        assert graph_orch.graph is not None

        # 2. Invoke local knowledge request via graph orchestrator
        with app.state.database.session_factory() as db:
            req = AgentRequest(
                prompt="What is the company document policy?",
                organization_id="org-1",
                user_id="user-1",
                workspace="internal",
                conversation_id="conv-1",
                run_id="run-1",
            )
            response = graph_orch.execute(db, req)
            assert response.agent_id == "knowledge-research"
            assert response.status.value == "completed"
            assert len(response.progress) >= 1

        # 3. Test Remote A2A routing branch in LangGraph
        mock_gateway = A2AClientGateway()
        remote_orch = MultiAgentGraphOrchestrator(
            orchestrator=orch,
            a2a_gateway=mock_gateway,
            remote_agent_map={"crm": "https://remote-crm.internal/api/v1/a2a"},
        )
        # Classify CRM prompt
        test_state = LangGraphAgentState(
            prompt="Lookup customer account crm details",
            organization_id="org-1",
            user_id="user-1",
            workspace="internal",
            conversation_id="conv-2",
            run_id="run-2",
        )
        route_res = remote_orch._node_classify_and_route(test_state)
        assert route_res["route_type"] == "remote_a2a"
        assert route_res["target_agent"] == "crm"
        assert route_res["remote_endpoint"] == "https://remote-crm.internal/api/v1/a2a"
