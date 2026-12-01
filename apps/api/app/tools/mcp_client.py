"""Client for the Nexus MCP server (official `mcp` SDK, streamable HTTP).

Sync wrapper so the existing sync pipeline can call it. A new session per call keeps it simple
and stateless; the server runs with stateless HTTP.
"""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.core.config import get_settings


class MCPUnavailable(RuntimeError):
    """The MCP server is not configured or did not answer."""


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
        return bool(self.url)

    async def _with_session(self, fn):
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        async with httpx.AsyncClient(timeout=self.timeout) as http:
            async with streamable_http_client(self.url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return await fn(session)

    def list_tools(self) -> list[dict[str, Any]]:
        if not self.enabled:
            raise MCPUnavailable("MCP server is not configured.")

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
        if not self.enabled:
            raise MCPUnavailable("MCP server is not configured.")

        async def go(session):
            return await session.call_tool(name, arguments)

        try:
            result = _run(lambda: asyncio.wait_for(self._with_session(go), self.timeout))
        except MCPUnavailable:
            raise
        except Exception as error:
            raise MCPUnavailable("MCP server did not answer.") from error
        return _unpack(result)


def get_mcp_client() -> MCPToolClient:
    settings = get_settings()
    return MCPToolClient(settings.mcp_server_url, settings.mcp_timeout_seconds)
