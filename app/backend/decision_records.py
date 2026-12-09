"""Durable local decision records for matched coding-agent policy trials."""
from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
import math
import random
import re
import sqlite3
import statistics
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

try:
    from .trial_registration import verify_frozen_trial_registration
except ImportError:  # Direct app/backend imports used by a few test helpers.
    from trial_registration import verify_frozen_trial_registration
from services.common.private_files import (
    FileTooLargeError, NoFollowFileError, hash_file_no_follow, pinned_private_path, prepare_private_file,
)
from services.common.strict_json import decode_unique_json

try:
    from .production_gates import (
        PRODUCTION_GATES, RESTORE_ACCEPTANCE_STAGES, TRIAL_EVIDENCE_ORIGIN_ROLE,
        TRIAL_READINESS_OWNER_ROLES, TRIAL_REVIEW_GATES, EvidenceOriginAttestation,
        ProductionGateAttestation, RestoreAcceptanceAttestation, TrialReadinessEvidenceReference,
        TrialReadinessHandoffAcknowledgement,
        TrialReviewAttestation,
    )
except ImportError:  # Direct app/backend imports used by test helpers.
    from production_gates import (
        PRODUCTION_GATES, RESTORE_ACCEPTANCE_STAGES, TRIAL_EVIDENCE_ORIGIN_ROLE,
        TRIAL_READINESS_OWNER_ROLES, TRIAL_REVIEW_GATES, EvidenceOriginAttestation,
        ProductionGateAttestation, RestoreAcceptanceAttestation, TrialReadinessEvidenceReference,
        TrialReadinessHandoffAcknowledgement,
        TrialReviewAttestation,
    )

try:
    from .private_evidence import PrivateEvidenceStore
except ImportError:  # Direct app/backend imports used by a few test helpers.
    from private_evidence import PrivateEvidenceStore


class PolicyOutcomes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    total_spend_usd: float = Field(ge=0, le=1_000_000_000)
    submitted: int = Field(ge=0, le=10_000_000)
    accepted: int = Field(ge=0, le=10_000_000)
    on_time: int = Field(ge=0, le=10_000_000)
    accepted_on_time: int = Field(ge=0, le=10_000_000)
    human_interventions: int = Field(ge=0, le=10_000_000)

    @model_validator(mode="after")
    def counts_fit_cohort(self):
        if max(self.accepted, self.on_time, self.human_interventions) > self.submitted:
            raise ValueError("outcome counts cannot exceed submitted tasks")
        if self.accepted_on_time > min(self.accepted, self.on_time):
            raise ValueError("accepted_on_time cannot exceed accepted or on_time")
        if self.accepted_on_time < self.accepted + self.on_time - self.submitted:
            raise ValueError("accepted_on_time overlap is impossible for this cohort")
        return self


class MatchedBlock(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    block_id: str = Field(min_length=1, max_length=200)
    eligible_tasks: int | None = Field(default=None, ge=1, le=10_000_000)
    source_reference: str = Field(min_length=1, max_length=2000)
    source_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    source_json_pointer: str | None = Field(default=None, max_length=2000)
    policies: dict[Literal["incumbent", "servingPlanner", "aetherstack"], PolicyOutcomes]

    @model_validator(mode="after")
    def all_comparators_present(self):
        if set(self.policies) != {"incumbent", "servingPlanner", "aetherstack"}:
            raise ValueError("each matched block requires all three policies")
        return self


class AttemptCostBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    model_inference_usd: float = Field(ge=0, le=1_000_000_000)
    tool_execution_usd: float = Field(ge=0, le=1_000_000_000)
    evaluation_usd: float = Field(ge=0, le=1_000_000_000)
    human_review_usd: float = Field(ge=0, le=1_000_000_000)
    infrastructure_usd: float = Field(ge=0, le=1_000_000_000)
    other_usd: float = Field(ge=0, le=1_000_000_000)

    @property
    def total_usd(self) -> float:
        return sum(self.model_dump(mode="python").values())


class CostComponentEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    component: Literal[
        "model_inference_usd", "tool_execution_usd", "evaluation_usd",
        "human_review_usd", "infrastructure_usd", "other_usd",
    ]
    amount_usd: float = Field(ge=0, le=1_000_000_000)
    source_reference: str = Field(min_length=1, max_length=2000)
    source_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    source_json_pointer: str | None = Field(default=None, max_length=2000)
    allocation_basis: str = Field(min_length=1, max_length=2000)
    resource: str | None = Field(default=None, min_length=1, max_length=120)
    unit: str | None = Field(default=None, min_length=1, max_length=80)
    quantity: float | None = Field(default=None, ge=0, le=1_000_000_000_000)
    unit_rate_usd: float | None = Field(default=None, ge=0, le=1_000_000_000)
    rate_card_source_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    rate_card_source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    rate_card_json_pointer: str | None = Field(default=None, max_length=2000)


class AttemptCostEvidenceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    task_id: str = Field(min_length=1, max_length=200)
    policy: Literal["incumbent", "servingPlanner", "aetherstack"]
    attempt_number: int = Field(ge=1, le=100)
    spend_usd: float = Field(ge=0, le=1_000_000_000)
    cost_breakdown: AttemptCostBreakdown
    component_evidence: list[CostComponentEvidence] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def components_reconcile(self):
        if not math.isclose(self.cost_breakdown.total_usd, self.spend_usd, rel_tol=1e-9, abs_tol=1e-6):
            raise ValueError("cost evidence components must sum to spend_usd")
        return self


class AttemptCostEvidenceManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1, 2, 3, 4]
    entries: list[AttemptCostEvidenceEntry] = Field(min_length=1, max_length=50000)

    @model_validator(mode="after")
    def unique_attempt_entries(self):
        keys = [(entry.task_id, entry.policy, entry.attempt_number) for entry in self.entries]
        if len(set(keys)) != len(keys):
            raise ValueError("cost evidence entries must be unique by task, policy, and attempt")
        if self.schema_version == 1 and any(entry.component_evidence for entry in self.entries):
            raise ValueError("cost manifest v1 cannot include component_evidence")
        if self.schema_version in (2, 3, 4):
            components = set(AttemptCostBreakdown.model_fields)
            for entry in self.entries:
                grouped: dict[str, list[float]] = {}
                source_pointers: set[tuple[str, str]] = set()
                for source in entry.component_evidence:
                    if self.schema_version in (3, 4) and not source.source_json_pointer:
                        raise ValueError("cost manifest v3/v4 requires a source_json_pointer for every component")
                    pointer_key = (source.source_reference, source.source_json_pointer or "")
                    if self.schema_version in (3, 4) and pointer_key in source_pointers:
                        raise ValueError("cost manifest v3 component source pointers must be unique")
                    source_pointers.add(pointer_key)
                    if self.schema_version == 4:
                        rate_fields = (
                            source.resource, source.unit, source.quantity, source.unit_rate_usd,
                            source.rate_card_source_reference, source.rate_card_source_sha256,
                            source.rate_card_json_pointer,
                        )
                        if any(value is None for value in rate_fields):
                            raise ValueError("cost manifest v4 requires usage and pinned rate-card evidence for every component")
                        if not math.isclose(
                            source.quantity * source.unit_rate_usd, source.amount_usd,
                            rel_tol=1e-9, abs_tol=1e-6,
                        ):
                            raise ValueError("cost quantity multiplied by the pinned unit rate must equal amount_usd")
                    grouped.setdefault(source.component, []).append(source.amount_usd)
                if set(grouped) != components:
                    raise ValueError("cost manifest v2 requires source evidence for all six cost components")
                breakdown = entry.cost_breakdown.model_dump(mode="python")
                for component, amounts in grouped.items():
                    if not math.isclose(
                        sum(amounts), breakdown[component], rel_tol=1e-9, abs_tol=1e-6,
                    ):
                        raise ValueError(f"cost component evidence does not reconcile for {component}")
            if self.schema_version == 4:
                rate_pins = {
                    (source.rate_card_source_reference, source.rate_card_source_sha256.lower())
                    for entry in self.entries for source in entry.component_evidence
                }
                if len(rate_pins) != 1:
                    raise ValueError("cost manifest v4 must use one consistent pinned rate card")
        return self


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str):
    raise ValueError(f"non-JSON numeric constant: {value}")


def extract_json_pointer_value(source_bytes: bytes, pointer: str) -> object:
    """Read a JSON value addressed by an RFC 6901 pointer."""
    if not pointer or len(pointer) > 2000 or not pointer.startswith("/"):
        raise ValueError("source_json_pointer must be a non-empty JSON pointer")
    value = json.loads(source_bytes.decode("utf-8"), object_pairs_hook=_unique_json_object,
                       parse_constant=_reject_json_constant)
    for raw_token in pointer[1:].split("/"):
        if re.search(r"~(?![01])", raw_token):
            raise ValueError("source_json_pointer contains an invalid escape")
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict) and token in value:
            value = value[token]
        elif isinstance(value, list) and token.isdigit() and (token == "0" or not token.startswith("0")):
            index = int(token)
            if index >= len(value):
                raise ValueError("source_json_pointer index is out of range")
            value = value[index]
        else:
            raise ValueError("source_json_pointer does not resolve")
    return value


def extract_json_pointer_number(source_bytes: bytes, pointer: str) -> float:
    """Read one finite JSON number addressed by an RFC 6901 pointer."""
    value = extract_json_pointer_value(source_bytes, pointer)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("source_json_pointer must resolve to a finite number")
    return float(value)


def _json_values_match(observed: object, expected: object) -> bool:
    """Compare parsed JSON without Python's bool/int equality ambiguity."""
    if isinstance(observed, bool) or isinstance(expected, bool):
        return isinstance(observed, bool) and isinstance(expected, bool) and observed is expected
    if isinstance(observed, (int, float)) and isinstance(expected, (int, float)):
        return math.isfinite(observed) and math.isfinite(expected) and observed == expected
    if isinstance(observed, dict) and isinstance(expected, dict):
        return observed.keys() == expected.keys() and all(
            _json_values_match(observed[key], expected[key]) for key in expected
        )
    if isinstance(observed, list) and isinstance(expected, list):
        return len(observed) == len(expected) and all(
            _json_values_match(left, right) for left, right in zip(observed, expected)
        )
    return type(observed) is type(expected) and observed == expected


class VerifierAudit(BaseModel):
    """Source-pinned stratified adjudication of one verifier decision."""
    model_config = ConfigDict(extra="forbid", strict=True)

    sampling_stratum: Literal["verifier_pass", "verifier_fail"]
    sampling_design: Literal["weighted_block_cluster", "within_block_stratified_srs"]
    sampling_plan_reference: str = Field(min_length=1, max_length=2000)
    sampling_plan_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    stratum_frame_size: int | None = Field(default=None, ge=1, le=10_000_000)
    stratum_sample_size: int | None = Field(default=None, ge=1, le=10_000_000)
    inclusion_probability: float = Field(gt=0, le=1)
    adjudicated_truth: Literal["acceptable", "unacceptable"]
    reviewer_blinded: bool
    policy_configuration_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    acceptance_rubric_reference: str = Field(min_length=1, max_length=2000)
    acceptance_rubric_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    verifier_output_reference: str = Field(min_length=1, max_length=2000)
    verifier_output_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    adjudication_reference: str = Field(min_length=1, max_length=2000)
    adjudication_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")


class TaskAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    attempt_number: int = Field(ge=1, le=100)
    spend_usd: float = Field(ge=0, le=1_000_000_000)
    cost_breakdown: AttemptCostBreakdown | None = None
    cost_source_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    cost_source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    automated_checks: Literal["passed", "failed", "not_run"]
    human_review: Literal["accepted", "rejected", "not_reviewed", "not_required"]
    patch_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    patch_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    review_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    review_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    verifier_audit: VerifierAudit | None = None
    failure_reasons: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def sources_and_review_match(self):
        if bool(self.cost_source_reference) != bool(self.cost_source_sha256):
            raise ValueError("cost_source_reference and cost_source_sha256 must be supplied together")
        if self.cost_source_reference and self.cost_breakdown is None:
            raise ValueError("a cost evidence source requires a reconciled cost breakdown")
        if self.cost_breakdown is not None and not math.isclose(
            self.cost_breakdown.total_usd, self.spend_usd, rel_tol=1e-9, abs_tol=1e-6
        ):
            raise ValueError("cost breakdown components must sum to spend_usd")
        if bool(self.patch_reference) != bool(self.patch_sha256):
            raise ValueError("patch_reference and patch_sha256 must be supplied together")
        if bool(self.review_reference) != bool(self.review_sha256):
            raise ValueError("review_reference and review_sha256 must be supplied together")
        has_review = self.human_review in {"accepted", "rejected"}
        if has_review != bool(self.review_reference):
            raise ValueError("accepted/rejected human reviews require a hashed review source")
        if self.verifier_audit is not None:
            expected_stratum = {"passed": "verifier_pass", "failed": "verifier_fail"}.get(self.automated_checks)
            if expected_stratum is None or self.verifier_audit.sampling_stratum != expected_stratum:
                raise ValueError("verifier audit stratum must match the automated verifier result")
            if not self.patch_reference or not self.patch_sha256:
                raise ValueError("verifier-audited attempts must pin candidate patch bytes")
        return self


class TaskPolicyRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    submitted: bool
    accepted: bool
    on_time: bool
    review_required: bool
    human_interventions: int = Field(ge=0, le=1000)
    attempts: list[TaskAttempt] = Field(max_length=100)

    @model_validator(mode="after")
    def outcomes_fit_attempts(self):
        if self.submitted != bool(self.attempts):
            raise ValueError("submitted tasks need attempts, and unsubmitted tasks cannot have attempts")
        if self.accepted and (not self.submitted or not self.attempts):
            raise ValueError("an accepted patch must have a submitted attempt")
        if self.on_time and not self.submitted:
            raise ValueError("an unsubmitted task cannot be on time")
        numbers = [attempt.attempt_number for attempt in self.attempts]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("attempt numbers must be contiguous, starting at one")
        if self.accepted and not self.attempts[-1].patch_sha256:
            raise ValueError("accepted tasks must identify the final patch by source and hash")
        final_review = self.attempts[-1].human_review if self.attempts else None
        if self.review_required and final_review not in {"accepted", "rejected", "not_reviewed"}:
            raise ValueError("required human review must be accepted, rejected, or explicitly not reviewed")
        if self.accepted and self.review_required and final_review != "accepted":
            raise ValueError("a task requiring human review cannot be accepted without an accepted review")
        if final_review == "rejected" and self.accepted:
            raise ValueError("a human-rejected final patch cannot be marked accepted")
        if final_review == "accepted" and not self.accepted:
            raise ValueError("a human-accepted final patch must be marked accepted")
        return self

    @property
    def total_spend_usd(self) -> float:
        return sum(attempt.spend_usd for attempt in self.attempts)


class TaskRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    task_id: str = Field(min_length=1, max_length=200)
    block_id: str = Field(min_length=1, max_length=200)
    task_reference: str = Field(min_length=1, max_length=2000)
    task_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    execution_context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    policies: dict[Literal["incumbent", "servingPlanner", "aetherstack"], TaskPolicyRecord]

    @model_validator(mode="after")
    def all_comparators_present(self):
        if set(self.policies) != {"incumbent", "servingPlanner", "aetherstack"}:
            raise ValueError("each task record requires all three policies")
        return self


class PolicyConfiguration(BaseModel):
    """Source-pinned bytes defining one arm's model, harness, and policy settings."""
    model_config = ConfigDict(extra="forbid", strict=True)

    source_reference: str = Field(min_length=1, max_length=2000)
    source_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    policy_id: str | None = Field(default=None, min_length=1, max_length=200)
    version: str | None = Field(default=None, min_length=1, max_length=200)


class SourceEvidenceRightsProof(BaseModel):
    """Signed decision artifacts and digest-pinned trust-manifest artifact."""
    model_config = ConfigDict(extra="forbid", strict=True)

    decision_reference: str = Field(min_length=1, max_length=2000)
    decision_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    signature_reference: str = Field(min_length=1, max_length=2000)
    signature_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    public_key_reference: str = Field(min_length=1, max_length=2000)
    public_key_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    trust_manifest_reference: str = Field(min_length=1, max_length=2000)
    trust_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SourceEvidenceRightsTrustPinUpdate(BaseModel):
    """Tenant-scoped governance owner action for the active rights signer policy."""
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["approve", "revoke"]
    manifest_reference: str = Field(min_length=1, max_length=2000)
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    supersedes_manifest_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    justification: str = Field(min_length=1, max_length=1000)


class ProviderReviewManifestPinPolicyUpdate(BaseModel):
    """Tenant policy-owner change to whether provider-review packages require a signed manifest pin."""
    model_config = ConfigDict(extra="forbid", strict=True)

    require_manifest_pin: bool
    supersedes_policy_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    justification: str = Field(min_length=1, max_length=1000)


class SourceEvidenceBinding(BaseModel):
    """Exact local receipt/content pins attached to a saved decision record."""
    model_config = ConfigDict(extra="forbid", strict=True)

    receipt_reference: str = Field(min_length=1, max_length=2000)
    receipt_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_reference: str = Field(min_length=1, max_length=2000)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rights_proof: SourceEvidenceRightsProof | None = None
    required_use: Literal["synthetic_validation", "public_evaluation"]


class VerifierQualityThresholds(BaseModel):
    """Operator-selected upper 95% bounds for descriptive verifier calibration."""
    model_config = ConfigDict(extra="forbid", strict=True)

    maximum_false_accept_upper_95_pct: float = Field(ge=0, le=100)
    maximum_false_reject_upper_95_pct: float = Field(ge=0, le=100)


class Lab09ScenarioConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    interactive_batch_size: int = Field(ge=1, le=512)
    large_model_single_sample_success_pct: float = Field(ge=1, le=99)
    compact_model_single_sample_success_pct: float = Field(ge=1, le=99)
    compact_attempt_cost_ratio: float = Field(ge=0.001, le=2)
    test_time_samples: int = Field(ge=1, le=32)
    verifier_noise_penalty_pct: float = Field(ge=0, le=99)


class DecisionRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1] = 1
    preregistration_id: str | None = Field(default=None, min_length=1, max_length=200)
    evidence_status: Literal["measured", "modeled", "synthetic"]
    evidence_origin: Literal["unclassified", "synthetic", "public", "operator_supplied"] = "unclassified"
    workload: str = Field(min_length=1, max_length=1000)
    acceptance_rule: str = Field(min_length=1, max_length=2000)
    deadline_rule: str = Field(min_length=1, max_length=1000)
    reversal_condition: str = Field(min_length=1, max_length=2000)
    minimum_reduction_pct: float | None = Field(default=None, ge=0, le=100)
    eligible_task_count: int | None = Field(default=None, ge=1, le=10_000_000)
    minimum_acceptance_rate_pct: float | None = Field(default=None, ge=0, le=100)
    minimum_deadline_rate_pct: float | None = Field(default=None, ge=0, le=100)
    acceptance_noninferiority_margin_pct: float | None = Field(default=None, ge=0, le=100)
    deadline_noninferiority_margin_pct: float | None = Field(default=None, ge=0, le=100)
    verifier_quality_thresholds: VerifierQualityThresholds | None = None
    lab09_scenario_configuration: Lab09ScenarioConfiguration | None = None
    bootstrap_seed: int = Field(default=290, ge=0, le=2**32 - 1)
    planned_matched_block_count: int | None = Field(default=None, ge=2, le=1000)
    policy_configurations: dict[Literal["incumbent", "servingPlanner", "aetherstack"], PolicyConfiguration] | None = None
    policies: dict[Literal["incumbent", "servingPlanner", "aetherstack"], PolicyOutcomes]
    matched_blocks: list[MatchedBlock] = Field(default_factory=list, max_length=1000)
    task_records: list[TaskRecord] = Field(default_factory=list, max_length=50000)
    source_evidence_bindings: list["SourceEvidenceBinding"] = Field(default_factory=list, max_length=100)
    trial_input_manifest_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    trial_input_manifest_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    execution_context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    execution_observation_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    execution_observation_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    executor_custody_proof_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    executor_custody_proof_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def all_comparators_present(self):
        if self.evidence_status == "synthetic" and self.evidence_origin != "synthetic":
            raise ValueError("synthetic evidence status requires a synthetic evidence origin")
        if set(self.policies) != {"incumbent", "servingPlanner", "aetherstack"}:
            raise ValueError("include incumbent, servingPlanner, and aetherstack policies")
        if self.policy_configurations is not None and set(self.policy_configurations) != {
            "incumbent", "servingPlanner", "aetherstack"
        }:
            raise ValueError("policy_configurations must identify all three policy arms")
        verifier_audits = [
            (policy_name, attempt.verifier_audit)
            for task in self.task_records
            for policy_name, policy in task.policies.items()
            for attempt in policy.attempts
            if attempt.verifier_audit is not None
        ]
        if verifier_audits:
            if self.policy_configurations is None:
                raise ValueError("source-pinned policy configurations are required when verifier audits are supplied")
            for policy_name, audit in verifier_audits:
                assert audit is not None
                if audit.policy_configuration_sha256.lower() != self.policy_configurations[policy_name].source_sha256.lower():
                    raise ValueError(f"verifier audit configuration digest does not match {policy_name} policy configuration")
            plan_pins = {audit.sampling_plan_sha256.lower() for _, audit in verifier_audits}
            designs = {audit.sampling_design for _, audit in verifier_audits}
            if len(plan_pins) != 1 or len(designs) != 1:
                raise ValueError("verifier audits must share one pinned sampling plan and design")
            if next(iter(designs)) == "within_block_stratified_srs":
                grouped: dict[tuple[str, str, str], list[VerifierAudit]] = {}
                for task in self.task_records:
                    for policy_name, policy in task.policies.items():
                        for attempt in policy.attempts:
                            audit = attempt.verifier_audit
                            if audit is not None:
                                grouped.setdefault((policy_name, task.block_id, audit.sampling_stratum), []).append(audit)
                for audits in grouped.values():
                    frame_sizes = {audit.stratum_frame_size for audit in audits}
                    sample_sizes = {audit.stratum_sample_size for audit in audits}
                    if len(frame_sizes) != 1 or len(sample_sizes) != 1:
                        raise ValueError("within-block SRS audits must agree on frame and sample sizes per policy/block/stratum")
                    frame_size, sample_size = next(iter(frame_sizes)), next(iter(sample_sizes))
                    if frame_size is None or sample_size is None or sample_size != len(audits) or sample_size > frame_size:
                        raise ValueError("within-block SRS sample size must match audited records and not exceed its frame")
                    if any(not math.isclose(audit.inclusion_probability, sample_size / frame_size, rel_tol=1e-9) for audit in audits):
                        raise ValueError("within-block SRS inclusion probability must equal sample size divided by frame size")
            elif any(audit.stratum_frame_size is not None or audit.stratum_sample_size is not None for _, audit in verifier_audits):
                raise ValueError("frame/sample sizes are only defined for within-block stratified SRS")
        if len({block.block_id for block in self.matched_blocks}) != len(self.matched_blocks):
            raise ValueError("matched block IDs must be unique")
        if len({task.task_id for task in self.task_records}) != len(self.task_records):
            raise ValueError("task IDs must be unique within a decision record")
        if len({binding.receipt_file_sha256 for binding in self.source_evidence_bindings}) != len(self.source_evidence_bindings):
            raise ValueError("source-evidence receipt pins must be unique")
        if self.task_records and not self.matched_blocks:
            raise ValueError("task records must be assigned to source-linked matched blocks")
        input_binding = (self.trial_input_manifest_reference, self.trial_input_manifest_sha256,
                         self.execution_context_sha256)
        if any(value is not None for value in input_binding):
            if not all(value is not None for value in input_binding):
                raise ValueError("trial input reference, digest, and execution context are required together")
            if self.task_records and any(
                task.execution_context_sha256 != self.execution_context_sha256
                for task in self.task_records
            ):
                raise ValueError("each decision task must carry the registered execution context digest")
        elif any(task.execution_context_sha256 is not None for task in self.task_records):
            raise ValueError("task execution context requires a decision-level trial input binding")
        if bool(self.execution_observation_reference) != bool(self.execution_observation_sha256):
            raise ValueError("execution observation reference and digest must be supplied together")
        if self.execution_observation_reference and not all(input_binding):
            raise ValueError("execution observation requires its trial input binding")
        if bool(self.executor_custody_proof_reference) != bool(self.executor_custody_proof_sha256):
            raise ValueError("executor custody proof reference and digest must be supplied together")
        if self.eligible_task_count is not None and max(
            outcome.submitted for outcome in self.policies.values()
        ) > self.eligible_task_count:
            raise ValueError("submitted task counts cannot exceed eligible_task_count")
        if self.task_records and self.eligible_task_count is not None and len(self.task_records) != self.eligible_task_count:
            raise ValueError("task record count must equal eligible_task_count")
        if self.task_records:
            block_by_id = {block.block_id: block for block in self.matched_blocks}
            unknown_blocks = {task.block_id for task in self.task_records} - set(block_by_id)
            if unknown_blocks:
                raise ValueError("task records reference unknown matched blocks")
            for policy_name, aggregate in self.policies.items():
                outcomes = [task.policies[policy_name] for task in self.task_records]
                sums = {
                    "total_spend_usd": sum(outcome.total_spend_usd for outcome in outcomes),
                    "submitted": sum(outcome.submitted for outcome in outcomes),
                    "accepted": sum(outcome.accepted for outcome in outcomes),
                    "on_time": sum(outcome.on_time for outcome in outcomes),
                    "accepted_on_time": sum(outcome.accepted and outcome.on_time for outcome in outcomes),
                    "human_interventions": sum(outcome.human_interventions for outcome in outcomes),
                }
                for metric, total in sums.items():
                    expected = getattr(aggregate, metric)
                    matches = (math.isclose(total, expected, rel_tol=1e-9, abs_tol=1e-6)
                               if isinstance(expected, float) else total == expected)
                    if not matches:
                        raise ValueError(f"task records do not sum to {policy_name}.{metric}")
            for block_id, block in block_by_id.items():
                tasks = [task for task in self.task_records if task.block_id == block_id]
                if not tasks:
                    raise ValueError(f"matched block {block_id} has no task records")
                if block.eligible_tasks is not None and len(tasks) != block.eligible_tasks:
                    raise ValueError(f"task record count must match eligible_tasks for block {block_id}")
                for policy_name, aggregate in block.policies.items():
                    outcomes = [task.policies[policy_name] for task in tasks]
                    sums = {
                        "total_spend_usd": sum(outcome.total_spend_usd for outcome in outcomes),
                        "submitted": sum(outcome.submitted for outcome in outcomes),
                        "accepted": sum(outcome.accepted for outcome in outcomes),
                        "on_time": sum(outcome.on_time for outcome in outcomes),
                        "accepted_on_time": sum(outcome.accepted and outcome.on_time for outcome in outcomes),
                        "human_interventions": sum(outcome.human_interventions for outcome in outcomes),
                    }
                    for metric, total in sums.items():
                        expected = getattr(aggregate, metric)
                        matches = (math.isclose(total, expected, rel_tol=1e-9, abs_tol=1e-6)
                                   if isinstance(expected, float) else total == expected)
                        if not matches:
                            raise ValueError(f"task records do not sum to block {block_id} {policy_name}.{metric}")
        eligible_by_block = {
            block.block_id: (
                block.eligible_tasks
                if block.eligible_tasks is not None
                else sum(task.block_id == block.block_id for task in self.task_records) or None
            )
            for block in self.matched_blocks
        }
        for block in self.matched_blocks:
            eligible = eligible_by_block[block.block_id]
            if eligible is not None and max(
                outcome.submitted for outcome in block.policies.values()
            ) > eligible:
                raise ValueError(f"submitted counts cannot exceed eligible_tasks for block {block.block_id}")
        known_block_eligible = [value for value in eligible_by_block.values() if value is not None]
        if self.eligible_task_count is not None and self.matched_blocks and len(known_block_eligible) == len(self.matched_blocks):
            if sum(known_block_eligible) != self.eligible_task_count:
                raise ValueError("matched block eligible task counts must sum to eligible_task_count")
        if self.matched_blocks:
            for policy_name, aggregate in self.policies.items():
                blocks = [block.policies[policy_name] for block in self.matched_blocks]
                sums = {
                    "total_spend_usd": sum(block.total_spend_usd for block in blocks),
                    "submitted": sum(block.submitted for block in blocks),
                    "accepted": sum(block.accepted for block in blocks),
                    "on_time": sum(block.on_time for block in blocks),
                    "accepted_on_time": sum(block.accepted_on_time for block in blocks),
                    "human_interventions": sum(block.human_interventions for block in blocks),
                }
                for metric, total in sums.items():
                    expected = getattr(aggregate, metric)
                    if isinstance(expected, float):
                        matches = math.isclose(total, expected, rel_tol=1e-9, abs_tol=1e-6)
                    else:
                        matches = total == expected
                    if not matches:
                        raise ValueError(f"matched blocks do not sum to {policy_name}.{metric}")
        return self

    @property
    def effective_eligible_task_count(self) -> int | None:
        if self.eligible_task_count is not None:
            return self.eligible_task_count
        if self.task_records:
            return len(self.task_records)
        block_counts = [
            block.eligible_tasks if block.eligible_tasks is not None
            else sum(task.block_id == block.block_id for task in self.task_records) or None
            for block in self.matched_blocks
        ]
        if block_counts and all(count is not None for count in block_counts):
            return sum(count for count in block_counts if count is not None)
        return None


class OperatorDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    choice: Literal["adopt_aetherstack", "adopt_serving_planner", "retain_incumbent", "defer"]
    rationale: str = Field(min_length=1, max_length=4000)
    reviewed_packet_basis_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    review_basis_feedback_cursor: int | None = Field(default=None, ge=0)
    recommendation_effect: Literal[
        "retained_recommendation", "changed_recommendation", "deferred", "no_registered_recommendation",
    ] | None = None

    @model_validator(mode="after")
    def review_packet_fields_are_complete(self):
        supplied = [self.reviewed_packet_basis_sha256 is not None,
                    self.review_basis_feedback_cursor is not None,
                    self.recommendation_effect is not None]
        if any(supplied) and not all(supplied):
            raise ValueError("reviewed packet digest, feedback cursor, and recommendation effect are required together")
        return self


class DecisionOutcomeEvidence(BaseModel):
    """Source-pinned aggregate outcomes, optionally with matched uncertainty evidence."""
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1]
    eligible_task_count: int = Field(ge=1, le=10_000_000)
    policies: dict[Literal["incumbent", "servingPlanner", "aetherstack"], PolicyOutcomes]
    evidence_status: Literal["measured", "modeled", "synthetic"] | None = None
    trial_input_manifest_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    trial_input_manifest_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    execution_context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    execution_observation_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    execution_observation_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    executor_custody_proof_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    executor_custody_proof_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    matched_blocks: list[MatchedBlock] = Field(default_factory=list, max_length=1000)
    task_records: list[TaskRecord] = Field(default_factory=list, max_length=50_000)

    @model_validator(mode="after")
    def all_comparators_present(self):
        if set(self.policies) != {"incumbent", "servingPlanner", "aetherstack"}:
            raise ValueError("outcome evidence requires all three policies")
        if max(result.submitted for result in self.policies.values()) > self.eligible_task_count:
            raise ValueError("outcome submissions cannot exceed eligible_task_count")
        if self.matched_blocks and self.evidence_status is None:
            raise ValueError("matched outcome blocks require an explicit measured or modeled evidence_status")
        if self.task_records and not self.matched_blocks:
            raise ValueError("outcome task records must be assigned to source-linked matched blocks")
        if len({block.block_id for block in self.matched_blocks}) != len(self.matched_blocks):
            raise ValueError("outcome matched block IDs must be unique")
        if len({task.task_id for task in self.task_records}) != len(self.task_records):
            raise ValueError("outcome task IDs must be unique")
        if self.task_records and len(self.task_records) != self.eligible_task_count:
            raise ValueError("outcome task record count must equal eligible_task_count")
        binding_values = (
            self.trial_input_manifest_reference,
            self.trial_input_manifest_sha256,
            self.execution_context_sha256,
        )
        if any(value is not None for value in binding_values):
            if not all(value is not None for value in binding_values):
                raise ValueError("trial input manifest reference, digest, and execution context digest are required together")
            if not self.task_records or any(
                task.execution_context_sha256 != self.execution_context_sha256
                for task in self.task_records
            ):
                raise ValueError("every outcome task must carry the registered execution context digest")
        elif any(task.execution_context_sha256 is not None for task in self.task_records):
            raise ValueError("task execution context digest requires an outcome-level manifest binding")
        if bool(self.execution_observation_reference) != bool(self.execution_observation_sha256):
            raise ValueError("execution observation reference and SHA-256 must be supplied together")
        if bool(self.executor_custody_proof_reference) != bool(self.executor_custody_proof_sha256):
            raise ValueError("executor custody proof reference and SHA-256 must be supplied together")
        return self


class DecisionOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["implemented", "not_implemented", "rolled_back", "not_run"]
    result: Literal["confirmed", "reversed", "inconclusive", "not_measured"]
    summary: str = Field(min_length=1, max_length=4000)
    evidence_reference: str | None = Field(default=None, max_length=2000)
    evidence_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    provider_review_bundle_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    observed_policy_metrics: dict[str, PolicyOutcomes] | None = None
    observed_eligible_task_count: int | None = Field(default=None, ge=1, le=10_000_000)

    @field_validator("observed_policy_metrics")
    @classmethod
    def complete_policy_metrics(cls, value):
        if value is not None and set(value) != {"incumbent", "servingPlanner", "aetherstack"}:
            raise ValueError("observed_policy_metrics must include incumbent, servingPlanner, and aetherstack")
        return value

    @model_validator(mode="after")
    def evidence_pair(self):
        if bool(self.evidence_reference) != bool(self.evidence_sha256):
            raise ValueError("evidence_reference and evidence_sha256 must be supplied together")
        if self.observed_policy_metrics is not None and self.result == "not_measured":
            raise ValueError("observed_policy_metrics cannot be supplied when result is not_measured")
        if bool(self.observed_policy_metrics) != bool(self.observed_eligible_task_count):
            raise ValueError("observed_policy_metrics and observed_eligible_task_count must be supplied together")
        if self.observed_policy_metrics is not None and max(
            outcome.submitted for outcome in self.observed_policy_metrics.values()
        ) > self.observed_eligible_task_count:
            raise ValueError("observed submissions cannot exceed observed_eligible_task_count")
        return self


class DecisionPreregistrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1, 2, 3, 4, 5, 6] = 2
    workload: str = Field(min_length=1, max_length=1000)
    acceptance_rule: str = Field(min_length=1, max_length=2000)
    deadline_rule: str = Field(min_length=1, max_length=1000)
    reversal_condition: str = Field(min_length=1, max_length=2000)
    eligible_task_count: int = Field(ge=1, le=10_000_000)
    minimum_reduction_pct: float = Field(ge=0, le=100)
    minimum_acceptance_rate_pct: float = Field(ge=0, le=100)
    minimum_deadline_rate_pct: float = Field(ge=0, le=100)
    acceptance_noninferiority_margin_pct: float = Field(ge=0, le=100)
    deadline_noninferiority_margin_pct: float = Field(ge=0, le=100)
    verifier_quality_thresholds: VerifierQualityThresholds | None = None
    lab09_scenario_configuration: Lab09ScenarioConfiguration | None = None
    bootstrap_seed: int = Field(ge=0, le=2**32 - 1)
    planned_matched_block_count: int | None = Field(default=None, ge=2, le=1000)
    policy_configurations: dict[Literal["incumbent", "servingPlanner", "aetherstack"], PolicyConfiguration] | None = None
    predicted_policy: Literal["incumbent", "servingPlanner", "aetherstack", "defer"]
    prediction_rationale: str = Field(min_length=1, max_length=4000)
    frozen_trial_protocol_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    initial_operator_choice: Literal[
        "adopt_aetherstack", "adopt_serving_planner", "retain_incumbent", "defer"
    ] | None = None

    @model_validator(mode="after")
    def v2_requires_fixed_block_plan(self):
        if self.schema_version >= 2 and self.planned_matched_block_count is None:
            raise ValueError(f"schema_version {self.schema_version} requires planned_matched_block_count")
        if self.schema_version >= 3 and self.policy_configurations is None:
            raise ValueError(f"schema_version {self.schema_version} requires source-pinned policy_configurations")
        if self.schema_version >= 5 and "verifier_quality_thresholds" not in self.model_fields_set:
            raise ValueError("schema_version 5 requires explicit verifier_quality_thresholds (null means not registered)")
        if self.schema_version >= 6 and self.lab09_scenario_configuration is None:
            raise ValueError("schema_version 6 requires explicit lab09_scenario_configuration values")
        if self.schema_version < 6 and self.lab09_scenario_configuration is not None:
            raise ValueError("lab09_scenario_configuration requires schema_version 6")
        if self.policy_configurations is not None and set(self.policy_configurations) != {
            "incumbent", "servingPlanner", "aetherstack"
        }:
            raise ValueError("policy_configurations must identify all three policy arms")
        if self.policy_configurations is not None:
            metadata_present = [
                bool(item.policy_id and item.policy_id.strip() and item.version and item.version.strip())
                for item in self.policy_configurations.values()
            ]
            metadata_empty = [item.policy_id is None and item.version is None for item in self.policy_configurations.values()]
            if self.schema_version == 4 and not all(metadata_present):
                raise ValueError("schema_version 4 requires a policy_id and version for every arm")
            if self.schema_version < 4 and not all(metadata_empty):
                raise ValueError("policy_id and version require schema_version 4")
            if self.schema_version >= 5 and not (all(metadata_present) or all(metadata_empty)):
                raise ValueError(f"schema_version {self.schema_version} policy metadata must be complete for all arms or absent for all arms")
            if self.schema_version >= 4:
                for item in self.policy_configurations.values():
                    if any(char in item.source_reference for char in "\r\n|"):
                        raise ValueError("schema_version 4 policy source references cannot contain table delimiters")
                    if any(char in value for value in (item.policy_id or "", item.version or "") for char in "\r\n|\x00"):
                        raise ValueError("schema_version 4 policy identity metadata contains unsafe characters")
        return self

BOOTSTRAP_RESAMPLES = 10_000
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_SOURCE_REFERENCES_TO_VERIFY = 10_000
SOURCE_RIGHTS_TRUST_PIN_ROLE = "aetherstack:trial:source-evidence-rights-owner"
PROVIDER_REVIEW_PACKAGE_POLICY_ROLE = "aetherstack:trial:provider-review-package-policy-owner"
PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE = "aetherstack:trial:provider-review-package-reviewer"
PRIVATE_EVIDENCE_REFERENCE_SCHEME = "aetherstack-private"


def _private_evidence_reference_digest(reference: str) -> str | None:
    """Parse the canonical opaque reference used for tenant-private evidence."""
    try:
        parts = urlsplit(reference)
    except ValueError:
        return ""
    if parts.scheme != PRIVATE_EVIDENCE_REFERENCE_SCHEME:
        return None
    digest = parts.path.removeprefix("/")
    if (
        parts.netloc != "sha256" or parts.path != f"/{digest}"
        or parts.query or parts.fragment or not re.fullmatch(r"[0-9a-f]{64}", digest)
    ):
        return ""
    return digest


def _iter_source_references(body: DecisionRecordCreate):
    for reference, digest in (
        (body.trial_input_manifest_reference, body.trial_input_manifest_sha256),
        (body.execution_observation_reference, body.execution_observation_sha256),
        (body.executor_custody_proof_reference, body.executor_custody_proof_sha256),
    ):
        if reference and digest:
            yield reference, digest
    if body.policy_configurations:
        for configuration in body.policy_configurations.values():
            yield configuration.source_reference, configuration.source_sha256
    for binding in body.source_evidence_bindings:
        yield binding.receipt_reference, binding.receipt_file_sha256
        yield binding.content_reference, binding.content_sha256
        if binding.rights_proof:
            proof = binding.rights_proof
            yield proof.decision_reference, proof.decision_file_sha256
            yield proof.signature_reference, proof.signature_file_sha256
            yield proof.public_key_reference, proof.public_key_file_sha256
            yield proof.trust_manifest_reference, proof.trust_manifest_sha256
    for block in body.matched_blocks:
        yield block.source_reference, block.source_sha256
    for task in body.task_records:
        yield task.task_reference, task.task_sha256
        for policy in task.policies.values():
            for attempt in policy.attempts:
                if attempt.cost_source_reference and attempt.cost_source_sha256:
                    yield attempt.cost_source_reference, attempt.cost_source_sha256
                if attempt.patch_reference and attempt.patch_sha256:
                    yield attempt.patch_reference, attempt.patch_sha256
                if attempt.review_reference and attempt.review_sha256:
                    yield attempt.review_reference, attempt.review_sha256
                if attempt.verifier_audit is not None:
                    yield attempt.verifier_audit.sampling_plan_reference, attempt.verifier_audit.sampling_plan_sha256
                    yield attempt.verifier_audit.acceptance_rubric_reference, attempt.verifier_audit.acceptance_rubric_sha256
                    yield attempt.verifier_audit.verifier_output_reference, attempt.verifier_audit.verifier_output_sha256
                    yield attempt.verifier_audit.adjudication_reference, attempt.verifier_audit.adjudication_sha256


def _verify_verifier_sampling_plans(body: DecisionRecordCreate, source_root: Path) -> list[dict]:
    plans: dict[tuple[str, str, str], None] = {}
    for task in body.task_records:
        for policy in task.policies.values():
            for attempt in policy.attempts:
                audit = attempt.verifier_audit
                if audit is not None:
                    plans[(audit.sampling_plan_reference, audit.sampling_plan_sha256.lower(), audit.sampling_design)] = None
    checks = []
    for (reference, expected_sha256, design) in plans:
        check = {"reference": reference, "sha256": expected_sha256, "sampling_design": design}
        try:
            observed, raw = _read_bound_local_source(reference, source_root, max_bytes=1024 * 1024)
            if observed != expected_sha256:
                raise ValueError("sampling_plan_digest_mismatch")
            value = decode_unique_json(raw.decode("utf-8"))
            selection = (
                "simple_random_without_replacement_within_policy_block_stratum"
                if design == "within_block_stratified_srs" else "known_inclusion_probability_sample"
            )
            interval_method = (
                "block_then_within_block_stratum_resampling_percentile_95"
                if design == "within_block_stratified_srs" else "independent_block_percentile_bootstrap_95"
            )
            expected = {
                "schema_version": 1, "sampling_design": design, "sampling_unit": "attempt",
                "sampling_strata": ["verifier_pass", "verifier_fail"],
                "selection_method": selection, "interval_method": interval_method,
            }
            if value != expected:
                raise ValueError("sampling_plan_contract_mismatch")
            check["status"] = "verified_contract"
        except (OSError, UnicodeError, ValueError, TypeError):
            check["status"] = "invalid_or_unverified_sampling_plan"
        checks.append(check)
    return checks


def _read_bound_local_source(reference: str, source_root: Path, *, max_bytes: int) -> tuple[str, bytes]:
    """Read a source-evidence binding only from the established local evidence roots."""
    relative = Path(reference)
    if (relative.is_absolute() or ".." in relative.parts
            or not reference.startswith(("data/evidence/", "data/exports/"))):
        raise ValueError("source-evidence reference is unsafe or outside local evidence roots")
    root = source_root.resolve()
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("source-evidence reference cannot include symlinks")
    digest, _, raw = hash_file_no_follow(root / relative, max_bytes=max_bytes, collect_bytes=True)
    if raw is None:
        raise ValueError("source-evidence bytes could not be read")
    return digest, raw


def _validate_source_rights_trust_manifest(reference: str, expected_sha256: str,
                                           source_root: Path) -> dict:
    if not reference.startswith("data/evidence/rights-trust-manifests/"):
        raise ValueError("rights_trust_manifest_must_be_under_the_governed_pin_directory")
    try:
        observed, raw = _read_bound_local_source(reference, source_root, max_bytes=1024 * 1024)
    except (OSError, ValueError):
        raise ValueError("rights_trust_manifest_unreadable_or_unsafe") from None
    if observed != expected_sha256:
        raise ValueError("rights_trust_manifest_digest_mismatch")
    from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize

    manifest = decode_unique_json(validate_and_canonicalize(raw).decode("utf-8"))
    now = datetime.now(timezone.utc)
    issued = datetime.fromisoformat(manifest["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(manifest["expires_at"].replace("Z", "+00:00"))
    if issued.tzinfo is None or expires.tzinfo is None or issued > now or expires <= now:
        raise ValueError("rights_trust_manifest_not_current")
    active_keys = [
        item for item in manifest["keys"]
        if (not item["revoked"]
            and "source_evidence_rights_decision" in item["allowed_artifacts"]
            and datetime.fromisoformat(item["valid_from"].replace("Z", "+00:00")) <= now
            and datetime.fromisoformat(item["valid_until"].replace("Z", "+00:00")) > now)
    ]
    if not active_keys:
        raise ValueError("rights_trust_manifest_has_no_current_rights_signer")
    return {
        "manifest_id": manifest["manifest_id"],
        "manifest_sha256": observed,
        "current_rights_signer_count": len(active_keys),
    }


def _complete_attributable_cost_ledger(body: DecisionRecordCreate) -> bool:
    return (
        bool(body.task_records)
        and body.effective_eligible_task_count == len(body.task_records)
        and all(
            attempt.cost_breakdown is not None
            and attempt.cost_source_reference is not None
            and attempt.cost_source_sha256 is not None
            for task in body.task_records
            for policy in task.policies.values()
            for attempt in policy.attempts
        )
    )


def _iter_cost_evidence_expectations(body: DecisionRecordCreate):
    for task in body.task_records:
        for policy_name, policy in task.policies.items():
            for attempt in policy.attempts:
                if attempt.cost_source_reference and attempt.cost_source_sha256 and attempt.cost_breakdown:
                    yield (
                        attempt.cost_source_reference,
                        attempt.cost_source_sha256,
                        {
                            "task_id": task.task_id,
                            "policy": policy_name,
                            "attempt_number": attempt.attempt_number,
                            "spend_usd": attempt.spend_usd,
                            "cost_breakdown": attempt.cost_breakdown.model_dump(mode="json"),
                        },
                    )


def verify_operator_evidence_reference(
    reference: str | None, expected_sha256: str | None, source_root: Path, *,
    tenant_id: str, private_evidence_root: Path | None = None,
    observed_policy_metrics: dict | None = None, observed_eligible_task_count: int | None = None,
    preregistration: dict | None = None, expected_cost_entry: dict | None = None,
    expected_cost_entries: list[dict] | None = None,
    expected_numeric_claim: tuple[str, float] | None = None,
    expected_json_claim: tuple[str, object] | None = None,
    expected_rate_card_sha256: str | None = None,
) -> dict:
    """Verify one operator-supplied evidence reference without fetching remote sources."""
    if expected_rate_card_sha256 is None and preregistration is not None:
        expected_rate_card_sha256 = preregistration.get("_cost_rate_card_sha256")
    if not reference or not expected_sha256:
        return {"status": "not_provided", "source_bytes_verified": False}
    if len(reference) > 2000 or "\x00" in reference:
        return {"status": "unsafe_local_reference", "source_bytes_verified": False}
    root = source_root.resolve()
    allowed = [
        (root / "data/evidence").resolve(), (root / "data/exports").resolve(),
        (root / "app/frontend/public/static-data/experiments").resolve(),
        (root / "app/backend/tests/fixtures").resolve(),
    ]
    namespace = hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
    private_root = private_evidence_root or root / "data/state/private-evidence"
    try:
        parts = urlsplit(reference)
    except ValueError:
        return {"status": "unsafe_local_reference", "source_bytes_verified": False}
    private_reference_digest = _private_evidence_reference_digest(reference)
    if parts.scheme == PRIVATE_EVIDENCE_REFERENCE_SCHEME:
        if not private_reference_digest:
            return {"status": "unsafe_local_reference", "source_bytes_verified": False}
        if private_reference_digest != expected_sha256.lower():
            return {"status": "hash_mismatch", "source_bytes_verified": False}
        tenant_root = Path(private_root) / namespace
        candidate = tenant_root / f"sha256-{private_reference_digest}.json"
    elif parts.scheme:
        return {"status": "remote_not_rehashed", "source_bytes_verified": False}
    else:
        tenant_root = (Path(private_root) / namespace).resolve()
        try:
            tenant_root.relative_to(root)
            allowed.append(tenant_root)
        except ValueError:
            tenant_root = None
        relative = Path(reference)
        if relative.is_absolute() or ".." in relative.parts:
            return {"status": "unsafe_local_reference", "source_bytes_verified": False}
        cursor = root
        if any((cursor := cursor / part).is_symlink() for part in relative.parts if part not in {"", "."}):
            return {"status": "unsafe_local_reference", "source_bytes_verified": False}
        candidate = (root / relative).resolve()
        if not any(candidate == folder or folder in candidate.parents for folder in allowed):
            return {"status": "outside_evidence_roots", "source_bytes_verified": False}
    collect_source_bytes = (
        observed_policy_metrics is not None or expected_cost_entry is not None or expected_cost_entries
        or expected_numeric_claim is not None or expected_json_claim is not None
    )
    try:
        observed, _, source_bytes = hash_file_no_follow(
            candidate, max_bytes=MAX_SOURCE_BYTES, collect_bytes=bool(collect_source_bytes),
        )
    except FileNotFoundError:
        return {"status": "missing_or_not_a_file", "source_bytes_verified": False}
    except FileTooLargeError:
        return {"status": "source_too_large", "source_bytes_verified": False}
    except NoFollowFileError:
        return {"status": "unreadable_source", "source_bytes_verified": False}
    except OSError:
        return {"status": "unreadable_source", "source_bytes_verified": False}
    if observed != expected_sha256.lower():
        return {"status": "hash_mismatch", "source_bytes_verified": False,
                "observed_sha256": observed}
    if tenant_root is not None and candidate.parent == tenant_root:
        imported = (candidate.name == f"sha256-{observed}.json" and PrivateEvidenceStore(
            private_evidence_root or root / "data/state/private-evidence",
            Path(__file__).resolve().parents[2],
        ).has_validated_record(tenant_id, observed))
        if not imported:
            return {"status": "invalid_private_evidence_receipt", "source_bytes_verified": False}
    result = {"status": "verified", "source_bytes_verified": True, "sha256": observed}
    if expected_numeric_claim is not None:
        pointer, expected_number = expected_numeric_claim
        try:
            observed_number = extract_json_pointer_number(bytes(source_bytes or b""), pointer)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            result.update({"status": "source_claim_unresolved", "source_bytes_verified": False})
            return result
        if not math.isclose(observed_number, expected_number, rel_tol=1e-9, abs_tol=1e-6):
            result.update({"status": "source_claim_mismatch", "source_bytes_verified": False,
                           "observed_number": observed_number})
            return result
    if expected_json_claim is not None:
        pointer, expected_value = expected_json_claim
        try:
            observed_value = extract_json_pointer_value(bytes(source_bytes or b""), pointer)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            result.update({"status": "source_claim_unresolved", "source_bytes_verified": False})
            return result
        if not _json_values_match(observed_value, expected_value):
            result.update({"status": "source_claim_mismatch", "source_bytes_verified": False})
            return result
    cost_expectations = list(expected_cost_entries or [])
    if expected_cost_entry is not None:
        cost_expectations.append(expected_cost_entry)
    if cost_expectations:
        try:
            value = json.loads(
                bytes(source_bytes or b"").decode("utf-8"), object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            manifest = AttemptCostEvidenceManifest.model_validate(value)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, ValueError):
            result["cost_evidence_checks"] = [
                {"task_id": item["task_id"], "policy": item["policy"],
                 "attempt_number": item["attempt_number"], "status": "schema_invalid"}
                for item in cost_expectations
            ]
        else:
            source_entries = {
                (entry.task_id, entry.policy, entry.attempt_number): entry
                for entry in manifest.entries
            }
            result["cost_evidence_checks"] = []
            for expected in cost_expectations:
                key = (expected["task_id"], expected["policy"], expected["attempt_number"])
                expected_entry = AttemptCostEvidenceEntry.model_validate(expected)
                observed_entry = source_entries.get(key)
                core_matches = bool(
                    observed_entry is not None
                    and observed_entry.task_id == expected_entry.task_id
                    and observed_entry.policy == expected_entry.policy
                    and observed_entry.attempt_number == expected_entry.attempt_number
                    and observed_entry.spend_usd == expected_entry.spend_usd
                    and observed_entry.cost_breakdown == expected_entry.cost_breakdown
                )
                component_source_checks = []
                rate_card_checks = []
                if core_matches and manifest.schema_version in (2, 3, 4) and observed_entry is not None:
                    for component_source in observed_entry.component_evidence:
                        try:
                            points_to_manifest = (
                                (root / Path(component_source.source_reference)).resolve() == candidate
                            )
                        except (OSError, RuntimeError):
                            points_to_manifest = True
                        if points_to_manifest:
                            source_result = {"status": "self_referential_source", "source_bytes_verified": False}
                        else:
                            source_result = verify_operator_evidence_reference(
                                component_source.source_reference, component_source.source_sha256,
                                source_root, tenant_id=tenant_id,
                                private_evidence_root=private_evidence_root,
                                expected_numeric_claim=(component_source.source_json_pointer, component_source.amount_usd)
                                if manifest.schema_version == 3 and component_source.source_json_pointer else None,
                            )
                        component_source_checks.append({
                            "component": component_source.component,
                            "amount_usd": component_source.amount_usd,
                            "source_reference": component_source.source_reference,
                            "allocation_basis": component_source.allocation_basis,
                            "status": source_result.get("status", "unverified"),
                        })
                        if manifest.schema_version == 4:
                            if (not expected_rate_card_sha256
                                    or component_source.rate_card_source_sha256.lower() != expected_rate_card_sha256.lower()):
                                rate_result = {"status": "rate_card_differs_from_registered_pin"}
                            else:
                                rate_result = verify_operator_evidence_reference(
                                    component_source.rate_card_source_reference,
                                    component_source.rate_card_source_sha256,
                                    source_root, tenant_id=tenant_id,
                                    private_evidence_root=private_evidence_root,
                                    expected_json_claim=(
                                        component_source.rate_card_json_pointer,
                                        {
                                            "resource": component_source.resource,
                                            "unit": component_source.unit,
                                            "unit_cost_usd": component_source.unit_rate_usd,
                                        },
                                    ),
                                )
                            rate_card_checks.append({
                                "component": component_source.component,
                                "status": rate_result.get("status", "unverified"),
                            })
                if not core_matches:
                    status = "metrics_mismatch"
                elif manifest.schema_version == 1:
                    status = "component_sources_missing"
                elif manifest.schema_version == 2:
                    status = "component_values_unverified"
                elif not component_source_checks or any(
                    item["status"] != "verified" for item in component_source_checks
                ):
                    status = "component_source_unverified"
                elif manifest.schema_version == 4 and (
                    not rate_card_checks or any(item["status"] != "verified" for item in rate_card_checks)
                ):
                    status = "rate_card_application_unverified"
                else:
                    status = "verified_matches_source"
                cost_check = {
                    "task_id": key[0], "policy": key[1], "attempt_number": key[2],
                    "status": status, "component_source_checks": component_source_checks,
                }
                if manifest.schema_version == 4:
                    cost_check["rate_card_checks"] = rate_card_checks
                result["cost_evidence_checks"].append(cost_check)
        if any(item["status"] != "verified_matches_source" for item in result.get("cost_evidence_checks", [])):
            first_failure = next(item["status"] for item in result["cost_evidence_checks"] if item["status"] != "verified_matches_source")
            result["status"] = "cost_evidence_" + first_failure
            result["source_bytes_verified"] = False
    if source_bytes is not None:
        try:
            outcome_value = json.loads(
                bytes(source_bytes).decode("utf-8"), object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            evidence = DecisionOutcomeEvidence.model_validate(outcome_value)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, ValueError):
            result["metrics_reconciliation"] = "schema_invalid"
        else:
            result["outcome_evidence_class"] = evidence.evidence_status or "unclassified"
            if evidence.eligible_task_count != observed_eligible_task_count:
                result["metrics_reconciliation"] = "cohort_mismatch"
            elif evidence.model_dump(mode="json")["policies"] != observed_policy_metrics:
                result["metrics_reconciliation"] = "metrics_mismatch"
            else:
                result["metrics_reconciliation"] = "verified_matches_source"
                if evidence.matched_blocks:
                    try:
                        outcome_body = DecisionRecordCreate(
                            evidence_status=("measured" if evidence.evidence_status == "measured" else "modeled"),
                            workload=(preregistration or {}).get("workload", "operator outcome cohort"),
                            acceptance_rule=(preregistration or {}).get("acceptance_rule", "operator outcome acceptance rule"),
                            deadline_rule=(preregistration or {}).get("deadline_rule", "operator outcome deadline rule"),
                            reversal_condition=(preregistration or {}).get("reversal_condition", "retain incumbent if outcome is inconclusive"),
                            minimum_reduction_pct=(preregistration or {}).get("minimum_reduction_pct"),
                            eligible_task_count=evidence.eligible_task_count,
                            minimum_acceptance_rate_pct=(preregistration or {}).get("minimum_acceptance_rate_pct"),
                            minimum_deadline_rate_pct=(preregistration or {}).get("minimum_deadline_rate_pct"),
                            acceptance_noninferiority_margin_pct=(preregistration or {}).get("acceptance_noninferiority_margin_pct"),
                            deadline_noninferiority_margin_pct=(preregistration or {}).get("deadline_noninferiority_margin_pct"),
                            bootstrap_seed=(preregistration or {}).get("bootstrap_seed", 290),
                            planned_matched_block_count=(preregistration or {}).get("planned_matched_block_count"),
                            policy_configurations=(preregistration or {}).get("policy_configurations"),
                            policies=evidence.policies,
                            matched_blocks=evidence.matched_blocks,
                            task_records=evidence.task_records,
                        )
                        analysis = ranked_record(
                            outcome_body, source_root, tenant_id=tenant_id,
                            private_evidence_root=private_evidence_root,
                        )
                    except (ValidationError, ValueError) as exc:
                        result["matched_outcome_reconciliation"] = "invalid"
                        result["matched_outcome_error"] = str(exc)[:500]
                    else:
                        comparison = analysis["comparison"]
                        source_verified = comparison["source_integrity"]["source_bytes_verified"]
                        task_ledger_clear = all(
                            gate.get("task_ledger_clear") is True
                            for gate in comparison["registered_decision_gates"].values()
                        )
                        cost_ledger_clear = all(
                            gate.get("cost_ledger_clear") is True
                            for gate in comparison["registered_decision_gates"].values()
                        )
                        planned_blocks_complete = all(
                            gate.get("matched_block_count_matches_plan") is True
                            for gate in comparison["registered_decision_gates"].values()
                        )
                        frozen_protocol_integrity = (preregistration or {}).get(
                            "_frozen_trial_protocol_integrity", "not_linked"
                        )
                        policy_configurations_match = bool(
                            preregistration
                            and preregistration.get("schema_version", 1) >= 3
                            and preregistration.get("policy_configurations")
                        )
                        execution_chain_required = bool(
                            preregistration
                            and preregistration.get("schema_version", 1) >= 4
                            or evidence.trial_input_manifest_reference
                            or evidence.execution_observation_reference
                        )
                        execution_evidence_verification = (
                            _verify_saved_execution_evidence(
                                evidence.model_dump(mode="json"), source_root, tenant_id=tenant_id,
                            )
                            if execution_chain_required
                            else {"status": "legacy_record_without_execution_pins", "verified": False}
                        )
                        execution_evidence_clear = (
                            execution_evidence_verification.get("verified") is True
                            if execution_chain_required else True
                        )
                        prediction = None
                        prediction_eligible = bool(
                            preregistration
                            and evidence.evidence_status == "measured"
                            and source_verified
                            and task_ledger_clear
                            and cost_ledger_clear
                            and planned_blocks_complete
                            and policy_configurations_match
                            and frozen_protocol_integrity != "invalid"
                            and frozen_protocol_integrity != "unverified"
                            and execution_evidence_clear
                        )
                        if preregistration:
                            prediction = assess_preregistered_prediction(
                                preregistration["predicted_policy"], comparison
                            )
                            if not prediction_eligible:
                                prediction = {
                                    **prediction,
                                    "diagnostic_status": prediction["status"],
                                    "status": "inconclusive",
                                }
                        result["matched_outcome_reconciliation"] = "verified"
                        result["matched_outcome_assessment"] = {
                            "basis": "source_verified_paired_block_bootstrap_and_registered_gates",
                            "evidence_status": evidence.evidence_status,
                            "source_bytes_verified": source_verified,
                            "complete_task_ledger": task_ledger_clear,
                            "complete_attributable_cost_ledger": cost_ledger_clear,
                            "planned_matched_blocks_complete": planned_blocks_complete,
                            "execution_evidence_verification": execution_evidence_verification,
                            "execution_evidence_required": execution_chain_required,
                            "frozen_trial_protocol_integrity": frozen_protocol_integrity,
                            "policy_configurations_match_preregistration": policy_configurations_match,
                            "prediction_check_eligible": prediction_eligible,
                            "recorded_prediction_check_eligible": prediction_eligible,
                            "prediction_assessment": prediction,
                            "lowest_cost_absolute_feasible_policy": comparison["lowest_cost_absolute_feasible_policy"],
                            "absolute_quality_feasibility": comparison["absolute_quality_feasibility"],
                            "registered_decision_gates": comparison["registered_decision_gates"],
                            "uncertainty": comparison["uncertainty"],
                            "next_measurement": comparison["next_measurement"],
                        }
    return result


def _verify_outcome_event_details(
    details: dict, record_payload: dict, preregistration: dict | None,
    source_root: Path, tenant_id: str, private_evidence_root: Path | None,
    provider_review_binding: dict | None = None,
) -> dict:
    """Build the source/metrics assessment shared by read-only preflight and append."""
    details = dict(details)
    metric_sets = details.get("observed_policy_metrics")
    if metric_sets is not None:
        expected_count = (record_payload.get("comparison", {})
                          .get("absolute_quality_feasibility", {})
                          .get("incumbent", {}).get("eligible_task_count"))
        if expected_count is None:
            raise ValueError("observed metrics require a saved eligible task count")
        if details.get("observed_eligible_task_count") != expected_count:
            raise ValueError("observed_eligible_task_count must match the saved decision cohort")
        details["reported_metric_comparison"] = _reported_point_gate_comparison(
            metric_sets, expected_count, preregistration
        )
    verification = verify_operator_evidence_reference(
        details.get("evidence_reference"), details.get("evidence_sha256"),
        source_root, tenant_id=tenant_id,
        private_evidence_root=private_evidence_root,
        observed_policy_metrics=metric_sets,
        observed_eligible_task_count=details.get("observed_eligible_task_count"),
        preregistration=preregistration,
    )
    if metric_sets is not None and "metrics_reconciliation" not in verification:
        verification["metrics_reconciliation"] = "not_checked_source_unverified"
    matched_assessment = verification.get("matched_outcome_assessment")
    if matched_assessment is not None and metric_sets is not None:
        details["reported_metric_comparison"] = _reported_point_gate_comparison(
            metric_sets, details["observed_eligible_task_count"], preregistration
        )
        details["reported_metric_comparison"]["matched_outcome_assessment"] = matched_assessment
    details["evidence_verification"] = verification
    bundle_digest = details.get("provider_review_bundle_sha256")
    if bundle_digest is not None:
        binding = provider_review_binding or {"status": "not_accepted_for_record_preregistration"}
        details["provider_review_bundle_verification"] = binding
    return details


def verify_source_references(
    body: DecisionRecordCreate,
    source_root: Path,
    *,
    tenant_id: str | None = None,
    private_evidence_root: Path | None = None,
) -> dict:
    """Hash only bounded local evidence under allowlisted repository data directories."""
    root = source_root.resolve()
    allowed = [
        (root / "data/evidence").resolve(),
        (root / "data/exports").resolve(),
        (root / "app/frontend/public/static-data/experiments").resolve(),
        (root / "app/backend/tests/fixtures").resolve(),
    ]
    tenant_evidence = None
    tenant_evidence_root = None
    if tenant_id is not None:
        namespace = hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
        private_root = private_evidence_root or root / "data/state/private-evidence"
        tenant_evidence_root = Path(private_root) / namespace
        tenant_evidence = tenant_evidence_root.resolve()
        try:
            tenant_evidence.relative_to(root)
        except ValueError:
            tenant_evidence = None
        if tenant_evidence is not None:
            allowed.append(tenant_evidence)
    references: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in _iter_source_references(body):
        if item not in seen:
            references.append(item)
            seen.add(item)
        if len(references) > MAX_SOURCE_REFERENCES_TO_VERIFY:
            return {
                "status": "verification_limit_exceeded",
                "source_references_resolved": False,
                "source_bytes_verified": False,
                "reference_count": len(references),
                "verified_count": 0,
                "mismatch_count": 0,
                "unverified_count": len(references),
                "reference_checks": [],
            }

    if not references:
        return {
            "status": "not_provided",
            "source_references_resolved": False,
            "source_bytes_verified": False,
            "reference_count": 0,
            "verified_count": 0,
            "mismatch_count": 0,
            "unverified_count": 0,
            "reference_checks": [],
        }

    actual_by_path: dict[Path, tuple[str | None, str]] = {}
    checks = []
    for reference, expected in references:
        try:
            parts = urlsplit(reference)
        except ValueError:
            checks.append({"reference": reference, "status": "unsafe_local_reference"})
            continue
        private_reference_digest = _private_evidence_reference_digest(reference)
        is_tenant_private_reference = parts.scheme == PRIVATE_EVIDENCE_REFERENCE_SCHEME
        if is_tenant_private_reference:
            if not private_reference_digest:
                checks.append({"reference": reference, "status": "unsafe_local_reference"})
                continue
            if private_reference_digest != expected.lower() or tenant_id is None or tenant_evidence_root is None:
                checks.append({"reference": reference, "status": "hash_mismatch" if private_reference_digest != expected.lower() else "tenant_required"})
                continue
            candidate = tenant_evidence_root / f"sha256-{private_reference_digest}.json"
        elif parts.scheme:
            checks.append({"reference": reference, "status": "remote_not_rehashed"})
            continue
        else:
            relative = Path(reference)
            if relative.is_absolute() or ".." in relative.parts or "\x00" in reference:
                checks.append({"reference": reference, "status": "unsafe_local_reference"})
                continue
            cursor = root
            if any((cursor := cursor / part).is_symlink() for part in relative.parts if part not in {"", "."}):
                checks.append({"reference": reference, "status": "unsafe_local_reference"})
                continue
            candidate = (root / relative).resolve()
            if not any(candidate == allowed_dir or allowed_dir in candidate.parents for allowed_dir in allowed):
                checks.append({"reference": reference, "status": "outside_evidence_roots"})
                continue
        if candidate not in actual_by_path:
            try:
                observed, _, _ = hash_file_no_follow(candidate, max_bytes=MAX_SOURCE_BYTES)
            except FileNotFoundError:
                actual_by_path[candidate] = (None, "missing_or_not_a_file")
            except FileTooLargeError:
                actual_by_path[candidate] = (None, "source_too_large")
            except (NoFollowFileError, OSError):
                actual_by_path[candidate] = (None, "unreadable_source")
            else:
                actual_by_path[candidate] = (observed, "readable")
        observed, read_status = actual_by_path[candidate]
        if read_status != "readable":
            checks.append({"reference": reference, "status": read_status})
        elif observed == expected.lower():
            is_tenant_private = is_tenant_private_reference or (
                tenant_evidence is not None and candidate.parent == tenant_evidence
            )
            if is_tenant_private:
                imported = (
                    candidate.name == f"sha256-{expected.lower()}.json"
                    and PrivateEvidenceStore(
                        private_evidence_root or root / "data/state/private-evidence",
                        Path(__file__).resolve().parents[2],
                    ).has_validated_record(tenant_id, expected.lower())
                )
                if not imported:
                    checks.append({"reference": reference, "status": "invalid_private_evidence_receipt"})
                    continue
            checks.append({"reference": reference, "status": "verified", "sha256": observed})
        else:
            checks.append({"reference": reference, "status": "hash_mismatch", "observed_sha256": observed})

    matched_block_checks = []
    for block in body.matched_blocks:
        if not block.source_json_pointer:
            matched_block_checks.append({
                "block_id": block.block_id, "status": "metrics_pointer_missing",
                "reference": block.source_reference,
            })
            continue
        expected_block = block.model_dump(mode="json", exclude={
            "source_reference", "source_sha256", "source_json_pointer",
        })
        source_result = verify_operator_evidence_reference(
            block.source_reference, block.source_sha256, source_root,
            tenant_id=tenant_id or "local", private_evidence_root=private_evidence_root,
            expected_json_claim=(block.source_json_pointer, expected_block),
        )
        matched_block_checks.append({
            "block_id": block.block_id, "reference": block.source_reference,
            "source_json_pointer": block.source_json_pointer,
            "status": "verified_matches_source" if source_result.get("status") == "verified"
            else source_result.get("status", "unverified"),
        })

    expected_costs_by_source: dict[tuple[str, str], list[dict]] = {}
    for reference, expected_hash, expected_entry in _iter_cost_evidence_expectations(body):
        expected_costs_by_source.setdefault((reference, expected_hash), []).append(expected_entry)
    cost_evidence_checks = []
    for (reference, expected_hash), expected_entries in expected_costs_by_source.items():
        result = verify_operator_evidence_reference(
            reference, expected_hash, source_root, tenant_id=tenant_id or "local",
            private_evidence_root=private_evidence_root, expected_cost_entries=expected_entries,
        )
        cost_evidence_checks.extend({**item, "reference": reference}
                                    for item in result.get("cost_evidence_checks", []))
        if not result.get("cost_evidence_checks"):
            cost_evidence_checks.extend({
                "task_id": item["task_id"], "policy": item["policy"],
                "attempt_number": item["attempt_number"], "reference": reference,
                "status": result.get("status", "unverified"),
            } for item in expected_entries)
    cost_evidence_clear = all(check["status"] == "verified_matches_source" for check in cost_evidence_checks)
    matched_block_metrics_verified = bool(matched_block_checks) and all(
        check["status"] == "verified_matches_source" for check in matched_block_checks
    )
    matched_block_metrics_clear = (
        bool(body.matched_blocks) and all(
            check["status"] == "verified_matches_source" for check in matched_block_checks
        )
        if body.preregistration_id
        else all(check["status"] in {"verified_matches_source", "metrics_pointer_missing"}
                 for check in matched_block_checks)
    )
    source_evidence_checks = []
    if body.source_evidence_bindings:
        from scripts.source_evidence_contract import verify_receipt

        for binding in body.source_evidence_bindings:
            check = {
                "receipt_reference": binding.receipt_reference,
                "receipt_file_sha256": binding.receipt_file_sha256,
                "content_reference": binding.content_reference,
                "content_sha256": binding.content_sha256,
                "required_use": binding.required_use,
                "rights_trust_manifest_sha256": (
                    binding.rights_proof.trust_manifest_sha256 if binding.rights_proof else None
                ),
            }
            try:
                receipt_file_digest, receipt_bytes = _read_bound_local_source(
                    binding.receipt_reference, source_root, max_bytes=1024 * 1024,
                )
                content_digest, content_bytes = _read_bound_local_source(
                    binding.content_reference, source_root, max_bytes=MAX_SOURCE_BYTES,
                )
                if (receipt_file_digest != binding.receipt_file_sha256
                        or content_digest != binding.content_sha256):
                    raise ValueError("source_evidence_pin_mismatch")
                receipt = decode_unique_json(receipt_bytes.decode("utf-8"))
                proof = binding.rights_proof
                proof_paths = {}
                if proof is not None:
                    for field, reference, expected_digest, limit in (
                        ("decision", proof.decision_reference, proof.decision_file_sha256, 1024 * 1024),
                        ("signature", proof.signature_reference, proof.signature_file_sha256, 1024 * 1024),
                        ("public_key", proof.public_key_reference, proof.public_key_file_sha256, 64 * 1024),
                        ("trust_manifest", proof.trust_manifest_reference, proof.trust_manifest_sha256, 1024 * 1024),
                    ):
                        observed_digest, _ = _read_bound_local_source(
                            reference, source_root, max_bytes=limit,
                        )
                        if observed_digest != expected_digest:
                            raise ValueError("source_evidence_rights_proof_pin_mismatch")
                        proof_paths[field] = source_root / reference
                verification = verify_receipt(
                    receipt=receipt, content=content_bytes, required_use=binding.required_use,
                    rights_decision_path=proof_paths.get("decision"),
                    rights_decision_signature_path=proof_paths.get("signature"),
                    rights_decision_public_key_path=proof_paths.get("public_key"),
                    rights_decision_trust_manifest_path=proof_paths.get("trust_manifest"),
                    rights_decision_trust_manifest_sha256=(
                        proof.trust_manifest_sha256 if proof is not None else None
                    ),
                )
                if verification["source_class"] not in {"synthetic", "public"}:
                    raise ValueError("saved decision source evidence accepts public or synthetic sources only")
                expected_use = (
                    "synthetic_validation" if verification["source_class"] == "synthetic"
                    else "public_evaluation"
                )
                if binding.required_use != expected_use:
                    raise ValueError("source-evidence use does not match the permitted saved-decision source class")
                rights_permitted = (
                    verification["use_permitted_by_verified_decision"]
                    if proof is not None else verification["use_declared_permitted"]
                )
                check.update({
                    "status": "verified" if rights_permitted else (
                        "rights_decision_denied" if proof is not None else "rights_permission_unverified"
                    ),
                    "receipt_sha256": verification["receipt_sha256"],
                    "source_class": verification["source_class"],
                    "data_rights_declaration_status": verification["data_rights_declaration_status"],
                    "use_declared_permitted": verification["use_declared_permitted"],
                    "rights_decision_signature_verified": verification["rights_decision_signature_verified"],
                    "rights_decision_sha256": verification["rights_decision_sha256"],
                    "rights_decision_owner": verification["rights_decision_owner"],
                    "use_permitted_by_verified_decision": verification["use_permitted_by_verified_decision"],
                    "data_rights_cryptographically_verified": verification["data_rights_cryptographically_verified"],
                    "private_workload_eligible": False,
                    "held_out_execution_authorized": False,
                    "production_access_granted": False,
                })
            except Exception:
                check["status"] = "source_evidence_unverified"
                check.update({
                    "data_rights_cryptographically_verified": False,
                    "private_workload_eligible": False,
                    "held_out_execution_authorized": False,
                    "production_access_granted": False,
                })
            source_evidence_checks.append(check)
    source_evidence_clear = all(item["status"] == "verified" for item in source_evidence_checks)
    sampling_plan_checks = _verify_verifier_sampling_plans(body, source_root)
    sampling_plans_clear = all(item["status"] == "verified_contract" for item in sampling_plan_checks)
    verified = sum(check["status"] == "verified" for check in checks)
    mismatched = sum(check["status"] == "hash_mismatch" for check in checks)
    unverified = len(checks) - verified - mismatched
    statuses = {check["status"] for check in checks}
    if any(check["status"] == "metrics_mismatch" for check in cost_evidence_checks):
        status = "cost_evidence_mismatch"
    elif any(check["status"] == "schema_invalid" for check in cost_evidence_checks):
        status = "invalid_cost_evidence"
    elif any(check["status"] == "component_sources_missing" for check in cost_evidence_checks):
        status = "cost_component_sources_missing"
    elif any(check["status"] == "component_values_unverified" for check in cost_evidence_checks):
        status = "cost_component_values_unverified"
    elif any(check["status"] == "component_source_unverified" for check in cost_evidence_checks):
        status = "cost_component_source_unverified"
    elif mismatched:
        status = "hash_mismatch"
    elif any(item["status"] == "rights_decision_denied" for item in source_evidence_checks):
        status = "source_evidence_rights_denied"
    elif source_evidence_checks and not source_evidence_clear:
        status = "source_evidence_unverified"
    elif statuses & {"unsafe_local_reference", "outside_evidence_roots"}:
        status = "unsafe_or_disallowed_reference"
    elif "remote_not_rehashed" in statuses:
        status = "partially_unverified"
    elif not matched_block_metrics_clear:
        status = "matched_block_metrics_unverified"
    elif not sampling_plans_clear:
        status = "verifier_sampling_plan_unverified"
    elif unverified:
        status = "partially_unverified"
    else:
        status = "verified"
    return {
        "status": status,
        "source_references_resolved": unverified == 0 and cost_evidence_clear and matched_block_metrics_clear and source_evidence_clear and sampling_plans_clear,
        "source_bytes_verified": verified == len(checks) and cost_evidence_clear and matched_block_metrics_clear and source_evidence_clear and sampling_plans_clear,
        "reference_count": len(checks),
        "verified_count": verified,
        "mismatch_count": mismatched,
        "unverified_count": unverified,
        "reference_checks": checks[:100],
        "cost_evidence_checks": cost_evidence_checks[:100],
        "source_evidence_checks": source_evidence_checks[:100],
        "verifier_sampling_plan_checks": sampling_plan_checks,
        "matched_block_metrics_verified": matched_block_metrics_verified,
        "matched_block_checks": matched_block_checks[:100],
        "additional_reference_checks_omitted": max(0, len(checks) - 100),
    }


def _verify_saved_execution_evidence(
    record: dict, source_root: Path, *, tenant_id: str,
) -> dict:
    """Re-run the source-pinned v2 trial and runner checks for a saved record."""
    if not record.get("trial_input_manifest_reference"):
        return {"status": "not_provided", "verified": False}
    try:
        from scripts.preflight_decision_outcome import (
            _read_json, _verify_execution_observation, _verify_outcome_task_cohort,
        )
        from scripts.preflight_trial_inputs import verify_trial_input_manifest
        from app.backend.execution_observations import ExecutorCustodyProof

        def safe_path(reference: str) -> Path:
            ref = Path(reference)
            if (ref.is_absolute() or ".." in ref.parts
                    or not reference.startswith(("data/evidence/", "data/exports/"))):
                raise ValueError("unsafe execution-evidence reference")
            return source_root / ref

        manifest_path = safe_path(record["trial_input_manifest_reference"])
        manifest_report = verify_trial_input_manifest(
            manifest_path=manifest_path, source_root=source_root,
        )
        if (manifest_report.get("source_pins_verified") is not True
                or manifest_report.get("manifest_sha256") != record.get("trial_input_manifest_sha256")
                or manifest_report.get("execution_context_sha256") != record.get("execution_context_sha256")):
            return {"status": "trial_input_manifest_unverified", "verified": False}
        evidence = DecisionOutcomeEvidence.model_validate({
            "schema_version": 1,
            "eligible_task_count": record["eligible_task_count"],
            "policies": record["policies"],
            "evidence_status": record["evidence_status"],
            "trial_input_manifest_reference": record["trial_input_manifest_reference"],
            "trial_input_manifest_sha256": record["trial_input_manifest_sha256"],
            "execution_context_sha256": record["execution_context_sha256"],
            "execution_observation_reference": record["execution_observation_reference"],
            "execution_observation_sha256": record["execution_observation_sha256"],
            "executor_custody_proof_reference": record["executor_custody_proof_reference"],
            "executor_custody_proof_sha256": record["executor_custody_proof_sha256"],
            "matched_blocks": record.get("matched_blocks", []),
            "task_records": record.get("task_records", []),
        })
        cohort_report = _verify_outcome_task_cohort(evidence, manifest_path, source_root)
        if cohort_report.get("verified") is not True:
            return {"status": "task_cohort_unverified", "verified": False}
        proof_path = safe_path(evidence.executor_custody_proof_reference or "")
        _, proof_value = _read_json(proof_path, 512 * 1024)
        proof = ExecutorCustodyProof.model_validate(proof_value)
        public_key_path = safe_path(proof.executor_public_key_reference)
        observation_path = safe_path(evidence.execution_observation_reference or "")
        verified_roles = {item["role"]: item["sha256"] for item in manifest_report["verified_sources"]}
        observation_report = _verify_execution_observation(
            evidence,
            observation_path=observation_path,
            source_root=source_root,
            tenant_id=tenant_id,
            context_verification={
                "verified": True,
                "environment_snapshot_sha256": verified_roles["environment_snapshot"],
                "model_toolchain_manifest_sha256": verified_roles["model_toolchain_manifest"],
                "executor_signing_key_sha256": manifest_report.get("executor_signing_key_sha256"),
                "executor_custody_trust_manifest_sha256": manifest_report.get(
                    "executor_custody_trust_manifest_sha256"
                ),
            },
            executor_public_key_path=public_key_path,
            executor_custody_proof_path=proof_path,
        )
        verified = (
            observation_report.get("source_pins_verified") is True
            and observation_report.get("runner_authenticity_verified") is True
        )
        return {
            "status": "verified" if verified else observation_report.get("status", "unverified"),
            "verified": verified,
            "task_count": observation_report.get("task_count", 0),
            "task_cohort_status": cohort_report.get("status"),
            "runner_authenticity_verified": observation_report.get("runner_authenticity_verified") is True,
            "custody_verification": observation_report.get("custody_verification", {}).get("status"),
        }
    except (KeyError, TypeError, ValueError, OSError, ValidationError):
        return {"status": "invalid_or_unavailable", "verified": False}


def _percentile(sorted_values: list[float], probability: float) -> float:
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    return sorted_values[lower] * (upper - position) + sorted_values[upper] * (position - lower)


def _verifier_quality_threshold_assessment(
    verifier_audit: dict, thresholds: VerifierQualityThresholds | None,
) -> dict:
    if thresholds is None:
        return {
            "status": "not_registered",
            "approval_status": "not_applicable",
            "thresholds": None,
            "policies": {},
            "decision_gate_effect": "none_informational_only",
            "production_claims_allowed": False,
        }
    limits = thresholds.model_dump(mode="json")
    metrics = (
        ("false_accept_rate_among_verifier_pass_pct", "maximum_false_accept_upper_95_pct"),
        ("false_reject_rate_among_verifier_fail_pct", "maximum_false_reject_upper_95_pct"),
    )
    policies = {}
    for policy, values in verifier_audit.get("policies", {}).items():
        checks = {}
        for metric_name, limit_name in metrics:
            metric = values.get(metric_name)
            interval = metric.get("interval_95_pct") if isinstance(metric, dict) else None
            limit = limits[limit_name]
            if not isinstance(interval, list) or len(interval) != 2:
                status = "not_estimated"
                upper = None
            else:
                upper = interval[1]
                status = (
                    "advisory_interval_below_bound" if upper <= limit
                    else "advisory_interval_above_bound" if interval[0] > limit
                    else "advisory_interval_overlaps_bound"
                )
            checks[metric_name] = {
                "status": status,
                "upper_95_pct": upper,
                "registered_limit_pct": limit,
            }
        policies[policy] = checks
    return {
        "status": "pending_independent_operator_approval",
        "analysis_status": verifier_audit.get("status"),
        "approval_status": "not_approved",
        "thresholds": limits,
        "policies": policies,
        "decision_gate_effect": "none_informational_only",
        "production_claims_allowed": False,
    }


def _verifier_audit_uncertainty(body: DecisionRecordCreate, source_integrity: dict) -> dict:
    """Estimate blinded, source-verified verifier error rates with inclusion weights."""
    audits = [
        attempt.verifier_audit
        for task in body.task_records
        for policy in task.policies.values()
        for attempt in policy.attempts
        if attempt.verifier_audit is not None
    ]
    design = audits[0].sampling_design if audits else None
    result = {
        "status": "not_estimated_no_audit_records",
        "estimator": "inverse_inclusion_probability_hajek_ratio",
        "sampling_design": design,
        "sampling_plan_sha256": audits[0].sampling_plan_sha256 if audits else None,
        "uncertainty_method": (
            "block_then_within_block_stratum_resampling_percentile_95"
            if design == "within_block_stratified_srs"
            else "independent_block_percentile_bootstrap_95"
        ),
        "block_count": len(body.matched_blocks),
        "resamples": BOOTSTRAP_RESAMPLES,
        "seed": body.bootstrap_seed ^ 0x6A09E667,
        "source_bytes_verified": source_integrity.get("source_bytes_verified") is True,
        "decision_eligibility_effect": "informational_only_no_verifier_gate_preregistered",
        "production_claims_allowed": False,
        "policies": {},
    }
    indexed: dict[str, dict[str, dict[str, list[tuple[float, bool]]]]] = {
        name: {block.block_id: {"verifier_pass": [], "verifier_fail": []}
               for block in body.matched_blocks}
        for name in ("incumbent", "servingPlanner", "aetherstack")
    }
    unblinded = {name: 0 for name in indexed}
    total_audits = {name: 0 for name in indexed}
    for task in body.task_records:
        for policy_name, policy in task.policies.items():
            for attempt in policy.attempts:
                audit = attempt.verifier_audit
                if audit is None:
                    continue
                total_audits[policy_name] += 1
                if not audit.reviewer_blinded:
                    unblinded[policy_name] += 1
                    continue
                error = (
                    audit.adjudicated_truth == "unacceptable"
                    if audit.sampling_stratum == "verifier_pass"
                    else audit.adjudicated_truth == "acceptable"
                )
                indexed[policy_name].setdefault(
                    task.block_id, {"verifier_pass": [], "verifier_fail": []}
                )[audit.sampling_stratum].append((audit.inclusion_probability, error))

    if not any(total_audits.values()):
        result["quality_threshold_assessment"] = _verifier_quality_threshold_assessment(
            result, body.verifier_quality_thresholds,
        )
        return result
    if source_integrity.get("source_bytes_verified") is not True:
        result["status"] = "not_estimated_source_bytes_unverified"
        result["unblinded_audits_excluded"] = unblinded
        result["quality_threshold_assessment"] = _verifier_quality_threshold_assessment(
            result, body.verifier_quality_thresholds,
        )
        return result

    result["status"] = "estimated_source_verified_descriptive"
    rng = random.Random(body.bootstrap_seed ^ 0x6A09E667)
    block_ids = [block.block_id for block in body.matched_blocks]

    def weighted_rate(records: list[tuple[float, bool]]) -> tuple[float | None, float, float]:
        weights = [1.0 / probability for probability, _ in records]
        denominator = sum(weights)
        if denominator <= 0:
            return None, 0.0, 0.0
        estimate = 100.0 * sum(weight for weight, (_, error) in zip(weights, records) if error) / denominator
        effective_n = denominator * denominator / sum(weight * weight for weight in weights)
        return estimate, denominator, effective_n

    for policy_name, blocks in indexed.items():
        policy_result: dict[str, object] = {
            "audit_count": total_audits[policy_name],
            "blinded_audit_count": total_audits[policy_name] - unblinded[policy_name],
            "unblinded_audits_excluded": unblinded[policy_name],
            "false_accept_rate_among_verifier_pass_pct": None,
            "false_reject_rate_among_verifier_fail_pct": None,
        }
        for stratum, metric_name in (
            ("verifier_pass", "false_accept_rate_among_verifier_pass_pct"),
            ("verifier_fail", "false_reject_rate_among_verifier_fail_pct"),
        ):
            records = [record for by_stratum in blocks.values() for record in by_stratum[stratum]]
            estimate, weighted_population, effective_n = weighted_rate(records)
            samples = []
            if len(block_ids) >= 2:
                for _ in range(BOOTSTRAP_RESAMPLES):
                    sampled = [block_ids[rng.randrange(len(block_ids))] for _ in block_ids]
                    replicate_records = []
                    for block_id in sampled:
                        block_records = blocks[block_id][stratum]
                        if design == "within_block_stratified_srs" and block_records:
                            replicate_records.extend(
                                block_records[rng.randrange(len(block_records))]
                                for _ in range(len(block_records))
                            )
                        else:
                            replicate_records.extend(block_records)
                    rate, _, _ = weighted_rate(replicate_records)
                    if rate is not None:
                        samples.append(rate)
            ordered = sorted(samples)
            interval = (
                [_percentile(ordered, 0.025), _percentile(ordered, 0.975)]
                if len(ordered) >= math.ceil(0.95 * BOOTSTRAP_RESAMPLES) else None
            )
            policy_result[metric_name] = {
                "estimate_pct": estimate,
                "inverse_probability_weight_sum": weighted_population,
                "effective_audited_sample_size": effective_n,
                "interval_95_pct": interval,
                "valid_resamples": len(samples),
                "undefined_resamples": BOOTSTRAP_RESAMPLES - len(samples),
            }
        result["policies"][policy_name] = policy_result
    if len(block_ids) < 2:
        result["status"] = "estimated_point_only_requires_multiple_independent_blocks"
    result["quality_threshold_assessment"] = _verifier_quality_threshold_assessment(
        result, body.verifier_quality_thresholds,
    )
    return result


def _wilson_interval_95(successes: int, trials: int) -> dict | None:
    """Deterministic two-sided 95% Wilson score interval for a binary share."""
    if trials <= 0:
        return None
    z = 1.959963984540054
    rate = successes / trials
    denominator = 1 + z * z / trials
    center = (rate + z * z / (2 * trials)) / denominator
    radius = z * math.sqrt(rate * (1 - rate) / trials + z * z / (4 * trials * trials)) / denominator
    return {"lower": max(0.0, center - radius), "upper": min(1.0, center + radius)}


def _paired_block_bootstrap(
    body: DecisionRecordCreate,
    point_costs: dict[str, float | None],
    source_integrity: dict,
    *,
    bootstrap_rng_seed: int | None = None,
) -> dict:
    if not body.matched_blocks:
        return {
            "method": "paired_block_bootstrap_percentile_95",
            "block_count": 0,
            "interval_status": "not_estimated_without_source_linked_blocks",
            "resamples": BOOTSTRAP_RESAMPLES,
            "comparisons": "not_estimated_from_aggregate_totals",
            "pairwise_cost_comparisons": "not_estimated_from_aggregate_totals",
        }

    # Use the seed frozen before outcomes exist. Deriving it from observed block
    # metrics would make the random stream outcome-dependent.
    rng_seed = body.bootstrap_seed if bootstrap_rng_seed is None else bootstrap_rng_seed
    rng = random.Random(rng_seed)
    names = ["servingPlanner", "aetherstack"]
    values: dict[str, list[float]] = {name: [] for name in names}
    invalid = {name: 0 for name in names}
    policy_names = ("incumbent", *names)
    pairwise_values: dict[tuple[str, str], list[float]] = {
        (left, right): [] for left in policy_names for right in policy_names if left != right
    }
    pairwise_invalid = {pair: 0 for pair in pairwise_values}
    quality_values = {
        name: {"acceptance_rate_pct": [], "deadline_rate_pct": []}
        for name in policy_names
    }
    quality_differences = {
        name: {"acceptance_rate_difference_pp": [], "deadline_rate_difference_pp": []}
        for name in names
    }
    quality_invalid = {name: 0 for name in policy_names}
    aetherstack_vs_planner_values: list[float] = []
    aetherstack_vs_planner_invalid = 0
    blocks = body.matched_blocks
    if len(blocks) < 2:
        policy_names = ("incumbent", "servingPlanner", "aetherstack")
        comparison_keys = (
            "servingPlanner", "aetherstack", "aetherstack_vs_servingPlanner"
        )
        return {
            "method": "paired_block_bootstrap_percentile_95",
            "block_count": len(blocks),
            "interval_status": "not_estimated_requires_multiple_independent_blocks",
            "resamples": BOOTSTRAP_RESAMPLES,
            "seed": body.bootstrap_seed,
            "registered_minimum_reduction_pct": body.minimum_reduction_pct,
            "comparisons": {
                name: {
                    "relative_cost_change_pct_vs_incumbent": None,
                    "paired_block_bootstrap_95_pct": None,
                    "valid_resamples": 0,
                    "undefined_resamples": 0,
                    "point_and_interval_gate_clear_from_submitted_values": None,
                    "registered_reduction_gate_clear": None,
                    "gate_blocked_by_source_integrity": False,
                    "gate_blocked_by_evidence_status": False,
                }
                for name in comparison_keys
            },
            "pairwise_cost_comparisons": {
                f"{left}_vs_{right}": {
                    "relative_cost_change_pct": None,
                    "paired_block_bootstrap_95_pct": None,
                    "valid_resamples": 0,
                    "undefined_resamples": 0,
                }
                for left in policy_names for right in policy_names if left != right
            },
            "absolute_quality_rate_95_pct": {
                name: {"acceptance_rate_pct": None, "deadline_rate_pct": None}
                for name in policy_names
            },
            "quality_valid_resamples": {name: 0 for name in policy_names},
            "quality_undefined_resamples": {name: 0 for name in policy_names},
            "quality_rate_comparisons_vs_incumbent": {
                name: {
                    "acceptance_rate_difference_pp": None,
                    "acceptance_difference_95_pct_points": None,
                    "acceptance_margin_pct_points": body.acceptance_noninferiority_margin_pct,
                    "acceptance_noninferiority_gate_clear": None,
                    "deadline_rate_difference_pp": None,
                    "deadline_difference_95_pct_points": None,
                    "deadline_margin_pct_points": body.deadline_noninferiority_margin_pct,
                    "deadline_noninferiority_gate_clear": None,
                    "valid_resamples": 0,
                    "undefined_resamples": 0,
                }
                for name in policy_names if name != "incumbent"
            },
        }
    eligible_by_block = {
        block.block_id: (
            block.eligible_tasks
            if block.eligible_tasks is not None
            else sum(task.block_id == block.block_id for task in body.task_records) or None
        )
        for block in blocks
    }
    for _ in range(BOOTSTRAP_RESAMPLES):
        sample = [blocks[rng.randrange(len(blocks))] for _ in blocks]
        sampled_eligible_counts = [eligible_by_block[block.block_id] for block in sample]
        sample_eligible = (
            sum(count for count in sampled_eligible_counts if count is not None)
            if all(count is not None for count in sampled_eligible_counts)
            else None
        )
        sample_totals = {
            policy: (
                sum(block.policies[policy].total_spend_usd for block in sample),
                sum(block.policies[policy].accepted_on_time for block in sample),
                sum(block.policies[policy].accepted for block in sample),
                sum(block.policies[policy].on_time for block in sample),
                sum(block.policies[policy].submitted for block in sample),
            )
            for policy in policy_names
        }
        sample_costs = {
            policy: spend / qualifiers if spend >= 0 and qualifiers > 0 else None
            for policy, (spend, qualifiers, *_rest) in sample_totals.items()
        }
        for pair in pairwise_values:
            left, right = pair
            left_cost, right_cost = sample_costs[left], sample_costs[right]
            if left_cost is None or left_cost <= 0 or right_cost is None:
                pairwise_invalid[pair] += 1
            else:
                pairwise_values[pair].append((right_cost / left_cost - 1) * 100)
        base_spend, base_qualifiers, *_ = sample_totals["incumbent"]
        if base_spend <= 0 or base_qualifiers <= 0:
            for name in names:
                invalid[name] += 1
        else:
            base_cost = base_spend / base_qualifiers
            for name in names:
                spend, qualifiers, *_ = sample_totals[name]
                if spend < 0 or qualifiers <= 0:
                    invalid[name] += 1
                    continue
                values[name].append(((spend / qualifiers) / base_cost - 1) * 100)
        planner_spend, planner_qualifiers, *_ = sample_totals["servingPlanner"]
        aether_spend, aether_qualifiers, *_ = sample_totals["aetherstack"]
        if planner_spend <= 0 or planner_qualifiers <= 0 or aether_spend <= 0 or aether_qualifiers <= 0:
            aetherstack_vs_planner_invalid += 1
        else:
            aetherstack_vs_planner_values.append(
                ((aether_spend / aether_qualifiers) / (planner_spend / planner_qualifiers) - 1) * 100
            )

        rates: dict[str, tuple[float, float]] = {}
        for name in policy_names:
            _, _, accepted, on_time, _submitted = sample_totals[name]
            if sample_eligible is None or sample_eligible <= 0:
                quality_invalid[name] += 1
                continue
            rates[name] = (accepted / sample_eligible * 100, on_time / sample_eligible * 100)
            quality_values[name]["acceptance_rate_pct"].append(rates[name][0])
            quality_values[name]["deadline_rate_pct"].append(rates[name][1])
        if "incumbent" in rates:
            for name in names:
                if name not in rates:
                    quality_invalid[name] += 1
                    continue
                quality_differences[name]["acceptance_rate_difference_pp"].append(
                    rates[name][0] - rates["incumbent"][0]
                )
                quality_differences[name]["deadline_rate_difference_pp"].append(
                    rates[name][1] - rates["incumbent"][1]
                )

    def interval(samples: list[float]) -> list[float] | None:
        ordered = sorted(samples)
        if len(ordered) < math.ceil(0.95 * BOOTSTRAP_RESAMPLES):
            return None
        return [_percentile(ordered, 0.025), _percentile(ordered, 0.975)]

    comparisons = {}
    for name in names:
        estimate = None
        if point_costs["incumbent"] and point_costs[name] is not None:
            estimate = (point_costs[name] / point_costs["incumbent"] - 1) * 100
        samples = values[name]
        cost_interval = interval(samples)
        gate_clear = None
        if body.minimum_reduction_pct is not None and cost_interval is not None and estimate is not None:
            gate_clear = estimate <= -body.minimum_reduction_pct and cost_interval[1] < 0
        source_blocked = gate_clear is True and not source_integrity["source_bytes_verified"]
        evidence_status_blocked = gate_clear is True and body.evidence_status != "measured"
        evidence_gate_clear = (
            None if gate_clear is None
            else gate_clear and not source_blocked and not evidence_status_blocked
        )
        comparisons[name] = {
            "relative_cost_change_pct_vs_incumbent": estimate,
            "paired_block_bootstrap_95_pct": cost_interval,
            "valid_resamples": len(samples),
            "undefined_resamples": invalid[name],
            "point_and_interval_gate_clear_from_submitted_values": gate_clear,
            "registered_reduction_gate_clear": evidence_gate_clear,
            "gate_blocked_by_source_integrity": source_blocked,
            "gate_blocked_by_evidence_status": evidence_status_blocked,
        }
    pairwise_cost_comparisons = {}
    for (left, right), samples in pairwise_values.items():
        point = None
        if point_costs[left] is not None and point_costs[left] > 0 and point_costs[right] is not None:
            point = (point_costs[right] / point_costs[left] - 1) * 100
        ordered = sorted(samples)
        cost_interval = (
            [_percentile(ordered, 0.025), _percentile(ordered, 0.975)]
            if len(ordered) >= math.ceil(0.95 * BOOTSTRAP_RESAMPLES)
            else None
        )
        pairwise_cost_comparisons[f"{right}_vs_{left}"] = {
            "relative_cost_change_pct": point,
            "paired_block_bootstrap_95_pct": cost_interval,
            "valid_resamples": len(samples),
            "undefined_resamples": pairwise_invalid[(left, right)],
        }
    aetherstack_vs_planner_estimate = None
    if point_costs["servingPlanner"] and point_costs["aetherstack"] is not None:
        aetherstack_vs_planner_estimate = (
            point_costs["aetherstack"] / point_costs["servingPlanner"] - 1
        ) * 100
    aetherstack_vs_planner_interval = interval(aetherstack_vs_planner_values)
    planner_cost_gate = None
    if (
        body.minimum_reduction_pct is not None
        and aetherstack_vs_planner_estimate is not None
        and aetherstack_vs_planner_interval is not None
    ):
        planner_cost_gate = (
            aetherstack_vs_planner_estimate <= -body.minimum_reduction_pct
            and aetherstack_vs_planner_interval[1] < 0
        )
    comparisons["aetherstack_vs_servingPlanner"] = {
        "relative_cost_change_pct": aetherstack_vs_planner_estimate,
        "paired_block_bootstrap_95_pct": aetherstack_vs_planner_interval,
        "valid_resamples": len(aetherstack_vs_planner_values),
        "undefined_resamples": aetherstack_vs_planner_invalid,
        "point_and_interval_gate_clear_from_submitted_values": planner_cost_gate,
        "registered_reduction_gate_clear": (
            None if planner_cost_gate is None
            else planner_cost_gate and source_integrity["source_bytes_verified"] and body.evidence_status == "measured"
        ),
        "gate_blocked_by_source_integrity": planner_cost_gate is True and not source_integrity["source_bytes_verified"],
        "gate_blocked_by_evidence_status": planner_cost_gate is True and body.evidence_status != "measured",
    }
    rate_intervals = {
        name: {
            metric: interval(quality_values[name][metric])
            for metric in ("acceptance_rate_pct", "deadline_rate_pct")
        }
        for name in policy_names
    }
    noninferiority = {}
    for name in names:
        acceptance_interval = interval(
            quality_differences[name]["acceptance_rate_difference_pp"]
        )
        deadline_interval = interval(
            quality_differences[name]["deadline_rate_difference_pp"]
        )
        noninferiority[name] = {
            "acceptance_rate_difference_pp": (
                statistics.mean(quality_differences[name]["acceptance_rate_difference_pp"])
                if quality_differences[name]["acceptance_rate_difference_pp"] else None
            ),
            "acceptance_difference_95_pct_points": acceptance_interval,
            "acceptance_margin_pct_points": body.acceptance_noninferiority_margin_pct,
            "acceptance_noninferiority_gate_clear": (
                acceptance_interval[0] >= -body.acceptance_noninferiority_margin_pct
                if acceptance_interval is not None and body.acceptance_noninferiority_margin_pct is not None
                else None
            ),
            "deadline_rate_difference_pp": (
                statistics.mean(quality_differences[name]["deadline_rate_difference_pp"])
                if quality_differences[name]["deadline_rate_difference_pp"] else None
            ),
            "deadline_difference_95_pct_points": deadline_interval,
            "deadline_margin_pct_points": body.deadline_noninferiority_margin_pct,
            "deadline_noninferiority_gate_clear": (
                deadline_interval[0] >= -body.deadline_noninferiority_margin_pct
                if deadline_interval is not None and body.deadline_noninferiority_margin_pct is not None
                else None
            ),
            "valid_resamples": min(
                len(quality_differences[name]["acceptance_rate_difference_pp"]),
                len(quality_differences[name]["deadline_rate_difference_pp"]),
            ),
            "undefined_resamples": quality_invalid[name],
        }
    return {
        "method": "paired_block_bootstrap_percentile_95",
        "block_count": len(blocks),
        "resamples": BOOTSTRAP_RESAMPLES,
        "seed": body.bootstrap_seed,
        "registered_minimum_reduction_pct": body.minimum_reduction_pct,
        "comparisons": comparisons,
        "pairwise_cost_comparisons": pairwise_cost_comparisons,
        "absolute_quality_rate_95_pct": rate_intervals,
        "quality_valid_resamples": {
            name: min(
                len(quality_values[name]["acceptance_rate_pct"]),
                len(quality_values[name]["deadline_rate_pct"]),
            )
            for name in policy_names
        },
        "quality_undefined_resamples": quality_invalid,
        "quality_rate_comparisons_vs_incumbent": noninferiority,
    }


def _apply_source_evidence_rights_trust_pin(source_integrity: dict, pin: dict) -> dict:
    """Require a current tenant policy-owner pin for each signed rights trust root."""
    failures = []
    for check in source_integrity.get("source_evidence_checks", []):
        digest = check.get("rights_trust_manifest_sha256")
        if not digest or check.get("rights_decision_signature_verified") is not True:
            continue
        if pin.get("status") != "active":
            check["status"] = "rights_trust_manifest_pin_not_active"
            failures.append(check["status"])
        elif pin.get("manifest_sha256") != digest:
            check["status"] = "rights_trust_manifest_not_current_for_tenant"
            failures.append(check["status"])
        check["tenant_trust_manifest_pin_status"] = pin.get("status")
        check["tenant_trust_manifest_pin_sequence"] = pin.get("sequence")
    source_integrity["source_evidence_rights_trust_pin"] = pin
    if failures:
        source_integrity["source_bytes_verified"] = False
        source_integrity["source_references_resolved"] = False
        source_integrity["status"] = failures[0]
    return source_integrity


def _annotate_current_verifier_source_status(record: dict, source_integrity: dict) -> None:
    """Expose current source drift alongside the immutable creation-time verifier analysis."""
    comparison = record.get("comparison")
    if not isinstance(comparison, dict):
        return
    uncertainty = comparison.get("uncertainty")
    if not isinstance(uncertainty, dict):
        return
    audit = uncertainty.get("verifier_audit")
    if not isinstance(audit, dict):
        return
    audit["current_source_bytes_verified"] = source_integrity.get("source_bytes_verified") is True
    audit["current_source_integrity_status"] = source_integrity.get("status", "unverified")
    quality = audit.get("quality_threshold_assessment")
    if isinstance(quality, dict):
        quality["current_source_bytes_verified"] = source_integrity.get("source_bytes_verified") is True


def ranked_record(
    body: DecisionRecordCreate,
    source_root: Path,
    *,
    tenant_id: str | None = None,
    private_evidence_root: Path | None = None,
    source_evidence_rights_trust_pin: dict | None = None,
) -> dict:
    costs = {
        name: (outcome.total_spend_usd / outcome.accepted_on_time
               if outcome.accepted_on_time else None)
        for name, outcome in body.policies.items()
    }
    candidates = [(cost, name) for name, cost in costs.items() if cost is not None]
    winner = min(candidates)[1] if candidates else None
    source_integrity = verify_source_references(
        body, source_root, tenant_id=tenant_id, private_evidence_root=private_evidence_root
    )
    if source_evidence_rights_trust_pin is not None:
        source_integrity = _apply_source_evidence_rights_trust_pin(
            source_integrity, source_evidence_rights_trust_pin,
        )
    source_integrity_clear = source_integrity.get("source_bytes_verified") is True
    uncertainty = _paired_block_bootstrap(body, costs, source_integrity)
    uncertainty["verifier_audit"] = _verifier_audit_uncertainty(body, source_integrity)
    gates_registered = (
        body.minimum_acceptance_rate_pct is not None
        and body.minimum_deadline_rate_pct is not None
    )
    rates = {
        name: {
            "acceptance_rate_pct": (
                outcome.accepted / body.effective_eligible_task_count * 100
                if body.effective_eligible_task_count else None
            ),
            "deadline_rate_pct": (
                outcome.on_time / body.effective_eligible_task_count * 100
                if body.effective_eligible_task_count else None
            ),
        }
        for name, outcome in body.policies.items()
    }
    absolute_feasibility = {}
    absolute_intervals = uncertainty.get("absolute_quality_rate_95_pct", {})
    for name in body.policies:
        if not gates_registered:
            status = "not_registered"
            blockers = ["minimum acceptance and deadline rates are required"]
        elif body.effective_eligible_task_count is None:
            status = "not_estimated"
            blockers = ["an explicit eligible task count or complete task ledger is required"]
        elif not body.matched_blocks:
            status = "not_estimated"
            blockers = ["source-linked matched blocks are required for uncertainty-aware feasibility"]
        elif not source_integrity_clear:
            status = "unverified"
            blockers = ["all supplied task, policy-configuration, cost, patch, review, and matched-block source bytes must verify"]
        else:
            acceptance_interval = absolute_intervals.get(name, {}).get("acceptance_rate_pct")
            deadline_interval = absolute_intervals.get(name, {}).get("deadline_rate_pct")
            if acceptance_interval is None or deadline_interval is None:
                status = "inconclusive"
                blockers = ["at least 95% of paired block resamples must have defined quality rates"]
            else:
                blockers = []
                if acceptance_interval[0] < body.minimum_acceptance_rate_pct:
                    blockers.append("acceptance lower confidence bound is below the registered minimum")
                if deadline_interval[0] < body.minimum_deadline_rate_pct:
                    blockers.append("deadline lower confidence bound is below the registered minimum")
                status = "infeasible" if blockers else "feasible"
        absolute_feasibility[name] = {
            "status": status,
            "eligible_task_count": body.effective_eligible_task_count,
            "acceptance_rate_pct": rates[name]["acceptance_rate_pct"],
            "acceptance_minimum_pct": body.minimum_acceptance_rate_pct,
            "acceptance_95_pct": absolute_intervals.get(name, {}).get("acceptance_rate_pct"),
            "deadline_rate_pct": rates[name]["deadline_rate_pct"],
            "deadline_minimum_pct": body.minimum_deadline_rate_pct,
            "deadline_95_pct": absolute_intervals.get(name, {}).get("deadline_rate_pct"),
            "blockers": blockers,
        }
    absolute_feasible = [
        (cost, name) for name, cost in costs.items()
        if cost is not None and absolute_feasibility[name]["status"] == "feasible"
    ]
    lowest_cost_absolute_feasible = min(absolute_feasible)[1] if absolute_feasible else None
    quality_comparisons = uncertainty.get("quality_rate_comparisons_vs_incumbent", {})
    cost_comparisons = uncertainty.get("comparisons", {})
    if not isinstance(cost_comparisons, dict):
        cost_comparisons = {}
    task_ledger_clear = (
        bool(body.task_records)
        and body.effective_eligible_task_count == len(body.task_records)
    )
    cost_ledger_clear = _complete_attributable_cost_ledger(body)
    block_count_matches_plan = (
        body.planned_matched_block_count is None
        or len(body.matched_blocks) == body.planned_matched_block_count
    )
    decision_gates = {}
    for name in body.policies:
        if name == "incumbent":
            noninferiority_clear = absolute_feasibility[name]["status"] == "feasible"
        else:
            comparisons = quality_comparisons.get(name, {})
            noninferiority_clear = (
                body.acceptance_noninferiority_margin_pct is not None
                and body.deadline_noninferiority_margin_pct is not None
                and comparisons.get("acceptance_noninferiority_gate_clear") is True
                and comparisons.get("deadline_noninferiority_gate_clear") is True
            )
        cost_comparator_gates = {}
        if name == "incumbent":
            cost_gate_clear = True
        else:
            cost_comparator_gates["incumbent"] = (
                cost_comparisons.get(name, {}).get("registered_reduction_gate_clear") is True
            )
            if name == "aetherstack":
                planner_feasibility = absolute_feasibility["servingPlanner"]["status"]
                if planner_feasibility == "infeasible":
                    cost_comparator_gates["servingPlanner"] = "not_required_infeasible"
                else:
                    cost_comparator_gates["servingPlanner"] = (
                        planner_feasibility == "feasible"
                        and cost_comparisons.get("aetherstack_vs_servingPlanner", {}).get("registered_reduction_gate_clear") is True
                    )
            cost_gate_clear = all(cost_comparator_gates.values())
        blockers = []
        if not source_integrity_clear:
            blockers.append("all supplied task, policy-configuration, cost, patch, review, and matched-block source bytes must verify")
        if not block_count_matches_plan:
            blockers.append(
                f"matched block count is {len(body.matched_blocks)}; preregistered plan requires {body.planned_matched_block_count}"
            )
        if absolute_feasibility[name]["status"] != "feasible":
            blockers.extend(absolute_feasibility[name]["blockers"])
        if not noninferiority_clear:
            blockers.append("registered acceptance and deadline non-inferiority gates did not clear")
        if not cost_gate_clear:
            blockers.append("registered cost reduction gate did not clear against every feasible comparator")
        if not task_ledger_clear:
            blockers.append("complete per-task patch and review ledger is required")
        if not cost_ledger_clear:
            blockers.append("complete source-pinned per-attempt cost attribution is required")
        if lowest_cost_absolute_feasible != name:
            blockers.append("policy is not the lowest point cost among absolute-feasible policies")
        decision_gates[name] = {
            "clear": (
                absolute_feasibility[name]["status"] == "feasible"
                and source_integrity_clear
                and noninferiority_clear
                and cost_gate_clear
                and task_ledger_clear
                and cost_ledger_clear
                and block_count_matches_plan
                and lowest_cost_absolute_feasible == name
            ),
            "absolute_feasibility_clear": absolute_feasibility[name]["status"] == "feasible",
            "source_integrity_clear": source_integrity_clear,
            "quality_noninferiority_clear": noninferiority_clear,
            "registered_cost_gate_clear": cost_gate_clear,
            "cost_comparator_gates": cost_comparator_gates,
            "task_ledger_clear": task_ledger_clear,
            "cost_ledger_clear": cost_ledger_clear,
            "planned_matched_block_count": body.planned_matched_block_count,
            "matched_block_count_matches_plan": block_count_matches_plan,
            "lowest_cost_among_absolute_feasible": lowest_cost_absolute_feasible == name,
            "blockers": blockers,
        }
    task_audit = {
        "status": "source_references_and_hashes_supplied" if body.task_records else "not_provided",
        "task_count": len(body.task_records),
        "by_policy": {
            name: {
                "attempts": sum(len(task.policies[name].attempts) for task in body.task_records),
                "retries": sum(max(0, len(task.policies[name].attempts) - 1) for task in body.task_records),
                "automated_checks_passed": sum(
                    attempt.automated_checks == "passed"
                    for task in body.task_records for attempt in task.policies[name].attempts
                ),
                "automated_checks_failed": sum(
                    attempt.automated_checks == "failed"
                    for task in body.task_records for attempt in task.policies[name].attempts
                ),
                "automated_checks_not_run": sum(
                    attempt.automated_checks == "not_run"
                    for task in body.task_records for attempt in task.policies[name].attempts
                ),
                "human_review_accepted": sum(
                    task.policies[name].attempts[-1].human_review == "accepted"
                    for task in body.task_records if task.policies[name].attempts
                ),
                "human_review_rejected": sum(
                    task.policies[name].attempts[-1].human_review == "rejected"
                    for task in body.task_records if task.policies[name].attempts
                ),
                "human_review_not_reviewed": sum(
                    task.policies[name].attempts[-1].human_review == "not_reviewed"
                    for task in body.task_records if task.policies[name].attempts
                ),
                "human_review_not_required": sum(
                    task.policies[name].attempts[-1].human_review == "not_required"
                    for task in body.task_records if task.policies[name].attempts
                ),
            }
            for name in body.policies
        },
    }
    next_measurement = _next_measurement_guidance(
        body,
        source_integrity=source_integrity,
        uncertainty=uncertainty,
        absolute_feasibility=absolute_feasibility,
        decision_gates=decision_gates,
        task_ledger_clear=task_ledger_clear,
        cost_ledger_clear=cost_ledger_clear,
    )
    record_payload = body.model_dump(mode="json")
    if isinstance(record_payload.get("policy_configurations"), dict):
        record_payload["policy_configurations"] = {
            arm: {key: value for key, value in configuration.items() if value is not None}
            for arm, configuration in record_payload["policy_configurations"].items()
        }
    return {
        **record_payload,
        "comparison": {
            "cost_per_accepted_on_time_usd": costs,
            "lowest_observed_cost_policy": winner,
            "lowest_cost_absolute_feasible_policy": lowest_cost_absolute_feasible,
            "absolute_quality_feasibility": absolute_feasibility,
            "registered_decision_gates": decision_gates,
            "uncertainty": uncertainty,
            "task_audit": task_audit,
            "source_integrity": source_integrity,
            "next_measurement": next_measurement,
            "production_authorized": False,
        },
    }


def _next_measurement_guidance(
    body: DecisionRecordCreate,
    *,
    source_integrity: dict,
    uncertainty: dict,
    absolute_feasibility: dict,
    decision_gates: dict,
    task_ledger_clear: bool,
    cost_ledger_clear: bool,
) -> dict:
    """Name the smallest defensible next evidence step without suggesting sample chasing."""
    if not source_integrity.get("source_bytes_verified"):
        return {
            "status": "blocked",
            "action": "resolve_source_integrity",
            "measurement": "Re-import or repair the source references until every task and matched-block byte is verified, then recompute the registered comparison.",
            "reason": f"Current source check: {source_integrity.get('status', 'unverified')}; unverified bytes cannot support a recommendation.",
        }
    if (
        body.minimum_reduction_pct is None
        or body.minimum_acceptance_rate_pct is None
        or body.minimum_deadline_rate_pct is None
        or body.acceptance_noninferiority_margin_pct is None
        or body.deadline_noninferiority_margin_pct is None
    ):
        return {
            "status": "blocked",
            "action": "complete_preregistration",
            "measurement": "Freeze the worthwhile cost threshold, acceptance and deadline floors, non-inferiority margins, eligible cohort, and reversal rule before collecting held-out results.",
            "reason": "One or more decision gates are not preregistered.",
        }
    if body.effective_eligible_task_count is None:
        return {
            "status": "blocked",
            "action": "fix_eligible_denominator",
            "measurement": "Record the fixed eligible-task denominator, including tasks with no submission, before comparing the three policies.",
            "reason": "The eligible cohort size is unknown.",
        }
    if not body.matched_blocks:
        return {
            "status": "blocked",
            "action": "collect_source_linked_blocks",
            "measurement": "Collect source-pinned outcomes for the same eligible tasks under the incumbent, serving planner, and AetherStack policies, paired by the frozen block definition.",
            "reason": "Aggregate totals cannot estimate paired uncertainty.",
        }
    if body.planned_matched_block_count is not None and len(body.matched_blocks) != body.planned_matched_block_count:
        remaining = max(0, body.planned_matched_block_count - len(body.matched_blocks))
        return {
            "status": "incomplete_registered_sample" if remaining else "registered_sample_overrun",
            "action": "complete_registered_sample" if remaining else "replan_new_registration",
            "measurement": (
                f"Collect {remaining} more independent matched block(s) to reach the frozen total of "
                f"{body.planned_matched_block_count}; do not assess decision gates until the registered count is complete."
                if remaining else
                "The registered matched-block count has been exceeded. Preserve this result as descriptive and preregister a new confirmatory design before making a decision."
            ),
            "reason": f"Observed {len(body.matched_blocks)} matched blocks against a preregistered total of {body.planned_matched_block_count}.",
        }
    if not task_ledger_clear:
        return {
            "status": "blocked",
            "action": "complete_task_ledger",
            "measurement": "Complete the source-linked per-task patch, automated-check, human-review, deadline, retry, and cost ledger for every eligible task and all three policies.",
            "reason": "Matched block totals alone do not establish patch acceptance and deadline feasibility.",
        }
    if not cost_ledger_clear:
        return {
            "status": "blocked",
            "action": "complete_attributable_cost_ledger",
            "measurement": "Record model inference, tool execution, evaluation, human review, infrastructure, and other spend for every attempt; pin the local cost source and reconcile the components to each attempt total.",
            "reason": "Opaque spend totals do not establish attributable cost per acceptable, on-time patch.",
        }
    if body.evidence_status != "measured":
        return {
            "status": "blocked",
            "action": "collect_measured_outcomes",
            "measurement": "Run the preregistered comparison and record measured outcomes; modeled estimates remain descriptive and cannot update the held-out forecast.",
            "reason": "The submitted evidence is not measured.",
        }
    if len(body.matched_blocks) < 2:
        return {
            "status": "insufficient_independent_blocks",
            "action": "follow_frozen_stopping_rule",
            "measurement": "A block bootstrap cannot estimate between-block uncertainty from one block. Add an independent matched block only if the frozen sample-size and stopping rule allow it; otherwise keep this result inconclusive and preregister a new confirmatory cohort using blinded variance estimates.",
            "reason": "At least two independent blocks are required before a paired block interval can be estimated.",
        }
    if any(gate.get("clear") is True for gate in decision_gates.values()):
        return {
            "status": "decision_ready",
            "action": "operator_review",
            "measurement": "No additional measurement is required for this registered comparison. Have the responsible operator review the gate-clearing result and record the action; use an independent cohort before expanding the recommendation to a new workload.",
            "reason": "At least one policy clears the complete preregistered gate set.",
        }
    if any(result.get("status") in {"not_estimated", "inconclusive"} for result in absolute_feasibility.values()):
        return {
            "status": "inconclusive",
            "action": "resolve_uncertainty_inputs",
            "measurement": "Inspect undefined bootstrap resamples and denominator or task-ledger gaps. If inputs are complete, use a blinded calibration pilot to estimate block variance, then freeze the confirmatory sample size before collecting a new held-out cohort.",
            "reason": "The available blocks do not support all registered feasibility intervals.",
        }
    return {
        "status": "gate_not_cleared",
        "action": "hold_and_replan",
        "measurement": "Do not repeatedly sample this cohort to chase a threshold. Keep the incumbent or current eligible alternative; reopen only with a changed policy or workload and a new preregistered confirmatory design.",
        "reason": "No policy clears the full preregistered gate set on the available measured cohort.",
    }


def assess_preregistered_prediction(predicted_policy: str, comparison: dict) -> dict:
    """Compare a frozen forecast with measured feasibility and paired cost uncertainty."""
    feasibility = comparison.get("absolute_quality_feasibility", {})
    decision_gates = comparison.get("registered_decision_gates", {})
    observed_winner = comparison.get("lowest_cost_absolute_feasible_policy")
    uncertainty = comparison.get("uncertainty", {})
    pairwise = uncertainty.get("pairwise_cost_comparisons", {})
    checks = {}

    if predicted_policy == "defer":
        gate_values = [gate.get("clear") for gate in decision_gates.values()]
        if any(value is True for value in gate_values):
            status = "reversed"
        elif (len(gate_values) == 3 and all(value is False for value in gate_values)
              and all(gate.get("task_ledger_clear") for gate in decision_gates.values())):
            status = "aligned"
        else:
            status = "inconclusive"
        return {
            "status": status,
            "observed_lowest_cost_feasible_policy": observed_winner,
            "comparison_basis": "registered_decision_gates_and_complete_task_ledger",
            "competitor_checks": checks,
        }

    predicted_status = feasibility.get(predicted_policy, {}).get("status")
    if predicted_status == "infeasible":
        status = "reversed"
    elif predicted_status != "feasible":
        status = "inconclusive"
    else:
        feasible_alternatives = [
            policy for policy, result in feasibility.items()
            if policy != predicted_policy and result.get("status") == "feasible"
        ]
        if not feasible_alternatives:
            status = "aligned"
        else:
            for policy in feasible_alternatives:
                item = pairwise.get(f"{policy}_vs_{predicted_policy}", {})
                interval = item.get("paired_block_bootstrap_95_pct")
                checks[policy] = {
                    "other_relative_cost_change_pct_vs_prediction": item.get("relative_cost_change_pct"),
                    "paired_block_bootstrap_95_pct": interval,
                    "valid_resamples": item.get("valid_resamples", 0),
                }
            if any(
                check["paired_block_bootstrap_95_pct"]
                and check["paired_block_bootstrap_95_pct"][1] < 0
                for check in checks.values()
            ):
                status = "reversed"
            elif all(
                check["paired_block_bootstrap_95_pct"]
                and check["paired_block_bootstrap_95_pct"][0] > 0
                for check in checks.values()
            ):
                status = "aligned"
            else:
                status = "inconclusive"
    return {
        "status": status,
        "observed_lowest_cost_feasible_policy": observed_winner,
        "comparison_basis": "absolute_quality_feasibility_and_paired_block_bootstrap_95_percentile_interval",
        "competitor_checks": checks,
    }


def _reported_point_gate_comparison(metric_sets: dict, eligible_task_count: int,
                                    preregistration: dict | None) -> dict:
    """Describe operator-reported point metrics against frozen gates; never imply uncertainty."""
    costs = {
        policy: (metrics["total_spend_usd"] / metrics["accepted_on_time"]
                 if metrics["accepted_on_time"] else None)
        for policy, metrics in metric_sets.items()
    }
    rates = {
        policy: {
            "acceptance_rate_pct": metrics["accepted"] / eligible_task_count * 100,
            "deadline_rate_pct": metrics["on_time"] / eligible_task_count * 100,
        }
        for policy, metrics in metric_sets.items()
    }
    eligible_costs = {policy: cost for policy, cost in costs.items() if cost is not None}
    min_cost = min(eligible_costs.values()) if eligible_costs else None
    lowest_policies = [
        policy for policy, cost in eligible_costs.items()
        if min_cost is not None and math.isclose(cost, min_cost, rel_tol=1e-9, abs_tol=1e-9)
    ]
    winner = lowest_policies[0] if len(lowest_policies) == 1 else None
    result = {
        "basis": "operator_reported_point_metrics_only_no_uncertainty",
        "cost_per_accepted_on_time_usd": costs,
        "rates_pct": rates,
        "lowest_reported_cost_policy": winner,
        "lowest_reported_cost_policies": lowest_policies,
        "point_gates": None,
        "status": "not_preregistered",
    }
    if preregistration is None:
        return result

    floors = {
        policy: (
            rates[policy]["acceptance_rate_pct"] >= preregistration["minimum_acceptance_rate_pct"]
            and rates[policy]["deadline_rate_pct"] >= preregistration["minimum_deadline_rate_pct"]
        )
        for policy in metric_sets
    }
    feasible_costs = {
        policy: cost for policy, cost in costs.items()
        if floors[policy] and cost is not None
    }
    feasible_min_cost = min(feasible_costs.values()) if feasible_costs else None
    feasible_lowest_policies = [
        policy for policy, cost in feasible_costs.items()
        if feasible_min_cost is not None and math.isclose(cost, feasible_min_cost, rel_tol=1e-9, abs_tol=1e-9)
    ]
    winner = feasible_lowest_policies[0] if len(feasible_lowest_policies) == 1 else None
    result["lowest_reported_cost_policy"] = winner
    result["lowest_reported_cost_policies"] = feasible_lowest_policies
    incumbent_rates = rates["incumbent"]
    minimum_reduction = preregistration["minimum_reduction_pct"]
    margins = {
        "acceptance": preregistration["acceptance_noninferiority_margin_pct"],
        "deadline": preregistration["deadline_noninferiority_margin_pct"],
    }
    point_gates = {}
    for policy in metric_sets:
        acceptance_delta = rates[policy]["acceptance_rate_pct"] - incumbent_rates["acceptance_rate_pct"]
        deadline_delta = rates[policy]["deadline_rate_pct"] - incumbent_rates["deadline_rate_pct"]
        noninferiority_clear = policy == "incumbent" or (
            acceptance_delta >= -margins["acceptance"] and deadline_delta >= -margins["deadline"]
        )
        reference_comparisons = {}
        if policy != "incumbent":
            for reference in ("incumbent", "servingPlanner") if policy == "aetherstack" else ("incumbent",):
                reference_cost = costs[reference]
                reduction = (
                    (reference_cost - costs[policy]) / reference_cost * 100
                    if reference_cost and costs[policy] is not None else None
                )
                required = minimum_reduction if reference_cost is not None else None
                reference_comparisons[reference] = {
                    "cost_reduction_pct": reduction,
                    "minimum_reduction_pct": required,
                    "clear": (reduction is not None and required is not None and reduction >= required)
                    if reference == "incumbent" or floors["servingPlanner"] else "not_required_infeasible",
                }
        cost_clear = policy == "incumbent" or all(
            item["clear"] is True or item["clear"] == "not_required_infeasible"
            for item in reference_comparisons.values()
        )
        point_gates[policy] = {
            "absolute_quality_floors_clear": floors[policy],
            "acceptance_rate_pct": rates[policy]["acceptance_rate_pct"],
            "deadline_rate_pct": rates[policy]["deadline_rate_pct"],
            "acceptance_delta_vs_incumbent_pp": acceptance_delta,
            "deadline_delta_vs_incumbent_pp": deadline_delta,
            "noninferiority_clear_at_point_estimate": noninferiority_clear,
            "cost_comparisons": reference_comparisons,
            "registered_cost_gates_clear_at_point_estimate": cost_clear,
            "lowest_cost_among_point_feasible": policy == winner and floors[policy],
            "clear_at_point_estimate": (
                floors[policy] and noninferiority_clear and cost_clear and policy == winner
            ),
        }
    result["point_gates"] = point_gates
    predicted = preregistration["predicted_policy"]
    if predicted == "defer":
        result["status"] = "not_comparable_defer_requires_gate_review"
    elif len(feasible_lowest_policies) > 1 and predicted in feasible_lowest_policies:
        result["status"] = "point_tie_inconclusive"
    elif point_gates[predicted]["clear_at_point_estimate"]:
        result["status"] = "point_aligned"
    elif (winner is not None and winner != predicted
          and point_gates[winner]["clear_at_point_estimate"]):
        result["status"] = "point_reversed"
    else:
        result["status"] = "point_gate_failed_or_inconclusive"
    return result


class AuditChainIntegrityError(RuntimeError):
    """Raised when an audit history has been altered or lost its hash links."""


class StaleDecisionReviewPacket(ValueError):
    """The packet basis changed before the operator decision was appended."""


class DecisionRecordStore:
    def __init__(self, path: Path, source_root: Path, private_evidence_root: Path | None = None,
                 trial_registrations_root: Path | None = None):
        self.path = path
        self.source_root = source_root
        self.private_evidence_root = private_evidence_root
        self.trial_registrations_root = trial_registrations_root or (source_root / "data/registrations")

    _schema_initialization_lock = threading.Lock()

    @contextmanager
    def _connect(self):
        # Decision records include private workload and operator data.
        prepare_private_file(self.path, create=True)
        with pinned_private_path(self.path) as sqlite_path:
            db = sqlite3.connect(sqlite_path, timeout=10)
            try:
                with self._schema_initialization_lock:
                    db.execute("PRAGMA journal_mode=WAL")
                    db.execute("""CREATE TABLE IF NOT EXISTS decision_records (
                        id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL DEFAULT 'local',
                        created_at TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    )""")
                    columns = {row[1] for row in db.execute("PRAGMA table_info(decision_records)")}
                    if "tenant_id" not in columns:
                        # Existing single-user records are deliberately kept in a local-only namespace.
                        db.execute(
                            "ALTER TABLE decision_records ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'local'"
                        )
                    db.execute(
                        "CREATE INDEX IF NOT EXISTS idx_decision_records_tenant_created "
                        "ON decision_records (tenant_id, created_at DESC, id DESC)"
                    )
                    db.execute("""CREATE TABLE IF NOT EXISTS decision_preregistrations (
                        id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    )""")
                    db.execute(
                        "CREATE INDEX IF NOT EXISTS idx_decision_preregistrations_tenant_created "
                        "ON decision_preregistrations (tenant_id, created_at DESC, id DESC)"
                    )
                    db.execute("""CREATE TABLE IF NOT EXISTS decision_record_audit (
                        audit_id INTEGER PRIMARY KEY,
                        occurred_at TEXT NOT NULL,
                        actor_sub TEXT NOT NULL,
                        tenant_id TEXT NOT NULL,
                        action TEXT NOT NULL,
                        record_id TEXT,
                        previous_hash TEXT NOT NULL,
                        event_hash TEXT NOT NULL
                    )""")
                    audit_columns = {row[1] for row in db.execute("PRAGMA table_info(decision_record_audit)")}
                    if "details_json" not in audit_columns:
                        try:
                            db.execute("ALTER TABLE decision_record_audit ADD COLUMN details_json TEXT")
                        except sqlite3.OperationalError as exc:
                            # Separate processes may still observe the same migration before either commits.
                            refreshed = {row[1] for row in db.execute("PRAGMA table_info(decision_record_audit)")}
                            if "details_json" not in refreshed or "duplicate column" not in str(exc).lower():
                                raise
                    db.execute("CREATE INDEX IF NOT EXISTS idx_decision_record_audit_tenant "
                               "ON decision_record_audit (tenant_id, audit_id)")
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()

    @staticmethod
    def _validate_tenant_id(tenant_id: str) -> str:
        if (
            not isinstance(tenant_id, str)
            or not tenant_id
            or len(tenant_id) > 200
            or tenant_id != tenant_id.strip()
            or "\x00" in tenant_id
        ):
            raise ValueError("tenant_id must be a stable, non-empty identifier of at most 200 characters")
        return tenant_id

    @staticmethod
    def _validate_actor_sub(actor_sub: str) -> str:
        if (not isinstance(actor_sub, str) or not actor_sub or len(actor_sub) > 255
                or actor_sub != actor_sub.strip() or "\x00" in actor_sub):
            raise ValueError("actor_sub must be a stable, non-empty identifier of at most 255 characters")
        return actor_sub

    @staticmethod
    def _validate_actor_issuer(actor_issuer: str | None) -> str | None:
        if actor_issuer is None:
            return None
        if not isinstance(actor_issuer, str) or len(actor_issuer) > 2000:
            raise ValueError("actor_issuer must be an absolute HTTPS issuer URL")
        parsed = urlsplit(actor_issuer)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.query or parsed.fragment):
            raise ValueError("actor_issuer must be an absolute HTTPS issuer URL")
        return actor_issuer

    def provider_review_manifest_pin_policy(self, *, tenant_id: str) -> dict:
        """Read the latest tenant package-pin policy from the verified audit chain."""
        tenant_id = self._validate_tenant_id(tenant_id)
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            head = db.execute(
                "SELECT audit_id FROM decision_record_audit ORDER BY audit_id DESC LIMIT 1"
            ).fetchone()
            rows = db.execute(
                "SELECT audit_id, occurred_at, actor_sub, details_json FROM decision_record_audit "
                "WHERE tenant_id = ? AND action = 'provider_review.manifest_pin_policy' ORDER BY audit_id",
                (tenant_id,),
            ).fetchall()
        if not rows:
            return {"status": "not_configured", "tenant_id": tenant_id,
                "sequence": None, "require_manifest_pin": False,
                "policy_sha256": None, "supersedes_policy_sha256": None,
                "justification": None, "authorization_role": None,
                "authorization_changed": False, "audit_chain_integrity": "verified",
                "audit_chain_head_sequence": head[0] if head else 0,
                "external_rollback_protection": "not_verified", "production_access_granted": False,
                "held_out_execution_authorized": False, "data_rights_verified": False}
        audit_id, occurred_at, actor_sub, details_json = rows[-1]
        details = decode_unique_json(details_json)
        return {"status": "configured", "tenant_id": tenant_id,
            "audit_id": audit_id, "occurred_at": occurred_at,
            "set_by": actor_sub, **details, "audit_chain_integrity": "verified",
            "audit_chain_head_sequence": head[0] if head else 0,
            "external_rollback_protection": "not_verified", "production_access_granted": False,
            "held_out_execution_authorized": False, "data_rights_verified": False}

    def record_provider_review_manifest_pin_policy(
        self, update: ProviderReviewManifestPinPolicyUpdate, *, tenant_id: str,
        actor_sub: str, authorization_role: str,
    ) -> dict:
        """Append an authenticated tenant owner change to provider-review pin policy."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(update, ProviderReviewManifestPinPolicyUpdate):
            update = ProviderReviewManifestPinPolicyUpdate.model_validate(update)
        if authorization_role != PROVIDER_REVIEW_PACKAGE_POLICY_ROLE:
            raise ValueError("provider_review_package_policy_requires_owner_role")
        if not update.justification.strip():
            raise ValueError("provider_review_package_policy_justification_required")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            rows = db.execute(
                "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'provider_review.manifest_pin_policy' ORDER BY audit_id", (tenant_id,),
            ).fetchall()
            prior = decode_unique_json(rows[-1][0]) if rows else None
            prior_digest = prior.get("policy_sha256") if prior else None
            if update.supersedes_policy_sha256 != prior_digest:
                raise ValueError("provider_review_package_policy_stale_predecessor")
            if prior is not None and update.require_manifest_pin == prior["require_manifest_pin"]:
                raise ValueError("provider_review_package_policy_unchanged")
            details = {"sequence": len(rows) + 1,
                "require_manifest_pin": update.require_manifest_pin,
                "supersedes_policy_sha256": update.supersedes_policy_sha256,
                "justification": update.justification,
                "authorization_role": authorization_role,
                "authorization_changed": False, "production_access_granted": False,
                "held_out_execution_authorized": False, "data_rights_verified": False}
            details["policy_sha256"] = hashlib.sha256(
                json.dumps(details, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            details["set_by"] = actor_sub
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="provider_review.manifest_pin_policy", record_id=None, details=details)
        return self.provider_review_manifest_pin_policy(tenant_id=tenant_id)

    def source_evidence_rights_trust_manifest_pin(self, *, tenant_id: str) -> dict:
        """Read the current hash-linked tenant pin without opening any authorization gate."""
        tenant_id = self._validate_tenant_id(tenant_id)
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            audit_head = db.execute(
                "SELECT audit_id FROM decision_record_audit ORDER BY audit_id DESC LIMIT 1"
            ).fetchone()
            rows = db.execute(
                "SELECT audit_id, occurred_at, actor_sub, details_json FROM decision_record_audit "
                "WHERE tenant_id = ? AND action = 'source_evidence.rights_trust_manifest_pin' "
                "ORDER BY audit_id",
                (tenant_id,),
            ).fetchall()
        latest = None
        for sequence, (audit_id, occurred_at, actor_sub, details_json) in enumerate(rows, 1):
            details = decode_unique_json(details_json) if details_json else {}
            if not isinstance(details, dict) or details.get("sequence") != sequence:
                raise AuditChainIntegrityError("source-evidence rights trust-pin sequence is invalid")
            latest = {
                "audit_id": audit_id, "occurred_at": occurred_at, "actor_sub": actor_sub,
                **details,
            }
        if latest is None:
            return {
                "status": "not_configured", "sequence": None, "manifest_sha256": None,
                "audit_chain_integrity": "verified",
                "external_rollback_protection": "not_verified",
                "authorization_changed": False, "data_rights_verified": False,
                "held_out_execution_authorized": False, "production_access_granted": False,
            }
        active = latest["action"] == "approve"
        validation_error = None
        if active:
            try:
                _validate_source_rights_trust_manifest(
                    latest["manifest_reference"], latest["manifest_sha256"], self.source_root,
                )
            except ValueError as exc:
                active = False
                validation_error = str(exc)
        return {
            "status": "active" if active else (
                "revoked" if latest["action"] == "revoke" else "expired_or_invalid"
            ),
            "sequence": latest["sequence"],
            "manifest_id": latest.get("manifest_id"),
            "manifest_reference": latest["manifest_reference"],
            "manifest_sha256": latest["manifest_sha256"] if active else None,
            "last_manifest_sha256": latest["manifest_sha256"],
            "approved_by": latest.get("approved_by"),
            "authorization_role": latest["authorization_role"],
            "validation_error": validation_error,
            "audit_id": latest["audit_id"],
            "audit_chain_integrity": "verified",
            "audit_chain_head_sequence": audit_head[0] if audit_head else 0,
            "external_rollback_protection": "not_verified",
            "occurred_at": latest["occurred_at"],
            "authorization_changed": False, "data_rights_verified": False,
            "held_out_execution_authorized": False, "production_access_granted": False,
        }

    def record_source_evidence_rights_trust_manifest_pin(
        self, update: SourceEvidenceRightsTrustPinUpdate, *, tenant_id: str,
        actor_sub: str, authorization_role: str,
    ) -> dict:
        """Append an authenticated tenant policy-owner pin/revocation to the audit chain."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(update, SourceEvidenceRightsTrustPinUpdate):
            update = SourceEvidenceRightsTrustPinUpdate.model_validate(update)
        if authorization_role != SOURCE_RIGHTS_TRUST_PIN_ROLE:
            raise ValueError("source_evidence_rights_trust_pin_requires_policy_owner_role")
        manifest = _validate_source_rights_trust_manifest(
            update.manifest_reference, update.manifest_sha256, self.source_root,
        )
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            rows = db.execute(
                "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'source_evidence.rights_trust_manifest_pin' ORDER BY audit_id",
                (tenant_id,),
            ).fetchall()
            latest = decode_unique_json(rows[-1][0]) if rows and rows[-1][0] else None
            previous_digest = latest.get("manifest_sha256") if latest else None
            if update.supersedes_manifest_sha256 != previous_digest:
                raise ValueError("source_evidence_rights_trust_pin_stale_predecessor")
            if update.action == "revoke" and (
                latest is None or latest.get("action") != "approve"
                or previous_digest != update.manifest_sha256
            ):
                raise ValueError("source_evidence_rights_trust_pin_revoke_requires_current_approval")
            if update.action == "approve" and latest is not None and (
                latest.get("action") == "approve" and previous_digest == update.manifest_sha256
            ):
                raise ValueError("source_evidence_rights_trust_manifest_already_current")
            sequence = len(rows) + 1
            details = {
                "sequence": sequence, "action": update.action,
                "manifest_reference": update.manifest_reference,
                "manifest_sha256": update.manifest_sha256,
                "manifest_id": manifest["manifest_id"],
                "current_rights_signer_count": manifest["current_rights_signer_count"],
                "supersedes_manifest_sha256": update.supersedes_manifest_sha256,
                "justification": update.justification,
                "authorization_role": authorization_role, "approved_by": actor_sub,
                "authorization_changed": False, "data_rights_verified": False,
                "held_out_execution_authorized": False, "production_access_granted": False,
            }
            self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="source_evidence.rights_trust_manifest_pin", record_id=None,
                details=details,
            )
        return self.source_evidence_rights_trust_manifest_pin(tenant_id=tenant_id)

    def _apply_source_evidence_rights_trust_pin(self, source_integrity: dict, *, tenant_id: str) -> dict:
        pin = self.source_evidence_rights_trust_manifest_pin(tenant_id=tenant_id)
        return _apply_source_evidence_rights_trust_pin(source_integrity, pin)

    def _frozen_trial_protocol_integrity(self, preregistration: dict, tenant_id: str) -> str:
        """Recheck the content-addressed freeze bundle whenever linked results are reviewed."""
        digest = preregistration.get("frozen_trial_protocol_sha256")
        if not digest:
            return "not_linked"
        tenant_namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
        derived_fields = {
            "frozen_trial_protocol_reference", "frozen_trial_workbench_preregistration_sha256",
            "tenant_namespace",
        }
        expected_preregistration = {
            key: value for key, value in preregistration.items() if key not in derived_fields
        }
        try:
            verify_frozen_trial_registration(
                self.trial_registrations_root, digest, tenant_namespace,
                expected_preregistration=expected_preregistration,
            )
        except (OSError, UnicodeDecodeError, ValueError):
            return "invalid"
        return "verified"

    def _apply_current_prediction_eligibility(
        self, record: dict, preregistration: dict | None, tenant_id: str,
    ) -> dict:
        """Derive current review eligibility without rewriting the audited payload."""
        assessment = record.get("prediction_assessment")
        if not isinstance(assessment, dict):
            source_fields = {
                key: record[key] for key in DecisionRecordCreate.model_fields if key in record
            }
            try:
                current_body = DecisionRecordCreate.model_validate(source_fields)
                current_source_integrity = verify_source_references(
                    current_body, self.source_root, tenant_id=tenant_id,
                    private_evidence_root=self.private_evidence_root,
                )
                current_source_integrity = self._apply_source_evidence_rights_trust_pin(
                    current_source_integrity, tenant_id=tenant_id,
                )
            except (ValidationError, ValueError, TypeError):
                current_source_integrity = {
                    "status": "record_source_payload_invalid", "source_bytes_verified": False,
                }
            if isinstance(record.get("comparison"), dict):
                record["comparison"]["source_integrity"] = current_source_integrity
                _annotate_current_verifier_source_status(record, current_source_integrity)
            return record
        assessment = dict(assessment)
        original_eligibility = assessment.get("prediction_check_eligible") is True
        registered_configurations = (preregistration or {}).get("policy_configurations")
        configurations_match = bool(
            (preregistration or {}).get("schema_version", 1) >= 3
            and isinstance(registered_configurations, dict)
            and record.get("policy_configurations") == registered_configurations
        )
        configurations_verified = bool(
            configurations_match
            and all(
                isinstance(configuration, dict)
                and verify_operator_evidence_reference(
                    configuration.get("source_reference"), configuration.get("source_sha256"),
                    self.source_root, tenant_id=tenant_id,
                    private_evidence_root=self.private_evidence_root,
                ).get("source_bytes_verified") is True
                for configuration in registered_configurations.values()
            )
            and len(registered_configurations) == 3
        )
        protocol_integrity = (
            self._frozen_trial_protocol_integrity(preregistration, tenant_id)
            if preregistration else "unverified"
        )
        source_fields = {
            key: record[key] for key in DecisionRecordCreate.model_fields if key in record
        }
        try:
            current_body = DecisionRecordCreate.model_validate(source_fields)
            current_source_integrity = verify_source_references(
                current_body, self.source_root, tenant_id=tenant_id,
                private_evidence_root=self.private_evidence_root,
            )
            current_source_integrity = self._apply_source_evidence_rights_trust_pin(
                current_source_integrity, tenant_id=tenant_id,
            )
            current_cost_and_task_sources_verified = (
                current_source_integrity.get("source_bytes_verified") is True
            )
        except (ValidationError, ValueError, TypeError):
            current_source_integrity = {"status": "record_source_payload_invalid", "source_bytes_verified": False}
            current_cost_and_task_sources_verified = False
        if isinstance(record.get("comparison"), dict):
            record["comparison"]["source_integrity"] = current_source_integrity
            _annotate_current_verifier_source_status(record, current_source_integrity)
        eligible = bool(
            original_eligibility
            and configurations_match
            and configurations_verified
            and current_cost_and_task_sources_verified
            and protocol_integrity not in {"invalid", "unverified"}
        )
        execution_chain_required = bool(
            (preregistration or {}).get("schema_version", 1) >= 4
            or record.get("trial_input_manifest_reference")
            or record.get("execution_context_sha256")
            or record.get("execution_observation_reference")
        )
        execution_evidence_verification = (
            _verify_saved_execution_evidence(record, self.source_root, tenant_id=tenant_id)
            if execution_chain_required
            else {"status": "legacy_record_without_execution_pins", "verified": False}
        )
        execution_evidence_clear = (
            execution_evidence_verification.get("verified") is True
            if execution_chain_required else True
        )
        eligible = eligible and execution_evidence_clear
        assessment["recorded_prediction_check_eligible"] = original_eligibility
        assessment["prediction_check_eligible"] = eligible
        assessment["policy_configurations_match_preregistration"] = configurations_match
        assessment["policy_configuration_bytes_verified"] = configurations_verified
        assessment["current_source_integrity"] = current_source_integrity
        assessment["current_cost_and_task_sources_verified"] = current_cost_and_task_sources_verified
        assessment["execution_evidence_verification"] = execution_evidence_verification
        assessment["execution_evidence_required"] = execution_chain_required
        assessment["frozen_trial_protocol_integrity"] = protocol_integrity
        if not eligible:
            previous_status = assessment.get("status", "unknown")
            if previous_status in {"aligned", "reversed"}:
                assessment["diagnostic_status"] = assessment.get("diagnostic_status", previous_status)
                assessment["status"] = "inconclusive"
            blockers = []
            if not configurations_match:
                blockers.append("source_pinned_policy_configurations_required")
            elif not configurations_verified:
                blockers.append("source_pinned_policy_configuration_bytes_unavailable_or_changed")
            if not current_cost_and_task_sources_verified:
                blockers.append("current_cost_and_task_source_evidence_unavailable_or_unverified")
            if execution_chain_required and not execution_evidence_clear:
                blockers.append("current_trial_input_or_execution_observation_chain_unverified")
            if protocol_integrity in {"invalid", "unverified"}:
                blockers.append("frozen_trial_protocol_integrity_failed")
            assessment["current_eligibility_blockers"] = blockers
        record["prediction_assessment"] = assessment
        return record

    def _provider_review_outcome_binding(
        self, db: sqlite3.Connection, details: dict, record_payload: dict, tenant_id: str,
    ) -> dict | None:
        digest = details.get("provider_review_bundle_sha256")
        if digest is None:
            return None
        preregistration_id = record_payload.get("preregistration_id")
        if not preregistration_id:
            return {"status": "record_has_no_preregistration", "source_bytes_verified": False,
                    "production_access_granted": False, "data_rights_verified": False}
        prereg = db.execute(
            "SELECT payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
            (preregistration_id, tenant_id),
        ).fetchone()
        if prereg is None:
            return {"status": "record_preregistration_unavailable", "source_bytes_verified": False,
                    "production_access_granted": False, "data_rights_verified": False}
        prereg_sha = hashlib.sha256(prereg[0].encode("utf-8")).hexdigest()
        attempts = db.execute(
            "SELECT audit_id, occurred_at, actor_sub, tenant_id, action, record_id, previous_hash, event_hash, details_json "
            "FROM decision_record_audit WHERE tenant_id = ? AND action = ? AND record_id = ? ORDER BY audit_id",
            (tenant_id, "provider_review.bundle_reconciliation", digest),
        ).fetchall()
        acceptance_event = None
        latest = decode_unique_json(attempts[-1][8]) if attempts else None
        if attempts:
            row = attempts[-1]
            acceptance_event = {
                "audit_id": row[0], "occurred_at": row[1], "actor_sub": row[2], "tenant_id": row[3],
                "action": row[4], "record_id": row[5], "previous_hash": row[6], "event_hash": row[7],
                "details": latest,
            }
        stored = PrivateEvidenceStore(
            self.private_evidence_root or self.source_root / "data/state/private-evidence", self.source_root,
        ).get_bundle(tenant_id, digest)
        if (not latest or latest.get("outcome") != "accepted"
                or latest.get("preregistration_id") != preregistration_id
                or latest.get("preregistration_sha256") != prereg_sha):
            return {"status": "not_accepted_for_record_preregistration", "attempt_sha256": latest.get("attempt_sha256") if latest else None,
                    "source_bytes_verified": bool(stored), "production_access_granted": False, "data_rights_verified": False}
        if stored is None:
            return {"status": "accepted_bundle_bytes_unavailable", "attempt_sha256": latest.get("attempt_sha256"),
                    "source_bytes_verified": False, "production_access_granted": False, "data_rights_verified": False}
        return {"status": "accepted_for_record_preregistration", "bundle_sha256": digest,
                "preregistration_id": preregistration_id, "preregistration_sha256": prereg_sha,
                "attempt_sha256": latest.get("attempt_sha256"), "acceptance_audit_event": acceptance_event,
                "source_bytes_verified": True,
                "production_access_granted": False, "data_rights_verified": False,
                "held_out_execution_authorized": False}

    def _current_outcome_event_details(
        self, details: dict, record_payload: dict, preregistration: dict | None, tenant_id: str,
    ) -> dict:
        """Recheck linked outcome evidence for reads without mutating its audit-time snapshot."""
        try:
            with self._connect() as db:
                binding = self._provider_review_outcome_binding(db, details, record_payload, tenant_id)
                return _verify_outcome_event_details(
                    details, record_payload, preregistration, self.source_root,
                    tenant_id, self.private_evidence_root, binding,
                )
        except (ValidationError, ValueError, TypeError, OSError):
            current = dict(details)
            current.pop("reported_metric_comparison", None)
            current["evidence_verification"] = {
                "status": "current_reverification_failed",
                "source_bytes_verified": False,
                "metrics_reconciliation": "current_reverification_failed",
            }
            if details.get("provider_review_bundle_sha256") is not None:
                current["provider_review_bundle_verification"] = {
                    "status": "current_reverification_failed", "source_bytes_verified": False,
                    "production_access_granted": False, "data_rights_verified": False,
                }
            return current

    @staticmethod
    def _append_audit(db: sqlite3.Connection, *, actor_sub: str, tenant_id: str,
                      action: str, record_id: str | None, details: dict | None = None) -> dict:
        integrity = DecisionRecordStore._verify_audit_db(db)
        if not integrity["valid"]:
            raise AuditChainIntegrityError(
                f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
            )
        previous = db.execute(
            "SELECT audit_id, event_hash FROM decision_record_audit ORDER BY audit_id DESC LIMIT 1"
        ).fetchone()
        audit_id = previous[0] + 1 if previous else 1
        previous_hash = previous[1] if previous else "0" * 64
        occurred_at = datetime.now(timezone.utc).isoformat()
        event = {"audit_id": audit_id, "occurred_at": occurred_at, "actor_sub": actor_sub,
                 "tenant_id": tenant_id, "action": action, "record_id": record_id,
                 "previous_hash": previous_hash}
        details_json = json.dumps(details, sort_keys=True, separators=(",", ":")) if details is not None else None
        if details_json is not None:
            event["details"] = json.loads(details_json)
        event_hash = hashlib.sha256(json.dumps(event, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        db.execute("INSERT INTO decision_record_audit "
                   "(audit_id, occurred_at, actor_sub, tenant_id, action, record_id, previous_hash, event_hash, details_json) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (audit_id, occurred_at, actor_sub, tenant_id, action, record_id, previous_hash, event_hash, details_json))
        return {**event, "event_hash": event_hash}

    def record_feedback_report_export(self, *, tenant_id: str, actor_sub: str,
                                      report_sha256: str) -> dict:
        """Append a local hash-linked audit event for one exact feedback report digest."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(report_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", report_sha256):
            raise ValueError("report_sha256 must be a lowercase SHA-256 digest")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            event = self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="decision_record.feedback_report.export", record_id=None,
                details={"report_sha256": report_sha256, "report_schema_version": 1},
            )
        return event

    def feedback_report_audit_proof(self, *, tenant_id: str, audit_id: int,
                                    report_sha256: str) -> dict | None:
        """Return tenant-scoped local-chain references for one exported report event."""
        tenant_id = self._validate_tenant_id(tenant_id)
        if not isinstance(audit_id, int) or isinstance(audit_id, bool) or audit_id < 1:
            raise ValueError("audit_id must be a positive integer")
        if not isinstance(report_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", report_sha256):
            raise ValueError("report_sha256 must be a lowercase SHA-256 digest")
        with pinned_private_path(self.path) as sqlite_path:
            uri = sqlite_path.as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
                db.execute("PRAGMA query_only = ON")
                db.execute("BEGIN")
                integrity = self._verify_audit_db(db)
                if not integrity["valid"]:
                    raise AuditChainIntegrityError(
                        f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                    )
                row = db.execute(
                    "SELECT audit_id, occurred_at, actor_sub, tenant_id, action, record_id, "
                    "previous_hash, event_hash, details_json FROM decision_record_audit WHERE audit_id = ?",
                    (audit_id,),
                ).fetchone()
                if row is None or row[3] != tenant_id or row[4] != "decision_record.feedback_report.export":
                    return None
                details = decode_unique_json(row[8]) if row[8] is not None else None
                if details != {"report_sha256": report_sha256, "report_schema_version": 1}:
                    return None
                event = {
                    "audit_id": row[0], "occurred_at": row[1], "actor_sub": row[2],
                    "tenant_id": row[3], "action": row[4], "record_id": row[5],
                    "previous_hash": row[6], "event_hash": row[7], "details": details,
                }
                predecessor = db.execute(
                    "SELECT audit_id, event_hash FROM decision_record_audit WHERE audit_id = ?",
                    (audit_id - 1,),
                ).fetchone() if audit_id > 1 else None
                predecessor_ref = {
                    "audit_id": predecessor[0] if predecessor else 0,
                    "event_hash": predecessor[1] if predecessor else "0" * 64,
                }
                head = db.execute(
                    "SELECT audit_id, event_hash FROM decision_record_audit ORDER BY audit_id DESC LIMIT 1"
                ).fetchone()
                if (row[6] != predecessor_ref["event_hash"] or head is None
                        or head[0] < audit_id or (head[0] == audit_id and head[1] != row[7])):
                    raise AuditChainIntegrityError("feedback export audit proof does not match the verified local chain")
                proof_core = {
                    "schema": "aetherstack.decision-feedback-audit-proof/1",
                    "schema_version": 1,
                    "tenant_id": tenant_id,
                    "report_sha256": report_sha256,
                    "audit_event": event,
                    "predecessor": predecessor_ref,
                    "current_chain_head": {"audit_id": head[0], "event_hash": head[1]},
                    "audit_chain_event_count": integrity["event_count"],
                    "local_chain_verified": True,
                    "issuer_authenticated": False,
                    "independently_anchored": False,
                    "anti_rollback_protection": False,
                }
                return {**proof_core, "proof_sha256": hashlib.sha256(json.dumps(
                    proof_core, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                ).encode("utf-8")).hexdigest()}

    def append_operator_event(self, record_id: str, *, tenant_id: str, actor_sub: str,
                              action: str, details: dict) -> dict | None:
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(record_id, str) or not record_id or len(record_id) > 200 or "\x00" in record_id:
            raise ValueError("record_id must be a non-empty identifier of at most 200 characters")
        if action not in {"decision_record.operator_decision", "decision_record.outcome"}:
            raise ValueError("unsupported operator event")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            exists = db.execute("SELECT payload_json FROM decision_records WHERE id = ? AND tenant_id = ?",
                                (record_id, tenant_id)).fetchone()
            if not exists:
                return None
            details = dict(details)
            if action == "decision_record.operator_decision" and details.get("reviewed_packet_basis_sha256"):
                latest_feedback = db.execute(
                    "SELECT COALESCE(MAX(audit_id), 0) FROM decision_record_audit "
                    "WHERE tenant_id = ? AND record_id = ? AND action IN "
                    "('decision_record.operator_decision', 'decision_record.outcome')",
                    (tenant_id, record_id),
                ).fetchone()[0]
                if details.get("review_basis_feedback_cursor") != latest_feedback:
                    raise StaleDecisionReviewPacket("review packet has new operator feedback; export it again")
                record_payload = json.loads(exists[0])
                prior_outcomes = db.execute(
                    "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? AND record_id = ? "
                    "AND action = 'decision_record.outcome' ORDER BY audit_id",
                    (tenant_id, record_id),
                ).fetchall()
                currently_accepted_bindings = {}
                for (outcome_json,) in prior_outcomes:
                    outcome_details = decode_unique_json(outcome_json) if outcome_json else {}
                    binding = self._provider_review_outcome_binding(db, outcome_details, record_payload, tenant_id)
                    if (binding and binding.get("status") == "accepted_for_record_preregistration"
                            and isinstance(outcome_details.get("provider_review_bundle_sha256"), str)):
                        currently_accepted_bindings[outcome_details["provider_review_bundle_sha256"]] = binding
                expected_bundle_digests = sorted(currently_accepted_bindings)
                expected_bundle_verifications = [currently_accepted_bindings[digest] for digest in expected_bundle_digests]
                if details.get("reviewed_provider_review_bundle_sha256s") != expected_bundle_digests:
                    raise ValueError("reviewed provider-review bundle digests do not match current accepted outcome evidence")
                if details.get("reviewed_provider_review_bundle_verifications") != expected_bundle_verifications:
                    raise ValueError("reviewed provider-review bundle proofs do not match current accepted outcome evidence")
                prior_decision_rows = db.execute(
                    "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? AND record_id = ? "
                    "AND action = 'decision_record.operator_decision' ORDER BY audit_id",
                    (tenant_id, record_id),
                ).fetchall()
                previously_reviewed = set()
                prior_measurement_exists = False
                for (decision_json,) in prior_decision_rows:
                    prior_details = decode_unique_json(decision_json) if decision_json else {}
                    previously_reviewed.update(prior_details.get("reviewed_provider_review_bundle_sha256s", []))
                    prior_measurement_exists = prior_measurement_exists or isinstance(
                        prior_details.get("review_choice_measurement"), dict
                    )
                preregistration_id = record_payload.get("preregistration_id")
                preregistration = None
                preregistration_sha256 = None
                if preregistration_id:
                    preregistration_row = db.execute(
                        "SELECT payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                        (preregistration_id, tenant_id),
                    ).fetchone()
                    if preregistration_row:
                        preregistration = decode_unique_json(preregistration_row[0])
                        preregistration_sha256 = hashlib.sha256(
                            preregistration_row[0].encode("utf-8")
                        ).hexdigest()
                baseline_choice = (preregistration or {}).get("initial_operator_choice")
                if currently_accepted_bindings:
                    if prior_measurement_exists or previously_reviewed:
                        measurement_status = "repeated_follow_up"
                    elif baseline_choice is None:
                        measurement_status = "baseline_not_preregistered"
                    elif details.get("choice") == "defer":
                        measurement_status = "followup_deferred"
                    else:
                        measurement_status = "first_packet_linked_follow_up"
                    details["review_choice_measurement"] = {
                        "schema": "aetherstack.review-choice-measurement/1",
                        "status": measurement_status,
                        "preregistration_id": preregistration_id,
                        "preregistration_payload_sha256": preregistration_sha256,
                        "baseline_choice": baseline_choice,
                        "baseline_source": ("preregistered_initial_operator_choice"
                                             if baseline_choice is not None else "not_preregistered"),
                        "followup_choice": details.get("choice"),
                        "followup_source": "first_packet_linked_operator_decision_after_accepted_package",
                        "reviewed_provider_review_bundle_sha256s": sorted(currently_accepted_bindings),
                        "choice_changed": (baseline_choice != details.get("choice")
                                           if baseline_choice is not None else None),
                        "followup_deferred": details.get("choice") == "defer",
                        "causal_interpretation": False,
                    }
                if not re.fullmatch(r"[0-9a-f]{64}", str(details.get("reviewed_packet_basis_sha256", ""))):
                    raise ValueError("reviewed packet basis SHA-256 is malformed")
                saved = json.loads(exists[0])
                prediction = (saved.get("prediction_assessment") or {}).get("predicted_policy")
                choice_policy = {
                    "adopt_aetherstack": "aetherstack",
                    "adopt_serving_planner": "servingPlanner",
                    "retain_incumbent": "incumbent",
                }.get(details.get("choice"))
                if details.get("choice") == "defer":
                    expected_effect = "deferred"
                elif prediction is None:
                    expected_effect = "no_registered_recommendation"
                elif choice_policy == prediction:
                    expected_effect = "retained_recommendation"
                else:
                    expected_effect = "changed_recommendation"
                if details.get("recommendation_effect") != expected_effect:
                    raise ValueError("recommendation effect does not match the recorded forecast and operator choice")
            if action == "decision_record.outcome":
                metric_sets = details.get("observed_policy_metrics")
                protocol = None
                record_row = db.execute(
                    "SELECT payload_json FROM decision_records WHERE id = ? AND tenant_id = ?",
                    (record_id, tenant_id),
                ).fetchone()
                record_payload = json.loads(record_row[0]) if record_row else {}
                if metric_sets is not None:
                    preregistration_id = record_payload.get("preregistration_id")
                    if preregistration_id:
                        protocol_row = db.execute(
                            "SELECT payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                            (preregistration_id, tenant_id),
                        ).fetchone()
                        if protocol_row is not None:
                            protocol = json.loads(protocol_row[0])
                            protocol["_frozen_trial_protocol_integrity"] = self._frozen_trial_protocol_integrity(
                                protocol, tenant_id
                            )
                binding = self._provider_review_outcome_binding(db, details, record_payload, tenant_id)
                details = _verify_outcome_event_details(
                    details, record_payload, protocol, self.source_root,
                    tenant_id, self.private_evidence_root, binding,
                )
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                               action=action, record_id=record_id, details=details)
        return {"record_id": record_id, "action": action, "actor_sub": actor_sub, "details": details}

    def verify_audit_chain(self) -> dict:
        with self._connect() as db:
            return self._verify_audit_db(db)

    def preflight_operator_outcome(self, record_id: str, *, tenant_id: str,
                                   details: dict) -> dict | None:
        """Verify a prospective outcome against tenant state without writing an audit event."""
        tenant_id = self._validate_tenant_id(tenant_id)
        if not isinstance(record_id, str) or not record_id or len(record_id) > 200 or "\x00" in record_id:
            raise ValueError("record_id must be a non-empty identifier of at most 200 characters")
        with pinned_private_path(self.path) as sqlite_path:
            uri = sqlite_path.as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
                db.execute("PRAGMA query_only = ON")
                db.execute("BEGIN")
                audit = self._verify_audit_db(db)
                if not audit["valid"]:
                    raise AuditChainIntegrityError("decision audit history failed integrity verification")
                row = db.execute(
                    "SELECT payload_json FROM decision_records WHERE id = ? AND tenant_id = ?",
                    (record_id, tenant_id),
                ).fetchone()
                if row is None:
                    return None
                record_payload = json.loads(row[0])
                preregistration = None
                if details.get("observed_policy_metrics") is not None or details.get("provider_review_bundle_sha256"):
                    preregistration_id = record_payload.get("preregistration_id")
                    if preregistration_id:
                        prereg_row = db.execute(
                            "SELECT payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                            (preregistration_id, tenant_id),
                        ).fetchone()
                        if prereg_row is not None:
                            preregistration = json.loads(prereg_row[0])
                            preregistration["_frozen_trial_protocol_integrity"] = (
                                self._frozen_trial_protocol_integrity(preregistration, tenant_id)
                            )
                binding = self._provider_review_outcome_binding(db, details, record_payload, tenant_id)
                verified_details = _verify_outcome_event_details(
                    details, record_payload, preregistration, self.source_root,
                    tenant_id, self.private_evidence_root, binding,
                )
                return {
                    "record_id": record_id,
                    "preflight_only": True,
                    "record_written": False,
                    "details": verified_details,
                }

    def record_private_evidence_action(
        self, *, actor_sub: str, tenant_id: str, action: str, record_id: str | None
    ) -> None:
        """Append private-evidence lifecycle metadata to the existing hash-linked audit chain."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        allowed_actions = {
            "private_evidence.import",
            "private_evidence.list",
            "private_evidence.export",
            "private_evidence.delete",
            "private_evidence.compare",
            "private_evidence.bundle_import",
            "private_evidence.bundle_export",
            "private_evidence.bundle_reconciliation_history",
            "private_evidence.bundle_retention_receipt_verification",
        }
        if action not in allowed_actions:
            raise ValueError("unsupported private evidence audit action")
        if record_id is not None and (
            not isinstance(record_id, str) or not record_id or len(record_id) > 200 or "\x00" in record_id
        ):
            raise ValueError("record_id must be a stable identifier of at most 200 characters")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(
                db,
                actor_sub=actor_sub,
                tenant_id=tenant_id,
                action=action,
                record_id=record_id,
            )

    def record_provider_review_bundle_reconciliation(
        self, *, actor_sub: str, tenant_id: str, bundle_sha256: str,
        preregistration_id: str, preregistration_sha256: str,
        policy_sequence: int | None, policy_sha256: str | None,
        outcome: str, reason_code: str | None, report_sha256: str | None,
        authorization_role: str,
    ) -> dict:
        """Append an accepted or rejected tenant package-review attempt."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not re.fullmatch(r"[0-9a-f]{64}", bundle_sha256):
            raise ValueError("provider_review_bundle_digest_invalid")
        if (not isinstance(preregistration_id, str) or not preregistration_id.strip()
                or len(preregistration_id) > 200
                or not re.fullmatch(r"[0-9a-f]{64}", preregistration_sha256)):
            raise ValueError("provider_review_bundle_preregistration_binding_invalid")
        if authorization_role != PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE:
            raise ValueError("provider_review_bundle_reconciliation_requires_reviewer_role")
        if outcome not in {"accepted", "rejected"}:
            raise ValueError("provider_review_bundle_reconciliation_outcome_invalid")
        if (policy_sequence is None) != (policy_sha256 is None):
            raise ValueError("provider_review_bundle_policy_binding_invalid")
        if policy_sequence is not None and (type(policy_sequence) is not int or policy_sequence < 1):
            raise ValueError("provider_review_bundle_policy_binding_invalid")
        if policy_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", policy_sha256):
            raise ValueError("provider_review_bundle_policy_binding_invalid")
        if outcome == "accepted":
            if reason_code is not None or not isinstance(report_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", report_sha256):
                raise ValueError("provider_review_bundle_acceptance_evidence_invalid")
        elif (not isinstance(reason_code, str) or not re.fullmatch(r"[a-z0-9_]{1,100}", reason_code)
                or report_sha256 is not None):
            raise ValueError("provider_review_bundle_rejection_evidence_invalid")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            policy_rows = db.execute(
                "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'provider_review.manifest_pin_policy' ORDER BY audit_id", (tenant_id,),
            ).fetchall()
            current_policy = decode_unique_json(policy_rows[-1][0]) if policy_rows else None
            current_policy_key = ((current_policy.get("sequence"), current_policy.get("policy_sha256"))
                if current_policy else (None, None))
            if current_policy_key != (policy_sequence, policy_sha256):
                raise ValueError("provider_review_manifest_pin_policy_changed_during_reconciliation")
            preregistration_row = db.execute(
                "SELECT created_at, payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                (preregistration_id, tenant_id),
            ).fetchone()
            if preregistration_row is None or hashlib.sha256(
                    preregistration_row[1].encode("utf-8")).hexdigest() != preregistration_sha256:
                raise ValueError("provider_review_bundle_preregistration_binding_invalid")
            preregistration_value = decode_unique_json(preregistration_row[1])
            if (not isinstance(preregistration_value.get("planned_matched_block_count"), int)
                    or type(preregistration_value.get("planned_matched_block_count")) is not int):
                raise ValueError("provider_review_bundle_requires_matched_preregistration")
            rows = db.execute(
                "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'provider_review.bundle_reconciliation' AND record_id = ? ORDER BY audit_id",
                (tenant_id, bundle_sha256),
            ).fetchall()
            prior = decode_unique_json(rows[-1][0]) if rows else None
            details = {"attempt_sequence": len(rows) + 1,
                "supersedes_attempt_sha256": prior.get("attempt_sha256") if prior else None,
                "preregistration_id": preregistration_id,
                "preregistration_sha256": preregistration_sha256,
                "policy_sequence": policy_sequence, "policy_sha256": policy_sha256,
                "outcome": outcome, "reason_code": reason_code, "report_sha256": report_sha256,
                "authorization_role": authorization_role, "authorization_changed": False,
                "production_access_granted": False, "held_out_execution_authorized": False,
                "data_rights_verified": False}
            details["attempt_sha256"] = hashlib.sha256(json.dumps(details, sort_keys=True,
                separators=(",", ":")).encode("utf-8")).hexdigest()
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="provider_review.bundle_reconciliation", record_id=bundle_sha256,
                details=details)
        return {"audit_chain_integrity": "verified", **details}

    def provider_review_bundle_reconciliation_history(
        self, bundle_sha256: str, *, tenant_id: str, limit: int = 25,
        before_audit_id: int | None = None,
    ) -> dict:
        """Return tenant-local attempts with current policy/preregistration freshness checks."""
        tenant_id = self._validate_tenant_id(tenant_id)
        if not re.fullmatch(r"[0-9a-f]{64}", bundle_sha256):
            raise ValueError("provider_review_bundle_digest_invalid")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("provider_review_bundle_history_limit_invalid")
        if before_audit_id is not None and (
            type(before_audit_id) is not int or before_audit_id < 1
        ):
            raise ValueError("provider_review_bundle_history_cursor_invalid")
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            current_policy_row = db.execute(
                "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'provider_review.manifest_pin_policy' ORDER BY audit_id DESC LIMIT 1",
                (tenant_id,),
            ).fetchone()
            current_policy = decode_unique_json(current_policy_row[0]) if current_policy_row else None
            total_attempts = db.execute(
                "SELECT COUNT(*) FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'provider_review.bundle_reconciliation' AND record_id = ?",
                (tenant_id, bundle_sha256),
            ).fetchone()[0]
            latest_row = db.execute(
                "SELECT audit_id FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'provider_review.bundle_reconciliation' AND record_id = ? "
                "ORDER BY audit_id DESC LIMIT 1",
                (tenant_id, bundle_sha256),
            ).fetchone()
            latest_id = latest_row[0] if latest_row else None
            cursor_sql = " AND audit_id < ?" if before_audit_id is not None else ""
            cursor_values = (before_audit_id,) if before_audit_id is not None else ()
            rows = db.execute(
                "SELECT audit_id, tenant_id, action, record_id, occurred_at, actor_sub, "
                "previous_hash, event_hash, details_json "
                "FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'provider_review.bundle_reconciliation' AND record_id = ?"
                + cursor_sql + " ORDER BY audit_id DESC LIMIT ?",
                (tenant_id, bundle_sha256, *cursor_values, limit),
            ).fetchall()
            attempts = []
            for row in rows:
                audit_id, event_tenant_id, action, record_id, occurred_at, actor_sub, previous_hash, event_hash, details_raw = row
                details = decode_unique_json(details_raw)
                audit_event = {
                    "audit_id": audit_id,
                    "occurred_at": occurred_at,
                    "actor_sub": actor_sub,
                    "tenant_id": event_tenant_id,
                    "action": action,
                    "record_id": record_id,
                    "previous_hash": previous_hash,
                    "details": details,
                    "event_hash": event_hash,
                }
                preregistration = db.execute(
                    "SELECT payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                    (details["preregistration_id"], tenant_id),
                ).fetchone()
                preregistration_current = bool(preregistration) and hashlib.sha256(
                    preregistration[0].encode("utf-8")
                ).hexdigest() == details["preregistration_sha256"]
                policy_current = (
                    (current_policy.get("sequence"), current_policy.get("policy_sha256"))
                    if current_policy else (None, None)
                ) == (details["policy_sequence"], details["policy_sha256"])
                is_latest = audit_id == latest_id
                attempts.append({
                    "audit_id": audit_id,
                    "occurred_at": occurred_at,
                    "actor_sub": actor_sub,
                    "audit_event_sha256": event_hash,
                    "audit_event": audit_event,
                    **details,
                    "is_latest_attempt": is_latest,
                    "preregistration_current": preregistration_current,
                    "policy_current": policy_current,
                    "current_basis_matched": preregistration_current and policy_current,
                    "status": "current" if is_latest and preregistration_current and policy_current else "stale",
                })
            has_older = False
            if rows:
                has_older = db.execute(
                    "SELECT 1 FROM decision_record_audit WHERE tenant_id = ? "
                    "AND action = 'provider_review.bundle_reconciliation' AND record_id = ? "
                    "AND audit_id < ? LIMIT 1",
                    (tenant_id, bundle_sha256, rows[-1][0]),
                ).fetchone() is not None
        return {
            "schema": "aetherstack.provider-review-bundle-reconciliation-history/1",
            "tenant_id": tenant_id,
            "bundle_sha256": bundle_sha256,
            "audit_chain_integrity": "verified",
            "current_policy_sequence": current_policy.get("sequence") if current_policy else None,
            "current_policy_sha256": current_policy.get("policy_sha256") if current_policy else None,
            "attempts": attempts,
            "attempt_count_total": total_attempts,
            "attempt_count_returned": len(attempts),
            "history_truncated": total_attempts > len(attempts),
            "before_audit_id": before_audit_id,
            "next_before_audit_id": rows[-1][0] if rows and has_older else None,
            "has_older_attempts": has_older,
            "evidence_use_authorized": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
        }

    def record_production_gate_attestation(
        self, gate_id: str, attestation: ProductionGateAttestation, *,
        tenant_id: str, actor_sub: str, authorization_role: str | None = None,
    ) -> dict:
        """Append an operator-recorded gate review; it never changes runtime policy."""
        if gate_id not in PRODUCTION_GATES:
            raise ValueError("unknown production gate")
        required_role = PRODUCTION_GATES[gate_id]["required_role"]
        if authorization_role is not None and authorization_role != required_role:
            raise ValueError("production gate role does not match the gate")
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(attestation, ProductionGateAttestation):
            attestation = ProductionGateAttestation.model_validate(attestation)
        if attestation.status != "open" and attestation.expires_at <= datetime.now(timezone.utc):
            raise ValueError("accepted production gate reviews must expire in the future")
        details = {"gate_id": gate_id, **attestation.model_dump(mode="json", exclude_none=True)}
        if authorization_role is not None:
            details["authorization_role"] = authorization_role
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="production_gate.attestation", record_id=gate_id, details=details,
            )
        return self.production_gate_statuses(tenant_id=tenant_id)[gate_id]

    def record_production_gate_read(self, *, tenant_id: str, actor_sub: str) -> None:
        """Audit a tenant-scoped production-gate export read without storing credentials."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="production_gate.export_read", record_id=None,
                details={"resource": "tenant_production_gates", "method": "GET"})

    def record_trial_review_attestation(
        self, gate_id: str, attestation: TrialReviewAttestation, *,
        tenant_id: str, actor_sub: str, authorization_role: str, actor_issuer: str | None = None,
    ) -> dict:
        """Append a trial-rights/custody review statement; it never authorizes execution."""
        if gate_id not in TRIAL_REVIEW_GATES:
            raise ValueError("unknown trial review gate")
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        actor_issuer = self._validate_actor_issuer(actor_issuer)
        if not isinstance(attestation, TrialReviewAttestation):
            attestation = TrialReviewAttestation.model_validate(attestation)
        if attestation.status != "open" and attestation.expires_at <= datetime.now(timezone.utc):
            raise ValueError("accepted trial reviews must expire in the future")
        if attestation.status != "open":
            tenant_namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
            try:
                verify_frozen_trial_registration(
                    self.trial_registrations_root, attestation.protocol_sha256, tenant_namespace,
                )
            except (OSError, UnicodeDecodeError, ValueError):
                raise ValueError("satisfied and accepted trial reviews must reference a verified frozen protocol for this tenant") from None
        required_role = TRIAL_REVIEW_GATES[gate_id]["required_role"]
        if authorization_role != required_role:
            raise ValueError("trial review authorization role does not match the gate")
        details = {
            "gate_id": gate_id, "authorization_role": authorization_role,
            **attestation.model_dump(mode="json", exclude_none=True),
        }
        if actor_issuer is not None:
            details["actor_issuer"] = actor_issuer
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if attestation.status != "open":
                latest_row = db.execute(
                    "SELECT r.payload_json FROM decision_preregistrations r "
                    "JOIN decision_record_audit a ON a.record_id = r.id AND a.tenant_id = r.tenant_id "
                    "WHERE r.tenant_id = ? AND a.action = 'decision_preregistration.create' "
                    "ORDER BY a.audit_id DESC LIMIT 1", (tenant_id,),
                ).fetchone()
                try:
                    latest_registration_protocol = (
                        decode_unique_json(latest_row[0]).get("frozen_trial_protocol_sha256")
                        if latest_row is not None else None
                    )
                except (json.JSONDecodeError, ValueError, AttributeError):
                    latest_registration_protocol = None
                if latest_registration_protocol != attestation.protocol_sha256:
                    raise ValueError("satisfied and accepted trial reviews must match the tenant's latest frozen Workbench preregistration")
            self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="trial_review.attestation", record_id=gate_id, details=details,
            )
        return self.trial_review_statuses(tenant_id=tenant_id)[gate_id]

    def trial_review_statuses(self, *, tenant_id: str) -> dict[str, dict]:
        """Read the latest tenant trial review statements from the verified audit history."""
        return self._operator_gate_statuses(
            tenant_id=tenant_id, gates=TRIAL_REVIEW_GATES,
            action="trial_review.attestation", label="trial review",
        )

    def record_provider_audit_review_identity_binding(
        self, *, packet_id: str, packet_sha256: str, receipt_id: str, receipt_sha256: str,
        reviewer_role: str, reviewer_id: str, tenant_id: str, actor_sub: str,
        actor_issuer: str, role_claim: str, roster_sha256: str,
    ) -> dict:
        """Append the OIDC identity that submitted a preverified offline review receipt."""
        tenant_id=self._validate_tenant_id(tenant_id); actor_sub=self._validate_actor_sub(actor_sub)
        actor_issuer=self._validate_actor_issuer(actor_issuer)
        for label,value in (("packet",packet_sha256),("receipt",receipt_sha256),("roster",roster_sha256)):
            if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value):
                raise ValueError(f"{label} SHA-256 is invalid")
        for label,value,limit in (("packet_id",packet_id,200),("receipt_id",receipt_id,200),
                                  ("reviewer_id",reviewer_id,200),("reviewer_role",reviewer_role,100),
                                  ("role_claim",role_claim,100)):
            if not isinstance(value,str) or not value or value!=value.strip() or len(value)>limit or "\x00" in value:
                raise ValueError(f"{label} is invalid")
        if reviewer_role not in {"decision_owner","security_reviewer","identity_reviewer","audit_custodian","data_steward"}:
            raise ValueError("reviewer_role is unsupported")
        details={"packet_id":packet_id,"packet_sha256":packet_sha256,"receipt_id":receipt_id,
            "receipt_sha256":receipt_sha256,"reviewer_role":reviewer_role,"reviewer_id":reviewer_id,
            "oidc_issuer":actor_issuer,"oidc_subject":actor_sub,"role_claim":role_claim,
            "review_roster_sha256":roster_sha256,"identity_authenticated":True,
            "offline_receipt_bytes_verified":False,"authorization_changed":False,
            "production_access_granted":False}
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior=db.execute("SELECT details_json FROM decision_record_audit WHERE tenant_id=? AND action=?",
                (tenant_id,"provider_audit.review_identity_binding")).fetchall()
            if any(decode_unique_json(row[0]).get("receipt_sha256")==receipt_sha256 for row in prior if row[0]):
                raise ValueError("provider_audit_receipt_identity_already_bound")
            self._append_audit(db,actor_sub=actor_sub,tenant_id=tenant_id,
                action="provider_audit.review_identity_binding",record_id=packet_sha256,details=details)
            audit_id=db.execute("SELECT MAX(audit_id) FROM decision_record_audit").fetchone()[0]
        return {"audit_id":audit_id,"tenant_id":tenant_id,**details}

    def provider_audit_review_identity_bindings(self,packet_sha256:str,*,tenant_id:str)->dict:
        tenant_id=self._validate_tenant_id(tenant_id)
        if not isinstance(packet_sha256,str) or not re.fullmatch(r"[0-9a-f]{64}",packet_sha256):
            raise ValueError("packet SHA-256 is invalid")
        with self._connect() as db:
            integrity=self._verify_audit_db(db)
            if not integrity["valid"]: raise AuditChainIntegrityError("decision-record audit history failed integrity verification")
            rows=db.execute("SELECT audit_id,occurred_at,actor_sub,details_json FROM decision_record_audit WHERE tenant_id=? AND action=? AND record_id=? ORDER BY audit_id",
                (tenant_id,"provider_audit.review_identity_binding",packet_sha256)).fetchall()
        bindings=[]
        for audit_id,occurred_at,actor_sub,details_raw in rows:
            details=decode_unique_json(details_raw)
            bindings.append({"audit_id":audit_id,"occurred_at":occurred_at,"actor_sub":actor_sub,**details})
        return {"packet_sha256":packet_sha256,"identity_bindings":bindings,
            "identity_provider_authenticated":bool(bindings),"offline_receipt_bytes_verified":False,
            "authorization_changed":False,"production_access_granted":False}

    def record_trial_readiness_evidence_reference(
        self, reference: TrialReadinessEvidenceReference, *, tenant_id: str,
        actor_sub: str, authorization_role: str,
    ) -> dict:
        """Append a field-owner evidence pointer without completing or approving that field."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(reference, TrialReadinessEvidenceReference):
            reference = TrialReadinessEvidenceReference.model_validate(reference)
        try:
            from scripts.check_matched_trial_readiness import FIELD_GUIDANCE
        except ImportError:
            from ..scripts.check_matched_trial_readiness import FIELD_GUIDANCE
        expected_owner_string = FIELD_GUIDANCE.get(reference.field_name, (None, None))[0]
        assigned_owners = {
            owner.strip().title() for owner in expected_owner_string.split("+")
        } if expected_owner_string else set()
        if reference.owner not in assigned_owners:
            raise ValueError("owner is not assigned to this readiness field")
        required_role = TRIAL_READINESS_OWNER_ROLES.get(reference.owner)
        if required_role is None or authorization_role != required_role:
            raise ValueError("readiness evidence reference authorization role does not match the assigned owner")
        details = {
            **reference.model_dump(mode="json"),
            "authorization_role": authorization_role,
        }
        record_id = hashlib.sha256(
            f"{reference.protocol_sha256}\0{reference.field_name}\0{reference.owner}".encode("utf-8")
        ).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="trial_readiness.evidence_reference", record_id=record_id,
                details=details,
            )
        history = self.trial_readiness_evidence_references(
            tenant_id=tenant_id, protocol_sha256=reference.protocol_sha256,
        )
        return next(
            item for item in reversed(history["references"])
            if item["record_id"] == record_id
        )

    def trial_readiness_evidence_references(
        self, *, tenant_id: str, protocol_sha256: str,
    ) -> dict:
        """Return tenant-scoped field references for one protocol digest, with audit metadata."""
        tenant_id = self._validate_tenant_id(tenant_id)
        if not re.fullmatch(r"[0-9a-f]{64}", protocol_sha256):
            raise ValueError("protocol_sha256 must be a lowercase SHA-256 digest")
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            rows = db.execute(
                "SELECT audit_id, occurred_at, actor_sub, record_id, details_json "
                "FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'trial_readiness.evidence_reference' ORDER BY audit_id",
                (tenant_id,),
            ).fetchall()
        references = []
        for audit_id, occurred_at, actor_sub, record_id, details_json in rows:
            details = decode_unique_json(details_json) if details_json else {}
            if details.get("protocol_sha256") != protocol_sha256:
                continue
            source_check = verify_operator_evidence_reference(
                details["evidence_reference"], details["evidence_sha256"], self.source_root,
                tenant_id=tenant_id, private_evidence_root=self.private_evidence_root,
            )
            references.append({
                "audit_id": audit_id, "occurred_at": occurred_at,
                "actor_sub": actor_sub, "record_id": record_id,
                **details,
                "source_check_status": source_check["status"],
                "source_bytes_verified": source_check["source_bytes_verified"],
                "data_rights_verified": False,
                "held_out_execution_authorized": False,
            })
        return {
            "protocol_sha256": protocol_sha256,
            "references": references,
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
        }

    def record_trial_readiness_handoff_acknowledgement(
        self, acknowledgement: TrialReadinessHandoffAcknowledgement, *,
        tenant_id: str, actor_sub: str, authorization_role: str, reviewed_snapshot: dict,
    ) -> dict:
        """Append the Trial Coordinator's acknowledgement for one exact handoff digest."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(acknowledgement, TrialReadinessHandoffAcknowledgement):
            acknowledgement = TrialReadinessHandoffAcknowledgement.model_validate(acknowledgement)
        expected_role = TRIAL_READINESS_OWNER_ROLES["Trial Coordinator"]
        if authorization_role != expected_role:
            raise ValueError("readiness handoff acknowledgements require the Trial Coordinator role")
        if (not isinstance(reviewed_snapshot, dict)
                or reviewed_snapshot.get("protocol_sha256") != acknowledgement.protocol_sha256
                or reviewed_snapshot.get("handoff_sha256") != acknowledgement.handoff_sha256
                or not isinstance(reviewed_snapshot.get("owner_actions"), list)):
            raise ValueError("reviewed snapshot must match the acknowledged protocol and handoff digests")
        if len(json.dumps(reviewed_snapshot, sort_keys=True, separators=(",", ":")).encode("utf-8")) > 128_000:
            raise ValueError("reviewed snapshot exceeds the audit size limit")
        record_id = hashlib.sha256(
            f"{acknowledgement.protocol_sha256}\0{acknowledgement.handoff_sha256}".encode("utf-8")
        ).hexdigest()
        details = {
            **acknowledgement.model_dump(mode="json"),
            "authorization_role": authorization_role,
            "reviewed_snapshot": reviewed_snapshot,
        }
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="trial_readiness.handoff_acknowledgement", record_id=record_id,
                details=details,
            )
            audit_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
            row = db.execute(
                "SELECT occurred_at, event_hash FROM decision_record_audit WHERE audit_id = ?",
                (audit_id,),
            ).fetchone()
        return {
            **{key: value for key, value in details.items() if key != "reviewed_snapshot"},
            "audit_id": audit_id,
            "occurred_at": row[0],
            "actor_sub": actor_sub,
            "record_id": record_id,
            "event_hash": row[1],
        }

    def trial_readiness_handoff_acknowledgements(
        self, *, tenant_id: str, protocol_sha256: str, current_handoff_sha256: str,
        include_reviewed_snapshot: bool = False,
    ) -> dict:
        """Read tenant acknowledgements and identify those bound to the current snapshot."""
        tenant_id = self._validate_tenant_id(tenant_id)
        if not re.fullmatch(r"[0-9a-f]{64}", protocol_sha256) or not re.fullmatch(r"[0-9a-f]{64}", current_handoff_sha256):
            raise ValueError("protocol and handoff digests must be lowercase SHA-256 values")
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            rows = db.execute(
                "SELECT audit_id, occurred_at, actor_sub, record_id, details_json "
                "FROM decision_record_audit WHERE tenant_id = ? "
                "AND action = 'trial_readiness.handoff_acknowledgement' ORDER BY audit_id",
                (tenant_id,),
            ).fetchall()
        acknowledgements = []
        for audit_id, occurred_at, actor_sub, record_id, details_json in rows:
            details = decode_unique_json(details_json) if details_json else {}
            acknowledgements.append({
                "audit_id": audit_id, "occurred_at": occurred_at,
                "actor_sub": actor_sub, "record_id": record_id,
                **{key: value for key, value in details.items()
                   if include_reviewed_snapshot or key != "reviewed_snapshot"},
                "is_current": (
                    details.get("protocol_sha256") == protocol_sha256
                    and details.get("handoff_sha256") == current_handoff_sha256
                ),
            })
        return {
            "protocol_sha256": protocol_sha256,
            "current_handoff_sha256": current_handoff_sha256,
            "acknowledgements": acknowledgements,
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
        }

    def record_evidence_origin_attestation(
        self, attestation: EvidenceOriginAttestation, *, tenant_id: str, actor_sub: str,
        authorization_role: str,
    ) -> dict:
        """Append a source-digest-bound, revocable Data Steward statement; never grants trial access."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(attestation, EvidenceOriginAttestation):
            attestation = EvidenceOriginAttestation.model_validate(attestation)
        if authorization_role != TRIAL_EVIDENCE_ORIGIN_ROLE:
            raise ValueError("evidence origin attestations require the Data Steward role")
        if attestation.status == "attested" and attestation.expires_at <= datetime.now(timezone.utc):
            raise ValueError("active evidence origin attestations must expire in the future")
        tenant_namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
        try:
            verify_frozen_trial_registration(
                self.trial_registrations_root, attestation.protocol_sha256, tenant_namespace,
            )
        except (OSError, UnicodeDecodeError, ValueError):
            raise ValueError("evidence origin attestation must reference a verified frozen protocol for this tenant") from None
        if attestation.status == "attested":
            source_check = verify_operator_evidence_reference(
                attestation.source_reference, attestation.source_sha256, self.source_root,
                tenant_id=tenant_id, private_evidence_root=self.private_evidence_root,
            )
            if source_check.get("source_bytes_verified") is not True:
                raise ValueError("mapped source bytes must currently match their SHA-256 under an approved evidence root")
            approval_check = verify_operator_evidence_reference(
                attestation.approval_reference, attestation.approval_sha256, self.source_root,
                tenant_id=tenant_id, private_evidence_root=self.private_evidence_root,
            )
            if approval_check.get("source_bytes_verified") is not True:
                raise ValueError("Data Steward approval evidence bytes must currently match their SHA-256")
        details = {
            "authorization_role": authorization_role,
            **attestation.model_dump(mode="json", exclude_none=True),
        }
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute(
                "SELECT details_json FROM decision_record_audit WHERE tenant_id = ? AND action = ? "
                "AND record_id = ? ORDER BY audit_id DESC LIMIT 1",
                (tenant_id, "trial_evidence_origin.attestation", attestation.source_sha256),
            ).fetchone()
            if attestation.status == "attested":
                latest_registration = db.execute(
                    "SELECT r.payload_json FROM decision_preregistrations r "
                    "JOIN decision_record_audit a ON a.record_id = r.id AND a.tenant_id = r.tenant_id "
                    "WHERE r.tenant_id = ? AND a.action = 'decision_preregistration.create' "
                    "ORDER BY a.audit_id DESC LIMIT 1", (tenant_id,),
                ).fetchone()
                latest_protocol = (
                    decode_unique_json(latest_registration[0]).get("frozen_trial_protocol_sha256")
                    if latest_registration else None
                )
                if latest_protocol != attestation.protocol_sha256:
                    raise ValueError("active evidence origin attestations must bind the tenant's latest frozen preregistration")
            else:
                if latest is None:
                    raise ValueError("an evidence origin mapping can be revoked only after it was attested")
                try:
                    prior = decode_unique_json(latest[0])
                except (ValueError, json.JSONDecodeError):
                    prior = None
                if (not isinstance(prior, dict) or prior.get("status") != "attested"
                        or prior.get("source_reference") != attestation.source_reference
                        or prior.get("protocol_sha256") != attestation.protocol_sha256
                        or prior.get("evidence_origin") != attestation.evidence_origin
                        or prior.get("rights_scope") != attestation.rights_scope
                        or prior.get("review_scope") != attestation.review_scope):
                    raise ValueError("revocation must identify the exact currently attested source mapping")
            self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="trial_evidence_origin.attestation", record_id=attestation.source_sha256,
                details=details,
            )
        status = self.evidence_origin_attestations(tenant_id=tenant_id)
        return next(mapping for mapping in status["mappings"] if mapping["source_sha256"] == attestation.source_sha256)

    def evidence_origin_attestations(self, *, tenant_id: str) -> dict:
        """Return latest tenant-scoped source mappings with current byte, expiry, and protocol checks."""
        tenant_id = self._validate_tenant_id(tenant_id)
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            rows = db.execute(
                "SELECT audit_id, record_id, occurred_at, actor_sub, details_json "
                "FROM decision_record_audit WHERE tenant_id = ? AND action = ? ORDER BY audit_id",
                (tenant_id, "trial_evidence_origin.attestation"),
            ).fetchall()
        latest_by_digest: dict[str, dict] = {}
        for audit_id, record_id, occurred_at, actor_sub, details_json in rows:
            details = decode_unique_json(details_json) if details_json else None
            if not isinstance(details, dict) or details.get("source_sha256") != record_id:
                raise AuditChainIntegrityError("evidence origin audit event is malformed")
            if details.get("authorization_role") != TRIAL_EVIDENCE_ORIGIN_ROLE:
                raise AuditChainIntegrityError("evidence origin audit event has an invalid authorization role")
            try:
                attestation = EvidenceOriginAttestation.model_validate({
                    key: value for key, value in details.items() if key != "authorization_role"
                })
            except ValidationError:
                raise AuditChainIntegrityError("evidence origin audit event is malformed") from None
            latest_by_digest[record_id] = {
                "audit_id": audit_id, "actor_sub": actor_sub, "occurred_at": occurred_at,
                "authorization_role": details["authorization_role"],
                **attestation.model_dump(mode="json", exclude_none=True),
            }
        mappings = []
        tenant_namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
        for source_sha256, mapping in sorted(latest_by_digest.items()):
            status = mapping["status"]
            source_check = verify_operator_evidence_reference(
                mapping["source_reference"], source_sha256, self.source_root,
                tenant_id=tenant_id, private_evidence_root=self.private_evidence_root,
            )
            protocol_check = "verified"
            try:
                verify_frozen_trial_registration(
                    self.trial_registrations_root, mapping["protocol_sha256"], tenant_namespace,
                )
            except (OSError, UnicodeDecodeError, ValueError):
                protocol_check = "invalid"
            if status == "attested":
                if mapping.get("expires_at") and datetime.fromisoformat(mapping["expires_at"]) <= datetime.now(timezone.utc):
                    status = "expired"
                elif source_check.get("source_bytes_verified") is not True:
                    status = "source_changed_or_unavailable"
                elif protocol_check != "verified":
                    status = "protocol_invalid"
                elif mapping.get("approval_reference") and verify_operator_evidence_reference(
                    mapping["approval_reference"], mapping["approval_sha256"], self.source_root,
                    tenant_id=tenant_id, private_evidence_root=self.private_evidence_root,
                ).get("source_bytes_verified") is not True:
                    status = "approval_changed_or_unavailable"
            mappings.append({
                **mapping, "status": status, "recorded_status": mapping["status"],
                "source_bytes_verified": source_check.get("source_bytes_verified") is True,
                "frozen_protocol_integrity": protocol_check,
                "mapping_claim_attested": mapping["status"] == "attested",
                "data_rights_verified": False,
            })
        return {
            "scope": "authenticated_tenant", "mappings": mappings,
            "data_rights_verified": False, "held_out_execution_authorized": False,
            "production_access_granted": False,
            "note": "Data Steward statements are attributed, source-digest-bound, expiring, and revocable. Their recorded conclusions do not independently verify legal rights or authorize production or held-out access.",
        }

    def _evidence_origin_mapping_qualifiers(
        self, *, tenant_id: str, source_pairs: list[tuple[str, str]],
    ) -> list[dict]:
        """Join only exact source-reference/digest mappings; missing mappings remain explicitly unmapped."""
        current = self.evidence_origin_attestations(tenant_id=tenant_id)["mappings"]
        by_pair = {(item["source_reference"], item["source_sha256"]): item for item in current}
        qualifiers = []
        for reference, digest in sorted(set((ref, sha.lower()) for ref, sha in source_pairs)):
            mapping = by_pair.get((reference, digest))
            qualifiers.append({
                "source_reference": reference, "source_sha256": digest,
                "status": mapping["status"] if mapping else "unmapped",
                "recorded_status": mapping.get("recorded_status") if mapping else None,
                "evidence_origin": mapping.get("evidence_origin") if mapping else None,
                "rights_scope": mapping.get("rights_scope") if mapping else None,
                "review_scope": mapping.get("review_scope") if mapping else None,
                "protocol_sha256": mapping.get("protocol_sha256") if mapping else None,
                "expires_at": mapping.get("expires_at") if mapping else None,
                "approval_reference": mapping.get("approval_reference") if mapping else None,
                "approval_sha256": mapping.get("approval_sha256") if mapping else None,
                "actor_sub": mapping.get("actor_sub") if mapping else None,
                "occurred_at": mapping.get("occurred_at") if mapping else None,
                "authorization_role": mapping.get("authorization_role") if mapping else None,
                "source_bytes_verified": mapping.get("source_bytes_verified", False) if mapping else False,
                "frozen_protocol_integrity": mapping.get("frozen_protocol_integrity") if mapping else None,
                "mapping_claim_attested": mapping.get("mapping_claim_attested", False) if mapping else False,
                "data_rights_verified": False,
            })
        return qualifiers

    def production_gate_statuses(self, *, tenant_id: str) -> dict[str, dict]:
        """Read latest per-tenant gate statements from the verified audit history."""
        return self._operator_gate_statuses(
            tenant_id=tenant_id, gates=PRODUCTION_GATES,
            action="production_gate.attestation", label="production gate",
        )

    @staticmethod
    def _validate_restore_id(restore_id: str) -> str:
        if not isinstance(restore_id, str):
            raise ValueError("restore_id must be a canonical UUID")
        try:
            parsed = uuid.UUID(restore_id)
        except (ValueError, AttributeError, TypeError):
            raise ValueError("restore_id must be a canonical UUID") from None
        if str(parsed) != restore_id.lower():
            raise ValueError("restore_id must be a canonical UUID")
        return str(parsed)

    def record_restore_acceptance(
        self, restore_id: str, stage: str, attestation: RestoreAcceptanceAttestation, *,
        tenant_id: str, actor_sub: str, authorization_role: str,
    ) -> dict:
        """Append a scoped owner statement; recovery acceptance never changes authorization."""
        restore_id = self._validate_restore_id(restore_id)
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        definition = RESTORE_ACCEPTANCE_STAGES.get(stage)
        if definition is None:
            raise ValueError("unknown restore acceptance stage")
        if authorization_role != definition["required_role"]:
            raise ValueError("restore acceptance role does not match the stage")
        if not isinstance(attestation, RestoreAcceptanceAttestation):
            attestation = RestoreAcceptanceAttestation.model_validate(attestation)
        details = {
            "restore_id": restore_id,
            "stage": stage,
            "authorization_role": authorization_role,
            **attestation.model_dump(mode="json"),
        }
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(
                db, actor_sub=actor_sub, tenant_id=tenant_id,
                action="workbench_restore.acceptance", record_id=restore_id, details=details,
            )
        return self.restore_acceptance_status(restore_id, tenant_id=tenant_id)

    def restore_acceptance_status(self, restore_id: str, *, tenant_id: str) -> dict:
        """Read tenant-scoped append-only restore statements and their latest stage values."""
        restore_id = self._validate_restore_id(restore_id)
        tenant_id = self._validate_tenant_id(tenant_id)
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            rows = db.execute(
                "SELECT audit_id, occurred_at, actor_sub, previous_hash, event_hash, details_json "
                "FROM decision_record_audit "
                "WHERE tenant_id = ? AND action = ? AND record_id = ? ORDER BY audit_id",
                (tenant_id, "workbench_restore.acceptance", restore_id),
            ).fetchall()
        events = []
        latest = {}
        for audit_id, occurred_at, actor_sub, previous_hash, event_hash, details_json in rows:
            try:
                details = decode_unique_json(details_json) if details_json is not None else None
                stage = details.get("stage") if isinstance(details, dict) else None
                role = details.get("authorization_role") if isinstance(details, dict) else None
                definition = RESTORE_ACCEPTANCE_STAGES.get(stage)
                if (not isinstance(details, dict) or details.get("restore_id") != restore_id
                        or definition is None or role != definition["required_role"]):
                    raise ValueError("invalid recovery attestation metadata")
                attestation = RestoreAcceptanceAttestation.model_validate({
                    key: value for key, value in details.items()
                    if key not in {"restore_id", "stage", "authorization_role"}
                })
            except (AttributeError, ValidationError, ValueError, json.JSONDecodeError):
                raise AuditChainIntegrityError("restore acceptance audit event is malformed") from None
            event = {
                "audit_id": audit_id, "restore_id": restore_id, "tenant_id": tenant_id,
                "action": "workbench_restore.acceptance", "record_id": restore_id, "stage": stage,
                "status": attestation.status, "rationale": attestation.rationale,
                "review_scope": attestation.review_scope,
                "evidence_reference": attestation.evidence_reference,
                "evidence_sha256": attestation.evidence_sha256,
                "authorization_role": role, "actor_sub": actor_sub, "occurred_at": occurred_at,
                "audit": {"previous_hash": previous_hash, "event_hash": event_hash},
                "details": details,
            }
            events.append(event)
            latest[stage] = event
        latest_stages = {
            stage: latest[stage] if stage in latest else {
                "status": "open", "authorization_role": definition["required_role"],
            }
            for stage, definition in RESTORE_ACCEPTANCE_STAGES.items()
        }
        checklist_complete = all(item["status"] == "accepted" for item in latest_stages.values())
        return {
            "restore_id": restore_id,
            "tenant_id": tenant_id,
            "events": events,
            "stages": latest_stages,
            "owner_checklist_complete": checklist_complete,
            "production_access_granted": False,
            "held_out_execution_authorized": False,
            "recovery_semantics": {
                "checklist_completion_is_live_cutover_approval": False,
                "acceptance_events_performed_restore": False,
                "live_cutover_authorized": False,
            },
            "note": "Restore acceptance statements are append-only operator records and never authorize deployment or held-out access.",
        }

    def restore_acceptance_packet(self, restore_id: str, *, tenant_id: str) -> dict:
        """Build a tenant-scoped handoff packet from a verified audit snapshot."""
        restore_id = self._validate_restore_id(restore_id)
        tenant_id = self._validate_tenant_id(tenant_id)
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            tail = db.execute(
                "SELECT event_hash FROM decision_record_audit ORDER BY audit_id DESC LIMIT 1"
            ).fetchone()
        report = self.restore_acceptance_status(restore_id, tenant_id=tenant_id)
        packet = {
            "schema_version": 1,
            "packet_type": "aetherstack.restore_acceptance",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "restore_id": restore_id,
            "tenant_id": tenant_id,
            "events": report["events"],
            "stages": report["stages"],
            "owner_checklist_complete": report["owner_checklist_complete"],
            "authorization": {
                "production_access_granted": False,
                "held_out_execution_authorized": False,
            },
            "recovery_semantics": {
                "checklist_completion_is_live_cutover_approval": False,
                "acceptance_events_performed_restore": False,
                "live_cutover_authorized": False,
            },
            "audit_integrity_at_export": {
                "verified": True,
                "global_event_count": integrity["event_count"],
                "global_terminal_event_hash": tail[0] if tail else "0" * 64,
            },
            "verification_limits": (
                "The packet digest detects packet changes and the event hashes can be recomputed offline. "
                "The audit_integrity_at_export field records the server's chain check; this packet is not "
                "a server signature or detached checkpoint and does not independently authenticate its issuer."
            ),
        }
        canonical = json.dumps(packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        packet["packet_sha256"] = hashlib.sha256(canonical).hexdigest()
        return packet

    def _operator_gate_statuses(
        self, *, tenant_id: str, gates: dict[str, dict], action: str, label: str,
    ) -> dict[str, dict]:
        tenant_id = self._validate_tenant_id(tenant_id)
        statuses = {
            gate_id: {
                "status": "open", "recorded_status": "open", "review_scope": None,
                "expires_at": None, "rationale": None, "evidence_reference": None,
                "evidence_sha256": None, "protocol_sha256": None,
                "protocol_integrity": None,
                "actor_sub": None, "actor_issuer": None, "occurred_at": None,
            "authorization_role": None,
            }
            for gate_id in gates
        }
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            rows = db.execute(
                "SELECT record_id, occurred_at, actor_sub, details_json "
                "FROM decision_record_audit WHERE tenant_id = ? AND action = ? ORDER BY audit_id",
                (tenant_id, action),
            ).fetchall()
            latest_registration_row = db.execute(
                "SELECT r.payload_json FROM decision_preregistrations r "
                "JOIN decision_record_audit a ON a.record_id = r.id AND a.tenant_id = r.tenant_id "
                "WHERE r.tenant_id = ? AND a.action = 'decision_preregistration.create' "
                "ORDER BY a.audit_id DESC LIMIT 1", (tenant_id,),
            ).fetchone()
            try:
                latest_registration_protocol = (
                    decode_unique_json(latest_registration_row[0]).get("frozen_trial_protocol_sha256")
                    if latest_registration_row is not None else None
                )
            except (json.JSONDecodeError, ValueError, AttributeError):
                latest_registration_protocol = None
        for record_id, occurred_at, actor_sub, details_json in rows:
            gate_id = record_id
            details = decode_unique_json(details_json) if details_json is not None else {}
            if gate_id not in statuses or not isinstance(details, dict) or details.get("gate_id") != gate_id:
                raise AuditChainIntegrityError(f"{label} audit event is malformed")
            if action == "trial_review.attestation" and details.get("authorization_role") != gates[gate_id]["required_role"]:
                raise AuditChainIntegrityError("trial review audit event has an invalid authorization role")
            if action == "trial_review.attestation":
                try:
                    self._validate_actor_issuer(details.get("actor_issuer"))
                except ValueError:
                    raise AuditChainIntegrityError("trial review audit event has an invalid OIDC issuer") from None
            if action == "production_gate.attestation" and "authorization_role" in details and details.get("authorization_role") != gates[gate_id]["required_role"]:
                raise AuditChainIntegrityError("production gate audit event has an invalid authorization role")
            try:
                attestation_model = TrialReviewAttestation if action == "trial_review.attestation" else ProductionGateAttestation
                attestation = attestation_model.model_validate(
                    {key: value for key, value in details.items() if key not in {"gate_id", "authorization_role", "actor_issuer"}}
                )
            except ValidationError:
                raise AuditChainIntegrityError(f"{label} audit event is malformed") from None
            statuses[gate_id] = {
                "status": attestation.status,
                "recorded_status": attestation.status,
                "review_scope": attestation.review_scope,
                "expires_at": attestation.expires_at.isoformat() if attestation.expires_at else None,
                "rationale": attestation.rationale,
                "evidence_reference": attestation.evidence_reference,
                "evidence_sha256": attestation.evidence_sha256,
                "protocol_sha256": getattr(attestation, "protocol_sha256", None),
                "actor_sub": actor_sub, "occurred_at": occurred_at,
                "actor_issuer": details.get("actor_issuer"),
                "authorization_role": details.get("authorization_role"),
            }
            if action == "trial_review.attestation" and attestation.status != "open":
                tenant_namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
                try:
                    if attestation.protocol_sha256 != latest_registration_protocol:
                        raise ValueError("trial review does not match the latest Workbench preregistration")
                    verify_frozen_trial_registration(
                        self.trial_registrations_root, attestation.protocol_sha256, tenant_namespace,
                    )
                    statuses[gate_id]["protocol_integrity"] = "verified"
                except (OSError, UnicodeDecodeError, ValueError):
                    statuses[gate_id]["protocol_integrity"] = "invalid"
                if statuses[gate_id]["protocol_integrity"] == "invalid":
                    statuses[gate_id]["status"] = "protocol_invalid"
            if (
                attestation.status != "open"
                and attestation.expires_at <= datetime.now(timezone.utc)
                and statuses[gate_id]["status"] != "protocol_invalid"
            ):
                statuses[gate_id]["status"] = "expired"
        return statuses

    @staticmethod
    def _verify_audit_db(db: sqlite3.Connection) -> dict:
        rows = db.execute("SELECT audit_id, occurred_at, actor_sub, tenant_id, action, record_id, "
                          "previous_hash, event_hash, details_json FROM decision_record_audit ORDER BY audit_id").fetchall()
        previous_hash = "0" * 64
        rights_pin_history: dict[str, list[dict]] = {}
        provider_review_pin_policy_history: dict[str, list[dict]] = {}
        provider_review_reconciliation_history: dict[tuple[str, str], list[dict]] = {}
        for expected_id, row in enumerate(rows, 1):
            audit_id, occurred_at, actor_sub, tenant_id, action, record_id, link, stored_hash, details_json = row
            event = {"audit_id": audit_id, "occurred_at": occurred_at, "actor_sub": actor_sub,
                     "tenant_id": tenant_id, "action": action, "record_id": record_id,
                     "previous_hash": link}
            try:
                details = decode_unique_json(details_json) if details_json is not None else None
            except (json.JSONDecodeError, ValueError):
                return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            if details_json is not None:
                event["details"] = details
            computed = hashlib.sha256(json.dumps(event, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            if audit_id != expected_id or link != previous_hash or computed != stored_hash:
                return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            if action == "source_evidence.rights_trust_manifest_pin":
                required_pin_fields = {
                    "sequence", "action", "manifest_reference", "manifest_sha256", "manifest_id",
                    "current_rights_signer_count", "supersedes_manifest_sha256", "justification",
                    "authorization_role", "approved_by", "authorization_changed", "data_rights_verified",
                    "held_out_execution_authorized", "production_access_granted",
                }
                history = rights_pin_history.setdefault(tenant_id, [])
                prior = history[-1] if history else None
                if (record_id is not None or not isinstance(details, dict)
                        or set(details) != required_pin_fields
                        or details.get("sequence") != len(history) + 1
                        or details.get("action") not in {"approve", "revoke"}
                        or details.get("authorization_role") != SOURCE_RIGHTS_TRUST_PIN_ROLE
                        or details.get("approved_by") != actor_sub
                        or details.get("authorization_changed") is not False
                        or details.get("data_rights_verified") is not False
                        or details.get("held_out_execution_authorized") is not False
                        or details.get("production_access_granted") is not False
                        or not isinstance(details.get("manifest_id"), str)
                        or not details["manifest_id"]
                        or not isinstance(details.get("manifest_reference"), str)
                        or not details["manifest_reference"].startswith("data/evidence/rights-trust-manifests/")
                        or not isinstance(details.get("justification"), str)
                        or not details["justification"].strip()
                        or type(details.get("current_rights_signer_count")) is not int
                        or details["current_rights_signer_count"] < 1):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                digest = details.get("manifest_sha256")
                if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                        or details.get("supersedes_manifest_sha256") != (
                            prior.get("manifest_sha256") if prior else None
                        )):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if details["action"] == "revoke" and (
                    prior is None or prior["action"] != "approve" or digest != prior["manifest_sha256"]
                ):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if details["action"] == "approve" and prior is not None and (
                    prior["action"] == "approve" and digest == prior["manifest_sha256"]
                ):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                history.append(details)
            if action == "provider_review.manifest_pin_policy":
                required_policy_fields = {
                    "sequence", "require_manifest_pin", "supersedes_policy_sha256", "justification",
                    "authorization_role", "authorization_changed", "production_access_granted",
                    "held_out_execution_authorized", "data_rights_verified", "policy_sha256", "set_by",
                }
                history = provider_review_pin_policy_history.setdefault(tenant_id, [])
                prior = history[-1] if history else None
                if (record_id is not None or not isinstance(details, dict)
                        or set(details) != required_policy_fields
                        or details.get("sequence") != len(history) + 1
                        or type(details.get("require_manifest_pin")) is not bool
                        or details.get("supersedes_policy_sha256") != (
                            prior.get("policy_sha256") if prior else None
                        )
                        or details.get("authorization_role") != PROVIDER_REVIEW_PACKAGE_POLICY_ROLE
                        or details.get("set_by") != actor_sub
                        or details.get("authorization_changed") is not False
                        or details.get("production_access_granted") is not False
                        or details.get("held_out_execution_authorized") is not False
                        or details.get("data_rights_verified") is not False
                        or not isinstance(details.get("justification"), str)
                        or not details["justification"].strip()
                        or not isinstance(details.get("policy_sha256"), str)
                        or not re.fullmatch(r"[0-9a-f]{64}", details["policy_sha256"])):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                core = {key: value for key, value in details.items() if key not in {"policy_sha256", "set_by"}}
                computed_policy = hashlib.sha256(
                    json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                if computed_policy != details["policy_sha256"] or (
                    prior is not None and details["require_manifest_pin"] == prior["require_manifest_pin"]
                ):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                history.append(details)
            if action == "provider_review.bundle_reconciliation":
                required_reconciliation_fields = {
                    "attempt_sequence", "supersedes_attempt_sha256", "policy_sequence", "policy_sha256",
                    "preregistration_id", "preregistration_sha256",
                    "outcome", "reason_code", "report_sha256", "authorization_role",
                    "authorization_changed", "production_access_granted",
                    "held_out_execution_authorized", "data_rights_verified", "attempt_sha256",
                }
                valid_record_id = isinstance(record_id, str) and re.fullmatch(r"[0-9a-f]{64}", record_id)
                key = (tenant_id, record_id or "")
                history = provider_review_reconciliation_history.setdefault(key, [])
                prior = history[-1] if history else None
                if (not valid_record_id or not isinstance(details, dict)
                        or set(details) != required_reconciliation_fields
                        or details.get("attempt_sequence") != len(history) + 1
                        or details.get("supersedes_attempt_sha256") != (
                            prior.get("attempt_sha256") if prior else None
                        )
                        or details.get("authorization_role") != PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE
                        or details.get("authorization_changed") is not False
                        or details.get("production_access_granted") is not False
                        or details.get("held_out_execution_authorized") is not False
                        or details.get("data_rights_verified") is not False):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if prior is not None and (
                        prior.get("preregistration_id") != details.get("preregistration_id")
                        or prior.get("preregistration_sha256") != details.get("preregistration_sha256")):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if (not isinstance(details.get("preregistration_id"), str)
                        or not details["preregistration_id"] or len(details["preregistration_id"]) > 200
                        or not isinstance(details.get("preregistration_sha256"), str)
                        or not re.fullmatch(r"[0-9a-f]{64}", details["preregistration_sha256"])):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                preregistration_row = db.execute(
                    "SELECT created_at, payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                    (details["preregistration_id"], tenant_id),
                ).fetchone()
                if (preregistration_row is None or preregistration_row[0] > occurred_at
                        or hashlib.sha256(preregistration_row[1].encode("utf-8")).hexdigest()
                        != details["preregistration_sha256"]):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                try:
                    preregistration_value = decode_unique_json(preregistration_row[1])
                except (json.JSONDecodeError, ValueError):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if type(preregistration_value.get("planned_matched_block_count")) is not int:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if ((details.get("policy_sequence") is None) != (details.get("policy_sha256") is None)
                        or (details.get("policy_sequence") is not None and
                            (type(details["policy_sequence"]) is not int or details["policy_sequence"] < 1))
                        or (details.get("policy_sha256") is not None and
                            not re.fullmatch(r"[0-9a-f]{64}", details["policy_sha256"]))):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                current_policy_history = provider_review_pin_policy_history.get(tenant_id, [])
                observed_policy_key = ((current_policy_history[-1]["sequence"],
                    current_policy_history[-1]["policy_sha256"]) if current_policy_history else (None, None))
                if observed_policy_key != (details["policy_sequence"], details["policy_sha256"]):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if details.get("outcome") == "accepted":
                    if (details.get("reason_code") is not None
                            or not isinstance(details.get("report_sha256"), str)
                            or not re.fullmatch(r"[0-9a-f]{64}", details["report_sha256"])):
                        return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                elif details.get("outcome") == "rejected":
                    if (not isinstance(details.get("reason_code"), str)
                            or not re.fullmatch(r"[a-z0-9_]{1,100}", details["reason_code"])
                            or details.get("report_sha256") is not None):
                        return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                else:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                core = {field: value for field, value in details.items() if field != "attempt_sha256"}
                computed_attempt = hashlib.sha256(json.dumps(core, sort_keys=True,
                    separators=(",", ":")).encode("utf-8")).hexdigest()
                if computed_attempt != details["attempt_sha256"]:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                history.append(details)
            if action == "decision_record.create" and isinstance(details, dict):
                expected_record_hash = details.get("record_state_sha256")
                if expected_record_hash is not None:
                    record_row = db.execute(
                        "SELECT id, tenant_id, created_at, payload_json FROM decision_records WHERE id = ? AND tenant_id = ?",
                        (record_id, tenant_id),
                    ).fetchone()
                    state_hash = None
                    if record_row is not None:
                        record_state = {
                            "id": record_row[0], "tenant_id": record_row[1],
                            "created_at": record_row[2], "payload_json": record_row[3],
                        }
                        state_hash = hashlib.sha256(
                            json.dumps(record_state, sort_keys=True, separators=(",", ":")).encode("utf-8")
                        ).hexdigest()
                    if (
                        not isinstance(expected_record_hash, str)
                        or state_hash != expected_record_hash
                    ):
                        return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            if action == "decision_preregistration.create" and details_json is not None:
                registration_row = db.execute(
                    "SELECT created_at, payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                    (record_id, tenant_id),
                ).fetchone()
                try:
                    persisted_registration = (
                        decode_unique_json(registration_row[1]) if registration_row is not None else None
                    )
                except (json.JSONDecodeError, ValueError):
                    persisted_registration = None
                if isinstance(details, dict) and details.get("binding_version") == 1:
                    details_registration = details.get("payload")
                    timestamp_matches = (
                        registration_row is not None
                        and registration_row[0] == details.get("registered_at")
                    )
                else:  # Older audit events stored the preregistration payload directly.
                    details_registration = details
                    timestamp_matches = registration_row is not None
                if not timestamp_matches or persisted_registration != details_registration:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            if action in {"production_gate.attestation", "trial_review.attestation"}:
                gates = PRODUCTION_GATES if action == "production_gate.attestation" else TRIAL_REVIEW_GATES
                if not isinstance(details, dict) or record_id not in gates or details.get("gate_id") != record_id:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                try:
                    attestation_model = TrialReviewAttestation if action == "trial_review.attestation" else ProductionGateAttestation
                    attestation_model.model_validate({
                        key: value for key, value in details.items()
                        if key not in {"gate_id", "authorization_role", "actor_issuer"}
                    })
                except ValidationError:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if action == "trial_review.attestation" and details.get("authorization_role") != gates[record_id]["required_role"]:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if action == "trial_review.attestation":
                    try:
                        DecisionRecordStore._validate_actor_issuer(details.get("actor_issuer"))
                    except ValueError:
                        return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            if action == "trial_evidence_origin.attestation":
                if (not isinstance(details, dict) or details.get("source_sha256") != record_id
                        or details.get("authorization_role") != TRIAL_EVIDENCE_ORIGIN_ROLE):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                try:
                    EvidenceOriginAttestation.model_validate({
                        key: value for key, value in details.items() if key != "authorization_role"
                    })
                except ValidationError:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            if action == "provider_audit.review_identity_binding":
                required={"packet_id","packet_sha256","receipt_id","receipt_sha256","reviewer_role","reviewer_id",
                    "oidc_issuer","oidc_subject","role_claim","review_roster_sha256","identity_authenticated",
                    "offline_receipt_bytes_verified","authorization_changed","production_access_granted"}
                if not isinstance(details,dict) or set(details)!=required or record_id!=details.get("packet_sha256"):
                    return {"valid":False,"event_count":len(rows),"invalid_event_id":audit_id}
                try:
                    cls=DecisionRecordStore
                    cls._validate_actor_issuer(details["oidc_issuer"])
                    if actor_sub!=details["oidc_subject"]: raise ValueError("subject mismatch")
                    if details["identity_authenticated"] is not True or any(details[key] is not False for key in ("offline_receipt_bytes_verified","authorization_changed","production_access_granted")):
                        raise ValueError("review binding gate fields invalid")
                    if details["reviewer_role"] not in {"decision_owner","security_reviewer","identity_reviewer","audit_custodian","data_steward"}:
                        raise ValueError("review role invalid")
                    for key in ("packet_sha256","receipt_sha256","review_roster_sha256"):
                        if not isinstance(details[key],str) or not re.fullmatch(r"[0-9a-f]{64}",details[key]): raise ValueError("review digest invalid")
                except (KeyError,ValueError):
                    return {"valid":False,"event_count":len(rows),"invalid_event_id":audit_id}
            if action == "trial_readiness.evidence_reference":
                if not isinstance(details, dict):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                try:
                    reference = TrialReadinessEvidenceReference.model_validate({
                        key: value for key, value in details.items() if key != "authorization_role"
                    })
                    from scripts.check_matched_trial_readiness import FIELD_GUIDANCE
                    assigned = FIELD_GUIDANCE.get(reference.field_name, (None, None))[0]
                    assigned_owners = {
                        owner.strip().title() for owner in assigned.split("+")
                    } if assigned else set()
                    expected_record_id = hashlib.sha256(
                        f"{reference.protocol_sha256}\0{reference.field_name}\0{reference.owner}".encode("utf-8")
                    ).hexdigest()
                except (ValidationError, ImportError, AttributeError):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if (reference.owner not in assigned_owners or record_id != expected_record_id
                        or details.get("authorization_role") != TRIAL_READINESS_OWNER_ROLES.get(reference.owner)):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            if action == "trial_readiness.handoff_acknowledgement":
                if not isinstance(details, dict):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                try:
                    acknowledgement = TrialReadinessHandoffAcknowledgement.model_validate({
                        key: value for key, value in details.items()
                        if key not in {"authorization_role", "reviewed_snapshot"}
                    })
                    expected_record_id = hashlib.sha256(
                        f"{acknowledgement.protocol_sha256}\0{acknowledgement.handoff_sha256}".encode("utf-8")
                    ).hexdigest()
                except ValidationError:
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                if (record_id != expected_record_id
                        or details.get("authorization_role") != TRIAL_READINESS_OWNER_ROLES["Trial Coordinator"]):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
                reviewed_snapshot = details.get("reviewed_snapshot")
                if (not isinstance(reviewed_snapshot, dict)
                        or reviewed_snapshot.get("protocol_sha256") != acknowledgement.protocol_sha256
                        or reviewed_snapshot.get("handoff_sha256") != acknowledgement.handoff_sha256
                        or not isinstance(reviewed_snapshot.get("owner_actions"), list)):
                    return {"valid": False, "event_count": len(rows), "invalid_event_id": audit_id}
            previous_hash = stored_hash
        return {"valid": True, "event_count": len(rows), "invalid_event_id": None}

    def create(self, body: DecisionRecordCreate, *, tenant_id: str, actor_sub: str) -> dict:
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        rights_trust_pin = self.source_evidence_rights_trust_manifest_pin(tenant_id=tenant_id)
        record = ranked_record(
            body,
            self.source_root,
            tenant_id=tenant_id,
            private_evidence_root=self.private_evidence_root,
            source_evidence_rights_trust_pin=rights_trust_pin,
        )
        record_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            preregistration = None
            preregistration_time = None
            if body.preregistration_id:
                row = db.execute(
                    "SELECT created_at, payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                    (body.preregistration_id, tenant_id),
                ).fetchone()
                if row is None:
                    raise ValueError("preregistration is unavailable in this tenant")
                preregistration_time, preregistration_json = row
                preregistration = json.loads(preregistration_json)
                frozen_protocol_integrity = self._frozen_trial_protocol_integrity(preregistration, tenant_id)
                if frozen_protocol_integrity == "invalid":
                    raise ValueError("frozen trial protocol bundle no longer verifies")
                for field, preregistered, observed in (
                    ("workload", preregistration["workload"], body.workload),
                    ("acceptance_rule", preregistration["acceptance_rule"], body.acceptance_rule),
                    ("deadline_rule", preregistration["deadline_rule"], body.deadline_rule),
                    ("reversal_condition", preregistration["reversal_condition"], body.reversal_condition),
                    ("eligible_task_count", preregistration["eligible_task_count"], body.eligible_task_count),
                    ("minimum_reduction_pct", preregistration["minimum_reduction_pct"], body.minimum_reduction_pct),
                    ("minimum_acceptance_rate_pct", preregistration["minimum_acceptance_rate_pct"], body.minimum_acceptance_rate_pct),
                    ("minimum_deadline_rate_pct", preregistration["minimum_deadline_rate_pct"], body.minimum_deadline_rate_pct),
                    ("acceptance_noninferiority_margin_pct", preregistration["acceptance_noninferiority_margin_pct"], body.acceptance_noninferiority_margin_pct),
                    ("deadline_noninferiority_margin_pct", preregistration["deadline_noninferiority_margin_pct"], body.deadline_noninferiority_margin_pct),
                    ("bootstrap_seed", preregistration["bootstrap_seed"], body.bootstrap_seed),
                    ("planned_matched_block_count", preregistration.get("planned_matched_block_count"), body.planned_matched_block_count),
                    ("verifier_quality_thresholds", preregistration.get("verifier_quality_thresholds"),
                     body.verifier_quality_thresholds.model_dump(mode="json") if body.verifier_quality_thresholds else None),
                    ("lab09_scenario_configuration", preregistration.get("lab09_scenario_configuration"),
                     body.lab09_scenario_configuration.model_dump(mode="json") if body.lab09_scenario_configuration else None),
                ):
                    if preregistered != observed:
                        raise ValueError(f"{field} must match the preregistration")
                if preregistration.get("schema_version", 1) >= 3:
                    observed_configurations = body.model_dump(mode="json", exclude_none=True).get("policy_configurations")
                    if observed_configurations != preregistration.get("policy_configurations"):
                        raise ValueError("policy_configurations must match the source-pinned preregistration")
                observed_winner = record["comparison"]["lowest_cost_absolute_feasible_policy"]
                predicted = preregistration["predicted_policy"]
                prediction_assessment = assess_preregistered_prediction(predicted, record["comparison"])
                source_verified = record["comparison"]["source_integrity"]["source_bytes_verified"]
                configurations_match = bool(
                    preregistration.get("schema_version", 1) >= 3
                    and preregistration.get("policy_configurations")
                    and body.policy_configurations is not None
                    and body.model_dump(mode="json", exclude_none=True).get("policy_configurations")
                    == preregistration.get("policy_configurations")
                )
                cost_ledger_complete = _complete_attributable_cost_ledger(body)
                ledger_complete = (
                    bool(body.task_records)
                    and body.effective_eligible_task_count == len(body.task_records)
                )
                planned_blocks_complete = (
                    preregistration.get("planned_matched_block_count") is None
                    or len(body.matched_blocks) == preregistration["planned_matched_block_count"]
                )
                execution_chain_required = bool(
                    preregistration.get("schema_version", 1) >= 4
                    or body.trial_input_manifest_reference
                    or body.execution_context_sha256
                    or body.execution_observation_reference
                )
                execution_evidence_verification = (
                    _verify_saved_execution_evidence(record, self.source_root, tenant_id=tenant_id)
                    if execution_chain_required
                    else {"status": "legacy_record_without_execution_pins", "verified": False}
                )
                execution_evidence_clear = (
                    execution_evidence_verification.get("verified") is True
                    if execution_chain_required else True
                )
                prediction_check_eligible = (
                    prediction_assessment["status"] in {"aligned", "reversed"}
                    and body.evidence_status == "measured"
                    and source_verified
                    and ledger_complete
                    and cost_ledger_complete
                    and planned_blocks_complete
                    and configurations_match
                    and frozen_protocol_integrity not in {"invalid", "unverified"}
                    and bool(body.matched_blocks)
                    and execution_evidence_clear
                )
                if not prediction_check_eligible:
                    prediction_assessment = {
                        **prediction_assessment,
                        "diagnostic_status": prediction_assessment["status"],
                        "status": "inconclusive",
                    }
                record["prediction_assessment"] = {
                    "preregistration_id": body.preregistration_id,
                    "registered_at": preregistration_time,
                    "predicted_policy": predicted,
                    "frozen_trial_protocol_sha256": preregistration.get("frozen_trial_protocol_sha256"),
                    "frozen_trial_protocol_reference": preregistration.get("frozen_trial_protocol_reference"),
                    "frozen_trial_workbench_preregistration_sha256": preregistration.get(
                        "frozen_trial_workbench_preregistration_sha256"
                    ),
                    "frozen_trial_protocol_integrity": frozen_protocol_integrity,
                    "predicted_policy_rationale": preregistration["prediction_rationale"],
                    "initial_operator_choice": preregistration.get("initial_operator_choice"),
                    **prediction_assessment,
                    "evidence_status": body.evidence_status,
                    "source_bytes_verified": source_verified,
                    "complete_task_ledger": ledger_complete,
                    "complete_attributable_cost_ledger": cost_ledger_complete,
                    "planned_matched_blocks_complete": planned_blocks_complete,
                    "execution_evidence_verification": execution_evidence_verification,
                    "execution_evidence_required": execution_chain_required,
                    "policy_configurations_match_preregistration": configurations_match,
                    "prediction_check_eligible": prediction_check_eligible,
                    "recorded_prediction_check_eligible": prediction_check_eligible,
                    "current_eligibility_blockers": [] if prediction_check_eligible else [
                        reason for reason, condition in (
                            ("source_pinned_policy_configurations_required", not configurations_match),
                            ("frozen_trial_protocol_integrity_failed", frozen_protocol_integrity in {"invalid", "unverified"}),
                            ("current_trial_input_or_execution_observation_chain_unverified",
                             execution_chain_required and not execution_evidence_clear),
                        ) if condition
                    ],
                    "reversal_condition": body.reversal_condition,
                }
            serialized_record = json.dumps(record, sort_keys=True)
            record_state = {
                "id": record_id, "tenant_id": tenant_id,
                "created_at": created_at, "payload_json": serialized_record,
            }
            audit_details = {
                "record_state_sha256": hashlib.sha256(
                    json.dumps(record_state, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).hexdigest(),
            }
            if body.preregistration_id:
                audit_details.update({
                    "preregistration_id": body.preregistration_id,
                    "prediction_assessment": record["prediction_assessment"],
                })
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                               action="decision_record.create", record_id=record_id, details=audit_details)
            db.execute(
                "INSERT INTO decision_records (id, tenant_id, created_at, payload_json) VALUES (?, ?, ?, ?)",
                (record_id, tenant_id, created_at, serialized_record),
            )
        return {"id": record_id, "created_at": created_at, **record}

    def trial_preregistration_binding(self, preregistration_id: str, *, tenant_id: str) -> dict:
        """Return a tenant-scoped immutable digest for a matched-trial preregistration."""
        tenant_id = self._validate_tenant_id(tenant_id)
        if not isinstance(preregistration_id, str) or not preregistration_id or len(preregistration_id) > 200:
            raise ValueError("preregistration is unavailable in this tenant")
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            row = db.execute(
                "SELECT created_at, payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                (preregistration_id, tenant_id),
            ).fetchone()
        if row is None:
            raise ValueError("preregistration is unavailable in this tenant")
        payload = decode_unique_json(row[1])
        block_count = payload.get("planned_matched_block_count")
        if type(block_count) is not int or block_count < 2:
            raise ValueError("provider_review_bundle_requires_matched_preregistration")
        protocol_integrity = self._frozen_trial_protocol_integrity(payload, tenant_id)
        if protocol_integrity in {"invalid", "unverified"}:
            raise ValueError("provider_review_bundle_preregistration_protocol_invalid")
        return {"preregistration_id": preregistration_id,
            "preregistration_sha256": hashlib.sha256(row[1].encode("utf-8")).hexdigest(),
            "registered_at": row[0], "schema_version": payload.get("schema_version"),
            "planned_matched_block_count": block_count,
            "frozen_trial_protocol_sha256": payload.get("frozen_trial_protocol_sha256"),
            "frozen_trial_protocol_integrity": protocol_integrity}

    def create_preregistration(self, body: DecisionPreregistrationCreate, *,
                               tenant_id: str, actor_sub: str) -> dict:
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        registration_id = str(uuid.uuid4())
        registered_at = datetime.now(timezone.utc).isoformat()
        payload = body.model_dump(mode="json")
        if body.schema_version < 5:
            payload.pop("verifier_quality_thresholds", None)
        if body.schema_version < 6:
            payload.pop("lab09_scenario_configuration", None)
        if isinstance(payload.get("policy_configurations"), dict):
            payload["policy_configurations"] = {
                arm: {key: value for key, value in configuration.items() if value is not None}
                for arm, configuration in payload["policy_configurations"].items()
            }
        if body.policy_configurations:
            for arm, configuration in body.policy_configurations.items():
                verification = verify_operator_evidence_reference(
                    configuration.source_reference, configuration.source_sha256, self.source_root,
                    tenant_id=tenant_id, private_evidence_root=self.private_evidence_root,
                )
                if not verification.get("source_bytes_verified"):
                    raise ValueError(f"{arm} policy configuration source bytes could not be verified")
        if body.frozen_trial_protocol_sha256:
            digest = body.frozen_trial_protocol_sha256
            tenant_namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
            verified_protocol = verify_frozen_trial_registration(
                self.trial_registrations_root, digest, tenant_namespace,
                expected_preregistration=payload,
            )
            payload.update(verified_protocol)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                               action="decision_preregistration.create", record_id=registration_id,
                               details={
                                   "binding_version": 1,
                                   "registered_at": registered_at,
                                   "payload": payload,
                               })
            db.execute(
                "INSERT INTO decision_preregistrations (id, tenant_id, created_at, payload_json) VALUES (?, ?, ?, ?)",
                (registration_id, tenant_id, registered_at, json.dumps(payload, sort_keys=True)),
            )
        return {"id": registration_id, "registered_at": registered_at, **payload}

    def list(self, limit: int = 25, *, tenant_id: str, actor_sub: str) -> list[dict]:
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                               action="decision_record.list", record_id=None)
            rows = db.execute(
                "SELECT id, created_at, payload_json FROM decision_records "
                "WHERE tenant_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
                (tenant_id, limit),
            ).fetchall()
            registration_rows = db.execute(
                "SELECT id, payload_json FROM decision_preregistrations WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchall()
        registrations = {key: json.loads(value) for key, value in registration_rows}
        records = []
        for record_id, created_at, payload_json in rows:
            payload = json.loads(payload_json)
            payload.setdefault("evidence_origin", "unclassified")
            assessment = payload.get("prediction_assessment") or {}
            preregistration = registrations.get(
                assessment.get("preregistration_id") or payload.get("preregistration_id")
            )
            payload = self._apply_current_prediction_eligibility(payload, preregistration, tenant_id)
            payload["matched_block_count"] = len(payload.pop("matched_blocks", []))
            payload["task_record_count"] = len(payload.pop("task_records", []))
            records.append({"id": record_id, "created_at": created_at, **payload})
        return records

    def feedback_report(self, *, tenant_id: str, actor_sub: str,
                        _include_calibration_members: bool = False) -> dict:
        """Summarize only tenant-owned feedback counts; never return free-text reports."""
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                               action="decision_record.feedback_report.read", record_id=None)
            records = db.execute(
                "SELECT id, payload_json FROM decision_records WHERE tenant_id = ?", (tenant_id,)
            ).fetchall()
            registration_rows = db.execute(
                "SELECT id, payload_json FROM decision_preregistrations WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchall()
            events = db.execute(
                "SELECT a.audit_id, a.record_id, a.action, a.details_json, r.payload_json "
                "FROM decision_record_audit a JOIN decision_records r "
                "ON r.id = a.record_id AND r.tenant_id = a.tenant_id "
                "WHERE a.tenant_id = ? AND a.action IN "
                "('decision_record.operator_decision', 'decision_record.outcome') ORDER BY a.audit_id",
                (tenant_id,),
            ).fetchall()

        registrations = {key: json.loads(value) for key, value in registration_rows}

        grouped: dict[tuple[str, str], dict] = {}
        record_groups: dict[str, tuple[str, str, str]] = {}
        current_records: dict[str, dict] = {}
        current_preregistrations: dict[str, dict | None] = {}
        for _record_id, payload_json in records:
            payload = json.loads(payload_json)
            payload.setdefault("evidence_origin", "unclassified")
            assessment = payload.get("prediction_assessment") or {}
            preregistration = registrations.get(
                assessment.get("preregistration_id") or payload.get("preregistration_id")
            )
            payload = self._apply_current_prediction_eligibility(payload, preregistration, tenant_id)
            current_records[_record_id] = payload
            current_preregistrations[_record_id] = preregistration
            key = (str(payload.get("workload", "Unspecified workload")),
                   str(payload.get("evidence_status", "unknown")),
                   str(payload.get("evidence_origin", "unclassified")))
            record_groups[_record_id] = key
            group = grouped.setdefault(key, {
                "workload": key[0], "evidence_status": key[1], "evidence_origin": key[2],
                "evidence_origin_verified": False, "data_rights_verified": False,
                "held_out_execution_authorized": False, "decision_record_count": 0,
                "operator_decisions": {}, "reported_outcomes": {}, "source_verification": {},
                "prediction_assessments": {}, "prediction_check_eligible_record_count": 0,
                "execution_evidence_statuses": {},
                "execution_evidence_required_record_count": 0,
                "execution_evidence_verified_record_count": 0,
                "operator_choice_vs_prediction": {
                    "followed_prediction": 0, "chose_other": 0,
                    "prediction_ineligible": 0, "no_preregistration": 0,
                },
                "operator_choice_vs_initial_plan": {
                    "changed_to_prediction": 0, "changed_elsewhere": 0,
                    "retained_initial_plan": 0, "no_initial_plan": 0,
                },
                "outcomes_by_prediction_assessment": {},
                "reported_metric_comparisons": {},
                "recommendation_review_effects": {},
                "reviewed_provider_review_bundle_counts": {},
                "package_review_choice_measurements": {
                    "first_follow_up": 0, "changed": 0, "retained": 0,
                    "deferred_follow_up": 0, "missing_baseline": 0, "repeated_follow_up": 0,
                },
                "reviewed_provider_review_bundle_current_status_counts": {},
                "outcomes_by_source_class": {},
                "outcomes_after_review_effect": {},
                "cohort_calibration_by_source_class": {},
                "frozen_cohort_calibration_by_source_class": {},
                "operator_choice_after_reported_metrics": {
                    "records_with_metrics": 0, "chose_reported_point_policy": 0,
                    "chose_other_policy": 0, "no_decision_after_metrics": 0,
                    "no_unique_point_policy": 0, "metrics_not_reconciled": 0,
                },
            })
            group["decision_record_count"] += 1
            assessment = payload.get("prediction_assessment")
            if assessment:
                status = assessment.get("status", "unknown")
                group["prediction_assessments"][status] = group["prediction_assessments"].get(status, 0) + 1
                group["prediction_check_eligible_record_count"] += bool(assessment.get("prediction_check_eligible"))
                if assessment.get("execution_evidence_required") is True:
                    group["execution_evidence_required_record_count"] += 1
                execution_status = (assessment.get("execution_evidence_verification") or {}).get(
                    "status", "not_provided",
                )
                group["execution_evidence_statuses"][execution_status] = (
                    group["execution_evidence_statuses"].get(execution_status, 0) + 1
                )
                group["execution_evidence_verified_record_count"] += bool(
                    (assessment.get("execution_evidence_verification") or {}).get("verified") is True
                )
        calibration_members: list[dict] = []
        decision_feedback_count = 0
        outcome_feedback_count = 0
        events_by_record: dict[str, list[tuple[int, str, dict]]] = {}
        for audit_id, record_id, action, details_json, payload_json in events:
            payload = current_records.get(record_id, json.loads(payload_json))
            key = (str(payload.get("workload", "Unspecified workload")),
                   str(payload.get("evidence_status", "unknown")),
                   str(payload.get("evidence_origin", "unclassified")))
            group = grouped.setdefault(key, {
                "workload": key[0], "evidence_status": key[1], "evidence_origin": key[2],
                "evidence_origin_verified": False, "data_rights_verified": False,
                "held_out_execution_authorized": False, "decision_record_count": 0,
                "operator_decisions": {}, "reported_outcomes": {}, "source_verification": {},
                "prediction_assessments": {}, "prediction_check_eligible_record_count": 0,
                "execution_evidence_statuses": {},
                "execution_evidence_required_record_count": 0,
                "execution_evidence_verified_record_count": 0,
                "operator_choice_vs_prediction": {
                    "followed_prediction": 0, "chose_other": 0,
                    "prediction_ineligible": 0, "no_preregistration": 0,
                },
                "operator_choice_vs_initial_plan": {
                    "changed_to_prediction": 0, "changed_elsewhere": 0,
                    "retained_initial_plan": 0, "no_initial_plan": 0,
                },
                "outcomes_by_prediction_assessment": {},
                "reported_metric_comparisons": {},
                "recommendation_review_effects": {},
                "reviewed_provider_review_bundle_counts": {},
                "package_review_choice_measurements": {
                    "first_follow_up": 0, "changed": 0, "retained": 0,
                    "deferred_follow_up": 0, "missing_baseline": 0, "repeated_follow_up": 0,
                },
                "reviewed_provider_review_bundle_current_status_counts": {},
                "outcomes_by_source_class": {},
                "outcomes_after_review_effect": {},
                "cohort_calibration_by_source_class": {},
                "frozen_cohort_calibration_by_source_class": {},
                "operator_choice_after_reported_metrics": {
                    "records_with_metrics": 0, "chose_reported_point_policy": 0,
                    "chose_other_policy": 0, "no_decision_after_metrics": 0,
                    "no_unique_point_policy": 0, "metrics_not_reconciled": 0,
                },
            })
            details = json.loads(details_json) if details_json else {}
            if action == "decision_record.outcome":
                details = self._current_outcome_event_details(
                    details, payload, current_preregistrations.get(record_id), tenant_id,
                )
            events_by_record.setdefault(record_id, []).append((audit_id, action, details))
            if action == "decision_record.operator_decision":
                choice = details.get("choice", "unknown")
                group["operator_decisions"][choice] = group["operator_decisions"].get(choice, 0) + 1
                review_effect = details.get("recommendation_effect", "legacy_or_not_packet_linked")
                effect_counts = group["recommendation_review_effects"]
                effect_counts[review_effect] = effect_counts.get(review_effect, 0) + 1
                for bundle_digest in details.get("reviewed_provider_review_bundle_sha256s", []):
                    if isinstance(bundle_digest, str) and re.fullmatch(r"[0-9a-f]{64}", bundle_digest):
                        bundle_counts = group["reviewed_provider_review_bundle_counts"]
                        bundle_counts[bundle_digest] = bundle_counts.get(bundle_digest, 0) + 1
                measurement = details.get("review_choice_measurement")
                if isinstance(measurement, dict):
                    measurements = group["package_review_choice_measurements"]
                    status = measurement.get("status")
                    if status == "first_packet_linked_follow_up":
                        measurements["first_follow_up"] += 1
                        change_key = "changed" if measurement.get("choice_changed") is True else "retained"
                        measurements[change_key] += 1
                    elif status == "followup_deferred":
                        measurements["deferred_follow_up"] += 1
                    elif status == "baseline_not_preregistered":
                        measurements["missing_baseline"] += 1
                    elif status == "repeated_follow_up":
                        measurements["repeated_follow_up"] += 1
                    if measurement.get("followup_deferred") is True and status != "followup_deferred":
                        measurements["deferred_follow_up"] += 1
                current_status_by_bundle = {}
                for _, prior_action, prior_details in events_by_record.get(record_id, []):
                    if prior_action != "decision_record.outcome":
                        continue
                    digest = prior_details.get("provider_review_bundle_sha256")
                    if isinstance(digest, str):
                        current = prior_details.get("provider_review_bundle_verification") or {}
                        current_status_by_bundle[digest] = current.get("status", "not_rechecked")
                for bundle_digest in details.get("reviewed_provider_review_bundle_sha256s", []):
                    status = current_status_by_bundle.get(bundle_digest, "no_outcome_reference")
                    status_counts = group["reviewed_provider_review_bundle_current_status_counts"]
                    status_counts[status] = status_counts.get(status, 0) + 1
                assessment = payload.get("prediction_assessment")
                choice_policy = {
                    "adopt_aetherstack": "aetherstack",
                    "adopt_serving_planner": "servingPlanner",
                    "retain_incumbent": "incumbent",
                    "defer": "defer",
                }.get(choice)
                if not assessment:
                    match_key = "no_preregistration"
                elif not assessment.get("prediction_check_eligible", False):
                    match_key = "prediction_ineligible"
                else:
                    match_key = "followed_prediction" if choice_policy == assessment.get("predicted_policy") else "chose_other"
                group["operator_choice_vs_prediction"][match_key] += 1
                initial_choice = (assessment or {}).get("initial_operator_choice")
                initial_policy = {
                    "adopt_aetherstack": "aetherstack",
                    "adopt_serving_planner": "servingPlanner",
                    "retain_incumbent": "incumbent",
                    "defer": "defer",
                }.get(initial_choice)
                if initial_policy is None:
                    initial_change_key = "no_initial_plan"
                elif choice == initial_choice:
                    initial_change_key = "retained_initial_plan"
                elif (
                    (assessment or {}).get("prediction_check_eligible") is True
                    and choice_policy == (assessment or {}).get("predicted_policy")
                ):
                    initial_change_key = "changed_to_prediction"
                else:
                    initial_change_key = "changed_elsewhere"
                group["operator_choice_vs_initial_plan"][initial_change_key] += 1
                decision_feedback_count += 1
            else:
                result = details.get("result", "unknown")
                group["reported_outcomes"][result] = group["reported_outcomes"].get(result, 0) + 1
                assessment_status = (payload.get("prediction_assessment") or {}).get("status", "no_preregistration")
                outcomes_for_assessment = group["outcomes_by_prediction_assessment"].setdefault(assessment_status, {})
                outcomes_for_assessment[result] = outcomes_for_assessment.get(result, 0) + 1
                verification = details.get("evidence_verification", {}).get("status", "legacy_or_unchecked")
                group["source_verification"][verification] = group["source_verification"].get(verification, 0) + 1
                metric_status = details.get("reported_metric_comparison", {}).get("status", "not_provided")
                group["reported_metric_comparisons"][metric_status] = group["reported_metric_comparisons"].get(metric_status, 0) + 1
                evidence_check = details.get("evidence_verification", {})
                source_class = evidence_check.get("outcome_evidence_class", "unclassified")
                if not evidence_check.get("source_bytes_verified"):
                    source_class = "unreconciled_source"
                class_counts = group["outcomes_by_source_class"].setdefault(source_class, {
                    "results": {}, "source_checks": {}, "metrics_reconciliation": {},
                })
                class_counts["results"][result] = class_counts["results"].get(result, 0) + 1
                class_counts["source_checks"][verification] = class_counts["source_checks"].get(verification, 0) + 1
                reconciliation = evidence_check.get("metrics_reconciliation", "not_checked")
                class_counts["metrics_reconciliation"][reconciliation] = (
                    class_counts["metrics_reconciliation"].get(reconciliation, 0) + 1
                )
                outcome_feedback_count += 1
        choice_to_policy = {
            "adopt_aetherstack": "aetherstack",
            "adopt_serving_planner": "servingPlanner",
            "retain_incumbent": "incumbent",
            "defer": "defer",
        }
        for record_id, sequence in events_by_record.items():
            for index, (outcome_audit_id, action, outcome_details) in enumerate(sequence):
                if action != "decision_record.outcome":
                    continue
                preceding_decision = next((details for audit_id, prior_action, details in reversed(sequence[:index])
                                           if prior_action == "decision_record.operator_decision"), None)
                review_effect = ((preceding_decision or {}).get("recommendation_effect")
                                 or ("legacy_decision" if preceding_decision else "no_prior_decision"))
                evidence_check = outcome_details.get("evidence_verification", {})
                source_class = evidence_check.get("outcome_evidence_class", "unclassified")
                if not evidence_check.get("source_bytes_verified"):
                    source_class = "unreconciled_source"
                group = grouped[record_groups[record_id]]
                class_effects = group["outcomes_after_review_effect"].setdefault(source_class, {})
                effect_results = class_effects.setdefault(review_effect, {})
                result = outcome_details.get("result", "unknown")
                effect_results[result] = effect_results.get(result, 0) + 1
            latest_outcome = next(
                ((audit_id, details) for audit_id, action, details in reversed(sequence)
                 if action == "decision_record.outcome"),
                None,
            )
            if latest_outcome is None:
                continue
            outcome_audit_id, outcome_details = latest_outcome
            group = grouped[record_groups[record_id]]
            outcome_verification = outcome_details.get("evidence_verification", {})
            source_class = outcome_verification.get("outcome_evidence_class", "unclassified")
            if not outcome_verification.get("source_bytes_verified"):
                source_class = "unreconciled_source"
            current_record = current_records[record_id]
            prediction_assessment = current_record.get("prediction_assessment") or {}
            preregistration = current_preregistrations.get(record_id) or {}
            frozen_protocol_sha256 = preregistration.get("frozen_trial_protocol_sha256")
            record_execution = prediction_assessment.get("execution_evidence_verification") or {}
            matched_assessment = outcome_verification.get("matched_outcome_assessment") or {}
            outcome_execution = matched_assessment.get("execution_evidence_verification") or {}
            execution_chain_verified = bool(
                prediction_assessment.get("execution_evidence_required") is True
                and record_execution.get("verified") is True
                and matched_assessment.get("execution_evidence_required") is True
                and outcome_execution.get("verified") is True
            )
            outcome_reference = outcome_details.get("evidence_reference")
            outcome_sha256 = outcome_verification.get("sha256")
            if isinstance(outcome_reference, str) and isinstance(outcome_sha256, str):
                origin_mapping = self._evidence_origin_mapping_qualifiers(
                    tenant_id=tenant_id, source_pairs=[(outcome_reference, outcome_sha256)],
                )[0]
            else:
                origin_mapping = {"status": "unmapped"}
            operator_evidence_verified = bool(
                group["evidence_status"] == "measured"
                and group["evidence_origin"] == "operator_supplied"
                and outcome_verification.get("outcome_evidence_class") == "measured"
                and origin_mapping.get("status") == "attested"
                and origin_mapping.get("mapping_claim_attested") is True
                and origin_mapping.get("source_bytes_verified") is True
                and origin_mapping.get("frozen_protocol_integrity") == "verified"
            )
            frozen_eligible = bool(
                prediction_assessment.get("prediction_check_eligible") is True
                and prediction_assessment.get("frozen_trial_protocol_integrity") == "verified"
                and isinstance(frozen_protocol_sha256, str)
                and prediction_assessment.get("frozen_trial_protocol_sha256") == frozen_protocol_sha256
                and execution_chain_verified
                and operator_evidence_verified
            )
            calibration = group["cohort_calibration_by_source_class"].setdefault(source_class, {
                "latest_record_count": 0, "eligible_binary_outcome_count": 0,
                "confirmed_count": 0, "reversed_count": 0,
                "excluded_unverified_source_count": 0, "excluded_nonbinary_result_count": 0,
                "confirmed_rate": None, "wilson_95": None,
            })
            frozen_calibration = group["frozen_cohort_calibration_by_source_class"].setdefault(source_class, {
                "latest_record_count": 0, "frozen_eligible_record_count": 0,
                "eligible_binary_outcome_count": 0, "confirmed_count": 0, "reversed_count": 0,
                "excluded_frozen_ineligible_count": 0, "excluded_unverified_source_count": 0,
                "excluded_nonbinary_result_count": 0, "confirmed_rate": None, "wilson_95": None,
            })
            frozen_calibration["latest_record_count"] += 1
            if frozen_eligible:
                frozen_calibration["frozen_eligible_record_count"] += 1
            else:
                frozen_calibration["excluded_frozen_ineligible_count"] += 1
            calibration["latest_record_count"] += 1
            result = outcome_details.get("result", "unknown")
            if outcome_verification.get("source_bytes_verified") is not True:
                calibration["excluded_unverified_source_count"] += 1
            elif not execution_chain_verified or not operator_evidence_verified:
                calibration["excluded_unverified_source_count"] += 1
            elif result not in {"confirmed", "reversed"}:
                calibration["excluded_nonbinary_result_count"] += 1
            else:
                calibration["eligible_binary_outcome_count"] += 1
                outcome_key = "confirmed_count" if result == "confirmed" else "reversed_count"
                calibration[outcome_key] += 1
                calibration["confirmed_rate"] = (
                    calibration["confirmed_count"] / calibration["eligible_binary_outcome_count"]
                )
                calibration["wilson_95"] = _wilson_interval_95(
                    calibration["confirmed_count"], calibration["eligible_binary_outcome_count"]
                )
            if frozen_eligible:
                if outcome_verification.get("source_bytes_verified") is not True:
                    frozen_calibration["excluded_unverified_source_count"] += 1
                elif not execution_chain_verified or not operator_evidence_verified:
                    frozen_calibration["excluded_unverified_source_count"] += 1
                elif result not in {"confirmed", "reversed"}:
                    frozen_calibration["excluded_nonbinary_result_count"] += 1
                else:
                    frozen_calibration["eligible_binary_outcome_count"] += 1
                    outcome_key = "confirmed_count" if result == "confirmed" else "reversed_count"
                    frozen_calibration[outcome_key] += 1
                    frozen_calibration["confirmed_rate"] = (
                        frozen_calibration["confirmed_count"] /
                        frozen_calibration["eligible_binary_outcome_count"]
                    )
                    frozen_calibration["wilson_95"] = _wilson_interval_95(
                        frozen_calibration["confirmed_count"],
                        frozen_calibration["eligible_binary_outcome_count"],
                    )
                    if _include_calibration_members:
                        calibration_members.append({
                            "decision_record_id": record_id,
                            "preregistration_id": prediction_assessment.get("preregistration_id"),
                            "frozen_trial_protocol_sha256": frozen_protocol_sha256,
                            "frozen_trial_workbench_preregistration_sha256": preregistration.get(
                                "frozen_trial_workbench_preregistration_sha256"
                            ),
                            "latest_outcome_audit_id": outcome_audit_id,
                            "outcome_source_class": source_class,
                            "outcome_source_reference": outcome_details.get("evidence_reference"),
                            "outcome_source_sha256": outcome_verification.get("sha256"),
                            "result": result,
                            "workload": group["workload"],
                            "evidence_status": group["evidence_status"],
                            "evidence_origin": group["evidence_origin"],
                            "execution_evidence_verified": True,
                        })
            comparison = outcome_details.get("reported_metric_comparison")
            if not comparison:
                continue
            summary = group["operator_choice_after_reported_metrics"]
            summary["records_with_metrics"] += 1
            verification = outcome_details.get("evidence_verification", {})
            if verification.get("metrics_reconciliation") != "verified_matches_source":
                category = "metrics_not_reconciled"
            elif comparison.get("status") not in {"point_aligned", "point_reversed"}:
                category = "no_unique_point_policy"
            else:
                latest_decision = next(
                    ((audit_id, details) for audit_id, action, details in reversed(sequence)
                     if action == "decision_record.operator_decision" and audit_id > outcome_audit_id),
                    None,
                )
                if latest_decision is None:
                    category = "no_decision_after_metrics"
                else:
                    choice_policy = choice_to_policy.get(latest_decision[1].get("choice"))
                    category = (
                        "chose_reported_point_policy"
                        if choice_policy == comparison.get("lowest_reported_cost_policy")
                        else "chose_other_policy"
                    )
            summary[category] += 1
        groups = sorted(grouped.values(), key=lambda item: (
            item["workload"].casefold(), item["evidence_status"], item["evidence_origin"],
        ))
        package_review_choice_totals = {
            field: sum(group["package_review_choice_measurements"][field] for group in groups)
            for field in ("first_follow_up", "changed", "retained", "deferred_follow_up",
                          "missing_baseline", "repeated_follow_up")
        }
        current_package_status_totals: dict[str, int] = {}
        for group in groups:
            for status, count in group["reviewed_provider_review_bundle_current_status_counts"].items():
                current_package_status_totals[status] = current_package_status_totals.get(status, 0) + count
        report = {
            "schema": "aetherstack.decision-feedback-report/1",
            "schema_version": 1,
            "scope": "authenticated_tenant",
            "basis": "append_only_operator_feedback_with_current_preregistration_eligibility_and_separate_outcome_source_classes",
            "cohort_calibration_method": {
                "unit": "one latest outcome per decision record",
                "eligibility": "current prediction-check eligibility; verified source bytes and v2 execution chain; measured operator-supplied record and outcome; current attested source-origin mapping; result is confirmed or reversed",
                "estimate": "confirmed_count / eligible_binary_outcome_count",
                "interval": "two_sided_95_percent_wilson_score",
                "interval_inputs": "descriptive binary decision-record outcomes; independence is not verified",
                "causal_interpretation": False,
                "provenance_verified": False,
                "policy_authorization": False,
            },
            "decision_record_count": len(records),
            "operator_decision_count": decision_feedback_count,
            "reported_outcome_count": outcome_feedback_count,
            "evidence_origin_claims_verified": False,
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "held_out_outcomes_included": False,
            "held_out_outcome_count": 0,
            "operator_review_effects_are_causal": False,
            "package_review_choice_measurements_are_causal": False,
            "package_review_choice_measurements": package_review_choice_totals,
            "reviewed_provider_review_bundle_current_status_counts": current_package_status_totals,
            "operator_review_effects_authorize_policy": False,
            "feedback_changes_saved_recommendations": False,
            "groups": groups,
        }
        if _include_calibration_members:
            report["_calibration_members"] = calibration_members
        return report

    def calibration_artifact(self, *, tenant_id: str, actor_sub: str) -> dict:
        """Build a tenant-scoped export bound to current, verified frozen cohort eligibility."""
        tenant_id = self._validate_tenant_id(tenant_id)
        report = self.feedback_report(
            tenant_id=tenant_id, actor_sub=actor_sub, _include_calibration_members=True,
        )
        members = report.pop("_calibration_members")
        for member in members:
            member["source_origin_mapping"] = self._evidence_origin_mapping_qualifiers(
                tenant_id=tenant_id,
                source_pairs=[(member["outcome_source_reference"], member["outcome_source_sha256"])],
            )[0]
        artifact_groups = []
        for group in report["groups"]:
            key = (group["workload"], group["evidence_status"], group["evidence_origin"])
            for source_class, summary in sorted(group["frozen_cohort_calibration_by_source_class"].items()):
                contributors = sorted(
                    (member for member in members if (
                        member["workload"], member["evidence_status"], member["evidence_origin"],
                        member["outcome_source_class"],
                    ) == (*key, source_class)),
                    key=lambda member: (member["decision_record_id"], member["latest_outcome_audit_id"]),
                )
                mapping_status_counts: dict[str, int] = {}
                for member in contributors:
                    mapping_status = member["source_origin_mapping"]["status"]
                    mapping_status_counts[mapping_status] = mapping_status_counts.get(mapping_status, 0) + 1
                artifact_groups.append({
                    "workload": key[0], "evidence_status": key[1], "evidence_origin": key[2],
                    "evidence_origin_verified": False, "outcome_source_class": source_class,
                    "frozen_trial_eligible_record_count": group["prediction_check_eligible_record_count"],
                    "latest_record_count": summary["latest_record_count"],
                    "frozen_eligible_record_count": summary["frozen_eligible_record_count"],
                    "eligible_binary_outcome_count": summary["eligible_binary_outcome_count"],
                    "confirmed_count": summary["confirmed_count"], "reversed_count": summary["reversed_count"],
                    "excluded_frozen_ineligible_count": summary["excluded_frozen_ineligible_count"],
                    "excluded_unverified_source_count": summary["excluded_unverified_source_count"],
                    "excluded_nonbinary_result_count": summary["excluded_nonbinary_result_count"],
                    "confirmed_rate": summary["confirmed_rate"], "wilson_95": summary["wilson_95"],
                    "source_origin_mapping_status_counts": mapping_status_counts,
                    "contributing_records": contributors,
                    "contributing_records_sha256": hashlib.sha256(json.dumps(
                        contributors, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                    ).encode("utf-8")).hexdigest(),
                })
        artifact = {
            "schema_version": 1, "artifact_type": "aetherstack.cohort_calibration",
            "generated_at": datetime.now(timezone.utc).isoformat(), "tenant_id": tenant_id,
            "cohort_definition": {
                "record_must_be_currently_prediction_check_eligible": True,
                "frozen_protocol_integrity": "verified",
                "protocol_digest_must_match_preregistration": True,
                "outcome_unit": "one latest outcome per saved decision record",
                "binary_results": ["confirmed", "reversed"],
                "outcome_source_bytes_must_be_currently_verified": True,
                "evidence_status_and_outcome_class_must_be_measured": True,
                "evidence_origin_must_be_operator_supplied": True,
                "execution_chain_must_be_currently_verified": True,
                "source_origin_mapping_must_be_currently_attested": True,
                "outcome_classes_remain_separate": True,
            },
            "estimate": "confirmed_count / eligible_binary_outcome_count",
            "interval_method": "two_sided_95_percent_wilson_score",
            "limitations": {
                "record_independence_verified": False, "causal_interpretation": False,
                "evidence_origin_verified": False, "data_rights_verified": False,
                "issuer_authenticated_by_digest": False, "policy_authorization": False,
            },
            "authorization": {
                "production_access_granted": False, "data_rights_verified": False,
                "held_out_execution_authorized": False, "execution_eligible": False,
            },
            "groups": artifact_groups,
        }
        artifact["artifact_sha256"] = hashlib.sha256(json.dumps(
            artifact, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")).hexdigest()
        return artifact

    def get(self, record_id: str, *, tenant_id: str, actor_sub: str) -> dict | None:
        tenant_id = self._validate_tenant_id(tenant_id)
        actor_sub = self._validate_actor_sub(actor_sub)
        if not isinstance(record_id, str) or not record_id or len(record_id) > 200 or "\x00" in record_id:
            raise ValueError("record_id must be a non-empty identifier of at most 200 characters")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._append_audit(db, actor_sub=actor_sub, tenant_id=tenant_id,
                               action="decision_record.read", record_id=record_id)
            row = db.execute(
                "SELECT id, created_at, payload_json FROM decision_records WHERE id = ? AND tenant_id = ?",
                (record_id, tenant_id),
            ).fetchone()
            preregistration_row = None
            if row is not None:
                saved_payload = json.loads(row[2])
                assessment = saved_payload.get("prediction_assessment") or {}
                preregistration_id = assessment.get("preregistration_id") or saved_payload.get("preregistration_id")
                if preregistration_id:
                    preregistration_row = db.execute(
                        "SELECT payload_json FROM decision_preregistrations WHERE id = ? AND tenant_id = ?",
                        (preregistration_id, tenant_id),
                    ).fetchone()
            events = db.execute(
                "SELECT occurred_at, actor_sub, action, details_json FROM decision_record_audit "
                "WHERE tenant_id = ? AND record_id = ? AND action IN "
                "('decision_record.operator_decision', 'decision_record.outcome') ORDER BY audit_id",
                (tenant_id, record_id),
            ).fetchall() if row else []
        if not row:
            return None
        payload = json.loads(row[2])
        preregistration = json.loads(preregistration_row[0]) if preregistration_row else None
        payload = self._apply_current_prediction_eligibility(payload, preregistration, tenant_id)
        feedback = []
        for at, actor, action, details_json in events:
            details = json.loads(details_json)
            event = {"occurred_at": at, "actor_sub": actor, "action": action, "details": details}
            if action == "decision_record.outcome":
                current_details = self._current_outcome_event_details(
                    details, payload, preregistration, tenant_id,
                )
                event["current_evidence_verification"] = current_details.get("evidence_verification")
                event["current_reported_metric_comparison"] = current_details.get("reported_metric_comparison")
                event["current_provider_review_bundle_verification"] = current_details.get("provider_review_bundle_verification")
            feedback.append(event)
        payload.setdefault("evidence_origin", "unclassified")
        return {"id": row[0], "created_at": row[1], **payload, "operator_feedback": feedback}

    def decision_review_packet(self, record_id: str, *, tenant_id: str, actor_sub: str) -> dict | None:
        """Export one tenant decision with pinned evidence, uncertainty, feedback, and audit proofs."""
        record = self.get(record_id, tenant_id=tenant_id, actor_sub=actor_sub)
        if record is None:
            return None
        tenant_id = self._validate_tenant_id(tenant_id)
        with self._connect() as db:
            integrity = self._verify_audit_db(db)
            if not integrity["valid"]:
                raise AuditChainIntegrityError(
                    f"decision-record audit chain is invalid at event {integrity['invalid_event_id']}"
                )
            tail = db.execute(
                "SELECT event_hash FROM decision_record_audit ORDER BY audit_id DESC LIMIT 1"
            ).fetchone()
            rows = db.execute(
                "SELECT audit_id, occurred_at, actor_sub, tenant_id, action, record_id, "
                "previous_hash, event_hash, details_json FROM decision_record_audit "
                "WHERE tenant_id = ? AND record_id = ? AND action IN "
                "('decision_record.operator_decision', 'decision_record.outcome') ORDER BY audit_id",
                (tenant_id, record_id),
            ).fetchall()
        current_feedback = iter(record.get("operator_feedback", []))
        events = []
        for row in rows:
            (audit_id, occurred_at, event_actor, event_tenant, action, event_record,
             previous_hash, event_hash, details_json) = row
            details = decode_unique_json(details_json) if details_json else {}
            current = next(current_feedback, {})
            events.append({
                "audit_id": audit_id, "occurred_at": occurred_at, "actor_sub": event_actor,
                "tenant_id": event_tenant, "action": action, "record_id": event_record,
                "previous_hash": previous_hash, "event_hash": event_hash, "details": details,
                "current_evidence_verification": current.get("current_evidence_verification"),
                "current_reported_metric_comparison": current.get("current_reported_metric_comparison"),
                "current_provider_review_bundle_verification": current.get("current_provider_review_bundle_verification"),
            })
        task_records = record.get("task_records", [])
        source_pairs: list[tuple[str, str]] = []
        try:
            source_body = DecisionRecordCreate.model_validate({
                key: record[key] for key in DecisionRecordCreate.model_fields if key in record
            })
            source_pairs.extend(_iter_source_references(source_body))
        except (ValidationError, ValueError, TypeError):
            pass
        for event in events:
            details = event.get("details", {})
            if isinstance(details, dict):
                reference, digest = details.get("evidence_reference"), details.get("evidence_sha256")
                if isinstance(reference, str) and isinstance(digest, str):
                    source_pairs.append((reference, digest))
        evidence_origin_mappings = self._evidence_origin_mapping_qualifiers(
            tenant_id=tenant_id, source_pairs=source_pairs,
        )
        task_commitment = hashlib.sha256(
            json.dumps(task_records, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        review_record = {
            key: record[key] for key in (
                "schema_version", "created_at", "workload", "evidence_status", "evidence_origin", "preregistration_id",
                "acceptance_rule", "deadline_rule", "reversal_condition", "minimum_reduction_pct",
                "eligible_task_count", "minimum_acceptance_rate_pct", "minimum_deadline_rate_pct",
                "acceptance_noninferiority_margin_pct", "deadline_noninferiority_margin_pct",
                "bootstrap_seed", "planned_matched_block_count", "policy_configurations", "policies",
                "verifier_quality_thresholds",
                "lab09_scenario_configuration",
                "matched_blocks", "comparison", "prediction_assessment",
                "source_evidence_bindings",
                "trial_input_manifest_reference", "trial_input_manifest_sha256",
                "execution_context_sha256", "execution_observation_reference",
                "execution_observation_sha256", "executor_custody_proof_reference",
                "executor_custody_proof_sha256",
            ) if key in record and (record[key] is not None or key not in {
                "trial_input_manifest_reference", "trial_input_manifest_sha256",
                "execution_context_sha256", "execution_observation_reference",
                "execution_observation_sha256", "executor_custody_proof_reference",
                "executor_custody_proof_sha256",
            })
        }
        if review_record.get("lab09_scenario_configuration") is not None:
            from app.backend.lab09_baseline import lab09_scenario_evidence_basis
            review_record["lab09_scenario_evidence_basis"] = lab09_scenario_evidence_basis(
                review_record["lab09_scenario_configuration"]
            )
        comparison = review_record.get("comparison")
        comparison = comparison if isinstance(comparison, dict) else {}
        source_integrity = comparison.get("source_integrity")
        source_integrity = source_integrity if isinstance(source_integrity, dict) else {}
        uncertainty = comparison.get("uncertainty")
        uncertainty = uncertainty if isinstance(uncertainty, dict) else {}
        verifier_audit = uncertainty.get("verifier_audit")
        verifier_audit = verifier_audit if isinstance(verifier_audit, dict) else {}
        sampling_checks = source_integrity.get("verifier_sampling_plan_checks")
        sampling_checks = sampling_checks if isinstance(sampling_checks, list) else []
        expected_sampling_digest = verifier_audit.get("sampling_plan_sha256")
        expected_sampling_design = verifier_audit.get("sampling_design")
        has_audit_records = bool(verifier_audit) and verifier_audit.get("status") != "not_estimated_no_audit_records"
        matching_verified_plan = any(
            isinstance(check, dict)
            and check.get("status") == "verified_contract"
            and check.get("sha256") == expected_sampling_digest
            and check.get("sampling_design") == expected_sampling_design
            for check in sampling_checks
        )
        review_record["verifier_sampling_plan_verification"] = {
            "status": (
                "verified_contract" if has_audit_records and matching_verified_plan
                else "unverified_or_mismatched" if has_audit_records
                else "no_verifier_audits"
            ),
            "expected_sampling_design": expected_sampling_design,
            "expected_sampling_plan_sha256": expected_sampling_digest,
            "checks": sampling_checks,
            "informational_only": True,
        }
        if record.get("preregistration_id"):
            try:
                binding = self.trial_preregistration_binding(
                    record["preregistration_id"], tenant_id=tenant_id,
                )
                review_record["preregistration_payload_sha256"] = binding["preregistration_sha256"]
            except (ValueError, AuditChainIntegrityError):
                review_record["preregistration_payload_sha256"] = None
        review_record["task_record_count"] = len(task_records)
        review_record["task_records_sha256"] = task_commitment
        feedback_cursor = events[-1]["audit_id"] if events else 0
        review_basis = {
            "record": review_record,
            "feedback_events": events,
            "evidence_origin_mappings": evidence_origin_mappings,
            "review_basis_feedback_cursor": feedback_cursor,
        }
        review_basis_sha256 = hashlib.sha256(
            json.dumps(review_basis, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        packet = {
            "schema_version": 1,
            "packet_type": "aetherstack.decision_review",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "record_id": record_id,
            "tenant_id": tenant_id,
            "record": review_record,
            "feedback_events": events,
            "evidence_origin_mappings": evidence_origin_mappings,
            "review_basis_feedback_cursor": feedback_cursor,
            "review_basis_sha256": review_basis_sha256,
            "audit_integrity_at_export": {
                "verified": True,
                "global_event_count": integrity["event_count"],
                "global_terminal_event_hash": tail[0] if tail else "0" * 64,
            },
            "authorization": {
                "production_access_granted": False,
                "data_rights_verified": False,
                "held_out_execution_authorized": False,
                "execution_eligible": False,
            },
            "evidence_origin_verified": False,
            "evidence_origin_mappings_verified": False,
            "interpretation_limits": {
                "record_independence_verified": False,
                "causal_interpretation": False,
                "policy_authorization_granted": False,
                "feedback_changes_saved_recommendation": False,
            },
            "verification_limits": (
                "The packet digest and included feedback event hashes detect changes. Source pins identify the "
                "bytes assessed at export. Included origin mappings are current Data Steward statements pinned to source and approval bytes; "
                "they do not independently prove provenance or legal rights. Source truth and issuer identity require separate review. Task-level "
                "record rows are omitted and represented by a count and digest; source-check summaries can still "
                "contain task or block references, so handle the packet as tenant-sensitive."
            ),
        }
        canonical = json.dumps(packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        packet["packet_sha256"] = hashlib.sha256(canonical).hexdigest()
        return packet
