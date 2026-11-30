"""Every route the policy table calls gated must actually stop and ask.

`tests/policy/test_registry.py` fails when a write route has no policy entry. This file covers
the other half: a route that stays in the table while its gate dependency is dropped would pass
that test and run unapproved. So each gated route is called as an admin and must answer 202 with
an approval, leaving the real effect untouched.
"""

from app.main import create_app
from app.persistence.models import Approval, Document, User
from app.policy.defaults import ROUTE_ACTIONS, ROUTE_ALLOWLIST
from sqlalchemy import select
from tests.hardening.conftest import API, Env, Factory

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def openapi_writes() -> set[tuple[str, str]]:
    app = create_app()
    found = set()
    for path, item in app.openapi()["paths"].items():
        for method in item:
            if method.upper() in WRITE_METHODS:
                found.add((method.upper(), path))
    return found


def shared_document(env: Env, scope: str = "company_kb") -> str:
    created = env.client.post(
        f"{API}/admin/knowledge",
        json={"scope": scope, "title": "Gated document", "content": "Shared knowledge body."},
        headers=env.h("admin"),
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def approval_rows(env: Env, action: str) -> list[Approval]:
    with env.db() as db:
        return [
            row for row in db.scalars(select(Approval)).all() if row.action_type == f"rest:{action}"
        ]


def test_every_write_route_is_gated_or_allowlisted():
    writes = openapi_writes()
    assert set(ROUTE_ACTIONS) | set(ROUTE_ALLOWLIST) == writes


def test_role_change_stops_at_the_gate(env: Env):
    target = env.user("omar.customer@example.test")
    response = env.client.post(
        f"{API}/admin/users/{target.id}/role",
        json={"role": "support"},
        headers=env.h("admin"),
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "approval_required" and body["action"] == "user_role_change"
    assert env.user("omar.customer@example.test").role == "customer"
    assert len(approval_rows(env, "user_role_change")) == 1


def test_deactivation_stops_at_the_gate(env: Env):
    target = env.user("omar.customer@example.test")
    response = env.client.post(
        f"{API}/admin/users/{target.id}/status",
        json={"is_active": False},
        headers=env.h("admin"),
    )
    assert response.status_code == 202, response.text
    assert response.json()["action"] == "user_deactivate"
    with env.db() as db:
        assert db.get(User, target.id).is_active == 1
    assert len(approval_rows(env, "user_deactivate")) == 1


def test_knowledge_edit_stops_at_the_gate(env: Env):
    document_id = shared_document(env)
    response = env.client.patch(
        f"{API}/admin/knowledge/{document_id}",
        json={"title": "Changed without approval"},
        headers=env.h("admin"),
    )
    assert response.status_code == 202, response.text
    assert response.json()["action"] == "knowledge_edit"
    with env.db() as db:
        assert db.get(Document, document_id).title == "Gated document"
    assert len(approval_rows(env, "knowledge_edit")) == 1


def test_knowledge_reindex_stops_at_the_gate(env: Env):
    document_id = shared_document(env)
    response = env.client.post(
        f"{API}/admin/knowledge/{document_id}/reindex", headers=env.h("admin")
    )
    assert response.status_code == 202, response.text
    assert response.json()["action"] == "knowledge_reindex"


def test_knowledge_delete_stops_at_the_gate(env: Env):
    document_id = shared_document(env)
    response = env.client.delete(f"{API}/admin/knowledge/{document_id}", headers=env.h("admin"))
    assert response.status_code == 202, response.text
    assert response.json()["action"] == "knowledge_delete"
    with env.db() as db:
        assert db.get(Document, document_id).deleted_at is None


def test_policy_edit_stops_at_the_gate_and_changes_nothing(env: Env):
    current = env.client.get(f"{API}/admin/policy", headers=env.h("admin")).json()
    rules = current["rules"]
    hostile = [dict(rule) for rule in rules]
    for rule in hostile:
        if rule["action"] == "place_order":
            rule["mode"] = "auto"
            rule["threshold"] = 1000000
    response = env.client.put(
        f"{API}/admin/policy",
        json={"rules": hostile, "settings": current.get("settings", {})},
        headers=env.h("admin"),
    )
    assert response.status_code == 202, response.text
    assert response.json()["action"] == "policy_edit"
    after = env.client.get(f"{API}/admin/policy", headers=env.h("admin")).json()
    place_order = [r for r in after["rules"] if r["action"] == "place_order"][0]
    assert place_order["mode"] == "confirm"
    assert len(approval_rows(env, "policy_edit")) == 1


def test_each_gated_route_refuses_a_role_outside_its_table_entry(make_env: Factory):
    env: Env = make_env()
    document_id = shared_document(env)
    target = env.user("omar.customer@example.test")
    calls = [
        ("post", f"{API}/admin/users/{target.id}/role", {"role": "admin"}),
        ("post", f"{API}/admin/users/{target.id}/status", {"is_active": False}),
        ("patch", f"{API}/admin/knowledge/{document_id}", {"title": "Nope"}),
        ("post", f"{API}/admin/knowledge/{document_id}/reindex", None),
        ("delete", f"{API}/admin/knowledge/{document_id}", None),
        ("put", f"{API}/admin/policy", {"rules": []}),
    ]
    for who in ("ana", "support", "finance", "sales", "logistics"):
        for method, path, body in calls:
            response = getattr(env.client, method)(
                path, **({"json": body} if body is not None else {}), headers=env.h(who)
            )
            assert response.status_code == 403, (who, method, path, response.text)
    with env.db() as db:
        assert db.scalars(select(Approval)).all() == []
