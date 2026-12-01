# Nexus-AI

Enterprise multi-agent AI platform foundation. The repository follows the project master prompt and is being delivered phase by phase.

## Current status

A working local build with: customer and staff (sales, finance, support, logistics, admin) accounts, a 5-agent A2A chat pipeline, role-scoped retail data tools, scoped RAG (private files, customer KB, department KB, company KB), a secret/injection guard, audit log, and a web UI. It is verified locally on SQLite with a mock model and hash embeddings only. PostgreSQL, Docker, real LLM providers and AWS are **untested**. See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for the honest breakdown.

## Repository layout

```text
apps/
├── api/       # FastAPI modular-monolith backend and worker boundary
└── web/       # React + TypeScript workspace
contracts/     # Shared API contracts
docs/          # Product, architecture, security, testing, and operations records
scripts/       # Repeatable validation and developer tooling
infra/         # Development and future deployment configuration
```

## Run locally (no Docker, no Postgres)

Prerequisites: Node.js 22+, npm, and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env                      # keep keys empty; mock model + SQLite by default
cd apps/api
uv sync --python 3.12
export IDENTITY_PROVIDER=local            # real email/password accounts (not dev profiles)
export CHAT_ENGINE=pipeline
export DATABASE_URL=sqlite:///./data/nexus.db
uv run python scripts/seed_demo.py        # creates tables, demo users, retail data, knowledge
uv run uvicorn app.main:app --reload      # API on http://localhost:8000
```

In a second terminal:

```bash
cd apps/web
npm ci
npm run dev                               # UI on http://localhost:5173
```

Only free or local models are used. `MODEL_PROVIDER=mock` is the default; set a free-tier provider key in `.env` only if you want a real model. Never commit `.env`.

### Demo accounts

All demo accounts share one **demo-only** password: `Nexus#Demo2026`. Change `SEED_PASSWORD` before seeding anywhere that is not your own machine, and never use this password outside a demo.

| Role | Email |
| --- | --- |
| Admin | admin@nexusretail.test |
| Second admin (two-admin approvals) | admin2@nexusretail.test |
| Sales | sales@nexusretail.test |
| Finance | finance@nexusretail.test |
| Support | support@nexusretail.test |
| Logistics | logistics@nexusretail.test |
| Customer | ana.customer@example.test |
| Customer | omar.customer@example.test |

New sign-ups are always customers. Only an admin can change a role.

Try: as Ana, "Where is my order NX-...?" (own orders only); as Finance, "outstanding balance for Ana Mostafa"; as Sales, the same question is refused.

## Validation commands

```powershell
uv run --directory apps/api pytest
uv run --directory apps/api ruff check .
uv run --directory apps/api ruff format --check .
npm run typecheck --prefix apps/web
npm run lint --prefix apps/web
npm run test --prefix apps/web -- --run
npm run build --prefix apps/web
powershell -ExecutionPolicy Bypass -File scripts/validate-phase2.ps1
```

The backend and frontend communicate through the versioned contract in `docs/api/openapi-v1.yaml`; the running skeleton exposes `/api/v1/health/live`, `/api/v1/health/ready`, and `/api/v1/contract`.

## Safety defaults

The Phase 2 application has no live external tools, no production database credentials, no mutating actions, and a `mock` model-provider setting. Paid providers are never selected implicitly.
