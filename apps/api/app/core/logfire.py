"""Logfire/OpenTelemetry setup with safe local defaults."""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import Settings

logger = logging.getLogger("nexus_ai.observability")
_configured = False
_httpx_instrumented = False
_fastapi_instrumented: set[int] = set()
_sqlalchemy_instrumented: set[int] = set()


def configure_logfire(settings: Settings) -> None:
    """Configure Logfire and instrument supported application boundaries."""
    global _configured, _httpx_instrumented

    if not settings.logfire_enabled:
        return

    try:
        import logfire
        from logfire import SamplingOptions

        if not _configured:
            logfire.configure(
                send_to_logfire=settings.logfire_send_to_logfire,
                token=settings.logfire_token or None,
                service_name=settings.logfire_service_name,
                service_version=settings.app_version,
                environment=settings.app_env,
                console=False,
                sampling=SamplingOptions(head=settings.logfire_sample_rate),
            )
            _configured = True
        if not _httpx_instrumented:
            logfire.instrument_httpx(
                capture_all=False,
                capture_headers=False,
                capture_request_body=False,
                capture_response_body=False,
            )
            _httpx_instrumented = True
        logger.info(
            "logfire_configured",
            extra={"provider": "logfire", "operation": "configure"},
        )
    except Exception:
        # Observability must not prevent the API from starting.
        logger.exception("logfire_configuration_failed")


def instrument_app(application: Any) -> None:
    """Attach request and SQL spans after the app dependencies are initialized."""
    if not application.state.settings.logfire_enabled:
        return

    try:
        import logfire

        app_id = id(application)
        if app_id not in _fastapi_instrumented:
            logfire.instrument_fastapi(
                application,
                capture_headers=False,
                record_send_receive=False,
                extra_spans=False,
                excluded_urls=r".*/api/v1/health/(live|ready)$",
            )
            _fastapi_instrumented.add(app_id)

        engine = application.state.database.engine
        engine_id = id(engine)
        if engine_id not in _sqlalchemy_instrumented:
            logfire.instrument_sqlalchemy(engine)
            _sqlalchemy_instrumented.add(engine_id)
    except Exception:
        logger.exception("logfire_instrumentation_failed")
