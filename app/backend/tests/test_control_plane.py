"""Tests for Horizon 2 Track 1: Live Telemetry Ingestion, 5-Plane Detector & Policy Advisor."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.backend.control_plane import (
    ControlPlaneReport,
    TelemetrySnapshot,
    evaluate_snapshot,
    ingest_structured_event,
    parse_prometheus_text,
    router,
)
from app.backend.control_plane.router import reset_state


@pytest.fixture()
def client():
    reset_state()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as test_client:
        yield test_client
    reset_state()


def test_prometheus_parser_full_and_labels():
    payload = """
    # HELP aetherstack_plane1_mfu_pct Sustained MFU
    # TYPE aetherstack_plane1_mfu_pct gauge
    aetherstack_plane1_mfu_pct{cluster="west-1",snapshot_id="prom-01"} 4.2e1 1733200000
    moe_gemm_padding_waste_pct{tier="prod"} 9.5
    training_tp_crosses_node 1
    training_tp_interconnect_gbps 50.0
    training_pp_bubble_pct 24.0
    training_microbatches_m 16
    rlvr_rollout_idle_pct 62.5
    rlvr_zero_advantage_waste_pct 45.0
    vllm_p99_itl_ms 115.0
    dynamo_rdma_link_gbps 25.0
    dynamo_disaggregated_active 1
    router_host_cpu_pct{runtime="python_gil"} 88.2
    agent_multistep_failure_rate_pct 38.0
    garak_critical_hits_total 3
    # EOF
    """
    snap = parse_prometheus_text(payload)
    assert snap.snapshot_id == "prom-01"
    assert snap.source == "prometheus"
    assert snap.plane1_mfu_pct == pytest.approx(42.0)
    assert snap.plane1_padding_waste_pct == pytest.approx(9.5)
    assert snap.plane2_tp_crosses_node is True
    assert snap.plane2_tp_interconnect_gbps == pytest.approx(50.0)
    assert snap.plane2_pp_bubble_pct == pytest.approx(24.0)
    assert snap.plane2_microbatches_m == 16
    assert snap.plane3_rlvr_idle_pct == pytest.approx(62.5)
    assert snap.plane3_zero_adv_waste_pct == pytest.approx(45.0)
    assert snap.plane4_p99_itl_ms == pytest.approx(115.0)
    assert snap.plane4_rdma_link_gbps == pytest.approx(25.0)
    assert snap.plane4_disaggregated_active is True
    assert snap.plane4_host_cpu_router_pct == pytest.approx(88.2)
    assert snap.plane4_router_runtime == "python_gil"
    assert snap.plane5_multistep_failure_rate_pct == pytest.approx(38.0)
    assert snap.plane5_garak_critical_hits == 3


def test_prometheus_parser_rejects_invalid_inputs():
    with pytest.raises(ValueError, match="Empty"):
        parse_prometheus_text("   \n  ")
    with pytest.raises(ValueError, match="No recognized"):
        parse_prometheus_text("# only comments\nunknown_metric 42\n")
    with pytest.raises(ValueError, match="Malformed"):
        parse_prometheus_text("aetherstack_plane1_mfu_pct not_a_number")
    with pytest.raises(ValueError, match="Non-finite"):
        parse_prometheus_text("aetherstack_plane1_mfu_pct NaN")


def test_structured_json_event_ingestor():
    event = {
        "snapshot_id": "json-evt-1",
        "vllm": {"p99_itl_ms": 68.5, "mfu_pct": 48.0, "padding_waste_pct": 8.0},
        "dynamo": {"rdma_link_gbps": 40.0, "disaggregated_active": True},
        "go_router": {"host_cpu_pct": 72.0, "runtime": "go"},
        "rlvr": {"idle_pct": 55.0, "zero_adv_waste_pct": 44.0},
        "garak": {"critical_hits": 1},
    }
    snap = ingest_structured_event(event)
    assert snap.snapshot_id == "json-evt-1"
    assert snap.plane1_mfu_pct == pytest.approx(48.0)
    assert snap.plane4_p99_itl_ms == pytest.approx(68.5)
    assert snap.plane4_rdma_link_gbps == pytest.approx(40.0)
    assert snap.plane4_host_cpu_router_pct == pytest.approx(72.0)
    assert snap.plane3_rlvr_idle_pct == pytest.approx(55.0)
    assert snap.plane5_garak_critical_hits == 1


def test_healthy_baseline_has_zero_alerts_and_allows_deploy():
    report = evaluate_snapshot(TelemetrySnapshot())
    assert report.overall_health == "healthy"
    assert report.deploy_allowed is True
    assert report.alerts == []
    assert report.actions == []
    assert len(report.plane_summaries) == 5
    assert all(p.status == "healthy" and p.alert_count == 0 for p in report.plane_summaries)


def test_plane1_breakpoints_and_moe_kill_criterion():
    snap = TelemetrySnapshot(
        plane1_mfu_pct=31.0,
        plane1_padding_waste_pct=16.5,
        plane1_active_batch_size=2,
        plane1_sparse_moe_enabled=True,
    )
    report = evaluate_snapshot(snap)
    codes = {a.code for a in report.alerts}
    assert {
        "plane1_roofline_mfu_low",
        "plane1_gemm_padding_waste",
        "plane1_moe_low_batch_kill",
    } <= codes
    assert report.overall_health == "critical"
    assert report.deploy_allowed is True


def test_plane2_breakpoints_nvlink_fsdp_and_microbatches():
    snap = TelemetrySnapshot(
        plane2_tp_crosses_node=True,
        plane2_tp_interconnect_gbps=50.0,
        plane2_pp_bubble_pct=22.0,
        plane2_microbatches_m=16,
        plane2_fsdp_enabled=False,
    )
    report = evaluate_snapshot(snap)
    codes = {a.code for a in report.alerts}
    assert {
        "plane2_tp_cross_node",
        "plane2_pp_bubble_high",
        "plane2_fsdp_disabled",
    } <= codes
    assert report.plane_summaries[1].status == "critical"


def test_plane3_rlvr_idle_and_zero_advantage_waste():
    snap = TelemetrySnapshot(
        plane3_rlvr_idle_pct=68.0,
        plane3_zero_adv_waste_pct=52.0,
        plane3_offpeak_plane4_lease_available=True,
    )
    report = evaluate_snapshot(snap)
    codes = {a.code for a in report.alerts}
    assert {"plane3_rlvr_straggler_idle", "plane3_zero_adv_curriculum"} <= codes
    idle_action = next(a for a in report.actions if a.alert_code == "plane3_rlvr_straggler_idle")
    assert "Plane 4" in idle_action.title
    assert "rlvr.lease_plane4_offpeak=true" in idle_action.command_or_knob


def test_plane4_rdma_collapse_itl_and_gil_router():
    snap = TelemetrySnapshot(
        plane4_p99_itl_ms=135.0,
        plane4_rdma_link_gbps=25.0,
        plane4_disaggregated_active=True,
        plane4_host_cpu_router_pct=89.0,
        plane4_router_runtime="python_gil",
    )
    report = evaluate_snapshot(snap)
    codes = {a.code for a in report.alerts}
    assert {
        "plane4_rdma_collapse_to_colocation",
        "plane4_itl_slo_breach",
        "plane4_router_gil_starvation",
    } <= codes
    collapse_action = next(
        a for a in report.actions if a.alert_code == "plane4_rdma_collapse_to_colocation"
    )
    assert "colocated" in collapse_action.command_or_knob


def test_plane5_harness_compounding_and_garak_deploy_block():
    snap = TelemetrySnapshot(
        plane5_multistep_failure_rate_pct=42.0,
        plane5_agent_steps_t=20,
        plane5_garak_critical_hits=2,
        plane5_ast_preflight_enabled=False,
        plane5_structured_compaction_enabled=False,
    )
    report = evaluate_snapshot(snap)
    codes = {a.code for a in report.alerts}
    assert {
        "plane5_multistep_compounding",
        "plane5_harness_controls_disabled",
        "plane5_garak_deploy_block",
    } <= codes
    assert report.deploy_allowed is False
    assert len(report.deploy_block_reasons) == 1
    assert "Garak" in report.deploy_block_reasons[0]

    # Single-turn T=1 kill criterion: bypass multi-step harness alerts
    single_turn = TelemetrySnapshot(
        plane5_agent_steps_t=1,
        plane5_multistep_failure_rate_pct=25.0,
        plane5_ast_preflight_enabled=False,
        plane5_structured_compaction_enabled=False,
        plane5_garak_critical_hits=0,
    )
    single_report = evaluate_snapshot(single_turn)
    assert single_report.alerts == []
    assert single_report.deploy_allowed is True


def test_router_endpoints_and_reversible_recovery(client):
    # 1. Initial state is healthy
    initial = client.get("/api/v1/control-plane/state")
    assert initial.status_code == 200
    data = initial.json()
    assert data["overall_health"] == "healthy"
    assert data["deploy_allowed"] is True

    # 2. Ingest degraded Prometheus telemetry -> triggers alerts & blocks deploy
    degraded_prom = """
    aetherstack_plane4_p99_itl_ms{snapshot_id="incident-1"} 120.0
    aetherstack_plane4_rdma_link_gbps 25.0
    aetherstack_plane4_host_cpu_router_pct{runtime="python_gil"} 92.0
    garak_critical_hits_total 2
    """
    res = client.post(
        "/api/v1/control-plane/ingest/prometheus",
        content=degraded_prom,
        headers={"Content-Type": "text/plain; version=0.0.4"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["overall_health"] == "critical"
    assert body["deploy_allowed"] is False
    assert len(body["alerts"]) >= 4

    # State persisted
    persisted = client.get("/api/v1/control-plane/state").json()
    assert persisted["snapshot"]["snapshot_id"] == "incident-1"
    assert persisted["deploy_allowed"] is False

    # 3. POST /evaluate does NOT mutate stored state
    eval_res = client.post(
        "/api/v1/control-plane/evaluate",
        json={"snapshot_id": "ephemeral-check", "plane5_garak_critical_hits": 0},
    )
    assert eval_res.status_code == 200
    assert eval_res.json()["deploy_allowed"] is True
    still_blocked = client.get("/api/v1/control-plane/state").json()
    assert still_blocked["snapshot"]["snapshot_id"] == "incident-1"
    assert still_blocked["deploy_allowed"] is False

    # 4. Reversible recovery via Prometheus ingest clears alerts and restores deploy gate
    recovered_prom = """
    aetherstack_plane4_p99_itl_ms{snapshot_id="recovered-1"} 18.0
    aetherstack_plane4_rdma_link_gbps 400.0
    aetherstack_plane4_host_cpu_router_pct{runtime="go"} 28.0
    garak_critical_hits_total 0
    """
    rec_res = client.post(
        "/api/v1/control-plane/ingest/prometheus",
        content=recovered_prom,
        headers={"Content-Type": "text/plain"},
    )
    assert rec_res.status_code == 200
    rec_body = rec_res.json()
    assert rec_body["overall_health"] == "healthy"
    assert rec_body["deploy_allowed"] is True
    assert rec_body["alerts"] == []

    # 5. Invalid Prometheus & unknown JSON fields return 422
    assert (
        client.post(
            "/api/v1/control-plane/ingest/prometheus",
            content="invalid line without value",
            headers={"Content-Type": "text/plain"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/control-plane/evaluate",
            json={"unknown_field": 123},
        ).status_code
        == 422
    )


def test_static_demo_json_matches_schema():
    demo_path = (
        Path(__file__).resolve().parents[2]
        / "frontend"
        / "public"
        / "static-data"
        / "control-plane-demo.json"
    )
    payload = json.loads(demo_path.read_text(encoding="utf-8"))
    assert set(payload["scenarios"].keys()) == {
        "healthy_fleet",
        "gil_and_rdma_degraded",
        "rlvr_and_security_alert",
    }
    for key, entry in payload["scenarios"].items():
        report = ControlPlaneReport.model_validate(entry["report"])
        assert entry["prometheus_sample"].strip()
        if key == "healthy_fleet":
            assert report.overall_health == "healthy"
            assert report.deploy_allowed is True
        elif key == "rlvr_and_security_alert":
            assert report.deploy_allowed is False
