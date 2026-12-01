# Phase 5 — RAG and Knowledge System

Date: 2026-10-19

## Audited lifecycle

1. JSON document submission enters `DocumentService.ingest`.
2. UTF-8 size, title, empty-content, and source-type validation run before persistence.
3. Content is normalized and prompt-injection markers are flagged as metadata; content remains untrusted evidence.
4. Text is chunked with bounded size and overlap.
5. Each chunk receives tenant/workspace/document/version metadata and an embedding.
6. Relational chunk persistence is authoritative. Qdrant is an optional mirrored index.
7. Qdrant upsert is dimension-aware and creates the collection when configured; failures fall back to the local relational index with explicit status.
8. Query embeddings use the same configured embedding model and dimensions as ingestion.
9. Retrieval filters organization, workspace, live document status, and non-deleted documents before scoring.
10. Citations are generated only from retrieved persisted chunks; insufficient evidence returns `supported=false`.
11. Knowledge agents assemble retrieved evidence into the model context and append actual document/chunk citations.
12. Delete removes relational chunks and attempts vector deletion; reindex rebuilds vector points from authoritative chunks.

## Implemented changes

- Added explicit `processing`, `indexed`, and `indexed_local_fallback` states.
- Added duplicate-upload idempotency based on normalized content hash for the current document title/tenant.
- Added bounded title/content/source validation.
- Added tenant-scoped reindex endpoint: `POST /api/v1/knowledge/documents/{document_id}/reindex`.
- Added Qdrant collection creation and embedding-dimension compatibility validation.
- Added typed search request validation with bounded `limit`.
- Preserved authorization filters and deletion invalidation.

## Verification

- RAG lifecycle, citations, deletion, versioning, prompt-injection flagging, tenant/workspace isolation, invalid search limits, duplicate upload, and tenant-scoped reindex tests pass.
- Backend lint and formatting pass.
- The full suite remains the release gate and must be run after the phase batch.

## Explicit limits

The repository currently supports bounded text/Markdown content through the JSON API; binary PDF/DOCX parsing and multipart upload are not silently claimed. Qdrant persistence and a real embedding service require an available configured runtime. Analytics remains separate from RAG and requires an approved tenant-scoped dataset.
