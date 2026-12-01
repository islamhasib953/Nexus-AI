"""MCP is a traced answer source, in-process and over a real MCP server process."""

import pytest
from app.tools import mcp_client
from app.tools.mcp_client import MCPToolClient
from tests.round5.test_round5 import mcp_server  # noqa: F401  (real server process fixture)
from tests.test_memory_e2e import sources
from tests.test_pipeline import ask, login, make_client

ANA = "ana.customer@example.test"


def test_calculation_is_answered_by_mcp_in_process(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    answer, stream, _ = ask(client, ana, "calculate 12 * 7")
    assert "84" in answer
    src = sources(stream)
    assert src["answered_by"] == "mcp"
    assert src["steps"][0] == "memory:checked"
    assert "tools:mcp" in src["steps"]
    assert '"transport": "in-process"' in stream


def test_calculation_over_real_mcp_server_process(tmp_path, mcp_server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mcp_client, "get_mcp_client", lambda: MCPToolClient(mcp_server))
    client = make_client(tmp_path)
    ana = login(client, ANA)
    answer, stream, _ = ask(client, ana, "calculate 9 * 9")
    assert "81" in answer
    assert sources(stream)["answered_by"] == "mcp"
    assert '"transport": "http"' in stream


def test_falls_back_to_local_and_is_traced_as_calculator(tmp_path, monkeypatch):
    class Down:
        enabled = True
        mode = "http"

        def call_tool(self, name, arguments):
            raise mcp_client.MCPUnavailable("down")

    monkeypatch.setattr(mcp_client, "get_mcp_client", lambda: Down())
    client = make_client(tmp_path)
    ana = login(client, ANA)
    answer, stream, _ = ask(client, ana, "calculate 6 * 7")
    assert "42" in answer
    src = sources(stream)
    assert src["answered_by"] == "tools" and "tools:calculator" in src["steps"]


def test_memory_still_wins_over_mcp(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    ask(client, ana, "My name is Islam")
    _, stream, _ = ask(client, ana, "what is my name")
    assert sources(stream)["answered_by"] == "memory"
    assert sources(stream)["steps"] == ["memory:long_term"]


@pytest.mark.parametrize("bad", ["calculate 1 / 0"])
def test_bad_input_not_sent_to_mcp(tmp_path, bad):
    client = make_client(tmp_path)
    ana = login(client, ANA)
    _, stream, _ = ask(client, ana, bad)
    assert "mcp" not in sources(stream).get("steps", [""])[-1:]
