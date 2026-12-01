"""Qdrant vector store with mandatory, caller-derived payload filters.

Modes (chosen from settings, see ``QdrantVectorStore.from_settings``):

- ``QDRANT_URL`` set: Qdrant server over HTTP.
- ``QDRANT_PATH`` set: qdrant-client local mode persisted in that folder.
- neither set (or ``:memory:``): qdrant-client local mode in memory (tests, quick dev).

Every search is filtered on organization, status and allowed scopes, and a private scope only
matches points whose ``owner_user_id`` is the caller. The service re-checks hits against the
database afterwards, so a stale or wrong vector can never widen access.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from qdrant_client import QdrantClient, models

logger = logging.getLogger(__name__)

PRIVATE_PREFIX = "private:"
LIVE_STATUS = "ready"


class VectorStoreError(RuntimeError):
    """Qdrant is unreachable, misconfigured or the vector size does not match the collection."""


@dataclass(frozen=True)
class VectorPoint:
    point_id: str
    vector: list[float]
    payload: dict[str, object]


@dataclass(frozen=True)
class VectorHit:
    chunk_id: str
    score: float
    payload: dict[str, Any]


def build_payload(
    *,
    organization_id: str,
    scope: str,
    owner_user_id: str | None,
    document_id: str,
    chunk_id: str,
    chunk_index: int,
    status: str,
    version: int,
    workspace: str,
) -> dict[str, object]:
    private = scope.startswith(PRIVATE_PREFIX)
    return {
        "organization_id": organization_id,
        "scope": scope,
        "is_private": private,
        "owner_user_id": owner_user_id if private else None,
        "document_id": document_id,
        "chunk_id": chunk_id,
        "chunk_index": chunk_index,
        "status": status,
        "version": version,
        "workspace": workspace,
    }


def build_filter(organization_id: str, user_id: str, scopes: list[str]) -> models.Filter:
    """The mandatory filter. Other users' private scopes are dropped before it is built."""
    allowed = [
        s for s in scopes if not s.startswith(PRIVATE_PREFIX) or s == f"{PRIVATE_PREFIX}{user_id}"
    ]
    return models.Filter(
        must=[
            models.FieldCondition(
                key="organization_id", match=models.MatchValue(value=organization_id)
            ),
            models.FieldCondition(key="status", match=models.MatchValue(value=LIVE_STATUS)),
            models.FieldCondition(key="scope", match=models.MatchAny(any=allowed)),
            models.Filter(
                should=[
                    models.FieldCondition(key="is_private", match=models.MatchValue(value=False)),
                    models.FieldCondition(
                        key="owner_user_id", match=models.MatchValue(value=user_id)
                    ),
                ]
            ),
        ]
    )


class QdrantVectorStore:
    def __init__(
        self,
        url: str = "",
        collection: str = "nexus_chunks",
        *,
        path: str = "",
        api_key: str = "",
        client: QdrantClient | None = None,
        timeout: float = 60,
        retry_delay: float = 2.0,
    ) -> None:
        self.url = url.rstrip("/")
        self.path = path
        self.collection = collection
        if client is not None:
            self.client = client
            self.mode = "injected"
        elif self.url:
            self.client = QdrantClient(url=self.url, api_key=api_key or None, timeout=timeout)
            self.mode = "server"
        elif path and path != ":memory:":
            self.client = QdrantClient(path=path)
            self.mode = "local-disk"
        else:
            self.client = QdrantClient(location=":memory:")
            self.mode = "local-memory"
        self.retry_delay = retry_delay
        self._ready_dimensions: int | None = None

    @classmethod
    def from_settings(cls, settings: Any) -> QdrantVectorStore:
        return cls(
            settings.qdrant_url,
            settings.qdrant_collection,
            path=settings.qdrant_path,
            api_key=settings.qdrant_api_key,
            timeout=settings.qdrant_timeout_seconds,
        )

    # -- collection management -------------------------------------------------------------
    def _existing_dimensions(self) -> int | None:
        if not self.client.collection_exists(self.collection):
            return None
        params = self.client.get_collection(self.collection).config.params.vectors
        if isinstance(params, dict):
            params = next(iter(params.values()))
        return int(params.size)

    def _create(self, dimensions: int) -> None:
        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(size=dimensions, distance=models.Distance.COSINE),
        )
        if self.mode == "local-memory" or self.mode == "local-disk":
            return  # payload indexes only exist on a server
        for key, schema in (
            ("organization_id", models.PayloadSchemaType.KEYWORD),
            ("scope", models.PayloadSchemaType.KEYWORD),
            ("document_id", models.PayloadSchemaType.KEYWORD),
            ("owner_user_id", models.PayloadSchemaType.KEYWORD),
            ("status", models.PayloadSchemaType.KEYWORD),
            ("is_private", models.PayloadSchemaType.BOOL),
        ):
            self.client.create_payload_index(self.collection, key, schema)

    def ensure_collection(self, dimensions: int) -> None:
        """Create the collection, or fail loudly if it exists with another vector size."""
        if self._ready_dimensions == dimensions:
            return
        existing = self._existing_dimensions()
        if existing is None:
            self._create(dimensions)
        elif existing != dimensions:
            raise VectorStoreError(
                f"Collection '{self.collection}' has {existing}-dim vectors but the embedding "
                f"model produces {dimensions}. Run `python -m app.rag.reindex` to rebuild it."
            )
        self._ready_dimensions = dimensions

    def recreate(self, dimensions: int) -> None:
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self._ready_dimensions = None
        self._create(dimensions)
        self._ready_dimensions = dimensions

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return int(self.client.count(self.collection, exact=True).count)

    def _with_retry(self, action, attempts: int = 3):
        """Retry a Qdrant call that timed out or dropped, e.g. a slow first start."""
        for attempt in range(1, attempts + 1):
            try:
                return action()
            except VectorStoreError:
                raise
            except Exception:
                if attempt == attempts:
                    raise
                logger.warning("Qdrant call failed (attempt %s), retrying", attempt)
                time.sleep(self.retry_delay * attempt)

    # -- writes ----------------------------------------------------------------------------
    def upsert(self, points: list[VectorPoint], dimensions: int) -> None:
        if not points:
            return
        for point in points:
            if len(point.vector) != dimensions:
                raise VectorStoreError(
                    f"Vector has {len(point.vector)} dimensions, expected {dimensions}."
                )
        try:
            self._with_retry(lambda: self.ensure_collection(dimensions))
            for start in range(0, len(points), 64):
                batch = [
                    models.PointStruct(id=p.point_id, vector=p.vector, payload=p.payload)
                    for p in points[start : start + 64]
                ]
                # Upserting the same point ids again is harmless, so a retry is safe.
                self._with_retry(
                    lambda batch=batch: self.client.upsert(self.collection, points=batch, wait=True)
                )
        except VectorStoreError:
            raise
        except Exception as error:
            raise VectorStoreError(f"Qdrant upsert failed: {error}") from error

    def delete_document(self, document_id: str) -> None:
        if not self.client.collection_exists(self.collection):
            return
        try:
            self.client.delete(
                self.collection,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key="document_id", match=models.MatchValue(value=document_id)
                            )
                        ]
                    )
                ),
                wait=True,
            )
        except Exception as error:
            raise VectorStoreError(f"Qdrant delete failed: {error}") from error

    # -- reads -----------------------------------------------------------------------------
    def search(
        self,
        vector: list[float],
        *,
        organization_id: str,
        user_id: str,
        scopes: list[str],
        limit: int,
        min_score: float,
    ) -> list[VectorHit]:
        if not scopes:
            return []
        try:
            if not self.client.collection_exists(self.collection):
                return []
            response = self.client.query_points(
                self.collection,
                query=vector,
                query_filter=build_filter(organization_id, user_id, scopes),
                limit=limit,
                score_threshold=min_score,
                with_payload=True,
            )
        except Exception as error:
            raise VectorStoreError(f"Qdrant search failed: {error}") from error
        return [
            VectorHit(str(p.id), float(p.score), dict(p.payload or {})) for p in response.points
        ]

    def health(self) -> bool:
        try:
            self.client.get_collections()
            return True
        except Exception:
            return False
