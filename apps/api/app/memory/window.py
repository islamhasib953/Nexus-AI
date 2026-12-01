"""Short-term memory: a token-budgeted rolling window with a summary of older turns.

Public pattern: keep the newest turns verbatim, fold older turns into a short summary, never
exceed a token budget (see docs/memory-design.md). Summaries are extractive: no model call.
"""

import math
import os
import re
from dataclasses import dataclass

from app.security.guard import redact

DEFAULT_BUDGET = 1500
SUMMARY_MAX_CHARS = 1200
TURN_MAX_TOKENS = 400
_ARABIC = re.compile(r"[\u0600-\u06FF]")


def history_budget() -> int:
    try:
        return max(200, int(os.environ.get("MEMORY_HISTORY_TOKEN_BUDGET", DEFAULT_BUDGET)))
    except ValueError:
        return DEFAULT_BUDGET


def estimate_tokens(text: str) -> int:
    """Cheap length heuristic: about 4 chars per token for Latin text, 2.5 for Arabic."""
    if not text:
        return 0
    per = 2.5 if _ARABIC.search(text) else 4.0
    return max(1, math.ceil(len(text) / per))


def _truncate_to_tokens(text: str, tokens: int) -> str:
    per = 2.5 if _ARABIC.search(text) else 4.0
    limit = int(tokens * per)
    return text if len(text) <= limit else text[:limit].rstrip() + " ..."


@dataclass
class Window:
    kept: list[tuple[str, str]]
    dropped: list[tuple[str, str]]
    tokens: int
    budget: int


def build_window(
    history: list[tuple[str, str]], budget: int | None = None, reserve: int = 0
) -> Window:
    """Newest turns that fit `budget - reserve` tokens. The newest turn is always kept."""
    budget = budget or history_budget()
    room = max(100, budget - reserve)
    cap = max(60, min(TURN_MAX_TOKENS, room // 3))
    kept: list[tuple[str, str]] = []
    used = 0
    for i in range(len(history) - 1, -1, -1):
        role, text = history[i]
        text = _truncate_to_tokens(text, cap)
        cost = estimate_tokens(text) + 4
        if kept and used + cost > room:
            return Window(kept, list(history[: i + 1]), used, budget)
        kept.insert(0, (role, text))
        used += cost
    return Window(kept, [], used, budget)


def _line(role: str, text: str) -> str:
    text = redact(" ".join(text.split()))
    if role == "user":
        return "user: " + text[:140]
    return "assistant: " + text[:80]


def summarize_turns(turns: list[tuple[str, str]], previous: str = "") -> str:
    """Extend the rolling summary with turns that fell out of the window."""
    lines = [ln for ln in previous.split("\n") if ln.strip()]
    lines.extend(_line(r, t) for r, t in turns if t.strip())
    text = "\n".join(lines)
    while len(text) > SUMMARY_MAX_CHARS and len(lines) > 1:
        lines.pop(0)  # oldest detail goes first
        text = "\n".join(lines)
    return text[:SUMMARY_MAX_CHARS]
