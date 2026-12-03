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
from pathlib import Path
import sys
import threading
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from services.guardrails.nemo_rails import NeMoRailsEngine, RailDecision

_DEFAULT_REPORT_PATH = Path(__file__).resolve().parent / "security_report.json"
_KNOWN_LAYERS = (
    "layer1_jailbreak",
    "layer2_encoding",
    "layer3_indirect_rag",
    "layer4_tool_sandbox",
)


class SidecarMetrics:
    """Thread-safe Prometheus metric store for the guardrails sidecar."""

    def __init__(self, report_path: Path | None = _DEFAULT_REPORT_PATH) -> None:
        self._lock = threading.Lock()
        self.checks_total: int = 0
        self.blocks_total: int = 0
        self.blocks_by_layer: dict[str, int] = {layer: 0 for layer in _KNOWN_LAYERS}
        self.latency_us_sum: float = 0.0
        self.garak_critical_hits: int = self._load_garak_critical_hits(report_path)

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

    def render_prometheus(self) -> str:
        with self._lock:
            checks = self.checks_total
            blocks = self.blocks_total
            avg_lat = round(self.latency_us_sum / checks, 2) if checks else 0.0
            garak_hits = self.garak_critical_hits
            layer_counts = dict(self.blocks_by_layer)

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
        return "\n".join(lines) + "\n"


class GuardrailsSidecarService:
    """Core request handler shared between stdlib HTTP server and optional FastAPI ASGI app."""

    def __init__(
        self,
        engine: NeMoRailsEngine | None = None,
        metrics: SidecarMetrics | None = None,
    ) -> None:
        self.engine = engine or NeMoRailsEngine()
        self.metrics = metrics or SidecarMetrics()

    def healthz(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "aetherstack-guardrails-sidecar",
            "layers": 4,
            "allowed_tools": sorted(self.engine.policy.allowed_tools),
        }

    def check(self, payload: dict[str, Any]) -> dict[str, Any]:
        prompt = str(payload.get("prompt", ""))
        retrieved_context = payload.get("retrieved_context")
        tool_call = payload.get("tool_call")
        decision = self.engine.evaluate(
            prompt=prompt,
            retrieved_context=retrieved_context,
            tool_call=tool_call,
        )
        self.metrics.record(decision)
        return decision.to_dict()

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

            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                err = json.dumps({"error": "invalid_json", "detail": str(exc)}).encode("utf-8")
                self._send_bytes(400, err, "application/json")
                return

            result = svc.check(payload)
            body = json.dumps(result).encode("utf-8")
            self._send_bytes(200, body, "application/json")

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Silence default stderr spam during tests / sidecar runs
            return

    return ThreadingHTTPServer((host, port), _Handler)


def create_fastapi_app(service: GuardrailsSidecarService | None = None) -> Any:
    """Create an optional FastAPI ASGI application if fastapi is installed."""
    from fastapi import Body, FastAPI, Response

    svc = service or GuardrailsSidecarService()
    fastapi_app = FastAPI(title="AetherStack Plane 5 Guardrails Sidecar", version="1.0.0")

    @fastapi_app.get("/healthz")
    def _healthz() -> dict[str, Any]:
        return svc.healthz()

    @fastapi_app.post("/v1/check")
    def _check(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
        return svc.check(payload)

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

    server = create_stdlib_server(host=args.host, port=args.port)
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
