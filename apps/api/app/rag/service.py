import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.persistence.models import Document, DocumentChunk
from app.rag.chunking import chunk_text, sanitize_for_retrieval
from app.rag.embeddings import EmbeddingModel, HashEmbeddingModel
from app.rag.models import Citation, RetrievalResult, metadata
from app.rag.vector_store import QdrantVectorStore, VectorPoint


class DocumentService:
    def __init__(
        self,
        qdrant: QdrantVectorStore | None = None,
        embedder: EmbeddingModel | None = None,
    ) -> None:
        self.embedder = embedder or HashEmbeddingModel()
        self.qdrant = qdrant or QdrantVectorStore()

    def ingest(
        self,
        db: Session,
        *,
        organization_id: str,
        owner_id: str,
        workspace: str,
        title: str,
        content: str,
        scope: str = "organization",
        conversation_id: str | None = None,
        external_access: bool = False,
        folder_path: str = "company",
        allowed_user_ids: list[str] | None = None,
        allowed_team_ids: list[str] | None = None,
        source_uri: str | None = None,
        source_type: str = "upload",
        metadata_value: dict[str, object] | None = None,
    ) -> Document:
        if not title.strip():
            raise ValueError("Document title is required.")
        if not content.strip():
            raise ValueError("Document content cannot be empty.")
        if len(content.encode("utf-8")) > 2_000_000:
            raise ValueError("Document exceeds the 2 MB size limit.")
        if source_type not in {"upload", "text", "markdown"}:
            raise ValueError("Unsupported document source type.")
        if scope not in {"organization", "user", "conversation"}:
            raise ValueError("Unsupported document scope.")
        if scope == "conversation" and not conversation_id:
            raise ValueError("Conversation-scoped documents require a conversation_id.")
        if scope != "organization" and external_access:
            raise ValueError("Only organization documents can allow external access.")
        clean_content, flagged = sanitize_for_retrieval(content)
        content_hash = hashlib.sha256(clean_content.encode("utf-8")).hexdigest()
        current = db.scalar(
            select(Document)
            .where(
                Document.organization_id == organization_id,
                Document.title == title,
                Document.deleted_at.is_(None),
            )
            .order_by(Document.version.desc())
        )
        version = (current.version + 1) if current else 1
        if current is not None and current.content_hash == content_hash:
            return current
        if current is not None:
            current.status = "superseded"
        document = Document(
            organization_id=organization_id,
            owner_id=owner_id,
            scope=scope,
            conversation_id=conversation_id,
            external_access=external_access,
            folder_path=folder_path,
            allowed_user_ids_json=json.dumps(allowed_user_ids or []),
            allowed_team_ids_json=json.dumps(allowed_team_ids or []),
            workspace=workspace,
            title=title,
            source_uri=source_uri,
            source_type=source_type,
            version=version,
            content_hash=content_hash,
            status="processing",
            metadata_json=metadata({**(metadata_value or {}), "prompt_injection_flagged": flagged}),
        )
        db.add(document)
        db.flush()
        chunks = chunk_text(clean_content)
        embed_many = getattr(self.embedder, "embed_many", None)
        embeddings = (
            embed_many(chunks)
            if callable(embed_many)
            else [self.embedder.embed(text) for text in chunks]
        )
        points: list[VectorPoint] = []
        for index, (text, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            chunk = DocumentChunk(
                document_id=document.id,
                organization_id=organization_id,
                owner_id=owner_id,
                scope=scope,
                conversation_id=conversation_id,
                external_access=external_access,
                workspace=workspace,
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
                        "owner_id": owner_id,
                        "scope": scope,
                        "conversation_id": conversation_id,
                        "external_access": external_access,
                        "workspace": workspace,
                        "version": version,
                    },
                )
            )
        try:
            self.qdrant.upsert(points, self.embedder.dimensions)
        except Exception:
            document.status = "indexed_local_fallback"
        else:
            document.status = "indexed"
        return document

    def reindex(self, db: Session, *, document_id: str, organization_id: str) -> Document | None:
        document = db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.organization_id == organization_id,
                Document.deleted_at.is_(None),
            )
        )
        if document is None:
            return None
        chunks = db.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == document.id)
        ).all()
        points = [
            VectorPoint(
                chunk.id,
                json.loads(chunk.embedding_json),
                {
                    "document_id": document.id,
                    "organization_id": document.organization_id,
                    "owner_id": document.owner_id,
                    "scope": document.scope,
                    "conversation_id": document.conversation_id,
                    "external_access": document.external_access,
                    "workspace": document.workspace,
                    "version": document.version,
                },
            )
            for chunk in chunks
        ]
        document.status = "processing"
        try:
            self.qdrant.upsert(points, self.embedder.dimensions)
        except Exception:
            document.status = "indexed_local_fallback"
        else:
            document.status = "indexed"
        return document

    def delete(self, db: Session, *, document_id: str, organization_id: str) -> bool:
        document = db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.organization_id == organization_id,
                Document.deleted_at.is_(None),
            )
        )
        if not document:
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
        workspace: str,
        query: str,
        limit: int = 5,
        min_score: float = 0.12,
        conversation_id: str | None = None,
        is_external_user: bool = False,
        team_ids: set[str] | None = None,
    ) -> RetrievalResult:
        query_vector = self.embedder.embed(query)
        rows = db.scalars(
            select(DocumentChunk)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.organization_id == organization_id,
                Document.organization_id == organization_id,
                Document.deleted_at.is_(None),
                Document.status.in_(
                    ("indexed", "indexed_local_fallback", "ready", "ready_local_index")
                ),
            )
            .order_by(DocumentChunk.created_at.desc())
        ).all()
        scored: list[tuple[float, DocumentChunk, Document]] = []
        for chunk in rows:
            document = db.get(Document, chunk.document_id)
            if (
                document is None
                or document.organization_id != organization_id
                or not self._is_document_visible(
                    document,
                    user_id=user_id,
                    workspace=workspace,
                    conversation_id=conversation_id,
                    is_external_user=is_external_user,
                    team_ids=team_ids or set(),
                )
            ):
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
                excerpt=chunk.content[:500],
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
    def _is_document_visible(
        document: Document,
        *,
        user_id: str,
        workspace: str,
        conversation_id: str | None,
        is_external_user: bool,
        team_ids: set[str],
    ) -> bool:
        allowed_user_ids = set(json.loads(document.allowed_user_ids_json or "[]"))
        allowed_team_ids = set(json.loads(document.allowed_team_ids_json or "[]"))
        has_restrictions = bool(allowed_user_ids or allowed_team_ids)
        user_permitted = user_id in allowed_user_ids or bool(
            allowed_team_ids.intersection(team_ids)
        )

        if document.scope == "organization":
            if user_permitted:
                return True
            if is_external_user:
                return bool(document.external_access)
            if has_restrictions:
                return False
            return True

        if has_restrictions and not user_permitted:
            return False
        if document.scope == "user":
            return document.owner_id == user_id
        if document.scope == "conversation":
            return document.conversation_id == conversation_id and document.owner_id == user_id
        return document.workspace == workspace
