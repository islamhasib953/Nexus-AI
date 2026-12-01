"""Pure tool functions behind the MCP server. No database, no company data, no secrets.

The API also imports these directly as a fallback when no MCP server is configured, so a tool
behaves the same either way.
"""

import ast
import operator
from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_QUERY = 200
MAX_RESULTS = 5

_OPS: dict[type, Callable] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 10:
            raise ValueError("Exponent too large.")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("Only numbers and + - * / ** % are allowed.")


def safe_calculate(expression: str) -> dict:
    expression = (expression or "").strip()
    if not expression or len(expression) > 120:
        raise ValueError("Give a short arithmetic expression.")
    value = _eval(ast.parse(expression, mode="eval").body)
    return {"expression": expression, "result": round(float(value), 10)}


_LENGTH = {
    "mm": 0.001,
    "cm": 0.01,
    "m": 1.0,
    "km": 1000.0,
    "in": 0.0254,
    "ft": 0.3048,
    "mi": 1609.344,
}
_MASS = {"g": 0.001, "kg": 1.0, "lb": 0.45359237, "oz": 0.028349523125}
_VOLUME = {"ml": 0.001, "l": 1.0, "gal": 3.785411784}
_FAMILIES = {"length": _LENGTH, "mass": _MASS, "volume": _VOLUME}


def convert_units(value: float, from_unit: str, to_unit: str) -> dict:
    a, b = from_unit.strip().lower(), to_unit.strip().lower()
    if {a, b} <= {"c", "f", "k"}:
        celsius = {"c": value, "f": (value - 32) * 5 / 9, "k": value - 273.15}[a]
        out = {"c": celsius, "f": celsius * 9 / 5 + 32, "k": celsius + 273.15}[b]
        return {"value": value, "from": a, "to": b, "result": round(out, 4)}
    for table in _FAMILIES.values():
        if a in table and b in table:
            return {
                "value": value,
                "from": a,
                "to": b,
                "result": round(value * table[a] / table[b], 6),
            }
    raise ValueError(f"Cannot convert {from_unit} to {to_unit}.")


def current_time(timezone: str = "UTC") -> dict:
    try:
        zone = ZoneInfo(timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Unknown timezone. Use a name like Africa/Cairo.") from None
    now = datetime.now(UTC).astimezone(zone)
    return {
        "timezone": str(zone),
        "iso": now.isoformat(timespec="seconds"),
        "weekday": now.strftime("%A"),
    }


def duckduckgo_search(query: str, max_results: int = MAX_RESULTS) -> list[dict]:
    """Free web search with no API key (DuckDuckGo through the `ddgs` package)."""
    from ddgs import DDGS

    rows = DDGS(timeout=8).text(query, max_results=max_results) or []
    return [
        {"title": r.get("title", ""), "snippet": r.get("body", ""), "url": r.get("href", "")}
        for r in rows
    ]


def web_search(query: str, search: Callable[[str, int], list[dict]] | None = None) -> dict:
    query = " ".join((query or "").split())
    if not query or len(query) > MAX_QUERY:
        raise ValueError("Give a search query of at most 200 characters.")
    rows = (search or duckduckgo_search)(query, MAX_RESULTS)
    return {"query": query, "provider": "duckduckgo", "results": rows[:MAX_RESULTS]}
