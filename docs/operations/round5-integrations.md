# Round 5: LangGraph, LangChain, MCP, Logfire, LangSmith

Everything here is free to run and on by default. Logfire and LangSmith need a free key before anything is sent; without one the app logs that and keeps running.

## What is wired in
| Piece | Where | What it does |
| --- | --- | --- |
| LangGraph | `apps/api/app/agents/pipeline.py` | The 5-agent chat pipeline is a `StateGraph`: guard_input, analyze, data, knowledge, write_review (loops up to `MAX_ROUNDS`), guard_output. Agents still exchange A2A messages (`/api/v1/a2a/agents`). The Postgres checkpointer seam is unchanged (`app/persistence/langgraph_store.py`). |
| LangChain | `apps/api/app/agents/lc_tools.py` | Each role-scoped tool is a LangChain `StructuredTool` (`langchain-core`). Calls still go through `run_tool`: role check, approval policy, scrubbing, audit. |
| MCP | `apps/api/app/mcp_server/`, `app/tools/mcp_client.py` | A real MCP server (official `mcp` SDK) with tools `web_search`, `calculate`, `convert_units`, `current_time`. The API is always an MCP client: streamable HTTP to service `mcp` under compose, or the same server in-process (over the MCP protocol) when `MCP_SERVER_URL` is empty. |
| External web search | MCP `web_search` | DuckDuckGo through the `ddgs` package, no key, used by default (`WEB_SEARCH_PROVIDER=auto`). Queries are screened first (no secrets, emails, order numbers or customer names). Results are filtered for injected instructions. If the MCP server is unreachable the tool falls back to Wikipedia. |
| Logfire | `app/core/observability.py` | Traces FastAPI, httpx and spans for every agent and tool call. Always configured; sends only when `LOGFIRE_TOKEN` is set. |
| LangSmith | same file | Traces LangGraph and LangChain runs. On by default (`LANGSMITH_TRACING=true`); sends only when `LANGSMITH_API_KEY` is set. `LANGSMITH_HIDE_PAYLOADS=true` (default) sends structure and timing only, not prompts or answers. |

## Add the free keys
1. Logfire: create a free project at https://logfire.pydantic.dev, create a write token, put it in `.env` as `LOGFIRE_TOKEN`.
2. LangSmith: create a free key at https://smith.langchain.com, put it in `.env` as `LANGSMITH_API_KEY`.
3. Optional standalone MCP server: `cd apps/api && uv run python -m app.mcp_server.server`, then `MCP_SERVER_URL=http://127.0.0.1:8765/mcp` in `.env` (compose does this for you).

Startup logs say what is live: `Logfire: ON...` / `Logfire: instrumented, but LOGFIRE_TOKEN is empty...`, `LangSmith: ON...` / `LangSmith: tracing is on but LANGSMITH_API_KEY is empty...`, and `MCP tools: http mode` / `MCP tools: in-process mode`.

Never commit `.env`. It is in `.gitignore`.

## Free-only rule
No paid provider is used. `LLM_ALLOW_PAID_FALLBACK=false`. Embeddings are `fastembed` (local) by default; `EMBEDDING_PROVIDER=gemini`, `openai`, `google`, `cohere` and `voyage` are refused at startup.
