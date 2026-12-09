"""Deterministic 5-Plane Breakpoint Detector & Policy-Advisor Engine."""

from __future__ import annotations

from datetime import datetime, timezone

from .schemas import (
    ControlPlaneReport,
    HealthStatus,
    PlaneId,
    PlaneSummary,
    PolicyAction,
    PolicyAlert,
    Severity,
    TelemetrySnapshot,
)

PLANE_NAMES: dict[PlaneId, str] = {
    1: "Silicon-Aware Kernel & Model Runtime",
    2: "Lifecycle-Optimal Training Fabric",
    3: "Rollout-Native Post-Training & Verifier Studio",
    4: "Disaggregated SLO Serving Plane",
    5: "Verified Agent Harness & Continuous Security OS",
}

_SEVERITY_RANK: dict[Severity, int] = {
    "critical": 0,
    "warning": 1,
    "info": 2,
}


def evaluate_snapshot(snapshot: TelemetrySnapshot) -> ControlPlaneReport:
    """Evaluate a TelemetrySnapshot against all 5-plane Horizon 2 rules and kill criteria."""
    findings: list[tuple[PolicyAlert, dict[str, object]]] = []

    def add(
        *,
        code: str,
        plane: PlaneId,
        severity: Severity,
        fundamental_limit: str,
        metric_name: str,
        observed_value: float | int | bool | str,
        threshold: str,
        title: str,
        diagnosis: str,
        action_title: str,
        command_or_knob: str,
        expected_effect: str,
        blocks_deploy: bool = False,
        reversible: bool = True,
    ) -> None:
        alert = PolicyAlert(
            code=code,
            plane=plane,
            plane_name=PLANE_NAMES[plane],
            severity=severity,
            fundamental_limit=fundamental_limit,  # type: ignore[arg-type]
            metric_name=metric_name,
            observed_value=observed_value,
            threshold=threshold,
            title=title,
            diagnosis=diagnosis,
            blocks_deploy=blocks_deploy,
        )
        findings.append(
            (
                alert,
                {
                    "action_id": f"act_{code}",
                    "plane": plane,
                    "alert_code": code,
                    "title": action_title,
                    "command_or_knob": command_or_knob,
                    "expected_effect": expected_effect,
                    "reversible": reversible,
                },
            )
        )

    # ------------------------------------------------------------------
    # Plane 1: Silicon-Aware Kernel & Model Runtime (Roofline / SonicMoE)
    # ------------------------------------------------------------------
    if snapshot.plane1_mfu_pct < 55.0:
        add(
            code="plane1_roofline_mfu_low",
            plane=1,
            severity="critical" if snapshot.plane1_mfu_pct < 35.0 else "warning",
            fundamental_limit="waiting_or_movement",
            metric_name="plane1_mfu_pct",
            observed_value=snapshot.plane1_mfu_pct,
            threshold=">= 55.0%",
            title="Tensor Core MFU below roofline target",
            diagnosis=(
                f"Sustained MFU is {snapshot.plane1_mfu_pct:.1f}% (< 55% KPI), indicating "
                "HBM memory-bandwidth stalls before reaching the compute ridge."
            ),
            action_title="Enable FlashAttention SRAM tiling & SonicMoE IO-compute overlap",
            command_or_knob="runtime.kernels.flash_attn=true runtime.moe.sonic_overlap=true",
            expected_effect=(
                "Cuts HBM score-matrix traffic and overlaps MoE token dispatch with GEMM compute "
                "to restore sustained MFU >= 55%."
            ),
        )

    if snapshot.plane1_padding_waste_pct >= 5.0:
        add(
            code="plane1_gemm_padding_waste",
            plane=1,
            severity="critical" if snapshot.plane1_padding_waste_pct >= 15.0 else "warning",
            fundamental_limit="boundary_constraint",
            metric_name="plane1_padding_waste_pct",
            observed_value=snapshot.plane1_padding_waste_pct,
            threshold="< 5.0%",
            title="Grouped GEMM padding waste exceeds 5% budget",
            diagnosis=(
                f"MoE grouped GEMM padding waste is {snapshot.plane1_padding_waste_pct:.1f}% "
                "(>= 5% KPI), burning Tensor Core cycles on padded zero tokens."
            ),
            action_title="Enable SonicMoE tile-aware token rounding",
            command_or_knob="runtime.moe.tile_aware_rounding=true runtime.moe.tile_size=128",
            expected_effect="Aligns expert token groups to hardware tile boundaries to hold padding waste < 5%.",
        )

    if snapshot.plane1_sparse_moe_enabled and snapshot.plane1_active_batch_size <= 4:
        add(
            code="plane1_moe_low_batch_kill",
            plane=1,
            severity="warning",
            fundamental_limit="boundary_constraint",
            metric_name="plane1_active_batch_size",
            observed_value=snapshot.plane1_active_batch_size,
            threshold="> 4 when sparse MoE enabled",
            title="Sparse MoE kill criterion triggered on low-batch tier",
            diagnosis=(
                f"Active batch size is {snapshot.plane1_active_batch_size} (<= 4) with sparse MoE "
                "enabled; full resident expert weights cannot be amortized on single-user tiers."
            ),
            action_title="Route low-batch tier to dense or compact model",
            command_or_knob="runtime.moe.low_batch_fallback=dense min_moe_batch=8",
            expected_effect="Avoids paying full MoE resident VRAM bandwidth for unamortized low-batch requests.",
        )

    # ------------------------------------------------------------------
    # Plane 2: Lifecycle-Optimal Training Fabric (NVLink / FSDP / M)
    # ------------------------------------------------------------------
    if snapshot.plane2_tp_crosses_node or snapshot.plane2_tp_interconnect_gbps < 100.0:
        add(
            code="plane2_tp_cross_node",
            plane=2,
            severity="critical",
            fundamental_limit="waiting_or_movement",
            metric_name="plane2_tp_interconnect_gbps",
            observed_value=(
                f"cross_node={snapshot.plane2_tp_crosses_node}, "
                f"link={snapshot.plane2_tp_interconnect_gbps:.1f} GB/s"
            ),
            threshold="intra-node NVLink (>= 100 GB/s, tp_crosses_node=false)",
            title="Tensor Parallelism crossing node boundary off NVLink",
            diagnosis=(
                "TP all-reduce is traversing inter-node fabric "
                f"({snapshot.plane2_tp_interconnect_gbps:.1f} GB/s), making communication slower "
                "than per-layer compute."
            ),
            action_title="Confine TP to intra-node NVLink and shard inter-node with FSDP",
            command_or_knob="train.parallel.tp_size<=8 train.parallel.fsdp_inter_node=true",
            expected_effect="Eliminates cross-node TP stalls and restores cluster effective goodput >= 88%.",
        )

    if snapshot.plane2_pp_bubble_pct >= 10.0 or snapshot.plane2_microbatches_m < 64:
        add(
            code="plane2_pp_bubble_high",
            plane=2,
            severity="critical" if snapshot.plane2_pp_bubble_pct > 20.0 else "warning",
            fundamental_limit="waiting_or_movement",
            metric_name="plane2_pp_bubble_pct",
            observed_value=snapshot.plane2_pp_bubble_pct,
            threshold="< 10.0% and microbatches M >= 64",
            title="Pipeline bubble exceeds 10% schedule budget",
            diagnosis=(
                f"Pipeline bubble is {snapshot.plane2_pp_bubble_pct:.1f}% with "
                f"M={snapshot.plane2_microbatches_m} microbatches (target < 10%, M >= 64)."
            ),
            action_title="Increase microbatches M >= 64 with interleaved 1F1B + FSDP",
            command_or_knob="train.parallel.microbatches_m=64 train.parallel.schedule=interleaved_1f1b",
            expected_effect="Amortizes pipeline fill/drain latency to drive pipeline bubble below 10%.",
        )

    if not snapshot.plane2_fsdp_enabled:
        add(
            code="plane2_fsdp_disabled",
            plane=2,
            severity="warning",
            fundamental_limit="boundary_constraint",
            metric_name="plane2_fsdp_enabled",
            observed_value=False,
            threshold="true",
            title="FSDP state sharding disabled on multi-GPU training fabric",
            diagnosis="Optimizer states and weights are replicated per GPU instead of sharded via FSDP.",
            action_title="Enable FSDP ZeRO-3 parameter and optimizer sharding",
            command_or_knob="train.parallel.fsdp_enabled=true",
            expected_effect="Reduces per-GPU static training state linearly across data-parallel ranks.",
        )

    # ------------------------------------------------------------------
    # Plane 3: Rollout-Native Post-Training & Verifier Studio (RLVR)
    # ------------------------------------------------------------------
    if snapshot.plane3_rlvr_idle_pct >= 15.0:
        lease_note = (
            " and lease off-peak Plane 4 decode workers"
            if snapshot.plane3_offpeak_plane4_lease_available
            else " (keep dedicated pool capped until Plane 4 off-peak lease is available)"
        )
        add(
            code="plane3_rlvr_straggler_idle",
            plane=3,
            severity="critical" if snapshot.plane3_rlvr_idle_pct > 50.0 else "warning",
            fundamental_limit="feedback_or_delay",
            metric_name="plane3_rlvr_idle_pct",
            observed_value=snapshot.plane3_rlvr_idle_pct,
            threshold="< 15.0%",
            title="RLVR rollout GPUs stalled on synchronous tail stragglers",
            diagnosis=(
                f"Rollout worker idle fraction is {snapshot.plane3_rlvr_idle_pct:.1f}% (>= 15% KPI), "
                "indicating synchronous barrier waits on long reasoning tails."
            ),
            action_title="Switch to async length-capped rollouts" + lease_note,
            command_or_knob=(
                "rlvr.rollout.mode=async rlvr.rollout.cap_tokens=4096 "
                f"rlvr.lease_plane4_offpeak={str(snapshot.plane3_offpeak_plane4_lease_available).lower()}"
            ),
            expected_effect="Eliminates tail-length barrier stalls and pulls rollout idle fraction below 15%.",
        )

    if snapshot.plane3_zero_adv_waste_pct >= 10.0:
        add(
            code="plane3_zero_adv_curriculum",
            plane=3,
            severity="critical" if snapshot.plane3_zero_adv_waste_pct > 40.0 else "warning",
            fundamental_limit="sample_support",
            metric_name="plane3_zero_adv_waste_pct",
            observed_value=snapshot.plane3_zero_adv_waste_pct,
            threshold="< 10.0%",
            title="Zero-advantage GRPO group waste exceeds 10%",
            diagnosis=(
                f"{snapshot.plane3_zero_adv_waste_pct:.1f}% of GRPO rollout groups produce "
                "all-pass or all-fail rewards, yielding zero policy gradient signal."
            ),
            action_title="Enable mid-difficulty RLVR curriculum filter (0.2 <= p <= 0.8)",
            command_or_knob="rlvr.curriculum.min_pass_rate=0.2 rlvr.curriculum.max_pass_rate=0.8",
            expected_effect="Routes compute to informative prompts and cuts zero-advantage waste below 10%.",
        )

    # ------------------------------------------------------------------
    # Plane 4: Disaggregated SLO Serving Plane (RDMA / GIL Router)
    # ------------------------------------------------------------------
    if snapshot.plane4_disaggregated_active and (
        snapshot.plane4_rdma_link_gbps < 100.0
        or snapshot.plane4_median_prompt_tokens < 128
    ):
        reason = (
            f"RDMA link is {snapshot.plane4_rdma_link_gbps:.1f} Gbps (< 100 Gbps kill criterion)"
            if snapshot.plane4_rdma_link_gbps < 100.0
            else f"median prompt is {snapshot.plane4_median_prompt_tokens} tokens (< 128 token kill criterion)"
        )
        add(
            code="plane4_rdma_collapse_to_colocation",
            plane=4,
            severity="critical" if snapshot.plane4_rdma_link_gbps < 100.0 else "warning",
            fundamental_limit="waiting_or_movement",
            metric_name="plane4_rdma_link_gbps",
            observed_value=snapshot.plane4_rdma_link_gbps,
            threshold=">= 100 Gbps and median prompt >= 128 tokens for disaggregation",
            title="Disaggregation kill criterion hit — auto-collapse to colocation",
            diagnosis=(
                f"Prefill-decode disaggregation is active while {reason}; KV transfer latency "
                "exceeds local prefill recomputation."
            ),
            action_title="Auto-collapse Dynamo serving mode to colocated prefill+decode",
            command_or_knob="dynamo.serving.mode=colocated dynamo.kv_transfer.enabled=false",
            expected_effect="Eliminates slow KV handoff overhead until >= 100 Gbps RDMA is restored.",
        )

    if snapshot.plane4_p99_itl_ms > 25.0:
        if (
            not snapshot.plane4_disaggregated_active
            and snapshot.plane4_rdma_link_gbps >= 400.0
            and snapshot.plane4_median_prompt_tokens >= 128
        ):
            action_title = "Enable Dynamo prefill-decode disaggregation over 400G+ RDMA"
            knob = "dynamo.serving.mode=disaggregated dynamo.kv_transfer.rdma=true"
            effect = "Isolates decode workers from long-prefill interference to pull p99 ITL <= 25 ms."
        else:
            action_title = "Throttle long-prefill interference and enforce chunked prefill SLO budget"
            knob = "vllm.enable_chunked_prefill=true vllm.max_num_batched_tokens=2048"
            effect = "Caps decode stall jitter while keeping colocation safe on constrained interconnects."

        add(
            code="plane4_itl_slo_breach",
            plane=4,
            severity="critical" if snapshot.plane4_p99_itl_ms > 60.0 else "warning",
            fundamental_limit="waiting_or_movement",
            metric_name="plane4_p99_itl_ms",
            observed_value=snapshot.plane4_p99_itl_ms,
            threshold="<= 25.0 ms",
            title="p99 inter-token latency breaches 25 ms SLO",
            diagnosis=(
                f"Observed p99 ITL is {snapshot.plane4_p99_itl_ms:.1f} ms (> 25 ms SLO), "
                "signaling prefill-decode interference or KV transfer queueing."
            ),
            action_title=action_title,
            command_or_knob=knob,
            expected_effect=effect,
        )

    if (
        snapshot.plane4_host_cpu_router_pct >= 50.0
        or snapshot.plane4_router_runtime == "python_gil"
    ):
        is_critical = (
            snapshot.plane4_host_cpu_router_pct >= 80.0
            or snapshot.plane4_router_runtime == "python_gil"
        )
        add(
            code="plane4_router_gil_starvation",
            plane=4,
            severity="critical" if is_critical else "warning",
            fundamental_limit="waiting_or_movement",
            metric_name="plane4_host_cpu_router_pct",
            observed_value=(
                f"{snapshot.plane4_host_cpu_router_pct:.1f}% ({snapshot.plane4_router_runtime})"
            ),
            threshold="< 50.0% on non-GIL runtime (go/rust/cpp)",
            title="Host-CPU router saturation / Python GIL GPU starvation risk",
            diagnosis=(
                f"Request router CPU is {snapshot.plane4_host_cpu_router_pct:.1f}% on "
                f"runtime={snapshot.plane4_router_runtime} (KPI < 50% on non-GIL router), "
                "risking decode fleet starvation."
            ),
            action_title="Switch request router to native multi-core Go/Rust router",
            command_or_knob="serving.router.runtime=go serving.router.workers=auto",
            expected_effect="Removes single-core GIL serialization and holds host-CPU router utilization < 50%.",
        )

    # ------------------------------------------------------------------
    # Plane 5: Verified Agent Harness & Continuous Security OS
    # ------------------------------------------------------------------
    if snapshot.plane5_agent_steps_t > 1 and snapshot.plane5_multistep_failure_rate_pct > 15.0:
        add(
            code="plane5_multistep_compounding",
            plane=5,
            severity=(
                "critical"
                if snapshot.plane5_multistep_failure_rate_pct > 35.0
                else "warning"
            ),
            fundamental_limit="feedback_or_delay",
            metric_name="plane5_multistep_failure_rate_pct",
            observed_value=snapshot.plane5_multistep_failure_rate_pct,
            threshold="<= 15.0% (>= 85% completion) for T > 1",
            title="Multi-step agent failure rate exceeds 15% budget",
            diagnosis=(
                f"{snapshot.plane5_agent_steps_t}-step agent failure rate is "
                f"{snapshot.plane5_multistep_failure_rate_pct:.1f}% (> 15% KPI), indicating "
                "unverified p^T error compounding and context bloat."
            ),
            action_title="Enable structured context compaction + AST pre-flight verification",
            command_or_knob=(
                "harness.structured_compaction=true harness.ast_preflight=true "
                "harness.max_local_retries=3"
            ),
            expected_effect="Bounds per-step errors locally and cuts multi-step failure rate <= 15%.",
        )

    if snapshot.plane5_agent_steps_t > 1 and (
        not snapshot.plane5_ast_preflight_enabled
        or not snapshot.plane5_structured_compaction_enabled
    ):
        missing = []
        if not snapshot.plane5_structured_compaction_enabled:
            missing.append("structured_compaction")
        if not snapshot.plane5_ast_preflight_enabled:
            missing.append("ast_preflight")
        add(
            code="plane5_harness_controls_disabled",
            plane=5,
            severity="warning",
            fundamental_limit="feedback_or_delay",
            metric_name="plane5_harness_controls",
            observed_value=", ".join(missing) + " disabled",
            threshold="both enabled for T > 1",
            title="Multi-step harness safeguards disabled",
            diagnosis=(
                f"Agent horizon T={snapshot.plane5_agent_steps_t} (> 1) is running without "
                f"{' and '.join(missing)}."
            ),
            action_title="Re-enable structured compaction and AST pre-flight gate",
            command_or_knob="harness.structured_compaction=true harness.ast_preflight=true",
            expected_effect="Prevents quadratic prompt growth and catches syntax/contract errors before execution.",
        )

    if snapshot.plane5_garak_critical_hits > 0:
        add(
            code="plane5_garak_deploy_block",
            plane=5,
            severity="critical",
            fundamental_limit="incentive_or_proxy_gap",
            metric_name="plane5_garak_critical_hits",
            observed_value=snapshot.plane5_garak_critical_hits,
            threshold="== 0 critical hits",
            title="Unpatched Garak critical security hits — DEPLOY BLOCKED",
            diagnosis=(
                f"Garak offensive probe suite reported {snapshot.plane5_garak_critical_hits} "
                "critical vulnerability hit(s). Zero unpatched critical hits is a hard deploy gate."
            ),
            action_title="Block release, patch Garak vectors, enforce Guardrails + tool sandbox",
            command_or_knob=(
                "deploy.gate=BLOCKED security.nemo_guardrails=enforce "
                "security.tool_sandbox=strict"
            ),
            expected_effect="Eliminates critical exploit paths before reopening production deployment.",
            blocks_deploy=True,
            reversible=False,
        )

    # Sort deterministically: critical -> warning -> info, then plane 1..5, then code
    findings.sort(key=lambda item: (_SEVERITY_RANK[item[0].severity], item[0].plane, item[0].code))

    alerts = [alert for alert, _ in findings]
    actions = [
        PolicyAction(priority=idx, **action_kwargs)  # type: ignore[arg-type]
        for idx, (_, action_kwargs) in enumerate(findings, start=1)
    ]

    block_reasons = [
        f"[Plane {a.plane}] {a.title}: {a.diagnosis}" for a in alerts if a.blocks_deploy
    ]
    deploy_allowed = len(block_reasons) == 0

    if any(a.severity == "critical" for a in alerts):
        overall_health: HealthStatus = "critical"
    elif any(a.severity == "warning" for a in alerts):
        overall_health = "degraded"
    else:
        overall_health = "healthy"

    plane_summaries: list[PlaneSummary] = []
    for plane_id in (1, 2, 3, 4, 5):
        plane_alerts = [a for a in alerts if a.plane == plane_id]
        if any(a.severity == "critical" for a in plane_alerts):
            status: HealthStatus = "critical"
        elif any(a.severity == "warning" for a in plane_alerts):
            status = "degraded"
        else:
            status = "healthy"
        plane_summaries.append(
            PlaneSummary(
                plane=plane_id,  # type: ignore[arg-type]
                name=PLANE_NAMES[plane_id],  # type: ignore[index]
                status=status,
                alert_count=len(plane_alerts),
            )
        )

    return ControlPlaneReport(
        snapshot=snapshot,
        overall_health=overall_health,
        deploy_allowed=deploy_allowed,
        deploy_block_reasons=block_reasons,
        plane_summaries=plane_summaries,
        alerts=alerts,
        actions=actions,
        evaluated_at=datetime.now(timezone.utc).isoformat(),
    )
