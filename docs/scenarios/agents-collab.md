# Agent collaboration (visible handoffs)

Roles: analyst, retriever, tool_user, responder, reviewer. Each passes a typed handoff
(`plan, tool_request, tool_result, evidence_request, evidence, draft, revision_request, approval, final`)
to the next. The reviewer checks the draft (empty, language, numbers not in data, policy-gate wording)
and can send it back to the responder; at most 2 rounds, then the rule-based draft is released.
Tools still run through `run_tool` (HITL policy gate); the final text still goes through the output guard.

- Trace: `GET /api/v1/runs/{id}/trace` (owner only). Same items stream as SSE `handoff` events.
- Stored as `run_events` rows of type `handoff` (no new table).
- Models per role: `AGENT_ROLE_MODELS="analyst=groq-qwen3.8-27b,reviewer=groq-gpt-oss-20b"`.
  With `MODEL_PROVIDER=groq` defaults are analyst qwen, responder gpt-oss-120b, reviewer gpt-oss-20b
  (free models only). Mock provider in tests: roles are rule-based, `model` is null.
- Handoff payloads never echo the user's prompt (kept out of the stream on purpose).
