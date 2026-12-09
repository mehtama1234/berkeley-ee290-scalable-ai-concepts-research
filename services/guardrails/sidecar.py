"""Plane 5 Continuous Security Sidecar HTTP Proxy.

Exposes:
  - GET  /healthz   : Liveness/readiness JSON probe
  - POST /v1/check  : Evaluates prompt / retrieved_context / tool_call through NeMoRailsEngine
  - GET  /metrics   : Prometheus text exposition exporting:
        * aetherstack_guardrails_checks_total
        * aetherstack_guardrails_blocks_total
        * aetherstack_garak_critical_hits
        * aetherstack_guardrails_blocks_by_layer_total{layer="..."}
        * aetherstack_guardrails_latency_us_avg

Runs with pure Python 3.12 stdlib `http.server.ThreadingHTTPServer` and also
exposes an optional FastAPI ASGI `app` when `fastapi` is installed.
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Full, Queue
import sys
import threading
import time
from typing import Any
from urllib.request import Request, urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from services.common.service_auth import (
    SERVICE_TOKEN_HEADER,
    require_unique_service_tokens,
    service_principal_for_token,
    service_token_from_env,
    service_token_matches,
)
from services.common.strict_json import decode_unique_json
from services.common.tenant_assertion import (
    TenantAssertionError,
    TenantAssertionVerifier,
    mint_tenant_assertion,
    tenant_namespace,
)
from services.guardrails.nemo_rails import NeMoRailsEngine, RailDecision

_DEFAULT_REPORT_PATH = Path(__file__).resolve().parent / "security_report.json"
_KNOWN_LAYERS = (
    "layer1_jailbreak",
    "layer2_encoding",
    "layer3_indirect_rag",
    "layer4_tool_sandbox",
)
MAX_FORWARDED_PROMPT_CHARS = 12_000
MAX_CHECK_BODY_BYTES = 32_768


def _guardrails_service_auth(team_mode: bool) -> tuple[str | None, dict[str, str] | None, str | None, str | None]:
    sidecar_token = service_token_from_env("AETHERSTACK_GUARDRAILS_TOKEN", required=team_mode)
    workbench_token = service_token_from_env(
        "AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", required=team_mode
    )
    orchestrator_token = service_token_from_env("AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN", required=team_mode)
    assertion_secret = os.getenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "") or None
    if team_mode:
        if not assertion_secret or len(assertion_secret) < 32 or any(ch.isspace() for ch in assertion_secret):
            raise ValueError("team mode requires AETHERSTACK_TENANT_ASSERTION_SECRET with at least 32 non-whitespace characters")
        require_unique_service_tokens({
            "AETHERSTACK_GUARDRAILS_TOKEN": sidecar_token,
            "AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN": workbench_token,
            "AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN": orchestrator_token,
        })
        return None, {"workbench": workbench_token}, orchestrator_token, assertion_secret
    return sidecar_token, None, orchestrator_token, assertion_secret


class SidecarMetrics:
    """Thread-safe Prometheus metric store for the guardrails sidecar."""

    def __init__(self, report_path: Path | None = _DEFAULT_REPORT_PATH) -> None:
        self._lock = threading.Lock()
        self.checks_total: int = 0
        self.blocks_total: int = 0
        self.blocks_by_layer: dict[str, int] = {layer: 0 for layer in _KNOWN_LAYERS}
        self.latency_us_sum: float = 0.0
        self.garak_critical_hits: int = self._load_garak_critical_hits(report_path)
        self.failure_forwarded_total = 0
        self.failure_forward_failed_total = 0
        self.failure_forward_dropped_total = 0

    @staticmethod
    def _load_garak_critical_hits(report_path: Path | None) -> int:
        if report_path is None or not report_path.exists():
            return 0
        try:
            data = json.loads(report_path.read_text(encoding="utf-8"))
            return int(data.get("ci_gate", {}).get("critical_bypasses", 0))
        except Exception:
            return 0

    def record(self, decision: RailDecision) -> None:
        with self._lock:
            self.checks_total += 1
            self.latency_us_sum += decision.latency_us
            if not decision.allowed:
                self.blocks_total += 1
                layer = decision.blocked_by or "unknown"
                self.blocks_by_layer[layer] = self.blocks_by_layer.get(layer, 0) + 1

    def set_garak_critical_hits(self, hits: int) -> None:
        with self._lock:
            self.garak_critical_hits = max(0, int(hits))

    def record_failure_forward(self, outcome: str) -> None:
        with self._lock:
            if outcome == "forwarded":
                self.failure_forwarded_total += 1
            elif outcome == "dropped":
                self.failure_forward_dropped_total += 1
            else:
                self.failure_forward_failed_total += 1

    def render_prometheus(self) -> str:
        with self._lock:
            checks = self.checks_total
            blocks = self.blocks_total
            avg_lat = round(self.latency_us_sum / checks, 2) if checks else 0.0
            garak_hits = self.garak_critical_hits
            layer_counts = dict(self.blocks_by_layer)
            forwarded = self.failure_forwarded_total
            forward_failed = self.failure_forward_failed_total
            forward_dropped = self.failure_forward_dropped_total

        lines = [
            "# HELP aetherstack_guardrails_checks_total Total number of runtime guardrail checks.",
            "# TYPE aetherstack_guardrails_checks_total counter",
            f"aetherstack_guardrails_checks_total {checks}",
            "# HELP aetherstack_guardrails_blocks_total Total number of requests blocked by guardrails.",
            "# TYPE aetherstack_guardrails_blocks_total counter",
            f"aetherstack_guardrails_blocks_total {blocks}",
            "# HELP aetherstack_garak_critical_hits Critical bypass count from the latest Garak-style probe suite.",
            "# TYPE aetherstack_garak_critical_hits gauge",
            f"aetherstack_garak_critical_hits {garak_hits}",
            "# HELP aetherstack_guardrails_blocks_by_layer_total Blocked requests partitioned by guardrail defense layer.",
            "# TYPE aetherstack_guardrails_blocks_by_layer_total counter",
        ]
        for layer, count in sorted(layer_counts.items()):
            lines.append(
                f'aetherstack_guardrails_blocks_by_layer_total{{layer="{layer}"}} {count}'
            )
        lines.extend(
            [
                "# HELP aetherstack_guardrails_latency_us_avg Mean guardrail evaluation latency in microseconds.",
                "# TYPE aetherstack_guardrails_latency_us_avg gauge",
                f"aetherstack_guardrails_latency_us_avg {avg_lat}",
            ]
        )
        lines.extend(
            [
                "# HELP aetherstack_guardrails_failure_traces_forwarded_total Blocked traces delivered to the flywheel service.",
                "# TYPE aetherstack_guardrails_failure_traces_forwarded_total counter",
                f"aetherstack_guardrails_failure_traces_forwarded_total {forwarded}",
                "# HELP aetherstack_guardrails_failure_traces_failed_total Blocked trace deliveries that failed after bounded retries.",
                "# TYPE aetherstack_guardrails_failure_traces_failed_total counter",
                f"aetherstack_guardrails_failure_traces_failed_total {forward_failed}",
                "# HELP aetherstack_guardrails_failure_traces_dropped_total Blocked traces dropped because the local send queue was full.",
                "# TYPE aetherstack_guardrails_failure_traces_dropped_total counter",
                f"aetherstack_guardrails_failure_traces_dropped_total {forward_dropped}",
            ]
        )
        return "\n".join(lines) + "\n"


class GuardrailsSidecarService:
    """Core request handler shared between stdlib HTTP server and optional FastAPI ASGI app."""

    def __init__(
        self,
        engine: NeMoRailsEngine | None = None,
        metrics: SidecarMetrics | None = None,
        failure_sink_url: str | None = None,
        service_token: str | None = None,
        service_tokens: dict[str, str] | None = None,
        orchestrator_token: str | None = None,
        tenant_assertion_secret: str | None = None,
        include_prompt_in_failure_traces: bool = True,
    ) -> None:
        self.engine = engine or NeMoRailsEngine()
        self.metrics = metrics or SidecarMetrics()
        self.failure_sink_url = failure_sink_url or os.getenv("AETHERSTACK_ORCHESTRATOR_FAILURES_URL", "")
        self.service_token = service_token
        self.service_tokens = dict(service_tokens) if service_tokens is not None else None
        self.orchestrator_token = orchestrator_token
        team_mode = os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower() == "oidc_api"
        self.team_mode = team_mode
        self.tenant_assertion_secret = tenant_assertion_secret
        if team_mode and (not tenant_assertion_secret or len(tenant_assertion_secret) < 32):
            raise ValueError("team mode requires a tenant assertion secret")
        self.tenant_assertion_verifier = (
            TenantAssertionVerifier(tenant_assertion_secret, "aetherstack-guardrails", consume_replay=True)
            if team_mode and tenant_assertion_secret else None
        )
        self.include_prompt_in_failure_traces = include_prompt_in_failure_traces and not team_mode
        self._failure_queue: Queue[dict[str, Any]] | None = None
        if self.failure_sink_url:
            self._failure_queue = Queue(maxsize=128)
            threading.Thread(
                target=self._forward_failure_traces,
                name="guardrails-failure-traces",
                daemon=True,
            ).start()

    def healthz(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "aetherstack-guardrails-sidecar",
            "layers": 4,
            "allowed_tools": sorted(self.engine.policy.allowed_tools),
        }

    def check(
        self,
        payload: dict[str, Any],
        *,
        tenant_id: str = "local",
        tenant_subject: str = "local",
        orchestrator_assertion: str | None = None,
    ) -> dict[str, Any]:
        prompt = str(payload.get("prompt", ""))
        retrieved_context = payload.get("retrieved_context")
        tool_call = payload.get("tool_call")
        decision = self.engine.evaluate(
            prompt=prompt,
            retrieved_context=retrieved_context,
            tool_call=tool_call,
        )
        self.metrics.record(decision)
        if not decision.allowed and self._failure_queue is not None:
            trace = {
                "source_plane": "plane-5-verified-harness-security-os",
                "category": f"guardrail_block:{decision.blocked_by or 'unknown'}",
            }
            if self.team_mode:
                trace["tenant_namespace"] = tenant_namespace(tenant_id)
            if self.include_prompt_in_failure_traces:
                trace["prompt"] = prompt[:MAX_FORWARDED_PROMPT_CHARS]
            try:
                self._failure_queue.put_nowait({
                    "trace": trace,
                    "tenant_assertion": orchestrator_assertion,
                    "tenant_subject": tenant_subject if self.team_mode else None,
                })
            except Full:
                self.metrics.record_failure_forward("dropped")
        return decision.to_dict()

    def check_with_assertion(self, payload: dict[str, Any], assertion: str | None) -> dict[str, Any]:
        if not self.team_mode:
            return self.check(payload)
        if self.tenant_assertion_verifier is None or self.tenant_assertion_secret is None:
            raise TenantAssertionError("tenant assertion verifier is unavailable")
        claims = self.tenant_assertion_verifier.verify(assertion or "")
        remaining_ttl = max(1, min(60, claims["exp"] - int(time.time())))
        downstream = mint_tenant_assertion(
            self.tenant_assertion_secret,
            subject=claims["sub"],
            tenant_id=claims["tenant_id"],
            audience="aetherstack-orchestrator",
            ttl_seconds=remaining_ttl,
        )
        return self.check(
            payload,
            tenant_id=claims["tenant_id"],
            tenant_subject=claims["sub"],
            orchestrator_assertion=downstream,
        )

    def _forward_failure_traces(self) -> None:
        assert self._failure_queue is not None
        while True:
            item = self._failure_queue.get()
            body = json.dumps(item["trace"], ensure_ascii=False).encode("utf-8")
            headers = {
                "Content-Type": "application/json",
                **({SERVICE_TOKEN_HEADER: self.orchestrator_token} if self.orchestrator_token else {}),
                **({"X-AetherStack-Tenant-Assertion": item["tenant_assertion"]}
                   if item.get("tenant_assertion") else {}),
            }
            request = Request(
                self.failure_sink_url,
                data=body,
                headers=headers,
                method="POST",
            )
            delivered = False
            for attempt in range(3):
                try:
                    with urlopen(request, timeout=1.0) as response:
                        if response.status in (200, 201):
                            delivered = True
                            break
                except Exception:
                    if attempt < 2:
                        time.sleep(0.1 * (attempt + 1))
            self.metrics.record_failure_forward("forwarded" if delivered else "failed")
            self._failure_queue.task_done()

    def prometheus_metrics(self) -> str:
        return self.metrics.render_prometheus()


def create_stdlib_server(
    host: str = "127.0.0.1",
    port: int = 8400,
    service: GuardrailsSidecarService | None = None,
) -> ThreadingHTTPServer:
    """Create a stdlib ThreadingHTTPServer bound to (host, port)."""
    svc = service or GuardrailsSidecarService()

    class _Handler(BaseHTTPRequestHandler):
        def _send_bytes(
            self, status: int, body: bytes, content_type: str
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/healthz":
                body = json.dumps(svc.healthz()).encode("utf-8")
                self._send_bytes(200, body, "application/json")
            elif self.path == "/metrics":
                body = svc.prometheus_metrics().encode("utf-8")
                self._send_bytes(
                    200, body, "text/plain; version=0.0.4; charset=utf-8"
                )
            else:
                body = json.dumps({"error": "not_found", "path": self.path}).encode("utf-8")
                self._send_bytes(404, body, "application/json")

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/v1/check":
                body = json.dumps({"error": "not_found", "path": self.path}).encode("utf-8")
                self._send_bytes(404, body, "application/json")
                return
            if svc.service_tokens is not None:
                caller = service_principal_for_token(svc.service_tokens, self.headers.get(SERVICE_TOKEN_HEADER))
                if caller is None:
                    self._send_bytes(401, b'{"error":"service_auth_required"}', "application/json")
                    return
                if caller != "workbench":
                    self._send_bytes(403, b'{"error":"service_scope_forbidden"}', "application/json")
                    return
            elif not service_token_matches(svc.service_token, self.headers.get(SERVICE_TOKEN_HEADER)):
                self._send_bytes(401, b'{"error":"service_auth_required"}', "application/json")
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_bytes(400, b'{"error":"invalid_content_length"}', "application/json")
                return
            if length < 1 or length > MAX_CHECK_BODY_BYTES:
                self._send_bytes(413, b'{"error":"body_too_large_or_empty"}', "application/json")
                return
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = decode_unique_json(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                err = json.dumps({"error": "invalid_json", "detail": str(exc)}).encode("utf-8")
                self._send_bytes(400, err, "application/json")
                return

            try:
                result = svc.check_with_assertion(
                    payload, self.headers.get("X-AetherStack-Tenant-Assertion")
                )
            except TenantAssertionError:
                self._send_bytes(401, b'{"error":"tenant_assertion_required_or_invalid"}', "application/json")
                return
            body = json.dumps(result).encode("utf-8")
            self._send_bytes(200, body, "application/json")

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Silence default stderr spam during tests / sidecar runs
            return

    return ThreadingHTTPServer((host, port), _Handler)


def create_fastapi_app(service: GuardrailsSidecarService | None = None) -> Any:
    """Create an optional FastAPI ASGI application if fastapi is installed."""
    from fastapi import Body, FastAPI, Request as FastAPIRequest, Response
    from fastapi.responses import JSONResponse

    team_mode = os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower() == "oidc_api"
    sidecar_token, service_tokens, orchestrator_token, assertion_secret = _guardrails_service_auth(team_mode)
    svc = service or GuardrailsSidecarService(
        service_token=sidecar_token,
        service_tokens=service_tokens,
        orchestrator_token=orchestrator_token,
        tenant_assertion_secret=assertion_secret,
        include_prompt_in_failure_traces=not team_mode,
    )
    fastapi_app = FastAPI(title="AetherStack Plane 5 Guardrails Sidecar", version="1.0.0")

    @fastapi_app.get("/healthz")
    def _healthz() -> dict[str, Any]:
        return svc.healthz()

    @fastapi_app.post("/v1/check")
    async def _check(request: FastAPIRequest, payload: dict[str, Any] = Body(default_factory=dict)) -> Any:
        try:
            decode_unique_json((await request.body()).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return JSONResponse(status_code=400, content={"error": "invalid_json"})
        if svc.service_tokens is not None:
            caller = service_principal_for_token(svc.service_tokens, request.headers.get(SERVICE_TOKEN_HEADER))
            if caller is None:
                return JSONResponse(status_code=401, content={"error": "service_auth_required"})
            if caller != "workbench":
                return JSONResponse(status_code=403, content={"error": "service_scope_forbidden"})
        elif not service_token_matches(svc.service_token, request.headers.get(SERVICE_TOKEN_HEADER)):
            return JSONResponse(status_code=401, content={"error": "service_auth_required"})
        try:
            return svc.check_with_assertion(payload, request.headers.get("X-AetherStack-Tenant-Assertion"))
        except TenantAssertionError:
            return JSONResponse(status_code=401, content={"error": "tenant_assertion_required_or_invalid"})

    @fastapi_app.get("/metrics")
    def _metrics() -> Response:
        return Response(
            content=svc.prometheus_metrics(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    return fastapi_app


try:
    app = create_fastapi_app()
except ImportError:  # pragma: no cover - stdlib-only environments
    app = None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run AetherStack Plane 5 Guardrails HTTP Sidecar."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8400)
    args = parser.parse_args()

    team_mode = os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower() == "oidc_api"
    sidecar_token, service_tokens, orchestrator_token, assertion_secret = _guardrails_service_auth(team_mode)

    service = GuardrailsSidecarService(
        service_token=sidecar_token,
        service_tokens=service_tokens,
        orchestrator_token=orchestrator_token,
        tenant_assertion_secret=assertion_secret,
        include_prompt_in_failure_traces=not team_mode,
    )
    server = create_stdlib_server(host=args.host, port=args.port, service=service)
    print(f"AetherStack Guardrails Sidecar listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
