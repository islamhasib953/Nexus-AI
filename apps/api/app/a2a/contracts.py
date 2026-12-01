from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class TaskState(StrEnum):
    SUBMITTED = "SUBMITTED"
    WORKING = "WORKING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"
    INPUT_REQUIRED = "INPUT_REQUIRED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    REJECTED = "REJECTED"


class AgentSkill(BaseModel):
    id: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    input_modes: list[str] = Field(default_factory=lambda: ["text"])
    output_modes: list[str] = Field(default_factory=lambda: ["text"])


class AgentSecurityScheme(BaseModel):
    type: str = "http"
    scheme: str = "bearer"
    bearer_format: str = "JWT"
    description: str = "Bearer token containing tenant identity"


class AgentCard(BaseModel):
    protocol_version: str = "1.0.0"
    name: str
    description: str
    version: str = "1.0.0"
    service_endpoint: str
    provider: str = "Nexus-AI"
    documentation_url: str = ""
    skills: list[AgentSkill] = Field(default_factory=list)
    input_modes: list[str] = Field(default_factory=lambda: ["text"])
    output_modes: list[str] = Field(default_factory=lambda: ["text"])
    streaming_supported: bool = True
    push_notifications: bool = False
    security_schemes: dict[str, AgentSecurityScheme] = Field(
        default_factory=lambda: {"bearerAuth": AgentSecurityScheme()}
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


class A2APart(BaseModel):
    mode: str = "text"
    content: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class A2AMessage(BaseModel):
    role: str
    parts: list[A2APart] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class A2AArtifact(BaseModel):
    id: str
    name: str
    mime_type: str = "text/plain"
    parts: list[A2APart] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class A2ATaskStatus(BaseModel):
    state: TaskState
    message: str | None = None
    progress: float | None = None
    estimated_remaining_seconds: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class A2ATask(BaseModel):
    id: str
    context_id: str | None = None
    status: A2ATaskStatus
    input_messages: list[A2AMessage] = Field(default_factory=list)
    output_messages: list[A2AMessage] = Field(default_factory=list)
    artifacts: list[A2AArtifact] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class JSONRPCRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int
    method: str
    params: dict[str, Any] = Field(default_factory=dict)


class JSONRPCError(BaseModel):
    code: int
    message: str
    data: Any | None = None


class JSONRPCResponse(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int | None = None
    result: Any | None = None
    error: JSONRPCError | None = None
