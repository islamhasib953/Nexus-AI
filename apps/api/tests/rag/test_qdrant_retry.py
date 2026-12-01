"""A slow or briefly unreachable Qdrant must not lose an upsert on the first timeout."""

import pytest
from app.rag.vector_store import QdrantVectorStore, VectorPoint, VectorStoreError
from qdrant_client import QdrantClient


class FlakyClient:
    """Wraps a real in-memory client; the first `failures` upserts time out."""

    def __init__(self, failures: int) -> None:
        self.real = QdrantClient(location=":memory:")
        self.failures = failures
        self.upsert_calls = 0

    def upsert(self, *args, **kwargs):
        self.upsert_calls += 1
        if self.upsert_calls <= self.failures:
            raise TimeoutError("timed out")
        return self.real.upsert(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.real, name)


def point() -> VectorPoint:
    return VectorPoint(
        "11111111-1111-1111-1111-111111111111", [1.0, 0.0, 0.0], {"document_id": "d"}
    )


def test_upsert_retries_after_a_timeout_and_stores_the_point() -> None:
    client = FlakyClient(failures=2)
    store = QdrantVectorStore("", "retry", client=client, retry_delay=0)
    store.upsert([point()], 3)
    assert client.upsert_calls == 3
    assert store.count() == 1


def test_upsert_still_fails_loudly_when_qdrant_stays_down() -> None:
    client = FlakyClient(failures=99)
    store = QdrantVectorStore("", "down", client=client, retry_delay=0)
    with pytest.raises(VectorStoreError, match="Qdrant upsert failed"):
        store.upsert([point()], 3)
    assert client.upsert_calls == 3
