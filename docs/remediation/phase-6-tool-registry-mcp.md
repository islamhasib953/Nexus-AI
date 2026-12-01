# Phase 6 — Tool Registry, MCP, and Safe Execution

Date: 2026-10-19

## Tool inventory

| Tool | Purpose | Implementation | Permissions | Side effect/risk | Credentials | Retry/timeout | Approval | Status |
|---|---|---|---|---|---|---|---|---|
| `support.create_ticket` | Create a support ticket through the approved adapter | `apps/api/app/tools/integrations.py` | `internal` workspace, `internal_member` role | Reversible write / medium | Adapter currently local bounded implementation; no external credential configured | Registry retry limit, request timeout | Policy permits internal support execution | Implemented locally; external provider unverified |

The local MCP server exposes only registry-authorized tools. The remote MCP client is an opt-in JSON-RPC transport and is not operational until an HTTPS endpoint, allowlisted host, bearer credential, and compatible server are configured and tested.

## Contract enforcement

Tool execution now performs server-side registry authorization, required/property/type validation, policy evaluation, tenant-scoped idempotency lookup, approval binding, rate limiting, bounded timeout/retry execution, provider-result verification, sensitive-result redaction, and audit recording through the API route. Model output is never treated as an authorization decision.

## Security boundaries

- Remote MCP requires HTTPS, an optional host allowlist, and an explicit bearer token; empty credentials fail closed.
- Unlisted tools, customer attempts, unknown arguments, wrong argument types, and missing required fields are rejected.
- Approval payload and action type must match exactly and the approval must be unexpired and approved.
- Idempotency is scoped to the organization to prevent cross-tenant replay or database collisions.
- No shell, arbitrary URL fetch, or unrestricted network tool is registered.

## Verification

Tool tests cover authorized draft/execute, denied customer access, schema failures, timeout, provider failure, tenant-scoped idempotency, redaction, remote JSON-RPC success, malformed responses, missing authentication, non-HTTPS destinations, and audit paths.

## Explicit limits

The support adapter and remote MCP fixture are not proof of a live support system or production MCP server. Live integration requires an approved provider, endpoint, scopes, credentials, and an external integration test; no secrets should be pasted into chat.
