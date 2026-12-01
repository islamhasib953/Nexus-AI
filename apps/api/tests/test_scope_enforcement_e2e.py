"""Admin-shared knowledge reaches only the audience the admin chose: search, chat, a2a, reindex."""

import json

import pytest
from tests.test_pipeline import ask, login, make_client

pytestmark = pytest.mark.usefixtures("policy_off")

DOCS = {
    "customer_kb": "Zorblax warranty extension applies to customers only.",
    "dept:finance": "Quibblet ledger closing procedure for the finance team.",
    "company_kb": "Frumble staff parking rule applies to every employee.",
    "admin_kb": "Glimmerwick vault rotation runbook for administrators.",
}
WORD = {
    "customer_kb": "Zorblax",
    "dept:finance": "Quibblet",
    "company_kb": "Frumble",
    "admin_kb": "Glimmerwick",
}
USERS = {
    "customer": "ana.customer@example.test",
    "finance": "finance@nexusretail.test",
    "sales": "sales@nexusretail.test",
    "admin": "admin@nexusretail.test",
}
ALLOWED = {
    "customer": {"customer_kb"},
    "finance": {"dept:finance", "company_kb"},
    "sales": {"company_kb"},
    "admin": {"company_kb", "admin_kb"},
}


def visible(client, headers):
    found = set()
    for scope, word in WORD.items():
        r = client.post(
            "/api/v1/knowledge/search", headers=headers, json={"query": DOCS[scope], "limit": 10}
        )
        assert r.status_code == 200
        if word in json.dumps(r.json()["citations"]):
            found.add(scope)
    return found


def test_scopes_enforced_in_search_chat_a2a_and_after_reindex(tmp_path):
    client = make_client(tmp_path)
    admin = login(client, USERS["admin"])
    ids = {}
    for scope, text in DOCS.items():
        r = client.post(
            "/api/v1/admin/knowledge",
            headers=admin,
            json={"title": f"doc-{scope}", "content": text, "scope": scope},
        )
        assert r.status_code == 201, r.text
        ids[scope] = r.json()["id"]
    sessions = {role: login(client, email) for role, email in USERS.items()}

    def check():
        for role, hdr in sessions.items():
            assert visible(client, hdr) == ALLOWED[role], role
            for scope, word in WORD.items():
                answer, _, _ = ask(client, hdr, DOCS[scope])
                assert (word in answer) <= (scope in ALLOWED[role]), (role, scope)

    def a2a_check():
        for role, hdr in sessions.items():
            for scope, word in WORD.items():
                msg = {"role": "user", "parts": [{"mode": "text", "content": DOCS[scope]}]}
                r = client.post(
                    "/api/v1/a2a",
                    headers=hdr,
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tasks/send",
                        "params": {"id": f"{role}-{scope}".replace(":", "-"), "message": msg},
                    },
                )
                assert r.status_code == 200, r.text
                body = json.dumps(r.json(), ensure_ascii=False)
                body = body.replace(DOCS[scope], "")  # the task echoes the request itself
                assert (word in body) <= (scope in ALLOWED[role]), (role, scope)

    check()
    a2a_check()
    for doc_id in ids.values():
        r = client.post(f"/api/v1/admin/knowledge/{doc_id}/reindex", headers=admin)
        assert r.status_code == 200, r.text
    check()
