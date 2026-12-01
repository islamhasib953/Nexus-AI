"""Client for the Nexus MCP server (official `mcp` SDK).

Sync wrapper so the existing sync pipeline can call it. A new session per call keeps it simple
and stateless. Two ways to reach the server, both over the MCP protocol:

- MCP_SERVER_URL set: streamable HTTP to the standalone server (the compose `mcp` service).
- MCP_SERVER_URL empty: the same app/mcp_server in-process, over in-memory MCP streams.
"""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from typing import Any

from app.core.config import get_settings

# Successful MCP calls of the current request, so the pipeline can trace "mcp" as the source.
_CALLS: ContextVar[list[dict[str, str]] | None] = ContextVar("mcp_calls", default=None)


def start_recording() -> None:
    _CALLS.set([])


def recorded_calls() -> list[dict[str, str]]:
    return list(_CALLS.get() or [])


class MCPUnavailable(RuntimeError):
    """The MCP server did not answer or the tool call failed."""


def _run(coro_factory):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())
    with ThreadPoolExecutor(max_workers=1) as pool:  # called from inside a running loop
        return pool.submit(lambda: asyncio.run(coro_factory())).result()


def _unpack(result: Any) -> dict:
    if getattr(result, "isError", False):
        text = " ".join(getattr(c, "text", "") for c in result.content)[:200]
        raise MCPUnavailable(text or "MCP tool failed.")
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured.get("result", structured) if set(structured) == {"result"} else structured
    for part in result.content:
        text = getattr(part, "text", None)
        if text:
            try:
                value = json.loads(text)
            except ValueError:
                return {"text": text}
            return value if isinstance(value, dict) else {"result": value}
    return {}


class MCPToolClient:
    def __init__(self, url: str, timeout_seconds: float = 15.0) -> None:
        self.url = url
        self.timeout = timeout_seconds

    @property
    def enabled(self) -> bool:
        return True  # empty URL means the in-process server; MCP tools are always reachable

    @property
    def mode(self) -> str:
        return "http" if self.url else "in-process"

    async def _with_session(self, fn):
        if self.url:
            import httpx
            from mcp import ClientSession
            from mcp.client.streamable_http import streamable_http_client

            async with httpx.AsyncClient(timeout=self.timeout) as http:
                async with streamable_http_client(self.url, http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        return await fn(session)
        from mcp.shared.memory import create_connected_server_and_client_session

        from app.mcp_server.server import mcp as in_process_server

        async with create_connected_server_and_client_session(in_process_server) as session:
            return await fn(session)

    def list_tools(self) -> list[dict[str, Any]]:
        async def go(session):
            listed = await session.list_tools()
            return [
                {"name": t.name, "description": t.description or "", "inputSchema": t.inputSchema}
                for t in listed.tools
            ]

        try:
            return _run(lambda: asyncio.wait_for(self._with_session(go), self.timeout))
        except Exception as error:
            raise MCPUnavailable("MCP server did not answer.") from error

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict:
        async def go(session):
            return await session.call_tool(name, arguments)

        try:
            result = _run(lambda: asyncio.wait_for(self._with_session(go), self.timeout))
        except MCPUnavailable:
            raise
        except Exception as error:
            raise MCPUnavailable("MCP server did not answer.") from error
        unpacked = _unpack(result)
        calls = _CALLS.get()
        if calls is not None:
            calls.append({"tool": name, "transport": self.mode})
        return unpacked


def get_mcp_client() -> MCPToolClient:
    settings = get_settings()
    return MCPToolClient(settings.mcp_server_url, settings.mcp_timeout_seconds)
