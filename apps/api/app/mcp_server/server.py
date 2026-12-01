"""MCP server (official `mcp` SDK, streamable HTTP). Run: python -m app.mcp_server.server

Tools here are public-information and utility tools only. It has no database access and no
company data, so the API screens every query before it reaches this process.
"""

import os

from mcp.server.fastmcp import FastMCP

from app.mcp_server import impl

mcp = FastMCP(
    "nexus-tools",
    host=os.environ.get("MCP_SERVER_HOST", "127.0.0.1"),
    port=int(os.environ.get("MCP_SERVER_PORT", "8765")),
    stateless_http=True,
)


@mcp.tool()
def web_search(query: str) -> dict:
    """Search the public web (DuckDuckGo, no key). Public information only."""
    return impl.web_search(query)


@mcp.tool()
def calculate(expression: str) -> dict:
    """Evaluate a short arithmetic expression (numbers and + - * / ** %)."""
    return impl.safe_calculate(expression)


@mcp.tool()
def convert_units(value: float, from_unit: str, to_unit: str) -> dict:
    """Convert length, mass, volume or temperature (c, f, k)."""
    return impl.convert_units(value, from_unit, to_unit)


@mcp.tool()
def current_time(timezone: str = "UTC") -> dict:
    """Current date and time in an IANA timezone, for example Africa/Cairo."""
    return impl.current_time(timezone)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
