import math
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.contracts import AgentProgress, AgentRequest, AgentResponse
from app.agents.registry import AgentCapability
from app.persistence.models import TeamMember
from app.routing.smart_router import SmartRequestRouter


class KnowledgeResearchAgent(BaseAgent):
    agent_id = "knowledge-research"

    def __init__(self, router: SmartRequestRouter, documents=None) -> None:
        self.router = router
        self.documents = documents

    def execute(
        self, db: Session, request: AgentRequest, capability: AgentCapability
    ) -> AgentResponse:
        citations = ()
        evidence_context = ""
        if self.documents is not None:
            retrieval = self.documents.search(
                db,
                organization_id=request.organization_id,
                user_id=request.user_id,
                workspace=request.workspace,
                query=request.prompt,
                conversation_id=request.conversation_id,
                is_external_user=request.workspace == "customer",
                team_ids=set(
                    db.scalars(
                        select(TeamMember.team_id).where(TeamMember.user_id == request.user_id)
                    ).all()
                ),
            )
            citations = retrieval.evidence
            if retrieval.supported:
                evidence_context = f"\nAuthorized evidence:\n{retrieval.prompt_context()}"
        result, _, _, _ = self.router.complete(
            db,
            organization_id=request.organization_id,
            owner_id=request.user_id,
            workspace=request.workspace,
            conversation_id=request.conversation_id,
            run_id=request.run_id,
            prompt=request.prompt + evidence_context,
        )
        if citations:
            source_lines = "\n".join(
                f"- [{index}] {citation.title} "
                f"(document {citation.document_id}, chunk {citation.chunk_index})"
                for index, citation in enumerate(citations, 1)
            )
            content = f"{result.content}\n\nSources:\n{source_lines}"
        elif self.agent_id != "general":
            content = (
                f"{result.content}\n\nNo authorized source supports a company-specific answer."
            )
        else:
            content = result.content
        return AgentResponse(
            agent_id=self.agent_id,
            content=content,
            summary="Knowledge research response prepared with authorized citations."
            if citations
            else (
                "General response prepared."
                if self.agent_id == "general"
                else "Knowledge research found insufficient authorized evidence."
            ),
            iterations=1,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            progress=[
                AgentProgress(
                    event_type="agent_progress",
                    message="Research response prepared.",
                    agent_id=self.agent_id,
                )
            ],
        )


class GeneralAgent(KnowledgeResearchAgent):
    agent_id = "general"


class AnalyticsAgent(BaseAgent):
    agent_id = "analytics"
    expression = re.compile(
        r"(?<![\w.])(?P<a>-?\d+(?:\.\d+)?)\s*(?P<op>[+\-*/])\s*(?P<b>-?\d+(?:\.\d+)?)(?![\w.])"
    )
    max_operand = 1_000_000_000_000

    def execute(
        self, db: Session, request: AgentRequest, capability: AgentCapability
    ) -> AgentResponse:
        matches = list(self.expression.finditer(request.prompt))
        if len(matches) != 1:
            raise ValueError("Analytics request must contain one bounded arithmetic expression.")
        match = matches[0]
        left = float(match.group("a"))
        right = float(match.group("b"))
        if (
            not math.isfinite(left)
            or not math.isfinite(right)
            or abs(left) > self.max_operand
            or abs(right) > self.max_operand
        ):
            raise ValueError("Analytics operands exceed the bounded calculation limit.")
        operation = match.group("op")
        if operation == "+":
            answer = left + right
        elif operation == "-":
            answer = left - right
        elif operation == "*":
            answer = left * right
        elif right != 0:
            answer = left / right
        else:
            raise ValueError("Division by zero is not allowed.")
        if not math.isfinite(answer) or abs(answer) > self.max_operand:
            raise ValueError("Analytics result exceeds the bounded calculation limit.")
        rendered = str(int(answer)) if answer.is_integer() else str(answer)
        return AgentResponse(
            agent_id=self.agent_id,
            content=f"Analytics result: {rendered}",
            summary="Bounded arithmetic calculation completed.",
            iterations=1,
            input_tokens=0,
            output_tokens=0,
            progress=[
                AgentProgress(
                    event_type="agent_progress",
                    message="Calculation validated.",
                    agent_id=self.agent_id,
                )
            ],
        )


class DomainAgent(KnowledgeResearchAgent):
    """Honest bounded knowledge behavior until an approved domain integration exists."""

    def __init__(self, agent_id: str, router: SmartRequestRouter, documents=None) -> None:
        super().__init__(router, documents)
        self.agent_id = agent_id

    def execute(
        self, db: Session, request: AgentRequest, capability: AgentCapability
    ) -> AgentResponse:
        response = super().execute(db, request, capability)
        response.agent_id = self.agent_id
        limitation = (
            f"{self.agent_id} has no approved external system integration in this environment; "
            "the result is limited to authorized conversation/document knowledge."
        )
        response.summary = f"{self.agent_id} returned a bounded knowledge workflow."
        response.limitations.append(limitation)
        response.content += f"\n\nLimitation: {limitation}"
        for progress in response.progress:
            progress.agent_id = self.agent_id
        return response


class DataEngineeringAgent(DomainAgent):
    def __init__(self, router: SmartRequestRouter, documents=None) -> None:
        super().__init__("data-engineering", router, documents)


class CRMAgent(DomainAgent):
    def __init__(self, router: SmartRequestRouter, documents=None) -> None:
        super().__init__("crm", router, documents)


class CustomerSupportAgent(DomainAgent):
    def __init__(self, router: SmartRequestRouter, documents=None) -> None:
        super().__init__("customer-support", router, documents)


class CustomerSuccessAgent(DomainAgent):
    def __init__(self, router: SmartRequestRouter, documents=None) -> None:
        super().__init__("customer-success", router, documents)


class FinanceAgent(DomainAgent):
    def __init__(self, router: SmartRequestRouter, documents=None) -> None:
        super().__init__("finance", router, documents)


class CustomerProductAgent(DomainAgent):
    def __init__(self, router: SmartRequestRouter, documents=None) -> None:
        super().__init__("customer-product", router, documents)
