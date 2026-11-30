"""Rebuild the Qdrant collection from the chunks stored in the database.

    uv run python -m app.rag.reindex

Use it after pointing the app at a new Qdrant, changing the embedding model, or restoring a
database. Safe to run repeatedly. Needs QDRANT_URL or QDRANT_PATH to be useful (an in-memory
index disappears when this command exits).
"""

import json
import sys

from app.core.config import Settings
from app.main import create_app


def main() -> int:
    settings = Settings()
    if settings.rag_backend != "qdrant":
        print("RAG_BACKEND is not 'qdrant'; nothing to do.")
        return 0
    if not (settings.qdrant_url or settings.qdrant_path):
        print("Set QDRANT_URL or QDRANT_PATH: an in-memory index would be lost on exit.")
        return 2
    application = create_app(settings)
    with application.state.database.session_factory.begin() as db:
        result = application.state.documents.reindex_all(db)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
