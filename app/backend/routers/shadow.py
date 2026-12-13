"""Modular FastAPI APIRouter for Live Shadow Policy Evaluation & Engine Telemetry."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..middleware import get_middleware_metrics
from ..shadow_evaluator import (
    CircuitBreakerBudget,
    PairedShadowObservation,
    ShadowEvaluationError,
    ShadowObservation,
    TokenPricing,
    build_shadow_decision_packet,
    verify_shadow_decision_packet,
)
from services.orchestrator.vllm_metrics import (
    parse_engine_metrics,
    recommend_disaggregation_mode,
    should_preempt_rlvr,
)

router = APIRouter(prefix="/api/v1", tags=["shadow-observability"])

DEFAULT_PRIMARY_PRICING = TokenPricing(
    prompt_usd_per_1m=1.0,
    completion_usd_per_1m=3.0,
    tool_call_usd=0.0,
)
DEFAULT_CANDIDATE_PRICING = TokenPricing(
    prompt_usd_per_1m=1.0,
    completion_usd_per_1m=3.0,
    tool_call_usd=0.0,
)
DEFAULT_CIRCUIT_BREAKER_BUDGET = CircuitBreakerBudget(
    max_p95_ttft_ms=500.0,
    max_cost_multiplier=1.25,
    max_guardrail_block_rate=0.05,
    max_error_rate=0.05,
)


def _resolve_tenant_id(request: Request) -> str:
    """Derive tenant_id strictly from authenticated principal (or 'local' in local mode)."""
    identity = getattr(request.state, "identity", None)
    if identity is not None and getattr(identity, "tenant_id", None):
        return str(identity.tenant_id)
    auth_config = getattr(request.app.state, "auth_config", None)
    if auth_config is not None and getattr(auth_config, "mode", "local") != "local":
        raise HTTPException(status_code=401, detail="Authentication required")
    return "local"


class TokenPricingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_usd_per_1m: float = Field(ge=0.0)
    completion_usd_per_1m: float = Field(ge=0.0)
    tool_call_usd: float = Field(default=0.0, ge=0.0)

    def to_domain(self) -> TokenPricing:
        return TokenPricing(
            prompt_usd_per_1m=self.prompt_usd_per_1m,
            completion_usd_per_1m=self.completion_usd_per_1m,
            tool_call_usd=self.tool_call_usd,
        )


class ArmPricingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary: TokenPricingInput
    candidate: TokenPricingInput


class ShadowObservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status_code: int = Field(ge=100, le=599)
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    ttft_ms: float = Field(ge=0.0)
    tpot_ms: float = Field(ge=0.0)
    retry_count: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    guardrail_blocked: bool = False
    retry_prompt_tokens: int | None = Field(default=None, ge=0)
    retry_completion_tokens: int | None = Field(default=None, ge=0)
    guardrail_blocked_prompt_tokens: int = Field(default=0, ge=0)
    guardrail_blocked_completion_tokens: int = Field(default=0, ge=0)
    pricing: TokenPricingInput | None = None

    def to_domain(self) -> ShadowObservation:
        return ShadowObservation(
            status_code=self.status_code,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            ttft_ms=self.ttft_ms,
            tpot_ms=self.tpot_ms,
            retry_count=self.retry_count,
            tool_calls=self.tool_calls,
            guardrail_blocked=self.guardrail_blocked,
            retry_prompt_tokens=self.retry_prompt_tokens,
            retry_completion_tokens=self.retry_completion_tokens,
            guardrail_blocked_prompt_tokens=self.guardrail_blocked_prompt_tokens,
            guardrail_blocked_completion_tokens=self.guardrail_blocked_completion_tokens,
            pricing=self.pricing.to_domain() if self.pricing is not None else None,
        )


class PairedShadowObservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=200)
    primary: ShadowObservationInput
    candidate: ShadowObservationInput

    def to_domain(self) -> PairedShadowObservation:
        return PairedShadowObservation(
            request_id=self.request_id,
            primary=self.primary.to_domain(),
            candidate=self.candidate.to_domain(),
        )


class CircuitBreakerBudgetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_p95_ttft_ms: float = Field(ge=0.0)
    max_cost_multiplier: float = Field(ge=0.0)
    max_guardrail_block_rate: float = Field(ge=0.0, le=1.0)
    max_error_rate: float = Field(ge=0.0, le=1.0)

    def to_domain(self) -> CircuitBreakerBudget:
        return CircuitBreakerBudget(
            max_p95_ttft_ms=self.max_p95_ttft_ms,
            max_cost_multiplier=self.max_cost_multiplier,
            max_guardrail_block_rate=self.max_guardrail_block_rate,
            max_error_rate=self.max_error_rate,
        )


class ShadowEvaluateRequest(BaseModel):
    """Typed request for live paired shadow policy evaluation.

    ``tenant_id`` is intentionally excluded (and forbidden via ``extra="forbid"``)
    so callers cannot spoof cross-tenant namespaces.
    """

    model_config = ConfigDict(extra="forbid")

    primary_policy_id: str = Field(min_length=1, max_length=200)
    candidate_policy_id: str = Field(min_length=1, max_length=200)
    observations: list[PairedShadowObservationInput] = Field(min_length=1, max_length=10_000)
    pricing: ArmPricingInput | TokenPricingInput | None = None
    budget: CircuitBreakerBudgetInput | None = None
    experiment_id: str | None = Field(default=None, min_length=1, max_length=200)
    bootstrap_resamples: int = Field(default=200, ge=10, le=5_000)
    bootstrap_seed: int = Field(default=20260417)


class EngineSnapshotRequest(BaseModel):
    """Typed request for parsing Prometheus /metrics from vLLM or SGLang."""

    model_config = ConfigDict(extra="forbid")

    metrics_text: str = Field(max_length=2 * 1024 * 1024)
    engine_kind: Literal["vllm", "sglang", "unknown"] | None = None
    label_filter: dict[str, str] | None = None
    kv_transfer_ms: float | None = Field(default=None, ge=0.0)
    prefill_ms: float | None = Field(default=None, ge=0.0)
    kv_pressure_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    waiting_queue_threshold: int = Field(default=4, ge=0)
    ttft_slo_ms: float = Field(default=500.0, ge=0.0)
    max_waiting_requests: int = Field(default=0, ge=0)
    max_kv_cache_utilization: float = Field(default=0.70, ge=0.0, le=1.0)
    max_avg_ttft_ms: float = Field(default=400.0, ge=0.0)


@router.post("/shadow/evaluate")
def evaluate_shadow_policy(request: Request, body: ShadowEvaluateRequest) -> JSONResponse:
    """Evaluate paired primary vs. candidate shadow observations in tenant scope."""
    tenant_id = _resolve_tenant_id(request)

    if isinstance(body.pricing, ArmPricingInput):
        primary_pricing = body.pricing.primary.to_domain()
        candidate_pricing = body.pricing.candidate.to_domain()
    elif isinstance(body.pricing, TokenPricingInput):
        primary_pricing = body.pricing.to_domain()
        candidate_pricing = body.pricing.to_domain()
    else:
        primary_pricing = DEFAULT_PRIMARY_PRICING
        candidate_pricing = DEFAULT_CANDIDATE_PRICING

    budget = (
        body.budget.to_domain()
        if body.budget is not None
        else DEFAULT_CIRCUIT_BREAKER_BUDGET
    )
    experiment_id = (
        body.experiment_id
        if body.experiment_id is not None
        else f"{body.primary_policy_id}__vs__{body.candidate_policy_id}"
    )

    try:
        pairs = [obs.to_domain() for obs in body.observations]
        packet = build_shadow_decision_packet(
            tenant_id=tenant_id,
            experiment_id=experiment_id,
            pairs=pairs,
            primary_pricing=primary_pricing,
            candidate_pricing=candidate_pricing,
            budget=budget,
            bootstrap_resamples=body.bootstrap_resamples,
            bootstrap_seed=body.bootstrap_seed,
        )
    except ShadowEvaluationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    if not verify_shadow_decision_packet(packet):
        raise HTTPException(status_code=500, detail="Shadow decision packet integrity check failed")

    return JSONResponse(
        status_code=200,
        content=packet,
        headers={"Cache-Control": "no-store"},
    )


@router.post("/telemetry/engine-snapshot")
def engine_telemetry_snapshot(request: Request, body: EngineSnapshotRequest) -> JSONResponse:
    """Parse raw vLLM or SGLang Prometheus text and return routing recommendations."""
    tenant_id = _resolve_tenant_id(request)
    snapshot = parse_engine_metrics(
        body.metrics_text,
        engine_kind=body.engine_kind,
        label_filter=body.label_filter,
    )
    disaggregation = recommend_disaggregation_mode(
        snapshot,
        kv_pressure_threshold=body.kv_pressure_threshold,
        waiting_queue_threshold=body.waiting_queue_threshold,
        ttft_slo_ms=body.ttft_slo_ms,
        kv_transfer_ms=body.kv_transfer_ms,
        prefill_ms=body.prefill_ms,
    )
    rlvr_preemption = should_preempt_rlvr(
        snapshot,
        max_waiting_requests=body.max_waiting_requests,
        max_kv_cache_utilization=body.max_kv_cache_utilization,
        max_avg_ttft_ms=body.max_avg_ttft_ms,
    )
    return JSONResponse(
        status_code=200,
        content={
            "tenant_id": tenant_id,
            "read_only": True,
            "snapshot": snapshot.to_dict(),
            "disaggregation": disaggregation.to_dict(),
            "rlvr_preemption": rlvr_preemption.to_dict(),
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/observability/middleware")
def observability_middleware(request: Request) -> JSONResponse:
    """Return read-only middleware request, error, and trace propagation metrics."""
    _resolve_tenant_id(request)
    return JSONResponse(
        status_code=200,
        content=get_middleware_metrics(),
        headers={"Cache-Control": "no-store"},
    )
