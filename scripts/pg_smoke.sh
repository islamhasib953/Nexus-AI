#!/usr/bin/env bash
# Reproducible PostgreSQL smoke test with no Docker: pgserver ships a real embedded Postgres.
# 1) alembic upgrade head on an empty database, 2) models vs migrations drift check,
# 3) the cross-role scenario and shared-memory tests on Postgres, 4) alembic downgrade/upgrade.
# Usage: scripts/pg_smoke.sh   (needs uv; no secrets, nothing leaves the machine)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/apps/api"
DATA="$(mktemp -d)"
trap 'rm -rf "$DATA"' EXIT

uv run --python 3.12 --with pgserver python - "$DATA" <<'PY'
import os, subprocess, sys
import pgserver

srv = pgserver.get_server(sys.argv[1], cleanup_mode="stop")
uri = srv.get_uri()  # postgresql://postgres:@/postgres?host=/tmp/...
url = uri.replace("postgresql://", "postgresql+psycopg://", 1)
env = {**{k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}, "DATABASE_URL": url, "NEXUS_TEST_DATABASE_URL": url,
       "SEED_PASSWORD": "Nexus#Demo2026"}

def run(*cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, env=env)

run("uv", "run", "alembic", "upgrade", "head")
run("uv", "run", "python", "-c", (
    "from alembic.autogenerate import compare_metadata\n"
    "from alembic.migration import MigrationContext\n"
    "import app.main, app.memory\n"
    "from app.persistence.database import Base\n"
    "from sqlalchemy import create_engine\n"
    "import os\n"
    "e = create_engine(os.environ['DATABASE_URL'])\n"
    "with e.connect() as c:\n"
    "    diff = compare_metadata(MigrationContext.configure(c), Base.metadata)\n"
    "tables = [d for d in diff if d[0] in ('add_table', 'remove_table')]\n"
    "print('schema drift (tables):', tables)\n"
    "raise SystemExit(1 if tables else 0)\n"))
run("uv", "run", "pytest", "--no-cov", "-q", "tests/scenarios")
run("uv", "run", "alembic", "downgrade", "-1")
run("uv", "run", "alembic", "upgrade", "head")
print("PG SMOKE OK")
PY
