from app.admin_settings.service import get_agent_setting
from app.persistence.models import AuditLog
from sqlalchemy import select
from tests.policy.conftest import API


def put(env, who, body):
    return env.client.put(f"{API}/admin/agent-settings", json=body, headers=env.h(who))


def confirm(env, who, approval_id):
    return env.client.post(f"{API}/approvals/{approval_id}/approve", headers=env.h(who))


def test_settings_defaults_and_access(env):
    r = env.client.get(f"{API}/admin/agent-settings", headers=env.h("admin"))
    body = r.json()
    assert [a["agent_role"] for a in body["agents"]][:2] == ["guard", "analyzer"]
    assert all(m["id"] for m in body["models"]) and body["notifications"]["email_enabled"] is False
    assert env.client.get(f"{API}/admin/agent-settings", headers=env.h("ana")).status_code == 403
    assert put(env, "ana", {"agents": []}).status_code == 403


def test_settings_edit_is_gated_then_applies_and_is_readable(env):
    body = {
        "agents": [
            {"agent_role": "writer", "model_id": "groq-gpt-oss-120b", "temperature": 0.3},
            {"agent_role": "extra_role", "model_id": "", "enabled": False, "max_tokens": 200},
        ],
        "notifications": {"email_enabled": True},
    }
    r = put(env, "admin", body)
    assert r.status_code == 202 and r.json()["status"] == "approval_required"
    org = env.principal("admin").organization_id
    assert get_agent_setting(env.db, org, "writer") is None  # nothing applied yet
    ok = confirm(env, "admin", r.json()["approval_id"])
    assert ok.status_code == 200, ok.text
    env.db.expire_all()
    w = get_agent_setting(env.db, org, "writer")
    assert w.model_id == "groq-gpt-oss-120b" and w.temperature == 0.3 and w.enabled
    assert get_agent_setting(env.db, org, "extra_role").enabled is False
    got = env.client.get(f"{API}/admin/agent-settings", headers=env.h("admin")).json()
    assert "extra_role" in [a["agent_role"] for a in got["agents"]]
    assert got["notifications"]["email_enabled"] is True
    assert "agent_settings.updated" in env.audit_actions()


def test_settings_validation(env):
    def code(agents):
        return put(env, "admin", {"agents": agents}).status_code

    assert code([{"agent_role": "writer", "model_id": "no-such-model"}]) == 422
    assert code([{"agent_role": "Bad Role"}]) == 422
    from app.api.routes import admin_settings as m
    from app.core.auth import Principal

    admin = env.principal("admin")
    for agents in (
        [{"agent_role": "writer"}, {"agent_role": "writer"}],
        [{"agent_role": "guard", "enabled": False}],
        [{"agent_role": "writer", "model_id": "nope"}],
    ):
        try:
            m.apply_settings(
                env.db,
                Principal(admin.user_id, admin.organization_id, "admin", "internal"),
                m.AgentSettingsBody(agents=agents),
            )
            raise AssertionError("expected 422")
        except Exception as e:  # noqa: BLE001
            assert getattr(e, "status_code", None) == 422


def test_users_filters_and_summary(env):
    h = env.h("admin")
    allu = env.client.get(f"{API}/admin/users", headers=h).json()
    assert allu["summary"]["total"] == len(allu["items"]) and "admin" in allu["summary"]["by_role"]
    assert all("created_at" in u and u["locked"] is False for u in allu["items"])
    only = env.client.get(f"{API}/admin/users?role=customer", headers=h).json()["items"]
    assert only and all(u["role"] == "customer" for u in only)
    q = env.client.get(f"{API}/admin/users?q=OMAR", headers=h).json()["items"]
    assert [u["email"] for u in q] == ["omar.customer@example.test"]
    none = env.client.get(f"{API}/admin/users?is_active=false", headers=h).json()["items"]
    assert none == []


def test_audit_filters_and_pagination(env):
    h = env.h("admin")
    env.tool("ana", "place_order", sku="NX-WT-T1", quantity=1, currency="EGP")
    a = env.client.get(f"{API}/admin/audit?limit=1", headers=h).json()
    assert a["total"] >= 1 and len(a["items"]) == 1 and a["offset"] == 0
    b = env.client.get(f"{API}/admin/audit?q=place_order&actor=nobody", headers=h).json()
    assert b["total"] == 0
    c = env.client.get(f"{API}/admin/audit?q=place_order&offset=0", headers=h).json()
    assert c["total"] >= 1


def test_usage_has_agent_and_daily_breakdown(env):
    env.ask("ana", "Where is my order?")
    u = env.client.get(f"{API}/admin/usage?days=7", headers=env.h("admin")).json()
    assert isinstance(u["by_agent"], list) and isinstance(u["daily"], list)


def test_notifications_flow(env):
    out = env.tool("ana", "place_order", sku="NX-WT-T1", quantity=1, currency="EGP")
    n = env.client.get(f"{API}/notifications", headers=env.h("ana")).json()
    assert n["unread"] == 1 and n["items"][0]["kind"] == "approval_needed"
    assert n["items"][0]["approval_id"] == out["approval_id"]
    # staff do not see a customer's confirm-only approval
    assert env.client.get(f"{API}/notifications", headers=env.h("support")).json()["items"] == []
    key = n["items"][0]["key"]
    r = env.client.post(
        f"{API}/notifications/read", json={"keys": [key, "bogus"]}, headers=env.h("ana")
    )
    assert r.json() == {"marked": 1}
    again = env.client.get(f"{API}/notifications", headers=env.h("ana")).json()
    assert again["unread"] == 0 and again["items"][0]["read"] is True
    env.approve("ana", out["approval_id"])
    after = env.client.get(f"{API}/notifications", headers=env.h("ana")).json()
    assert (
        after["items"][0]["kind"] == "approval_update" and after["items"][0]["status"] == "approved"
    )
    assert after["unread"] == 1
    all_ = env.client.post(f"{API}/notifications/read", json={"all": True}, headers=env.h("ana"))
    assert all_.json()["marked"] >= 1
    assert env.client.get(f"{API}/notifications", headers=env.h("ana")).json()["unread"] == 0
    assert env.client.get(f"{API}/notifications").status_code == 401


def test_staff_notified_of_pending_approval_and_email_stub(env):
    r = put(env, "admin", {"agents": [], "notifications": {"email_enabled": True}})
    assert confirm(env, "admin", r.json()["approval_id"]).status_code == 200
    # an admin-approval action by another role: discount above 15 pct
    out = env.tool("sales", "request_discount_approval",
                   customer="ana.customer@example.test", items="NX-AC-003:1",
                   discount_pct=25, reason="loyalty")  # fmt: skip
    assert out["status"] == "approval_required"
    n = env.client.get(f"{API}/notifications", headers=env.h("admin")).json()
    assert n["action_needed"] >= 1
    env.db.expire_all()
    stub = env.db.scalars(
        select(AuditLog).where(AuditLog.action == "notification.email_stub")
    ).all()
    assert len(stub) == 1 and "admin@nexusretail.test" in stub[0].details_json
