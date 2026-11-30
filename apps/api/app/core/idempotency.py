"""Idempotency-Key handling for writes, so a retried or double-clicked request runs once.

The client sends `Idempotency-Key: <8-160 chars>`. The first request runs normally; the
response is remembered for `idempotency_ttl_seconds` and repeated verbatim (with
`Idempotent-Replay: true`) for the same caller, method, path and key. A second request that
arrives while the first is still running answers 409 `idempotency_in_progress` instead of
running the action twice.

Only successful (2xx) JSON responses are remembered. A failed request is never replayed, so
a client that fixes its payload and retries with the same key is not stuck with the old
error. Anonymous requests and responses that are not JSON (files, event streams) pass
through untouched.
"""

import hashlib
import re
import threading
import time
from dataclasses import dataclass, field

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.http_limits import (
    WRITE_METHODS,
    error_body,
    header_map,
    message_for,
    send_json,
)

log = structlog.get_logger("nexus_ai.http")

KEY_HEADER = "idempotency-key"
KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,160}$")
REPLAY_HEADER = "idempotent-replay"
MAX_STORED_BYTES = 512 * 1024
MAX_ENTRIES = 2000


@dataclass
class Stored:
    status: int
    headers: list[tuple[bytes, bytes]]
    body: bytes
    created: float = field(default_factory=time.monotonic)


@dataclass
class Pending:
    created: float = field(default_factory=time.monotonic)


class IdempotencyStore:
    """In-process memory of completed responses, keyed by caller + route + key."""

    def __init__(self, ttl_seconds: float = 900.0) -> None:
        self.ttl = ttl_seconds
        self._done: dict[str, Stored] = {}
        self._pending: dict[str, Pending] = {}
        self._lock = threading.Lock()

    def begin(self, key: str, now: float | None = None) -> tuple[str, Stored | None]:
        """('new' | 'in_progress' | 'done', stored response)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._expire(now)
            stored = self._done.get(key)
            if stored is not None:
                return "done", stored
            if key in self._pending:
                return "in_progress", None
            self._pending[key] = Pending(now)
            return "new", None

    def finish(self, key: str, stored: Stored | None) -> None:
        with self._lock:
            self._pending.pop(key, None)
            if stored is not None:
                self._done[key] = stored
                if len(self._done) > MAX_ENTRIES:
                    oldest = sorted(self._done.items(), key=lambda item: item[1].created)
                    for stale_key, _ in oldest[: len(self._done) - MAX_ENTRIES]:
                        self._done.pop(stale_key, None)

    def _expire(self, now: float) -> None:
        stale = [k for k, v in self._done.items() if now - v.created > self.ttl]
        for key in stale:
            self._done.pop(key, None)
        stale = [k for k, v in self._pending.items() if now - v.created > self.ttl]
        for key in stale:
            self._pending.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._done.clear()
            self._pending.clear()


def caller_scope(scope: Scope, headers: dict[str, str], method: str, key: str) -> str | None:
    """The storage key: caller identity, route and the client's key. None when anonymous."""
    authorization = headers.get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        return None
    raw = authorization[7:].strip().encode()
    if not raw:
        return None
    caller = hashlib.sha256(raw).hexdigest()[:32]
    return f"{caller}|{method}|{scope.get('path', '')}|{key}"


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _store(self, scope: Scope, settings) -> IdempotencyStore:
        state = scope["app"].state
        store = getattr(state, "idempotency_store", None)
        if store is None:
            store = IdempotencyStore(float(getattr(settings, "idempotency_ttl_seconds", 900)))
            state.idempotency_store = store
        return store

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = scope["app"].state.settings
        method = scope.get("method", "GET").upper()
        if not getattr(settings, "idempotency_enabled", True) or method not in WRITE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = header_map(scope)
        key = headers.get(KEY_HEADER, "").strip()
        if not key:
            await self.app(scope, receive, send)
            return
        if not KEY_PATTERN.match(key):
            await send_json(
                send,
                400,
                error_body(
                    "invalid_idempotency_key",
                    message_for("invalid_idempotency_key", headers),
                ),
            )
            return
        storage_key = caller_scope(scope, headers, method, key)
        if storage_key is None:  # anonymous writes (login, register) are not replayable
            await self.app(scope, receive, send)
            return
        store = self._store(scope, settings)
        outcome, stored = store.begin(storage_key)
        if outcome == "in_progress":
            log.info("idempotency_in_progress", path=scope.get("path", ""))
            await send_json(
                send,
                409,
                error_body(
                    "idempotency_in_progress",
                    message_for("idempotency_in_progress", headers),
                    retryable=True,
                ),
            )
            return
        if outcome == "done" and stored is not None:
            log.info("idempotency_replay", path=scope.get("path", ""))
            response_headers = [(k, v) for k, v in stored.headers if k.lower() != b"content-length"]
            response_headers.append((b"content-length", str(len(stored.body)).encode()))
            response_headers.append((REPLAY_HEADER.encode(), b"true"))
            start = {
                "type": "http.response.start",
                "status": stored.status,
                "headers": response_headers,
            }
            await send(start)
            await send({"type": "http.response.body", "body": stored.body})
            return

        status = 0
        response_headers: list[tuple[bytes, bytes]] = []
        chunks: list[bytes] = []
        captured = 0

        async def capture(message: Message) -> None:
            nonlocal status, response_headers, captured
            if message["type"] == "http.response.start":
                status = int(message["status"])
                response_headers = list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                body = message.get("body", b"")
                if captured <= MAX_STORED_BYTES:
                    chunks.append(body)
                    captured += len(body)
            await send(message)

        await self.app(scope, receive, capture)

        content_type = ""
        for name, value in response_headers:
            if name.lower() == b"content-type":
                content_type = value.decode("latin-1").lower()
        replayable = (
            200 <= status < 300
            and status != 204
            and captured > 0
            and "application/json" in content_type
            and captured <= MAX_STORED_BYTES
        )
        store.finish(
            storage_key,
            Stored(status, response_headers, b"".join(chunks)) if replayable else None,
        )
