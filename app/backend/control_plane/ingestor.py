"""Stdlib-only Prometheus/OpenMetrics text parser and structured JSON event ingestor."""

from __future__ import annotations

import math
import re
from typing import Any

from .schemas import TelemetrySnapshot

_LINE_RE = re.compile(
    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)"
    r"(?:\{([^}]*)\})?"
    r"\s+([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|[Nn][Aa][Nn]|[+-]?[Ii][Nn][Ff])"
    r"(?:\s+\d+(?:\.\d+)?)?$"
)
_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:\\.|[^"\\])*)"')

_METRIC_TO_FIELD: dict[str, str] = {
    # Plane 1: Silicon-Aware Kernel & Model Runtime
    "aetherstack_plane1_mfu_pct": "plane1_mfu_pct",
    "gpu_mfu_pct": "plane1_mfu_pct",
    "aetherstack_plane1_padding_waste_pct": "plane1_padding_waste_pct",
    "moe_gemm_padding_waste_pct": "plane1_padding_waste_pct",
    "aetherstack_plane1_active_batch_size": "plane1_active_batch_size",
    "vllm_num_requests_running": "plane1_active_batch_size",
    "aetherstack_plane1_sparse_moe_enabled": "plane1_sparse_moe_enabled",
    # Plane 2: Lifecycle-Optimal Training Fabric
    "aetherstack_plane2_tp_crosses_node": "plane2_tp_crosses_node",
    "training_tp_crosses_node": "plane2_tp_crosses_node",
    "aetherstack_plane2_tp_interconnect_gbps": "plane2_tp_interconnect_gbps",
    "training_tp_interconnect_gbps": "plane2_tp_interconnect_gbps",
    "aetherstack_plane2_pp_bubble_pct": "plane2_pp_bubble_pct",
    "training_pp_bubble_pct": "plane2_pp_bubble_pct",
    "aetherstack_plane2_microbatches_m": "plane2_microbatches_m",
    "training_microbatches_m": "plane2_microbatches_m",
    "aetherstack_plane2_fsdp_enabled": "plane2_fsdp_enabled",
    # Plane 3: Rollout-Native Post-Training & Verifier Studio
    "aetherstack_plane3_rlvr_idle_pct": "plane3_rlvr_idle_pct",
    "rlvr_rollout_idle_pct": "plane3_rlvr_idle_pct",
    "aetherstack_plane3_zero_adv_waste_pct": "plane3_zero_adv_waste_pct",
    "rlvr_zero_advantage_waste_pct": "plane3_zero_adv_waste_pct",
    "aetherstack_plane3_offpeak_plane4_lease_available": "plane3_offpeak_plane4_lease_available",
    # Plane 4: Disaggregated SLO Serving Plane
    "aetherstack_plane4_p99_itl_ms": "plane4_p99_itl_ms",
    "vllm_p99_itl_ms": "plane4_p99_itl_ms",
    "dynamo_p99_itl_ms": "plane4_p99_itl_ms",
    "aetherstack_plane4_rdma_link_gbps": "plane4_rdma_link_gbps",
    "dynamo_rdma_link_gbps": "plane4_rdma_link_gbps",
    "aetherstack_plane4_median_prompt_tokens": "plane4_median_prompt_tokens",
    "vllm_median_prompt_tokens": "plane4_median_prompt_tokens",
    "aetherstack_plane4_disaggregated_active": "plane4_disaggregated_active",
    "dynamo_disaggregated_active": "plane4_disaggregated_active",
    "aetherstack_plane4_host_cpu_router_pct": "plane4_host_cpu_router_pct",
    "router_host_cpu_pct": "plane4_host_cpu_router_pct",
    "go_router_host_cpu_pct": "plane4_host_cpu_router_pct",
    # Plane 5: Verified Agent Harness & Continuous Security OS
    "aetherstack_plane5_multistep_failure_rate_pct": "plane5_multistep_failure_rate_pct",
    "agent_multistep_failure_rate_pct": "plane5_multistep_failure_rate_pct",
    "aetherstack_plane5_agent_steps_t": "plane5_agent_steps_t",
    "aetherstack_plane5_garak_critical_hits": "plane5_garak_critical_hits",
    "aetherstack_garak_critical_hits": "plane5_garak_critical_hits",
    "garak_critical_hits_total": "plane5_garak_critical_hits",
    "garak_critical_hits": "plane5_garak_critical_hits",
    "aetherstack_plane5_ast_preflight_enabled": "plane5_ast_preflight_enabled",
    "aetherstack_plane5_structured_compaction_enabled": "plane5_structured_compaction_enabled",
}

_BOOL_FIELDS = {
    "plane1_sparse_moe_enabled",
    "plane2_tp_crosses_node",
    "plane2_fsdp_enabled",
    "plane3_offpeak_plane4_lease_available",
    "plane4_disaggregated_active",
    "plane5_ast_preflight_enabled",
    "plane5_structured_compaction_enabled",
}

_INT_FIELDS = {
    "plane1_active_batch_size",
    "plane2_microbatches_m",
    "plane4_median_prompt_tokens",
    "plane5_agent_steps_t",
    "plane5_garak_critical_hits",
}

_VALID_RUNTIMES = {"rust", "go", "cpp", "python_gil"}


def _parse_labels(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    labels: dict[str, str] = {}
    for match in _LABEL_RE.finditer(raw):
        key, val = match.group(1), match.group(2)
        labels[key] = val.replace(r'\"', '"').replace(r"\\", "\\")
    return labels


def _coerce_value(field: str, value: float) -> Any:
    if field in _BOOL_FIELDS:
        return value != 0.0
    if field in _INT_FIELDS:
        return int(round(value))
    return float(value)


def parse_prometheus_text(
    payload: str, base: TelemetrySnapshot | None = None
) -> TelemetrySnapshot:
    """Parse Prometheus/OpenMetrics exposition text into a validated TelemetrySnapshot."""
    if not payload or not payload.strip():
        raise ValueError("Empty Prometheus payload.")

    updates: dict[str, Any] = (base or TelemetrySnapshot()).model_dump()
    updates["source"] = "prometheus"
    matched_metrics = 0

    for lineno, raw_line in enumerate(payload.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _LINE_RE.match(line)
        if not match:
            raise ValueError(
                f"Malformed Prometheus metric on line {lineno}: {line!r}"
            )
        metric_name, raw_labels, raw_value = match.groups()
        numeric = float(raw_value)
        if math.isnan(numeric) or math.isinf(numeric):
            raise ValueError(
                f"Non-finite metric value on line {lineno} for {metric_name}"
            )
        labels = _parse_labels(raw_labels)

        if "snapshot_id" in labels and labels["snapshot_id"]:
            updates["snapshot_id"] = labels["snapshot_id"]

        field = _METRIC_TO_FIELD.get(metric_name)
        if field is not None:
            updates[field] = _coerce_value(field, numeric)
            matched_metrics += 1
            if field == "plane4_host_cpu_router_pct":
                runtime = labels.get("runtime")
                if runtime in _VALID_RUNTIMES:
                    updates["plane4_router_runtime"] = runtime
        elif metric_name == "aetherstack_plane4_router_info":
            runtime = labels.get("runtime")
            if runtime in _VALID_RUNTIMES:
                updates["plane4_router_runtime"] = runtime
                matched_metrics += 1

    if matched_metrics == 0:
        raise ValueError(
            "No recognized 5-plane telemetry metrics found in Prometheus payload."
        )

    return TelemetrySnapshot.model_validate(updates)


def ingest_structured_event(
    event: dict[str, Any], base: TelemetrySnapshot | None = None
) -> TelemetrySnapshot:
    """Ingest a structured JSON report from vLLM, Dynamo, Go-router, Garak, or RLVR."""
    if not isinstance(event, dict) or not event:
        raise ValueError("Structured event must be a non-empty JSON object.")

    updates: dict[str, Any] = (base or TelemetrySnapshot()).model_dump()
    valid_fields = set(TelemetrySnapshot.model_fields.keys())
    applied = 0

    # 1. Direct TelemetrySnapshot keys at top level
    for key, val in event.items():
        if key in valid_fields:
            updates[key] = val
            applied += 1

    # 2. Component-specific structured payloads
    vllm = event.get("vllm")
    if isinstance(vllm, dict):
        if "p99_itl_ms" in vllm:
            updates["plane4_p99_itl_ms"] = float(vllm["p99_itl_ms"])
            applied += 1
        if "median_prompt_tokens" in vllm:
            updates["plane4_median_prompt_tokens"] = int(vllm["median_prompt_tokens"])
            applied += 1
        if "active_batch_size" in vllm:
            updates["plane1_active_batch_size"] = int(vllm["active_batch_size"])
            applied += 1
        if "mfu_pct" in vllm:
            updates["plane1_mfu_pct"] = float(vllm["mfu_pct"])
            applied += 1
        if "padding_waste_pct" in vllm:
            updates["plane1_padding_waste_pct"] = float(vllm["padding_waste_pct"])
            applied += 1

    dynamo = event.get("dynamo")
    if isinstance(dynamo, dict):
        if "rdma_link_gbps" in dynamo:
            updates["plane4_rdma_link_gbps"] = float(dynamo["rdma_link_gbps"])
            applied += 1
        if "disaggregated_active" in dynamo:
            updates["plane4_disaggregated_active"] = bool(dynamo["disaggregated_active"])
            applied += 1
        if "p99_itl_ms" in dynamo:
            updates["plane4_p99_itl_ms"] = float(dynamo["p99_itl_ms"])
            applied += 1

    router_evt = event.get("go_router") or event.get("router")
    if isinstance(router_evt, dict):
        if "host_cpu_pct" in router_evt:
            updates["plane4_host_cpu_router_pct"] = float(router_evt["host_cpu_pct"])
            applied += 1
        if router_evt.get("runtime") in _VALID_RUNTIMES:
            updates["plane4_router_runtime"] = router_evt["runtime"]
            applied += 1

    garak = event.get("garak")
    if isinstance(garak, dict):
        if "critical_hits" in garak:
            updates["plane5_garak_critical_hits"] = int(garak["critical_hits"])
            applied += 1

    harness = event.get("harness")
    if isinstance(harness, dict):
        if "multistep_failure_rate_pct" in harness:
            updates["plane5_multistep_failure_rate_pct"] = float(
                harness["multistep_failure_rate_pct"]
            )
            applied += 1
        if "agent_steps_t" in harness:
            updates["plane5_agent_steps_t"] = int(harness["agent_steps_t"])
            applied += 1
        if "ast_preflight_enabled" in harness:
            updates["plane5_ast_preflight_enabled"] = bool(
                harness["ast_preflight_enabled"]
            )
            applied += 1
        if "structured_compaction_enabled" in harness:
            updates["plane5_structured_compaction_enabled"] = bool(
                harness["structured_compaction_enabled"]
            )
            applied += 1

    rlvr = event.get("rlvr")
    if isinstance(rlvr, dict):
        if "idle_pct" in rlvr:
            updates["plane3_rlvr_idle_pct"] = float(rlvr["idle_pct"])
            applied += 1
        if "zero_adv_waste_pct" in rlvr:
            updates["plane3_zero_adv_waste_pct"] = float(rlvr["zero_adv_waste_pct"])
            applied += 1
        if "offpeak_plane4_lease_available" in rlvr:
            updates["plane3_offpeak_plane4_lease_available"] = bool(
                rlvr["offpeak_plane4_lease_available"]
            )
            applied += 1

    training = event.get("training")
    if isinstance(training, dict):
        if "tp_crosses_node" in training:
            updates["plane2_tp_crosses_node"] = bool(training["tp_crosses_node"])
            applied += 1
        if "tp_interconnect_gbps" in training:
            updates["plane2_tp_interconnect_gbps"] = float(
                training["tp_interconnect_gbps"]
            )
            applied += 1
        if "pp_bubble_pct" in training:
            updates["plane2_pp_bubble_pct"] = float(training["pp_bubble_pct"])
            applied += 1
        if "microbatches_m" in training:
            updates["plane2_microbatches_m"] = int(training["microbatches_m"])
            applied += 1
        if "fsdp_enabled" in training:
            updates["plane2_fsdp_enabled"] = bool(training["fsdp_enabled"])
            applied += 1

    if applied == 0:
        raise ValueError("Structured event contained no recognized telemetry fields.")

    if "source" not in event:
        updates["source"] = "json_event"

    return TelemetrySnapshot.model_validate(updates)
