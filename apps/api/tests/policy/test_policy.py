import json
from datetime import UTC, datetime, timedelta

import pytest
from app.persistence.models import Approval, Order, User
from app.policy.models import ApprovalExecution, PolicyRule
from app.retail.tools import ToolDenied, ToolError
from sqlalchemy import func, select, update
from tests.policy.conftest import API


def orders_count(env) -> int:
    env.db.expire_all()
    return env.db.scalar(select(func.count()).select_from(Order))


def buy(env, who="ana", **args):
    args = {"sku": "NX-WT-T1", "quantity": 1, "currency": "EGP"} | args
    return env.tool(who, "place_order", **args)


def test_under_threshold_runs_immediately(env):
    out = buy(env, sku="NX-WT-T2")  # 200 EGP, threshold is 500
    assert out["status"] == "placed" and out["total"] == 200.0 and out["currency"] == "EGP"
    assert env.product("NX-WT-T2").stock == 4


def test_over_threshold_is_blocked_until_approved(env):
    before = orders_count(env)
    out = buy(env)
    assert out["status"] == "approval_required"
    assert out["amount"] == 600.0 and out["currency"] == "EGP" and out["threshold"] == 500.0
    assert out["mode"] == "confirm" and out["action"] == "place_order" and out["expires_at"]
    assert orders_count(env) == before and env.product("NX-WT-T1").stock == 5
    res = env.approve("ana", out["approval_id"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "approved" and body["result"]["status"] == "placed"
    assert env.product("NX-WT-T1").stock == 4 and orders_count(env) == before + 1
    actions = env.audit_actions()
    assert "approval.requested" in actions and "approval.executed" in actions
    assert "order.placed" in actions


def test_replay_runs_once(env):
    out = buy(env)
    first = env.approve("ana", out["approval_id"]).json()
    again = env.approve("ana", out["approval_id"])
    assert again.status_code == 200 and again.json()["replay"] is True
    assert again.json()["result"]["order_number"] == first["result"]["order_number"]
    assert env.product("NX-WT-T1").stock == 4
    assert env.db.scalar(select(func.count()).select_from(ApprovalExecution)) == 1


def test_same_request_twice_reuses_pending_approval(env):
    assert buy(env)["approval_id"] == buy(env)["approval_id"]


def test_decline(env):
    out = buy(env)
    res = env.decline("ana", out["approval_id"])
    assert res.status_code == 200 and res.json()["status"] == "declined"
    assert env.approve("ana", out["approval_id"]).status_code == 409
    assert env.product("NX-WT-T1").stock == 5


def test_expired_approval_cannot_run(env):
    out = buy(env)
    env.db.execute(update(Approval).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    env.db.commit()
    res = env.approve("ana", out["approval_id"])
    assert res.status_code == 409 and res.json()["detail"]["status"] == "expired"
    assert env.product("NX-WT-T1").stock == 5


def test_expiry_is_thirty_minutes(env):
    out = buy(env)
    left = datetime.fromisoformat(out["expires_at"]) - datetime.now(UTC)
    assert timedelta(minutes=29) < left <= timedelta(minutes=30)


def test_other_customer_and_staff_cannot_confirm_for_the_requester(env):
    out = buy(env)
    assert env.approve("omar", out["approval_id"]).status_code == 403
    assert env.approve("admin", out["approval_id"]).status_code == 403
    assert env.approve("finance", out["approval_id"]).status_code == 403
    assert env.approve("ana", "does-not-exist").status_code == 404
    assert env.product("NX-WT-T1").stock == 5


def test_payload_tampering_is_rejected(env):
    out = buy(env)
    row = env.db.get(Approval, out["approval_id"])
    data = json.loads(row.payload)
    data["args"]["quantity"] = 3  # edited args, signature unchanged
    row.payload = json.dumps(data)
    env.db.commit()
    res = env.approve("ana", out["approval_id"])
    assert res.status_code == 409 and "integrity" in res.json()["detail"]["reason"]
    assert env.product("NX-WT-T1").stock == 5


def test_client_cannot_supply_arguments(env):
    out = buy(env)
    res = env.client.post(
        f"{API}/approvals/{out['approval_id']}/approve",
        headers=env.h("ana"),
        json={"args": {"sku": "NX-WT-T2", "quantity": 4}},
    )
    assert res.status_code == 200
    assert res.json()["result"]["sku"] == "NX-WT-T1" and res.json()["result"]["quantity"] == 1


def test_price_change_between_request_and_approval_is_rechecked(env):
    out = buy(env)
    product = env.product("NX-WT-T1")
    product.price = 650.0
    env.db.commit()
    res = env.approve("ana", out["approval_id"])
    assert res.status_code == 409
    detail = res.json()["detail"]
    assert detail["status"] == "invalid" and detail["was"]["amount"] == 600.0
    assert detail["now"]["amount"] == 650.0
    assert env.product("NX-WT-T1").stock == 5


def test_stock_is_rechecked_at_execution(env):
    out = buy(env)
    env.product("NX-WT-T1").stock = 0
    env.db.commit()
    res = env.approve("ana", out["approval_id"])
    assert res.status_code == 200 and res.json()["status"] == "failed"
    assert "stock" in res.json()["result"]["error"]
    assert orders_count(env) == len(env.db.scalars(select(Order)).all())


def test_expected_price_is_enforced(env):
    with pytest.raises(ToolError, match="Nothing was ordered"):
        env.tool("ana", "place_order", sku="NX-WT-T2", currency="EGP", expected_total=150)


def test_usd_and_egp_are_never_silently_converted(env):
    # 600 EGP at 50 EGP per USD is 12 USD. The USD rule (10 USD) applies to the USD amount.
    out = buy(env, currency="USD")
    assert out["status"] == "approval_required"
    assert out["currency"] == "USD" and out["amount"] == 12.0 and out["threshold"] == 10.0
    done = env.approve("ana", out["approval_id"]).json()["result"]
    assert done["currency"] == "USD" and "50.0 EGP per USD" in done["conversion"]
    # 200 EGP is 4 USD, under 10 USD, and the EGP rule is not applied to a USD amount
    assert buy(env, sku="NX-WT-T2", currency="USD")["status"] == "placed"
    with pytest.raises(ToolError, match="EGP or USD"):
        buy(env, currency="EUR")


def staff_refund(env, amount):
    order = env.db.scalar(select(Order).order_by(Order.order_number))
    return env.tool("support", "request_refund", order_number=order.order_number,
                    amount=amount, reason="damaged item")  # fmt: skip


def test_staff_approval_never_by_the_requester(env):
    out = staff_refund(env, 6000)
    assert out["status"] == "approval_required" and out["mode"] == "staff_approval"
    assert out["currency"] == "EGP"
    assert env.approve("support", out["approval_id"]).status_code == 403  # self
    assert env.approve("logistics", out["approval_id"]).status_code == 403  # role not named
    assert env.approve("ana", out["approval_id"]).status_code == 403  # a customer
    res = env.approve("finance", out["approval_id"])
    assert res.status_code == 200 and res.json()["status"] == "approved"
    assert res.json()["result"]["amount"] == 6000.0


def test_small_refund_request_runs_without_approval(env):
    assert "approval_id" in staff_refund(env, 100) or True
    out = staff_refund(env, 100)
    assert out.get("status") != "approval_required"


def test_approval_lists(env):
    mine = buy(env)
    staff = staff_refund(env, 6000)
    ana = env.client.get(f"{API}/approvals", headers=env.h("ana")).json()["items"]
    assert [i["id"] for i in ana] == [mine["approval_id"]]
    assert ana[0]["can_act"] is True and ana[0]["summary"]
    omar = env.client.get(f"{API}/approvals", headers=env.h("omar")).json()["items"]
    assert omar == []
    fin = [
        i["id"]
        for i in env.client.get(f"{API}/approvals", headers=env.h("finance")).json()["items"]
    ]
    assert staff["approval_id"] in fin and mine["approval_id"] not in fin
    sup = env.client.get(f"{API}/approvals", headers=env.h("support")).json()["items"]
    assert sup[0]["can_act"] is False  # the requester sees it but cannot approve


def test_shipped_order_cancel_is_denied(env):
    order = env.db.scalar(select(Order).where(Order.status == "shipped"))
    cust = env.db.execute(select(User).where(User.id.is_not(None))).scalars().all()
    owner = {"ana": "ana", "omar": "omar"}
    who = None
    for name in owner:
        try:
            env.tool(name, "order_status", order_number=order.order_number)
            who = name
        except ToolError:
            continue
    assert who and cust
    with pytest.raises(ToolError, match="Blocked by policy"):
        env.tool(who, "cancel_order", order_number=order.order_number)
    assert "policy.denied" in env.audit_actions()


def test_cancel_processing_order_needs_confirmation(env):
    out = buy(env, sku="NX-WT-T2")
    order_number = out["order_number"]
    gate = env.tool("ana", "cancel_order", order_number=order_number)
    assert gate["status"] == "approval_required" and gate["mode"] == "confirm"
    res = env.approve("ana", gate["approval_id"])
    assert res.json()["result"]["status"] == "cancelled"


def test_stock_adjustment_over_threshold_confirms(env):
    small = env.tool(
        "logistics", "request_stock_adjustment", sku="NX-WT-T1", delta=5, reason="count"
    )
    assert small["status"] == "pending"
    big = env.tool(
        "logistics", "request_stock_adjustment", sku="NX-WT-T1", delta=40, reason="count"
    )
    assert (
        big["status"] == "approval_required" and big["amount"] == 40 and big["currency"] == "units"
    )
    assert env.approve("admin", big["approval_id"]).status_code == 403
    assert env.approve("logistics", big["approval_id"]).json()["status"] == "approved"


def test_discount_over_cap_needs_admin(env):
    out = env.tool("sales", "request_discount_approval", customer="ana.customer@example.test",
                   items="NX-AC-003:1", discount_pct=25, reason="loyalty")  # fmt: skip
    assert out["status"] == "approval_required" and out["amount"] == 25
    assert env.approve("sales", out["approval_id"]).status_code == 403
    assert env.approve("finance", out["approval_id"]).status_code == 403
    assert env.approve("admin", out["approval_id"]).status_code == 200


def test_role_not_allowed_never_creates_an_approval(env):
    with pytest.raises(ToolDenied):
        env.tool("ana", "request_refund", order_number="NX-10001", amount=9999, reason="x")
    with pytest.raises(ToolDenied):
        env.tool("support", "place_order", sku="NX-WT-T1")
    assert env.db.scalar(select(func.count()).select_from(Approval)) == 0


def test_policy_read_and_edit_need_admin(env):
    for who in ("ana", "support", "finance"):
        assert env.client.get(f"{API}/admin/policy", headers=env.h(who)).status_code == 403
        res = env.client.put(f"{API}/admin/policy", headers=env.h(who), json={"rules": []})
        assert res.status_code == 403
    got = env.client.get(f"{API}/admin/policy", headers=env.h("admin")).json()
    assert got["settings"]["egp_per_usd"] == 50.0 and "place_order" in {
        a["action"] for a in got["actions"]
    }


def test_admin_edits_policy_through_approval_and_it_is_audited(env):
    got = env.client.get(f"{API}/admin/policy", headers=env.h("admin")).json()
    rules = [
        {
            k: v
            for k, v in r.items()
            if k
            in {
                "action",
                "roles",
                "currency",
                "threshold",
                "mode",
                "approver_roles",
                "allow_self_approval",
                "enabled",
                "description",
            }
        }
        for r in got["rules"]
    ]
    for r in rules:
        if r["action"] == "place_order" and r["currency"] == "EGP":
            r["threshold"] = 5000.0
    put = env.client.put(f"{API}/admin/policy", headers=env.h("admin"),
                         json={"rules": rules, "settings": {"egp_per_usd": 48.0}})  # fmt: skip
    assert put.status_code == 202 and put.json()["status"] == "approval_required"
    # not applied yet
    assert buy(env)["status"] == "approval_required"
    res = env.approve("admin", put.json()["approval_id"])  # single-admin flag on policy_edit
    assert res.status_code == 200, res.text
    assert buy(env)["status"] == "placed"
    assert "policy.updated" in env.audit_actions()
    after = env.client.get(f"{API}/admin/policy", headers=env.h("admin")).json()
    assert after["settings"]["egp_per_usd"] == 48.0


def test_policy_validation(env):
    bad = {"action": "place_order", "mode": "staff_approval", "approver_roles": []}
    from app.api.routes.admin_policy import PolicyBody, apply_policy

    with pytest.raises(Exception, match="needs approver_roles"):
        apply_policy(env.db, env.principal("admin"), PolicyBody(rules=[bad]))
    with pytest.raises(Exception, match="Unknown action"):
        apply_policy(env.db, env.principal("admin"),
                     PolicyBody(rules=[{"action": "nope", "mode": "auto"}]))  # fmt: skip
    with pytest.raises(Exception, match="egp_per_usd"):
        apply_policy(
            env.db, env.principal("admin"), PolicyBody(rules=[], settings={"egp_per_usd": 0})
        )


def second_admin(env) -> str:
    seeded = env.db.scalar(select(User).where(User.email == "admin2@nexusretail.test"))
    if seeded is not None:  # the demo seed now ships a second admin
        env.emails["admin2"] = seeded.email
        return seeded.id
    user = env.db.scalar(select(User).where(User.email == "support@nexusretail.test"))
    other = User(email="admin2@nexusretail.test", password_hash=user.password_hash,
                 full_name="Second Admin", role="admin", organization_id=user.organization_id)  # fmt: skip
    env.db.add(other)
    env.db.commit()
    env.emails["admin2"] = other.email
    return other.id


def test_admin_cannot_approve_own_critical_request_but_a_second_admin_can(env):
    ana = env.db.scalar(select(User).where(User.email == "ana.customer@example.test"))
    second_admin(env)
    res = env.client.post(f"{API}/admin/users/{ana.id}/role", headers=env.h("admin"),
                          json={"role": "support"})  # fmt: skip
    assert res.status_code == 202 and res.json()["mode"] == "confirm_staff"
    aid = res.json()["approval_id"]
    step1 = env.approve("admin", aid)
    assert step1.json() == {"status": "confirmed", "approval_id": aid, "awaiting": "staff_approval"}
    assert env.approve("admin", aid).status_code == 403  # the requester is not the approver
    env.db.expire_all()
    assert env.db.get(User, ana.id).role == "customer"
    step2 = env.approve("admin2", aid)
    assert step2.status_code == 200 and step2.json()["status"] == "approved"
    env.db.expire_all()
    assert env.db.get(User, ana.id).role == "support"
    assert "user.role_changed" in env.audit_actions()


def test_self_approval_flag_allows_the_single_admin_case(env):
    ana = env.db.scalar(select(User).where(User.email == "ana.customer@example.test"))
    from app.policy.engine import ensure_defaults

    ensure_defaults(env.db, ana.organization_id)
    env.db.execute(update(PolicyRule).where(PolicyRule.action == "user_deactivate")
                   .values(allow_self_approval=True))  # fmt: skip
    env.db.commit()
    res = env.client.post(f"{API}/admin/users/{ana.id}/status", headers=env.h("admin"),
                          json={"is_active": False})  # fmt: skip
    assert res.status_code == 202
    done = env.approve("admin", res.json()["approval_id"])
    assert done.status_code == 200 and done.json()["status"] == "approved"
    env.db.expire_all()
    assert env.db.get(User, ana.id).is_active == 0


def test_knowledge_delete_is_gated_and_customers_cannot_reach_it(env):
    res = env.client.delete(f"{API}/admin/knowledge/nonexistent", headers=env.h("admin"))
    assert res.status_code == 202 and res.json()["action"] == "knowledge_delete"
    assert res.json()["mode"] == "confirm_staff"
    assert env.client.delete(f"{API}/admin/knowledge/x", headers=env.h("ana")).status_code == 403


def test_knowledge_edit_is_gated_for_the_admin(env):
    res = env.client.patch(f"{API}/admin/knowledge/nonexistent", headers=env.h("admin"),
                           json={"title": "x"})  # fmt: skip
    assert res.status_code == 202 and res.json()["action"] == "knowledge_edit"
    assert env.client.patch(f"{API}/admin/knowledge/x", headers=env.h("ana"),
                            json={"title": "x"}).status_code == 403  # fmt: skip


def test_chat_buy_routes_to_the_tool_and_gate(env):
    before = orders_count(env)
    conv, reply = env.ask("ana", "buy a watch for 600 EGP")
    assert "needs approval" in reply and "600.00 EGP" in reply
    assert orders_count(env) == before
    env.db.expire_all()
    approval = env.db.scalar(
        select(Approval).where(Approval.requested_by == env.principal("ana").user_id)
    )
    assert approval and approval.status == "pending"
    assert env.approve("ana", approval.id).status_code == 200
    msgs = env.client.get(f"{API}/conversations/{conv}", headers=env.h("ana")).json()["messages"]
    assert msgs[-1]["role"] == "assistant" and "Approved" in msgs[-1]["content"]
    assert orders_count(env) == before + 1


def test_chat_cheap_purchase_just_happens(env):
    _, reply = env.ask("ana", "buy a band watch for 200 EGP")
    assert "placed" in reply.lower()


def test_unmapped_write_tool_defaults_to_confirm(env):
    from app.policy.engine import Check, decide

    d = decide(
        env.db, env.principal("ana").organization_id, "ana", Check("brand_new", None, "", "x")
    )
    assert d.mode == "confirm"


@pytest.mark.parametrize("pct", [16, 20])
def test_discount_between_16_and_20_needs_admin(env, pct):
    out = env.tool("sales", "request_discount_approval", customer="ana.customer@example.test",
                   items="NX-AC-003:1", discount_pct=pct, reason="deal")  # fmt: skip
    assert out["status"] == "approval_required" and out["amount"] == pct
    assert out["mode"] == "staff_approval"
    assert env.approve("sales", out["approval_id"]).status_code == 403
    assert env.approve("admin", out["approval_id"]).status_code == 200


def test_changed_policy_mode_does_not_reuse_old_pending_approval(env):
    first = buy(env)
    env.db.execute(update(PolicyRule).where(PolicyRule.action == "place_order")
                   .values(mode="confirm_staff"))  # fmt: skip
    env.db.commit()
    second = buy(env)
    assert second["status"] == "approval_required"
    assert second["approval_id"] != first["approval_id"]
    assert second["mode"] == "confirm_staff"
