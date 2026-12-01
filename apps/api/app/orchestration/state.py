from typing import Literal

from pydantic import BaseModel, Field

from app.agents.contracts import AgentProgress, AgentStatus


class LangGraphAgentState(BaseModel):
    # Context & Request attributes
    prompt: str
    organization_id: str
    user_id: str
    workspace: str
    conversation_id: str
    run_id: str

    # Routing & Flow
    route_type: Literal["internal", "remote_a2a"] = "internal"
    target_agent: str = "orchestrator"
    remote_endpoint: str | None = None

    # Intermediate execution artifacts
    iterations: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    progress_events: list[AgentProgress] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    data_sources: list[str] = Field(default_factory=list)
    tool_calls: list[str] = Field(default_factory=list)

    # Final Outcome
    content: str = ""
    summary: str = ""
    status: AgentStatus = AgentStatus.running
    error: str | None = None
