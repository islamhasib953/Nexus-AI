from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROVIDER_DEFAULTS: dict[str, tuple[str, str]] = {
    "groq": ("groq-gpt-oss-120b", "groq-qwen3.8-27b,groq-gpt-oss-20b"),
}


class Settings(BaseSettings):
    app_env: str = "development"
    app_name: str = "nexus-ai-api"
    app_version: str = "0.1.0"
    identity_provider: str = "development"
    identity_issuer_url: str = ""
    identity_audience: str = ""
    identity_jwks_url: str = ""
    identity_algorithms: str = "RS256"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    web_origin: AnyHttpUrl = "http://localhost:5173"
    model_provider: str = "mock"
    model_name: str = "mock-chat"
    llm_primary_model_id: str = "mock-chat"
    llm_fallback_model_ids: str = ""
    # Per-role model override, e.g. "analyst=groq-qwen3.8-27b,reviewer=groq-gpt-oss-20b"
    agent_role_models: str = ""
    llm_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_tenant_daily_budget_usd: float = Field(default=0.0, ge=0)
    llm_global_daily_budget_usd: float = Field(default=0.0, ge=0)
    llm_allow_paid_fallback: bool = False
    router_cache_ttl_seconds: int = Field(default=900, ge=0, le=86400)
    router_context_max_chars: int = Field(default=12000, ge=1000, le=100000)
    router_cache_enabled: bool = True
    chat_engine: str = "pipeline"  # "pipeline" (5-agent A2A) or "legacy" (single routed agent)
    agent_max_iterations: int = Field(default=3, ge=1, le=10)
    agent_max_tokens: int = Field(default=2048, ge=128, le=16000)
    agent_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    huggingface_api_key: str = ""
    huggingface_base_url: str = "https://router.huggingface.co/v1"
    ollama_base_url: str = "http://localhost:11434"
    qdrant_url: str = ""
    qdrant_collection: str = "nexus_chunks"
    qdrant_path: str = ""
    qdrant_api_key: str = ""
    qdrant_timeout_seconds: float = 60
    # "qdrant" (default) or "db" (embedding_json cosine; only when set explicitly)
    rag_backend: Literal["qdrant", "db"] = "qdrant"
    mcp_remote_url: str = ""
    # Our MCP server (app/mcp_server, streamable HTTP). Empty = the same server in-process,
    # still spoken to over the MCP protocol.
    mcp_server_url: str = ""
    mcp_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    # "auto": the MCP search tool when MCP_SERVER_URL is set (Wikipedia if it is unreachable);
    # "mcp": MCP only; "wikipedia": the built-in restricted search.
    web_search_provider: Literal["auto", "mcp", "wikipedia"] = "auto"
    # Telemetry is on by default. Logfire and LangSmith (free tiers) need a key to send anything;
    # without one the app logs that and keeps running.
    logfire_token: str = ""
    logfire_environment: str = "development"
    langsmith_tracing: bool = True
    langsmith_api_key: str = ""
    # True (default): traces keep structure and timing but inputs/outputs are hidden.
    langsmith_hide_payloads: bool = True
    langsmith_project: str = "nexus-ai"
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    tool_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)
    # HTTP abuse controls (app/core/http_limits.py, app/core/idempotency.py). Per process.
    http_rate_limit_enabled: bool = True
    rate_limit_per_minute: int = Field(default=600, ge=1, le=100000)
    rate_limit_auth_per_minute: int = Field(default=20, ge=1, le=10000)
    rate_limit_runs_per_minute: int = Field(default=60, ge=1, le=10000)
    rate_limit_uploads_per_minute: int = Field(default=30, ge=1, le=10000)
    rate_limit_approvals_per_minute: int = Field(default=60, ge=1, le=10000)
    max_request_bytes: int = Field(default=12_000_000, ge=1024, le=200_000_000)
    trust_proxy_headers: bool = False
    idempotency_enabled: bool = True
    idempotency_ttl_seconds: int = Field(default=900, ge=1, le=86400)
    rag_chunk_size: int = Field(default=900, ge=200, le=4000)
    rag_default_top_k: int = Field(default=5, ge=1, le=20)
    rag_min_score: float = Field(default=0.12, ge=-1, le=1)
    embedding_provider: str = "fastembed"
    embedding_model_id: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_dimensions: int = Field(default=128, ge=8, le=4096)
    observability_enabled: bool = True
    metrics_window_hours: int = Field(default=24, ge=1, le=720)
    ops_queue_warning_threshold: int = Field(default=10, ge=1, le=10000)
    ops_error_rate_critical_threshold: float = Field(default=0.05, ge=0, le=1)
    ops_tool_failure_critical_threshold: float = Field(default=0.05, ge=0, le=1)
    metrics_retention_days: int = Field(default=30, ge=1, le=3650)
    database_url: str = "sqlite:///./data/nexus.db"
    dev_auth_enabled: bool = True
    dev_auth_secret: str = "development-only-not-for-production"

    model_config = SettingsConfigDict(
        env_file=(
            ".env",
            ".env.local",
            "../../.env",
            "../../.env.local",
        ),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @model_validator(mode="after")
    def apply_provider_model_defaults(self) -> "Settings":
        """MODEL_PROVIDER=groq works without also hand-setting model ids (free models only)."""
        defaults = _PROVIDER_DEFAULTS.get(self.model_provider.lower())
        if defaults and self.llm_primary_model_id == "mock-chat":
            self.llm_primary_model_id = defaults[0]
            if not self.llm_fallback_model_ids:
                self.llm_fallback_model_ids = defaults[1]
        return self

    @model_validator(mode="after")
    def validate_production_boundaries(self) -> "Settings":
        supported_providers = {"mock", "groq", "huggingface", "ollama"}
        if self.model_provider.lower() not in supported_providers:
            raise ValueError(
                f"Unsupported model provider: '{self.model_provider}'. "
                f"Supported providers: {', '.join(sorted(supported_providers))}."
            )
        if self.model_provider.lower() == "groq" and not self.groq_api_key:
            raise ValueError("GROQ_API_KEY is required when MODEL_PROVIDER is set to 'groq'.")
        if self.model_provider.lower() == "huggingface" and not self.huggingface_api_key:
            raise ValueError(
                "HUGGINGFACE_API_KEY is required when MODEL_PROVIDER is set to 'huggingface'."
            )
        if self.app_env.lower() == "production":
            if self.dev_auth_enabled:
                raise ValueError("Development authentication must be disabled in production.")
            if self.identity_provider == "development":
                raise ValueError("A production identity provider must be configured.")
            if self.identity_provider == "local":
                if self.dev_auth_secret == "development-only-not-for-production":
                    raise ValueError("Set a strong DEV_AUTH_SECRET (token signing key).")
            elif (
                not self.identity_issuer_url
                or not self.identity_audience
                or not self.identity_jwks_url
            ):
                raise ValueError("Production identity issuer, audience, and JWKS URL are required.")
            if self.embedding_provider == "hash":
                raise ValueError("Hash embeddings are not allowed in production.")
            if self.rag_backend == "qdrant" and not (self.qdrant_url or self.qdrant_path):
                raise ValueError("Set QDRANT_URL (or QDRANT_PATH) for retrieval in production.")
        if self.embedding_provider.lower() in {"gemini", "google", "openai", "cohere", "voyage"}:
            raise ValueError(
                f"EMBEDDING_PROVIDER={self.embedding_provider} is a paid or credit-based API and "
                "is not supported. Use EMBEDDING_PROVIDER=fastembed (free, local, no key)."
            )
        if self.embedding_provider not in {"hash", "fastembed"} and not self.embedding_base_url:
            raise ValueError("A base URL is required for the configured embedding provider.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
