"""Latency budgets for the hot paths, measured in-process against a seeded app.

The numbers are deliberately generous: they catch a path that becomes quadratic or starts
hitting the network in a loop, not small machine-to-machine differences. Run
`scripts/hardening_load.py` for the fuller report (p50/p95/p99, concurrency, error counts).
"""

import statistics
from time import perf_counter

from tests.hardening.conftest import API, Env, Factory

SAMPLES = 12


def timed(call, samples: int = SAMPLES) -> list[float]:
    durations = []
    for _ in range(samples):
        started = perf_counter()
        response = call()
        durations.append(perf_counter() - started)
        assert response.status_code < 500, response.text
    return durations


def p95(durations: list[float]) -> float:
    ordered = sorted(durations)
    index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return ordered[index]


def test_health_is_fast(env: Env):
    durations = timed(lambda: env.client.get(f"{API}/health/live"), 30)
    assert p95(durations) < 0.25, p95(durations)


def test_login_stays_within_budget(make_env: Factory):
    env: Env = make_env()
    body = {"email": "ana.customer@example.test", "password": "Nexus#Demo2026"}
    durations = timed(lambda: env.client.post(f"{API}/auth/login", json=body), 10)
    assert p95(durations) < 0.75, p95(durations)


def test_conversation_list_stays_within_budget(env: Env):
    headers = env.h("ana")
    for index in range(10):
        env.new_conversation("ana", f"Conversation {index}")
    durations = timed(lambda: env.client.get(f"{API}/conversations", headers=headers))
    assert p95(durations) < 0.5, p95(durations)


def test_creating_a_conversation_stays_within_budget(env: Env):
    headers = env.h("ana")
    durations = timed(
        lambda: env.client.post(f"{API}/conversations", json={"title": "Latency"}, headers=headers)
    )
    assert p95(durations) < 0.6, p95(durations)


def test_starting_a_run_stays_within_budget(env: Env):
    conversation = env.new_conversation("ana")
    durations = timed(lambda: env.start_run("ana", conversation, "hello"))
    assert p95(durations) < 1.0, p95(durations)


def test_a_full_mock_chat_turn_stays_within_budget(env: Env):
    conversation = env.new_conversation("ana")
    headers = env.h("ana")
    durations = timed(
        lambda: env.client.post(
            f"{API}/conversations/{conversation}/runs",
            json={"content": "where is my order?"},
            headers=headers,
        ),
        5,
    )
    median = statistics.median(durations)
    assert median < 1.5, median
