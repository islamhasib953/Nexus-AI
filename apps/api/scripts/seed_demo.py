"""Create the schema and load demo data: `uv run python scripts/seed_demo.py`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Reuse the one module-level app: a second create_app() would re-open a file-mode
# Qdrant path (QDRANT_PATH) and fail on its lock.
from app.main import app as application  # noqa: E402
from app.retail.seed import seed_demo  # noqa: E402

application.state.database.create_schema()
with application.state.database.session_factory() as db:
    print(seed_demo(db, application.state.documents))
