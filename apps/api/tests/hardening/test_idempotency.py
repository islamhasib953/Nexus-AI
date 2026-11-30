"""Idempotency-Key: one effect per key, safe retries, and no cache poisoning from errors."""

import asyncio
import json
from types import SimpleNamespace

from app.core.idempotency import IdempotencyMiddleware, IdempotencyStore, Stored
from tests.hardening.conftest import API, Env

KEY = {"Idempotency-Key": "hardening-key-0001"}


def conversations(env: Env, who: str) -> list[dict]:
    return env.client.get(f"{API}/conversations", headers=env.h(who)).json()["items"]


def test_retried_create_runs_once_and_replays_the_first_answer(env: Env):
    headers = env.h("ana", KEY)
    first = env.client.post(f"{API}/conversations", json={"title": "Retry me"}, headers=headers)
    second = env.client.post(f"{API}/conversations", json={"title": "Retry me"}, headers=headers)
    assert first.status_code == 201 and second.status_code == 201
    assert second.json() == first.json()
    assert second.headers.get("idempotent-replay") == "true"
    assert "idempotent-replay" not in first.headers
    titles = [c["title"] for c in conversations(env, "ana")]
    assert titles.count("Retry me") == 1


def test_double_submitted_chat_message_creates_one_run(env: Env):
    conversation = env.new_conversation("ana")
    headers = env.h("ana", {"Idempotency-Key": "hardening-run-key-1"})
    first = env.start_run("ana", conversation, "check my last order", headers=headers)
    second = env.start_run("ana", conversation, "check my last order", headers=headers)
    assert first.status_code == 202 and second.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    from app.persistence.models import Run

    with env.db() as db:
        assert len(db.query(Run).filter(Run.conversation_id == conversation).all()) == 1


def test_without_a_key_nothing_changes(env: Env):
    headers = env.h("ana")
    env.client.post(f"{API}/conversations", json={"title": "Plain"}, headers=headers)
    env.client.post(f"{API}/conversations", json={"title": "Plain"}, headers=headers)
    assert [c["title"] for c in conversations(env, "ana")].count("Plain") == 2


def test_different_keys_are_different_requests(env: Env):
    env.client.post(
        f"{API}/conversations",
        json={"title": "Two keys"},
        headers=env.h("ana", {"Idempotency-Key": "hardening-key-aaaa"}),
    )
    env.client.post(
        f"{API}/conversations",
        json={"title": "Two keys"},
        headers=env.h("ana", {"Idempotency-Key": "hardening-key-bbbb"}),
    )
    assert [c["title"] for c in conversations(env, "ana")].count("Two keys") == 2


def test_keys_are_scoped_per_caller_and_per_route(env: Env):
    shared = {"Idempotency-Key": "hardening-shared-key"}
    ana = env.client.post(
        f"{API}/conversations", json={"title": "Ana only"}, headers=env.h("ana", shared)
    )
    omar = env.client.post(
        f"{API}/conversations", json={"title": "Ana only"}, headers=env.h("omar", shared)
    )
    assert ana.status_code == 201 and omar.status_code == 201
    assert ana.json()["id"] != omar.json()["id"]
    # the same key on another route is another request
    document = env.client.post(
        f"{API}/knowledge/documents",
        json={"title": "Note", "content": "Private note body."},
        headers=env.h("ana", shared),
    )
    assert document.status_code == 201


def test_malformed_key_is_refused_and_nothing_is_created(env: Env):
    for bad in ("short", "has spaces here", "x" * 200, "semi;colon;key"):
        response = env.client.post(
            f"{API}/conversations",
            json={"title": "Should not exist"},
            headers=env.h("ana", {"Idempotency-Key": bad}),
        )
        assert response.status_code == 400, bad
        assert response.json()["error"]["code"] == "invalid_idempotency_key"
    assert conversations(env, "ana") == []


def test_a_failed_request_is_not_replayed(env: Env):
    headers = env.h("ana", {"Idempotency-Key": "hardening-poison-key"})
    bad = env.client.post(f"{API}/conversations", json={"title": ""}, headers=headers)
    assert bad.status_code == 422
    good = env.client.post(f"{API}/conversations", json={"title": "Fixed"}, headers=headers)
    assert good.status_code == 201
    assert [c["title"] for c in conversations(env, "ana")] == ["Fixed"]


def test_non_json_responses_are_not_replayed(env: Env):
    conversation = env.new_conversation("ana")
    headers = env.h("ana", {"Idempotency-Key": "hardening-delete-key"})
    first = env.client.delete(f"{API}/conversations/{conversation}", headers=headers)
    second = env.client.delete(f"{API}/conversations/{conversation}", headers=headers)
    assert first.status_code == 204
    assert second.status_code == 404


def test_anonymous_writes_are_never_replayed(env: Env):
    key = {"Idempotency-Key": "hardening-anon-key"}
    first = env.client.post(
        f"{API}/auth/login",
        json={"email": "ana.customer@example.test", "password": "wrong"},
        headers=key,
    )
    second = env.client.post(
        f"{API}/auth/login",
        json={"email": "ana.customer@example.test", "password": "wrong"},
        headers=key,
    )
    assert first.status_code == second.status_code == 401
    assert "idempotent-replay" not in second.headers


def test_idempotency_can_be_switched_off(env: Env):
    env.client.app.state.settings.idempotency_enabled = False
    headers = env.h("ana", {"Idempotency-Key": "hardening-off-key"})
    env.client.post(f"{API}/conversations", json={"title": "Twice"}, headers=headers)
    env.client.post(f"{API}/conversations", json={"title": "Twice"}, headers=headers)
    assert [c["title"] for c in conversations(env, "ana")].count("Twice") == 2


# ---- store and middleware units ---------------------------------------------------------------


def test_store_expires_entries_after_the_ttl():
    store = IdempotencyStore(ttl_seconds=10)
    outcome, _ = store.begin("k", now=100.0)
    assert outcome == "new"
    store.finish("k", Stored(200, [], b"{}", created=100.0))
    assert store.begin("k", now=105.0)[0] == "done"
    assert store.begin("k", now=111.0)[0] == "new"


def test_store_reports_an_in_flight_request():
    store = IdempotencyStore(ttl_seconds=10)
    assert store.begin("k", now=1.0)[0] == "new"
    assert store.begin("k", now=2.0)[0] == "in_progress"
    store.finish("k", None)
    assert store.begin("k", now=3.0)[0] == "new"


def test_middleware_answers_409_while_the_first_request_is_still_running():
    settings = SimpleNamespace(idempotency_enabled=True, idempotency_ttl_seconds=60)
    state = SimpleNamespace(settings=settings)
    release = asyncio.Event()

    async def slow_app(scope, receive, send):
        await release.wait()
        body = json.dumps({"ok": True}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": body})

    middleware = IdempotencyMiddleware(slow_app)

    def scope_for():
        return {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/conversations",
            "headers": [
                (b"authorization", b"Bearer hardening-token"),
                (b"idempotency-key", b"in-flight-key-1"),
            ],
            "app": SimpleNamespace(state=state),
        }

    async def run():
        first_messages: list[dict] = []
        second_messages: list[dict] = []

        async def receive():
            return {"type": "http.request", "body": b"{}", "more_body": False}

        async def send_first(message):
            first_messages.append(message)

        async def send_second(message):
            second_messages.append(message)

        first = asyncio.create_task(middleware(scope_for(), receive, send_first))
        await asyncio.sleep(0.05)
        await middleware(scope_for(), receive, send_second)
        release.set()
        await first
        return first_messages, second_messages

    first_messages, second_messages = asyncio.run(run())
    statuses = [m["status"] for m in second_messages if m["type"] == "http.response.start"]
    assert statuses == [409]
    body = b"".join(
        m.get("body", b"") for m in second_messages if m["type"] == "http.response.body"
    )
    assert b"idempotency_in_progress" in body
    first_status = [m["status"] for m in first_messages if m["type"] == "http.response.start"]
    assert first_status == [200]
