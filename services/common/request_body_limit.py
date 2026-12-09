"""ASGI request-body limit for API routes, including chunked requests."""
from __future__ import annotations

import json
from typing import Any


class _BodyLimitExceeded(Exception):
    pass


class RequestBodyLimitMiddleware:
    """Reject oversized API writes without buffering an unbounded body."""

    def __init__(self, app, *, max_bytes: int, api_prefix: str = "/api/v1/"):
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self.app = app
        self.max_bytes = max_bytes
        self.api_prefix = api_prefix

    async def __call__(self, scope: dict[str, Any], receive, send) -> None:
        if (
            scope.get("type") != "http"
            or not scope.get("path", "").startswith(self.api_prefix)
            or scope.get("method") not in {"POST", "PUT", "PATCH"}
        ):
            await self.app(scope, receive, send)
            return

        headers = [(key.lower(), value) for key, value in scope.get("headers", [])]
        content_lengths = [value for key, value in headers if key == b"content-length"]
        transfer_encodings = [value for key, value in headers if key == b"transfer-encoding"]
        if len(content_lengths) > 1 or len(transfer_encodings) > 1 or (content_lengths and transfer_encodings):
            await self._reject(send, 400, "Ambiguous request body framing")
            return
        content_length = content_lengths[0] if content_lengths else None
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                await self._reject(send, 400, "Invalid Content-Length")
                return
            if declared_length < 0:
                await self._reject(send, 400, "Invalid Content-Length")
                return
            if declared_length > self.max_bytes:
                await self._reject(send, 413, self._too_large_detail())
                return

        total = 0
        response_started = False

        async def limited_receive():
            nonlocal total
            message = await receive()
            if message.get("type") == "http.request":
                total += len(message.get("body", b""))
                if total > self.max_bytes:
                    raise _BodyLimitExceeded
            return message

        async def tracked_send(message):
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except _BodyLimitExceeded:
            if not response_started:
                await self._reject(send, 413, self._too_large_detail())

    def _too_large_detail(self) -> str:
        return f"Request body exceeds the {self.max_bytes}-byte limit"

    async def _reject(self, send, status: int, detail: str) -> None:
        body = json.dumps({"detail": detail}, separators=(",", ":")).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body, "more_body": False})
