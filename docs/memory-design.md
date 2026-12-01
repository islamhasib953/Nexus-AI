# Memory and context window design

Status: implemented in steps, see "Done / remaining" at the end. Built only from public material.

## Public references used

- MemGPT: Towards LLMs as Operating Systems (Packer et al.), https://arxiv.org/abs/2310.08560
  Main idea: a small fixed context ("main memory") plus external storage that is paged in on demand.
- Mem0: Production-Ready AI Agents with Scalable Long-Term Memory, https://arxiv.org/abs/2504.19413
  Main idea: extract discrete memory facts from conversations, then add, update, delete or ignore
  each one against what is already stored, and retrieve by similarity.
- Lost in the Middle (Liu et al.), https://arxiv.org/abs/2307.03172
  Main idea: models use the start and end of a long prompt best, so keep the prompt short and put
  the newest turns last.
- OpenAI, "Memory and new controls for ChatGPT", https://openai.com/index/memory-and-new-controls-for-chatgpt/
  Public product behaviour: saved memories the user can view and delete, plus per-chat context.
  We copy the visible behaviour only (see, delete, clear), not any internal design.

## Three layers

1. Short-term (this conversation). Recent turns verbatim, inside a token budget. Older turns are
   folded into a rolling summary that is stored per conversation and extended when more turns fall out.
2. Long-term (this user, all conversations). Discrete items, one fact each, with an embedding,
   a kind, a provenance (chat message or uploaded file) and timestamps.
3. Shared business state (orders, tickets, policy). Not memory: always read live from the
   database through role-checked tools. Memory never overrides it.

## Context window assembly (per request)

    system rules
    + personal memory: relevant items only (top-k by similarity, plus "slot" facts like the name)
    + rolling summary of older turns
    + recent turns that fit the token budget (newest last)
    + DATA (tools) + KNOWLEDGE (RAG) + the user message

Token budget: estimated with a cheap length heuristic (no tokenizer download), configurable with
`MEMORY_HISTORY_TOKEN_BUDGET` (default 1500). The newest turn is always kept. A single oversized turn
is truncated, never dropped silently.

## Long-term item lifecycle

- Extract (rule-based, EN + AR, no model call): name, workplace, city, preferences.
- Add: new item with embedding.
- Dedupe: same text, or cosine >= 0.92 to an existing item of the same user -> touch it, no new row.
- Update/merge: a "slot" fact (name, workplace, city) replaces the old value of that slot; the old
  value is not kept as a live item.
- Delete: user deletes one item or all; deleting an uploaded file deletes the items derived from it.
- Retrieve: cosine over this user's live items only, minimum score, top-k; last_used_at updated.

## File-derived memory with provenance

An upload creates one item "You uploaded <file>: <first words>" with source_type=file and
source_ref=<document id>. The file text itself stays in RAG under the private scope. Deleting the
document soft-deletes the item.

## Privacy rules (acceptance tests)

Every query filters by user_id. No admin or department path reads another user's items. Secrets
are redacted before an item is stored. Items are private to the owner and visible to them with
GET /api/v1/memory/items.

## Per-user shared state across agents

All agents in the pipeline read one Context built for the signed-in user: the same items, summary
and history reach router, data agent, knowledge agent and writer. A2A tasks carry the owner id and
are checked against it.

## Gaps vs mature products (honest)

- Summaries are extractive (no model call) so they are cheap and deterministic, but lower quality
  than a model summary. A model summary hook can be added later.
- Default embeddings in tests are hash-based; production uses the multilingual FastEmbed model.
- Extraction rules cover common phrases only; no model-based extraction yet.

## Round 3 additions (A2A, MCP, model memory)

- A2A `tasks/send` (agent `orchestrator`) now runs the chat pipeline on a per-user conversation derived
  from `context_id` (uuid5 of org, user, context), so history, the rolling summary and long-term memory
  apply. The reply carries `answer_trace` (metadata and artifact), first step `a2a:<agent_id>`.
- MCP is a traced source: tool steps that ran on the MCP server show as `tools:mcp` with the transport
  (`in-process` or `http`). Calculations go through the MCP `calculate` tool and fall back to local code.
- Model-based memory (`app/memory/model_memory.py`): Mem0-style ADD/UPDATE/DELETE from the model,
  validated (known ids, user asked to forget for DELETE, secrets dropped), rule-based fallback on any
  failure or when no real model is available. Skipped for questions and impersonal messages.
  The model summary of older turns has the same fallback to the extractive summary.
- Web: Memory page lists, deletes one, deletes all (EN and AR).
