from pathlib import Path

import pytest
from app.core.config import Settings
from app.main import create_app
from app.persistence.models import User
from fastapi.testclient import TestClient

pytestmark = pytest.mark.usefixtures("policy_off")


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(
            Settings(database_url=f"sqlite:///{tmp_path / 'k.db'}", identity_provider="local")
        )
    )


def signup(client: TestClient, email: str, role: str | None = None) -> dict[str, str]:
    data = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "Str0ngPass1"}
    ).json()
    if role:
        with client.app.state.database.session_factory.begin() as s:
            s.get(User, data["user"]["user_id"]).role = role
    return {"Authorization": f"Bearer {data['access_token']}"}


def search(client, headers, query):
    r = client.post("/api/v1/knowledge/search", headers=headers, json={"query": query})
    assert r.status_code == 200
    return r.json()


def test_private_upload_is_visible_only_to_owner(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        alice = signup(client, "alice@x.co")
        bob = signup(client, "bob@x.co")
        staff = signup(client, "fin@x.co", "finance")
        admin = signup(client, "adm@x.co", "admin")
        up = client.post(
            "/api/v1/knowledge/upload",
            headers=alice,
            files={
                "file": (
                    "receipt.txt",
                    b"Warranty receipt zebra-quartz-77 laptop Alice",
                    "text/plain",
                )
            },
        )
        assert up.status_code == 201
        assert search(client, alice, "zebra-quartz-77 laptop receipt")["supported"]
        for other in (bob, staff, admin):
            assert not search(client, other, "zebra-quartz-77 laptop receipt")["supported"]
        # others cannot delete it either
        doc_id = up.json()["id"]
        assert (
            client.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=bob).status_code == 404
        )
        assert client.delete(f"/api/v1/admin/knowledge/{doc_id}", headers=admin).status_code == 404
        assert (
            client.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=alice).status_code == 204
        )
        assert not search(client, alice, "zebra-quartz-77 laptop receipt")["supported"]


def test_admin_shared_knowledge_respects_audience(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        admin = signup(client, "adm@x.co", "admin")
        customer = signup(client, "c@x.co")
        sales = signup(client, "s@x.co", "sales")
        finance = signup(client, "f@x.co", "finance")
        add = lambda scope, title, text: client.post(  # noqa: E731
            "/api/v1/admin/knowledge",
            headers=admin,
            json={"scope": scope, "title": title, "content": text},
        )
        assert (
            add(
                "customer_kb", "Returns", "Customers may return items within thirty days."
            ).status_code
            == 201
        )
        assert (
            add(
                "dept:finance",
                "Refund limits",
                "Finance approves refunds above hundred dollars quokka.",
            ).status_code
            == 201
        )
        assert (
            add(
                "dept:sales", "Discounts", "Sales may approve ten percent discount wombat."
            ).status_code
            == 201
        )
        assert add("nonsense", "x", "y").status_code == 422
        assert search(client, customer, "return items thirty days")["supported"]
        assert not search(client, customer, "finance refunds quokka")["supported"]
        assert not search(client, customer, "sales discount wombat")["supported"]
        assert search(client, finance, "finance refunds quokka")["supported"]
        assert not search(client, finance, "sales discount wombat")["supported"]
        assert search(client, sales, "sales discount wombat")["supported"]
        # non-admin cannot manage shared knowledge
        denied = client.post(
            "/api/v1/admin/knowledge",
            headers=sales,
            json={"scope": "customer_kb", "title": "t", "content": "poison"},
        )
        assert denied.status_code == 403
        listed = client.get("/api/v1/admin/knowledge", headers=admin).json()["items"]
        assert {i["scope"] for i in listed} == {"customer_kb", "dept:finance", "dept:sales"}


def test_secrets_in_uploads_are_redacted_before_embedding(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        user = signup(client, "u@x.co")
        r = client.post(
            "/api/v1/knowledge/documents",
            headers=user,
            json={"title": "notes", "content": "my login password is Sup3rSecret99 for the portal"},
        )
        assert r.status_code == 201 and r.json()["secrets_redacted"] == 1
        found = search(client, user, "login password portal")
        text = str(found)
        assert "Sup3rSecret99" not in text


def test_unsupported_upload_rejected(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        user = signup(client, "u@x.co")
        r = client.post(
            "/api/v1/knowledge/upload",
            headers=user,
            files={"file": ("a.exe", b"MZ", "application/octet-stream")},
        )
        assert r.status_code == 415


def test_qdrant_stays_in_sync_with_admin_edit_reindex_and_delete(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        admin = signup(client, "adm@x.co", "admin")
        customer = signup(client, "c@x.co")
        store = client.app.state.documents.qdrant
        created = client.post(
            "/api/v1/admin/knowledge",
            headers=admin,
            json={"scope": "customer_kb", "title": "Hours", "content": "We open at nine kiwi."},
        ).json()
        assert search(client, customer, "open at nine kiwi")["supported"]
        points = store.count()
        assert points >= 1
        edited = client.patch(
            f"/api/v1/admin/knowledge/{created['id']}",
            headers=admin,
            json={"content": "We open at ten mango."},
        )
        assert edited.status_code == 200
        assert store.count() == points  # the superseded version's vector is gone
        assert not any(
            "kiwi" in c["excerpt"]
            for c in search(client, customer, "open at nine kiwi")["citations"]
        )
        assert search(client, customer, "open at ten mango")["supported"]
        reindexed = client.post(
            f"/api/v1/admin/knowledge/{edited.json()['id']}/reindex", headers=admin
        )
        assert reindexed.status_code == 200 and store.count() == points
        deleted = client.delete(f"/api/v1/admin/knowledge/{reindexed.json()['id']}", headers=admin)
        assert deleted.status_code in (200, 204)
        assert store.count() == 0
        assert not search(client, customer, "open at ten mango")["supported"]
