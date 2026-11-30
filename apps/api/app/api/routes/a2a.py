"""Public A2A discovery: the cards describing each cooperating agent."""

from dataclasses import asdict

from fastapi import APIRouter

from app.agents.pipeline import AnalyzerAgent, DataAgent, GuardAgent, KnowledgeAgent, WriterAgent

router = APIRouter(prefix="/api/v1/a2a", tags=["a2a"])

_AGENTS = (GuardAgent, AnalyzerAgent, DataAgent, KnowledgeAgent, WriterAgent)


@router.get("/agents")
async def list_agent_cards() -> dict[str, object]:
    items = [{**asdict(cls.card), "skills": list(cls.card.skills)} for cls in _AGENTS]
    return {"protocol": "a2a-lite", "flow": [c["agent_id"] for c in items], "items": items}
