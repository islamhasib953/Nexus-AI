"""Fails when a write tool or a write route has no policy entry."""

from app.main import create_app
from app.memory.tools import all_tools
from app.policy.defaults import ACTIONS, RISK_DEFAULTS, ROUTE_ACTIONS, ROUTE_ALLOWLIST, TOOL_ACTIONS

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def test_every_write_tool_has_a_policy_action():
    missing = [n for n, t in all_tools().items() if t.writes and n not in TOOL_ACTIONS]
    assert not missing, f"write tools without a policy entry: {missing}"


def test_mapped_tools_exist_and_actions_are_defined():
    tools = all_tools()
    assert [n for n in TOOL_ACTIONS if n not in tools] == []
    assert [a for a in TOOL_ACTIONS.values() if a not in ACTIONS] == []
    assert [a for a in ROUTE_ACTIONS.values() if a not in ACTIONS] == []


def test_every_action_has_a_valid_risk_and_default_rule():
    for name, spec in ACTIONS.items():
        assert spec.risk in RISK_DEFAULTS, name
        assert spec.rules, name
        for r in spec.rules:
            if r["mode"] in ("staff_approval", "confirm_staff"):
                assert r["approver_roles"], name


def test_every_write_route_is_gated_or_allowlisted_with_a_reason():
    app = create_app()
    seen = set()
    for path, item in app.openapi()["paths"].items():
        for method in item:
            if method.upper() in WRITE_METHODS:
                seen.add((method.upper(), path))
    ungated = [k for k in seen if k not in ROUTE_ACTIONS and k not in ROUTE_ALLOWLIST]
    assert not ungated, (
        f"write routes without a policy entry or allowlist reason: {sorted(ungated)}"
    )
    assert all(ROUTE_ALLOWLIST.values())
    stale = [k for k in {*ROUTE_ACTIONS, *ROUTE_ALLOWLIST} if k not in seen]
    assert not stale, f"registry entries for routes that do not exist: {stale}"
