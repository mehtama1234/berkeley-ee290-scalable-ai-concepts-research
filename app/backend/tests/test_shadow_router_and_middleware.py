"""Tests for Wave 5 Slice 1: Shadow Policy & Engine Telemetry APIRouter + Trace/Rate-Limit Middleware."""
from __future__ import annotations

import re

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.backend.main import app
from app.backend.middleware import (
    TraceAndRateLimitMiddleware,
    get_middleware_metrics,
    reset_middleware_metrics,
    reset_rate_limiter,
)
from app.backend.shadow_evaluator import (
    AUTHORIZATION_GATE_NAMES,
    verify_shadow_decision_packet,
)

TRACEPARENT_RE = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")


@pytest.fixture(autouse=True)
def _clean_middleware_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("AETHERSTACK_RATE_LIMIT_RPS", raising=False)
    monkeypatch.delenv("AETHERSTACK_RATE_LIMIT_BURST", raising=False)
    reset_rate_limiter()
    reset_middleware_metrics()
    yield
    reset_rate_limiter()
    reset_middleware_metrics()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as live:
        yield live


# ---------------------------------------------------------------------------
# 1. W3C traceparent propagation, generation, and request.state population
# ---------------------------------------------------------------------------


def test_traceparent_preserved_and_echoed(client: TestClient):
    incoming = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    response = client.get("/api/v1/health", headers={"traceparent": incoming})
    assert response.status_code == 200
    assert response.headers["traceparent"] == incoming
    assert response.headers["X-AetherStack-Trace-Id"] == "4bf92f3577b34da6a3ce929d0e0e4736"

    metrics = get_middleware_metrics()
    assert metrics["requests_total"] == 1
    assert metrics["traceparent_propagated_total"] == 1
    assert metrics["traceparent_generated_total"] == 0


def test_traceparent_minted_when_missing_or_invalid(client: TestClient):
    resp_missing = client.get("/api/v1/health")
    assert resp_missing.status_code == 200
    tp = resp_missing.headers["traceparent"]
    match = TRACEPARENT_RE.fullmatch(tp)
    assert match is not None
    assert resp_missing.headers["X-AetherStack-Trace-Id"] == match.group(1)

    # All-zero trace-id is invalid per W3C Trace Context spec and must be replaced.
    invalid_tp = "00-00000000000000000000000000000000-00f067aa0ba902b7-01"
    resp_invalid = client.get("/api/v1/health", headers={"traceparent": invalid_tp})
    assert resp_invalid.status_code == 200
    minted = resp_invalid.headers["traceparent"]
    assert minted != invalid_tp
    match2 = TRACEPARENT_RE.fullmatch(minted)
    assert match2 is not None
    assert resp_invalid.headers["X-AetherStack-Trace-Id"] == match2.group(1)

    metrics = get_middleware_metrics()
    assert metrics["traceparent_generated_total"] == 2
    assert metrics["traceparent_propagated_total"] == 0


def test_request_state_receives_trace_id_and_traceparent():
    mini = FastAPI()
    mini.add_middleware(TraceAndRateLimitMiddleware)

    @mini.get("/probe")
    def probe(request: Request):
        return {
            "trace_id": request.state.trace_id,
            "traceparent": request.state.traceparent,
        }

    with TestClient(mini) as mini_client:
        incoming = "00-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbb-01"
        resp = mini_client.get("/probe", headers={"traceparent": incoming})
        assert resp.status_code == 200
        body = resp.json()
        assert body["trace_id"] == "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        assert body["traceparent"] == incoming


# ---------------------------------------------------------------------------
# 2. Opt-in token-bucket rate limiter & middleware observability endpoint
# ---------------------------------------------------------------------------


def test_rate_limiter_disabled_by_default_allows_unlimited_traffic(client: TestClient):
    for _ in range(15):
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
    obs = client.get("/api/v1/observability/middleware")
    assert obs.status_code == 200
    assert "no-store" in obs.headers["cache-control"].lower()
    data = obs.json()
    assert data["rate_limit_rps"] == 0.0
    assert data["rate_limited_total"] == 0
    assert data["requests_total"] >= 15


def test_rate_limiter_enforces_429_with_retry_after_when_enabled(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AETHERSTACK_RATE_LIMIT_RPS", "2")
    monkeypatch.setenv("AETHERSTACK_RATE_LIMIT_BURST", "2")
    reset_rate_limiter()

    r1 = client.get("/api/v1/health")
    r2 = client.get("/api/v1/health")
    r3 = client.get("/api/v1/health")

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    assert "no-store" in r3.headers["Cache-Control"].lower()
    assert TRACEPARENT_RE.fullmatch(r3.headers["traceparent"]) is not None
    assert r3.headers["X-AetherStack-Trace-Id"] == r3.json()["trace_id"]

    metrics = get_middleware_metrics()
    assert metrics["rate_limited_total"] == 1
    assert metrics["client_errors_total"] == 1


# ---------------------------------------------------------------------------
# 3. POST /api/v1/shadow/evaluate end-to-end
# ---------------------------------------------------------------------------


def test_shadow_evaluate_retry_cost_attribution_and_circuit_breaker_trip(client: TestClient):
    payload = {
        "primary_policy_id": "vllm-colocated-fp16",
        "candidate_policy_id": "sglang-candidate-v2",
        "pricing": {
            "prompt_usd_per_1m": 2.0,
            "completion_usd_per_1m": 6.0,
            "tool_call_usd": 0.001,
        },
        "budget": {
            "max_p95_ttft_ms": 250.0,
            "max_cost_multiplier": 1.5,
            "max_guardrail_block_rate": 0.10,
            "max_error_rate": 0.10,
        },
        "observations": [
            {
                "request_id": "req-001",
                "primary": {
                    "status_code": 200,
                    "prompt_tokens": 1000,
                    "completion_tokens": 500,
                    "ttft_ms": 110.0,
                    "tpot_ms": 18.0,
                    "retry_count": 0,
                    "tool_calls": 1,
                },
                "candidate": {
                    "status_code": 200,
                    "prompt_tokens": 1000,
                    "completion_tokens": 500,
                    "ttft_ms": 320.0,
                    "tpot_ms": 22.0,
                    "retry_count": 2,
                    "tool_calls": 1,
                },
            },
            {
                "request_id": "req-002",
                "primary": {
                    "status_code": 200,
                    "prompt_tokens": 1000,
                    "completion_tokens": 500,
                    "ttft_ms": 120.0,
                    "tpot_ms": 19.0,
                    "retry_count": 0,
                    "tool_calls": 0,
                },
                "candidate": {
                    "status_code": 200,
                    "prompt_tokens": 1000,
                    "completion_tokens": 500,
                    "ttft_ms": 400.0,
                    "tpot_ms": 25.0,
                    "retry_count": 1,
                    "tool_calls": 0,
                    "guardrail_blocked": True,
                },
            },
        ],
    }

    resp = client.post("/api/v1/shadow/evaluate", json=payload)
    assert resp.status_code == 200
    assert "no-store" in resp.headers["cache-control"].lower()
    assert "X-AetherStack-Trace-Id" in resp.headers

    packet = resp.json()
    assert packet["tenant_id"] == "local"
    assert packet["experiment_id"] == "vllm-colocated-fp16__vs__sglang-candidate-v2"
    assert packet["evidence_status"] == "shadow_synthetic"
    assert packet["claims_allowed"] is False
    for gate in AUTHORIZATION_GATE_NAMES:
        assert packet[gate] is False
        assert packet["authorization_gates"][gate] is False

    # Verify SHA-256 content pinning via canonical verifier.
    assert verify_shadow_decision_packet(packet) is True

    # Retry cost attribution: candidate incurred 3 total retries -> positive retry_wasted_cost_usd.
    assert packet["primary"]["retry_wasted_cost_usd"] == 0.0
    assert packet["candidate"]["total_retries"] == 3
    assert packet["candidate"]["retry_wasted_cost_usd"] > 0.0
    assert packet["candidate"]["guardrail_wasted_cost_usd"] > 0.0
    assert packet["candidate"]["total_cost_usd"] > packet["primary"]["total_cost_usd"]

    # Circuit breaker must trip on p95 TTFT, cost multiplier, guardrail block rate, and error rate.
    cb = packet["circuit_breaker"]
    assert cb["circuit_breaker_tripped"] is True
    assert cb["rollback_recommended"] is True
    assert set(cb["breached_budgets"]) == {
        "max_p95_ttft_ms",
        "max_cost_multiplier",
        "max_guardrail_block_rate",
        "max_error_rate",
    }


def test_shadow_evaluate_rejects_tenant_spoofing_and_duplicate_ids(client: TestClient):
    spoofed_payload = {
        "tenant_id": "other-tenant",
        "primary_policy_id": "p1",
        "candidate_policy_id": "c1",
        "observations": [
            {
                "request_id": "req-1",
                "primary": {
                    "status_code": 200,
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "ttft_ms": 50.0,
                    "tpot_ms": 10.0,
                },
                "candidate": {
                    "status_code": 200,
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "ttft_ms": 50.0,
                    "tpot_ms": 10.0,
                },
            }
        ],
    }
    resp_spoof = client.post("/api/v1/shadow/evaluate", json=spoofed_payload)
    assert resp_spoof.status_code == 422

    dup_payload = {
        "primary_policy_id": "p1",
        "candidate_policy_id": "c1",
        "observations": [
            spoofed_payload["observations"][0],
            spoofed_payload["observations"][0],
        ],
    }
    resp_dup = client.post("/api/v1/shadow/evaluate", json=dup_payload)
    assert resp_dup.status_code == 422


# ---------------------------------------------------------------------------
# 4. POST /api/v1/telemetry/engine-snapshot (vLLM & SGLang)
# ---------------------------------------------------------------------------


VLLM_PRESSURE_PROMETHEUS = """
# HELP vllm:num_requests_running Number of requests currently running on GPU.
# TYPE vllm:num_requests_running gauge
vllm:num_requests_running{model_name="llama-3-70b"} 24
vllm:num_requests_waiting{model_name="llama-3-70b"} 9
vllm:gpu_cache_usage_perc{model_name="llama-3-70b"} 0.84
vllm:prefix_cache_hits{model_name="llama-3-70b"} 120
vllm:prefix_cache_queries{model_name="llama-3-70b"} 400
vllm:time_to_first_token_seconds_sum{model_name="llama-3-70b"} 65.0
vllm:time_to_first_token_seconds_count{model_name="llama-3-70b"} 100
"""

SGLANG_HEALTHY_PROMETHEUS = """
# HELP sglang:num_running_reqs Running requests
# TYPE sglang:num_running_reqs gauge
sglang:num_running_reqs{model_name="qwen-2.5-32b"} 6
sglang:num_queue_reqs{model_name="qwen-2.5-32b"} 0
sglang:token_usage{model_name="qwen-2.5-32b"} 0.42
sglang:cache_hit_rate{model_name="qwen-2.5-32b"} 0.88
sglang:time_to_first_token_seconds_sum{model_name="qwen-2.5-32b"} 12.0
sglang:time_to_first_token_seconds_count{model_name="qwen-2.5-32b"} 100
"""


def test_engine_snapshot_vllm_pressure_and_kv_handoff_boundary(client: TestClient):
    resp = client.post(
        "/api/v1/telemetry/engine-snapshot",
        json={"metrics_text": VLLM_PRESSURE_PROMETHEUS},
    )
    assert resp.status_code == 200
    assert "no-store" in resp.headers["cache-control"].lower()
    data = resp.json()
    assert data["tenant_id"] == "local"
    assert data["read_only"] is True

    snap = data["snapshot"]
    assert snap["engine_kind"] == "vllm"
    assert snap["running"] == 24
    assert snap["waiting"] == 9
    assert snap["kv_cache_utilization"] == pytest.approx(0.84)
    assert snap["prefix_cache_hit_rate"] == pytest.approx(0.30)
    assert snap["avg_ttft_ms"] == pytest.approx(650.0)

    assert data["disaggregation"]["mode"] == "disaggregated"
    assert set(data["disaggregation"]["reasons"]) == {
        "waiting_queue_pressure",
        "kv_cache_pressure",
        "ttft_slo_exceeded",
    }
    assert data["rlvr_preemption"]["preempt"] is True
    assert "interactive_waiting_queue" in data["rlvr_preemption"]["reasons"]

    # Lab 06 KV-handoff boundary: if kv_transfer_ms > prefill_ms, colocation wins.
    resp_boundary = client.post(
        "/api/v1/telemetry/engine-snapshot",
        json={
            "metrics_text": VLLM_PRESSURE_PROMETHEUS,
            "kv_transfer_ms": 80.0,
            "prefill_ms": 50.0,
        },
    )
    assert resp_boundary.status_code == 200
    assert resp_boundary.json()["disaggregation"]["mode"] == "colocated"
    assert resp_boundary.json()["disaggregation"]["reasons"] == ["kv_transfer_exceeds_prefill"]


def test_engine_snapshot_sglang_healthy_colocated(client: TestClient):
    resp = client.post(
        "/api/v1/telemetry/engine-snapshot",
        json={"metrics_text": SGLANG_HEALTHY_PROMETHEUS},
    )
    assert resp.status_code == 200
    assert "no-store" in resp.headers["cache-control"].lower()
    data = resp.json()

    snap = data["snapshot"]
    assert snap["engine_kind"] == "sglang"
    assert snap["running"] == 6
    assert snap["waiting"] == 0
    assert snap["kv_cache_utilization"] == pytest.approx(0.42)
    assert snap["prefix_cache_hit_rate"] == pytest.approx(0.88)
    assert snap["avg_ttft_ms"] == pytest.approx(120.0)

    assert data["disaggregation"]["mode"] == "colocated"
    assert data["disaggregation"]["reasons"] == ["high_prefix_cache_locality"]
    assert data["rlvr_preemption"]["preempt"] is False
    assert data["rlvr_preemption"]["reasons"] == []
