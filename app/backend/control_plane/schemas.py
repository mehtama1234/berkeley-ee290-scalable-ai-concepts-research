"""Pydantic v2 schemas for the 5-Plane Control Plane & Policy Advisor."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FundamentalLimit = Literal[
    "information",
    "waiting_or_movement",
    "feedback_or_delay",
    "sample_support",
    "boundary_constraint",
    "incentive_or_proxy_gap",
]
Severity = Literal["critical", "warning", "info"]
HealthStatus = Literal["healthy", "degraded", "critical"]
PlaneId = Literal[1, 2, 3, 4, 5]
RouterRuntime = Literal["rust", "go", "cpp", "python_gil"]


class TelemetrySnapshot(BaseModel):
    """Normalized 5-plane telemetry snapshot."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(default="live-snapshot")
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    source: str = Field(default="prometheus")

    # Plane 1: Silicon-Aware Kernel & Model Runtime
    plane1_mfu_pct: float = Field(default=62.0, ge=0.0, le=100.0)
    plane1_padding_waste_pct: float = Field(default=3.2, ge=0.0, le=100.0)
    plane1_active_batch_size: int = Field(default=64, ge=1)
    plane1_sparse_moe_enabled: bool = Field(default=True)

    # Plane 2: Lifecycle-Optimal Training Fabric
    plane2_tp_crosses_node: bool = Field(default=False)
    plane2_tp_interconnect_gbps: float = Field(default=450.0, gt=0.0)
    plane2_pp_bubble_pct: float = Field(default=7.5, ge=0.0, le=100.0)
    plane2_microbatches_m: int = Field(default=64, ge=1)
    plane2_fsdp_enabled: bool = Field(default=True)

    # Plane 3: Rollout-Native Post-Training & Verifier Studio
    plane3_rlvr_idle_pct: float = Field(default=11.0, ge=0.0, le=100.0)
    plane3_zero_adv_waste_pct: float = Field(default=6.5, ge=0.0, le=100.0)
    plane3_offpeak_plane4_lease_available: bool = Field(default=True)

    # Plane 4: Disaggregated SLO Serving Plane
    plane4_p99_itl_ms: float = Field(default=18.5, ge=0.0)
    plane4_rdma_link_gbps: float = Field(default=400.0, ge=0.0)
    plane4_median_prompt_tokens: int = Field(default=4096, ge=1)
    plane4_disaggregated_active: bool = Field(default=True)
    plane4_host_cpu_router_pct: float = Field(default=32.0, ge=0.0, le=100.0)
    plane4_router_runtime: RouterRuntime = Field(default="go")

    # Plane 5: Verified Agent Harness & Continuous Security OS
    plane5_multistep_failure_rate_pct: float = Field(default=11.0, ge=0.0, le=100.0)
    plane5_agent_steps_t: int = Field(default=20, ge=1)
    plane5_garak_critical_hits: int = Field(default=0, ge=0)
    plane5_ast_preflight_enabled: bool = Field(default=True)
    plane5_structured_compaction_enabled: bool = Field(default=True)


class PolicyAlert(BaseModel):
    """A detected breakpoint or kill-criterion violation on one of the 5 planes."""

    code: str
    plane: PlaneId
    plane_name: str
    severity: Severity
    fundamental_limit: FundamentalLimit
    metric_name: str
    observed_value: float | int | bool | str
    threshold: str
    title: str
    diagnosis: str
    blocks_deploy: bool = False


class PolicyAction(BaseModel):
    """Concrete, ranked remediation action tied to a detected PolicyAlert."""

    action_id: str
    plane: PlaneId
    priority: int = Field(ge=1)
    alert_code: str
    title: str
    command_or_knob: str
    expected_effect: str
    reversible: bool = True


class PlaneSummary(BaseModel):
    """Per-plane health rollup."""

    plane: PlaneId
    name: str
    status: HealthStatus
    alert_count: int = Field(ge=0)


class ControlPlaneReport(BaseModel):
    """Full 5-plane control plane evaluation output."""

    snapshot: TelemetrySnapshot
    overall_health: HealthStatus
    deploy_allowed: bool
    deploy_block_reasons: list[str]
    plane_summaries: list[PlaneSummary]
    alerts: list[PolicyAlert]
    actions: list[PolicyAction]
    evaluated_at: str
