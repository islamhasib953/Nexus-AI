"""Flow and error hardening: every failure is a clean envelope, never a stack trace or a 200."""

from app.persistence.models import Approval
from tests.hardening.conftest import API, Env, Factory

ARABIC_TITLE = "طلب استرجاع — طلبية ١٢٣"
ARABIC_MESSAGE = "أين طلبي رقم ١٢٣؟ أريد معرفة حالة الشحنة."


def envelope(response) -> dict:
    body = response.json()
    assert set(body) == {"error"}, body
    error = body["error"]
    assert set(error) == {"code", "message", "request_id", "retryable", "details"}
    assert error["message"] and error["request_id"]
    assert isinstance(error["details"], list)
    return error


def test_unknown_route_is_a_not_found_envelope(env: Env):
    response = env.client.get(f"{API}/does-not-exist", headers=env.h("ana"))
    assert response.status_code == 404
    error = envelope(response)
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["x-request-id"]


def test_wrong_method_is_a_405_envelope_not_a_500(env: Env):
    response = env.client.get(f"{API}/auth/login")
    assert response.status_code == 405
    assert envelope(response)["code"] == "http_error"


def test_malformed_json_is_422_with_a_validation_envelope(env: Env):
    response = env.client.post(
        f"{API}/conversations",
        content=b'{"title": ',
        headers={**env.h("ana"), "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    error = envelope(response)
    assert error["code"] == "validation_failed" and error["details"]


def test_unsupported_content_type_never_reaches_the_handler(env: Env):
    response = env.client.post(
        f"{API}/conversations",
        content=b"title=plain+text",
        headers={**env.h("ana"), "Content-Type": "text/plain"},
    )
    assert response.status_code == 422
    assert envelope(response)["code"] == "validation_failed"


def test_oversized_body_is_refused_before_it_is_read(make_env: Factory):
    env: Env = make_env(max_request_bytes=1024)
    response = env.client.post(
        f"{API}/conversations",
        json={"title": "x" * 4000},
        headers=env.h("ana"),
    )
    assert response.status_code == 413
    error = envelope(response)
    assert error["code"] == "request_too_large" and error["details"][0]["limit"] == 1024


def test_a_normal_body_still_passes_the_size_check(make_env: Factory):
    env: Env = make_env(max_request_bytes=1024)
    response = env.client.post(
        f"{API}/conversations", json={"title": "small enough"}, headers=env.h("ana")
    )
    assert response.status_code == 201


def test_unhandled_errors_are_generic_and_do_not_leak_internals(make_env: Factory):
    env: Env = make_env(raise_server_exceptions=False)
    headers = env.h("ana")  # sign in before the database is broken

    def broken_sessions():
        raise RuntimeError("postgres://user:hunter2@db:5432/nexus is unreachable")
        yield  # pragma: no cover

    env.client.app.state.database.sessions = broken_sessions
    response = env.client.get(f"{API}/conversations", headers=headers)
    assert response.status_code == 500
    error = envelope(response)
    assert error["code"] == "internal_error" and error["retryable"] is True
    text = response.text
    assert "hunter2" not in text and "postgres://" not in text and "RuntimeError" not in text


def test_arabic_content_round_trips_intact(env: Env):
    created = env.client.post(
        f"{API}/conversations", json={"title": ARABIC_TITLE}, headers=env.h("ana")
    )
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    run = env.start_run("ana", conversation_id, ARABIC_MESSAGE)
    assert run.status_code == 202
    stored = env.client.get(f"{API}/conversations/{conversation_id}", headers=env.h("ana")).json()
    assert stored["title"] == ARABIC_TITLE
    assert stored["messages"][0]["content"] == ARABIC_MESSAGE


def test_arabic_knowledge_document_is_stored_and_searchable(env: Env):
    created = env.client.post(
        f"{API}/knowledge/documents",
        json={
            "title": "سياسة الاسترجاع",
            "content": "يمكن استرجاع الطلب خلال ١٤ يومًا من الاستلام.",
        },
        headers=env.h("ana"),
    )
    assert created.status_code == 201
    found = env.client.post(
        f"{API}/knowledge/search", json={"query": "استرجاع الطلب"}, headers=env.h("ana")
    )
    assert found.status_code == 200
    body = found.json()
    assert body["citations"], body
    assert body["citations"][0]["title"] == "سياسة الاسترجاع"


def test_bidi_override_in_a_title_is_stored_as_data_not_executed(env: Env):
    sneaky = "invoice\u202egnp.exe"
    created = env.client.post(f"{API}/conversations", json={"title": sneaky}, headers=env.h("ana"))
    assert created.status_code == 201
    assert created.json()["title"] == sneaky
    listed = env.client.get(f"{API}/conversations", headers=env.h("ana")).json()["items"]
    assert listed[0]["title"] == sneaky


def test_request_id_is_generated_and_echoed(env: Env):
    generated = env.client.get(f"{API}/health/live")
    assert generated.headers["x-request-id"]
    supplied = env.client.get(f"{API}/health/live", headers={"X-Request-ID": "abc-123"})
    assert supplied.headers["x-request-id"] == "abc-123"
    hostile = env.client.get(f"{API}/health/live", headers={"X-Request-ID": "bad id\twith spaces"})
    assert hostile.headers["x-request-id"] != "bad id\twith spaces"


def test_cors_preflight_on_a_gated_route_creates_no_approval(env: Env):
    user = env.user("admin@nexusretail.test")
    with env.db() as db:
        before = len(db.query(Approval).all())
    response = env.client.options(
        f"{API}/admin/users/{user.id}/role",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code in (200, 204)
    with env.db() as db:
        assert len(db.query(Approval).all()) == before


def test_odd_paths_never_produce_a_500(env: Env):
    headers = env.h("ana")
    for path in (f"{API}/account/", f"{API}//account", f"{API}/account/../account"):
        response = env.client.get(path, headers=headers)
        assert response.status_code in (200, 307, 404), (path, response.status_code)
        if response.status_code == 404:
            assert envelope(response)["code"] == "not_found"
