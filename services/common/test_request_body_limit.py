import asyncio
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.request_body_limit import RequestBodyLimitMiddleware


def run_request(*, headers, chunks, max_bytes=8):
    received = iter([
        {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
        for index, chunk in enumerate(chunks)
    ])
    responses = []
    app_called = False

    async def receive():
        return next(received, {"type": "http.disconnect"})

    async def send(message):
        responses.append(message)

    async def app(_scope, request_receive, request_send):
        nonlocal app_called
        app_called = True
        while True:
            message = await request_receive()
            if message["type"] != "http.request" or not message.get("more_body"):
                break
        await request_send({"type": "http.response.start", "status": 200, "headers": []})
        await request_send({"type": "http.response.body", "body": b"ok"})

    scope = {
        "type": "http", "method": "POST", "path": "/api/v1/decision-records",
        "headers": headers,
    }
    asyncio.run(RequestBodyLimitMiddleware(app, max_bytes=max_bytes)(scope, receive, send))
    return responses, app_called


def test_rejects_declared_oversized_body_before_calling_application():
    responses, app_called = run_request(
        headers=[(b"content-length", b"9")], chunks=[],
    )

    assert app_called is False
    assert responses[0]["status"] == 413
    assert b"8-byte limit" in responses[1]["body"]


def test_rejects_ambiguous_request_framing_before_calling_application():
    for headers in (
        [(b"content-length", b"4"), (b"content-length", b"8")],
        [(b"content-length", b"4"), (b"transfer-encoding", b"chunked")],
        [(b"transfer-encoding", b"chunked"), (b"transfer-encoding", b"identity")],
    ):
        responses, app_called = run_request(headers=headers, chunks=[])
        assert app_called is False
        assert responses[0]["status"] == 400
        assert b"Ambiguous request body framing" in responses[1]["body"]


def test_rejects_chunked_body_when_stream_crosses_limit():
    responses, app_called = run_request(
        headers=[(b"transfer-encoding", b"chunked")], chunks=[b"12345678", b"9"],
    )

    assert app_called is True
    assert responses[0]["status"] == 413
    assert b"8-byte limit" in responses[1]["body"]


def test_accepts_chunked_body_at_limit():
    responses, app_called = run_request(
        headers=[(b"transfer-encoding", b"chunked")], chunks=[b"1234", b"5678"],
    )

    assert app_called is True
    assert responses[0]["status"] == 200
