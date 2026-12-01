import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from app.core import observability
from app.core.config import Settings
from app.mcp_server import impl
from app.tools.mcp_client import MCPToolClient, MCPUnavailable


def test_gemini_embeddings_rejected():
    with pytest.raises(ValueError, match="paid or credit-based"):
        Settings(embedding_provider="gemini")


def test_telemetry_wired_but_sends_nothing_without_keys():
    s = Settings()
    # Logfire and LangSmith are on by default; with no keys nothing leaves the process.
    assert observability.configure_observability(s) == {"logfire": False, "langsmith": False}
    with observability.span("noop", a=1):
        pass


def test_langsmith_hides_payloads_by_default(monkeypatch):
    for k in (
        "LANGSMITH_HIDE_INPUTS",
        "LANGSMITH_HIDE_OUTPUTS",
        "LANGSMITH_TRACING",
        "LANGSMITH_API_KEY",
        "LANGSMITH_PROJECT",
        "LANGSMITH_ENDPOINT",
    ):
        monkeypatch.setenv(k, "")  # monkeypatch restores these after the test
    s = Settings(langsmith_tracing=True, langsmith_api_key="test-not-real")
    assert observability.configure_langsmith(s) is True
    import os

    assert os.environ["LANGSMITH_HIDE_INPUTS"] == "true"
    monkeypatch.setattr(observability, "_state", {"logfire": None, "langsmith": False})


def test_impl_tools():
    assert impl.safe_calculate("2+3*4")["result"] == 14
    with pytest.raises(ValueError):
        impl.safe_calculate("__import__('os')")
    with pytest.raises(ValueError):
        impl.safe_calculate("9**99")
    assert impl.convert_units(10, "km", "mi")["result"] == pytest.approx(6.2137, rel=1e-3)
    assert impl.convert_units(100, "c", "f")["result"] == 212
    with pytest.raises(ValueError):
        impl.convert_units(1, "km", "kg")
    assert impl.current_time("Africa/Cairo")["timezone"] == "Africa/Cairo"
    with pytest.raises(ValueError):
        impl.current_time("Nowhere/Land")
    out = impl.web_search(
        "fastapi", search=lambda q, n: [{"title": "t", "snippet": "s", "url": "u"}]
    )
    assert out["results"][0]["title"] == "t"


def test_client_defaults_to_in_process_server():
    # Empty URL: the same app/mcp_server, reached in-process over the MCP protocol.
    client = MCPToolClient("")
    assert client.enabled
    assert client.mode == "in-process"
    assert {t["name"] for t in client.list_tools()} == {
        "web_search",
        "calculate",
        "convert_units",
        "current_time",
    }
    assert client.call_tool("calculate", {"expression": "6*7"})["result"] == 42


@pytest.fixture()
def mcp_server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    api_dir = Path(__file__).resolve().parents[2]
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.mcp_server.server"],
        cwd=api_dir,
        env={**__import__("os").environ, "MCP_SERVER_PORT": str(port)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}/mcp"
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    yield url
    proc.terminate()
    proc.wait(timeout=10)


def test_real_mcp_roundtrip(mcp_server):
    client = MCPToolClient(mcp_server)
    names = {t["name"] for t in client.list_tools()}
    assert names == {"web_search", "calculate", "convert_units", "current_time"}
    assert client.call_tool("calculate", {"expression": "6*7"})["result"] == 42
    assert client.call_tool("convert_units", {"value": 1, "from_unit": "kg", "to_unit": "lb"})[
        "result"
    ] == pytest.approx(2.204623, rel=1e-4)


def test_auto_provider_uses_mcp_by_default():
    from app.memory import search

    assert search._provider_mode() == "mcp"


def test_search_uses_mcp_and_falls_back(monkeypatch):
    from app.memory import search
    from app.tools import mcp_client

    class Fake:
        enabled = True

        def call_tool(self, name, args):
            return {"results": [{"title": "T", "snippet": "S", "url": "https://example.org/x"}]}

    monkeypatch.setattr(mcp_client, "get_mcp_client", lambda: Fake())
    assert search.fetch_mcp("python")[0]["url"] == "https://example.org/x"

    class Down:
        def call_tool(self, name, args):
            raise MCPUnavailable("down")

    monkeypatch.setattr(mcp_client, "get_mcp_client", lambda: Down())
    monkeypatch.setattr(search, "fetch_wikipedia", lambda q: [{"url": "wiki"}])
    assert search.fetch_mcp("python") == [{"url": "wiki"}]


def test_pipeline_is_a_langgraph_graph(tmp_path):
    from app.agents.pipeline import ChatPipeline

    pipeline = ChatPipeline.__new__(ChatPipeline)
    pipeline.bus = None
    graph = pipeline._build_graph().get_graph()
    assert {"guard_input", "analyze", "data", "knowledge", "write_review", "guard_output"} <= set(
        graph.nodes
    )


def test_tools_are_langchain_structured_tools():
    from app.agents.lc_tools import build_langchain_tool
    from app.core.auth import Principal
    from langchain_core.tools import StructuredTool

    tool = build_langchain_tool(None, Principal("u", "o", "customer", "customer"), "convert_units")
    assert isinstance(tool, StructuredTool)
    out = tool.invoke({"value": 5, "from_unit": "km", "to_unit": "m"})
    assert out["result"] == 5000
