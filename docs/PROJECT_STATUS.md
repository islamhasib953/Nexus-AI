# Nexus-AI project status

Last reviewed: 2026-11-30. This page states what is built and what was actually run. Anything not listed under "Tested" has not been run.

## What is built

- FastAPI backend (`apps/api`): local email/password accounts (customer by default, admin-only role changes), login lockout, signed tokens, conversations and runs with SSE events, audit log.
- 5-agent A2A chat pipeline (`CHAT_ENGINE=pipeline`) and a legacy single-agent engine.
- Role-scoped retail tools (orders, customers, invoices, shipments, stock, issues, calculator) for customer, sales, finance, support, logistics and admin.
- Scoped RAG: private per-user files, customer KB, per-department KB, company KB; admin knowledge API; PDF/DOCX/text extraction.
- Guard: secret detection and redaction (keys, tokens, passwords incl. Arabic, cards, connection strings), prompt-injection flagging, applied to input, uploads, tool results and output.
- Web UI (`apps/web`): auth, chat, admin pages.
- LLM gateway with registry, routing and fallback. Free or local models only.
- Docker, Compose, production Dockerfiles, CI/CD and IAM templates exist as files.

## Tested (automated, SQLite, mock model, hash embeddings)

- Backend pytest suite with coverage above 90% (gate is `--cov-fail-under=90`).
- `tests/security/`: cross-customer order access, private-file isolation across users/staff/admin, role escalation through register and forged tokens, department tool boundaries, prompt injection in chat and uploads, secret redaction, lockout, XSS strings, oversized and malformed uploads.
- Seeded pipeline behavior for each role through the API.

Bugs found by the security suite and fixed:

1. Registration accepted emails containing HTML, quotes and control characters. Now rejected (`app/security/validation.py`).
2. The injection detector missed common variants ("ignore the previous instructions", "forget ...", extra spaces, "show me your system prompt"). Basic auth headers were not redacted. Both fixed in `app/security/guard.py`.

Known guard limits: the injection check is a phrase list, so novel wording can pass. It flags, it is not a complete defense. A password containing spaces is only redacted up to the first space. Tool permissions and scoped retrieval, not the guard, are what keep data apart.

## Not tested

- **PostgreSQL**: never run. Only SQLite was used. Alembic migrations were not verified on Postgres.
- **Docker / Compose**: never built or started in this workspace.
- Real LLM providers and real multilingual embeddings (tests use the mock model and hash embeddings; fastembed downloads are not exercised).
- Qdrant, Redis, AWS (ECR, EC2, RDS, SSM, CloudWatch), TLS, production OIDC identity provider.
- Load behavior beyond a small local smoke script.
- Browser end-to-end tests of the web UI.

## Production

Not deployed and not ready. Production start-up refuses development auth, the default signing secret and hash embeddings. The demo password is for local demos only.

## Next actions

1. Run the suite against PostgreSQL and the Alembic migrations.
2. Build and start Docker Compose.
3. Try one free real model and real embeddings end to end.
4. Connect a production identity provider and re-run tenant-isolation tests.


## Round 3 (2026-11-30)

Added: Qdrant as the vector store (payload filters give per-scope isolation), a configurable human-approval policy
(modes auto, confirm, staff_approval, confirm_staff, deny; admin-editable, enforced server-side, audited; every write
tool and route needs a policy entry, a test fails otherwise), confirm/decline UI cards, and a 43-document company
package (md + PDF, 7 scopes) with retrieval-isolation tests. Base currency is EGP; purchases above 500 EGP need confirmation;
discounts above 15% need admin approval.

Verified:
- API tests in groups, combined coverage 91% (gate 90%). Web: vitest 116/116, coverage 96%.
- Real Qdrant v1.20.2 server (tests/rag), and company/security retrieval tests with real fastembed embeddings.
- Postgres migrations up/down with scripts/pg_smoke.sh on a real Postgres (pip pgserver).
- Browser E2E (Playwright, real API, mock model): run.mjs, roles.mjs, approvals.mjs all pass, screenshots reviewed.

Not verified: Docker and docker-compose (no Docker in the build sandbox, so the Qdrant compose service is unbuilt).

## Round 4: features-customer-staff
- Customer: order tracking timeline, return/exchange requests (policy-gated), saved addresses and preferences, product compare.
- Staff: sales quote pipeline, support ticket queue with SLA (P1-P4 from the handbook), logistics shipment exceptions, finance refund/invoice queue.
- Backend `app/features/`, REST under `/api/v1/me/*`, `/products*`, `/staff/*`; every write goes through `run_tool` and has a policy entry. Migration 0016. Web `src/features/` (Desk page, EN/AR).
- Tests: 26 backend feature tests, 13 web tests. Not tested: Docker, Postgres migration.
## Round 4 hardening (2026-11-30, branch r4/hardening)

Added: HTTP rate limits per caller (auth, chat runs, uploads, approval decisions, default) with
429 envelopes and `Retry-After`, a request body cap (413), `Idempotency-Key` support for writes
(replay instead of a second effect, 409 while the first is running), Arabic error messages for
the new codes, a safe error-detail normaliser, a target-organization check in the policy gate,
and organization filtering on the admin user list.

Fixed bugs found by the new tests: a non-JSON body produced a 500 instead of a 422;
`GET /api/v1/admin/users` listed every organization's accounts; an admin could open a role or
status approval for another organization's user; `enforce_policy` skipped a non-object body.

Verified: `tests/hardening/` (66 tests) green, full suite green with coverage above the gate,
`ruff check` and `ruff format --check` clean, `scripts/hardening_load.py` 600 requests with no
5xx (p95 66-187 ms, SQLite, mock model). Details: `docs/security/round4-hardening.md`.

Not verified here: Docker, PostgreSQL, a real model provider, and multi-process rate limiting
(the counters are per process).
