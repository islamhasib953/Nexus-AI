import json
import uuid
from typing import Any

from sqlalchemy import DateTime, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.a2a.contracts import (
    A2AArtifact,
    A2AMessage,
    A2ATask,
    A2ATaskStatus,
    AgentCard,
    AgentSkill,
    TaskState,
)
from app.agents.contracts import AgentRequest
from app.agents.orchestrator import Orchestrator
from app.core.auth import Principal
from app.persistence.database import Base
from app.persistence.models import datetime, utcnow


class A2ATaskModel(Base):
    __tablename__ = "a2a_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(String(80), index=True)
    requester_id: Mapped[str] = mapped_column(String(80), index=True)
    context_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    agent_id: Mapped[str] = mapped_column(String(80), index=True)
    state: Mapped[str] = mapped_column(String(32), default=TaskState.SUBMITTED.value, index=True)
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_messages_json: Mapped[str] = mapped_column(Text, default="[]")
    output_messages_json: Mapped[str] = mapped_column(Text, default="[]")
    artifacts_json: Mapped[str] = mapped_column(Text, default="[]")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


MAX_A2A_PROMPT = 10000


class A2AServer:
    def __init__(self, orchestrator: Orchestrator, base_url: str = "") -> None:
        self.orchestrator = orchestrator
        self.base_url = base_url.rstrip("/")

    def _known_agent(self, agent_id: str) -> bool:
        try:
            self.orchestrator.registry.get(agent_id)
        except KeyError:
            return False
        return True

    def get_agent_card(self, agent_id: str = "orchestrator") -> AgentCard:
        endpoint = f"{self.base_url}/api/v1/a2a" if self.base_url else "/api/v1/a2a"
        if agent_id == "orchestrator":
            return AgentCard(
                name="Nexus-AI Orchestrator",
                description="Enterprise Multi-Agent Workspace Orchestrator.",
                service_endpoint=endpoint,
                skills=[
                    AgentSkill(
                        id="route",
                        name="Route and Solve",
                        description="Routes questions to specialized agents and executes RAG.",
                        tags=["rag", "knowledge", "enterprise", "tools"],
                    )
                ],
            )
        capability = self.orchestrator.registry.get(agent_id)
        return AgentCard(
            name=f"Nexus-AI {capability.agent_id.title()}",
            description=capability.description,
            service_endpoint=f"{endpoint}/{agent_id}",
            skills=[
                AgentSkill(
                    id=task,
                    name=task,
                    description=f"Supports {task} under enterprise policy.",
                    tags=["nexus-ai", agent_id],
                )
                for task in capability.supported_tasks
            ],
            metadata={
                "allowed_workspaces": sorted(capability.allowed_workspaces),
                "implementation_status": capability.implementation_status,
                "exclusions": list(capability.exclusions),
            },
        )

    def send_task(
        self,
        db: Session,
        principal: Principal,
        params: dict[str, Any],
    ) -> A2ATask:
        message = params.get("message") or {}
        parts = message.get("parts") or []
        prompt = ""
        for part in parts:
            if isinstance(part, dict) and part.get("mode") == "text":
                prompt += part.get("content", "") + "\n"
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("A2A message must contain text content in parts.")

        if len(prompt) > MAX_A2A_PROMPT:
            raise ValueError(f"Message too long: the limit is {MAX_A2A_PROMPT} characters.")
        task_id = params.get("id") or str(uuid.uuid4())
        if not isinstance(task_id, str) or not 0 < len(task_id) <= 36:
            raise ValueError("Task id must be a string of 1 to 36 characters.")
        if db.get(A2ATaskModel, task_id) is not None:
            raise ValueError("Task id is already in use.")
        context_id = params.get("context_id") or str(uuid.uuid4())
        agent_id = params.get("agent_id") or "orchestrator"
        if not isinstance(agent_id, str) or (
            agent_id != "orchestrator" and not self._known_agent(agent_id)
        ):
            raise ValueError("Unknown agent_id. Use GET /api/v1/a2a/agents to list agents.")

        task_model = A2ATaskModel(
            id=task_id,
            organization_id=principal.organization_id,
            requester_id=principal.user_id,
            context_id=context_id,
            agent_id=agent_id,
            state=TaskState.WORKING.value,
            status_message="Processing request",
            input_messages_json=json.dumps([message]),
            output_messages_json="[]",
            artifacts_json="[]",
            metadata_json=json.dumps(params.get("metadata") or {}),
        )
        db.add(task_model)
        db.flush()

        agent_req = AgentRequest(
            prompt=prompt,
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            workspace=principal.workspace,
            conversation_id=context_id,
            run_id=task_id,
            role=principal.role,
        )

        try:
            agent_resp = self.orchestrator.execute(db, agent_req)
            task_model.state = TaskState.COMPLETED.value
            task_model.status_message = agent_resp.summary

            out_msg = {
                "role": "agent",
                "parts": [{"mode": "text", "content": agent_resp.content}],
                "metadata": {
                    "agent_id": agent_resp.agent_id,
                    "input_tokens": agent_resp.input_tokens,
                    "output_tokens": agent_resp.output_tokens,
                    "limitations": agent_resp.limitations,
                },
            }
            task_model.output_messages_json = json.dumps([out_msg])

            artifacts = []
            if agent_resp.data_sources:
                artifacts.append(
                    {
                        "id": str(uuid.uuid4()),
                        "name": "data_sources",
                        "mime_type": "application/json",
                        "parts": [{"mode": "text", "content": json.dumps(agent_resp.data_sources)}],
                    }
                )
            task_model.artifacts_json = json.dumps(artifacts)

        except Exception as e:
            task_model.state = TaskState.FAILED.value
            task_model.status_message = str(e)
            msg = f"Task failed: {str(e)}"
            task_model.output_messages_json = json.dumps(
                [{"role": "agent", "parts": [{"mode": "text", "content": msg}]}]
            )

        db.commit()
        db.refresh(task_model)
        return self._to_pydantic_task(task_model)

    def get_task(
        self,
        db: Session,
        principal: Principal,
        task_id: str,
    ) -> A2ATask | None:
        task_model = db.scalar(
            select(A2ATaskModel).where(
                A2ATaskModel.id == task_id,
                A2ATaskModel.organization_id == principal.organization_id,
                A2ATaskModel.requester_id == principal.user_id,
            )
        )
        if not task_model:
            return None
        return self._to_pydantic_task(task_model)

    def cancel_task(
        self,
        db: Session,
        principal: Principal,
        task_id: str,
    ) -> A2ATask | None:
        task_model = db.scalar(
            select(A2ATaskModel).where(
                A2ATaskModel.id == task_id,
                A2ATaskModel.organization_id == principal.organization_id,
                A2ATaskModel.requester_id == principal.user_id,
            )
        )
        if not task_model:
            return None
        if task_model.state in (
            TaskState.COMPLETED.value,
            TaskState.FAILED.value,
            TaskState.CANCELED.value,
            TaskState.REJECTED.value,
        ):
            return self._to_pydantic_task(task_model)

        task_model.state = TaskState.CANCELED.value
        task_model.status_message = "Task canceled by user."
        db.commit()
        db.refresh(task_model)
        return self._to_pydantic_task(task_model)

    @staticmethod
    def _to_pydantic_task(m: A2ATaskModel) -> A2ATask:
        in_msgs = [A2AMessage(**x) for x in json.loads(m.input_messages_json or "[]")]
        out_msgs = [A2AMessage(**x) for x in json.loads(m.output_messages_json or "[]")]
        artifacts = [A2AArtifact(**x) for x in json.loads(m.artifacts_json or "[]")]
        return A2ATask(
            id=m.id,
            context_id=m.context_id,
            status=A2ATaskStatus(
                state=TaskState(m.state),
                message=m.status_message,
            ),
            input_messages=in_msgs,
            output_messages=out_msgs,
            artifacts=artifacts,
            metadata=json.loads(m.metadata_json or "{}"),
        )
