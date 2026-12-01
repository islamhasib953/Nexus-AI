import hashlib
import math
from typing import Any, Protocol

import httpx


class EmbeddingModel(Protocol):
    model_id: str
    dimensions: int

    def embed(self, text: str) -> list[float]: ...

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float: ...


class HashEmbeddingModel:
    """Free deterministic development embedding, not a production quality claim."""

    model_id = "hash-embedding-v1"

    def __init__(self, dimensions: int = 128) -> None:
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        values = [0.0] * self.dimensions
        tokens = text.lower().split()
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            values[index] += 1.0 if digest[4] % 2 else -1.0
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))


class FastEmbedModel:
    """Local multilingual ONNX embeddings with no provider API key required."""

    def __init__(
        self,
        model_id: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        dimensions: int = 384,
    ) -> None:
        self.model_id = model_id
        self.dimensions = dimensions
        self._model: Any | None = None

    def _get_model(self) -> Any:
        if self._model is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as error:
                raise RuntimeError(
                    "FastEmbed is not installed. Install the API dependencies first."
                ) from error
            self._model = TextEmbedding(model_name=self.model_id)
        return self._model

    def embed(self, text: str) -> list[float]:
        try:
            vector = next(self._get_model().embed([text]))
            values = [float(value) for value in vector]
        except (StopIteration, TypeError, ValueError, RuntimeError) as error:
            raise RuntimeError("Local FastEmbed model failed to generate a vector.") from error
        if len(values) != self.dimensions or not all(math.isfinite(value) for value in values):
            raise RuntimeError("Local FastEmbed model returned incompatible vector dimensions.")
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))


class OllamaEmbeddingModel:
    """Local Ollama embedding endpoint; no API key or per-request fee."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model_id: str = "nomic-embed-text-v2-moe",
        dimensions: int = 768,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.dimensions = dimensions
        self._client = client

    def embed(self, text: str) -> list[float]:
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=30.0)
        try:
            response = client.post(
                f"{self.base_url}/api/embed",
                json={"model": self.model_id, "input": text},
            )
            response.raise_for_status()
            body: Any = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise RuntimeError("Ollama embedding request failed.") from error
        finally:
            if owns_client:
                client.close()
        try:
            values = [float(value) for value in body["embeddings"][0]]
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise RuntimeError("Ollama returned an invalid embedding vector.") from error
        if len(values) != self.dimensions or not all(math.isfinite(value) for value in values):
            raise RuntimeError("Ollama returned incompatible vector dimensions.")
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))


class HuggingFaceEmbeddingModel:
    """Hugging Face hosted feature-extraction embeddings."""

    def __init__(
        self,
        base_url: str,
        model_id: str,
        dimensions: int,
        api_key: str,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.dimensions = dimensions
        self.api_key = api_key
        self._client = client

    def embed(self, text: str) -> list[float]:
        if not self.api_key:
            raise RuntimeError("Hugging Face API key is not configured.")
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=30.0)
        try:
            response = client.post(
                f"{self.base_url}/{self.model_id}",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"inputs": text, "normalize": True, "truncate": True},
            )
            response.raise_for_status()
            body: Any = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise RuntimeError("Hugging Face embedding request failed.") from error
        finally:
            if owns_client:
                client.close()
        values = self._extract_vector(body)
        if len(values) != self.dimensions or not all(math.isfinite(value) for value in values):
            raise RuntimeError("Hugging Face returned incompatible vector dimensions.")
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]

    def _extract_vector(self, body: Any) -> list[float]:
        try:
            if not isinstance(body, list) or not body:
                raise TypeError
            if all(isinstance(value, (int, float)) for value in body):
                return [float(value) for value in body]
            rows = body
            if (
                len(rows) == 1
                and isinstance(rows[0], list)
                and all(isinstance(value, (int, float)) for value in rows[0])
            ):
                return [float(value) for value in rows[0]]
            matrix = [
                [float(value) for value in row]
                for row in rows
                if isinstance(row, list)
                and row
                and all(isinstance(value, (int, float)) for value in row)
            ]
            if not matrix or len({len(row) for row in matrix}) != 1:
                raise TypeError
            return [
                sum(row[index] for row in matrix) / len(matrix) for index in range(len(matrix[0]))
            ]
        except (TypeError, ValueError, IndexError) as error:
            raise RuntimeError("Hugging Face returned an invalid embedding vector.") from error

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))


class GeminiEmbeddingModel:
    """Google Gemini hosted embeddings using the free API tier when available."""

    def __init__(
        self,
        api_key: str,
        model_id: str = "gemini-embedding-2",
        dimensions: int = 768,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.model_id = model_id
        self.dimensions = dimensions
        self._client = client

    def embed(self, text: str) -> list[float]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=30.0)
        try:
            response = client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_id}:embedContent",
                headers={"x-goog-api-key": self.api_key},
                json={
                    "content": {"parts": [{"text": text}]},
                    "output_dimensionality": self.dimensions,
                },
            )
            response.raise_for_status()
            body: Any = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise RuntimeError("Gemini embedding request failed.") from error
        finally:
            if owns_client:
                client.close()
        return self._normalize(body.get("embedding", {}).get("values"))

    def embed_many(self, texts: list[str], batch_size: int = 50) -> list[list[float]]:
        if not texts:
            return []
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=30.0)
        vectors: list[list[float]] = []
        try:
            for start in range(0, len(texts), batch_size):
                batch = texts[start : start + batch_size]
                response = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_id}:batchEmbedContents",
                    headers={"x-goog-api-key": self.api_key},
                    json={
                        "requests": [
                            {
                                "model": f"models/{self.model_id}",
                                "content": {"parts": [{"text": text}]},
                                "output_dimensionality": self.dimensions,
                            }
                            for text in batch
                        ]
                    },
                )
                response.raise_for_status()
                body: Any = response.json()
                embeddings = body.get("embeddings")
                if not isinstance(embeddings, list) or len(embeddings) != len(batch):
                    raise RuntimeError("Gemini returned an invalid batch embedding response.")
                vectors.extend(self._normalize(item.get("values")) for item in embeddings)
        except (httpx.HTTPError, ValueError, TypeError) as error:
            raise RuntimeError("Gemini batch embedding request failed.") from error
        finally:
            if owns_client:
                client.close()
        return vectors

    def _normalize(self, raw_values: Any) -> list[float]:
        try:
            values = [float(value) for value in raw_values]
        except (TypeError, ValueError) as error:
            raise RuntimeError("Gemini returned an invalid embedding vector.") from error
        if len(values) != self.dimensions or not all(math.isfinite(value) for value in values):
            raise RuntimeError("Gemini returned incompatible vector dimensions.")
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))


class OpenAICompatibleEmbeddingModel:
    """Provider-neutral embedding adapter for local or hosted OpenAI-compatible APIs."""

    def __init__(
        self,
        base_url: str,
        model_id: str,
        dimensions: int,
        api_key: str = "",
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.dimensions = dimensions
        self.api_key = api_key
        self._client = client

    def embed(self, text: str) -> list[float]:
        if not self.base_url:
            raise RuntimeError("Embedding base URL is not configured.")
        endpoint = (
            self.base_url
            if self.base_url.endswith("/embeddings")
            else f"{self.base_url}/embeddings"
        )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=15.0)
        try:
            response = client.post(
                endpoint,
                headers=headers,
                json={"model": self.model_id, "input": text},
            )
            response.raise_for_status()
            body: Any = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise RuntimeError("Embedding provider request failed.") from error
        finally:
            if owns_client:
                client.close()
        try:
            vector = body["data"][0]["embedding"]
            values = [float(value) for value in vector]
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise RuntimeError("Embedding provider returned an invalid vector.") from error
        if len(values) != self.dimensions or not all(math.isfinite(value) for value in values):
            raise RuntimeError("Embedding provider returned incompatible vector dimensions.")
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))
