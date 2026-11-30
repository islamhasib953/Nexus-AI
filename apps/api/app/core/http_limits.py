"""HTTP-level abuse controls: rate limits, request body caps and bilingual error bodies.

Everything here runs as ASGI middleware in front of the routes, so a request that is
throttled never reaches authentication, the database or the model gateway. The policy
gate (approvals) is untouched: throttling decides whether a request may be attempted,
the gate decides whether an action may run.

The counters live in this process. With several workers each one keeps its own buckets,
so a deployment that needs a shared limit should put the same caps at the load balancer.
"""

import hashlib
import json
import math
import re
import threading
import time
import uuid
from dataclasses import dataclass, field

import structlog
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.logging import request_id_context

log = structlog.get_logger("nexus_ai.http")

# Paths that must keep answering even when a client is throttled: orchestrators probe them.
EXEMPT_PREFIXES = ("/api/v1/health",)

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class ScopeRule:
    """One throttling class: which requests it covers and which setting sets its cap."""

    name: str
    methods: frozenset[str]
    pattern: re.Pattern[str]
    setting: str


RULES: tuple[ScopeRule, ...] = (
    ScopeRule(
        "auth",
        frozenset({"POST"}),
        re.compile(r"^/api/v1/auth/(login|register|dev/session)$"),
        "rate_limit_auth_per_minute",
    ),
    ScopeRule(
        "chat_run",
        frozenset({"POST"}),
        re.compile(r"^/api/v1/conversations/[^/]+/runs$"),
        "rate_limit_runs_per_minute",
    ),
    ScopeRule(
        "upload",
        frozenset({"POST"}),
        re.compile(r"^/api/v1/(admin/)?knowledge/upload$"),
        "rate_limit_uploads_per_minute",
    ),
    ScopeRule(
        "approval_decision",
        frozenset({"POST"}),
        re.compile(r"^/api/v1/approvals/[^/]+/(approve|decline|confirm)$"),
        "rate_limit_approvals_per_minute",
    ),
)

DEFAULT_RULE = ScopeRule("default", frozenset(), re.compile(r".*"), "rate_limit_per_minute")


def rule_for(method: str, path: str) -> ScopeRule:
    method = method.upper()
    for rule in RULES:
        if method in rule.methods and rule.pattern.match(path):
            return rule
    return DEFAULT_RULE


def header_map(scope: Scope) -> dict[str, str]:
    return {
        key.decode("latin-1").lower(): value.decode("latin-1")
        for key, value in scope.get("headers", [])
    }


def prefers_arabic(headers: dict[str, str]) -> bool:
    accept = headers.get("accept-language", "")
    for part in accept.split(","):
        tag = part.split(";")[0].strip().lower()
        if not tag or tag == "*":
            continue
        return tag.startswith("ar")
    return False


MESSAGES: dict[str, dict[str, str]] = {
    "rate_limited": {
        "en": "Too many requests. Try again in {seconds} second(s).",
        "ar": "طلبات كثيرة جدًا. حاول مرة أخرى بعد {seconds} ثانية.",
    },
    "request_too_large": {
        "en": "The request body is larger than the {limit} byte limit.",
        "ar": "حجم الطلب أكبر من الحد المسموح ({limit} بايت).",
    },
    "invalid_idempotency_key": {
        "en": "Idempotency-Key must be 8 to 160 characters from A-Z a-z 0-9 . _ : -",
        "ar": "ترويسة Idempotency-Key يجب أن تكون من 8 إلى 160 حرفًا من A-Z a-z 0-9 . _ : -",
    },
    "idempotency_in_progress": {
        "en": "A request with this Idempotency-Key is still being processed.",
        "ar": "طلب بنفس Idempotency-Key قيد المعالجة حاليًا.",
    },
}


def message_for(code: str, headers: dict[str, str], **values) -> str:
    """English by default, Arabic when the client asks for it. Placeholders are numbers only."""
    languages = MESSAGES.get(code, {})
    text = languages.get("ar" if prefers_arabic(headers) else "en", code.replace("_", " "))
    return text.format(**values)


def error_body(
    code: str, message: str, *, retryable: bool = False, details: list | None = None
) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id_context.get() or str(uuid.uuid4()),
            "retryable": retryable,
            "details": details or [],
        }
    }


def encode_json(body: dict) -> bytes:
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


async def send_json(
    send: Send, status: int, body: dict, extra_headers: dict[str, str] | None = None
) -> None:
    payload = encode_json(body)
    headers = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(payload)).encode()),
    ]
    for name, value in (extra_headers or {}).items():
        headers.append((name.lower().encode("latin-1"), value.encode("latin-1")))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": payload})


# ---- token buckets ---------------------------------------------------------------------------


@dataclass
class Bucket:
    tokens: float
    updated: float = field(default_factory=time.monotonic)


class RateLimiter:
    """A token bucket per (rule, identity).

    `capacity` is the burst a client may send at once and also the per-minute ceiling;
    tokens refill at capacity/60 per second, so a throttled client recovers steadily.
    """

    def __init__(self, capacity: int, window_seconds: float = 60.0) -> None:
        self.capacity = float(capacity)
        self.rate = self.capacity / window_seconds
        self.window_seconds = window_seconds
        self._buckets: dict[tuple[str, str], Bucket] = {}
        self._lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def take(self, key: tuple[str, str], now: float | None = None) -> tuple[bool, float, float]:
        """(allowed, retry_after_seconds, remaining_tokens)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = Bucket(self.capacity, now)
                self._buckets[key] = bucket
            else:
                elapsed = max(0.0, now - bucket.updated)
                bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.rate)
                bucket.updated = now
            allowed = bucket.tokens >= 1.0
            if allowed:
                bucket.tokens -= 1.0
            retry_after = 0.0 if allowed else (1.0 - bucket.tokens) / self.rate
            self._sweep(now)
            return allowed, retry_after, bucket.tokens

    def _sweep(self, now: float) -> None:
        """Drop buckets that have been idle long enough to be full again."""
        if now - self._last_sweep < 60.0 or len(self._buckets) < 1024:
            return
        self._last_sweep = now
        idle = self.capacity / self.rate if self.rate else 60.0
        stale = [k for k, b in self._buckets.items() if now - b.updated > idle]
        for key in stale:
            del self._buckets[key]

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


def identity_for(scope: Scope, headers: dict[str, str], trust_proxy: bool) -> str:
    """A stable, non-reversible handle for the caller.

    An authenticated request is keyed by its bearer token (hashed, never stored raw), so two
    users behind one office IP do not share a bucket. Anonymous requests fall back to the
    client address. X-Forwarded-For is only read when the deployment says a proxy sets it.
    """
    authorization = headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        raw = authorization[7:].strip().encode()
        if raw:
            return "t:" + hashlib.sha256(raw).hexdigest()[:32]
    if trust_proxy:
        forwarded = headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return "ip:" + forwarded
    client = scope.get("client")
    return "ip:" + (client[0] if client else "unknown")


class RateLimitMiddleware:
    """Answers 429 with an error envelope before the request reaches a route."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _limiter(self, scope: Scope, rule: ScopeRule, settings) -> RateLimiter:
        state = scope["app"].state
        limiters = getattr(state, "rate_limiters", None)
        if limiters is None:
            limiters = {}
            state.rate_limiters = limiters
        capacity = int(getattr(settings, rule.setting, 0) or 0)
        key = (rule.name, capacity)
        limiter = limiters.get(key)
        if limiter is None:
            limiter = RateLimiter(capacity)
            limiters[key] = limiter
        return limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = scope["app"].state.settings
        if not getattr(settings, "http_rate_limit_enabled", True):
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path.startswith(EXEMPT_PREFIXES):
            await self.app(scope, receive, send)
            return
        headers = header_map(scope)
        rule = rule_for(scope.get("method", "GET"), path)
        limiter = self._limiter(scope, rule, settings)
        identity = identity_for(scope, headers, getattr(settings, "trust_proxy_headers", False))
        allowed, retry_after, remaining = limiter.take((rule.name, identity))
        if allowed:
            await self.app(scope, receive, send)
            return
        seconds = max(1, math.ceil(retry_after))
        log.warning(
            "http_rate_limited",
            scope=rule.name,
            path=path,
            identity=identity.split(":")[0],
            retry_after=seconds,
        )
        await send_json(
            send,
            429,
            error_body(
                "rate_limited",
                message_for("rate_limited", headers, seconds=seconds),
                retryable=True,
                details=[{"scope": rule.name, "limit": int(limiter.capacity)}],
            ),
            extra_headers={
                "retry-after": str(seconds),
                "x-ratelimit-limit": str(int(limiter.capacity)),
                "x-ratelimit-remaining": "0",
                "x-ratelimit-scope": rule.name,
            },
        )


class BodySizeMiddleware:
    """Refuses oversized bodies by Content-Length before they are read into memory."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method", "GET").upper() not in WRITE_METHODS:
            await self.app(scope, receive, send)
            return
        settings = scope["app"].state.settings
        limit = int(getattr(settings, "max_request_bytes", 0) or 0)
        if limit <= 0:
            await self.app(scope, receive, send)
            return
        headers = header_map(scope)
        raw = headers.get("content-length", "").strip()
        if raw.isdigit() and int(raw) > limit:
            log.warning("http_request_too_large", path=scope.get("path", ""), limit=limit)
            await send_json(
                send,
                413,
                error_body(
                    "request_too_large",
                    message_for("request_too_large", headers, limit=limit),
                    retryable=False,
                    details=[{"limit": limit}],
                ),
            )
            return
        await self.app(scope, receive, send)
