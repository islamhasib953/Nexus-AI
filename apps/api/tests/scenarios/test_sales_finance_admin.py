"""End-to-end scenario tests for the sales, finance and admin tools and admin endpoints.

Runs against a seeded demo database (SQLite, mock model) through both the tool layer
(role enforcement, audit entries) and the HTTP admin API.
"""

from pathlib import Path

import pytest
from app.core.auth import Principal
from app.core.config import Settings
from app.core.roles import workspace_for_role
from app.main import create_app
from app.persistence.models import Approval, AuditLog, Document, Invoice, Order, User
from app.retail.seed import seed_demo
from app.retail.tools import ToolDenied, ToolError, run_tool
from app.retail.tools_admin import run_admin_tool
from app.retail.tools_finance import run_finance_tool
from app.retail.tools_sales import run_sales_tool
from fastapi.testclient import TestClient
from sqlalchemy import func, select

pytestmark = pytest.mark.usefixtures("policy_off")


PW = "Nexus#Demo2026"
EMAILS = {
    "admin": "admin@nexusretail.test",
    "sales": "sales@nexusretail.test",
    "finance": "finance@nexusretail.test",
    "support": "support@nexusretail.test",
    "customer": "ana.customer@example.test",
    "customer2": "omar.customer@example.test",
}


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'sfa.db'}",
        identity_provider="local",
        chat_engine="pipeline",
    )
    with TestClient(create_app(settings)) as test_client:
        with test_client.app.state.database.session_factory() as db:
            seed_demo(db, test_client.app.state.documents)
        yield test_client


@pytest.fixture()
def db(client):
    with client.app.state.database.session_factory() as session:
        yield session


def login(client: TestClient, who: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": EMAILS[who], "password": PW})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def principal(db, role: str) -> Principal:
    user = db.scalar(select(User).where(User.email == EMAILS[role]))
    return Principal(user.id, user.organization_id, user.role, workspace_for_role(user.role))


def paid_invoice(db) -> Invoice:
    return db.scalar(select(Invoice).where(Invoice.paid > 0, Invoice.status == "paid").limit(1))


def open_invoice(db) -> Invoice:
    return db.scalar(
        select(Invoice).where(Invoice.status == "open", Invoice.amount > Invoice.paid).limit(1)
    )


def audits(db, action: str) -> list[AuditLog]:
    return db.scalars(select(AuditLog).where(AuditLog.action == action)).all()


# ---- sales tools ----------------------------------------------------------------------------


def test_sales_pipeline_counts_for_sales_and_values_for_admin(client, db):
    result = run_sales_tool(db, principal(db, "sales"), "sales_pipeline", {})
    assert sum(stage["orders"] for stage in result["pipeline"].values()) > 0
    assert all("total_value" not in stage for stage in result["pipeline"].values())
    admin_view = run_sales_tool(db, principal(db, "admin"), "sales_pipeline", {})
    assert all("total_value" in stage for stage in admin_view["pipeline"].values())


def test_top_customers_ranked_and_scoped(client, db):
    result = run_sales_tool(db, principal(db, "sales"), "top_customers", {"limit": 5})
    customers = result["top_customers"]
    assert 1 <= len(customers) <= 5
    counts = [c["orders"] for c in customers]
    assert counts == sorted(counts, reverse=True)
    assert all("total_spend" not in c for c in customers)
    admin_view = run_sales_tool(db, principal(db, "admin"), "top_customers", {"limit": 3})
    assert all("total_spend" in c for c in admin_view["top_customers"])
    with pytest.raises(ToolError):
        run_sales_tool(db, principal(db, "sales"), "top_customers", {"limit": "abc"})


def test_draft_quote_math_and_caps(client, db):
    sales = principal(db, "sales")
    result = run_sales_tool(
        db,
        sales,
        "draft_quote",
        {
            "customer": "Ana Mostafa",  # premium segment, 15% cap
            "items": ["NX-PH-001 x2"],
            "discount_pct": 10,
        },
    )
    quote = result["quote"]
    assert quote["subtotal"] == 34998.0
    assert quote["discount_amount"] == 3499.8
    assert quote["total"] == 31498.2
    assert result["status"] == "draft"
    assert (
        "hack"
        not in run_sales_tool(  # unknown kwargs are dropped, not forwarded
            db, sales, "draft_quote", {"customer": "Ana Mostafa", "items": "NX-AC-005", "hack": 1}
        )["quote"]
    )
    with pytest.raises(ToolError, match="cap"):
        run_sales_tool(
            db,
            sales,
            "draft_quote",
            {
                "customer": "Ana Mostafa",
                "items": ["NX-PH-001"],
                "discount_pct": 20,
            },
        )
    with pytest.raises(ToolError, match="Unknown product SKU"):
        run_sales_tool(
            db,
            sales,
            "draft_quote",
            {
                "customer": "Ana Mostafa",
                "items": ["NOPE-1"],
            },
        )
    with pytest.raises(ToolError, match="Customer not found"):
        run_sales_tool(db, sales, "draft_quote", {"customer": "Nobody", "items": ["NX-PH-001"]})
    with pytest.raises(ToolError, match="Quantity"):
        run_sales_tool(
            db,
            sales,
            "draft_quote",
            {
                "customer": "Ana Mostafa",
                "items": ["NX-PH-001 x0"],
            },
        )


def test_request_discount_approval_writes_approval_and_audit(client, db):
    sales = principal(db, "sales")
    result = run_sales_tool(
        db,
        sales,
        "request_discount_approval",
        {
            "customer": "Omar Khaled",
            "items": ["NX-TV-002"],
            "discount_pct": 25,
            "reason": "End-of-quarter deal",
        },
    )
    approval = db.get(Approval, result["approval_id"])
    assert approval is not None and approval.status == "pending"
    assert approval.action_type == "sales.discount"
    assert approval.requested_by == sales.user_id
    assert len(audits(db, "sales.discount_requested")) == 1
    with pytest.raises(ToolError, match="reason"):
        run_sales_tool(
            db,
            sales,
            "request_discount_approval",
            {
                "customer": "Omar Khaled",
                "items": ["NX-TV-002"],
                "discount_pct": 25,
            },
        )
    with pytest.raises(ToolError, match="above 0"):
        run_sales_tool(
            db,
            sales,
            "request_discount_approval",
            {
                "customer": "Omar Khaled",
                "items": ["NX-TV-002"],
                "discount_pct": 0,
                "reason": "x",
            },
        )


def test_sales_tools_role_boundaries(client, db):
    with pytest.raises(ToolDenied):
        run_sales_tool(
            db,
            principal(db, "finance"),
            "draft_quote",
            {
                "customer": "Ana Mostafa",
                "items": ["NX-PH-001"],
            },
        )
    with pytest.raises(ToolDenied):
        run_sales_tool(db, principal(db, "customer"), "sales_pipeline", {})
    with pytest.raises(ToolDenied):
        run_sales_tool(
            db,
            principal(db, "admin"),
            "request_discount_approval",
            {
                "customer": "Ana Mostafa",
                "items": ["NX-PH-001"],
                "discount_pct": 30,
                "reason": "x",
            },
        )
    with pytest.raises(ToolError, match="Unknown tool"):
        run_sales_tool(db, principal(db, "sales"), "nope", {})
    with pytest.raises(ToolError, match="Invalid tool arguments"):
        run_sales_tool(db, principal(db, "sales"), "sales_pipeline", ["not-a-dict"])


# ---- finance tools --------------------------------------------------------------------------


def test_aging_report_buckets_add_up(client, db):
    result = run_finance_tool(db, principal(db, "finance"), "aging_report", {})
    buckets = result["buckets"]
    assert set(buckets) == {"current", "1-30", "31-60", "61-90", "90+"}
    total = round(sum(b["outstanding"] for b in buckets.values()), 2)
    assert total == result["total_outstanding"]
    assert total > 0  # the seed always leaves some invoices unpaid
    expected = db.scalar(
        select(func.coalesce(func.sum(Invoice.amount - Invoice.paid), 0.0)).where(
            Invoice.amount > 0
        )
    )
    assert result["total_outstanding"] == round(expected, 2)


def test_revenue_by_period(client, db):
    finance = principal(db, "finance")
    result = run_finance_tool(db, finance, "revenue_by_period", {})
    assert result["orders"] > 0 and result["orders_value"] > 0
    assert result["invoiced"] >= result["collected"]
    empty = run_finance_tool(
        db,
        finance,
        "revenue_by_period",
        {
            "start": "2020-01-01",
            "end": "2020-02-01",
        },
    )
    assert empty["orders"] == 0 and empty["orders_value"] == 0
    with pytest.raises(ToolError, match="after start"):
        run_finance_tool(
            db,
            finance,
            "revenue_by_period",
            {
                "start": "2026-11-01",
                "end": "2026-10-01",
            },
        )
    with pytest.raises(ToolError, match="366"):
        run_finance_tool(
            db,
            finance,
            "revenue_by_period",
            {
                "start": "2020-01-01",
                "end": "2026-01-01",
            },
        )
    with pytest.raises(ToolError, match="date"):
        run_finance_tool(db, finance, "revenue_by_period", {"start": "not-a-date"})


def test_support_requests_and_finance_decides_refund(client, db):
    """Refunds use the shared issue flow (Worker D): support asks, finance decides."""
    invoice = paid_invoice(db)
    assert invoice is not None
    order = db.scalar(select(Order).where(Order.id == invoice.order_id))
    finance = principal(db, "finance")
    support = principal(db, "support")

    with pytest.raises(ToolDenied):
        run_tool(
            db,
            finance,
            "request_refund",
            {"order_number": order.order_number, "amount": 1.0, "reason": "not a finance task"},
        )
    requested = run_tool(
        db,
        support,
        "request_refund",
        {
            "order_number": order.order_number,
            "amount": invoice.paid,
            "reason": "Arrived damaged",
        },
    )
    assert requested["issue_id"]

    with pytest.raises(ToolError, match="reason when rejecting"):
        run_tool(
            db,
            finance,
            "decide_refund",
            {"issue_id": requested["issue_id"], "decision": "reject"},
        )
    with pytest.raises(ToolDenied):
        run_tool(
            db,
            principal(db, "sales"),
            "decide_refund",
            {"issue_id": requested["issue_id"], "decision": "approve"},
        )
    decided = run_tool(
        db,
        finance,
        "decide_refund",
        {
            "issue_id": requested["issue_id"],
            "decision": "approve",
            "note": "Confirmed with the carrier.",
        },
    )
    assert decided["status"] == "refunded"
    actions = {a.action for a in db.scalars(select(AuditLog)).all()}
    assert {"refund.request", "refund.approve"} <= actions


def test_credit_note_reduces_outstanding_once(client, db):
    finance = principal(db, "finance")
    invoice = open_invoice(db)
    assert invoice is not None
    outstanding = round(invoice.amount - invoice.paid, 2)
    result = run_finance_tool(
        db,
        finance,
        "issue_credit_note",
        {
            "invoice": invoice.invoice_number,
            "amount": round(outstanding / 2, 2),
            "reason": "Damaged goods",
        },
    )
    assert result["credit_note"] == f"CN-{invoice.invoice_number}"
    assert result["outstanding_after"] == round(outstanding / 2, 2)
    note = db.scalar(select(Invoice).where(Invoice.invoice_number == result["credit_note"]))
    assert note.amount == -round(outstanding / 2, 2) and note.status == "credit_note"
    assert len(audits(db, "finance.credit_note_issued")) == 1
    with pytest.raises(ToolError, match="already exists"):
        run_finance_tool(
            db,
            finance,
            "issue_credit_note",
            {
                "invoice": invoice.invoice_number,
                "reason": "again",
            },
        )
    other = db.scalar(
        select(Invoice)
        .where(
            Invoice.status == "open",
            Invoice.amount > Invoice.paid,
            Invoice.invoice_number != invoice.invoice_number,
        )
        .limit(1)
    )
    if other is not None:
        other_outstanding = round(other.amount - other.paid, 2)
        with pytest.raises(ToolError, match="exceed"):
            run_finance_tool(
                db,
                finance,
                "issue_credit_note",
                {
                    "invoice": other.invoice_number,
                    "amount": other_outstanding + 1,
                    "reason": "too much",
                },
            )
    done = paid_invoice(db)
    if done is not None:
        with pytest.raises(ToolError, match="no outstanding"):
            run_finance_tool(
                db,
                finance,
                "issue_credit_note",
                {
                    "invoice": done.invoice_number,
                    "reason": "paid already",
                },
            )


def test_finance_customer_lookup_and_role_boundaries(client, db):
    result = run_finance_tool(
        db,
        principal(db, "finance"),
        "find_customer_account",
        {
            "customer": "ana.customer@example.test",
        },
    )
    assert result["customer"]["invoiced"] >= result["customer"]["collected"]
    with pytest.raises(ToolError, match="Customer not found"):
        run_finance_tool(
            db,
            principal(db, "finance"),
            "find_customer_account",
            {
                "customer": "Ghost",
            },
        )
    with pytest.raises(ToolDenied):
        run_finance_tool(db, principal(db, "sales"), "aging_report", {})
    with pytest.raises(ToolDenied):
        run_finance_tool(
            db,
            principal(db, "support"),
            "issue_credit_note",
            {
                "invoice": "INV-1",
                "reason": "x",
            },
        )
    with pytest.raises(ToolError, match="Invalid tool arguments"):
        run_finance_tool(db, principal(db, "finance"), "aging_report", "bad")


# ---- admin tools ----------------------------------------------------------------------------


def test_admin_list_users_filters(client, db):
    admin = principal(db, "admin")
    result = run_admin_tool(db, admin, "admin_list_users", {})
    emails = {u["email"] for u in result["users"]}
    assert EMAILS["admin"] in emails and EMAILS["customer"] in emails
    only_customers = run_admin_tool(db, admin, "admin_list_users", {"role": "customer"})
    assert all(u["role"] == "customer" for u in only_customers["users"])
    search = run_admin_tool(db, admin, "admin_list_users", {"q": "ana.customer"})
    assert [u["email"] for u in search["users"]] == [EMAILS["customer"]]


def test_admin_deactivate_reactivate_with_audit(client, db):
    admin = principal(db, "admin")
    omar = db.scalar(select(User).where(User.email == EMAILS["customer2"]))
    result = run_admin_tool(
        db,
        admin,
        "admin_set_user_active",
        {
            "email": EMAILS["customer2"],
            "active": False,
        },
    )
    assert result["changed"] is True and result["user"]["is_active"] is False
    db.expire_all()
    assert db.get(User, omar.id).is_active == 0
    assert len(audits(db, "user.deactivated")) == 1
    again = run_admin_tool(
        db,
        admin,
        "admin_set_user_active",
        {
            "user_id": omar.id,
            "active": False,
        },
    )
    assert again["changed"] is False
    with pytest.raises(ToolDenied, match="own account"):
        run_admin_tool(
            db,
            admin,
            "admin_set_user_active",
            {
                "user_id": admin.user_id,
                "active": False,
            },
        )
    with pytest.raises(ToolError, match="User not found"):
        run_admin_tool(
            db, admin, "admin_set_user_active", {"email": "ghost@x.test", "active": False}
        )
    with pytest.raises(ToolError, match="active must be"):
        run_admin_tool(db, admin, "admin_set_user_active", {"user_id": omar.id, "active": "huh"})
    back = run_admin_tool(db, admin, "admin_set_user_active", {"user_id": omar.id, "active": True})
    assert back["changed"] is True and back["user"]["is_active"] is True
    assert len(audits(db, "user.reactivated")) == 1


def test_audit_log_view_and_usage_cost(client, db):
    admin = principal(db, "admin")
    run_admin_tool(
        db, admin, "admin_set_user_active", {"email": EMAILS["customer2"], "active": False}
    )
    entries = run_admin_tool(db, admin, "audit_log_view", {})["entries"]
    assert entries and entries[0]["action"] == "user.deactivated"
    filtered = run_admin_tool(db, admin, "audit_log_view", {"action": "user.deact"})
    assert all(e["action"].startswith("user.deact") for e in filtered["entries"])
    assert filtered["entries"]
    usage = run_admin_tool(db, admin, "usage_and_cost", {"days": 30})
    assert usage["window_days"] == 30
    assert usage["estimated_cost_usd"] >= 0
    assert set(usage["runs"]) == {"total", "failed"}
    with pytest.raises(ToolError, match="days"):
        run_admin_tool(db, admin, "usage_and_cost", {"days": "x"})
    with pytest.raises(ToolDenied):
        run_admin_tool(db, principal(db, "sales"), "admin_list_users", {})
    with pytest.raises(ToolDenied):
        run_admin_tool(db, principal(db, "customer"), "audit_log_view", {})


# ---- admin HTTP endpoints -------------------------------------------------------------------


def test_status_endpoint_deactivate_blocks_login(client, db):
    admin = login(client, "admin")
    omar = db.scalar(select(User).where(User.email == EMAILS["customer2"]))
    response = client.post(
        f"/api/v1/admin/users/{omar.id}/status", json={"is_active": False}, headers=admin
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False and response.json()["changed"] is True
    blocked = client.post("/api/v1/auth/login", json={"email": EMAILS["customer2"], "password": PW})
    assert blocked.status_code == 401
    again = client.post(
        f"/api/v1/admin/users/{omar.id}/status", json={"is_active": False}, headers=admin
    )
    assert again.json()["changed"] is False
    back = client.post(
        f"/api/v1/admin/users/{omar.id}/status", json={"is_active": True}, headers=admin
    )
    assert back.status_code == 200
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": EMAILS["customer2"], "password": PW}
        ).status_code
        == 200
    )


def test_status_endpoint_guards(client, db):
    admin = login(client, "admin")
    admin_id = db.scalar(select(User).where(User.email == EMAILS["admin"])).id
    omar_id = db.scalar(select(User).where(User.email == EMAILS["customer2"])).id
    assert (
        client.post(
            f"/api/v1/admin/users/{admin_id}/status", json={"is_active": False}, headers=admin
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/admin/users/nope/status", json={"is_active": False}, headers=admin
        ).status_code
        == 404
    )
    sales = login(client, "sales")
    assert (
        client.post(
            f"/api/v1/admin/users/{omar_id}/status", json={"is_active": False}, headers=sales
        ).status_code
        == 403
    )
    assert client.post(
        f"/api/v1/admin/users/{omar_id}/status", json={"is_active": False}
    ).status_code in {401, 403}


def test_audit_endpoint(client, db):
    admin = login(client, "admin")
    sales = login(client, "sales")
    omar_id = db.scalar(select(User).where(User.email == EMAILS["customer2"])).id
    client.post(f"/api/v1/admin/users/{omar_id}/status", json={"is_active": False}, headers=admin)
    response = client.get("/api/v1/admin/audit", headers=admin)
    assert response.status_code == 200
    actions = [item["action"] for item in response.json()["items"]]
    assert "user.deactivated" in actions
    filtered = client.get(
        "/api/v1/admin/audit", params={"action": "user.deact", "outcome": "success"}, headers=admin
    )
    assert all(i["action"].startswith("user.deact") for i in filtered.json()["items"])
    assert client.get("/api/v1/admin/audit", headers=sales).status_code == 403


def test_usage_endpoint(client, db):
    admin = login(client, "admin")
    response = client.get("/api/v1/admin/usage", headers=admin)
    assert response.status_code == 200
    body = response.json()
    assert body["window_days"] == 7
    assert {
        "model_calls",
        "input_tokens",
        "output_tokens",
        "estimated_cost_usd",
        "by_provider",
        "by_model",
        "runs",
        "agent_calls",
    } <= set(body)
    assert client.get("/api/v1/admin/usage", params={"days": 400}, headers=admin).status_code == 422
    assert client.get("/api/v1/admin/usage", headers=login(client, "finance")).status_code == 403


# ---- pipeline-level: chats that reach the new tools -----------------------------------------


def ask(client: TestClient, headers: dict, text: str):
    conversation = client.post("/api/v1/conversations", json={}, headers=headers).json()["id"]
    run = client.post(
        f"/api/v1/conversations/{conversation}/runs", json={"content": text}, headers=headers
    ).json()
    stream = client.get(run["events_url"], headers=headers).text
    detail = client.get(f"/api/v1/conversations/{conversation}", headers=headers).json()
    return detail["messages"][-1], stream


def test_pipeline_finance_chat_calls_aging_report(client, db):
    message, stream = ask(client, login(client, "finance"), "Show me the aging report")
    assert '"tool": "aging_report"' in stream
    assert '"ok": true' in stream
    meta = message.get("meta")
    assert meta and any(r["tool"] == "aging_report" and r["ok"] for r in meta["tool_results"])


def test_pipeline_sales_chat_calls_pipeline_and_quote(client, db):
    headers = login(client, "sales")
    _, stream = ask(client, headers, "What does the order pipeline look like?")
    assert '"tool": "sales_pipeline"' in stream
    _, stream = ask(client, headers, "Draft a quote for Ahmed Hassan: NX-PH-001 x1 at 5% discount")
    assert '"tool": "draft_quote"' in stream
    assert "16624.05" in stream  # 17499.00 less 5%


def test_pipeline_admin_chat_calls_audit_log(client, db):
    _, stream = ask(client, login(client, "admin"), "Show me the audit log")
    assert '"tool": "audit_log_view"' in stream


def test_pipeline_sales_cannot_reach_finance_tools(client, db):
    message, stream = ask(client, login(client, "sales"), "Show me the aging report")
    assert "aging_report" not in stream
    assert "aging" not in (message.get("meta") or {}).get("tool_results", [])


def seeded_doc(db, scope: str = "company_kb") -> Document:
    return db.scalar(
        select(Document).where(Document.scope == scope, Document.deleted_at.is_(None)).limit(1)
    )


def test_knowledge_get_edit_reindex(client, db):
    admin = login(client, "admin")
    doc = seeded_doc(db)
    assert doc is not None
    got = client.get(f"/api/v1/admin/knowledge/{doc.id}", headers=admin)
    assert got.status_code == 200
    assert got.json()["content"].strip()

    edited = client.patch(
        f"/api/v1/admin/knowledge/{doc.id}",
        json={"content": "Replaced policy: refunds now take five days."},
        headers=admin,
    )
    assert edited.status_code == 200
    assert edited.json()["version"] == doc.version + 1
    reread = client.get(f"/api/v1/admin/knowledge/{edited.json()['id']}", headers=admin)
    assert "five days" in reread.json()["content"]
    assert "document.update" in {a.action for a in db.scalars(select(AuditLog)).all()}

    reindexed = client.post(f"/api/v1/admin/knowledge/{edited.json()['id']}/reindex", headers=admin)
    assert reindexed.status_code == 200
    assert reindexed.json()["version"] == doc.version + 2
    assert "document.reindex" in {a.action for a in db.scalars(select(AuditLog)).all()}

    retitled = client.patch(
        f"/api/v1/admin/knowledge/{reindexed.json()['id']}",
        json={"title": "Refunds policy v3"},
        headers=admin,
    )
    assert retitled.status_code == 200 and retitled.json()["title"] == "Refunds policy v3"


def test_knowledge_endpoint_guards(client, db):
    admin = login(client, "admin")
    sales = login(client, "sales")
    doc = seeded_doc(db)
    assert client.get("/api/v1/admin/knowledge/missing", headers=admin).status_code == 404
    assert (
        client.patch(f"/api/v1/admin/knowledge/{doc.id}", json={}, headers=admin).status_code == 422
    )
    assert client.get(f"/api/v1/admin/knowledge/{doc.id}", headers=sales).status_code == 403
    assert (
        client.patch(
            f"/api/v1/admin/knowledge/{doc.id}", json={"content": "x"}, headers=sales
        ).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/admin/knowledge/{doc.id}/reindex", headers=sales).status_code == 403
    )
    private = client.post(
        "/api/v1/knowledge/documents",
        json={"title": "mine", "content": "private text"},
        headers=admin,
    )
    assert private.status_code == 201
    assert (
        client.patch(
            f"/api/v1/admin/knowledge/{private.json()['id']}", json={"content": "y"}, headers=admin
        ).status_code
        == 404
    )
