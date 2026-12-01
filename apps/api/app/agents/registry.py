from dataclasses import dataclass


@dataclass(frozen=True)
class AgentCapability:
    agent_id: str
    description: str
    allowed_workspaces: frozenset[str]
    allowed_sources: frozenset[str]
    allowed_tools: frozenset[str]
    max_iterations: int
    supported_tasks: tuple[str, ...] = ()
    exclusions: tuple[str, ...] = ()
    implementation_status: str = "bounded"
    required_integrations: tuple[str, ...] = ()
    system_instruction: str = ""
    failure_policy: str = "fail_closed"


class AgentRegistry:
    def __init__(self, capabilities: tuple[AgentCapability, ...] | None = None) -> None:
        values = capabilities or default_capabilities()
        if len({item.agent_id for item in values}) != len(values):
            raise ValueError("Agent capability IDs must be unique.")
        if any(not item.system_instruction.strip() for item in values):
            raise ValueError("Every agent must define a system instruction.")
        self._capabilities = {item.agent_id: item for item in values}

    def get(self, agent_id: str) -> AgentCapability:
        return self._capabilities[agent_id]

    def all(self) -> tuple[AgentCapability, ...]:
        return tuple(self._capabilities.values())

    def authorize(self, agent_id: str, workspace: str) -> AgentCapability:
        capability = self.get(agent_id)
        if workspace not in capability.allowed_workspaces:
            raise PermissionError(f"Agent {agent_id} is not allowed in workspace {workspace}.")
        return capability


def default_capabilities() -> tuple[AgentCapability, ...]:
    return (
        AgentCapability(
            "orchestrator",
            "Routes a request to one specialized agent.",
            frozenset({"internal", "customer"}),
            frozenset({"conversation"}),
            frozenset(),
            1,
            ("route requests",),
            ("execute business actions",),
            system_instruction=(
                "Route only to an authorized agent; never grant tools or permissions."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "knowledge-research",
            "Answers research and document-oriented questions.",
            frozenset({"internal", "customer"}),
            frozenset({"conversation", "approved_documents"}),
            frozenset(),
            2,
            ("research approved documents", "answer grounded questions"),
            ("invent unsupported company facts",),
            system_instruction=(
                "Answer only from authorized evidence and disclose insufficient evidence."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "analytics",
            "Performs bounded calculations and analytical summaries.",
            frozenset({"internal"}),
            frozenset({"conversation", "approved_metrics"}),
            frozenset(),
            2,
            ("bounded arithmetic", "approved metric summaries"),
            ("write to business systems",),
            system_instruction=(
                "Perform only bounded approved calculations; never invent metrics or data."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "general",
            "Handles direct conversational requests.",
            frozenset({"internal", "customer"}),
            frozenset({"conversation"}),
            frozenset(),
            1,
            ("general conversation",),
            ("access protected business data",),
            system_instruction=(
                "Handle direct conversation without accessing protected business data."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "data-engineering",
            "Explains data quality, pipelines, schemas, and bounded transformation tasks.",
            frozenset({"internal"}),
            frozenset({"conversation", "approved_documents", "approved_metrics"}),
            frozenset(),
            2,
            ("data quality", "pipeline design", "schema reasoning"),
            ("mutate production data", "run unapproved queries"),
            system_instruction=(
                "Provide bounded data-engineering guidance without mutating production data."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "crm",
            "Provides bounded CRM knowledge and workflow guidance; live CRM access is not "
            "configured.",
            frozenset({"internal"}),
            frozenset({"conversation", "approved_documents"}),
            frozenset({"support.create_ticket"}),
            2,
            ("CRM guidance", "account workflow explanation"),
            ("expose another tenant's customer data",),
            "bounded",
            ("crm",),
            "Use only authorized CRM knowledge until the approved CRM integration is configured.",
            "fail_closed",
        ),
        AgentCapability(
            "customer-support",
            "Provides customer-facing support grounded in authorized knowledge.",
            frozenset({"internal", "customer"}),
            frozenset({"conversation", "approved_documents"}),
            frozenset({"support.create_ticket"}),
            2,
            ("support answers", "troubleshooting", "escalation guidance"),
            ("promise refunds", "bypass approval policy"),
            system_instruction=(
                "Provide grounded support guidance and never bypass approval policy."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "customer-success",
            "Provides onboarding and adoption guidance from authorized customer knowledge.",
            frozenset({"internal", "customer"}),
            frozenset({"conversation", "approved_documents"}),
            frozenset(),
            2,
            ("onboarding", "adoption guidance", "success planning"),
            ("change account permissions",),
            system_instruction=(
                "Provide authorized onboarding guidance without changing account permissions."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "finance",
            "Provides internal finance explanations from approved policies and metrics.",
            frozenset({"internal"}),
            frozenset({"conversation", "approved_documents", "approved_metrics"}),
            frozenset(),
            2,
            ("finance policy", "budget explanation", "approved metric summaries"),
            ("execute payments", "expose financial data externally"),
            system_instruction=(
                "Explain approved finance policies without inventing balances or "
                "executing payments."
            ),
            failure_policy="fail_closed",
        ),
        AgentCapability(
            "customer-product",
            "Explains product capabilities and safe customer-facing usage.",
            frozenset({"internal", "customer"}),
            frozenset({"conversation", "approved_documents"}),
            frozenset(),
            2,
            ("product how-to", "feature explanation", "safe usage guidance"),
            ("change product configuration",),
            system_instruction=(
                "Answer from customer-approved product knowledge without exposing internal data."
            ),
            failure_policy="fail_closed",
        ),
    )
