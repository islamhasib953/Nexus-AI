# Qdrant retrieval

Qdrant is the retrieval backend. The database keeps the documents, chunk text and audit trail. Qdrant keeps the vectors and decides which chunks are candidates. The database then re-checks every hit.

## Backends

| Setting | Result |
| --- | --- |
| `QDRANT_URL=http://qdrant:6333` | Qdrant server (Compose starts one, with a volume and healthcheck). |
| `QDRANT_PATH=./data/qdrant` | qdrant-client local mode, saved on disk. Single process only. |
| neither (or `QDRANT_PATH=:memory:`) | qdrant-client local mode in memory. Used by tests and quick dev. Rebuilt from the database on the first search after a restart. |
| `RAG_BACKEND=db` | Old behaviour: cosine over `embedding_json` in the database. Only when set explicitly. It is never used as a silent fallback. |

Production refuses to start with `RAG_BACKEND=qdrant` and no `QDRANT_URL` or `QDRANT_PATH`.

If Qdrant is down at search time the answer is "no evidence" with reason `retrieval_backend_unavailable` and an error log. If it is down at upload time the document is saved with status `index_pending`, is not searchable, and is indexed by the next rebuild (below, or the one-time check on the first search of a process).

## What is stored

One point per chunk. Point id = `document_chunks.id`. Payload:

`organization_id`, `scope`, `is_private`, `owner_user_id` (private uploads only), `document_id`, `chunk_id`, `chunk_index`, `status`, `version`, `workspace`.

Vectors are cosine, size = embedding model size (384 for the default fastembed model). If the collection exists with another size, indexing fails loudly and tells you to rebuild; `reindex_all` recreates the collection and re-embeds chunks whose stored vector has the wrong size.

## Isolation

1. The scope list comes from the server: `knowledge_scopes_for(role, user_id)`. Any `private:<other user>` entry is dropped before the query, even if a caller passes it.
2. Every Qdrant search carries a mandatory filter: same `organization_id`, `status = ready`, `scope` in the allowed list, and (`is_private = false` OR `owner_user_id` = caller).
3. After retrieval each hit is loaded from the database and kept only if the chunk exists, the document is live (`deleted_at` empty, status `ready`), belongs to the organization, its scope is allowed, and a private document is owned by the caller. A stale or wrong vector is dropped here.

## Staying in sync

- Ingest: chunks written to the database, then upserted to Qdrant.
- Edit or re-index of a document: new version is indexed, then the old version's vectors are deleted.
- Delete (user file or admin): vectors deleted by `document_id`. If that call fails, the database check still hides them; a rebuild removes them.
- Backfill / rebuild: `uv run python -m app.rag.reindex` (needs `QDRANT_URL` or `QDRANT_PATH`). It recreates the collection from live database chunks. Also run automatically once per process when the point count differs from the database chunk count (fresh Qdrant volume, in-memory dev restart).
- `scripts/seed_demo.py` ingests through `DocumentService`, so seeded documents are indexed into Qdrant.

## Tests

`tests/rag/` covers: customer vs customer, customer vs staff, department vs department, admin vs private files, an admin-only scope, other organization, forged scope lists, the store-level filter on its own, deleted documents, failed deletes, stale vectors after re-index, ghost vectors, rebuild, dimension mismatch, failed indexing, backend outage, `RAG_BACKEND=db`.

They run on qdrant-client local mode by default. Set `QDRANT_TEST_URL=http://localhost:6333` to run the same tests against a real server (each test uses its own collection and removes it).

## Retrieval quality (EN + AR check)

`uv run python -m app.rag.quality_eval`: 15 answerable questions (9 English, 6 Arabic/Egyptian) and 3 off-topic ones over the customer KB.

| Setup | hit@1 | hit@3 | MRR | answered | off-topic refused |
| --- | --- | --- | --- | --- | --- |
| hash embeddings, db, 0.12 (old test/dev default) | 0.27 | 0.40 | 0.32 | 0.60 | 0.33 |
| fastembed, db, 0.30 (old default) | 0.67 | 0.87 | 0.76 | 0.93 | 1.00 |
| fastembed, Qdrant, 0.25 (new default) | 0.67 | 0.87 | 0.76 | 1.00 | 1.00 |

Moving to Qdrant does not change ranking by itself (same vectors, same cosine). The gains come from real embeddings and the threshold: 0.30 dropped one answerable question, 0.25 keeps all 15 and still refuses all off-topic ones; 0.15 to 0.20 gave hit@3 0.93 with the same refusals but less margin. 18 questions is a small sample. Hash embeddings are for tests only.
