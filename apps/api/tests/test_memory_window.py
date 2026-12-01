from app.memory.window import build_window, estimate_tokens, summarize_turns


def _turns(n, size=200):
    out = []
    for i in range(n):
        out.append(("user", f"question {i} " + "x" * size))
        out.append(("assistant", f"answer {i} " + "y" * size))
    return out


def test_everything_kept_when_it_fits():
    w = build_window(_turns(2), budget=2000)
    assert len(w.kept) == 4 and w.dropped == []


def test_budget_drops_oldest_and_keeps_newest_last():
    turns = _turns(30)
    w = build_window(turns, budget=600)
    assert w.dropped and w.kept
    assert w.kept[-1] == turns[-1]
    assert w.tokens <= 600
    assert len(w.kept) + len(w.dropped) == len(turns)
    assert turns[: len(w.dropped)] == w.dropped  # dropped are the oldest, in order


def test_single_oversized_turn_is_truncated_not_dropped():
    w = build_window([("user", "z" * 50000)], budget=300)
    assert len(w.kept) == 1 and estimate_tokens(w.kept[0][1]) <= 110


def test_arabic_costs_more_tokens_per_char():
    assert estimate_tokens("س" * 100) > estimate_tokens("a" * 100)


def test_summary_extends_and_stays_capped_and_redacted():
    s = summarize_turns([("user", "my key is sk-abcdefghijklmnopqrstuvwx1234 ok")])
    assert "sk-abcdefghijklmnopqrstuvwx1234" not in s
    for i in range(200):
        s = summarize_turns([("user", f"turn number {i} " + "w" * 100)], s)
    assert len(s) <= 1200 and "turn number 199" in s and "turn number 0 " not in s
