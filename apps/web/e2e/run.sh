#!/usr/bin/env bash
# Starts the real API (local identity, mock model, SQLite) and the Vite dev server, runs the Playwright flows, stops both.
set -u
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
OUT="${1:-/tmp/nexus-shots}"
WORK="$(mktemp -d)"
cd "$ROOT/apps/api"
export PYTHONPATH=. IDENTITY_PROVIDER=local DEV_AUTH_SECRET="${DEV_AUTH_SECRET:-local-e2e-$(date +%s)-not-a-real-secret}" EMBEDDING_PROVIDER=hash MODEL_PROVIDER=mock DATABASE_URL="sqlite:///$WORK/nexus.db" DEV_AUTH_ENABLED=false
uv run python scripts/seed_demo.py
uv run uvicorn app.main:create_app --factory --port 8000 > "$WORK/api.log" 2>&1 & API=$!
cd "$ROOT/apps/web"
npx vite --port 5173 --strictPort > "$WORK/web.log" 2>&1 & WEB=$!
trap 'kill $API $WEB 2>/dev/null' EXIT
for i in $(seq 1 60); do curl -sf localhost:5173 >/dev/null && curl -s localhost:8000/ >/dev/null && break; sleep 1; done
node e2e/run.mjs "$OUT"; CODE=$?
node e2e/roles.mjs "$OUT"; CODE2=$?
node e2e/approvals.mjs "$OUT"; CODE3=$?
[ $CODE2 -eq 0 ] && CODE2=$CODE3
[ $CODE -ne 0 ] && exit $CODE; CODE=$CODE2
echo "logs in $WORK"; tail -5 "$WORK/api.log"
exit $CODE
