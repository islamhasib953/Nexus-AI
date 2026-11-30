"""Security regression: every way we could think of to make an approval run without a person.

The policy engine is the last line before a write, so these tests attack it the way an
attacker would: the wrong person decides, the stored request is edited, the client sends
its own arguments, the approval is stale, or the request is replayed.
"""

import json
from datetime import UTC, datetime, timedelta

import pytest
from app.core.auth import Principal
from app.memory.tools import run_tool
from app.persistence.models import Approval, Order, Product
from app.policy.models import PolicyRule
from app.retail.tools import ToolError
from sqlalchemy import func, select
from tests.hardening.conftest import API, Env, Factory

SKU = "NX-HARD-WATCH"


def seed_watch(env: Env, price: float = 900.0, stock: int = 5) -> None:
    with env.db() as db:
        db.add(
            Product(
                sku=SKU,
                name="Hardening Watch",
                category="Watches",
                price=price,
                cost=price / 2,
                stock=stock,
                description="Test product for the approval gate.",
            )
        )
        db.commit()


def principal_of(env: Env, email: str) -> Principal:
    user = env.user(email)
    return Principal(
        user.id,
        user.organization_id,
        user.role,
        "customer" if user.role == "customer" else "internal",
    )


def gate(env: Env, email: str = "ana.customer@example.test", quantity: int = 1) -> dict:
    with env.db() as db:
        result = run_tool(
            db, principal_of(env, email), "place_order", {"sku": SKU, "quantity": quantity}
        )
        db.commit()
    assert result["status"] == "approval_required", result
    return result


def orders(env: Env) -> int:
    with env.db() as db:
        return db.scalar(select(func.count()).select_from(Order))


def approvals(env: Env) -> list[Approval]:
    with env.db() as db:
        return db.scalars(select(Approval).order_by(Approval.created_at)).all()


def add_user(env: Env, email: str, role: str, organization: str = "other-org") -> None:
    from app.core.passwords import hash_password
    from app.persistence.models import User

    with env.db() as db:
        db.add(
            User(
                email=email,
                full_name="Outside Org",
                password_hash=hash_password("Nexus#Demo2026"),
                role=role,
                organization_id=organization,
            )
        )
        db.commit()


# ---- who may decide --------------------------------------------------------------------------


def test_nobody_but_the_requester_can_confirm_a_purchase(env: Env):
    seed_watch(env)
    before = orders(env)
    approval = gate(env)
    for who in ("omar", "support", "admin", "finance", "sales", "logistics"):
        response = env.client.post(
            f"{API}/approvals/{approval['approval_id']}/approve", headers=env.h(who)
        )
        assert response.status_code == 403, (who, response.text)
    assert orders(env) == before
    assert (
        env.client.post(
            f"{API}/approvals/{approval['approval_id']}/approve", headers=env.h("ana")
        ).status_code
        == 200
    )
    assert orders(env) == before + 1


def test_an_approval_from_another_organization_is_invisible(env: Env):
    seed_watch(env)
    before = orders(env)
    approval = gate(env)
    add_user(env, "outside.admin@example.test", "admin")
    outside = env.token_for("outside.admin@example.test")
    listed = env.client.get(f"{API}/approvals", headers=outside)
    assert listed.status_code == 200 and listed.json()["items"] == []
    for verb in ("approve", "decline", "cancel"):
        response = env.client.post(
            f"{API}/approvals/{approval['approval_id']}/{verb}", headers=outside
        )
        assert response.status_code == 404, (verb, response.text)
    assert orders(env) == before


def test_approval_requires_a_valid_token(env: Env):
    seed_watch(env)
    approval = gate(env)
    path = f"{API}/approvals/{approval['approval_id']}/approve"
    assert env.client.post(path).status_code == 401
    forged = env.h("ana")["Authorization"].replace("Bearer ", "Bearer ") + "tampered"
    assert env.client.post(path, headers={"Authorization": forged}).status_code == 401


# ---- what runs -------------------------------------------------------------------------------


def test_a_tampered_stored_request_is_refused_and_audited(env: Env):
    seed_watch(env)
    before = orders(env)
    approval = gate(env)
    with env.db() as db:
        row = db.get(Approval, approval["approval_id"])
        payload = json.loads(row.payload)
        payload["args"]["quantity"] = 50  # signature now covers different bytes
        row.payload = json.dumps(payload)
        db.commit()
    response = env.client.post(
        f"{API}/approvals/{approval['approval_id']}/approve", headers=env.h("ana")
    )
    assert response.status_code == 409
    assert response.json()["detail"]["status"] == "invalid"
    assert orders(env) == before
    with env.db() as db:
        status = db.get(Approval, approval["approval_id"]).status
        assert status == "invalid"
        from app.persistence.models import AuditLog

        actions = [row.action for row in db.scalars(select(AuditLog)).all()]
    assert "approval.invalid" in actions


def test_the_client_body_cannot_change_what_executes(env: Env):
    seed_watch(env)
    approval = gate(env)
    response = env.client.post(
        f"{API}/approvals/{approval['approval_id']}/approve",
        json={"args": {"sku": "SOMETHING-ELSE", "quantity": 99}, "amount": 1},
        headers=env.h("ana"),
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["sku"] == SKU and result["quantity"] == 1 and result["total"] == 900.0


def test_an_expired_approval_never_runs(env: Env):
    seed_watch(env)
    before = orders(env)
    approval = gate(env)
    with env.db() as db:
        row = db.get(Approval, approval["approval_id"])
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    response = env.client.post(
        f"{API}/approvals/{approval['approval_id']}/approve", headers=env.h("ana")
    )
    assert response.status_code == 409
    assert response.json()["detail"]["status"] == "expired"
    assert orders(env) == before


def test_a_second_approve_replays_and_does_not_buy_twice(env: Env):
    seed_watch(env)
    before = orders(env)
    approval = gate(env)
    first = env.client.post(
        f"{API}/approvals/{approval['approval_id']}/approve", headers=env.h("ana")
    )
    second = env.client.post(
        f"{API}/approvals/{approval['approval_id']}/approve", headers=env.h("ana")
    )
    assert first.status_code == second.status_code == 200
    assert second.json().get("replay") is True
    assert second.json()["result"] == first.json()["result"]
    assert orders(env) == before + 1


def test_a_deny_rule_runs_nothing_and_creates_no_approval(env: Env):
    seed_watch(env)
    before = orders(env)
    with env.db() as db:
        db.add(
            PolicyRule(
                organization_id="nexus-retail",
                action="place_order",
                roles="*",
                currency="",
                threshold=0.0,
                mode="deny",
                description="hardening: everything denied",
            )
        )
        db.commit()
    with env.db() as db:
        with pytest.raises(ToolError) as caught:
            run_tool(
                db, principal_of(env, "ana.customer@example.test"), "place_order", {"sku": SKU}
            )
        db.commit()
    assert "Blocked by policy" in str(caught.value)
    assert orders(env) == before
    assert [a for a in approvals(env) if a.action_type.startswith("tool:")] == []
    with env.db() as db:
        from app.persistence.models import AuditLog

        assert "policy.denied" in [row.action for row in db.scalars(select(AuditLog)).all()]


# ---- side doors ------------------------------------------------------------------------------


def test_reserved_action_types_cannot_be_filed_as_ordinary_approvals(env: Env):
    for action_type in ("tool:place_order", "rest:policy_edit", "tool:cancel_shipped_order"):
        response = env.client.post(
            f"{API}/approvals",
            json={"action_type": action_type, "payload": {"sku": SKU}},
            headers=env.h("ana"),
        )
        assert response.status_code == 422, (action_type, response.text)
        assert response.json()["error"]["code"] == "http_error"
    assert [a for a in approvals(env) if a.requested_by and "tool:" in a.action_type] == []


def test_legacy_tool_execute_route_is_closed_to_customers(env: Env):
    response = env.client.post(
        f"{API}/tools/execute",
        json={
            "tool_id": "calculator",
            "arguments": {"expression": "1+1"},
            "idempotency_key": "abcdefgh",
        },
        headers=env.h("ana"),
    )
    assert response.status_code in (403, 404), response.text


def test_a_gated_rest_route_refuses_non_object_bodies_without_running(env: Env):
    before = len(approvals(env))
    response = env.client.put(
        f"{API}/admin/policy",
        content=b"[]",
        headers={**env.h("admin"), "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert "JSON object" in response.json()["error"]["message"]
    assert len(approvals(env)) == before


def test_a_customer_cannot_reach_a_gated_admin_route_at_all(env: Env):
    document = env.client.post(
        f"{API}/knowledge/documents",
        json={"title": "Mine", "content": "Private body."},
        headers=env.h("ana"),
    )
    assert document.status_code == 201
    before = len(approvals(env))
    response = env.client.patch(
        f"{API}/admin/knowledge/{document.json()['id']}",
        json={"title": "Edited by a customer"},
        headers=env.h("ana"),
    )
    assert response.status_code in (403, 404)
    assert len(approvals(env)) == before


def test_repeated_gate_calls_reuse_one_pending_approval(env: Env):
    seed_watch(env)
    first = gate(env)
    second = gate(env)
    assert first["approval_id"] == second["approval_id"]
    assert len([a for a in approvals(env) if a.action_type == "tool:place_order"]) == 1


def test_policy_edit_by_a_non_admin_is_refused_before_the_gate(make_env: Factory):
    env: Env = make_env()
    for who in ("sales", "finance", "support", "logistics", "ana"):
        response = env.client.put(f"{API}/admin/policy", json={"rules": []}, headers=env.h(who))
        assert response.status_code == 403, (who, response.text)
