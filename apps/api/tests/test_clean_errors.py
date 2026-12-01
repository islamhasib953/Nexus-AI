from tests.test_pipeline import login, make_client


def _rpc(client, h, params):
    return client.post(
        "/api/v1/a2a", json={"id": 1, "method": "tasks/send", "params": params}, headers=h
    )


def _msg(text):
    return {"message": {"role": "user", "parts": [{"mode": "text", "content": text}]}}


def test_unknown_ticket_is_a_clean_404_not_an_approval(tmp_path):
    client = make_client(tmp_path)
    sup = login(client, "support@nexusretail.test")
    body = {"status": "resolved"}
    r = client.post(
        "/api/v1/staff/support/tickets/nonexistent-ticket-id/status", json=body, headers=sup
    )
    assert r.status_code == 404 and "approval" not in r.text.lower()
    r = client.post(
        "/api/v1/staff/support/tickets/nonexistent-ticket-id/triage",
        json={"priority": "P2"},
        headers=sup,
    )
    assert r.status_code == 404


def test_unknown_a2a_agent_is_a_clean_error(tmp_path):
    client = make_client(tmp_path)
    sup = login(client, "support@nexusretail.test")
    r = _rpc(client, sup, {**_msg("hi"), "agent_id": "ghost"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32602
    assert "Unknown agent_id" in r.json()["error"]["message"] and "ghost" not in r.text
    ok = _rpc(client, sup, {**_msg("hi"), "agent_id": "orchestrator"})
    assert ok.status_code == 200


def test_oversized_a2a_prompt_gets_a_clean_message(tmp_path):
    client = make_client(tmp_path)
    sup = login(client, "support@nexusretail.test")
    r = _rpc(client, sup, _msg("x" * 200000))
    assert r.status_code == 400
    msg = r.json()["error"]["message"]
    assert msg == "Message too long: the limit is 10000 characters."
    assert "validation" not in msg and "xxxx" not in msg


def test_seeded_second_admin_completes_a_two_admin_approval(tmp_path):
    from app.persistence.models import User
    from sqlalchemy import select

    client = make_client(tmp_path)
    a1, a2 = login(client, "admin@nexusretail.test"), login(client, "admin2@nexusretail.test")
    with client.app.state.database.session_factory() as db:
        ana = db.scalar(select(User).where(User.email == "ana.customer@example.test"))
        ana_id = ana.id
    r = client.post(f"/api/v1/admin/users/{ana_id}/status", json={"is_active": False}, headers=a1)
    assert r.status_code == 202, r.text
    aid = r.json()["approval_id"]
    assert (
        client.post(f"/api/v1/approvals/{aid}/approve", headers=a1).json()["status"] == "confirmed"
    )
    assert client.post(f"/api/v1/approvals/{aid}/approve", headers=a1).status_code == 403
    done = client.post(f"/api/v1/approvals/{aid}/approve", headers=a2)
    assert done.status_code == 200 and done.json()["status"] == "approved"
    with client.app.state.database.session_factory() as db:
        assert db.get(User, ana_id).is_active == 0
