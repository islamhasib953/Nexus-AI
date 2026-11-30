"""Visible multi-agent collaboration: typed handoffs between five roles, stored as a run trace.

Roles: analyst (plan), retriever (knowledge), tool_user (policy-gated tools), responder (draft),
reviewer (checks the draft and may send it back). The security guard and the policy dispatcher
still sit on the path: tool calls go through `run_tool` (HITL gate) and the final text through
the output guard. Every handoff is secret-scrubbed and streamed as a `handoff` run event.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.agents.contracts import AgentProgress
from app.security.guard import scrub_object

ROLES = ("analyst", "retriever", "tool_user", "responder", "reviewer")
KINDS = (
    "plan",
    "tool_request",
    "tool_result",
    "evidence_request",
    "evidence",
    "draft",
    "revision_request",
    "approval",
    "final",
)
MAX_ROUNDS = 2
HANDOFF_EVENT = "handoff"

# Free Groq models by role when MODEL_PROVIDER=groq (settings can override per role).
GROQ_ROLE_DEFAULTS = {
    "analyst": "groq-qwen3.8-27b",
    "responder": "groq-gpt-oss-120b",
    "reviewer": "groq-gpt-oss-20b",
}
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def parse_role_models(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in (raw or "").split(","):
        role, _, model = item.partition("=")
        role, model = role.strip(), model.strip()
        if role in ROLES and model:
            out[role] = model
    return out


def role_model(settings: Any, role: str) -> str | None:
    """Model id preferred for a role, or None to use the router's default order."""
    configured = parse_role_models(getattr(settings, "agent_role_models", ""))
    if role in configured:
        return configured[role]
    if str(getattr(settings, "model_provider", "")).lower() == "groq":
        return GROQ_ROLE_DEFAULTS.get(role)
    return None


@dataclass
class Trace:
    handoffs: list[dict[str, Any]] = field(default_factory=list)
    progress: list[AgentProgress] = field(default_factory=list)

    def add(
        self,
        round_no: int,
        from_role: str,
        to_role: str,
        kind: str,
        summary: str,
        payload: dict[str, Any] | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        item = {
            "sequence": len(self.handoffs) + 1,
            "round": round_no,
            "from_role": from_role,
            "to_role": to_role,
            "kind": kind,
            "summary": str(scrub_object(summary))[:300],
            "payload": scrub_object(payload or {}),
            "model": model,
            "created_at": datetime.now(UTC).isoformat(),
        }
        self.handoffs.append(item)
        self.progress.append(
            AgentProgress(
                event_type=HANDOFF_EVENT, message=item["summary"], agent_id=from_role, data=item
            )
        )
        return item


def tool_policy(result: dict[str, Any]) -> dict[str, Any]:
    """Policy outcome of one tool result: auto | approval_required | denied | error."""
    data = result.get("data") if result.get("ok") else None
    if isinstance(data, dict) and data.get("status") == "approval_required":
        return {"policy": "approval_required", "approval_id": data.get("approval_id")}
    if not result.get("ok"):
        err = str(result.get("error") or "")
        return {"policy": "denied" if "Blocked by policy" in err else "error"}
    return {"policy": "auto"}


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUMBER_RE.findall(text)}


def review_draft(
    draft: str,
    *,
    prompt: str,
    arabic: bool,
    tool_results: list[dict[str, Any]],
    evidence_text: str,
    from_model: bool,
) -> dict[str, Any]:
    """Deterministic review. Template drafts are built from the data, so only model drafts are
    held to the grounding and language checks."""
    issues: list[str] = []
    if len(draft.strip()) < 2:
        issues.append("Draft is empty.")
    for r in tool_results:
        data = r.get("data") if r.get("ok") else None
        if (
            isinstance(data, dict)
            and data.get("status") == "approval_required"
            and data.get("message")
            and str(data["message"])[:60] not in draft
        ):
            issues.append(
                "Approval-required result must be stated exactly as the policy gate says."
            )
    if from_model and draft.strip():
        if arabic and not ARABIC_RE.search(draft):
            issues.append("User wrote Arabic; the answer must be in Arabic.")
        if not arabic and len(ARABIC_RE.findall(draft)) > len(draft) // 3:
            issues.append("User wrote English; the answer must be in English.")
        import json as _json

        known = _numbers(
            _json.dumps(tool_results, ensure_ascii=False, default=str) + evidence_text + prompt
        )
        unknown = sorted(n for n in _numbers(draft) if len(n) > 1 and n not in known)
        if unknown:
            issues.append("Numbers not found in data or knowledge: " + ", ".join(unknown[:5]))
    return {"verdict": "revise" if issues else "approve", "issues": issues}
