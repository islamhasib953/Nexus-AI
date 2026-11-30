"""Rate limits: brute-force protection, per-caller buckets, exemptions and envelope shape."""

import pytest
from tests.hardening.conftest import API, EMAILS, PW, Env, Factory

ARABIC = "كثيرة"


def test_login_attempts_are_throttled_with_a_retry_after_header(make_env: Factory):
    env: Env = make_env(rate_limit_auth_per_minute=3)
    codes = [
        env.client.post(
            f"{API}/auth/login", json={"email": EMAILS["ana"], "password": "wrong-password"}
        ).status_code
        for _ in range(4)
    ]
    assert codes[:3] == [401, 401, 401]
    limited = env.client.post(
        f"{API}/auth/login", json={"email": EMAILS["ana"], "password": "wrong-password"}
    )
    assert limited.status_code == 429
    body = limited.json()["error"]
    assert body["code"] == "rate_limited" and body["retryable"] is True
    assert int(limited.headers["retry-after"]) >= 1
    assert limited.headers["x-ratelimit-scope"] == "auth"
    assert limited.headers["x-ratelimit-remaining"] == "0"
    assert body["details"][0]["scope"] == "auth"


def test_register_is_throttled_on_the_same_auth_bucket(make_env: Factory):
    env: Env = make_env(rate_limit_auth_per_minute=2)
    for index in range(2):
        env.client.post(
            f"{API}/auth/register",
            json={"email": f"new{index}@example.test", "password": PW},
        )
    blocked = env.client.post(
        f"{API}/auth/register", json={"email": "later@example.test", "password": PW}
    )
    assert blocked.status_code == 429


def test_spoofed_forwarded_for_does_not_escape_the_limit(make_env: Factory):
    env: Env = make_env(rate_limit_auth_per_minute=2)
    for index in range(2):
        env.client.post(
            f"{API}/auth/login",
            json={"email": EMAILS["ana"], "password": "nope"},
            headers={"X-Forwarded-For": f"203.0.113.{index}"},
        )
    blocked = env.client.post(
        f"{API}/auth/login",
        json={"email": EMAILS["ana"], "password": "nope"},
        headers={"X-Forwarded-For": "198.51.100.9"},
    )
    assert blocked.status_code == 429


def test_forwarded_for_is_used_when_the_deployment_trusts_the_proxy(make_env: Factory):
    env: Env = make_env(rate_limit_auth_per_minute=1, trust_proxy_headers=True)
    first = env.client.post(
        f"{API}/auth/login",
        json={"email": EMAILS["ana"], "password": "nope"},
        headers={"X-Forwarded-For": "203.0.113.1"},
    )
    second = env.client.post(
        f"{API}/auth/login",
        json={"email": EMAILS["ana"], "password": "nope"},
        headers={"X-Forwarded-For": "203.0.113.2"},
    )
    assert first.status_code == 401 and second.status_code == 401
    again = env.client.post(
        f"{API}/auth/login",
        json={"email": EMAILS["ana"], "password": "nope"},
        headers={"X-Forwarded-For": "203.0.113.1"},
    )
    assert again.status_code == 429


def test_each_caller_has_its_own_bucket(make_env: Factory):
    env: Env = make_env(rate_limit_per_minute=3)
    ana = env.h("ana")
    for _ in range(3):
        assert env.client.get(f"{API}/account", headers=ana).status_code == 200
    assert env.client.get(f"{API}/account", headers=ana).status_code == 429
    # another user's token is untouched by ana's spending
    assert env.client.get(f"{API}/account", headers=env.h("omar")).status_code == 200


def test_health_probes_stay_available_when_a_caller_is_throttled(make_env: Factory):
    env: Env = make_env(rate_limit_per_minute=1)
    ana = env.h("ana")
    env.client.get(f"{API}/account", headers=ana)
    assert env.client.get(f"{API}/account", headers=ana).status_code == 429
    for _ in range(5):
        assert env.client.get(f"{API}/health/live").status_code == 200


def test_chat_runs_are_throttled_before_a_run_row_is_created(make_env: Factory):
    env: Env = make_env(rate_limit_runs_per_minute=2)
    conversation = env.new_conversation("ana")
    assert env.start_run("ana", conversation, "hello").status_code == 202
    assert env.start_run("ana", conversation, "hello again").status_code == 202
    blocked = env.start_run("ana", conversation, "one more")
    assert blocked.status_code == 429
    from app.persistence.models import Run

    with env.db() as db:
        assert len(db.query(Run).filter(Run.conversation_id == conversation).all()) == 2


def test_upload_and_approval_decisions_have_their_own_tight_buckets(make_env: Factory):
    env: Env = make_env(rate_limit_uploads_per_minute=1)
    headers = env.h("ana")
    first = env.client.post(
        f"{API}/knowledge/upload",
        files={"file": ("a.txt", b"quarterly note", "text/plain")},
        headers=headers,
    )
    assert first.status_code == 201
    second = env.client.post(
        f"{API}/knowledge/upload",
        files={"file": ("b.txt", b"another note", "text/plain")},
        headers=headers,
    )
    assert second.status_code == 429
    assert second.headers["x-ratelimit-scope"] == "upload"


def test_rate_limit_message_follows_accept_language(make_env: Factory):
    env: Env = make_env(rate_limit_auth_per_minute=1)
    env.client.post(f"{API}/auth/login", json={"email": EMAILS["ana"], "password": "nope"})
    arabic = env.client.post(
        f"{API}/auth/login",
        json={"email": EMAILS["ana"], "password": "nope"},
        headers={"Accept-Language": "ar-EG,ar;q=0.9,en;q=0.5"},
    )
    assert arabic.status_code == 429
    assert ARABIC in arabic.json()["error"]["message"]
    english = env.client.post(
        f"{API}/auth/login",
        json={"email": EMAILS["ana"], "password": "nope"},
        headers={"Accept-Language": "en-US"},
    )
    assert "Too many requests" in english.json()["error"]["message"]


def test_rate_limit_error_carries_the_request_id(make_env: Factory):
    env: Env = make_env(rate_limit_per_minute=1)
    headers = env.h("ana", {"X-Request-ID": "hardening-trace-1"})
    env.client.get(f"{API}/account", headers=headers)
    limited = env.client.get(f"{API}/account", headers=headers)
    assert limited.status_code == 429
    assert limited.json()["error"]["request_id"] == "hardening-trace-1"
    assert limited.headers["x-request-id"] == "hardening-trace-1"


def test_limits_can_be_switched_off_for_trusted_environments(make_env: Factory):
    env: Env = make_env(http_rate_limit_enabled=False, rate_limit_per_minute=1)
    ana = env.h("ana")
    for _ in range(5):
        assert env.client.get(f"{API}/account", headers=ana).status_code == 200


@pytest.mark.parametrize("path", ["/api/v1/health/ready"])
def test_readiness_is_exempt_too(make_env: Factory, path: str):
    env: Env = make_env(rate_limit_per_minute=1)
    for _ in range(4):
        assert env.client.get(path).status_code == 200
