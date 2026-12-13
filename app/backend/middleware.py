"""Pure ASGI W3C traceparent propagation and opt-in token-bucket rate limiter."""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import threading
import time
from typing import Any

_TRACEPARENT_RE = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")
_ZERO_TRACE_ID = "0" * 32
_ZERO_SPAN_ID = "0" * 16
_MAX_BUCKET_KEYS = 10_000


def parse_or_mint_traceparent(raw_header: str | None) -> tuple[str, str, bool]:
    """Validate an incoming W3C traceparent or mint a fresh ``00-<32hex>-<16hex>-01``.

    Returns ``(trace_id, traceparent, propagated)``.
    """
    if raw_header:
        candidate = raw_header.strip().lower()
        match = _TRACEPARENT_RE.fullmatch(candidate)
        if match:
            trace_id, span_id, _flags = match.groups()
            if trace_id != _ZERO_TRACE_ID and span_id != _ZERO_SPAN_ID:
                return trace_id, candidate, True
    trace_id = secrets.token_hex(16)
    span_id = secrets.token_hex(8)
    return trace_id, f"00-{trace_id}-{span_id}-01", False


def _read_env_float(name: str, default: float = 0.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not math.isfinite(value) or value < 0.0:
        return default
    return value


class _MiddlewareMetrics:
    """Thread-safe lightweight counters for HTTP requests, errors, and trace propagation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests_total = 0
        self.errors_total = 0
        self.client_errors_total = 0
        self.rate_limited_total = 0
        self.traceparent_propagated_total = 0
        self.traceparent_generated_total = 0

    def record_request(self, *, status_code: int, propagated: bool, rate_limited: bool = False) -> None:
        with self._lock:
            self.requests_total += 1
            if propagated:
                self.traceparent_propagated_total += 1
            else:
                self.traceparent_generated_total += 1
            if rate_limited:
                self.rate_limited_total += 1
            if status_code >= 500:
                self.errors_total += 1
            elif 400 <= status_code < 500:
                self.client_errors_total += 1

    def snapshot(self) -> dict[str, int | float]:
        with self._lock:
            return {
                "requests_total": self.requests_total,
                "errors_total": self.errors_total,
                "client_errors_total": self.client_errors_total,
                "rate_limited_total": self.rate_limited_total,
                "traceparent_propagated_total": self.traceparent_propagated_total,
                "traceparent_generated_total": self.traceparent_generated_total,
                "rate_limit_rps": _read_env_float("AETHERSTACK_RATE_LIMIT_RPS", 0.0),
            }

    def reset(self) -> None:
        with self._lock:
            self.requests_total = 0
            self.errors_total = 0
            self.client_errors_total = 0
            self.rate_limited_total = 0
            self.traceparent_propagated_total = 0
            self.traceparent_generated_total = 0


class _TokenBucketLimiter:
    """Thread-safe per-key token-bucket rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str, *, rps: float, burst: float, now: float | None = None) -> tuple[bool, int]:
        """Consume 1 token if available. Returns ``(allowed, retry_after_seconds)``."""
        current = time.monotonic() if now is None else now
        capacity = max(1.0, burst)
        with self._lock:
            if key not in self._buckets and len(self._buckets) >= _MAX_BUCKET_KEYS:
                oldest_key = next(iter(self._buckets))
                del self._buckets[oldest_key]
            tokens, last_ts = self._buckets.get(key, (capacity, current))
            elapsed = max(0.0, current - last_ts)
            tokens = min(capacity, tokens + elapsed * rps)
            if tokens >= 1.0:
                self._buckets[key] = (tokens - 1.0, current)
                return True, 0
            deficit = 1.0 - tokens
            retry_after = max(1, math.ceil(deficit / rps))
            self._buckets[key] = (tokens, current)
            return False, retry_after

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_METRICS = _MiddlewareMetrics()
_LIMITER = _TokenBucketLimiter()


def get_middleware_metrics() -> dict[str, int | float]:
    """Return a JSON-serializable snapshot of middleware request and error counters."""
    return _METRICS.snapshot()


def reset_middleware_metrics() -> None:
    """Reset middleware counters (intended for deterministic tests)."""
    _METRICS.reset()


def reset_rate_limiter() -> None:
    """Clear all token-bucket state (intended for deterministic tests)."""
    _LIMITER.reset()


class TraceAndRateLimitMiddleware:
    """Pure ASGI middleware for W3C traceparent propagation and opt-in rate limiting.

    - Parses incoming W3C ``traceparent`` or mints a fresh one.
    - Populates ``request.state.trace_id`` and ``request.state.traceparent``.
    - Echoes ``X-AetherStack-Trace-Id`` and ``traceparent`` on every HTTP response.
    - Enforces a thread-safe per-tenant/IP token-bucket rate limit only when
      ``AETHERSTACK_RATE_LIMIT_RPS`` (or ``rate_limit_rps``) is strictly ``> 0``.
    """

    def __init__(
        self,
        app: Any,
        *,
        rate_limit_rps: float | None = None,
        burst: float | None = None,
        limiter: _TokenBucketLimiter | None = None,
    ) -> None:
        self.app = app
        self._configured_rps = rate_limit_rps
        self._configured_burst = burst
        self._limiter = limiter if limiter is not None else _LIMITER

    def _effective_rate_limit(self) -> tuple[float, float]:
        rps = (
            self._configured_rps
            if self._configured_rps is not None
            else _read_env_float("AETHERSTACK_RATE_LIMIT_RPS", 0.0)
        )
        if rps <= 0.0:
            return 0.0, 0.0
        if self._configured_burst is not None and self._configured_burst > 0.0:
            burst = self._configured_burst
        else:
            env_burst = _read_env_float("AETHERSTACK_RATE_LIMIT_BURST", 0.0)
            burst = env_burst if env_burst > 0.0 else max(1.0, rps)
        return rps, burst

    @staticmethod
    def _client_key(scope: dict[str, Any]) -> str:
        state = scope.get("state")
        if isinstance(state, dict):
            identity = state.get("identity")
            tenant_id = getattr(identity, "tenant_id", None)
            if isinstance(tenant_id, str) and tenant_id:
                return f"tenant:{tenant_id}"
        client = scope.get("client")
        if isinstance(client, (tuple, list)) and client:
            return f"ip:{client[0]}"
        return "ip:unknown"

    @staticmethod
    def _extract_header(scope: dict[str, Any], name: bytes) -> str | None:
        for key, value in scope.get("headers", ()):
            if key.lower() == name:
                try:
                    return value.decode("latin-1")
                except UnicodeDecodeError:
                    return None
        return None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        incoming_tp = self._extract_header(scope, b"traceparent")
        trace_id, traceparent, propagated = parse_or_mint_traceparent(incoming_tp)

        state = scope.setdefault("state", {})
        state["trace_id"] = trace_id
        state["traceparent"] = traceparent

        trace_headers = [
            (b"x-aetherstack-trace-id", trace_id.encode("ascii")),
            (b"traceparent", traceparent.encode("ascii")),
        ]

        rps, burst = self._effective_rate_limit()
        if rps > 0.0 and scope.get("method") != "OPTIONS":
            allowed, retry_after = self._limiter.allow(
                self._client_key(scope),
                rps=rps,
                burst=burst,
            )
            if not allowed:
                _METRICS.record_request(status_code=429, propagated=propagated, rate_limited=True)
                body = json.dumps(
                    {"detail": "Rate limit exceeded", "trace_id": trace_id},
                    separators=(",", ":"),
                ).encode("utf-8")
                await send(
                    {
                        "type": "http.response.start",
                        "status": 429,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode("ascii")),
                            (b"retry-after", str(retry_after).encode("ascii")),
                            (b"cache-control", b"no-store"),
                            *trace_headers,
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body, "more_body": False})
                return

        status_code = 500

        async def send_with_trace(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 200))
                existing_headers = [
                    (k, v)
                    for k, v in message.get("headers", ())
                    if k.lower() not in {b"x-aetherstack-trace-id", b"traceparent"}
                ]
                message = {
                    **message,
                    "headers": existing_headers + trace_headers,
                }
            await send(message)

        try:
            await self.app(scope, receive, send_with_trace)
        except Exception:
            _METRICS.record_request(status_code=500, propagated=propagated)
            raise
        else:
            _METRICS.record_request(status_code=status_code, propagated=propagated)
