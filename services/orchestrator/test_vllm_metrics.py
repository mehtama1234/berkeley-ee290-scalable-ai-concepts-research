"""Tests for zero-extra-dependency vLLM/SGLang Prometheus metrics adapter."""
from __future__ import annotations

import math

from services.orchestrator.vllm_metrics import (
    EngineTelemetrySnapshot,
    parse_engine_metrics,
    parse_prometheus_text,
    recommend_disaggregation_mode,
    should_preempt_rlvr,
)

VLLM_SAMPLE_METRICS = """
# HELP vllm:num_requests_running Number of requests currently running on GPU.
# TYPE vllm:num_requests_running gauge
vllm:num_requests_running{engine="0",model_name="Qwen/Qwen2.5-72B-Instruct"} 12.0 1733600000
# HELP vllm:num_requests_waiting Number of requests waiting to be processed.
# TYPE vllm:num_requests_waiting gauge
vllm:num_requests_waiting{engine="0",model_name="Qwen/Qwen2.5-72B-Instruct"} 3.0
# HELP vllm:gpu_cache_usage_perc GPU KV-cache usage. 1 means 100 percent usage.
# TYPE vllm:gpu_cache_usage_perc gauge
vllm:gpu_cache_usage_perc{engine="0",model_name="Qwen/Qwen2.5-72B-Instruct"} 0.64
# HELP vllm:prefix_cache_hit_rate Prefix cache hit rate.
# TYPE vllm:prefix_cache_hit_rate gauge
vllm:prefix_cache_hit_rate{engine="0",model_name="Qwen/Qwen2.5-72B-Instruct"} 0.82
# HELP vllm:time_to_first_token_seconds Histogram of time to first token in seconds.
# TYPE vllm:time_to_first_token_seconds histogram
vllm:time_to_first_token_seconds_sum{engine="0",model_name="Qwen/Qwen2.5-72B-Instruct"} 24.5
vllm:time_to_first_token_seconds_count{engine="0",model_name="Qwen/Qwen2.5-72B-Instruct"} 100.0
"""

SGLANG_SAMPLE_METRICS = """
# HELP sglang:num_running_reqs The number of running requests.
# TYPE sglang:num_running_reqs gauge
sglang:num_running_reqs{model_name="meta-llama/Llama-3.1-70B-Instruct",tp_rank="0"} 8
# HELP sglang:num_queue_reqs The number of requests in the waiting queue.
# TYPE sglang:num_queue_reqs gauge
sglang:num_queue_reqs{model_name="meta-llama/Llama-3.1-70B-Instruct",tp_rank="0"} 5
# HELP sglang:token_usage The token usage.
# TYPE sglang:token_usage gauge
sglang:token_usage{model_name="meta-llama/Llama-3.1-70B-Instruct",tp_rank="0"} 0.81
# HELP sglang:cache_hit_rate The prefix cache hit rate.
# TYPE sglang:cache_hit_rate gauge
sglang:cache_hit_rate{model_name="meta-llama/Llama-3.1-70B-Instruct",tp_rank="0"} 0.45
# HELP sglang:time_to_first_token_seconds Time to first token in seconds.
# TYPE sglang:time_to_first_token_seconds histogram
sglang:time_to_first_token_seconds_sum{model_name="meta-llama/Llama-3.1-70B-Instruct"} 62.0
sglang:time_to_first_token_seconds_count{model_name="meta-llama/Llama-3.1-70B-Instruct"} 100
"""


def test_parse_vllm_prometheus_metrics() -> None:
    snap = parse_engine_metrics(VLLM_SAMPLE_METRICS)
    assert snap.engine_kind == "vllm"
    assert snap.running == 12
    assert snap.waiting == 3
    assert snap.kv_cache_utilization is not None
    assert math.isclose(snap.kv_cache_utilization, 0.64, rel_tol=1e-9)
    assert snap.prefix_cache_hit_rate is not None
    assert math.isclose(snap.prefix_cache_hit_rate, 0.82, rel_tol=1e-9)
    assert snap.avg_ttft_ms is not None
    assert math.isclose(snap.avg_ttft_ms, 245.0, rel_tol=1e-9)
    assert snap.raw_metrics_parsed == 6


def test_parse_sglang_prometheus_metrics() -> None:
    snap = parse_engine_metrics(SGLANG_SAMPLE_METRICS)
    assert snap.engine_kind == "sglang"
    assert snap.running == 8
    assert snap.waiting == 5
    assert snap.kv_cache_utilization is not None
    assert math.isclose(snap.kv_cache_utilization, 0.81, rel_tol=1e-9)
    assert snap.prefix_cache_hit_rate is not None
    assert math.isclose(snap.prefix_cache_hit_rate, 0.45, rel_tol=1e-9)
    assert snap.avg_ttft_ms is not None
    assert math.isclose(snap.avg_ttft_ms, 620.0, rel_tol=1e-9)
    assert snap.raw_metrics_parsed == 6


def test_vllm_prefix_hit_ratio_fallback_and_percentage_normalization() -> None:
    payload = """
    vllm:num_requests_running 4
    vllm:num_requests_waiting 0
    vllm:gpu_cache_usage_perc 72.5
    vllm:prefix_cache_hits 750
    vllm:prefix_cache_queries 1000
    """
    snap = parse_engine_metrics(payload)
    assert snap.engine_kind == "vllm"
    assert math.isclose(snap.kv_cache_utilization or 0.0, 0.725, rel_tol=1e-9)
    assert math.isclose(snap.prefix_cache_hit_rate or 0.0, 0.75, rel_tol=1e-9)
    assert snap.avg_ttft_ms is None


def test_prometheus_edge_cases_nan_inf_labels_and_missing_metrics() -> None:
    payload = r"""
    # Comment line with {braces}
    vllm:num_requests_running{model_name="model-\"a\"",note="a,b"} 6
    vllm:num_requests_running{model_name="model-b"} 10
    vllm:num_requests_waiting{model_name="model-\"a\""} NaN
    vllm:gpu_cache_usage_perc{model_name="model-\"a\""} +Inf
    vllm:time_to_first_token_seconds_sum{model_name="model-\"a\""} 10.0
    vllm:time_to_first_token_seconds_count{model_name="model-\"a\""} 0
    malformed line without value
    """
    all_samples = parse_prometheus_text(payload)
    # NaN, +Inf, and malformed lines are skipped
    assert len(all_samples) == 4
    assert all_samples[0].labels["model_name"] == 'model-"a"'
    assert all_samples[0].labels["note"] == "a,b"

    filtered = parse_engine_metrics(payload, label_filter={"model_name": 'model-"a"'})
    assert filtered.engine_kind == "vllm"
    assert filtered.running == 6
    assert filtered.waiting == 0
    assert filtered.kv_cache_utilization is None
    assert filtered.avg_ttft_ms is None

    empty_snap = parse_engine_metrics("# only comments\n\n")
    assert empty_snap.engine_kind == "unknown"
    assert empty_snap.running == 0
    assert empty_snap.waiting == 0
    assert empty_snap.kv_cache_utilization is None


def test_disaggregation_mode_recommendations() -> None:
    # Low load + high prefix cache hit rate -> colocated
    healthy_colocated = EngineTelemetrySnapshot(
        running=4,
        waiting=0,
        kv_cache_utilization=0.35,
        prefix_cache_hit_rate=0.88,
        avg_ttft_ms=140.0,
        engine_kind="vllm",
    )
    rec_clean = recommend_disaggregation_mode(healthy_colocated)
    assert rec_clean.mode == "colocated"
    assert "high_prefix_cache_locality" in rec_clean.reasons

    # SGLang sample has waiting=5, kv=0.81, ttft=620ms -> disaggregated
    sglang_snap = parse_engine_metrics(SGLANG_SAMPLE_METRICS)
    rec_disagg = recommend_disaggregation_mode(sglang_snap)
    assert rec_disagg.mode == "disaggregated"
    assert set(rec_disagg.reasons) == {
        "waiting_queue_pressure",
        "kv_cache_pressure",
        "ttft_slo_exceeded",
    }

    # Lab 06 KV-transfer boundary: if kv_transfer_ms > prefill_ms, colocate even under pressure
    rec_slow_link = recommend_disaggregation_mode(
        sglang_snap,
        kv_transfer_ms=420.0,
        prefill_ms=320.0,
    )
    assert rec_slow_link.mode == "colocated"
    assert rec_slow_link.reasons == ("kv_transfer_exceeds_prefill",)


def test_rlvr_preemption_thresholds() -> None:
    # Off-peak idle queue & healthy headroom -> do NOT preempt RLVR
    idle_snap = EngineTelemetrySnapshot(
        running=2,
        waiting=0,
        kv_cache_utilization=0.40,
        prefix_cache_hit_rate=0.75,
        avg_ttft_ms=180.0,
        engine_kind="vllm",
    )
    dec_allow = should_preempt_rlvr(idle_snap)
    assert dec_allow.preempt is False
    assert dec_allow.reasons == ()

    # Interactive waiting queue > 0 -> preempt RLVR
    queued_snap = EngineTelemetrySnapshot(
        running=8,
        waiting=1,
        kv_cache_utilization=0.45,
        prefix_cache_hit_rate=0.60,
        avg_ttft_ms=210.0,
        engine_kind="vllm",
    )
    dec_queue = should_preempt_rlvr(queued_snap)
    assert dec_queue.preempt is True
    assert dec_queue.reasons == ("interactive_waiting_queue",)

    # KV pressure + TTFT breach + running saturation
    hot_snap = EngineTelemetrySnapshot(
        running=32,
        waiting=0,
        kv_cache_utilization=0.78,
        prefix_cache_hit_rate=0.30,
        avg_ttft_ms=520.0,
        engine_kind="sglang",
    )
    dec_hot = should_preempt_rlvr(hot_snap, max_running_requests=24)
    assert dec_hot.preempt is True
    assert set(dec_hot.reasons) == {
        "kv_cache_pressure",
        "ttft_slo_breach",
        "running_request_saturation",
    }

    # Unknown engine telemetry fails closed by default
    unknown_snap = parse_engine_metrics("")
    dec_unknown = should_preempt_rlvr(unknown_snap)
    assert dec_unknown.preempt is True
    assert dec_unknown.reasons == ("unknown_engine_telemetry",)

    dec_unknown_open = should_preempt_rlvr(unknown_snap, fail_closed_on_unknown=False)
    assert dec_unknown_open.preempt is False
