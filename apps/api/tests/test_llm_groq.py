from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from app.core.config import Settings
from app.llm.models import CompletionRequest, CompletionResult, ProviderRateLimitError
from app.llm.providers import OpenAICompatibleProvider
from app.llm.registry import ModelRegistry
from app.llm.router import ModelRouter
from app.persistence.database import Database


def test_groq_provider_defaults_to_free_models_without_extra_env() -> None:
    settings = Settings(model_provider="groq", groq_api_key="k")
    assert settings.llm_primary_model_id == "groq-gpt-oss-120b"
    assert settings.llm_fallback_model_ids.split(",")[0] == "groq-qwen3.8-27b"
    assert settings.llm_allow_paid_fallback is False
    registry = ModelRegistry()
    for model_id in [settings.llm_primary_model_id, *settings.llm_fallback_model_ids.split(",")]:
        assert not registry.get(model_id).paid


def test_explicit_model_ids_are_not_overridden() -> None:
    settings = Settings(
        model_provider="groq",
        groq_api_key="k",
        llm_primary_model_id="groq-gpt-oss-20b",
        llm_fallback_model_ids="groq-allam-2-7b",
    )
    assert settings.llm_primary_model_id == "groq-gpt-oss-20b"
    assert settings.llm_fallback_model_ids == "groq-allam-2-7b"


def test_groq_requires_api_key() -> None:
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        Settings(model_provider="groq")


def test_mock_default_is_unchanged() -> None:
    assert Settings().llm_primary_model_id == "mock-chat"


def _http_error(status: int, headers: dict[str, str] | None = None) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return httpx.HTTPStatusError(
        "err", request=request, response=httpx.Response(status, headers=headers, request=request)
    )


def test_429_carries_retry_after_and_gpt_oss_uses_low_reasoning(monkeypatch) -> None:
    sent: dict[str, object] = {}

    def fake_post(url, headers, json, timeout):
        sent.update(json)
        resp = httpx.Response(
            429, headers={"retry-after": "7"}, request=httpx.Request("POST", url)
        )
        return resp

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = OpenAICompatibleProvider("groq", "https://x/v1", "k", ModelRegistry(), 5)
    with pytest.raises(ProviderRateLimitError) as caught:
        provider.complete("groq-gpt-oss-120b", CompletionRequest(prompt="hi"))
    assert caught.value.retry_after == 7.0
    assert sent["reasoning_effort"] == "low"
    assert sent["model"] == "openai/gpt-oss-120b"


class RateLimitedProvider:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def complete(self, model_id: str, request: CompletionRequest) -> CompletionResult:
        self.calls.append(model_id)
        if model_id == "groq-gpt-oss-120b":
            raise ProviderRateLimitError("429", retry_after=60)
        return CompletionResult("ok", 1, 1, model_id, "groq")


def _router(tmp_path: Path, provider) -> tuple[ModelRouter, Database]:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'g.db'}",
        model_provider="groq",
        groq_api_key="k",
    )
    database = Database(settings.database_url)
    database.create_schema()
    return ModelRouter(settings, providers={"groq": provider}), database


def test_429_falls_back_to_second_free_model_on_same_provider(tmp_path: Path) -> None:
    provider = RateLimitedProvider()
    router, database = _router(tmp_path, provider)
    with database.session_factory() as db:
        first = router.complete(db, "org", CompletionRequest(prompt="a"))
        second = router.complete(db, "org", CompletionRequest(prompt="b"))
    assert first.model_id == "groq-qwen3.8-27b"
    assert second.model_id == "groq-qwen3.8-27b"
    # Primary was rate limited once; it is cooled down and not hammered again.
    assert provider.calls.count("groq-gpt-oss-120b") == 1
    assert not router.health.model_available("groq-gpt-oss-120b")
    assert router.health.available("groq")


def test_rate_limit_cooldown_expires(tmp_path: Path) -> None:
    provider = RateLimitedProvider()
    router, database = _router(tmp_path, provider)
    with database.session_factory() as db:
        router.complete(db, "org", CompletionRequest(prompt="a"))
        router.health.model_cooldown_until["groq-gpt-oss-120b"] = datetime.now(UTC) - timedelta(
            seconds=1
        )
        router.complete(db, "org", CompletionRequest(prompt="b"))
    assert provider.calls.count("groq-gpt-oss-120b") == 2
