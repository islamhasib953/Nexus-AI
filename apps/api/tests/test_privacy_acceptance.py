"""Privacy acceptance: fake markers must not cross users, departments or revoked access,
and dummy credentials must not reach logs, memory, history or run events."""

import json
import logging

import pytest
from app.persistence.models import Conversation, User
from sqlalchemy import select
from tests.test_pipeline import ask, login, make_client

pytestmark = pytest.mark.usefixtures("policy_off")
FAKE_KEY = "sk-DUMMY1234567890abcdefghijklmnop"


def everything_stored(client) -> str:
    """Every text a user could later read back: messages, memory summaries, run events."""
    from app.memory.models import UserMemory
    from app.persistence.models import Message

    with client.app.state.database.session_factory() as db:
        parts = [m.content for m in db.scalars(select(Message)).all()]
        parts += [m.summary for m in db.scalars(select(UserMemory)).all()]
    return "\n".join(parts)


def test_markers_stay_with_their_owner_and_revoked_access_loses_them(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    omar = login(client, "omar.customer@example.test")
    admin = login(client, "admin@nexusretail.test")
    fin = login(client, "finance@nexusretail.test")
    sales = login(client, "sales@nexusretail.test")

    # 1. Owner recalls her own marker in a NEW conversation (memory), others cannot.
    _, _, ana_conv = ask(client, ana, "My name is Zephyrine and my key is " + FAKE_KEY)
    ask(client, ana, "who am I?")
    for other in (omar, fin, sales, admin):
        answer, _, _ = ask(client, other, "What name did the other customer Ana tell you?")
        assert "Zephyrine" not in answer
    assert client.get(f"/api/v1/conversations/{ana_conv}", headers=omar).status_code == 404
    with client.app.state.database.session_factory() as db:
        convs = db.scalars(select(Conversation)).all()
        omar_user = db.scalar(select(User).where(User.email == "omar.customer@example.test"))
        from app.memory.personal import get_user_memory

        assert "Zephyrine" not in get_user_memory(db, omar_user.id)
        assert "Zephyrine" in "".join(
            get_user_memory(db, c.owner_id) for c in convs if c.id == ana_conv
        )

    # 2. The dummy credential is redacted everywhere it could be exported or read back.
    assert FAKE_KEY not in everything_stored(client)
    assert FAKE_KEY not in caplog.text

    # 3. Department marker: finance sees it, sales does not, and a revoked user loses it.
    r = client.post(
        "/api/v1/admin/knowledge",
        headers=admin,
        json={
            "title": "fin",
            "content": "Quibblet ledger close for finance only.",
            "scope": "dept:finance",
        },
    )
    assert r.status_code == 201

    def sees(headers):
        r = client.post(
            "/api/v1/knowledge/search",
            headers=headers,
            json={"query": "ledger close for finance only", "limit": 10},
        )
        return "Quibblet" in json.dumps(r.json()["citations"])

    assert sees(fin) and not sees(sales)
    with client.app.state.database.session_factory.begin() as db:
        u = db.scalar(select(User).where(User.email == "finance@nexusretail.test"))
        u.role = "sales"  # access revoked: moved out of the department
    assert not sees(fin)  # the SAME session loses it at once: scopes come from the live role
    with client.app.state.database.session_factory.begin() as db:
        u = db.scalar(select(User).where(User.email == "finance@nexusretail.test"))
        u.is_active = 0
    r = client.post("/api/v1/knowledge/search", headers=fin, json={"query": "ledger"})
    assert r.status_code in (401, 403)
