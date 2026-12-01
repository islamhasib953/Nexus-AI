from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class VectorPoint:
    point_id: str
    vector: list[float]
    payload: dict[str, object]


class QdrantVectorStore:
    """Optional Qdrant adapter. Persistence remains safe when Qdrant is not configured."""

    def __init__(
        self,
        base_url: str = "",
        collection: str = "nexus_chunks",
        api_key: str = "",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.collection = collection
        self.api_key = api_key
        self._collection_dimensions: int | None = None

    @property
    def headers(self) -> dict[str, str]:
        return {"api-key": self.api_key} if self.api_key else {}

    @property
    def enabled(self) -> bool:
        return bool(self.base_url)

    def upsert(self, points: list[VectorPoint], dimensions: int) -> None:
        if not self.enabled:
            return
        if self._collection_dimensions != dimensions:
            self._ensure_collection(dimensions)
            self._collection_dimensions = dimensions
        url = f"{self.base_url}/collections/{self.collection}/points"
        payload = {
            "points": [{"id": p.point_id, "vector": p.vector, "payload": p.payload} for p in points]
        }
        response = httpx.put(url, json=payload, headers=self.headers, timeout=5.0)
        response.raise_for_status()

    def _ensure_collection(self, dimensions: int) -> None:
        url = f"{self.base_url}/collections/{self.collection}"
        response = httpx.get(url, headers=self.headers, timeout=5.0)
        if response.status_code == 200:
            existing = response.json().get("result", {}).get("config", {}).get("params", {})
            configured = existing.get("vectors", {}).get("size")
            if configured is not None and configured != dimensions:
                raise ValueError("Qdrant collection dimensions do not match the embedding model.")
            self._ensure_document_id_index()
            return
        if response.status_code != 404:
            response.raise_for_status()
        created = httpx.put(
            url,
            json={"vectors": {"size": dimensions, "distance": "Cosine"}},
            headers=self.headers,
            timeout=5.0,
        )
        created.raise_for_status()
        self._ensure_document_id_index()

    def _ensure_document_id_index(self) -> None:
        url = f"{self.base_url}/collections/{self.collection}/index"
        response = httpx.put(
            url,
            json={"field_name": "document_id", "field_schema": "keyword"},
            headers=self.headers,
            timeout=5.0,
        )
        response.raise_for_status()

    def delete_document(self, document_id: str) -> None:
        if not self.enabled:
            return
        url = f"{self.base_url}/collections/{self.collection}/points/delete"
        response = httpx.post(
            url,
            json={
                "filter": {"must": [{"key": "document_id", "match": {"value": document_id}}]},
            },
            headers=self.headers,
            timeout=5.0,
        )
        response.raise_for_status()
