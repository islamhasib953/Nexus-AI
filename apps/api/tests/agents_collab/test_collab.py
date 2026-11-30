import json
from types import SimpleNamespace

from app.agents.collab import (
    GROQ_ROLE_DEFAULTS,
    MAX_ROUNDS,
    Trace,
    parse_role_models,
    review_draft,
    role_model,
    tool_policy,
)
from app.agents.contracts import AgentRequest
from app.agents.pipeline import ChatPipeline
from app.llm.models import CompletionResult, ModelGatewayError
from tests.test_pipeline import ask, first_order, login, make_client


def test_parse_and_role_model_config():
    assert parse_role_models("analyst=a, bogus=x, reviewer=r,responder=") == {
        "analyst": "a",
        "reviewer": "r",
    }
    mock = SimpleNamespace(model_provider="mock", agent_role_models="")
    assert role_model(mock, "analyst") is None
    groq = SimpleNamespace(model_provider="groq", agent_role_models="reviewer=custom")
    assert role_model(groq, "reviewer") == "custom"
    assert role_model(groq, "analyst") == GROQ_ROLE_DEFAULTS["analyst"]
    assert role_model(groq, "retriever") is None


def test_tool_policy_states():
    assert tool_policy(
        {"ok": True, "data": {"status": "approval_required", "approval_id": "a1"}}
    ) == {
        "policy": "approval_required",
        "approval_id": "a1",
    }
    assert tool_policy({"ok": False, "error": "Blocked by policy: no"})["policy"] == "denied"
    assert tool_policy({"ok": False, "error": "x"})["policy"] == "error"
    assert tool_policy({"ok": True, "data": {}})["policy"] == "auto"


def test_trace_scrubs_secrets_and_numbers_sequence():
    t = Trace()
    t.add(1, "analyst", "responder", "plan", "key sk-abcdefghijklmnopqrstuvwxyz123456", {"k": "x"})
    t.add(1, "responder", "reviewer", "draft", "d")
    assert [h["sequence"] for h in t.handoffs] == [1, 2]
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in t.handoffs[0]["summary"]
    assert t.progress[0].event_type == "handoff"


def test_review_rules():
    args = dict(
        prompt="total?",
        arabic=False,
        tool_results=[{"ok": True, "data": {"t": 120}}],
        evidence_text="",
    )
    assert review_draft("The total is 120.", from_model=True, **args)["verdict"] == "approve"
    bad = review_draft("The total is 999.", from_model=True, **args)
    assert bad["verdict"] == "revise" and "999" in bad["issues"][0]
    assert review_draft("The total is 999.", from_model=False, **args)["verdict"] == "approve"
    assert review_draft(" ", from_model=False, **args)["verdict"] == "revise"
    assert review_draft("hello", from_model=True, **{**args, "arabic": True})["verdict"] == "revise"
    assert review_draft("مرحبا بك في المتجر اليوم", from_model=True, **args)["verdict"] == "revise"
    gate = [
        {"ok": True, "data": {"status": "approval_required", "message": "Needs approval first"}}
    ]
    assert (
        review_draft("done", from_model=True, **{**args, "tool_results": gate})["verdict"]
        == "revise"
    )


def _plan(order):
    return json.dumps(
        {
            "intent": "order_status",
            "language": "en",
            "tool_calls": [{"name": "order_status", "arguments": {"order_number": order}}],
            "needs_knowledge": False,
            "search_query": "x",
        }
    )


class FakeRouter:
    """Stands in for the model gateway: answers by role-specific scripted text."""

    def __init__(self, settings, replies):
        self.settings = settings
        self.replies = list(replies)
        self.preferred = []

    def complete(self, db, org, request, run_id=None, preferred_model_id=None):
        self.preferred.append(preferred_model_id)
        if not self.replies:
            raise ModelGatewayError("none")
        text = self.replies.pop(0)
        return CompletionResult(text, 10, 5, preferred_model_id or "m", "fake")


def _run(client, replies, prompt, email="ana.customer@example.test", settings=None):
    app = client.app
    router = FakeRouter(settings or app.state.settings, replies)
    pipeline = ChatPipeline(router, app.state.documents)
    from app.persistence.models import Conversation, User
    from sqlalchemy import select

    with app.state.database.session_factory() as db:
        user = db.scalar(select(User).where(User.email == email))
        conv = db.scalar(select(Conversation).limit(1))
        req = AgentRequest(
            prompt=prompt,
            organization_id=user.organization_id,
            user_id=user.id,
            workspace="customer",
            role=user.role,
            conversation_id=conv.id if conv else "c",
            run_id="r-1",
        )
        return pipeline.execute(db, req), router


def test_reviewer_sends_back_then_approves(tmp_path):
    client = make_client(tmp_path)
    order = first_order(client, "ana.customer@example.test")
    plan = _plan(order)
    settings = SimpleNamespace(model_provider="groq", agent_role_models="")
    resp, router = _run(
        client,
        [plan, "Your order total is 987654 EGP.", f"Order {order} status is shown above."],
        f"Where is my order {order}?",
        settings=settings,
    )
    hs = [p.data for p in resp.progress if p.event_type == "handoff"]
    kinds = [h["kind"] for h in hs]
    assert "revision_request" in kinds and kinds.count("draft") == 2
    assert kinds[-2:] == ["approval", "final"]
    assert hs[kinds.index("revision_request")]["to_role"] == "responder"
    assert router.preferred[0] == GROQ_ROLE_DEFAULTS["analyst"]
    assert router.preferred[1] == GROQ_ROLE_DEFAULTS["responder"]
    assert "987654" not in resp.content


def test_unfixed_draft_falls_back_to_rule_based_after_max_rounds(tmp_path):
    client = make_client(tmp_path)
    order = first_order(client, "ana.customer@example.test")
    plan = _plan(order)
    resp, _ = _run(client, [plan, "Total 424242.", "Total 424242."], f"Where is my order {order}?")
    hs = [p.data for p in resp.progress if p.event_type == "handoff"]
    assert max(h["round"] for h in hs) == MAX_ROUNDS
    assert order in resp.content and "424242" not in resp.content


def test_trace_endpoint_end_to_end(tmp_path):
    client = make_client(tmp_path)
    ana = login(client, "ana.customer@example.test")
    order = first_order(client, "ana.customer@example.test")
    _, stream, _ = ask(client, ana, f"Where is my order {order}?")
    assert "handoff" in stream
    run_id = client.get("/api/v1/conversations", headers=ana).json()
    conv = run_id[0]["id"] if isinstance(run_id, list) else run_id["items"][0]["id"]
    detail = client.get(f"/api/v1/conversations/{conv}", headers=ana).json()
    from app.persistence.models import Run
    from sqlalchemy import select

    with client.app.state.database.session_factory() as db:
        rid = db.scalar(select(Run.id).order_by(Run.created_at.desc()))
    assert detail["messages"]
    trace = client.get(f"/api/v1/runs/{rid}/trace", headers=ana)
    assert trace.status_code == 200
    body = trace.json()
    assert [r["role"] for r in body["roles"]] == [
        "analyst",
        "retriever",
        "tool_user",
        "responder",
        "reviewer",
    ]
    kinds = [h["kind"] for h in body["handoffs"]]
    assert kinds[0] in ("tool_request", "plan") and kinds[-1] == "final"
    assert body["summary"]["approved"] is True
    assert body["summary"]["handoff_count"] == len(body["handoffs"])
    # other users cannot read it; unauthenticated is refused
    omar = login(client, "omar.customer@example.test")
    assert client.get(f"/api/v1/runs/{rid}/trace", headers=omar).status_code == 404
    assert client.get(f"/api/v1/runs/{rid}/trace").status_code in (401, 403)


def test_tool_needing_approval_shows_policy_in_trace(tmp_path):
    client = make_client(tmp_path)
    admin = login(client, "admin@nexusretail.test")
    answer, _, conv = ask(client, admin, "Please deactivate omar.customer@example.test")
    from app.persistence.models import Run
    from sqlalchemy import select

    with client.app.state.database.session_factory() as db:
        rid = db.scalar(select(Run.id).order_by(Run.created_at.desc()))
    body = client.get(f"/api/v1/runs/{rid}/trace", headers=admin).json()
    results = [h for h in body["handoffs"] if h["kind"] == "tool_result"]
    assert results and results[0]["payload"]["results"][0]["policy"] == "approval_required"
    assert body["summary"]["approval_required"] is True
    assert body["summary"]["approved"] is True


def test_template_renders_tool_data_with_count_fields():
    """Regression (live Groq run): a tool result whose 'orders' key is a count, not a list, must not crash."""
    from app.agents.pipeline import _render_tool

    out = _render_tool("sales_summary", {"orders": 12, "by_status": {"paid": 7}}, False)
    assert isinstance(out, str) and "12" in out


def test_rules_send_back_a_raw_json_draft():
    from app.agents.collab import review_draft

    verdict = review_draft(
        '{"orders": 13, "orders_value": 610267.0}',
        prompt="Give me a revenue summary",
        arabic=False,
        tool_results=[{"ok": True, "data": {"orders": 13, "orders_value": 610267.0}}],
        evidence_text="",
        from_model=True,
    )
    assert verdict["verdict"] == "revise" and "JSON" in verdict["reason"]
    ok = review_draft("Revenue is 610267.0 across 13 orders.", prompt="Give me a revenue summary", arabic=False,
                      tool_results=[{"ok": True, "data": {"orders": 13, "orders_value": 610267.0}}],
                      evidence_text="", from_model=True)  # fmt: skip
    assert ok["verdict"] == "approve"


def test_template_renders_revenue_by_period_as_text():
    from app.agents.pipeline import _render_tool

    data = {"start": "2026-11-01", "end": "2026-11-30", "orders": 2, "orders_value": 100.0,
            "invoiced": 100.0, "collected": 40.0, "by_day": [{"date": "2026-11-05", "orders": 2, "value": 100.0}]}  # fmt: skip
    out = _render_tool("revenue_by_period", data, False)
    assert out.startswith("Revenue 2026-11-01 to 2026-11-30") and not out.lstrip().startswith("{")
