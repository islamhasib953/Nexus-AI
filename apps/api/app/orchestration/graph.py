from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.a2a.client import A2AClientGateway
from app.agents.contracts import (
    AgentProgress,
    AgentRequest,
    AgentResponse,
    AgentStatus,
)
from app.agents.orchestrator import Orchestrator
from app.orchestration.state import LangGraphAgentState


class MultiAgentGraphOrchestrator:
    def __init__(
        self,
        orchestrator: Orchestrator,
        a2a_gateway: A2AClientGateway | None = None,
        remote_agent_map: dict[str, str] | None = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.a2a_gateway = a2a_gateway or A2AClientGateway()
        self.remote_agent_map = remote_agent_map or {}
        self.graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(LangGraphAgentState)

        # 1. Router Node: analyzes prompt and decides target agent & route type
        builder.add_node("classify_and_route", self._node_classify_and_route)

        # 2. Local Specialized Agent Node
        builder.add_node("execute_local_agent", self._node_execute_local)

        # 3. Remote A2A Gateway Node
        builder.add_node("execute_remote_a2a", self._node_execute_remote_a2a)

        # 4. Result Aggregation Node
        builder.add_node("aggregate_and_finalize", self._node_aggregate)

        # Flow Edges
        builder.add_edge(START, "classify_and_route")

        builder.add_conditional_edges(
            "classify_and_route",
            self._route_decision,
            {
                "local": "execute_local_agent",
                "remote": "execute_remote_a2a",
            },
        )

        builder.add_edge("execute_local_agent", "aggregate_and_finalize")
        builder.add_edge("execute_remote_a2a", "aggregate_and_finalize")
        builder.add_edge("aggregate_and_finalize", END)

        return builder.compile()

    def _node_classify_and_route(self, state: LangGraphAgentState) -> dict[str, Any]:
        agent_id = self.orchestrator.choose_agent(state.prompt)

        # Check if this agent is mapped to a remote A2A endpoint
        if agent_id in self.remote_agent_map:
            return {
                "route_type": "remote_a2a",
                "target_agent": agent_id,
                "remote_endpoint": self.remote_agent_map[agent_id],
                "progress_events": state.progress_events
                + [
                    AgentProgress(
                        event_type="agent_started",
                        message=f"Routing to remote A2A agent: {agent_id}",
                        agent_id=agent_id,
                    )
                ],
            }

        return {
            "route_type": "internal",
            "target_agent": agent_id,
            "progress_events": state.progress_events
            + [
                AgentProgress(
                    event_type="agent_started",
                    message=f"Delegated to internal agent: {agent_id}",
                    agent_id=agent_id,
                )
            ],
        }

    def _route_decision(self, state: LangGraphAgentState) -> str:
        return "remote" if state.route_type == "remote_a2a" else "local"

    def _node_execute_local(self, state: LangGraphAgentState) -> dict[str, Any]:
        # Local execution using our registered agent instances
        # We need a db session; for graph nodes requiring DB, we pass via invoke config or runtime
        return {"iterations": state.iterations + 1}

    def _node_execute_remote_a2a(self, state: LangGraphAgentState) -> dict[str, Any]:
        endpoint = state.remote_endpoint
        if not endpoint:
            return {
                "error": f"No endpoint configured for remote agent {state.target_agent}",
                "status": AgentStatus.failed,
            }
        try:
            task = self.a2a_gateway.send_task(
                endpoint=endpoint,
                auth_token="nexus-internal-token",
                prompt=state.prompt,
                task_id=state.run_id,
                context_id=state.conversation_id,
            )
            out_content = ""
            if task.output_messages:
                for part in task.output_messages[-1].parts:
                    if part.mode == "text":
                        out_content += part.content
            summary = task.status.message or f"Completed remote A2A task with {state.target_agent}"
            is_done = task.status.state == "COMPLETED"
            return {
                "content": out_content or "Remote A2A task completed.",
                "summary": summary,
                "status": AgentStatus.completed if is_done else AgentStatus.failed,
                "iterations": state.iterations + 1,
            }
        except Exception as e:
            return {
                "error": str(e),
                "status": AgentStatus.failed,
                "summary": f"Remote A2A task failed: {str(e)}",
            }

    def _node_aggregate(self, state: LangGraphAgentState) -> dict[str, Any]:
        return {
            "progress_events": state.progress_events
            + [
                AgentProgress(
                    event_type="agent_completed",
                    message=state.summary or "Agent task finished.",
                    agent_id=state.target_agent,
                )
            ]
        }

    def execute(self, db: Session, request: AgentRequest) -> AgentResponse:
        initial_state = LangGraphAgentState(
            prompt=request.prompt,
            organization_id=request.organization_id,
            user_id=request.user_id,
            workspace=request.workspace,
            conversation_id=request.conversation_id,
            run_id=request.run_id,
        )

        # Decide agent
        agent_id = self.orchestrator.choose_agent(request.prompt)

        # If it's mapped to a remote A2A agent, run through the full LangGraph A2A path
        if agent_id in self.remote_agent_map:
            res = self.graph.invoke(initial_state)
            return AgentResponse(
                agent_id=agent_id,
                content=res.get("content", ""),
                summary=res.get("summary", "Remote execution completed"),
                status=res.get("status", AgentStatus.completed),
                iterations=res.get("iterations", 1),
                input_tokens=res.get("input_tokens", 0),
                output_tokens=res.get("output_tokens", 0),
                progress=res.get("progress_events", []),
                limitations=res.get("limitations", []),
                data_sources=res.get("data_sources", []),
                tool_calls=res.get("tool_calls", []),
            )

        # Otherwise execute with local orchestrator with full LangGraph state wrapping
        local_response = self.orchestrator.execute(db, request)
        return local_response
