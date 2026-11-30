# Running Nexus-AI on localhost

Ports: web 5173, API 8000, Postgres 5432 (compose), Qdrant 6333 (compose), Redis 6379 (compose, unused by the API).
Demo password for every seeded account: `Nexus#Demo2026` (demo only, change it for anything real).

| Role | Login |
| --- | --- |
| Customer | ana.customer@example.test, omar.customer@example.test |
| Sales | sales@nexusretail.test |
| Support | support@nexusretail.test |
| Logistics | logistics@nexusretail.test |
| Finance | finance@nexusretail.test |
| Admin | admin@nexusretail.test |

## A. Without Docker (SQLite, offline mock model)

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/) and Node 22.

```bash
cp .env.example .env                 # defaults work as they are; MODEL_PROVIDER=mock
# terminal 1: API
cd apps/api
uv sync
export IDENTITY_PROVIDER=local DEV_AUTH_ENABLED=false DEV_AUTH_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
uv run python scripts/seed_demo.py   # creates the 7 users, products, orders and 43 company documents
uv run uvicorn app.main:app --port 8000
# terminal 2: web
cd apps/web
npm ci
npm run dev                          # http://localhost:5173
```

The first run with `EMBEDDING_PROVIDER=fastembed` downloads the free embedding model (about 220 MB). For a quick start without
the download, add `EMBEDDING_PROVIDER=hash` (retrieval is much weaker, development only).

Real free models: create a free key at https://console.groq.com/keys, then set `MODEL_PROVIDER=groq` and `GROQ_API_KEY=...`
in `.env` (never commit it) and restart the API. Per-agent models: Admin > Agents, or `AGENT_ROLE_MODELS`.

Persistent vector index without a server: `QDRANT_PATH=./data/qdrant`. With a server: `docker run -p 6333:6333 qdrant/qdrant:v1.20.2`
and `QDRANT_URL=http://localhost:6333`.

## B. With Docker Compose (not run in the build sandbox, see the note below)

```bash
cp .env.example .env
docker compose up --build            # api, web, postgres, qdrant, redis
```

The api container runs `alembic upgrade head`, `scripts/seed_demo.py`, then uvicorn. Open http://localhost:5173.
Set `MODEL_PROVIDER=groq` and `GROQ_API_KEY` in `.env` for real models. Stop with `docker compose down` (add `-v` to wipe data).

Note: `docker-compose.yml` has never been run by the authors (no Docker in the build sandbox). The same stack was checked piece by
piece: Postgres migrations with `scripts/pg_smoke.sh`, a real Qdrant v1.20.2 server in `tests/rag`, and the full app on SQLite.

## Checks

```bash
cd apps/api && uv run ruff check app tests && uv run pytest            # coverage gate 90%
bash scripts/pg_smoke.sh                                                  # migrations + scenarios on real Postgres (pgserver, no Docker)
cd apps/web && npm run typecheck && npm run lint && npm test
cd apps/web && bash e2e/run.sh /tmp/shots                               # browser flows on the real API (needs Chrome + playwright-core)
```
