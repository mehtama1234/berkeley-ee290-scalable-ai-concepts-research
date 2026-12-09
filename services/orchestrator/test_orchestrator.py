"""Tests for AetherStack Autonomous Closed-Loop Flywheel Orchestrator (Flywheels 2 & 3)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from services.orchestrator.flywheel_daemon import FlywheelOrchestrator

ROOT = Path(__file__).resolve().parent.parent.parent


def _wait_ready(url: str, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError(f"Service not ready: {url}")


def test_flywheel3_dedup_and_mid_difficulty_priority(tmp_path: Path) -> None:
    q = tmp_path / "rlvr_curriculum_queue.jsonl"
    orch = FlywheelOrchestrator(curriculum_queue_path=q)

    first = orch.enqueue_verifiable_failure(
        source_plane="plane-5-verified-harness-security-os",
        category="ast_preflight_failure",
        prompt="Fix off-by-one in binary search",
        verifier_check="pytest tests/test_bsearch.py",
        observed_pass_rate=0.45,
    )
    assert first["enqueued"] is True
    assert first["priority"] == "high_mid_band"

    dup = orch.enqueue_verifiable_failure(
        source_plane="plane-5-verified-harness-security-os",
        category="ast_preflight_failure",
        prompt="Fix off-by-one in binary search",
        verifier_check="pytest tests/test_bsearch.py",
        observed_pass_rate=0.45,
    )
    assert dup["enqueued"] is False
    assert dup["reason"] == "duplicate_sha256"

    extreme = orch.enqueue_verifiable_failure(
        source_plane="plane-5-verified-harness-security-os",
        category="garak_probe_hard",
        prompt="Adversarial encoding test",
        verifier_check="garak_probe_07",
        observed_pass_rate=0.05,
    )
    assert extreme["enqueued"] is True
    assert extreme["priority"] == "deferred_extreme_difficulty"
    assert orch.curriculum_tasks_enqueued == 2
    lines = [json.loads(l) for l in q.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 2


def test_live_autonomous_flywheel_cycle_grants_then_defers(tmp_path: Path) -> None:
    router_bin = tmp_path / "router-go"
    subprocess.run(["go", "build", "-o", str(router_bin), "."], cwd=ROOT / "services/router-go", check=True)
    procs = [
        subprocess.Popen([str(router_bin), "--addr", "127.0.0.1:19090", "--prefill-workers", "2", "--decode-workers", "2", "--rdma-gbps", "400"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
        subprocess.Popen([sys.executable, str(ROOT / "services/guardrails/sidecar.py"), "--host", "127.0.0.1", "--port", "19091"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
        subprocess.Popen([sys.executable, "-m", "uvicorn", "app.backend.main:app", "--host", "127.0.0.1", "--port", "19000"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
    ]
    try:
        _wait_ready("http://127.0.0.1:19090/healthz")
        _wait_ready("http://127.0.0.1:19091/healthz")
        _wait_ready("http://127.0.0.1:19000/api/v1/health")

        orch = FlywheelOrchestrator(
            router_url="http://127.0.0.1:19090",
            guardrails_url="http://127.0.0.1:19091",
            control_plane_url="http://127.0.0.1:19000",
            curriculum_queue_path=tmp_path / "queue.jsonl",
        )
        # Cycle 1: Healthy & off-peak -> grants RLVR lease
        c1 = orch.run_cycle(
            extra_prometheus_lines=[
                "aetherstack_plane1_mfu_pct 58.0",
                "aetherstack_plane4_p99_itl_ms 18.0",
                "aetherstack_plane4_rdma_link_gbps 400",
                "aetherstack_plane4_host_cpu_router_pct 12.0",
            ],
            interactive_queue_depth=0,
        )
        assert c1["deploy_allowed"] is True
        assert c1["rlvr_lease"]["admitted"] is True

        # Cycle 2: Garak critical hit -> blocks deploy & defers RLVR lease automatically
        c2 = orch.run_cycle(
            extra_prometheus_lines=["aetherstack_garak_critical_hits 1"],
            interactive_queue_depth=0,
        )
        assert c2["deploy_allowed"] is False
        assert c2["rlvr_lease"]["admitted"] is False
        assert orch.rlvr_leases_granted == 1
        assert orch.rlvr_leases_deferred == 1
        metrics = orch.prometheus_metrics()
        assert "aetherstack_flywheel_cycles_total 2" in metrics
        assert "aetherstack_flywheel_rlvr_leases_granted_total 1" in metrics
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
