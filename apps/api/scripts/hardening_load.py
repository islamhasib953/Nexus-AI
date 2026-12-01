"""Load and latency report for the hot paths, plus the rate limiter's behaviour under load.

Runs in-process against a temporary SQLite database with the mock model, so it measures the
application (routing, auth, database, gate) rather than a model provider or the network.

    uv run python scripts/hardening_load.py --requests 60 --workers 8
    uv run python scripts/hardening_load.py --rate-limit-report

It prints a table and exits non-zero if any request returned 5xx or a latency budget was
exceeded, so it can gate a release step.
"""

import argparse
import statistics
import sys
import tempfile
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

from app.core.config import Settings
from app.main import create_app
from app.retail.seed import seed_demo
from fastapi.testclient import TestClient

API = "/api/v1"
PASSWORD = "Nexus#Demo2026"
BUDGETS_MS = {
    "GET /api/v1/health/live": 250.0,
    "GET /api/v1/conversations": 500.0,
    "POST /api/v1/conversations": 700.0,
    "POST /api/v1/conversations/{id}/runs": 1200.0,
    "GET /api/v1/approvals": 500.0,
    "GET /api/v1/memory/items": 500.0,
    "POST /api/v1/a2a (tasks/send)": 3000.0,
}


@dataclass
class Result:
    label: str
    durations: list[float] = field(default_factory=list)
    statuses: Counter = field(default_factory=Counter)


def build_client(database: Path, **overrides) -> TestClient:
    settings = Settings(
        database_url=f"sqlite:///{database}",
        identity_provider="local",
        chat_engine="pipeline",
        **overrides,
    )
    client = TestClient(create_app(settings))
    client.__enter__()
    with client.app.state.database.session_factory() as db:
        seed_demo(db, client.app.state.documents)
    return client


def login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def measure(label: str, call, times: int, result: Result) -> None:
    for _ in range(times):
        started = perf_counter()
        response = call()
        result.durations.append((perf_counter() - started) * 1000)
        result.statuses[response.status_code] += 1


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))
    return ordered[index]


def report(results: list[Result]) -> int:
    failures = 0
    print(f"{'path':45} {'n':>4} {'p50':>8} {'p95':>8} {'p99':>8} {'max':>8}  statuses")
    for result in results:
        if not result.durations:
            continue
        p95 = percentile(result.durations, 0.95)
        print(
            f"{result.label:45} {len(result.durations):>4} "
            f"{statistics.median(result.durations):>8.1f} "
            f"{p95:>8.1f} {percentile(result.durations, 0.99):>8.1f} "
            f"{max(result.durations):>8.1f}  {dict(result.statuses)}"
        )
        budget = BUDGETS_MS.get(result.label)
        if budget and p95 > budget:
            print(f"  BUDGET MISSED: p95 {p95:.1f} ms > {budget:.1f} ms")
            failures += 1
        if any(code >= 500 for code in result.statuses):
            print("  SERVER ERROR under load")
            failures += 1
    return failures


def run_load(requests: int, workers: int) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        client = build_client(
            Path(tmp) / "load.db",
            rate_limit_runs_per_minute=10000,
            rate_limit_per_minute=100000,
            rate_limit_auth_per_minute=10000,
        )
        headers = login(client, "ana.customer@example.test")
        admin = login(client, "admin@nexusretail.test")
        conversation = client.post(f"{API}/conversations", json={"title": "Load"}, headers=headers)
        conversation_id = conversation.json()["id"]

        endpoints = {
            "GET /api/v1/health/live": lambda: client.get(f"{API}/health/live"),
            "GET /api/v1/conversations": lambda: client.get(
                f"{API}/conversations", headers=headers
            ),
            "POST /api/v1/conversations": lambda: client.post(
                f"{API}/conversations", json={"title": "Load"}, headers=headers
            ),
            "POST /api/v1/conversations/{id}/runs": lambda: client.post(
                f"{API}/conversations/{conversation_id}/runs",
                json={"content": "hello"},
                headers=headers,
            ),
            "GET /api/v1/approvals": lambda: client.get(f"{API}/approvals", headers=admin),
            "GET /api/v1/memory/items": lambda: client.get(f"{API}/memory/items", headers=headers),
            "POST /api/v1/a2a (tasks/send)": lambda: client.post(
                f"{API}/a2a",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": "load",
                    "method": "tasks/send",
                    "params": {
                        "id": uuid.uuid4().hex[:30],
                        "context_id": "load",
                        "message": {
                            "role": "user",
                            "parts": [{"mode": "text", "content": "what is my name"}],
                        },
                    },
                },
            ),
        }
        results = {label: Result(label) for label in endpoints}
        per_endpoint = max(1, requests // len(endpoints))
        threads = []
        for label, call in endpoints.items():
            for _ in range(workers):
                thread = threading.Thread(
                    target=measure, args=(label, call, per_endpoint, results[label])
                )
                threads.append(thread)
        started = perf_counter()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        elapsed = perf_counter() - started
        total = sum(len(r.durations) for r in results.values())
        print(f"{total} requests in {elapsed:.2f}s across {workers} workers per endpoint\n")
        return report(list(results.values()))


def run_rate_limit_report() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        client = build_client(
            Path(tmp) / "limits.db",
            rate_limit_auth_per_minute=3,
            rate_limit_runs_per_minute=2,
            rate_limit_per_minute=5,
        )
        headers = login(client, "omar.customer@example.test")  # sign in before the bucket is spent
        body = {"email": "ana.customer@example.test", "password": "wrong"}
        statuses = [client.post(f"{API}/auth/login", json=body).status_code for _ in range(5)]
        print(f"login attempts (limit 3/min): {statuses}")
        reads = [client.get(f"{API}/account", headers=headers).status_code for _ in range(7)]
        print(f"authenticated reads (limit 5/min): {reads}")
        health = [client.get(f"{API}/health/live").status_code for _ in range(10)]
        print(f"health probes while throttled: {set(health)}")
        limited = client.post(f"{API}/auth/login", json=body)
        print(f"retry-after on 429: {limited.headers.get('retry-after')} s")
        ok = (
            statuses[:2] == [401, 401]
            and 429 in statuses[2:]
            and reads.count(429) == 2
            and set(health) == {200}
        )
        print("rate limiter behaves as configured" if ok else "RATE LIMITER MISMATCH")
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=60)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--rate-limit-report", action="store_true")
    args = parser.parse_args()
    failures = run_load(args.requests, args.workers)
    failures += run_rate_limit_report()
    print("\nresult:", "ok" if failures == 0 else f"{failures} problem(s)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
