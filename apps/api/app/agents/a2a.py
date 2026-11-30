"""Agent-to-agent (A2A) messaging: agent cards, task messages and an in-process bus.

Shapes follow the A2A convention (agent card, task, message with parts) so agents can later be
moved behind HTTP without changing their contracts. Every message is scrubbed for secrets before
it is stored or streamed to the UI.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from app.security.guard import scrub_object


@dataclass(frozen=True)
class AgentCard:
    agent_id: str
    name: str
    description: str
    skills: tuple[str, ...]


@dataclass
class A2AMessage:
    sender: str
    recipient: str
    kind: str  # "task" | "result" | "error"
    parts: dict[str, Any]
    task_id: str = ""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def public(self, limit: int = 400) -> str:
        """Short, secret-free summary suitable for the user-visible activity trail."""
        text = json.dumps(scrub_object(self.parts), ensure_ascii=False, default=str)
        return text if len(text) <= limit else text[: limit - 1] + "…"


class A2AAgent(Protocol):
    card: AgentCard

    def handle(self, message: A2AMessage, context: Any) -> A2AMessage: ...


class A2ABus:
    def __init__(self) -> None:
        self.agents: dict[str, A2AAgent] = {}
        self.log: list[A2AMessage] = []

    def register(self, agent: A2AAgent) -> None:
        self.agents[agent.card.agent_id] = agent

    def cards(self) -> list[AgentCard]:
        return [a.card for a in self.agents.values()]

    def send(self, message: A2AMessage, context: Any) -> A2AMessage:
        recipient = self.agents.get(message.recipient)
        if recipient is None:
            raise KeyError(f"Unknown agent: {message.recipient}")
        self.log.append(message)
        reply = recipient.handle(message, context)
        self.log.append(reply)
        return reply
