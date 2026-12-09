"""HTTP contract tests for the persistent flywheel orchestrator service."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import threading
import time
import urllib.error
import urllib.request
import pytest

from services.orchestrator.flywheel_daemon import FlywheelOrchestrator
from services.orchestrator.server import FlywheelService, create_server, curriculum_queue_path
from services.orchestrator import flywheel_daemon as flywheel_module
from services.orchestrator import server as server_module


def test_queue_default_is_separate_between_local_and_team_modes() -> None:
    assert curriculum_queue_path(team_mode=False) == Path("data/state/rlvr_curriculum_queue.jsonl")
    assert curriculum_queue_path(team_mode=True) == Path("data/state/team/rlvr_curriculum_queue.jsonl")
    assert curriculum_queue_path(team_mode=True, configured="/var/lib/aetherstack/queue.jsonl") == Path(
        "/var/lib/aetherstack/queue.jsonl"
    )
    with pytest.raises(ValueError, match="cannot reuse the legacy local"):
        curriculum_queue_path(team_mode=True, configured="data/state/rlvr_curriculum_queue.jsonl")


def test_existing_queue_and_trace_files_are_repaired_to_owner_only(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "local")
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o777)
    queue_path = state_dir / "queue.jsonl"
    trace_path = state_dir / "flywheel_failure_traces.jsonl"
    old_umask = os.umask(0)
    try:
        os.chmod(state_dir, 0o755)
        queue_path.write_text("")
        trace_path.write_text("")
        os.chmod(queue_path, 0o644)
        os.chmod(trace_path, 0o644)
        orchestrator = FlywheelOrchestrator(curriculum_queue_path=queue_path)
        service = FlywheelService(orchestrator, run_cycles=False, trace_store_path=trace_path)
        service.record_failure({
            "source_plane": "plane-5-verified-harness-security-os",
            "category": "verified_repair_failure",
            "prompt": "private task details",
            "verifier_check": "pytest private_case.py",
            "observed_pass_rate": 0.45,
        })
    finally:
        os.umask(old_umask)

    assert stat.S_IMODE(queue_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(trace_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(state_dir.stat().st_mode) == 0o700


def test_queue_restore_uses_bounded_no_follow_read(tmp_path: Path, monkeypatch) -> None:
    queue_path = tmp_path / "queue.jsonl"
    queue_path.write_text('{"task_sha256":"' + "a" * 64 + '"}\n', encoding="utf-8")
    monkeypatch.setattr(flywheel_module, "MAX_CURRICULUM_QUEUE_FILE_BYTES", 8)

    with pytest.raises(ValueError, match="byte limit"):
        FlywheelOrchestrator(curriculum_queue_path=queue_path)


def test_trace_restore_rejects_parent_swap_after_path_check(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "local")
    trace_root = tmp_path / "traces"
    trace_root.mkdir()
    trace_path = trace_root / "traces.jsonl"
    trace_path.write_text('{"trace_sha256":"' + "b" * 64 + '"}\n', encoding="utf-8")
    moved_root = tmp_path / "moved-traces"
    replacement = tmp_path / "replacement-traces"
    real_read = server_module.read_private_file_no_follow
    swapped = False

    def swap_then_read(path, *, max_bytes):
        nonlocal swapped
        if not swapped:
            trace_root.rename(moved_root)
            replacement.mkdir()
            trace_root.symlink_to(replacement, target_is_directory=True)
            swapped = True
        return real_read(path, max_bytes=max_bytes)

    monkeypatch.setattr(server_module, "read_private_file_no_follow", swap_then_read)
    orchestrator = FlywheelOrchestrator(curriculum_queue_path=tmp_path / "queue.jsonl")

    with pytest.raises(OSError):
        FlywheelService(orchestrator, run_cycles=False, trace_store_path=trace_path)
    assert swapped
    assert not (replacement / trace_path.name).exists()


def _request(url: str, method: str = "GET", payload: dict | None = None, headers: dict[str, str] | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    request_headers = dict(headers or {})
    if data is not None:
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers=request_headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read()


def test_http_health_status_metrics_and_bounded_failure_intake(tmp_path: Path) -> None:
    orchestrator = FlywheelOrchestrator(curriculum_queue_path=tmp_path / "queue.jsonl")
    service = FlywheelService(orchestrator, run_cycles=False)
    server = create_server("127.0.0.1", 0, service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    failure = {
        "source_plane": "plane-5-verified-harness-security-os",
        "category": "ast_preflight_failure",
        "prompt": "Repair a bounded task",
        "verifier_check": "python3 -m pytest tests/test_repair.py",
        "observed_pass_rate": 0.45,
    }
    try:
        status, _, body = _request(base + "/healthz")
        assert status == 200 and json.loads(body)["status"] == "ok"
        status, _, body = _request(base + "/v1/flywheel/status")
        assert status == 200 and json.loads(body)["cycle_status"] == "disabled"
        status, _, body = _request(base + "/v1/flywheel/failures")
        assert status == 200 and json.loads(body)["failure_traces"]["received"] == 0
        status, _, body = _request(base + "/metrics")
        assert status == 200 and b"aetherstack_flywheel_service_up 1" in body

        status, _, body = _request(base + "/v1/flywheel/failures", "POST", failure)
        assert status == 201 and json.loads(body)["enqueued"] is True
        status, _, body = _request(base + "/v1/flywheel/failures", "POST", failure)
        assert status == 200 and json.loads(body)["reason"] == "duplicate_sha256"
        ambiguous = urllib.request.Request(
            base + "/v1/flywheel/failures",
            data=b'{"source_plane":"plane-5-verified-harness-security-os",'
                 b'"category":"safe","category":"unsafe"}',
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            urllib.request.urlopen(ambiguous, timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
        else:
            raise AssertionError("duplicate failure-trace properties must be rejected")
        reloaded = FlywheelService(
            FlywheelOrchestrator(curriculum_queue_path=tmp_path / "queue.jsonl"),
            run_cycles=False,
        )
        assert reloaded.record_failure(failure)["reason"] == "duplicate_sha256"

        invalid = {**failure, "observed_pass_rate": float("nan")}
        status, _, body = _request(base + "/v1/flywheel/failures", "POST", invalid)
        assert status == 400 and json.loads(body)["error"] == "invalid_failure_trace"
        unknown = {**failure, "raw_material": "must not be accepted"}
        status, _, body = _request(base + "/v1/flywheel/failures", "POST", unknown)
        assert status == 400 and json.loads(body)["error"] == "invalid_failure_trace"

        # Concurrent duplicate reports must only create one curriculum record.
        duplicate = {**failure, "category": "concurrent_duplicate"}
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: _request(base + "/v1/flywheel/failures", "POST", duplicate), range(8)))
        assert sum(status == 201 for status, _, _ in responses) == 1
        assert len((tmp_path / "queue.jsonl").read_text().splitlines()) == 2

        guardrail_trace = {
            "source_plane": "plane-5-verified-harness-security-os",
            "category": "guardrail_block:layer1_jailbreak",
            "prompt": "A blocked request without a task verifier",
        }
        status, _, body = _request(base + "/v1/flywheel/failures", "POST", guardrail_trace)
        assert status == 201 and json.loads(body)["reason"] == "recorded_for_review"
        assert len((tmp_path / "queue.jsonl").read_text().splitlines()) == 2
        traces = [json.loads(line) for line in (tmp_path / "flywheel_failure_traces.jsonl").read_text().splitlines()]
        assert traces[-1]["status"] == "recorded_for_review"
        assert traces[-1]["observed_pass_rate"] is None

        metrics = service.prometheus_metrics()
        assert "aetherstack_flywheel_failures_received_total 11" in metrics
        assert "aetherstack_flywheel_failures_enqueued_total 2" in metrics
        assert "aetherstack_flywheel_failures_deduplicated_total 8" in metrics
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_team_http_failure_intake_is_assertion_bound_and_tenant_partitioned(tmp_path: Path, monkeypatch) -> None:
    from services.common.tenant_assertion import mint_tenant_assertion, tenant_namespace

    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    secret = "assertion-secret-for-tests-0123456789"
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", secret)
    queue_path = tmp_path / "queue.jsonl"
    trace_path = tmp_path / "traces.jsonl"
    service = FlywheelService(
        FlywheelOrchestrator(curriculum_queue_path=queue_path),
        run_cycles=False,
        trace_store_path=trace_path,
        service_tokens={"guardrails": "g" * 48},
    )
    server = create_server("127.0.0.1", 0, service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    payload_a = {
        "source_plane": "plane-5-verified-harness-security-os",
        "category": "guardrail_block:test",
        "tenant_namespace": tenant_namespace("tenant-a"),
        "prompt": "private prompt A",
    }
    headers = {"X-AetherStack-Service-Token": "g" * 48}
    try:
        assert _request(base + "/v1/flywheel/failures", "POST", payload_a, headers)[0] == 401
        wrong_audience = mint_tenant_assertion(
            secret, subject="user-a", tenant_id="tenant-a", audience="aetherstack-guardrails"
        )
        assert _request(base + "/v1/flywheel/failures", "POST", payload_a,
                        {**headers, "X-AetherStack-Tenant-Assertion": wrong_audience})[0] == 401
        assertion_a = mint_tenant_assertion(
            secret, subject="user-a", tenant_id="tenant-a", audience="aetherstack-orchestrator"
        )
        status, _, body = _request(base + "/v1/flywheel/failures", "POST", payload_a,
                                   {**headers, "X-AetherStack-Tenant-Assertion": assertion_a})
        assert status == 201 and json.loads(body)["reason"] == "recorded_for_review"
        payload_b = {**payload_a, "tenant_namespace": tenant_namespace("tenant-b"), "prompt": "private prompt B"}
        assertion_b = mint_tenant_assertion(
            secret, subject="user-b", tenant_id="tenant-b", audience="aetherstack-orchestrator"
        )
        status, _, body = _request(base + "/v1/flywheel/failures", "POST", payload_b,
                                   {**headers, "X-AetherStack-Tenant-Assertion": assertion_b})
        assert status == 201 and json.loads(body)["reason"] == "recorded_for_review"

        trace_a = tmp_path / "tenants" / tenant_namespace("tenant-a") / "traces.jsonl"
        trace_b = tmp_path / "tenants" / tenant_namespace("tenant-b") / "traces.jsonl"
        assert trace_a.exists() and trace_b.exists()
        assert "private prompt A" not in trace_a.read_text()
        assert "private prompt B" not in trace_b.read_text()
        assert not trace_a.read_text() == trace_b.read_text()
        # Identical curriculum records remain distinct across tenant namespaces.
        task_a = service.orchestrator.enqueue_verifiable_failure("plane-5", "repair", "task", "check", 0.5,
                                                                 tenant_id="tenant-a")
        task_b = service.orchestrator.enqueue_verifiable_failure("plane-5", "repair", "task", "check", 0.5,
                                                                 tenant_id="tenant-b")
        assert task_a["task_sha256"] != task_b["task_sha256"]
        assert (tmp_path / "tenants" / tenant_namespace("tenant-a") / "queue.jsonl").exists()
        assert (tmp_path / "tenants" / tenant_namespace("tenant-b") / "queue.jsonl").exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_background_cycle_errors_are_visible_without_stopping_service(tmp_path: Path) -> None:
    orchestrator = FlywheelOrchestrator(
        router_url="http://127.0.0.1:1",
        guardrails_url="http://127.0.0.1:1",
        control_plane_url="http://127.0.0.1:1",
        curriculum_queue_path=tmp_path / "queue.jsonl",
    )
    service = FlywheelService(orchestrator, cycle_interval_s=1.0)
    service.start()
    try:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not service.status()["last_error"]:
            time.sleep(0.02)
        current = service.status()
        assert current["status"] == "running"
        assert current["cycle_status"] == "error"
        assert "URLError" in current["last_error"] or "ConnectionRefusedError" in current["last_error"]
    finally:
        service.stop()


def test_service_token_protects_orchestrator_routes_except_health_and_metrics(tmp_path: Path) -> None:
    token = "o" * 48
    service = FlywheelService(
        FlywheelOrchestrator(curriculum_queue_path=tmp_path / "queue.jsonl"),
        run_cycles=False,
        service_token=token,
    )
    server = create_server("127.0.0.1", 0, service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert _request(base + "/healthz")[0] == 200
        assert _request(base + "/metrics")[0] == 200
        assert _request(base + "/v1/flywheel/status")[0] == 401
        assert _request(base + "/v1/flywheel/failures")[0] == 401
        auth = {"X-AetherStack-Service-Token": token}
        assert _request(base + "/v1/flywheel/status", headers=auth)[0] == 200
        assert _request(base + "/v1/flywheel/failures", headers=auth)[0] == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_orchestrator_scopes_status_and_failure_intake_by_caller(tmp_path: Path) -> None:
    workbench_token = "w" * 48
    guardrails_token = "g" * 48
    service = FlywheelService(
        FlywheelOrchestrator(curriculum_queue_path=tmp_path / "queue.jsonl"),
        run_cycles=False,
        service_tokens={"workbench": workbench_token, "guardrails": guardrails_token},
    )
    server = create_server("127.0.0.1", 0, service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    failure = {
        "source_plane": "plane-5-verified-harness-security-os",
        "category": "guardrail_block:layer1_jailbreak",
        "prompt": "local-only test input",
    }
    try:
        workbench = {"X-AetherStack-Service-Token": workbench_token}
        guardrails = {"X-AetherStack-Service-Token": guardrails_token}
        assert _request(base + "/v1/flywheel/status", headers=workbench)[0] == 200
        assert _request(base + "/v1/flywheel/status", headers=guardrails)[0] == 403
        assert _request(base + "/v1/flywheel/failures", "POST", failure, headers=workbench)[0] == 403
        assert _request(base + "/v1/flywheel/failures", "POST", failure, headers=guardrails)[0] == 201
        assert _request(base + "/v1/flywheel/status", headers={"X-AetherStack-Service-Token": "x" * 48})[0] == 401
        trace = json.loads((tmp_path / "flywheel_failure_traces.jsonl").read_text().splitlines()[0])
        assert trace["actor_service"] == "guardrails"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_team_mode_redacts_failure_prompts_before_local_persistence(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)
    secret_prompt = "customer-private source code and credential"
    service = FlywheelService(
        FlywheelOrchestrator(curriculum_queue_path=tmp_path / "queue.jsonl"),
        run_cycles=False,
        trace_store_path=tmp_path / "traces.jsonl",
    )
    result = service.record_failure({
        "source_plane": "plane-5-verified-harness-security-os",
        "category": "guardrail_block:layer1_jailbreak",
        "prompt": secret_prompt,
    }, tenant_id="tenant-a")
    from services.common.tenant_assertion import tenant_namespace

    trace_path = tmp_path / "tenants" / tenant_namespace("tenant-a") / "traces.jsonl"
    trace = json.loads(trace_path.read_text())

    assert result["reason"] == "recorded_for_review"
    assert trace["prompt_redacted"] is True
    assert "prompt" not in trace
    assert secret_prompt not in trace_path.read_text()
    assert not (tmp_path / "queue.jsonl").exists()


def test_team_mode_does_not_enqueue_redacted_prompt_or_verifier(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)
    secret_prompt = "private customer task details"
    secret_verifier = "private/path/test_customer_case.py"
    queue_path = tmp_path / "queue.jsonl"
    trace_path = tmp_path / "traces.jsonl"
    service = FlywheelService(
        FlywheelOrchestrator(curriculum_queue_path=queue_path),
        run_cycles=False,
        trace_store_path=trace_path,
    )

    result = service.record_failure({
        "source_plane": "plane-5-verified-harness-security-os",
        "category": "customer_repair_failure",
        "prompt": secret_prompt,
        "verifier_check": secret_verifier,
        "observed_pass_rate": 0.45,
    }, tenant_id="tenant-a")

    assert result["reason"] == "recorded_for_review"
    assert not queue_path.exists()
    from services.common.tenant_assertion import tenant_namespace

    tenant_dir = tmp_path / "tenants" / tenant_namespace("tenant-a")
    persisted = (tenant_dir / "traces.jsonl").read_text()
    assert secret_prompt not in persisted
    assert secret_verifier not in persisted
    trace = json.loads(persisted)
    assert trace["prompt_redacted"] is True
    assert trace["verifier_check_redacted"] is True


def test_http_cycle_endpoint_triggers_closed_loop_and_updates_health_status_metrics(tmp_path: Path) -> None:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class StubUpstream(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/metrics":
                body = b"# TYPE stub_up gauge\nstub_up 1\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length) if length > 0 else b""
            if self.path == "/api/v1/control-plane/ingest/prometheus":
                body = json.dumps({
                    "overall_health": "healthy",
                    "deploy_allowed": True,
                    "alerts": [],
                }).encode()
            elif self.path == "/v1/rlvr/lease":
                body = json.dumps({
                    "admitted": True,
                    "preempted": False,
                    "reason": "off_peak_lease_granted",
                }).encode()
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args) -> None:
            return

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), StubUpstream)
    upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    upstream_thread.start()
    upstream_base = f"http://127.0.0.1:{upstream.server_address[1]}"

    orchestrator = FlywheelOrchestrator(
        router_url=upstream_base,
        guardrails_url=upstream_base,
        control_plane_url=upstream_base,
        curriculum_queue_path=tmp_path / "queue.jsonl",
    )
    service = FlywheelService(orchestrator, run_cycles=False)
    server = create_server("127.0.0.1", 0, service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    try:
        status, _, body = _request(base + "/healthz")
        health = json.loads(body)
        assert status == 200 and health["status"] == "ok" and health["cycles_completed"] == 0

        # Empty-body POST triggers default cycle (interactive_queue_depth=0 -> lease granted)
        status, _, body = _request(base + "/v1/flywheel/cycle", "POST")
        cycle1 = json.loads(body)
        assert status == 200
        assert cycle1["cycle"] == 1
        assert cycle1["control_plane_health"] == "healthy"
        assert cycle1["deploy_allowed"] is True
        assert cycle1["rlvr_lease"]["admitted"] is True

        # Non-zero interactive queue defers RLVR lease
        status, _, body = _request(
            base + "/v1/flywheel/cycle",
            "POST",
            {"interactive_queue_depth": 3, "rlvr_batch_size": 4},
        )
        cycle2 = json.loads(body)
        assert status == 200
        assert cycle2["cycle"] == 2
        assert cycle2["rlvr_lease"]["admitted"] is False
        assert cycle2["rlvr_lease"]["preempted"] is True

        # Invalid JSON and invalid parameters are rejected with 400
        bad_json_req = urllib.request.Request(
            base + "/v1/flywheel/cycle",
            data=b"{not-json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(bad_json_req, timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
        else:
            raise AssertionError("invalid JSON must be rejected with 400")

        status, _, body = _request(
            base + "/v1/flywheel/cycle",
            "POST",
            {"interactive_queue_depth": -1},
        )
        assert status == 400 and json.loads(body)["error"] == "invalid_cycle_request"

        # Verify healthz, status, and Prometheus /metrics reflect both cycles
        status, _, body = _request(base + "/healthz")
        assert status == 200 and json.loads(body)["cycles_completed"] == 2

        status, _, body = _request(base + "/v1/flywheel/status")
        st = json.loads(body)
        assert status == 200
        assert st["cycles_completed"] == 2
        assert st["rlvr_leases_granted"] == 1
        assert st["rlvr_leases_deferred"] == 1
        assert st["curriculum_queue_depth"] == 0

        status, _, body = _request(base + "/metrics")
        metrics_text = body.decode("utf-8")
        assert status == 200
        assert "aetherstack_flywheel_cycles_total 2" in metrics_text
        assert "aetherstack_flywheel_rlvr_leases_granted_total 1" in metrics_text
        assert "aetherstack_flywheel_rlvr_leases_deferred_total 1" in metrics_text
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        upstream.shutdown()
        upstream.server_close()
        upstream_thread.join(timeout=2)


def test_http_cycle_endpoint_enforces_caller_scope_and_reports_upstream_errors(tmp_path: Path) -> None:
    workbench_token = "w" * 48
    guardrails_token = "g" * 48
    orchestrator = FlywheelOrchestrator(
        router_url="http://127.0.0.1:1",
        guardrails_url="http://127.0.0.1:1",
        control_plane_url="http://127.0.0.1:1",
        curriculum_queue_path=tmp_path / "queue.jsonl",
    )
    service = FlywheelService(
        orchestrator,
        run_cycles=False,
        service_tokens={"workbench": workbench_token, "guardrails": guardrails_token},
    )
    server = create_server("127.0.0.1", 0, service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert _request(base + "/v1/flywheel/cycle", "POST")[0] == 401
        assert _request(
            base + "/v1/flywheel/cycle",
            "POST",
            headers={"X-AetherStack-Service-Token": guardrails_token},
        )[0] == 403
        status, _, body = _request(
            base + "/v1/flywheel/cycle",
            "POST",
            headers={"X-AetherStack-Service-Token": workbench_token},
        )
        assert status == 502 and json.loads(body)["error"] == "cycle_upstream_failed"
        # Healthz stays responsive after upstream cycle error
        assert _request(base + "/healthz")[0] == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
