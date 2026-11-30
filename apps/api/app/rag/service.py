import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.roles import knowledge_scopes_for
from app.persistence.models import Document, DocumentChunk
from app.rag.chunking import chunk_text, sanitize_for_retrieval
from app.rag.embeddings import EmbeddingModel, HashEmbeddingModel
from app.rag.models import Citation, RetrievalResult, metadata
from app.rag.vector_store import QdrantVectorStore, VectorPoint
from app.security.guard import find_secrets, redact

SHARED_SCOPES_PREFIXES = ("customer_kb", "company_kb", "dept:")


def is_valid_shared_scope(scope: str) -> bool:
    from app.core.roles import DEPARTMENTS

    return scope in {"customer_kb", "company_kb"} or (
        scope.startswith("dept:") and scope[5:] in DEPARTMENTS
    )


def workspace_for_scope(scope: str, fallback: str = "internal") -> str:
    if scope == "customer_kb":
        return "customer"
    if scope.startswith(("dept:", "company_kb")):
        return "internal"
    return fallback


class DocumentService:
    def __init__(
        self,
        qdrant: QdrantVectorStore | None = None,
        embedder: EmbeddingModel | None = None,
    ) -> None:
        self.embedder = embedder or HashEmbeddingModel()
        self.qdrant = qdrant or QdrantVectorStore()

    def _embed_all(self, texts: list[str]) -> list[list[float]]:
        many = getattr(self.embedder, "embed_many", None)
        if many:
            return many(texts)
        return [self.embedder.embed(t) for t in texts]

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
            points.append(
                VectorPoint(
                    chunk.id,
                    embedding,
                    {
                        "document_id": document.id,
                        "organization_id": organization_id,
                        "workspace": workspace,
                        "scope": scope,
                        "version": version,
                    },
                )
            )
        try:
            self.qdrant.upsert(points, self.embedder.dimensions)
        except Exception:
            document.status = "ready_local_index"
        return document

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
        try:
            self.qdrant.delete_document(document.id)
        except Exception:
            pass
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
        rows = db.execute(
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.scope.in_(scopes),
                Document.organization_id == organization_id,
                Document.scope.in_(scopes),
                Document.deleted_at.is_(None),
                Document.status.in_(["ready", "ready_local_index"]),
            )
        ).all()
        scored: list[tuple[float, DocumentChunk, Document]] = []
        for chunk, document in rows:
            # defence in depth: private documents must belong to the caller
            if document.scope.startswith("private:") and document.owner_id != user_id:
                continue
            score = self.embedder.similarity(query_vector, json.loads(chunk.embedding_json))
            if score >= min_score:
                scored.append((score, chunk, document))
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


