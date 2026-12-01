# Phase 8 — Observability, Audit, and Cost Management

## Implemented locally

- JSON logs now include request correlation, run correlation, operation, status code, and duration where available.
- HTTP completion events are emitted without request bodies, prompts, document contents, credentials, or tokens.
- Existing audit records remain tenant-scoped and are written for document, approval, and tool actions.
- Operations snapshots expose run and tool failure rates, queue depth and age, average run/routing latency, cache hit rate, indexed chunks, model-call count, input/output tokens, estimated cost, provider/model/agent/task cost breakdowns, and approval waiting/decision counts.
- Provider availability and circuit state remain visible through the existing operations API.
- Budget enforcement remains server-side in the model router; estimated cost is explicitly reported as an estimate, not provider billing.
- Alert rules remain local and configuration-driven for queue depth, run failures, tool failures, and provider circuit state.

## Retention and limitations

Operational snapshots use the configured metrics window. The configured metrics retention value is a cleanup policy input; scheduled deletion requires the deployment worker. Audit records and model-usage records are durable database records and require the production retention job before deployment.

The local implementation does not claim distributed tracing, hosted metrics, paging, or provider-billed cost reconciliation. Those require the target deployment environment. Monitoring outages do not block request handling because operational reporting is read-only over local durable records.

## Verification

- Operations, logging, health, budget, audit, and security regression tests pass locally.
- Full backend regression and frontend checks remain required after any deployment-specific exporter is added.
