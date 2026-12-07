"""Tests for closed-loop shadow-to-decision cost attribution & circuit-breaker evaluator."""
from __future__ import annotations

import copy
import math
import pytest

from app.backend.shadow_evaluator import (
    AUTHORIZATION_GATE_NAMES,
    CircuitBreakerBudget,
    PairedShadowObservation,
    ShadowEvaluationError,
    ShadowObservation,
    TokenPricing,
    bootstrap_mean_ci,
    build_shadow_decision_packet,
    compute_observation_cost,
    normal_mean_ci,
    percentile,
    tenant_namespace_sha256,
    verify_shadow_decision_packet,
    wilson_score_interval,
)

PRIMARY_PRICING = TokenPricing(prompt_usd_per_1m=2.0, completion_usd_per_1m=6.0, tool_call_usd=0.001)
CANDIDATE_PRICING = TokenPricing(prompt_usd_per_1m=1.0, completion_usd_per_1m=3.0, tool_call_usd=0.001)
DEFAULT_BUDGET = CircuitBreakerBudget(
    max_p95_ttft_ms=500.0,
    max_cost_multiplier=1.25,
    max_guardrail_block_rate=0.05,
    max_error_rate=0.05,
)


def _make_clean_pairs(count: int = 20) -> list[PairedShadowObservation]:
    pairs: list[PairedShadowObservation] = []
    for i in range(count):
        pairs.append(
            PairedShadowObservation(
                request_id=f"req-{i:03d}",
                primary=ShadowObservation(
                    status_code=200,
                    prompt_tokens=1000,
                    completion_tokens=400,
                    retry_count=0,
                    tool_calls=1,
                    ttft_ms=200.0 + i * 5.0,
                    tpot_ms=18.0 + (i % 4),
                    guardrail_blocked=False,
                ),
                candidate=ShadowObservation(
                    status_code=200,
                    prompt_tokens=1000,
                    completion_tokens=400,
                    retry_count=0,
                    tool_calls=1,
                    ttft_ms=160.0 + i * 4.0,
                    tpot_ms=14.0 + (i % 3),
                    guardrail_blocked=False,
                ),
            )
        )
    return pairs


def test_retry_and_guardrail_cost_attribution() -> None:
    # Explicit retry tokens + tool calls on a successful final attempt
    obs_retry = ShadowObservation(
        status_code=200,
        prompt_tokens=1000,
        completion_tokens=500,
        retry_count=2,
        retry_prompt_tokens=1800,
        retry_completion_tokens=200,
        tool_calls=2,
        ttft_ms=250.0,
        tpot_ms=15.0,
        guardrail_blocked=False,
    )
    breakdown = compute_observation_cost(obs_retry, PRIMARY_PRICING)
    # base: (1000*2 + 500*6)/1e6 + 2*0.001 = 0.005 + 0.002 = 0.007
    # retry: (1800*2 + 200*6)/1e6 = 0.0048
    assert math.isclose(breakdown["base_cost_usd"], 0.007, rel_tol=1e-9)
    assert math.isclose(breakdown["retry_wasted_cost_usd"], 0.0048, rel_tol=1e-9)
    assert math.isclose(breakdown["guardrail_wasted_cost_usd"], 0.0, rel_tol=1e-9)
    assert math.isclose(breakdown["total_cost_usd"], 0.0118, rel_tol=1e-9)
    assert breakdown["retry_wasted_tokens"] == 2000
    assert breakdown["total_tokens"] == 3500

    # Implicit retry token estimation when retry_prompt/completion_tokens are omitted
    obs_implicit = ShadowObservation(
        status_code=200,
        prompt_tokens=1000,
        completion_tokens=200,
        retry_count=2,
        ttft_ms=180.0,
        tpot_ms=12.0,
    )
    implicit = compute_observation_cost(obs_implicit, PRIMARY_PRICING)
    # base: (1000*2 + 200*6)/1e6 = 0.0032; 2 retries -> 2 * 0.0032 = 0.0064
    assert math.isclose(implicit["retry_wasted_cost_usd"], 0.0064, rel_tol=1e-9)
    assert math.isclose(implicit["total_cost_usd"], 0.0096, rel_tol=1e-9)
    assert implicit["wasted_tokens"] == 2400

    # Guardrail-blocked final attempt: counted as guardrail waste, NOT double-counted in total
    obs_blocked = ShadowObservation(
        status_code=403,
        prompt_tokens=1000,
        completion_tokens=100,
        retry_count=1,
        retry_prompt_tokens=1000,
        retry_completion_tokens=50,
        tool_calls=1,
        ttft_ms=120.0,
        tpot_ms=10.0,
        guardrail_blocked=True,
    )
    blocked = compute_observation_cost(obs_blocked, PRIMARY_PRICING)
    # final blocked attempt: (1000*2 + 100*6)/1e6 + 0.001 = 0.0036
    # retry: (1000*2 + 50*6)/1e6 = 0.0023
    assert math.isclose(blocked["guardrail_wasted_cost_usd"], 0.0036, rel_tol=1e-9)
    assert math.isclose(blocked["retry_wasted_cost_usd"], 0.0023, rel_tol=1e-9)
    assert math.isclose(blocked["total_cost_usd"], 0.0059, rel_tol=1e-9)
    assert math.isclose(blocked["wasted_cost_usd"], 0.0059, rel_tol=1e-9)
    assert blocked["total_tokens"] == 2150
    assert blocked["wasted_tokens"] == 2150


def test_wilson_score_intervals_and_percentiles() -> None:
    ci_zero = wilson_score_interval(0, 0)
    assert ci_zero.point == 0.0 and ci_zero.lower == 0.0 and ci_zero.upper == 1.0

    ci_half = wilson_score_interval(50, 100)
    assert math.isclose(ci_half.point, 0.5, rel_tol=1e-9)
    assert 0.40 < ci_half.lower < 0.41
    assert 0.59 < ci_half.upper < 0.60

    ci_all = wilson_score_interval(20, 20)
    assert ci_all.point == 1.0
    assert ci_all.upper == 1.0
    assert 0.80 < ci_all.lower < 0.90

    ci_none = wilson_score_interval(0, 20)
    assert ci_none.point == 0.0
    assert ci_none.lower == 0.0
    assert 0.10 < ci_none.upper < 0.20

    # Percentiles
    vals = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert math.isclose(percentile(vals, 50.0), 30.0)
    assert math.isclose(percentile(vals, 95.0), 48.0)


def test_cost_delta_normal_and_bootstrap_ci_determinism() -> None:
    deltas = [-0.0020, -0.0018, -0.0022, -0.0019, -0.0021, -0.0020, -0.0017, -0.0023]
    norm = normal_mean_ci(deltas)
    b1 = bootstrap_mean_ci(deltas, resamples=500, seed=42)
    b2 = bootstrap_mean_ci(deltas, resamples=500, seed=42)
    assert b1 == b2
    assert norm.lower < norm.point < norm.upper < 0.0
    assert b1.lower < b1.point < b1.upper < 0.0

    single = normal_mean_ci([-0.001])
    assert single.lower == single.point == single.upper == -0.001


def test_clean_shadow_packet_invariants_and_sha256_pinning() -> None:
    pairs = _make_clean_pairs(20)
    packet = build_shadow_decision_packet(
        tenant_id="tenant-alpha",
        experiment_id="exp-compact-vs-frontier-01",
        pairs=pairs,
        primary_pricing=PRIMARY_PRICING,
        candidate_pricing=CANDIDATE_PRICING,
        budget=DEFAULT_BUDGET,
    )

    # Strict false-gate and evidence-status invariants
    assert packet["evidence_status"] == "shadow_synthetic"
    assert packet["claims_allowed"] is False
    for gate in AUTHORIZATION_GATE_NAMES:
        assert packet[gate] is False
        assert packet["authorization_gates"][gate] is False

    # Tenant scoping & SHA-256 verification
    assert packet["tenant_id"] == "tenant-alpha"
    assert packet["tenant_namespace"] == tenant_namespace_sha256("tenant-alpha")
    assert len(packet["content_sha256"]) == 64
    assert verify_shadow_decision_packet(packet) is True

    # Circuit breaker clean
    cb = packet["circuit_breaker"]
    assert cb["circuit_breaker_tripped"] is False
    assert cb["rollback_recommended"] is False
    assert cb["breached_budgets"] == []
    assert packet["comparison"]["cost_multiplier"] < 1.0

    # Tampering breaks SHA-256 verification
    tampered = copy.deepcopy(packet)
    tampered["claims_allowed"] = True
    assert verify_shadow_decision_packet(tampered) is False

    tampered_metric = copy.deepcopy(packet)
    tampered_metric["pair_count"] = 999
    assert verify_shadow_decision_packet(tampered_metric) is False


def test_circuit_breaker_trips_on_each_budget_and_recovers() -> None:
    base_pairs = _make_clean_pairs(10)

    # 1. Breach max_p95_ttft_ms
    slow_pairs = [
        PairedShadowObservation(
            request_id=p.request_id,
            primary=p.primary,
            candidate=ShadowObservation(
                status_code=200,
                prompt_tokens=1000,
                completion_tokens=400,
                ttft_ms=850.0,
                tpot_ms=15.0,
            ),
        )
        for p in base_pairs
    ]
    pkt_ttft = build_shadow_decision_packet(
        tenant_id="tenant-beta",
        experiment_id="exp-ttft",
        pairs=slow_pairs,
        primary_pricing=PRIMARY_PRICING,
        candidate_pricing=CANDIDATE_PRICING,
        budget=DEFAULT_BUDGET,
    )
    assert pkt_ttft["circuit_breaker"]["circuit_breaker_tripped"] is True
    assert pkt_ttft["circuit_breaker"]["rollback_recommended"] is True
    assert pkt_ttft["circuit_breaker"]["breached_budgets"] == ["max_p95_ttft_ms"]

    # 2. Breach max_cost_multiplier via heavy retries on candidate
    retry_pairs = [
        PairedShadowObservation(
            request_id=p.request_id,
            primary=p.primary,
            candidate=ShadowObservation(
                status_code=200,
                prompt_tokens=1000,
                completion_tokens=400,
                retry_count=4,
                ttft_ms=180.0,
                tpot_ms=15.0,
            ),
        )
        for p in base_pairs
    ]
    pkt_cost = build_shadow_decision_packet(
        tenant_id="tenant-beta",
        experiment_id="exp-cost",
        pairs=retry_pairs,
        primary_pricing=PRIMARY_PRICING,
        candidate_pricing=CANDIDATE_PRICING,
        budget=DEFAULT_BUDGET,
    )
    assert pkt_cost["circuit_breaker"]["circuit_breaker_tripped"] is True
    assert "max_cost_multiplier" in pkt_cost["circuit_breaker"]["breached_budgets"]
    assert pkt_cost["candidate"]["retry_wasted_cost_usd"] > 0.0

    # 3. Breach max_guardrail_block_rate & max_error_rate simultaneously
    blocked_pairs = list(base_pairs)
    blocked_pairs[0] = PairedShadowObservation(
        request_id="req-000",
        primary=base_pairs[0].primary,
        candidate=ShadowObservation(
            status_code=403,
            prompt_tokens=1000,
            completion_tokens=100,
            ttft_ms=150.0,
            tpot_ms=12.0,
            guardrail_blocked=True,
        ),
    )
    pkt_guard = build_shadow_decision_packet(
        tenant_id="tenant-beta",
        experiment_id="exp-guard",
        pairs=blocked_pairs,
        primary_pricing=PRIMARY_PRICING,
        candidate_pricing=CANDIDATE_PRICING,
        budget=DEFAULT_BUDGET,
    )
    assert pkt_guard["circuit_breaker"]["circuit_breaker_tripped"] is True
    assert set(pkt_guard["circuit_breaker"]["breached_budgets"]) == {
        "max_guardrail_block_rate",
        "max_error_rate",
    }

    # 4. Reversible recovery on a subsequent clean window
    pkt_recovered = build_shadow_decision_packet(
        tenant_id="tenant-beta",
        experiment_id="exp-recovered",
        pairs=base_pairs,
        primary_pricing=PRIMARY_PRICING,
        candidate_pricing=CANDIDATE_PRICING,
        budget=DEFAULT_BUDGET,
    )
    assert pkt_recovered["circuit_breaker"]["circuit_breaker_tripped"] is False
    assert pkt_recovered["circuit_breaker"]["rollback_recommended"] is False
    assert pkt_recovered["circuit_breaker"]["breached_budgets"] == []


def test_validation_errors_on_bad_inputs() -> None:
    pairs = _make_clean_pairs(2)
    with pytest.raises(ShadowEvaluationError):
        build_shadow_decision_packet(
            tenant_id="bad tenant with spaces",
            experiment_id="exp-1",
            pairs=pairs,
            primary_pricing=PRIMARY_PRICING,
            candidate_pricing=CANDIDATE_PRICING,
            budget=DEFAULT_BUDGET,
        )

    with pytest.raises(ShadowEvaluationError):
        build_shadow_decision_packet(
            tenant_id="tenant-ok",
            experiment_id="exp-1",
            pairs=[],
            primary_pricing=PRIMARY_PRICING,
            candidate_pricing=CANDIDATE_PRICING,
            budget=DEFAULT_BUDGET,
        )

    dup_pairs = [pairs[0], pairs[0]]
    with pytest.raises(ShadowEvaluationError):
        build_shadow_decision_packet(
            tenant_id="tenant-ok",
            experiment_id="exp-1",
            pairs=dup_pairs,
            primary_pricing=PRIMARY_PRICING,
            candidate_pricing=CANDIDATE_PRICING,
            budget=DEFAULT_BUDGET,
        )
