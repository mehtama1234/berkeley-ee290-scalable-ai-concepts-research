"""Zero-extra-dependency Prometheus /metrics adapter for vLLM and SGLang.

Parses real Prometheus exposition text payloads emitted by vLLM and SGLang
inference servers, normalizes them into a unified ``EngineTelemetrySnapshot``,
and provides deterministic disaggregation-mode recommendations and RLVR
preemption decisions aligned with AetherStack Plane 4 / Flywheel 2 thresholds.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Literal, Mapping

EngineKind = Literal["vllm", "sglang", "unknown"]
DisaggregationMode = Literal["colocated", "disaggregated"]

# Matches a Prometheus sample line:
#   metric_name{label1="val1",label2="val2"} 123.45 [optional_timestamp]
#   metric_name 123.45 [optional_timestamp]
_SAMPLE_RE = re.compile(
    r"^\s*([a-zA-Z_:][a-zA-Z0-9_:]*)\s*(?:\{([^}]*)\})?\s+([^\s]+)(?:\s+[^\s]+)?\s*$"
)
_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"((?:\\.|[^"\\])*)"')

VLLM_METRICS = {
    "running": "vllm:num_requests_running",
    "waiting": "vllm:num_requests_waiting",
    "kv_cache": "vllm:gpu_cache_usage_perc",
    "prefix_hit_rate": "vllm:prefix_cache_hit_rate",
    "prefix_hits": "vllm:prefix_cache_hits",
    "prefix_queries": "vllm:prefix_cache_queries",
    "ttft_sum": "vllm:time_to_first_token_seconds_sum",
    "ttft_count": "vllm:time_to_first_token_seconds_count",
}

SGLANG_METRICS = {
    "running": "sglang:num_running_reqs",
    "waiting": "sglang:num_queue_reqs",
    "kv_cache": "sglang:token_usage",
    "prefix_hit_rate": "sglang:cache_hit_rate",
    "ttft_sum": "sglang:time_to_first_token_seconds_sum",
    "ttft_count": "sglang:time_to_first_token_seconds_count",
}


@dataclass(frozen=True)
class PrometheusSample:
    """Single parsed Prometheus exposition sample."""

    name: str
    labels: dict[str, str]
    value: float


@dataclass(frozen=True)
class EngineTelemetrySnapshot:
    """Normalized telemetry snapshot across vLLM and SGLang engines."""

    running: int
    waiting: int
    kv_cache_utilization: float | None
    prefix_cache_hit_rate: float | None
    avg_ttft_ms: float | None
    engine_kind: EngineKind
    raw_metrics_parsed: int = 0

    def to_dict(self) -> dict[str, int | float | str | None]:
        return {
            "running": self.running,
            "waiting": self.waiting,
            "kv_cache_utilization": (
                round(self.kv_cache_utilization, 6)
                if self.kv_cache_utilization is not None
                else None
            ),
            "prefix_cache_hit_rate": (
                round(self.prefix_cache_hit_rate, 6)
                if self.prefix_cache_hit_rate is not None
                else None
            ),
            "avg_ttft_ms": (
                round(self.avg_ttft_ms, 4)
                if self.avg_ttft_ms is not None
                else None
            ),
            "engine_kind": self.engine_kind,
            "raw_metrics_parsed": self.raw_metrics_parsed,
        }


@dataclass(frozen=True)
class DisaggregationRecommendation:
    """Deterministic serving topology recommendation from live engine telemetry."""

    mode: DisaggregationMode
    reasons: tuple[str, ...]
    engine_kind: EngineKind

    def to_dict(self) -> dict[str, object]:
        return {
            "mode": self.mode,
            "reasons": list(self.reasons),
            "engine_kind": self.engine_kind,
        }


@dataclass(frozen=True)
class RlvrPreemptionDecision:
    """Deterministic Flywheel 2 decision on whether to preempt off-peak RLVR."""

    preempt: bool
    reasons: tuple[str, ...]
    engine_kind: EngineKind

    def to_dict(self) -> dict[str, object]:
        return {
            "preempt": self.preempt,
            "reasons": list(self.reasons),
            "engine_kind": self.engine_kind,
        }


def _unescape_label_value(raw: str) -> str:
    return (
        raw.replace(r"\\", "\x00")
        .replace(r"\n", "\n")
        .replace(r'\"', '"')
        .replace("\x00", "\\")
    )


def _parse_labels(label_block: str | None) -> dict[str, str]:
    if not label_block:
        return {}
    labels: dict[str, str] = {}
    for match in _LABEL_RE.finditer(label_block):
        labels[match.group(1)] = _unescape_label_value(match.group(2))
    return labels


def _parse_prometheus_float(token: str) -> float | None:
    lowered = token.strip().lower()
    if lowered in ("nan", "+nan", "-nan", "inf", "+inf", "-inf"):
        return None
    try:
        value = float(token)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


def parse_prometheus_text(
    text: str,
    *,
    label_filter: Mapping[str, str] | None = None,
) -> list[PrometheusSample]:
    """Parse Prometheus text exposition format into finite ``PrometheusSample`` rows.

    Ignores comments (``# HELP``, ``# TYPE``), blank lines, malformed lines,
    and non-finite values (``NaN``, ``+Inf``, ``-Inf``).
    """
    samples: list[PrometheusSample] = []
    if not isinstance(text, str) or not text:
        return samples

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _SAMPLE_RE.match(line)
        if not match:
            continue
        name, label_block, raw_value = match.groups()
        value = _parse_prometheus_float(raw_value)
        if value is None:
            continue
        labels = _parse_labels(label_block)
        if label_filter and any(labels.get(k) != v for k, v in label_filter.items()):
            continue
        samples.append(PrometheusSample(name=name, labels=labels, value=value))
    return samples


def _normalize_ratio(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    if value < 0.0:
        return 0.0
    if value > 1.0:
        # Handle exporters that report percentages in [0, 100] instead of [0, 1].
        value = value / 100.0
    return min(1.0, max(0.0, value))


def _sum_metric(samples: list[PrometheusSample], name: str) -> tuple[float, int]:
    values = [s.value for s in samples if s.name == name]
    return sum(values), len(values)


def _mean_metric(samples: list[PrometheusSample], name: str) -> float | None:
    values = [s.value for s in samples if s.name == name]
    if not values:
        return None
    return sum(values) / len(values)


def _detect_engine_kind(samples: list[PrometheusSample]) -> EngineKind:
    vllm_hits = sum(1 for s in samples if s.name.startswith("vllm:"))
    sglang_hits = sum(1 for s in samples if s.name.startswith("sglang:"))
    if vllm_hits > 0 and vllm_hits >= sglang_hits:
        return "vllm"
    if sglang_hits > 0:
        return "sglang"
    return "unknown"


def parse_engine_metrics(
    prometheus_text: str,
    *,
    engine_kind: EngineKind | None = None,
    label_filter: Mapping[str, str] | None = None,
) -> EngineTelemetrySnapshot:
    """Parse a vLLM or SGLang ``/metrics`` payload into an ``EngineTelemetrySnapshot``."""
    samples = parse_prometheus_text(prometheus_text, label_filter=label_filter)
    detected: EngineKind = engine_kind if engine_kind is not None else _detect_engine_kind(samples)

    if detected == "vllm":
        spec = VLLM_METRICS
    elif detected == "sglang":
        spec = SGLANG_METRICS
    else:
        return EngineTelemetrySnapshot(
            running=0,
            waiting=0,
            kv_cache_utilization=None,
            prefix_cache_hit_rate=None,
            avg_ttft_ms=None,
            engine_kind="unknown",
            raw_metrics_parsed=len(samples),
        )

    running_sum, _ = _sum_metric(samples, spec["running"])
    waiting_sum, _ = _sum_metric(samples, spec["waiting"])
    kv_util = _normalize_ratio(_mean_metric(samples, spec["kv_cache"]))

    prefix_hit = _normalize_ratio(_mean_metric(samples, spec["prefix_hit_rate"]))
    if prefix_hit is None and detected == "vllm":
        hits_sum, hits_n = _sum_metric(samples, VLLM_METRICS["prefix_hits"])
        queries_sum, queries_n = _sum_metric(samples, VLLM_METRICS["prefix_queries"])
        if hits_n > 0 and queries_n > 0 and queries_sum > 0.0:
            prefix_hit = _normalize_ratio(hits_sum / queries_sum)

    ttft_sum, ttft_sum_n = _sum_metric(samples, spec["ttft_sum"])
    ttft_count, ttft_count_n = _sum_metric(samples, spec["ttft_count"])
    if ttft_sum_n > 0 and ttft_count_n > 0 and ttft_count > 0.0 and ttft_sum >= 0.0:
        avg_ttft_ms: float | None = (ttft_sum / ttft_count) * 1000.0
    else:
        avg_ttft_ms = None

    return EngineTelemetrySnapshot(
        running=max(0, int(round(running_sum))),
        waiting=max(0, int(round(waiting_sum))),
        kv_cache_utilization=kv_util,
        prefix_cache_hit_rate=prefix_hit,
        avg_ttft_ms=avg_ttft_ms,
        engine_kind=detected,
        raw_metrics_parsed=len(samples),
    )


def recommend_disaggregation_mode(
    snapshot: EngineTelemetrySnapshot,
    *,
    kv_pressure_threshold: float = 0.75,
    waiting_queue_threshold: int = 4,
    ttft_slo_ms: float = 500.0,
    min_prefix_hit_rate_for_colocated: float = 0.80,
    kv_transfer_ms: float | None = None,
    prefill_ms: float | None = None,
) -> DisaggregationRecommendation:
    """Recommend ``colocated`` vs. ``disaggregated`` serving from engine telemetry.

    Mirrors Lab 06's KV-handoff boundary: if KV transfer latency exceeds
    prefill compute, disaggregation loses and colocation is recommended.
    Otherwise, high queue depth, TTFT SLO pressure, or KV cache pressure
    triggers prefill/decode disaggregation.
    """
    if kv_transfer_ms is not None and prefill_ms is not None and kv_transfer_ms > prefill_ms:
        return DisaggregationRecommendation(
            mode="colocated",
            reasons=("kv_transfer_exceeds_prefill",),
            engine_kind=snapshot.engine_kind,
        )

    pressure_reasons: list[str] = []
    if snapshot.waiting >= waiting_queue_threshold:
        pressure_reasons.append("waiting_queue_pressure")
    if snapshot.kv_cache_utilization is not None and snapshot.kv_cache_utilization >= kv_pressure_threshold:
        pressure_reasons.append("kv_cache_pressure")
    if snapshot.avg_ttft_ms is not None and snapshot.avg_ttft_ms > ttft_slo_ms:
        pressure_reasons.append("ttft_slo_exceeded")

    if pressure_reasons:
        return DisaggregationRecommendation(
            mode="disaggregated",
            reasons=tuple(pressure_reasons),
            engine_kind=snapshot.engine_kind,
        )

    if (
        snapshot.waiting == 0
        and snapshot.prefix_cache_hit_rate is not None
        and snapshot.prefix_cache_hit_rate >= min_prefix_hit_rate_for_colocated
    ):
        return DisaggregationRecommendation(
            mode="colocated",
            reasons=("high_prefix_cache_locality",),
            engine_kind=snapshot.engine_kind,
        )

    return DisaggregationRecommendation(
        mode="colocated",
        reasons=("within_colocated_envelope",),
        engine_kind=snapshot.engine_kind,
    )


def should_preempt_rlvr(
    snapshot: EngineTelemetrySnapshot,
    *,
    max_waiting_requests: int = 0,
    max_kv_cache_utilization: float = 0.70,
    max_avg_ttft_ms: float = 400.0,
    max_running_requests: int | None = None,
    fail_closed_on_unknown: bool = True,
) -> RlvrPreemptionDecision:
    """Decide whether Flywheel 2 must preempt or defer off-peak RLVR rollouts."""
    reasons: list[str] = []

    if fail_closed_on_unknown and snapshot.engine_kind == "unknown":
        reasons.append("unknown_engine_telemetry")
    if snapshot.waiting > max_waiting_requests:
        reasons.append("interactive_waiting_queue")
    if (
        snapshot.kv_cache_utilization is not None
        and snapshot.kv_cache_utilization >= max_kv_cache_utilization
    ):
        reasons.append("kv_cache_pressure")
    if snapshot.avg_ttft_ms is not None and snapshot.avg_ttft_ms > max_avg_ttft_ms:
        reasons.append("ttft_slo_breach")
    if max_running_requests is not None and snapshot.running > max_running_requests:
        reasons.append("running_request_saturation")

    return RlvrPreemptionDecision(
        preempt=len(reasons) > 0,
        reasons=tuple(reasons),
        engine_kind=snapshot.engine_kind,
    )
