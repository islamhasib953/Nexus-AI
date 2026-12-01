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
    if not (settings.langsmith_tracing and settings.langsmith_api_key):
        _state["langsmith"] = False
        return False
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    if settings.langsmith_hide_payloads:  # keep customer data out of a third-party cloud
        os.environ["LANGSMITH_HIDE_INPUTS"] = "true"
        os.environ["LANGSMITH_HIDE_OUTPUTS"] = "true"
    _state["langsmith"] = True
    return True


def configure_logfire(settings: Settings, app: Any = None) -> bool:
    """Send traces to Logfire when LOGFIRE_TOKEN is set. Returns whether it is on."""
    if not settings.logfire_token:
        _state["logfire"] = None
        return False
    try:
        import logfire

        logfire.configure(
            token=settings.logfire_token,
            service_name=settings.app_name,
            service_version=settings.app_version,
            environment=settings.logfire_environment,
            send_to_logfire=True,
            console=False,
        )
        if app is not None:
            logfire.instrument_fastapi(app, capture_headers=False)
        logfire.instrument_httpx()
        logging.getLogger().addHandler(logfire.LogfireLoggingHandler())
        _state["logfire"] = logfire
        return True
    except Exception:  # telemetry must never stop the API from starting
        log.exception("Logfire setup failed; continuing without it.")
        _state["logfire"] = None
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
