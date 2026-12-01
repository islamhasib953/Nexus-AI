import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.agents.orchestrator import Orchestrator
from app.agents.pipeline import ChatPipeline
from app.api.routes.a2a import router as a2a_router
from app.api.routes.a2a import rpc_router as a2a_rpc_router
from app.api.routes.accounts import router as accounts_router
from app.api.routes.admin_policy import router as admin_policy_router
from app.api.routes.admin_settings import router as admin_settings_router
from app.api.routes.approvals import router as approvals_router
from app.api.routes.contract import router as contract_router
from app.api.routes.health import router as health_router
from app.api.routes.knowledge import admin_router as knowledge_admin_router
from app.api.routes.knowledge import router as knowledge_router
from app.api.routes.memory import router as memory_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.operations import router as operations_router
from app.api.routes.tools import router as tools_router
from app.api.routes.trace import router as trace_router
from app.api.routes.workspace import router as workspace_router
from app.api.schemas import ErrorDetail, ErrorEnvelope
from app.core.auth import OIDCAuthenticator
from app.core.config import Settings, get_settings
from app.core.http_limits import BodySizeMiddleware, RateLimitMiddleware
from app.core.idempotency import IdempotencyMiddleware
from app.core.logging import configure_logging
from app.core.middleware import (
    CorrelationIdMiddleware,
    attach_request_state,
    request_id_from_request,
)
from app.core.observability import configure_observability
from app.features.router import router as features_router
from app.llm.router import ModelRouter
from app.persistence.database import Database
from app.policy.rest_actions import ApprovalRequired
from app.rag.embeddings import FastEmbedModel, HashEmbeddingModel, OpenAICompatibleEmbeddingModel
from app.rag.service import DocumentService
from app.rag.vector_store import QdrantVectorStore
from app.routing.smart_router import SmartRequestRouter
from app.tools.defaults import build_tool_registry
from app.tools.service import ToolExecutionService

MAX_DETAIL_CHARS = 4000


def _jsonable(value: object, depth: int = 0) -> object:
    """Validation errors can carry bytes and exception objects; the envelope must stay JSON."""
    if depth > 6:
        return "..."
    if isinstance(value, str):
        return value[:MAX_DETAIL_CHARS]
    if isinstance(value, bytes):
        return value[:MAX_DETAIL_CHARS].decode("utf-8", "replace")
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, dict):
        return {str(key): _jsonable(item, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item, depth + 1) for item in value]
    return str(value)[:MAX_DETAIL_CHARS]


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[object] | None = None,
    retryable: bool = False,
) -> JSONResponse:
    envelope = ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=request_id_from_request(request),
            retryable=retryable,
            details=[_jsonable(item) for item in (details or [])],
        )
    )
    return JSONResponse(status_code=status_code, content=envelope.model_dump())


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    settings = application.state.settings
    configure_logging(settings.log_level)
    application.state.database.create_schema()
    recovered = application.state.database.recover_interrupted_runs()
    if recovered:
        logging.getLogger("nexus_ai").warning("runs_recovered", extra={"count": recovered})
    logging.getLogger("nexus_ai").info("application_started")
    from app.tools.mcp_client import get_mcp_client

    logging.getLogger("nexus_ai").info("MCP tools: %s mode", get_mcp_client().mode)
    try:
        yield
    finally:
        application.state.database.engine.dispose()
        logging.getLogger("nexus_ai").info("application_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    application = FastAPI(title="Nexus-AI API", version=settings.app_version, lifespan=lifespan)
    application.state.settings = settings
    application.state.telemetry = configure_observability(settings, application)
    if settings.identity_provider == "oidc":
        application.state.authenticator = OIDCAuthenticator(
            settings.identity_issuer_url,
            settings.identity_audience,
            settings.identity_jwks_url,
            tuple(settings.identity_algorithms.split(",")),
        )
    application.state.database = Database(settings.database_url)
    application.state.model_router = ModelRouter(settings)
    application.state.smart_router = SmartRequestRouter(settings, application.state.model_router)
    if settings.embedding_provider == "hash":
        embedder = HashEmbeddingModel(settings.embedding_dimensions)
    elif settings.embedding_provider == "fastembed":
        embedder = FastEmbedModel(settings.embedding_model_id)
    else:
        embedder = OpenAICompatibleEmbeddingModel(
            settings.embedding_base_url,
            settings.embedding_model_id,
            settings.embedding_dimensions,
            settings.embedding_api_key,
        )
    application.state.documents = DocumentService(
        QdrantVectorStore.from_settings(settings), embedder, backend=settings.rag_backend
    )
    application.state.orchestrator = Orchestrator(
        settings, application.state.smart_router, application.state.documents
    )
    application.state.pipeline = ChatPipeline(
        application.state.model_router, application.state.documents
    )
    application.state.tools = ToolExecutionService(build_tool_registry())
    application.add_middleware(BodySizeMiddleware)
    application.add_middleware(IdempotencyMiddleware)
    application.add_middleware(RateLimitMiddleware)
    application.add_middleware(CorrelationIdMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[str(settings.web_origin).rstrip("/")],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Last-Event-ID", "X-Request-ID"],
    )
    application.middleware("http")(attach_request_state)
    application.include_router(health_router)
    application.include_router(a2a_router)
    application.include_router(a2a_rpc_router)
    application.include_router(contract_router)
    application.include_router(workspace_router)
    application.include_router(trace_router)
    application.include_router(accounts_router)
    application.include_router(knowledge_router)
    application.include_router(memory_router)
    application.include_router(knowledge_admin_router)
    application.include_router(tools_router)
    application.include_router(approvals_router)
    application.include_router(admin_policy_router)
    application.include_router(admin_settings_router)
    application.include_router(notifications_router)
    application.include_router(operations_router)
    application.include_router(features_router)

    @application.exception_handler(ApprovalRequired)
    async def approval_required_handler(request: Request, exc: ApprovalRequired) -> JSONResponse:
        return JSONResponse(status_code=202, content=exc.body)

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict):  # structured detail (approval status, old/new price)
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        code = "not_found" if exc.status_code == 404 else "http_error"
        return _error_response(request, exc.status_code, code, str(exc.detail))

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            request, 422, "validation_failed", "Request validation failed.", exc.errors()
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, _: Exception) -> JSONResponse:
        logging.getLogger("nexus_ai").exception("unhandled_exception")
        return _error_response(
            request, 500, "internal_error", "An unexpected error occurred.", retryable=True
        )

    return application


app = create_app()
