import os

import pytest

# Set default test environment so unit and regression tests run deterministically
# with mock provider and local isolation, independent of personal .env.local credentials.
os.environ["MODEL_PROVIDER"] = "mock"
os.environ["MODEL_NAME"] = "mock-chat"
os.environ["LLM_PRIMARY_MODEL_ID"] = "mock-chat"
os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("EMBEDDING_MODEL_ID", "hash-embedding-v1")
os.environ.setdefault("CHAT_ENGINE", "legacy")


@pytest.fixture()
def policy_off(monkeypatch):
    """Legacy tool/route tests check tool logic, not approvals: run every action as auto.

    The approval policy itself is covered by tests/policy and tests/scenarios/test_approval_policy.
    """
    from app.policy import engine

    def auto(db, org, role, check):
        return engine.Decision(
            "auto",
            check.action,
            "low",
            None,
            None,
            check.amount,
            check.currency,
            [],
            False,
            check.summary,
            "policy_off fixture",
        )

    monkeypatch.setattr(engine, "decide", auto)
