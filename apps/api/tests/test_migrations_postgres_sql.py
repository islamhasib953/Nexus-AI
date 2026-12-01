"""Render every migration as Postgres SQL offline and reject integer defaults on booleans.

SQLite accepts `BOOLEAN DEFAULT 0`; Postgres does not. The offline render needs no database.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[1]


def test_postgres_migration_sql_has_no_integer_boolean_defaults() -> None:
    env = {**os.environ, "DATABASE_URL": "postgresql+psycopg://u:p@localhost:5432/db"}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "base:head", "--sql"],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=100,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    bad = re.findall(r"^.*BOOLEAN[^\n,]*DEFAULT\s+[01]\b.*$", result.stdout, re.M)
    assert not bad, bad
    assert "is_pinned BOOLEAN DEFAULT false NOT NULL" in result.stdout
