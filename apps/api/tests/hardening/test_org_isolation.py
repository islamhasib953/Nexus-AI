"""Cross-organization isolation: a second tenant sees nothing that belongs to the first."""

from app.core.passwords import hash_password
from app.persistence.models import User
from tests.hardening.conftest import API, Env, Factory

OTHER_ORG = "outside-org"
OTHER_ADMIN = "outside.admin@example.test"
OTHER_CUSTOMER = "outside.customer@example.test"


def seed_other_org(env: Env) -> None:
    with env.db() as db:
        for email, role in ((OTHER_ADMIN, "admin"), (OTHER_CUSTOMER, "customer")):
            db.add(
                User(
                    email=email,
                    full_name="Outside",
                    password_hash=hash_password("Nexus#Demo2026"),
                    role=role,
                    organization_id=OTHER_ORG,
                )
            )
        db.commit()


def test_conversations_do_not_cross_organizations(env: Env):
    seed_other_org(env)
    conversation = env.new_conversation("ana", "Ana private")
    outside = env.token_for(OTHER_CUSTOMER)
    assert env.client.get(f"{API}/conversations/{conversation}", headers=outside).status_code == 404
    assert env.client.get(f"{API}/conversations", headers=outside).json()["items"] == []
    assert (
        env.client.patch(
            f"{API}/conversations/{conversation}", json={"title": "Hijacked"}, headers=outside
        ).status_code
        == 404
    )
    assert (
        env.client.delete(f"{API}/conversations/{conversation}", headers=outside).status_code == 404
    )
    # and a run cannot be started inside it
    assert (
        env.client.post(
            f"{API}/conversations/{conversation}/runs",
            json={"content": "hello"},
            headers=outside,
        ).status_code
        == 404
    )
    assert (
        env.client.get(f"{API}/conversations/{conversation}", headers=env.h("ana")).status_code
        == 200
    )


def test_private_documents_and_search_do_not_cross_organizations(env: Env):
    seed_other_org(env)
    created = env.client.post(
        f"{API}/knowledge/documents",
        json={"title": "Ana private note", "content": "Only for Ana, in her organization."},
        headers=env.h("ana"),
    )
    assert created.status_code == 201
    document_id = created.json()["id"]
    outside = env.token_for(OTHER_CUSTOMER)
    assert (
        env.client.delete(f"{API}/knowledge/documents/{document_id}", headers=outside).status_code
        == 404
    )
    found = env.client.post(
        f"{API}/knowledge/search", json={"query": "Ana private note"}, headers=outside
    )
    assert found.status_code == 200 and found.json()["citations"] == []


def test_admin_reads_are_limited_to_the_admins_own_organization(env: Env):
    seed_other_org(env)
    outside = env.token_for(OTHER_ADMIN)
    users = env.client.get(f"{API}/admin/users", headers=outside)
    assert users.status_code == 200
    emails = {item["email"] for item in users.json()["items"]}
    assert OTHER_ADMIN in emails
    assert "ana.customer@example.test" not in emails and "admin@nexusretail.test" not in emails
    audit = env.client.get(f"{API}/admin/audit", headers=outside)
    assert audit.status_code == 200
    assert all(
        item.get("organization_id", OTHER_ORG) == OTHER_ORG for item in audit.json()["items"]
    )
    usage = env.client.get(f"{API}/admin/usage", headers=outside)
    assert usage.status_code == 200


def test_operations_metrics_are_per_organization(env: Env):
    seed_other_org(env)
    env.ask("ana", "hello")
    inside = env.client.get(f"{API}/operations/overview", headers=env.h("admin"))
    outside = env.client.get(f"{API}/operations/overview", headers=env.token_for(OTHER_ADMIN))
    assert inside.status_code == outside.status_code == 200
    assert inside.json()["summary"]["runs_total"] >= 1
    assert outside.json()["summary"]["runs_total"] == 0
    assert inside.json()["organization_id"] != outside.json()["organization_id"]


def test_a_role_change_never_reaches_another_organization(make_env: Factory):
    env: Env = make_env()
    seed_other_org(env)
    outside_user = env.user(OTHER_CUSTOMER)
    for path, body in (
        ("role", {"role": "admin"}),
        ("status", {"is_active": False}),
    ):
        response = env.client.post(
            f"{API}/admin/users/{outside_user.id}/{path}", json=body, headers=env.h("admin")
        )
        assert response.status_code == 404, (path, response.text)
    assert env.user(OTHER_CUSTOMER).role == "customer"
    assert env.user(OTHER_CUSTOMER).is_active == 1


def test_cross_org_approval_ids_are_not_enumerable(env: Env):
    seed_other_org(env)
    conversation = env.new_conversation("ana")
    run = env.start_run("ana", conversation, "buy something").json()
    outside = env.token_for(OTHER_ADMIN)
    assert env.client.get(f"{API}/runs/{run['id']}", headers=outside).status_code == 404
    assert env.client.get(f"{API}/runs/{run['id']}/events", headers=outside).status_code == 404
    assert env.client.post(f"{API}/runs/{run['id']}/cancel", headers=outside).status_code == 404
