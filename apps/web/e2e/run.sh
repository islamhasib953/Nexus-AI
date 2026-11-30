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
FAILED=0
for f in ${SCRIPTS:-run roles approvals features admin ui-polish scenario}; do
  echo "=== e2e/$f.mjs"
  node "e2e/$f.mjs" "$OUT" || { echo "FAILED: $f"; FAILED=1; }
done
CODE=$FAILED
echo "logs in $WORK"; tail -5 "$WORK/api.log"
exit $CODE
