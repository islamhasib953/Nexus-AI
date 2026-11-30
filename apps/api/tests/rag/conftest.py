import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from app.persistence.database import Database
from app.rag.embeddings import HashEmbeddingModel
from app.rag.service import DocumentService
from app.rag.vector_store import QdrantVectorStore
from sqlalchemy.orm import Session

ORG = "org-1"


@dataclass
class Env:
    db: Session
    store: QdrantVectorStore
    service: DocumentService
    database: Database

    def add(self, text: str, scope: str, owner: str = "admin-1", title: str | None = None, org=ORG):
        return self.service.ingest(
            self.db,
            organization_id=org,
            owner_id=owner,
            workspace="internal",
            title=title or f"doc {uuid.uuid4().hex[:6]}",
            content=text,
            scope=scope,
        )

    def find(self, query: str, user: str, role: str = "customer", org=ORG, scopes=None):
        return self.service.search(
            self.db, organization_id=org, user_id=user, role=role, query=query, scopes=scopes
        )


@pytest.fixture(params=["local", "server"])
def env(request, tmp_path) -> Iterator[Env]:
    """Same tests against qdrant-client local mode and, when QDRANT_TEST_URL is set, a server."""
    collection = f"t_{uuid.uuid4().hex[:10]}"
    if request.param == "server":
        url = os.environ.get("QDRANT_TEST_URL")
        if not url:
            pytest.skip("QDRANT_TEST_URL not set (no Qdrant server available)")
        store = QdrantVectorStore(url, collection)
    else:
        store = QdrantVectorStore("", collection)
    database = Database(f"sqlite:///{tmp_path / 'iso.db'}")
    database.create_schema()
    session = database.session_factory()
    service = DocumentService(store, HashEmbeddingModel(), backend="qdrant")
    try:
        yield Env(session, store, service, database)
    finally:
        session.close()
        if request.param == "server":
            store.client.delete_collection(collection)
