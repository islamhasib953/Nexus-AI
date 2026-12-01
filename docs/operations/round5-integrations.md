# Round 5: LangGraph, LangChain, MCP, Logfire, LangSmith

Everything here is free to run and off by default where it needs a key.

## What is wired in
| Piece | Where | What it does |
| --- | --- | --- |
| LangGraph | `apps/api/app/agents/pipeline.py` | The 5-agent chat pipeline is a `StateGraph`: guard_input, analyze, data, knowledge, write_review (loops up to `MAX_ROUNDS`), guard_output. Agents still exchange A2A messages (`/api/v1/a2a/agents`). The Postgres checkpointer seam is unchanged (`app/persistence/langgraph_store.py`). |
| LangChain | `apps/api/app/agents/lc_tools.py` | Each role-scoped tool is a LangChain `StructuredTool` (`langchain-core`). Calls still go through `run_tool`: role check, approval policy, scrubbing, audit. |
| MCP | `apps/api/app/mcp_server/`, `app/tools/mcp_client.py` | A real MCP server (official `mcp` SDK, streamable HTTP) with tools `web_search`, `calculate`, `convert_units`, `current_time`. The API calls it as an MCP client. Compose starts it as service `mcp`. |
| External web search | MCP `web_search` | DuckDuckGo through the `ddgs` package, no key. Queries are screened first (no secrets, emails, order numbers or customer names). Results are filtered for injected instructions. If the MCP server is down the tool falls back to Wikipedia. |
| Logfire | `app/core/observability.py` | Traces FastAPI, httpx and spans for every agent and tool call. On when `LOGFIRE_TOKEN` is set. |
| LangSmith | same file | Traces LangGraph and LangChain runs. On when `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` are set. `LANGSMITH_HIDE_PAYLOADS=true` (default) sends structure and timing only, not prompts or answers. |

## Turn each on
1. Logfire: create a free project at https://logfire.pydantic.dev, create a write token, put it in `.env` as `LOGFIRE_TOKEN`.
2. LangSmith: create a free key at https://smith.langchain.com, set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`.
3. MCP without Docker: `cd apps/api && uv run python -m app.mcp_server.server`, then `MCP_SERVER_URL=http://127.0.0.1:8765/mcp` in `.env`.

Never commit `.env`. It is in `.gitignore`.

## Free-only rule
No paid provider is used. `LLM_ALLOW_PAID_FALLBACK=false`. Embeddings are `fastembed` (local) by default; `EMBEDDING_PROVIDER=gemini`, `openai`, `google`, `cohere` and `voyage` are refused at startup.
