import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_context: ContextVar[str] = ContextVar("request_id", default="-")
run_id_context: ContextVar[str] = ContextVar("run_id", default="-")
operation_context: ContextVar[str] = ContextVar("operation", default="-")


def bind_execution(*, run_id: str | None = None, operation: str | None = None) -> None:
    """Bind safe execution metadata to logs emitted in the current task."""
    if run_id is not None:
        run_id_context.set(run_id)
    if operation is not None:
        operation_context.set(operation)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_context.get(),
            "run_id": run_id_context.get(),
            "operation": getattr(record, "operation", operation_context.get()),
        }
        for field in ("status_code", "duration_ms", "agent_id", "tool_name", "provider"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
