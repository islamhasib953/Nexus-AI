import hashlib
import json
import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.roles import knowledge_scopes_for
from app.persistence.models import Document, DocumentChunk
from app.rag.chunking import chunk_text, sanitize_for_retrieval
from app.rag.embeddings import EmbeddingModel, HashEmbeddingModel
from app.rag.models import Citation, RetrievalResult, metadata
from app.rag.vector_store import (
    PRIVATE_PREFIX,
    QdrantVectorStore,
    VectorPoint,
    VectorStoreError,
    build_payload,
)
from app.security.guard import find_secrets, redact

logger = logging.getLogger(__name__)

LIVE_STATUSES = ("ready",)
SHARED_SCOPES_PREFIXES = ("customer_kb", "company_kb", "dept:")


def is_valid_shared_scope(scope: str) -> bool:
    from app.core.roles import DEPARTMENTS

    return scope in {"customer_kb", "company_kb", "admin_kb"} or (
        scope.startswith("dept:") and scope[5:] in DEPARTMENTS
    )


def workspace_for_scope(scope: str, fallback: str = "internal") -> str:
    if scope == "customer_kb":
        return "customer"
    if scope.startswith(("dept:", "company_kb", "admin_kb")):
        return "internal"
    return fallback


class DocumentService:
    def __init__(
        self,
        qdrant: QdrantVectorStore | None = None,
        embedder: EmbeddingModel | None = None,
        backend: str = "qdrant",
    ) -> None:
        if backend not in {"qdrant", "db"}:
            raise ValueError("RAG backend must be 'qdrant' or 'db'.")
        self.embedder = embedder or HashEmbeddingModel()
        self.backend = backend
        self.qdrant = qdrant or QdrantVectorStore()
        self._synced = backend == "db"

    @property
    def uses_qdrant(self) -> bool:
        return self.backend == "qdrant"

    def _embed_all(self, texts: list[str]) -> list[list[float]]:
        many = getattr(self.embedder, "embed_many", None)
        vectors = many(texts) if many else [self.embedder.embed(t) for t in texts]
        for vector in vectors:
            if len(vector) != self.embedder.dimensions:
                raise VectorStoreError(
                    f"Embedding model returned {len(vector)} dimensions, "
                    f"expected {self.embedder.dimensions}."
                )
        return vectors

    def _payload(self, chunk: DocumentChunk, document: Document) -> dict[str, object]:
        return build_payload(
            organization_id=document.organization_id,
            scope=document.scope,
            owner_user_id=document.owner_id,
            document_id=document.id,
            chunk_id=chunk.id,
            chunk_index=chunk.chunk_index,
            status=document.status,
            version=document.version,
            workspace=document.workspace,
        )

    def ingest(
        self,
        db: Session,
        *,
        organization_id: str,
        owner_id: str,
        workspace: str,
        title: str,
        content: str,
        scope: str | None = None,
        source_uri: str | None = None,
        source_type: str = "upload",
        metadata_value: dict[str, object] | None = None,
    ) -> Document:
        """Store a document. Secrets found in the text are redacted before anything is embedded."""
        scope = scope or f"private:{owner_id}"
        secrets = find_secrets(content)
        clean_content = redact(content, secrets)
        clean_content, flagged = sanitize_for_retrieval(clean_content)
        content_hash = hashlib.sha256(clean_content.encode("utf-8")).hexdigest()
        current = db.scalar(
            select(Document)
            .where(
                Document.organization_id == organization_id,
                Document.title == title,
                Document.scope == scope,
                Document.deleted_at.is_(None),
            )
            .order_by(Document.version.desc())
        )
        version = (current.version + 1) if current else 1
        superseded_id = current.id if current is not None else None
        if current is not None:
            current.status = "superseded"
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == current.id))
        document = Document(
            organization_id=organization_id,
            owner_id=owner_id,
            workspace=workspace,
            scope=scope,
            title=title,
            source_uri=source_uri,
            source_type=source_type,
            version=version,
            content_hash=content_hash,
            status="ready",
            metadata_json=metadata(
                {
                    **(metadata_value or {}),
                    "prompt_injection_flagged": flagged,
                    "secrets_redacted": len(secrets),
                }
            ),
        )
        db.add(document)
        db.flush()
        chunks = chunk_text(clean_content)
        embeddings = self._embed_all(chunks) if chunks else []
        points: list[VectorPoint] = []
        for index, (text, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            chunk = DocumentChunk(
                document_id=document.id,
                organization_id=organization_id,
                workspace=workspace,
                scope=scope,
                chunk_index=index,
                content=text,
                embedding_json=json.dumps(embedding),
                metadata_json=metadata({"injection_flagged": flagged}),
            )
            db.add(chunk)
            db.flush()
            points.append(VectorPoint(chunk.id, embedding, self._payload(chunk, document)))
        if self.uses_qdrant:
            try:
                self.qdrant.upsert(points, self.embedder.dimensions)
            except Exception:
                # Never silent: the document is kept but is not searchable until reindexed.
                logger.exception("Qdrant indexing failed for document %s", document.id)
                document.status = "index_pending"
            if superseded_id:
                self._drop_vectors(superseded_id)
        return document

    def _drop_vectors(self, document_id: str) -> None:
        """Remove a document's vectors. If Qdrant is down the DB re-check still hides them."""
        if not self.uses_qdrant:
            return
        try:
            self.qdrant.delete_document(document_id)
        except Exception:
            logger.exception("Qdrant delete failed for document %s", document_id)

    def delete(
        self,
        db: Session,
        *,
        document_id: str,
        organization_id: str,
        owner_id: str | None = None,
        allow_shared: bool = False,
    ) -> bool:
        """Delete a document the caller owns (private) or, for admins, any shared document."""
        document = db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.organization_id == organization_id,
                Document.deleted_at.is_(None),
            )
        )
        if not document:
            return False
        private = document.scope.startswith("private:")
        if private and document.owner_id != owner_id:
            return False
        if not private and not allow_shared:
            return False
        document.deleted_at = datetime.now(UTC)
        document.status = "deleted"
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        self._drop_vectors(document.id)
        return True

    def search(
        self,
        db: Session,
        *,
        organization_id: str,
        user_id: str,
        workspace: str | None = None,
        query: str,
        role: str | None = None,
        scopes: list[str] | None = None,
        limit: int = 5,
        min_score: float | None = None,
    ) -> RetrievalResult:
        """Retrieve only chunks whose scope the caller may read.

        The scope list is derived from the caller's role and id on the server. A private scope
        always embeds the caller's own id, so one person's uploads can never match another's query.
        """
        if scopes is None:
            role = role or ("customer" if workspace == "customer" else "internal_member")
            scopes = knowledge_scopes_for(role, user_id)
        if min_score is None:
            min_score = getattr(self.embedder, "min_score", 0.12)
        query_vector = self.embedder.embed(query)
        scopes = [
            s for s in scopes if not s.startswith(PRIVATE_PREFIX) or s == f"private:{user_id}"
        ]
        if self.uses_qdrant:
            try:
                scored = self._qdrant_candidates(
                    db, query_vector, organization_id, user_id, scopes, limit, min_score
                )
            except VectorStoreError:
                logger.exception("Qdrant retrieval failed")
                return RetrievalResult(
                    query=query,
                    evidence=(),
                    supported=False,
                    reason="retrieval_backend_unavailable",
                )
        else:
            scored = self._db_candidates(
                db, query_vector, organization_id, user_id, scopes, min_score
            )
        scored.sort(key=lambda item: item[0], reverse=True)
        evidence = tuple(
            Citation(
                document_id=document.id,
                title=document.title,
                chunk_id=chunk.id,
                chunk_index=chunk.chunk_index,
                score=score,
                excerpt=chunk.content[:700],
            )
            for score, chunk, document in scored[:limit]
        )
        return RetrievalResult(
            query=query,
            evidence=evidence,
            supported=bool(evidence),
            reason=None if evidence else "insufficient_authorized_evidence",
        )

    @staticmethod
    def _allowed(document: Document, organization_id: str, user_id: str, scopes: list[str]) -> bool:
        """The database check that backs up the Qdrant filter (defence in depth)."""
        if document.organization_id != organization_id or document.scope not in scopes:
            return False
        if document.deleted_at is not None or document.status not in LIVE_STATUSES:
            return False
        return not (document.scope.startswith(PRIVATE_PREFIX) and document.owner_id != user_id)

    def _qdrant_candidates(
        self, db, query_vector, organization_id, user_id, scopes, limit, min_score
    ) -> list[tuple[float, DocumentChunk, Document]]:
        self.ensure_synced(db)
        hits = self.qdrant.search(
            query_vector,
            organization_id=organization_id,
            user_id=user_id,
            scopes=scopes,
            limit=max(limit * 3, 10),
            min_score=min_score,
        )
        if not hits:
            return []
        rows = db.execute(
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_([hit.chunk_id for hit in hits]))
        ).all()
        by_id = {chunk.id: (chunk, document) for chunk, document in rows}
        scored = []
        for hit in hits:
            pair = by_id.get(hit.chunk_id)
            if pair is None:
                continue  # stale vector: the chunk no longer exists in the database
            chunk, document = pair
            if document.id != hit.payload.get("document_id"):
                continue
            if self._allowed(document, organization_id, user_id, scopes):
                scored.append((hit.score, chunk, document))
        return scored

    def _db_candidates(
        self, db, query_vector, organization_id, user_id, scopes, min_score
    ) -> list[tuple[float, DocumentChunk, Document]]:
        rows = db.execute(
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.scope.in_(scopes),
                Document.organization_id == organization_id,
                Document.scope.in_(scopes),
                Document.deleted_at.is_(None),
                Document.status.in_(LIVE_STATUSES),
            )
        ).all()
        scored = []
        for chunk, document in rows:
            if not self._allowed(document, organization_id, user_id, scopes):
                continue
            score = self.embedder.similarity(query_vector, json.loads(chunk.embedding_json))
            if score >= min_score:
                scored.append((score, chunk, document))
        return scored

    # -- index maintenance -----------------------------------------------------------------
    def _live_chunks(self, db: Session):
        return db.execute(
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Document.deleted_at.is_(None),
                Document.status.in_(("ready", "index_pending")),
            )
            .order_by(Document.id, DocumentChunk.chunk_index)
        ).all()

    def ensure_synced(self, db: Session) -> None:
        """Once per process: if the index is empty or short of the DB's chunks, rebuild it.

        Covers a fresh Qdrant volume, an in-memory dev index after a restart, and a seed run
        that happened before Qdrant was reachable.
        """
        if self._synced or not self.uses_qdrant:
            return
        expected = len(self._live_chunks(db))
        try:
            if self.qdrant.count() != expected:
                self.reindex_all(db)
        finally:
            self._synced = True

    def reindex_all(self, db: Session) -> dict[str, int]:
        """(Re)build the Qdrant collection from the chunks stored in the database.

        Stored vectors are reused when their size matches the current model; otherwise the
        chunk text is embedded again. Returns counts, including documents that could not be
        indexed.
        """
        if not self.uses_qdrant:
            return {"documents": 0, "chunks": 0, "reembedded": 0}
        rows = self._live_chunks(db)
        self.qdrant.recreate(self.embedder.dimensions)
        points: list[VectorPoint] = []
        reembedded = 0
        docs: dict[str, Document] = {}
        stale = [
            (c, d) for c, d in rows if len(json.loads(c.embedding_json)) != self.embedder.dimensions
        ]
        fresh_vectors = self._embed_all([c.content for c, _ in stale]) if stale else []
        replacements = {c.id: v for (c, _), v in zip(stale, fresh_vectors, strict=True)}
        for chunk, document in rows:
            vector = replacements.get(chunk.id)
            if vector is None:
                vector = json.loads(chunk.embedding_json)
            else:
                chunk.embedding_json = json.dumps(vector)
                reembedded += 1
            if document.status == "index_pending":
                document.status = "ready"
            docs[document.id] = document
            points.append(VectorPoint(chunk.id, vector, self._payload(chunk, document)))
        self.qdrant.upsert(points, self.embedder.dimensions)
        db.flush()
        self._synced = True
        return {"documents": len(docs), "chunks": len(points), "reembedded": reembedded}
