# Phase 7 — Specialized Agents and Workflow Orchestration

Date: 2026-10-19

## Agent capability matrix

| Agent | Actual capability | Data sources | Tools | Workspace | Status | Missing integration |
|---|---|---|---|---|---|---|
| `orchestrator` | Deterministic single-agent delegation | conversation | none | internal/customer | bounded | durable multi-node graph worker |
| `knowledge-research` | Authorized document retrieval, grounded model answer, citations | conversation, approved documents | none | internal/customer | implemented locally | production embedding/vector runtime |
| `analytics` | Bounded arithmetic only | conversation | none | internal | bounded | approved tenant-scoped dataset/query contract |
| `data-engineering` | Bounded pipeline/schema/data-quality guidance from authorized knowledge | conversation, approved docs/metrics | none | internal | bounded | real data platform integration |
| `crm` | CRM guidance from authorized knowledge; no live record access | conversation, approved docs | support ticket is registry metadata only | internal | bounded | approved CRM API and record-level permissions |
| `customer-support` | Grounded support guidance and escalation wording | conversation, approved docs | support ticket capability | internal/customer | bounded | verified support provider and customer context |
| `customer-success` | Authorized onboarding/adoption guidance | conversation, approved docs | none | internal/customer | bounded | customer telemetry/adoption data |
| `finance` | Finance policy/approved metric explanation | conversation, approved docs/metrics | none | internal | bounded | authorized finance dataset and Decimal-safe workflows |
| `customer-product` | Customer-approved product guidance | conversation, approved docs | none | internal/customer | bounded | curated public/customer documentation source |

## Contract and orchestration controls

- `AgentRequest` validates prompt size and carries server-derived organization, user, workspace, conversation, and run identifiers.
- `AgentCapability` is the server-owned permission boundary; model output cannot modify it.
- Every capability declares a system instruction and fail-closed policy.
- Registry rejects duplicate IDs or missing instructions.
- Orchestrator selects one deterministic agent, checks workspace authorization, enforces global iteration limits, and emits start/completion progress events.
- Agent failures are converted to explicit failed runs; they do not become successful responses.
- Responses can report limitations, data sources, and tool calls without fabricating provenance.
- Durable run state, events, checkpoints, recovery, cancellation, and SSE replay remain handled by the existing persistence layer.

## Evaluation coverage

Tests cover representative routing for all advertised agents, internal/customer workspace restrictions, bounded analytics rejection, knowledge/support evidence behavior, explicit domain limitations, duplicate execution protection, SSE replay, and registry contract validation.

## Explicit limits

The current repository does not have approved CRM, finance, data-platform, customer-telemetry, or production support credentials. Those agents are deliberately labeled bounded and are not represented as production domain integrations. Actual LangGraph multi-node orchestration is not claimed; the current runtime is a bounded single-delegation orchestrator with durable run/checkpoint seams.
