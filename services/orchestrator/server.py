#!/usr/bin/env python3
"""Persistent HTTP wrapper for the AetherStack flywheel orchestrator."""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import threading
from typing import Any
from urllib.parse import urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from services.common.service_auth import (
    SERVICE_TOKEN_HEADER,
    require_unique_service_tokens,
    service_principal_for_token,
    service_token_from_env,
    service_token_matches,
)
from services.common.private_files import (
    open_private_append, prepare_private_directory, prepare_private_file,
    read_private_file_no_follow,
)
from services.common.strict_json import decode_unique_json
from services.common.tenant_assertion import (
    TenantAssertionError,
    TenantAssertionVerifier,
    tenant_namespace,
)

try:
    from .flywheel_daemon import FlywheelOrchestrator
except ImportError:  # pragma: no cover - direct script execution
    from flywheel_daemon import FlywheelOrchestrator

MAX_FAILURE_BODY_BYTES = 20_000
MAX_PROMPT_CHARS = 12_000
MAX_VERIFIER_CHARS = 2_000
MAX_FIELD_CHARS = 128
MAX_TRACE_STORE_BYTES = 16 * 1024 * 1024
MAX_TRACE_STORE_TOTAL_BYTES = 64 * 1024 * 1024


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def curriculum_queue_path(*, team_mode: bool, configured: str | None = None) -> Path:
    """Keep OIDC team state separate from the legacy local queue by default."""
    if configured:
        path = Path(configured)
        local_path = Path("data/state/rlvr_curriculum_queue.jsonl")
        if team_mode and path.resolve() == local_path.resolve():
            raise ValueError("team mode cannot reuse the legacy local curriculum queue")
        return path
    if team_mode:
        return Path("data/state/team/rlvr_curriculum_queue.jsonl")
    return Path("data/state/rlvr_curriculum_queue.jsonl")


class FlywheelService:
    """Runs bounded polling cycles while serving health, status, and failure intake."""

    def __init__(
        self,
        orchestrator: FlywheelOrchestrator,
        cycle_interval_s: float = 30.0,
        run_cycles: bool = True,
        trace_store_path: Path | None = None,
        service_token: str | None = None,
        service_tokens: Mapping[str, str] | None = None,
        persist_failure_prompts: bool = True,
        tenant_assertion_verifier: TenantAssertionVerifier | None = None,
    ) -> None:
        if not math.isfinite(cycle_interval_s) or cycle_interval_s < 1.0:
            raise ValueError("cycle_interval_s must be finite and at least 1 second")
        self.orchestrator = orchestrator
        self.trace_store_path = trace_store_path or orchestrator.curriculum_queue_path.with_name(
            "flywheel_failure_traces.jsonl"
        )
        prepare_private_file(self.trace_store_path, create=False)
        self.cycle_interval_s = cycle_interval_s
        self.run_cycles = run_cycles
        self.service_token = service_token
        self.service_tokens = dict(service_tokens) if service_tokens is not None else None
        if self.service_tokens is not None:
            if not self.service_tokens:
                raise ValueError("service_tokens must include at least one caller")
            require_unique_service_tokens(self.service_tokens)
        team_mode = os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower() == "oidc_api"
        self.team_mode = team_mode
        if team_mode and tenant_assertion_verifier is None:
            secret = os.getenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "")
            if len(secret) < 32 or any(ch.isspace() for ch in secret):
                raise ValueError("team mode requires AETHERSTACK_TENANT_ASSERTION_SECRET")
            tenant_assertion_verifier = TenantAssertionVerifier(
                secret, "aetherstack-orchestrator", consume_replay=False
            )
        self.tenant_assertion_verifier = tenant_assertion_verifier
        self.persist_failure_prompts = persist_failure_prompts and not team_mode
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._cycle_lock = threading.Lock()
        self._failure_lock = threading.Lock()
        self._started_at = _utc_now()
        self._last_cycle_started_at: str | None = None
        self._last_cycle_at: str | None = None
        self._last_cycle: dict[str, Any] | None = None
        self._last_error: str | None = None
        self._failures_received = 0
        self._failures_enqueued = 0
        self._failures_deduplicated = 0
        self._failure_hashes: set[str] = set()
        trace_paths = [] if team_mode else [self.trace_store_path]
        tenant_trace_root = self.trace_store_path.parent / "tenants"
        if team_mode and tenant_trace_root.is_dir() and not tenant_trace_root.is_symlink():
            prepare_private_directory(tenant_trace_root)
            trace_paths.extend(
                path for path in tenant_trace_root.glob(f"*/{self.trace_store_path.name}")
                if not path.is_symlink() and path.parent.is_dir() and not path.parent.is_symlink()
            )
        if len(trace_paths) > 10_001:
            raise ValueError("tenant failure trace discovery exceeds its 10,000-tenant limit")
        trace_bytes_read = 0
        for trace_path in trace_paths:
            if not trace_path.is_file():
                continue
            prepare_private_file(trace_path, create=False)
            remaining = MAX_TRACE_STORE_TOTAL_BYTES - trace_bytes_read
            raw_traces = read_private_file_no_follow(
                trace_path, max_bytes=min(MAX_TRACE_STORE_BYTES, remaining),
            )
            trace_bytes_read += len(raw_traces)
            for line in raw_traces.decode("utf-8").splitlines():
                try:
                    value = json.loads(line)
                    if isinstance(value.get("trace_sha256"), str):
                        self._failure_hashes.add(value["trace_sha256"])
                except (json.JSONDecodeError, AttributeError):
                    continue

    def start(self) -> None:
        if not self.run_cycles or (self._thread and self._thread.is_alive()):
            return
        self._thread = threading.Thread(
            target=self._cycle_loop,
            name="aetherstack-flywheel-cycle",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout_s: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout_s)

    def run_single_cycle(
        self,
        *,
        extra_prometheus_lines: list[str] | None = None,
        interactive_queue_depth: int = 0,
        rlvr_batch_size: int = 8,
    ) -> dict[str, Any]:
        if isinstance(interactive_queue_depth, bool) or not isinstance(interactive_queue_depth, int) or not (0 <= interactive_queue_depth <= 10_000):
            raise ValueError("interactive_queue_depth must be an integer between 0 and 10000")
        if isinstance(rlvr_batch_size, bool) or not isinstance(rlvr_batch_size, int) or not (1 <= rlvr_batch_size <= 1_024):
            raise ValueError("rlvr_batch_size must be an integer between 1 and 1024")
        if extra_prometheus_lines is not None:
            if not isinstance(extra_prometheus_lines, list) or len(extra_prometheus_lines) > 100:
                raise ValueError("extra_prometheus_lines must be a list of at most 100 strings")
            for line in extra_prometheus_lines:
                if not isinstance(line, str) or len(line) > 1_024:
                    raise ValueError("each extra_prometheus_lines entry must be a string of at most 1024 characters")

        with self._cycle_lock:
            with self._lock:
                self._last_cycle_started_at = _utc_now()
            try:
                cycle = self.orchestrator.run_cycle(
                    extra_prometheus_lines=extra_prometheus_lines,
                    interactive_queue_depth=interactive_queue_depth,
                    rlvr_batch_size=rlvr_batch_size,
                )
            except Exception as exc:
                with self._lock:
                    self._last_error = f"{type(exc).__name__}: {str(exc)[:240]}"
                    self._last_cycle_at = _utc_now()
                raise
            with self._lock:
                self._last_cycle = cycle
                self._last_error = None
                self._last_cycle_at = _utc_now()
            return cycle

    def _cycle_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_single_cycle()
            except Exception:  # upstream failures must not stop the HTTP service
                pass
            self._stop.wait(self.cycle_interval_s)

    def record_failure(
        self,
        payload: dict[str, Any],
        *,
        actor_service: str = "local",
        tenant_id: str | None = None,
    ) -> dict[str, Any]:
        source_plane = payload.get("source_plane")
        category = payload.get("category")
        prompt = payload.get("prompt", "")
        verifier_check = payload.get("verifier_check")
        pass_rate = payload.get("observed_pass_rate")

        for name, value, max_chars in (
            ("source_plane", source_plane, MAX_FIELD_CHARS),
            ("category", category, MAX_FIELD_CHARS),
        ):
            if not isinstance(value, str) or not value.strip() or len(value) > max_chars:
                raise ValueError(f"{name} must be a non-empty string of at most {max_chars} characters")
        if not isinstance(prompt, str) or len(prompt) > MAX_PROMPT_CHARS:
            raise ValueError(f"prompt must be a string of at most {MAX_PROMPT_CHARS} characters")
        if verifier_check is not None and (
            not isinstance(verifier_check, str)
            or not verifier_check.strip()
            or len(verifier_check) > MAX_VERIFIER_CHARS
        ):
            raise ValueError(f"verifier_check must be a non-empty string of at most {MAX_VERIFIER_CHARS} characters")
        if (verifier_check is None) != (pass_rate is None):
            raise ValueError("verifier_check and observed_pass_rate must be provided together")
        if pass_rate is not None:
            if not isinstance(pass_rate, (int, float)) or isinstance(pass_rate, bool):
                raise ValueError("observed_pass_rate must be a finite number between 0 and 1")
            if not math.isfinite(float(pass_rate)) or not 0.0 <= float(pass_rate) <= 1.0:
                raise ValueError("observed_pass_rate must be a finite number between 0 and 1")

        normalized = {
            "source_plane": source_plane.strip(),
            "category": category.strip(),
            "prompt": prompt.strip() if self.persist_failure_prompts else "",
            # Verifier commands can disclose private repository paths, test
            # names, or infrastructure details just like prompts can.
            "verifier_check": verifier_check.strip() if verifier_check and self.persist_failure_prompts else None,
            "observed_pass_rate": float(pass_rate) if pass_rate is not None else None,
        }
        namespace = tenant_namespace(tenant_id) if self.team_mode and tenant_id is not None else None
        if self.team_mode and namespace is None:
            raise ValueError("verified tenant context is required in team mode")
        canonical_record = dict(normalized)
        if namespace:
            canonical_record["tenant_namespace"] = namespace
        canonical = json.dumps(canonical_record, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        if namespace:
            tenant_root = prepare_private_directory(self.trace_store_path.parent / "tenants")
            tenant_directory = prepare_private_directory(tenant_root / namespace)
            trace_store_path = tenant_directory / self.trace_store_path.name
        else:
            trace_store_path = self.trace_store_path

        with self._failure_lock:
            if digest in self._failure_hashes:
                result = {"enqueued": False, "reason": "duplicate_sha256", "trace_sha256": digest}
                enqueued = False
            else:
                current_size = trace_store_path.stat().st_size if trace_store_path.exists() else 0
                if current_size + MAX_FAILURE_BODY_BYTES + 2_048 > MAX_TRACE_STORE_BYTES:
                    raise OverflowError("failure trace store is full")
                trace = {
                    "received_at": _utc_now(),
                    "trace_sha256": digest,
                    "actor_service": actor_service,
                    **{key: value for key, value in normalized.items() if key != "prompt"},
                    "prompt_redacted": not self.persist_failure_prompts,
                    "verifier_check_redacted": not self.persist_failure_prompts,
                    "status": "recorded_for_review",
                }
                if namespace:
                    trace["tenant_namespace"] = namespace
                result = {"enqueued": False, "reason": "recorded_for_review", "trace_sha256": digest}
                # Team-mode prompt redaction makes this trace ineligible for
                # curriculum enqueueing. Check the normalized value so the
                # original private prompt cannot authorize an empty task with
                # its verifier text attached.
                if verifier_check is not None and normalized["prompt"].strip():
                    queued = self.orchestrator.enqueue_verifiable_failure(
                        source_plane=normalized["source_plane"],
                        category=normalized["category"],
                        prompt=normalized["prompt"],
                        verifier_check=normalized["verifier_check"],
                        observed_pass_rate=normalized["observed_pass_rate"],
                        tenant_id=tenant_id if self.team_mode else None,
                    )
                    if queued.get("enqueued"):
                        trace["status"] = "curriculum_enqueued"
                        trace["task_sha256"] = queued["task_sha256"]
                        result = {**queued, "trace_sha256": digest}
                    else:
                        trace["status"] = queued.get("reason", "not_enqueued")
                        result = {**queued, "trace_sha256": digest}
                encoded = json.dumps(trace, ensure_ascii=False) + "\n"
                with open_private_append(trace_store_path) as handle:
                    handle.write(encoded)
                self._failure_hashes.add(digest)
                enqueued = bool(result.get("enqueued"))
            with self._lock:
                self._failures_received += 1
                if enqueued:
                    self._failures_enqueued += 1
                elif result.get("reason") == "duplicate_sha256":
                    self._failures_deduplicated += 1
            return result

    def status(self) -> dict[str, Any]:
        with self._lock:
            if self._last_cycle is not None:
                cycle_state = "ok"
            elif self._last_error:
                cycle_state = "error"
            else:
                cycle_state = "waiting" if self.run_cycles else "disabled"
            return {
                "service": "aetherstack-flywheel-orchestrator",
                "status": "running",
                "started_at": self._started_at,
                "cycle_status": cycle_state,
                "cycle_interval_s": self.cycle_interval_s,
                "last_cycle_started_at": self._last_cycle_started_at,
                "last_cycle_at": self._last_cycle_at,
                "last_cycle": self._last_cycle,
                "last_error": self._last_error,
                "cycles_completed": self.orchestrator.cycles_completed,
                "rlvr_leases_granted": self.orchestrator.rlvr_leases_granted,
                "rlvr_leases_deferred": self.orchestrator.rlvr_leases_deferred,
                "curriculum_tasks_enqueued": self.orchestrator.curriculum_tasks_enqueued,
                "curriculum_queue_depth": len(self.orchestrator._seen_hashes),
                "failure_traces": {
                    "received": self._failures_received,
                    "enqueued": self._failures_enqueued,
                    "deduplicated": self._failures_deduplicated,
                },
            }

    def health(self) -> dict[str, Any]:
        status = self.status()
        return {
            "status": "ok",
            "service": status["service"],
            "cycle_status": status["cycle_status"],
            "cycles_completed": status["cycles_completed"],
        }

    def prometheus_metrics(self) -> str:
        status = self.status()
        lines = [
            "# HELP aetherstack_flywheel_service_up Whether the orchestrator HTTP service is running.",
            "# TYPE aetherstack_flywheel_service_up gauge",
            "aetherstack_flywheel_service_up 1",
            "# HELP aetherstack_flywheel_last_cycle_success Whether the most recent completed cycle succeeded.",
            "# TYPE aetherstack_flywheel_last_cycle_success gauge",
            f"aetherstack_flywheel_last_cycle_success {1 if status['cycle_status'] == 'ok' else 0}",
            "# HELP aetherstack_flywheel_failures_received_total Failure traces received by this process.",
            "# TYPE aetherstack_flywheel_failures_received_total counter",
            f"aetherstack_flywheel_failures_received_total {status['failure_traces']['received']}",
            "# HELP aetherstack_flywheel_failures_enqueued_total New failure traces added to the curriculum.",
            "# TYPE aetherstack_flywheel_failures_enqueued_total counter",
            f"aetherstack_flywheel_failures_enqueued_total {status['failure_traces']['enqueued']}",
            "# HELP aetherstack_flywheel_failures_deduplicated_total Duplicate failure traces not added again.",
            "# TYPE aetherstack_flywheel_failures_deduplicated_total counter",
            f"aetherstack_flywheel_failures_deduplicated_total {status['failure_traces']['deduplicated']}",
            self.orchestrator.prometheus_metrics().rstrip(),
            "",
        ]
        return "\n".join(lines)


def create_server(host: str, port: int, service: FlywheelService) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _authorized(self, allowed_callers: set[str] | None = None) -> bool:
            supplied = self.headers.get(SERVICE_TOKEN_HEADER)
            if service.service_tokens is not None:
                caller = service_principal_for_token(service.service_tokens, supplied)
            elif service_token_matches(service.service_token, supplied):
                caller = "service"
            else:
                caller = None
            if caller is not None and (allowed_callers is None or caller == "service" or caller in allowed_callers):
                self.authenticated_caller = caller
                return True
            if caller is not None:
                self._json(403, {"error": "service_scope_forbidden"})
                return False
            self._json(401, {"error": "service_auth_required"})
            return False

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, value: dict[str, Any]) -> None:
            self._send(status, json.dumps(value, separators=(",", ":")).encode(), "application/json")

        def do_GET(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            if path == "/healthz":
                self._json(200, service.health())
            elif path == "/metrics":
                self._send(200, service.prometheus_metrics().encode(), "text/plain; version=0.0.4; charset=utf-8")
            elif path == "/v1/flywheel/status":
                if self._authorized({"workbench"} if service.service_tokens is not None else None):
                    self._json(200, service.status())
            elif path == "/v1/flywheel/failures":
                if self._authorized({"workbench"} if service.service_tokens is not None else None):
                    self._json(200, {"failure_traces": service.status()["failure_traces"]})
            else:
                self._json(404, {"error": "not_found"})

        def _handle_cycle_post(self) -> None:
            if not self._authorized({"workbench"} if service.service_tokens is not None else None):
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._json(400, {"error": "invalid_content_length"})
                return
            if length < 0 or length > MAX_FAILURE_BODY_BYTES:
                self._json(413, {"error": "body_too_large", "max_bytes": MAX_FAILURE_BODY_BYTES})
                return
            payload: dict[str, Any] = {}
            if length > 0:
                if "application/json" not in self.headers.get("Content-Type", ""):
                    self._json(415, {"error": "content_type_must_be_application_json"})
                    return
                try:
                    decoded = decode_unique_json(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(decoded, dict):
                        raise ValueError("request body must be a JSON object")
                    unknown = set(decoded) - {
                        "extra_prometheus_lines",
                        "interactive_queue_depth",
                        "rlvr_batch_size",
                    }
                    if unknown:
                        raise ValueError("unknown fields: " + ", ".join(sorted(unknown)))
                    payload = decoded
                except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
                    self._json(400, {"error": "invalid_cycle_request", "detail": str(exc)[:300]})
                    return
            try:
                result = service.run_single_cycle(
                    extra_prometheus_lines=payload.get("extra_prometheus_lines"),
                    interactive_queue_depth=payload.get("interactive_queue_depth", 0),
                    rlvr_batch_size=payload.get("rlvr_batch_size", 8),
                )
            except ValueError as exc:
                self._json(400, {"error": "invalid_cycle_request", "detail": str(exc)[:300]})
                return
            except Exception as exc:
                self._json(
                    502,
                    {"error": "cycle_upstream_failed", "detail": f"{type(exc).__name__}: {str(exc)[:240]}"},
                )
                return
            self._json(200, result)

        def do_POST(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            if path == "/v1/flywheel/cycle":
                self._handle_cycle_post()
                return
            if path != "/v1/flywheel/failures":
                self._json(404, {"error": "not_found"})
                return
            if not self._authorized({"guardrails"} if service.service_tokens is not None else None):
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._json(400, {"error": "invalid_content_length"})
                return
            if length < 1 or length > MAX_FAILURE_BODY_BYTES:
                self._json(413, {"error": "body_too_large_or_empty", "max_bytes": MAX_FAILURE_BODY_BYTES})
                return
            if "application/json" not in self.headers.get("Content-Type", ""):
                self._json(415, {"error": "content_type_must_be_application_json"})
                return
            try:
                payload = decode_unique_json(self.rfile.read(length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("request body must be a JSON object")
                unknown = set(payload) - {
                    "source_plane", "category", "prompt", "verifier_check", "observed_pass_rate", "tenant_namespace"
                }
                if unknown:
                    raise ValueError("unknown fields: " + ", ".join(sorted(unknown)))
                tenant_id = None
                if service.team_mode:
                    assertion = self.headers.get("X-AetherStack-Tenant-Assertion", "")
                    if service.tenant_assertion_verifier is None:
                        raise TenantAssertionError("tenant assertion verifier is unavailable")
                    claims = service.tenant_assertion_verifier.verify(assertion)
                    tenant_id = claims["tenant_id"]
                    supplied_namespace = payload.get("tenant_namespace")
                    if supplied_namespace != tenant_namespace(tenant_id):
                        self._json(403, {"error": "tenant_assertion_scope_mismatch"})
                        return
                result = service.record_failure(
                    payload,
                    actor_service=getattr(self, "authenticated_caller", "local"),
                    tenant_id=tenant_id,
                )
            except TenantAssertionError:
                self._json(401, {"error": "tenant_assertion_required_or_invalid"})
                return
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
                self._json(400, {"error": "invalid_failure_trace", "detail": str(exc)[:300]})
                return
            except OverflowError as exc:
                self._json(507, {"error": "failure_trace_store_full", "detail": str(exc)})
                return
            except OSError:
                self._json(503, {"error": "failure_trace_store_unavailable"})
                return
            self._json(200 if result.get("reason") == "duplicate_sha256" else 201, result)

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main() -> int:
    team_mode = os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower() == "oidc_api"
    parser = argparse.ArgumentParser(description="Run the AetherStack flywheel HTTP service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8092)
    parser.add_argument("--cycle-interval", type=float, default=30.0)
    parser.add_argument("--router-url", default=os.getenv("AETHERSTACK_ROUTER_URL", "http://127.0.0.1:8090"))
    parser.add_argument("--guardrails-url", default=os.getenv("AETHERSTACK_GUARDRAILS_URL", "http://127.0.0.1:8091"))
    parser.add_argument("--control-plane-url", default=os.getenv("AETHERSTACK_CONTROL_PLANE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--queue-path", type=Path, default=curriculum_queue_path(
        team_mode=team_mode, configured=os.getenv("AETHERSTACK_CURRICULUM_QUEUE")
    ))
    parser.add_argument("--disable-cycles", action="store_true", help="serve HTTP routes without polling upstreams")
    args = parser.parse_args()

    service_tokens = None
    service_token = service_token_from_env("AETHERSTACK_ORCHESTRATOR_TOKEN") if not team_mode else None
    if team_mode:
        service_tokens = {
            "workbench": service_token_from_env("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", required=True),
            "guardrails": service_token_from_env("AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN", required=True),
        }
    router_token = service_token_from_env("AETHERSTACK_ROUTER_TOKEN", required=team_mode)
    guardrails_token = service_token_from_env("AETHERSTACK_GUARDRAILS_TOKEN", required=team_mode)
    workbench_token = service_token_from_env("AETHERSTACK_WORKBENCH_TOKEN", required=team_mode)
    if team_mode:
        require_unique_service_tokens({
            **{
                "AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN": service_tokens["workbench"],
                "AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN": service_tokens["guardrails"],
            },
            "AETHERSTACK_ROUTER_TOKEN": router_token,
            "AETHERSTACK_GUARDRAILS_TOKEN": guardrails_token,
            "AETHERSTACK_WORKBENCH_TOKEN": workbench_token,
        })
        assertion_secret = os.getenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "")
        if len(assertion_secret) < 32 or any(ch.isspace() for ch in assertion_secret):
            raise ValueError("team mode requires AETHERSTACK_TENANT_ASSERTION_SECRET with at least 32 non-whitespace characters")
        assertion_verifier = TenantAssertionVerifier(
            assertion_secret, "aetherstack-orchestrator", consume_replay=False
        )
    else:
        assertion_verifier = None

    orchestrator = FlywheelOrchestrator(
        router_url=args.router_url,
        guardrails_url=args.guardrails_url,
        control_plane_url=args.control_plane_url,
        curriculum_queue_path=args.queue_path,
        router_service_token=router_token,
        guardrails_service_token=guardrails_token,
        workbench_service_token=workbench_token,
    )
    service = FlywheelService(
        orchestrator, args.cycle_interval, run_cycles=not args.disable_cycles,
        service_token=service_token,
        service_tokens=service_tokens,
        persist_failure_prompts=not team_mode,
        tenant_assertion_verifier=assertion_verifier,
    )
    server = create_server(args.host, args.port, service)
    service.start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
