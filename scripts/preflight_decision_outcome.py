#!/usr/bin/env python3
"""Read-only preflight for a preregistration and source-pinned outcome package."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError
from app.backend.decision_records import (
    DecisionOutcomeEvidence, DecisionPreregistrationCreate, verify_operator_evidence_reference,
)
from app.backend.execution_observations import (
    ExecutionObservationManifest, ExecutorCustodyProof, TaskRuntimeEvidence,
)
from app.backend.execution_observations import verify_observation_signature
from scripts.operator_key_custody_attestations import verify_executor_key_custody
from services.common.private_files import FileTooLargeError, NoFollowFileError, hash_file_no_follow
from app.backend.trial_registration import decode_unique_json
from app.backend.trial_registration import verify_frozen_trial_registration
from scripts.preflight_trial_inputs import verify_trial_input_manifest


def _read_json(path: Path, limit: int = 32 * 1024 * 1024):
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise ValueError("platform does not support no-follow JSON reads")
    path = Path(path)
    if ".." in path.parts:
        raise ValueError("JSON source path cannot contain parent-directory traversal")
    absolute = path if path.is_absolute() else Path.cwd() / path
    parts = absolute.parts[1:]
    if not parts:
        raise ValueError("JSON source path must name a regular file")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory_fd = os.open(os.sep, directory_flags)
    try:
        for part in parts[:-1]:
            next_fd = os.open(part, directory_flags, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
        try:
            if not stat.S_ISREG(os.fstat(file_fd).st_mode):
                raise ValueError("JSON source must be a regular file")
            with os.fdopen(file_fd, "rb", closefd=False) as source:
                raw = source.read(limit + 1)
        finally:
            os.close(file_fd)
    finally:
        os.close(directory_fd)
    if len(raw) > limit:
        raise ValueError(f"{path} exceeds the {limit}-byte limit")
    return raw, decode_unique_json(raw.decode("utf-8"))


def _verify_outcome_task_cohort(evidence: DecisionOutcomeEvidence, manifest_path: Path,
                               source_root: Path) -> dict:
    """Bind outcome task IDs and bytes to the source-pinned eligible cohort."""
    try:
        _, manifest = _read_json(manifest_path, 1024 * 1024)
        artifacts = {item["role"]: item for item in manifest["artifacts"]}
        payloads = {}
        for role in ("workload_definition", "eligible_task_manifest"):
            artifact = artifacts[role]
            reference = Path(artifact["reference"])
            if reference.is_absolute() or ".." in reference.parts:
                raise ValueError("unsafe artifact reference")
            raw, _ = _read_json(source_root / reference)
            if hashlib.sha256(raw).hexdigest() != artifact["sha256"]:
                raise ValueError("artifact digest mismatch")
            payloads[role] = decode_unique_json(raw.decode("utf-8"))
        workload = payloads["workload_definition"]
        eligible = payloads["eligible_task_manifest"]
        task_digests = {item["task_id"]: item["task_sha256"] for item in workload["tasks"]}
        eligible_ids = set(eligible["eligible_task_ids"])
        outcome_ids = {task.task_id for task in evidence.task_records}
        if outcome_ids != eligible_ids:
            return {"status": "task_id_set_mismatch", "verified": False,
                    "eligible_task_count": len(eligible_ids), "outcome_task_count": len(outcome_ids)}
        if any(task_digests.get(task.task_id) != task.task_sha256 for task in evidence.task_records):
            return {"status": "task_content_digest_mismatch", "verified": False,
                    "eligible_task_count": len(eligible_ids), "outcome_task_count": len(outcome_ids)}
        return {"status": "verified", "verified": True,
                "eligible_task_count": len(eligible_ids), "outcome_task_count": len(outcome_ids),
                "eligible_task_manifest_sha256": artifacts["eligible_task_manifest"]["sha256"],
                "workload_definition_sha256": artifacts["workload_definition"]["sha256"]}
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return {"status": "unavailable_or_invalid", "verified": False}


def _verify_execution_observation(
    evidence: DecisionOutcomeEvidence, *, observation_path: Path | None,
    source_root: Path, tenant_id: str, context_verification: dict,
    executor_public_key_path: Path | None = None,
    executor_custody_proof_path: Path | None = None,
) -> dict:
    result = {
        "status": "not_provided", "source_pins_verified": False,
        "runner_authenticity_verified": False,
        "signature_status": "not_checked",
        "observation_sha256": None, "task_count": 0, "executor_key_id": None,
        "custody_verification": {"status": "not_provided", "custody_authenticated": False},
    }
    if not evidence.execution_observation_reference:
        return result
    result["status"] = "observation_input_required"
    try:
        reference = observation_path.resolve(strict=True).relative_to(
            source_root.resolve()
        ).as_posix() if observation_path is not None else None
    except (OSError, ValueError):
        reference = None
    if reference != evidence.execution_observation_reference or observation_path is None:
        result["status"] = "observation_reference_unavailable"
        return result
    if (not reference.startswith(("data/evidence/", "data/exports/"))
            or Path(reference).is_absolute() or ".." in Path(reference).parts):
        result["status"] = "unsafe_observation_reference"
        return result
    source_check = verify_operator_evidence_reference(
        reference, evidence.execution_observation_sha256, source_root, tenant_id=tenant_id,
    )
    if source_check.get("source_bytes_verified") is not True:
        result["status"] = "observation_source_unverified"
        return result
    try:
        raw, value = _read_json(observation_path, 8 * 1024 * 1024)
        observation = ExecutionObservationManifest.model_validate(value)
    except (OSError, UnicodeDecodeError, ValueError, ValidationError):
        result["status"] = "observation_schema_invalid"
        return result
    result["observation_sha256"] = hashlib.sha256(raw).hexdigest()
    if result["observation_sha256"] != evidence.execution_observation_sha256:
        result["status"] = "observation_changed_during_read"
        return result
    if (observation.trial_input_manifest_sha256 != evidence.trial_input_manifest_sha256
            or observation.execution_context_sha256 != evidence.execution_context_sha256):
        result["status"] = "observation_context_mismatch"
        return result
    expected_environment = context_verification.get("environment_snapshot_sha256")
    expected_toolchain = context_verification.get("model_toolchain_manifest_sha256")
    if not expected_environment or not expected_toolchain:
        result["status"] = "registered_environment_toolchain_unavailable"
        return result
    expected_task_ids = {task.task_id for task in evidence.task_records}
    outcome_task_digests = {task.task_id: task.task_sha256.lower() for task in evidence.task_records}
    observed_task_digests = {item.task_id: item.task_sha256 for item in observation.observations}
    if ({item.task_id for item in observation.observations} != expected_task_ids
            or observed_task_digests != outcome_task_digests):
        result["status"] = "task_coverage_mismatch"
        return result
    for item in observation.observations:
        if (item.environment_snapshot_sha256 != expected_environment
                or item.model_toolchain_manifest_sha256 != expected_toolchain):
            result["status"] = "observed_context_mismatch"
            return result
        runtime_source = verify_operator_evidence_reference(
            item.runtime_evidence_reference, item.runtime_evidence_sha256,
            source_root, tenant_id=tenant_id,
        )
        if runtime_source.get("source_bytes_verified") is not True:
            result["status"] = "runtime_evidence_source_unverified"
            return result
        try:
            runtime_raw, runtime_value = _read_json(source_root / item.runtime_evidence_reference, 256 * 1024)
            runtime = TaskRuntimeEvidence.model_validate(runtime_value)
        except (OSError, UnicodeDecodeError, ValueError, ValidationError):
            result["status"] = "runtime_evidence_invalid"
            return result
        if hashlib.sha256(runtime_raw).hexdigest() != item.runtime_evidence_sha256:
            result["status"] = "runtime_evidence_changed_during_read"
            return result
        if (runtime.run_id != observation.run_id or runtime.task_id != item.task_id
                or runtime.task_sha256 != outcome_task_digests[item.task_id]
                or runtime.environment_snapshot_sha256 != expected_environment
                or runtime.model_toolchain_manifest_sha256 != expected_toolchain):
            result["status"] = "runtime_evidence_mismatch"
            return result
    result.update({
        "status": "source_pins_verified_unattested",
        "source_pins_verified": True,
        "task_count": len(observation.observations),
    })
    expected_key_digest = context_verification.get("executor_signing_key_sha256")
    if not expected_key_digest:
        result["signature_status"] = "executor_key_not_preregistered"
        return result
    if executor_public_key_path is None:
        result["signature_status"] = "executor_public_key_required"
        return result
    try:
        public_key_digest, _, public_key_bytes = hash_file_no_follow(
            executor_public_key_path, max_bytes=64 * 1024, collect_bytes=True,
        )
    except (FileTooLargeError, NoFollowFileError, OSError, ValueError):
        result["signature_status"] = "executor_public_key_unreadable"
        return result
    if public_key_digest != expected_key_digest:
        result["signature_status"] = "executor_public_key_pin_mismatch"
        return result
    try:
        key_id = verify_observation_signature(
            observation, public_key_bytes or b"", expected_key_digest,
        )
    except ValueError as exc:
        result["signature_status"] = str(exc).replace(" ", "_")
        return result
    if not evidence.executor_custody_proof_reference or executor_public_key_path is None:
        result["signature_status"] = "executor_custody_proof_required"
        return result
    try:
        proof_reference = executor_custody_proof_path.resolve(strict=True).relative_to(
            source_root.resolve()
        ).as_posix() if executor_custody_proof_path is not None else None
    except (OSError, ValueError):
        proof_reference = None
    if (proof_reference != evidence.executor_custody_proof_reference
            or not proof_reference.startswith(("data/evidence/", "data/exports/"))):
        result["signature_status"] = "executor_custody_proof_reference_unavailable"
        return result
    proof_source = verify_operator_evidence_reference(
        proof_reference, evidence.executor_custody_proof_sha256,
        source_root, tenant_id=tenant_id,
    )
    if proof_source.get("source_bytes_verified") is not True:
        result["signature_status"] = "executor_custody_proof_source_unverified"
        return result
    try:
        proof_raw, proof_value = _read_json(executor_custody_proof_path, 512 * 1024)
        proof = ExecutorCustodyProof.model_validate(proof_value)
    except (OSError, UnicodeDecodeError, ValueError, ValidationError):
        result["signature_status"] = "executor_custody_proof_invalid"
        return result
    if hashlib.sha256(proof_raw).hexdigest() != evidence.executor_custody_proof_sha256:
        result["signature_status"] = "executor_custody_proof_changed_during_read"
        return result
    expected_key_reference = executor_public_key_path.resolve(strict=True).relative_to(
        source_root.resolve()
    ).as_posix()
    if proof.executor_public_key_reference != expected_key_reference:
        result["signature_status"] = "executor_public_key_reference_differs_from_custody_proof"
        return result
    trust_manifest_digest = context_verification.get("executor_custody_trust_manifest_sha256")
    if not trust_manifest_digest:
        result["signature_status"] = "executor_custody_trust_manifest_not_preregistered"
        return result
    try:
        custody = verify_executor_key_custody(
            proof, source_root,
            expected_executor_public_key_sha256=expected_key_digest,
            expected_trust_manifest_sha256=trust_manifest_digest,
        )
    except (OSError, ValueError) as exc:
        result["custody_verification"] = {
            "status": str(exc).replace(" ", "_"), "custody_authenticated": False,
        }
        result["signature_status"] = "executor_custody_unverified"
        return result
    if custody.get("executor_key_id") != key_id:
        result["custody_verification"] = {
            "status": "custodied_key_id_differs_from_observation_signer",
            "custody_authenticated": False,
        }
        result["signature_status"] = "executor_custody_unverified"
        return result
    result.update({
        "status": "signature_verified",
        "signature_status": "verified",
        "runner_authenticity_verified": True,
        "executor_key_id": key_id,
        "custody_verification": {
            "status": "verified", "custody_authenticated": True,
            "receipt_id": custody["receipt_id"],
            "attestor_id": custody["attestor_id"],
            "key_owner_id": custody["key_owner_id"],
            "trust_manifest_sha256": custody["trust_manifest_sha256"],
            "physical_custody_independently_observed": False,
        },
    })
    return result


def preflight(preregistration_path: Path, outcome_path: Path, source_root: Path = ROOT,
              tenant_id: str | None = None,
              trial_registration_root: Path | None = None,
              protocol_sha256: str | None = None,
              trial_input_manifest_path: Path | None = None,
              trial_input_source_root: Path | None = None,
              execution_observation_path: Path | None = None,
              executor_public_key_path: Path | None = None,
              executor_custody_proof_path: Path | None = None) -> dict:
    prereg_raw, prereg_value = _read_json(preregistration_path, 1024 * 1024)
    outcome_raw, outcome_value = _read_json(outcome_path)
    prereg = DecisionPreregistrationCreate.model_validate(prereg_value)
    evidence = DecisionOutcomeEvidence.model_validate(outcome_value)
    registration_integrity = "not_linked"
    protocol_digest = protocol_sha256 or prereg.frozen_trial_protocol_sha256
    if (protocol_sha256 and prereg.frozen_trial_protocol_sha256
            and protocol_sha256 != prereg.frozen_trial_protocol_sha256):
        registration_integrity = "hash_argument_mismatch"
    if protocol_digest:
        if registration_integrity == "hash_argument_mismatch":
            pass
        elif tenant_id is None:
            registration_integrity = "unverified_tenant_required"
        else:
            namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
            expected_registration = {
                key: value for key, value in prereg_value.items()
                if key not in {
                    "frozen_trial_protocol_reference",
                    "frozen_trial_workbench_preregistration_sha256",
                    "tenant_namespace",
                }
            }
            try:
                verify_frozen_trial_registration(
                    trial_registration_root or source_root / "data/registrations",
                    protocol_digest, namespace,
                    expected_preregistration=expected_registration,
                )
            except (OSError, UnicodeDecodeError, ValueError):
                registration_integrity = "invalid"
            else:
                registration_integrity = "verified"
    cohort_matches = evidence.eligible_task_count == prereg.eligible_task_count
    block_plan_matches = (
        prereg.planned_matched_block_count is None
        or len(evidence.matched_blocks) == prereg.planned_matched_block_count
    )
    try:
        outcome_reference = outcome_path.resolve(strict=True).relative_to(source_root.resolve()).as_posix()
    except (OSError, ValueError):
        outcome_reference = None
    api_verification = verify_operator_evidence_reference(
        outcome_reference,
        hashlib.sha256(outcome_raw).hexdigest(),
        source_root,
        tenant_id=tenant_id or "local",
        observed_policy_metrics=evidence.model_dump(mode="json")["policies"],
        observed_eligible_task_count=evidence.eligible_task_count,
        preregistration={
            **prereg_value,
            "_frozen_trial_protocol_integrity": registration_integrity,
        },
    )
    execution_context_verification = {
        "status": "not_provided", "verified": False,
        "manifest_sha256": None, "execution_context_sha256": None,
        "executor_key_rotation_status": "not_provided",
    }
    task_cohort_verification = {"status": "not_verified", "verified": False}
    if evidence.trial_input_manifest_reference:
        context_result = {**execution_context_verification, "status": "manifest_input_required"}
        try:
            manifest_reference = trial_input_manifest_path.resolve(strict=True).relative_to(
                source_root.resolve()
            ).as_posix() if trial_input_manifest_path is not None else None
        except (OSError, ValueError):
            manifest_reference = None
        if (manifest_reference == evidence.trial_input_manifest_reference
                and trial_input_manifest_path is not None
                and trial_input_source_root is not None):
            manifest_bytes = verify_operator_evidence_reference(
                evidence.trial_input_manifest_reference,
                evidence.trial_input_manifest_sha256,
                source_root,
                tenant_id=tenant_id or "local",
            )
            if manifest_bytes.get("source_bytes_verified") is True:
                try:
                    manifest_report = verify_trial_input_manifest(
                        manifest_path=trial_input_manifest_path,
                        source_root=trial_input_source_root,
                    )
                except (OSError, ValueError):
                    context_result["status"] = "manifest_invalid"
                else:
                    digest_matches = (
                        manifest_report.get("manifest_sha256") == evidence.trial_input_manifest_sha256
                    )
                    context_matches = (
                        manifest_report.get("execution_context_sha256") == evidence.execution_context_sha256
                    )
                    pins_verified = manifest_report.get("source_pins_verified") is True
                    if pins_verified and digest_matches and context_matches:
                        task_cohort_verification = _verify_outcome_task_cohort(
                            evidence, trial_input_manifest_path, trial_input_source_root,
                        )
                        verified_by_role = {
                            item["role"]: item["sha256"]
                            for item in manifest_report["verified_sources"]
                        }
                        context_result.update({
                            "status": "verified", "verified": True,
                            "manifest_sha256": manifest_report["manifest_sha256"],
                            "execution_context_sha256": manifest_report["execution_context_sha256"],
                            "environment_snapshot_sha256": verified_by_role["environment_snapshot"],
                            "model_toolchain_manifest_sha256": verified_by_role["model_toolchain_manifest"],
                            "executor_signing_key_sha256": manifest_report.get("executor_signing_key_sha256"),
                            "executor_custody_trust_manifest_sha256": manifest_report.get(
                                "executor_custody_trust_manifest_sha256"
                            ),
                            "executor_key_rotation_status": manifest_report.get(
                                "executor_key_rotation_status", "not_declared"
                            ),
                        })
                    else:
                        context_result["status"] = "manifest_or_context_mismatch"
        elif manifest_reference is None:
            context_result["status"] = "manifest_reference_unavailable"
        execution_context_verification = context_result
    execution_observation_verification = _verify_execution_observation(
        evidence, observation_path=execution_observation_path,
        source_root=source_root, tenant_id=tenant_id or "local",
        context_verification=execution_context_verification,
        executor_public_key_path=executor_public_key_path,
        executor_custody_proof_path=executor_custody_proof_path,
    )
    if execution_context_verification["verified"]:
        pinned_hashes = {
            item["role"]: item["sha256"]
            for item in manifest_report["verified_sources"]
        }
        api_verification = verify_operator_evidence_reference(
            outcome_reference,
            hashlib.sha256(outcome_raw).hexdigest(),
            source_root,
            tenant_id=tenant_id or "local",
            observed_policy_metrics=evidence.model_dump(mode="json")["policies"],
            observed_eligible_task_count=evidence.eligible_task_count,
            preregistration={
                **prereg_value,
                "_frozen_trial_protocol_integrity": registration_integrity,
                "_cost_rate_card_sha256": pinned_hashes["cost_rate_card"],
            },
        )
    api_assessment = api_verification.get("matched_outcome_assessment") or {}
    registered_gates = api_assessment.get("registered_decision_gates", {})
    absolute_feasibility = api_assessment.get("absolute_quality_feasibility", {})
    uncertainty = api_assessment.get("uncertainty", {})
    all_gates_clear = bool(registered_gates) and all(
        gate.get("clear") is True for gate in registered_gates.values()
    )
    integrity_verified = api_assessment.get("source_bytes_verified") is True
    if (not cohort_matches or not block_plan_matches
            or not evidence.matched_blocks
            or not integrity_verified
            or registration_integrity in {
                "invalid", "unverified_tenant_required", "hash_argument_mismatch",
            }):
        status = "blocked"
    elif evidence.evidence_status == "synthetic":
        status = "mechanics_only"
    elif evidence.evidence_status != "measured":
        status = "not_measured"
    else:
        status = (
            "preflight_complete"
            if all_gates_clear and registration_integrity == "verified"
            else "gates_not_clear"
        )
    prediction_eligibility = {
        "measured_outcomes": api_assessment.get("evidence_status") == "measured",
        "source_bytes_verified": api_assessment.get("source_bytes_verified") is True,
        "execution_context_verified": execution_context_verification["verified"] is True,
        "complete_task_ledger": api_assessment.get("complete_task_ledger") is True,
        "source_pinned_task_cohort": task_cohort_verification.get("verified") is True,
        "complete_attributable_cost_ledger": api_assessment.get("complete_attributable_cost_ledger") is True,
        "planned_matched_blocks_complete": api_assessment.get("planned_matched_blocks_complete") is True,
        "source_pinned_policy_configurations": api_assessment.get("policy_configurations_match_preregistration") is True,
        "frozen_protocol_integrity": api_assessment.get(
            "frozen_trial_protocol_integrity", registration_integrity
        ),
    }
    prediction_assessment = api_assessment.get("prediction_assessment")
    prediction_eligibility["run_observation_sources_verified"] = (
        execution_observation_verification["source_pins_verified"] is True
    )
    prediction_eligibility["runner_authenticity_verified"] = (
        execution_observation_verification["runner_authenticity_verified"] is True
    )
    cost_checks = api_verification.get("cost_evidence_checks") or []
    rate_card_reconciled = bool(cost_checks) and all(
        bool(check.get("rate_card_checks"))
        and all(item.get("status") == "verified" for item in check["rate_card_checks"])
        for check in cost_checks
    )
    prediction_eligibility["pinned_rate_card_reconciled"] = rate_card_reconciled
    prediction_eligible = (
        api_assessment.get("prediction_check_eligible") is True
        and execution_context_verification["verified"] is True
        and rate_card_reconciled
        and execution_observation_verification["source_pins_verified"] is True
        and execution_observation_verification["runner_authenticity_verified"] is True
        and task_cohort_verification.get("verified") is True
    )
    if evidence.evidence_status == "measured" and (
        not execution_context_verification["verified"] or not rate_card_reconciled
        or not execution_observation_verification["source_pins_verified"]
        or not execution_observation_verification["runner_authenticity_verified"]
    ):
        status = "blocked"
    if (
        api_verification.get("source_bytes_verified") is not True
        or api_verification.get("metrics_reconciliation") != "verified_matches_source"
        or api_verification.get("matched_outcome_reconciliation") != "verified"
    ):
        status = "blocked"
    return {
        "schema": "aetherstack.decision-outcome-preflight/1",
        "status": status,
        "preflight_only": True,
        "record_written": False,
        "evidence_status": evidence.evidence_status,
        "preregistration_sha256": hashlib.sha256(prereg_raw).hexdigest(),
        "outcome_sha256": hashlib.sha256(outcome_raw).hexdigest(),
        "outcome_evidence_reference": outcome_reference,
        "outcome_evidence_verification": {
            "status": api_verification.get("status"),
            "source_bytes_verified": api_verification.get("source_bytes_verified"),
            "metrics_reconciliation": api_verification.get("metrics_reconciliation"),
            "matched_outcome_reconciliation": api_verification.get("matched_outcome_reconciliation"),
            "matched_outcome_error": api_verification.get("matched_outcome_error"),
        },
        "eligible_task_count_matches": cohort_matches,
        "source_integrity": {
            "status": "verified" if integrity_verified else "unverified",
            "source_bytes_verified": integrity_verified,
        },
        "matched_block_count": len(evidence.matched_blocks),
        "planned_matched_block_count": prereg.planned_matched_block_count,
        "matched_block_plan_matches": block_plan_matches,
        "frozen_protocol_integrity": registration_integrity,
        "frozen_protocol_sha256": protocol_digest,
        "execution_context_verification": execution_context_verification,
        "task_cohort_verification": task_cohort_verification,
        "executor_key_rotation_status": execution_context_verification.get(
            "executor_key_rotation_status", "not_provided"
        ),
        "execution_observation_verification": execution_observation_verification,
        "cost_rate_card_verification": {
            "status": "verified" if rate_card_reconciled else "missing_or_unverified",
            "verified": rate_card_reconciled,
        },
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "all_registered_gates_clear": all_gates_clear,
        "prediction_check_eligible": prediction_eligible,
        "prediction_assessment": prediction_assessment,
        "prediction_eligibility": prediction_eligibility,
        "registered_decision_gates": registered_gates,
        "absolute_quality_feasibility": absolute_feasibility,
        "uncertainty": {
            "method": uncertainty.get("method"),
            "resamples": uncertainty.get("resamples"),
            "seed": uncertainty.get("seed"),
            "pairwise_cost_comparisons": uncertainty.get("pairwise_cost_comparisons", {}),
            "quality_rate_comparisons_vs_incumbent": uncertainty.get("quality_rate_comparisons_vs_incumbent", {}),
        },
        "next_measurement": api_assessment.get("next_measurement"),
        "operator_handoff": [
            {
                "role": "Decision owner",
                "evidence_needed": "Named adoption approver; signed workload-specific acceptance, cost, reversal, and stop rules; explicit authorization reference for each data source and permitted use.",
                "next_action": "Complete and approve the matched-operator trial protocol before any held-out access.",
            },
            {
                "role": "Data steward and held-out custodian",
                "evidence_needed": "Permissioned workload manifest, frozen eligible-task denominator, held-out split and access controls, reviewer access, retention/deletion terms, and custody record.",
                "next_action": "Provide the approved workload package and keep held-out labels sealed until the preregistration and decision are frozen.",
            },
            {
                "role": "Policy owner",
                "evidence_needed": "Immutable incumbent, serving-planner, and AetherStack configurations with source references and SHA-256; matched task/attempt ledger with attributable cost source records.",
                "next_action": "Export and reconcile the three-arm configuration and cost manifests against the approved preregistration.",
            },
            {
                "role": "Identity and platform operator",
                "evidence_needed": "Provider discovery/JWKS, issuer and API audience, public client ID, HTTPS callback and team origin, trusted tenant/role mapping, external audit retention, deployment identity/rollback record, and recovery drill with separately held audit checkpoint.",
                "required_configuration": [
                    "AETHERSTACK_AUTH_MODE=oidc_api", "AETHERSTACK_OIDC_ISSUER",
                    "AETHERSTACK_OIDC_AUDIENCE", "AETHERSTACK_OIDC_JWKS_URL",
                    "AETHERSTACK_OIDC_CLIENT_ID", "AETHERSTACK_OIDC_REDIRECT_URI",
                    "AETHERSTACK_CORS_ORIGINS",
                ],
                "production_gate_roles": [
                    "aetherstack:gate:identity", "aetherstack:gate:isolation",
                    "aetherstack:gate:audit", "aetherstack:gate:deployment",
                    "aetherstack:gate:recovery",
                ],
                "next_action": "Have named reviewers configure the provider values through the secret/deployment manager, verify live token and key-rotation behavior, anchor the audit chain externally, and complete deployment rollback and recovery drills before team or production use.",
            },
        ],
        "limitations": [
            "This command is read-only and does not append an audit event or authorize a trial.",
            "Measured status is asserted by the input; this preflight cannot establish data rights or held-out provenance.",
            "A successful local source check is not operator approval or production readiness.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preregistration", required=True, type=Path)
    parser.add_argument("--outcome", required=True, type=Path)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--tenant-id", help="Tenant namespace for private evidence receipt checks")
    parser.add_argument("--trial-registration-root", type=Path,
                        help="Root containing tenant-scoped frozen trial bundles")
    parser.add_argument("--protocol-sha256",
                        help="Content address of the frozen bundle when the exported preregistration remains unbound")
    parser.add_argument("--trial-input-manifest", type=Path,
                        help="verified source-pinned trial-input manifest referenced by the outcome ledger")
    parser.add_argument("--trial-input-source-root", type=Path,
                        help="root used to resolve the manifest's pinned input files")
    parser.add_argument("--execution-observation", type=Path,
                        help="source-pinned runner observation manifest referenced by the outcome")
    parser.add_argument("--executor-public-key", type=Path,
                        help="Ed25519 PEM key whose digest is pinned by the preregistered toolchain manifest")
    parser.add_argument("--executor-custody-proof", type=Path,
                        help="pinned, independently signed key-custody proof referenced by the outcome")
    args = parser.parse_args(argv)
    try:
        if (args.trial_input_manifest is None) != (args.trial_input_source_root is None):
            raise ValueError("--trial-input-manifest and --trial-input-source-root must be supplied together")
        report = preflight(args.preregistration, args.outcome, args.source_root,
                           args.tenant_id, args.trial_registration_root,
                           args.protocol_sha256, args.trial_input_manifest,
                           args.trial_input_source_root, args.execution_observation,
                           args.executor_public_key, args.executor_custody_proof)
    except (OSError, UnicodeDecodeError, ValueError, ValidationError) as exc:
        print(json.dumps({"status": "invalid", "preflight_only": True, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] in {"preflight_complete", "mechanics_only", "gates_not_clear", "not_measured"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
