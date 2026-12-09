"""Closed-loop shadow-to-decision cost attribution and circuit-breaker evaluator.

Pure, deterministic, tenant-scoped evaluator for paired primary vs. candidate
shadow observations. Computes full retry-attributed cost (including wasted
tokens from retries and guardrail-blocked attempts), latency percentiles
(p50, p95), Wilson score 95% confidence intervals for success rates, normal
and deterministic bootstrap 95% confidence intervals for paired cost deltas,
and reversible circuit-breaker budget checks.

Emits SHA-256 content-pinned comparison packets with ``evidence_status``
fixed to ``"shadow_synthetic"``, ``claims_allowed`` fixed to ``False``, and
all production/trial authorization gates strictly ``False``.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

WILSON_Z_95 = 1.959963984540054
SCHEMA_VERSION = 1
EVIDENCE_STATUS = "shadow_synthetic"

AUTHORIZATION_GATE_NAMES = (
    "data_rights_authorized",
    "held_out_execution_authorized",
    "production_authorized",
    "independent_custody_verified",
)


class ShadowEvaluationError(ValueError):
    """Raised when shadow evaluation inputs or tenant identifiers are invalid."""


def _validate_tenant_id(tenant_id: str) -> str:
    if (
        not isinstance(tenant_id, str)
        or not tenant_id
        or len(tenant_id) > 200
        or any(ch.isspace() for ch in tenant_id)
    ):
        raise ShadowEvaluationError("invalid tenant identifier")
    return tenant_id


def tenant_namespace_sha256(tenant_id: str) -> str:
    """Return the deterministic SHA-256 namespace digest for a tenant ID."""
    validated = _validate_tenant_id(tenant_id)
    return hashlib.sha256(validated.encode("utf-8")).hexdigest()


def _validate_non_negative_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ShadowEvaluationError(f"{field_name} must be a non-negative integer")
    return value


def _validate_non_negative_float(value: float, field_name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0.0
    ):
        raise ShadowEvaluationError(f"{field_name} must be a finite non-negative number")
    return float(value)


@dataclass(frozen=True)
class TokenPricing:
    """Unit token and tool-call pricing in USD."""

    prompt_usd_per_1m: float
    completion_usd_per_1m: float
    tool_call_usd: float = 0.0

    def __post_init__(self) -> None:
        _validate_non_negative_float(self.prompt_usd_per_1m, "prompt_usd_per_1m")
        _validate_non_negative_float(self.completion_usd_per_1m, "completion_usd_per_1m")
        _validate_non_negative_float(self.tool_call_usd, "tool_call_usd")

    def token_cost_usd(self, prompt_tokens: int, completion_tokens: int) -> float:
        return (
            (prompt_tokens * self.prompt_usd_per_1m)
            + (completion_tokens * self.completion_usd_per_1m)
        ) / 1_000_000.0

    def to_dict(self) -> dict[str, float]:
        return {
            "prompt_usd_per_1m": round(self.prompt_usd_per_1m, 8),
            "completion_usd_per_1m": round(self.completion_usd_per_1m, 8),
            "tool_call_usd": round(self.tool_call_usd, 8),
        }


@dataclass(frozen=True)
class ShadowObservation:
    """Single-arm telemetry record for one shadowed request."""

    status_code: int
    prompt_tokens: int
    completion_tokens: int
    ttft_ms: float
    tpot_ms: float
    retry_count: int = 0
    tool_calls: int = 0
    guardrail_blocked: bool = False
    retry_prompt_tokens: int | None = None
    retry_completion_tokens: int | None = None
    guardrail_blocked_prompt_tokens: int = 0
    guardrail_blocked_completion_tokens: int = 0
    pricing: TokenPricing | None = None

    def __post_init__(self) -> None:
        if isinstance(self.status_code, bool) or not isinstance(self.status_code, int) or not (100 <= self.status_code <= 599):
            raise ShadowEvaluationError("status_code must be an HTTP status integer in [100, 599]")
        _validate_non_negative_int(self.prompt_tokens, "prompt_tokens")
        _validate_non_negative_int(self.completion_tokens, "completion_tokens")
        _validate_non_negative_float(self.ttft_ms, "ttft_ms")
        _validate_non_negative_float(self.tpot_ms, "tpot_ms")
        _validate_non_negative_int(self.retry_count, "retry_count")
        _validate_non_negative_int(self.tool_calls, "tool_calls")
        if not isinstance(self.guardrail_blocked, bool):
            raise ShadowEvaluationError("guardrail_blocked must be a boolean")
        if self.retry_prompt_tokens is not None:
            _validate_non_negative_int(self.retry_prompt_tokens, "retry_prompt_tokens")
        if self.retry_completion_tokens is not None:
            _validate_non_negative_int(self.retry_completion_tokens, "retry_completion_tokens")
        _validate_non_negative_int(self.guardrail_blocked_prompt_tokens, "guardrail_blocked_prompt_tokens")
        _validate_non_negative_int(self.guardrail_blocked_completion_tokens, "guardrail_blocked_completion_tokens")

    @property
    def succeeded(self) -> bool:
        return (200 <= self.status_code < 300) and not self.guardrail_blocked

    def effective_retry_tokens(self) -> tuple[int, int]:
        """Return (wasted_retry_prompt_tokens, wasted_retry_completion_tokens)."""
        if self.retry_count == 0:
            return (
                self.retry_prompt_tokens or 0,
                self.retry_completion_tokens or 0,
            )
        prompt_wasted = (
            self.retry_prompt_tokens
            if self.retry_prompt_tokens is not None
            else self.retry_count * self.prompt_tokens
        )
        completion_wasted = (
            self.retry_completion_tokens
            if self.retry_completion_tokens is not None
            else self.retry_count * self.completion_tokens
        )
        return prompt_wasted, completion_wasted

    def effective_guardrail_wasted_tokens(self) -> tuple[int, int]:
        """Return (guardrail_wasted_prompt_tokens, guardrail_wasted_completion_tokens)."""
        if self.guardrail_blocked:
            return (
                self.prompt_tokens + self.guardrail_blocked_prompt_tokens,
                self.completion_tokens + self.guardrail_blocked_completion_tokens,
            )
        return (
            self.guardrail_blocked_prompt_tokens,
            self.guardrail_blocked_completion_tokens,
        )


@dataclass(frozen=True)
class PairedShadowObservation:
    """Paired primary and candidate observations for a single request."""

    request_id: str
    primary: ShadowObservation
    candidate: ShadowObservation

    def __post_init__(self) -> None:
        if not isinstance(self.request_id, str) or not self.request_id.strip():
            raise ShadowEvaluationError("request_id must be a non-empty string")


@dataclass(frozen=True)
class CircuitBreakerBudget:
    """Reversible circuit-breaker thresholds for candidate shadow evaluation."""

    max_p95_ttft_ms: float
    max_cost_multiplier: float
    max_guardrail_block_rate: float
    max_error_rate: float

    def __post_init__(self) -> None:
        _validate_non_negative_float(self.max_p95_ttft_ms, "max_p95_ttft_ms")
        _validate_non_negative_float(self.max_cost_multiplier, "max_cost_multiplier")
        rate_g = _validate_non_negative_float(self.max_guardrail_block_rate, "max_guardrail_block_rate")
        rate_e = _validate_non_negative_float(self.max_error_rate, "max_error_rate")
        if rate_g > 1.0:
            raise ShadowEvaluationError("max_guardrail_block_rate must be in [0.0, 1.0]")
        if rate_e > 1.0:
            raise ShadowEvaluationError("max_error_rate must be in [0.0, 1.0]")

    def to_dict(self) -> dict[str, float]:
        return {
            "max_p95_ttft_ms": round(self.max_p95_ttft_ms, 6),
            "max_cost_multiplier": round(self.max_cost_multiplier, 6),
            "max_guardrail_block_rate": round(self.max_guardrail_block_rate, 6),
            "max_error_rate": round(self.max_error_rate, 6),
        }


@dataclass(frozen=True)
class ConfidenceInterval:
    """Point estimate with lower and upper confidence bounds."""

    point: float
    lower: float
    upper: float
    level: float = 0.95

    def to_dict(self, digits: int = 6) -> dict[str, float]:
        return {
            "point": round(self.point, digits),
            "lower": round(self.lower, digits),
            "upper": round(self.upper, digits),
            "level": self.level,
        }


def wilson_score_interval(
    successes: int,
    total: int,
    z: float = WILSON_Z_95,
) -> ConfidenceInterval:
    """Compute the Wilson score confidence interval for a binomial proportion."""
    _validate_non_negative_int(successes, "successes")
    _validate_non_negative_int(total, "total")
    if successes > total:
        raise ShadowEvaluationError("successes cannot exceed total")
    if total == 0:
        return ConfidenceInterval(point=0.0, lower=0.0, upper=1.0, level=0.95)
    p_hat = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p_hat + z2 / (2.0 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1.0 - p_hat)) / total + z2 / (4.0 * total * total))) / denom
    lower = max(0.0, center - margin)
    upper = min(1.0, center + margin)
    return ConfidenceInterval(point=p_hat, lower=lower, upper=upper, level=0.95)


def percentile(values: Sequence[float], pct: float) -> float:
    """Deterministic linear-interpolation percentile on [0, 100]."""
    if not values:
        raise ShadowEvaluationError("cannot compute percentile of empty sequence")
    if not (0.0 <= pct <= 100.0):
        raise ShadowEvaluationError("percentile pct must be in [0, 100]")
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return ordered[lo]
    weight = rank - lo
    return ordered[lo] * (1.0 - weight) + ordered[hi] * weight


def compute_observation_cost(
    obs: ShadowObservation,
    default_pricing: TokenPricing,
) -> dict[str, float | int]:
    """Compute full retry- and guardrail-attributed cost for one observation.

    Returns exact cost components without double-counting guardrail-blocked
    final attempts inside ``total_cost_usd``.
    """
    pricing = obs.pricing or default_pricing
    retry_prompt, retry_completion = obs.effective_retry_tokens()
    guard_prompt, guard_completion = obs.effective_guardrail_wasted_tokens()

    base_token_cost = pricing.token_cost_usd(obs.prompt_tokens, obs.completion_tokens)
    tool_cost = obs.tool_calls * pricing.tool_call_usd
    retry_wasted_cost = pricing.token_cost_usd(retry_prompt, retry_completion)

    # Extra guardrail-blocked tokens from intermediate blocked attempts (not final attempt)
    extra_guard_cost = pricing.token_cost_usd(
        obs.guardrail_blocked_prompt_tokens,
        obs.guardrail_blocked_completion_tokens,
    )

    if obs.guardrail_blocked:
        # Final attempt itself was blocked, so its token + tool cost is guardrail waste.
        guardrail_wasted_cost = base_token_cost + tool_cost + extra_guard_cost
        total_cost = guardrail_wasted_cost + retry_wasted_cost
        wasted_tokens = (
            obs.prompt_tokens
            + obs.completion_tokens
            + obs.guardrail_blocked_prompt_tokens
            + obs.guardrail_blocked_completion_tokens
            + retry_prompt
            + retry_completion
        )
        total_tokens = wasted_tokens
    else:
        guardrail_wasted_cost = extra_guard_cost
        total_cost = base_token_cost + tool_cost + retry_wasted_cost + extra_guard_cost
        wasted_tokens = (
            retry_prompt
            + retry_completion
            + obs.guardrail_blocked_prompt_tokens
            + obs.guardrail_blocked_completion_tokens
        )
        total_tokens = obs.prompt_tokens + obs.completion_tokens + wasted_tokens

    wasted_cost = retry_wasted_cost + guardrail_wasted_cost
    return {
        "base_cost_usd": base_token_cost + tool_cost,
        "retry_wasted_cost_usd": retry_wasted_cost,
        "guardrail_wasted_cost_usd": guardrail_wasted_cost,
        "wasted_cost_usd": wasted_cost,
        "total_cost_usd": total_cost,
        "total_tokens": total_tokens,
        "wasted_tokens": wasted_tokens,
        "guardrail_wasted_tokens": guard_prompt + guard_completion,
        "retry_wasted_tokens": retry_prompt + retry_completion,
    }


def normal_mean_ci(
    deltas: Sequence[float],
    z: float = WILSON_Z_95,
) -> ConfidenceInterval:
    """Compute a two-sided normal-approximation 95% CI for paired deltas."""
    n = len(deltas)
    if n == 0:
        raise ShadowEvaluationError("deltas cannot be empty")
    mean = sum(deltas) / n
    if n == 1:
        return ConfidenceInterval(point=mean, lower=mean, upper=mean, level=0.95)
    variance = sum((d - mean) ** 2 for d in deltas) / (n - 1)
    se = math.sqrt(variance / n)
    margin = z * se
    return ConfidenceInterval(point=mean, lower=mean - margin, upper=mean + margin, level=0.95)


def bootstrap_mean_ci(
    deltas: Sequence[float],
    *,
    resamples: int = 1000,
    seed: int = 20260417,
) -> ConfidenceInterval:
    """Compute a deterministic percentile bootstrap 95% CI for paired deltas."""
    n = len(deltas)
    if n == 0:
        raise ShadowEvaluationError("deltas cannot be empty")
    if resamples < 10:
        raise ShadowEvaluationError("resamples must be at least 10")
    mean = sum(deltas) / n
    if n == 1:
        return ConfidenceInterval(point=mean, lower=mean, upper=mean, level=0.95)
    rng = random.Random(seed)
    means: list[float] = []
    for _ in range(resamples):
        sample_sum = 0.0
        for _ in range(n):
            sample_sum += deltas[rng.randrange(n)]
        means.append(sample_sum / n)
    lower = percentile(means, 2.5)
    upper = percentile(means, 97.5)
    return ConfidenceInterval(point=mean, lower=lower, upper=upper, level=0.95)


def _summarize_arm(
    observations: Sequence[ShadowObservation],
    default_pricing: TokenPricing,
) -> tuple[dict[str, Any], list[float]]:
    n = len(observations)
    costs_per_request: list[float] = []
    total_cost = 0.0
    base_cost = 0.0
    retry_wasted_cost = 0.0
    guardrail_wasted_cost = 0.0
    wasted_cost = 0.0
    total_tokens = 0
    wasted_tokens = 0
    total_retries = 0
    total_tool_calls = 0
    success_count = 0
    guardrail_block_count = 0
    error_count = 0
    ttfts: list[float] = []
    tpots: list[float] = []

    for obs in observations:
        breakdown = compute_observation_cost(obs, default_pricing)
        req_cost = float(breakdown["total_cost_usd"])
        costs_per_request.append(req_cost)
        total_cost += req_cost
        base_cost += float(breakdown["base_cost_usd"])
        retry_wasted_cost += float(breakdown["retry_wasted_cost_usd"])
        guardrail_wasted_cost += float(breakdown["guardrail_wasted_cost_usd"])
        wasted_cost += float(breakdown["wasted_cost_usd"])
        total_tokens += int(breakdown["total_tokens"])
        wasted_tokens += int(breakdown["wasted_tokens"])
        total_retries += obs.retry_count
        total_tool_calls += obs.tool_calls
        if obs.guardrail_blocked:
            guardrail_block_count += 1
        if obs.succeeded:
            success_count += 1
        else:
            error_count += 1
        ttfts.append(obs.ttft_ms)
        tpots.append(obs.tpot_ms)

    success_ci = wilson_score_interval(success_count, n)
    summary = {
        "request_count": n,
        "success_count": success_count,
        "error_count": error_count,
        "error_rate": round(error_count / n, 6),
        "guardrail_block_count": guardrail_block_count,
        "guardrail_block_rate": round(guardrail_block_count / n, 6),
        "success_rate_wilson_95": success_ci.to_dict(6),
        "total_retries": total_retries,
        "total_tool_calls": total_tool_calls,
        "total_tokens": total_tokens,
        "wasted_tokens": wasted_tokens,
        "base_cost_usd": round(base_cost, 8),
        "retry_wasted_cost_usd": round(retry_wasted_cost, 8),
        "guardrail_wasted_cost_usd": round(guardrail_wasted_cost, 8),
        "wasted_cost_usd": round(wasted_cost, 8),
        "total_cost_usd": round(total_cost, 8),
        "mean_cost_per_request_usd": round(total_cost / n, 8),
        "cost_per_successful_request_usd": (
            round(total_cost / success_count, 8) if success_count > 0 else None
        ),
        "ttft_p50_ms": round(percentile(ttfts, 50.0), 4),
        "ttft_p95_ms": round(percentile(ttfts, 95.0), 4),
        "tpot_p50_ms": round(percentile(tpots, 50.0), 4),
        "tpot_p95_ms": round(percentile(tpots, 95.0), 4),
    }
    return summary, costs_per_request


def evaluate_circuit_breaker(
    *,
    primary_summary: Mapping[str, Any],
    candidate_summary: Mapping[str, Any],
    budget: CircuitBreakerBudget,
) -> dict[str, Any]:
    """Evaluate reversible circuit-breaker budgets against candidate metrics."""
    breached: list[str] = []
    details: dict[str, dict[str, float | str | None]] = {}

    cand_p95_ttft = float(candidate_summary["ttft_p95_ms"])
    if cand_p95_ttft > budget.max_p95_ttft_ms:
        breached.append("max_p95_ttft_ms")
        details["max_p95_ttft_ms"] = {
            "observed": round(cand_p95_ttft, 4),
            "threshold": round(budget.max_p95_ttft_ms, 4),
        }

    prim_cost = float(primary_summary["total_cost_usd"])
    cand_cost = float(candidate_summary["total_cost_usd"])
    if prim_cost > 0.0:
        cost_multiplier: float | None = cand_cost / prim_cost
    elif cand_cost == 0.0:
        cost_multiplier = 1.0
    else:
        cost_multiplier = None

    if cost_multiplier is None or cost_multiplier > budget.max_cost_multiplier:
        breached.append("max_cost_multiplier")
        details["max_cost_multiplier"] = {
            "observed": round(cost_multiplier, 6) if cost_multiplier is not None else None,
            "threshold": round(budget.max_cost_multiplier, 6),
        }

    cand_guard_rate = float(candidate_summary["guardrail_block_rate"])
    if cand_guard_rate > budget.max_guardrail_block_rate:
        breached.append("max_guardrail_block_rate")
        details["max_guardrail_block_rate"] = {
            "observed": round(cand_guard_rate, 6),
            "threshold": round(budget.max_guardrail_block_rate, 6),
        }

    cand_err_rate = float(candidate_summary["error_rate"])
    if cand_err_rate > budget.max_error_rate:
        breached.append("max_error_rate")
        details["max_error_rate"] = {
            "observed": round(cand_err_rate, 6),
            "threshold": round(budget.max_error_rate, 6),
        }

    tripped = len(breached) > 0
    return {
        "circuit_breaker_tripped": tripped,
        "rollback_recommended": tripped,
        "breached_budgets": breached,
        "breach_details": details,
        "budgets": budget.to_dict(),
    }


def _canonical_sha256(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_shadow_decision_packet(
    *,
    tenant_id: str,
    experiment_id: str,
    pairs: Sequence[PairedShadowObservation],
    primary_pricing: TokenPricing,
    candidate_pricing: TokenPricing,
    budget: CircuitBreakerBudget,
    bootstrap_resamples: int = 1000,
    bootstrap_seed: int = 20260417,
) -> dict[str, Any]:
    """Evaluate paired shadow observations and emit a SHA-256 pinned decision packet.

    All evidence-status and authorization gates are strictly pinned to their
    safe non-promoted values (``evidence_status="shadow_synthetic"``,
    ``claims_allowed=False``, and all four authorization gates ``False``).
    """
    validated_tenant = _validate_tenant_id(tenant_id)
    if not isinstance(experiment_id, str) or not experiment_id.strip():
        raise ShadowEvaluationError("experiment_id must be a non-empty string")
    if not pairs:
        raise ShadowEvaluationError("pairs must contain at least one PairedShadowObservation")

    seen_ids: set[str] = set()
    primary_obs: list[ShadowObservation] = []
    candidate_obs: list[ShadowObservation] = []
    for pair in pairs:
        if pair.request_id in seen_ids:
            raise ShadowEvaluationError(f"duplicate request_id in paired observations: {pair.request_id}")
        seen_ids.add(pair.request_id)
        primary_obs.append(pair.primary)
        candidate_obs.append(pair.candidate)

    primary_summary, primary_costs = _summarize_arm(primary_obs, primary_pricing)
    candidate_summary, candidate_costs = _summarize_arm(candidate_obs, candidate_pricing)

    cost_deltas = [c - p for p, c in zip(primary_costs, candidate_costs)]
    normal_ci = normal_mean_ci(cost_deltas)
    boot_ci = bootstrap_mean_ci(
        cost_deltas,
        resamples=bootstrap_resamples,
        seed=bootstrap_seed,
    )

    prim_total = float(primary_summary["total_cost_usd"])
    cand_total = float(candidate_summary["total_cost_usd"])
    cost_multiplier = (
        round(cand_total / prim_total, 6)
        if prim_total > 0.0
        else (1.0 if cand_total == 0.0 else None)
    )

    circuit_breaker = evaluate_circuit_breaker(
        primary_summary=primary_summary,
        candidate_summary=candidate_summary,
        budget=budget,
    )

    authorization_gates = {
        "data_rights_authorized": False,
        "held_out_execution_authorized": False,
        "production_authorized": False,
        "independent_custody_verified": False,
    }

    body: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "packet_kind": "shadow_decision_comparison",
        "tenant_id": validated_tenant,
        "tenant_namespace": tenant_namespace_sha256(validated_tenant),
        "experiment_id": experiment_id.strip(),
        "pair_count": len(pairs),
        "evidence_status": EVIDENCE_STATUS,
        "claims_allowed": False,
        "data_rights_authorized": False,
        "held_out_execution_authorized": False,
        "production_authorized": False,
        "independent_custody_verified": False,
        "authorization_gates": authorization_gates,
        "pricing": {
            "primary": primary_pricing.to_dict(),
            "candidate": candidate_pricing.to_dict(),
        },
        "primary": primary_summary,
        "candidate": candidate_summary,
        "comparison": {
            "total_cost_delta_usd": round(cand_total - prim_total, 8),
            "cost_multiplier": cost_multiplier,
            "cost_delta_per_request_normal_95_usd": normal_ci.to_dict(8),
            "cost_delta_per_request_bootstrap_95_usd": boot_ci.to_dict(8),
            "success_rate_delta": round(
                candidate_summary["success_rate_wilson_95"]["point"]
                - primary_summary["success_rate_wilson_95"]["point"],
                6,
            ),
            "ttft_p95_delta_ms": round(
                candidate_summary["ttft_p95_ms"] - primary_summary["ttft_p95_ms"],
                4,
            ),
            "tpot_p95_delta_ms": round(
                candidate_summary["tpot_p95_ms"] - primary_summary["tpot_p95_ms"],
                4,
            ),
        },
        "circuit_breaker": circuit_breaker,
    }
    digest = _canonical_sha256(body)
    return {**body, "content_sha256": digest}


def verify_shadow_decision_packet(packet: Mapping[str, Any]) -> bool:
    """Verify content SHA-256 and strict non-promotion gate invariants."""
    if not isinstance(packet, Mapping):
        return False
    claimed_sha = packet.get("content_sha256")
    if not isinstance(claimed_sha, str) or len(claimed_sha) != 64:
        return False
    if packet.get("evidence_status") != EVIDENCE_STATUS:
        return False
    if packet.get("claims_allowed") is not False:
        return False
    gates = packet.get("authorization_gates")
    if not isinstance(gates, Mapping):
        return False
    for gate in AUTHORIZATION_GATE_NAMES:
        if packet.get(gate) is not False or gates.get(gate) is not False:
            return False
    body = {k: v for k, v in packet.items() if k != "content_sha256"}
    return _canonical_sha256(body) == claimed_sha
