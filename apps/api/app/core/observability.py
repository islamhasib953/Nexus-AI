"""Telemetry: Logfire (traces and logs) and LangSmith (LangGraph/LangChain runs).

Both are optional free-tier services. With no key set, every helper here is a no-op, so local runs
and tests never make a network call. Keys come from the environment only (never from code).
"""

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from typing import Any

from app.core.config import Settings

log = logging.getLogger(__name__)
_state: dict[str, Any] = {"logfire": None, "langsmith": False}


def logfire_enabled() -> bool:
    return _state["logfire"] is not None


def langsmith_enabled() -> bool:
    return bool(_state["langsmith"])


def configure_langsmith(settings: Settings) -> bool:
    """LangChain and LangGraph read these variables; setting them turns tracing on."""
    if not settings.langsmith_tracing:
        log.info("LangSmith: OFF (LANGSMITH_TRACING=false)")
        _state["langsmith"] = False
        return False
    if not settings.langsmith_api_key:
        os.environ["LANGSMITH_TRACING"] = "false"  # no key: do not spam failed uploads
        log.warning("LangSmith: tracing is on but LANGSMITH_API_KEY is empty, nothing is sent.")
        _state["langsmith"] = False
        return False
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    if settings.langsmith_hide_payloads:  # keep customer data out of a third-party cloud
        os.environ["LANGSMITH_HIDE_INPUTS"] = "true"
        os.environ["LANGSMITH_HIDE_OUTPUTS"] = "true"
    log.info("LangSmith: ON, project %s", settings.langsmith_project)
    _state["langsmith"] = True
    return True


def configure_logfire(settings: Settings, app: Any = None) -> bool:
    """Logfire is always wired in. It sends data only when LOGFIRE_TOKEN is set."""
    try:
        import logfire

        logfire.configure(
            token=settings.logfire_token or None,
            service_name=settings.app_name,
            service_version=settings.app_version,
            environment=settings.logfire_environment,
            send_to_logfire="if-token-present",
            console=False,
        )
        if app is not None:
            logfire.instrument_fastapi(app, capture_headers=False)
        logfire.instrument_httpx()
        _state["logfire"] = logfire
    except Exception:  # telemetry must never stop the API from starting
        log.exception("Logfire setup failed; continuing without it.")
        _state["logfire"] = None
        return False
    if settings.logfire_token:
        log.info("Logfire: ON, sending to Logfire (%s)", settings.logfire_environment)
        return True
    log.warning("Logfire: instrumented, but LOGFIRE_TOKEN is empty so nothing is sent.")
    return False


def configure_observability(settings: Settings, app: Any = None) -> dict[str, bool]:
    return {
        "logfire": configure_logfire(settings, app),
        "langsmith": configure_langsmith(settings),
    }


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Any]:
    """A Logfire span when enabled, otherwise nothing. Never pass secrets or customer data."""
    lf = _state["logfire"]
    if lf is None:
        with nullcontext() as ctx:
            yield ctx
        return
    with lf.span(name, **attributes) as active:
        yield active
