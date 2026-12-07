#!/usr/bin/env python3
"""Check the digest and audit event proofs in a Workbench decision review packet."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.strict_json import decode_unique_json
from app.backend.lab09_baseline import lab09_scenario_evidence_basis


def _digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _audit_event_digest(value: object) -> str:
    # Match DecisionRecordStore._append_audit's default ensure_ascii=True encoding.
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_packet(packet: object) -> dict:
    if not isinstance(packet, dict) or packet.get("schema_version") != 1:
        raise ValueError("unsupported decision review packet schema")
    if packet.get("packet_type") != "aetherstack.decision_review":
        raise ValueError("unexpected decision review packet type")
    packet_hash = packet.get("packet_sha256")
    if not isinstance(packet_hash, str) or _digest({k: v for k, v in packet.items() if k != "packet_sha256"}) != packet_hash:
        raise ValueError("decision review packet SHA-256 mismatch")
    record_id, tenant_id = packet.get("record_id"), packet.get("tenant_id")
    record, events = packet.get("record"), packet.get("feedback_events")
    if not isinstance(record_id, str) or not isinstance(tenant_id, str) or not isinstance(record, dict) or not isinstance(events, list):
        raise ValueError("decision review packet identity or payload is malformed")
    scenario = record.get("lab09_scenario_configuration")
    basis = record.get("lab09_scenario_evidence_basis")
    if scenario is None:
        if basis is not None:
            raise ValueError("Lab 09 scenario evidence basis has no registered configuration")
        scenario_evidence_verified = False
    else:
        expected_basis = lab09_scenario_evidence_basis(scenario)
        if basis != expected_basis:
            raise ValueError("Lab 09 scenario evidence basis does not match the selected configuration")
        for entry in basis["entries"]:
            reference, expected = entry["source_reference"], entry["source_sha256"]
            if reference is None:
                if expected is not None:
                    raise ValueError("Lab 09 no-source assumption has an unexpected source digest")
                continue
            relative = Path(reference)
            candidate = ROOT / relative
            if relative.is_absolute() or ".." in relative.parts or any(
                (ROOT / Path(*relative.parts[:index])).is_symlink()
                for index in range(1, len(relative.parts) + 1)
            ) or not candidate.is_file():
                raise ValueError("Lab 09 evidence source is missing or outside the repository")
            observed = hashlib.sha256(candidate.read_bytes()).hexdigest()
            if observed != expected:
                raise ValueError("Lab 09 evidence source digest changed")
        scenario_evidence_verified = True
    uncertainty = record.get("comparison", {}).get("uncertainty") if isinstance(record.get("comparison"), dict) else None
    if not isinstance(uncertainty, (dict, str)):
        raise ValueError("decision comparison or uncertainty assessment is missing")
    verifier_audit = uncertainty.get("verifier_audit") if isinstance(uncertainty, dict) else None
    plan_summary = record.get("verifier_sampling_plan_verification")
    source_integrity = record.get("comparison", {}).get("source_integrity", {})
    source_checks = source_integrity.get("verifier_sampling_plan_checks", []) if isinstance(source_integrity, dict) else []
    if not isinstance(source_checks, list):
        raise ValueError("review packet source-integrity verifier plan checks are malformed")
    if verifier_audit is not None and not isinstance(verifier_audit, dict):
        raise ValueError("review packet verifier audit uncertainty is malformed")
    if isinstance(verifier_audit, dict):
        quality = verifier_audit.get("quality_threshold_assessment")
        if quality is not None:
            if not isinstance(quality, dict) or quality.get("thresholds") != record.get("verifier_quality_thresholds"):
                raise ValueError("review packet verifier quality thresholds do not match the saved preregistered record")
            current_source_verified = quality.get("current_source_bytes_verified")
            current_source = record.get("comparison", {}).get("source_integrity", {})
            if current_source_verified is not None and (
                not isinstance(current_source, dict)
                or current_source_verified is not (current_source.get("source_bytes_verified") is True)
            ):
                raise ValueError("review packet verifier source-current status disagrees with source integrity")
            if record.get("verifier_quality_thresholds") is None:
                if quality.get("status") != "not_registered" or quality.get("approval_status") != "not_applicable":
                    raise ValueError("review packet must show unregistered verifier quality thresholds")
            elif (
                quality.get("status") != "pending_independent_operator_approval"
                or quality.get("approval_status") != "not_approved"
                or quality.get("decision_gate_effect") != "none_informational_only"
                or quality.get("production_claims_allowed") is not False
            ):
                raise ValueError("review packet verifier quality bounds cannot grant approval or change gates")
    if verifier_audit is None or verifier_audit.get("status") == "not_estimated_no_audit_records":
        if plan_summary is not None and (
            not isinstance(plan_summary, dict)
            or plan_summary.get("status") != "no_verifier_audits"
            or plan_summary.get("checks") != source_checks
            or plan_summary.get("informational_only") is not True
        ):
            raise ValueError("review packet verifier sampling plan summary is inconsistent")
    else:
        if not isinstance(plan_summary, dict):
            raise ValueError("review packet must include verifier sampling plan verification")
        if (plan_summary.get("checks") != source_checks
                or plan_summary.get("expected_sampling_plan_sha256") != verifier_audit.get("sampling_plan_sha256")
                or plan_summary.get("expected_sampling_design") != verifier_audit.get("sampling_design")
                or plan_summary.get("informational_only") is not True):
            raise ValueError("review packet verifier sampling plan summary does not match the comparison")
        matching_verified_plan = any(
            isinstance(check, dict)
            and check.get("status") == "verified_contract"
            and check.get("sha256") == verifier_audit.get("sampling_plan_sha256")
            and check.get("sampling_design") == verifier_audit.get("sampling_design")
            for check in source_checks
        )
        expected_status = "verified_contract" if matching_verified_plan else "unverified_or_mismatched"
        if plan_summary.get("status") != expected_status:
            raise ValueError("review packet verifier sampling plan status is inconsistent")
    count, commitment = record.get("task_record_count"), record.get("task_records_sha256")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0 or not isinstance(commitment, str) or len(commitment) != 64:
        raise ValueError("task ledger commitment is malformed")
    input_binding = tuple(record.get(key) for key in (
        "trial_input_manifest_reference", "trial_input_manifest_sha256", "execution_context_sha256",
    ))
    if any(value is not None for value in input_binding) and not all(
        isinstance(value, str) and value for value in input_binding
    ):
        raise ValueError("decision review trial-input binding is incomplete")
    if all(value is not None for value in input_binding) and any(
        not re.fullmatch(r"[0-9a-f]{64}", value)
        for value in input_binding[1:]
    ):
        raise ValueError("decision review trial-input digest is malformed")
    observation_binding = tuple(record.get(key) for key in (
        "execution_observation_reference", "execution_observation_sha256",
    ))
    if any(value is not None for value in observation_binding):
        if (not all(isinstance(value, str) and value for value in observation_binding)
                or not all(isinstance(value, str) and value for value in input_binding)):
            raise ValueError("decision review execution-observation binding is incomplete")
        if not re.fullmatch(r"[0-9a-f]{64}", observation_binding[1]):
            raise ValueError("decision review execution-observation digest is malformed")
    custody_binding = tuple(record.get(key) for key in (
        "executor_custody_proof_reference", "executor_custody_proof_sha256",
    ))
    if any(value is not None for value in custody_binding) and not all(
        isinstance(value, str) and value for value in custody_binding
    ):
        raise ValueError("decision review executor-custody binding is incomplete")
    if all(value is not None for value in custody_binding) and not re.fullmatch(
        r"[0-9a-f]{64}", custody_binding[1]
    ):
        raise ValueError("decision review executor-custody digest is malformed")
    cursor = packet.get("review_basis_feedback_cursor")
    basis_hash = packet.get("review_basis_sha256")
    evidence_mappings = packet.get("evidence_origin_mappings")
    if not isinstance(evidence_mappings, list) or packet.get("evidence_origin_mappings_verified") is not False:
        raise ValueError("decision review packet must include unverified origin mapping qualifications")
    seen_sources: set[tuple[str, str]] = set()
    allowed_mapping_statuses = {
        "unmapped", "attested", "revoked", "expired", "source_changed_or_unavailable",
        "protocol_invalid", "approval_changed_or_unavailable",
    }
    for mapping in evidence_mappings:
        if not isinstance(mapping, dict):
            raise ValueError("evidence origin mapping qualification is malformed")
        source_pair = (mapping.get("source_reference"), mapping.get("source_sha256"))
        if (not isinstance(source_pair[0], str) or not isinstance(source_pair[1], str)
                or len(source_pair[1]) != 64 or source_pair in seen_sources
                or mapping.get("status") not in allowed_mapping_statuses
                or mapping.get("data_rights_verified") is not False):
            raise ValueError("evidence origin mapping qualification is invalid or duplicated")
        seen_sources.add(source_pair)
        if mapping["status"] == "attested" and (
            mapping.get("mapping_claim_attested") is not True
            or mapping.get("source_bytes_verified") is not True
            or mapping.get("frozen_protocol_integrity") != "verified"
        ):
            raise ValueError("current origin mapping does not satisfy its byte and protocol checks")
    basis = {
        "record": record,
        "feedback_events": events,
        "evidence_origin_mappings": evidence_mappings,
        "review_basis_feedback_cursor": cursor,
    }
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0 or _digest(basis) != basis_hash:
        raise ValueError("decision review basis digest mismatch")
    previous_id = 0
    prior_hashes: dict[int, str] = {}
    accepted_bundle_digests: set[str] = set()
    referenced_prior_bundle_digests: set[str] = set()
    previously_reviewed_bundle_digests: set[str] = set()
    package_review_measurement_seen = False
    export_event_count = (packet.get("audit_integrity_at_export") or {}).get("global_event_count")
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("feedback event is malformed")
        audit_id = event.get("audit_id")
        if not isinstance(audit_id, int) or audit_id <= previous_id:
            raise ValueError("feedback event order is malformed")
        previous_id = audit_id
        if (event.get("record_id") != record_id or event.get("tenant_id") != tenant_id
                or event.get("action") not in {"decision_record.operator_decision", "decision_record.outcome"}
                or not isinstance(event.get("details"), dict)):
            raise ValueError("feedback event is outside this tenant decision")
        proof = {key: event.get(key) for key in (
            "audit_id", "occurred_at", "actor_sub", "tenant_id", "action", "record_id", "previous_hash",
        )}
        proof["details"] = event["details"]
        if _audit_event_digest(proof) != event.get("event_hash"):
            raise ValueError(f"audit event hash mismatch at event {audit_id}")
        bundle_digest = event["details"].get("provider_review_bundle_sha256")
        if bundle_digest is not None:
            current = event.get("current_provider_review_bundle_verification")
            if not isinstance(bundle_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", bundle_digest):
                raise ValueError(f"provider review bundle digest is malformed at event {audit_id}")
            if not isinstance(current, dict):
                raise ValueError(f"provider review bundle has no current recheck at event {audit_id}")
            referenced_prior_bundle_digests.add(bundle_digest)
            if (current.get("status") not in {
                    "accepted_for_record_preregistration", "not_accepted_for_record_preregistration",
                    "accepted_bundle_bytes_unavailable", "record_has_no_preregistration",
                    "record_preregistration_unavailable", "current_reverification_failed",
                } or current.get("source_bytes_verified") not in (True, False)
                    or any(current.get(key) is not False for key in (
                        "production_access_granted", "data_rights_verified",
                    ))):
                raise ValueError(f"provider review bundle recheck status is malformed at event {audit_id}")
            if current.get("status") == "accepted_for_record_preregistration":
                accepted = current.get("acceptance_audit_event")
                if (current.get("bundle_sha256") != bundle_digest
                        or current.get("preregistration_id") != record.get("preregistration_id")
                        or current.get("preregistration_sha256") != record.get("preregistration_payload_sha256")
                        or current.get("source_bytes_verified") is not True
                        or any(current.get(key) is not False for key in (
                            "production_access_granted", "data_rights_verified", "held_out_execution_authorized",
                        )) or not isinstance(accepted, dict)):
                    raise ValueError(f"provider review bundle binding is inconsistent at event {audit_id}")
                accepted_proof = {key: accepted.get(key) for key in (
                    "audit_id", "occurred_at", "actor_sub", "tenant_id", "action", "record_id", "previous_hash",
                )}
                accepted_proof["details"] = accepted.get("details")
                accepted_details = accepted.get("details")
                if (_audit_event_digest(accepted_proof) != accepted.get("event_hash")
                        or accepted.get("tenant_id") != tenant_id
                        or accepted.get("action") != "provider_review.bundle_reconciliation"
                        or accepted.get("record_id") != bundle_digest
                        or not isinstance(accepted_details, dict)
                        or accepted_details.get("outcome") != "accepted"
                        or accepted_details.get("attempt_sha256") != current.get("attempt_sha256")
                        or accepted_details.get("preregistration_id") != record.get("preregistration_id")
                        or accepted_details.get("preregistration_sha256") != current.get("preregistration_sha256")
                        or not isinstance(current.get("preregistration_sha256"), str)
                        or not re.fullmatch(r"[0-9a-f]{64}", current["preregistration_sha256"])
                        or not isinstance(accepted.get("audit_id"), int)
                        or not isinstance(export_event_count, int)
                        or accepted["audit_id"] > export_event_count):
                    raise ValueError(f"provider review acceptance proof is invalid at event {audit_id}")
                attempt_body = {key: value for key, value in accepted_details.items() if key != "attempt_sha256"}
                if _audit_event_digest(attempt_body) != accepted_details.get("attempt_sha256"):
                    raise ValueError(f"provider review acceptance attempt digest mismatch at event {audit_id}")
            elif current.get("status") == "not_accepted_for_record_preregistration" and current.get("source_bytes_verified") not in (True, False):
                raise ValueError(f"provider review nonacceptance status is malformed at event {audit_id}")
            if current.get("status") == "accepted_for_record_preregistration":
                accepted_bundle_digests.add(bundle_digest)
            else:
                accepted_bundle_digests.discard(bundle_digest)
        if event["action"] == "decision_record.operator_decision":
            reviewed_bundles = event["details"].get("reviewed_provider_review_bundle_sha256s", [])
            reviewed_proofs = event["details"].get("reviewed_provider_review_bundle_verifications", [])
            if (not isinstance(reviewed_bundles, list)
                    or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                           for value in reviewed_bundles)
                    or reviewed_bundles != sorted(set(reviewed_bundles))):
                raise ValueError(f"reviewed provider-review bundle digest list is malformed at event {audit_id}")
            if (not isinstance(reviewed_proofs, list)
                    or [item.get("bundle_sha256") for item in reviewed_proofs if isinstance(item, dict)] != reviewed_bundles
                    or len(reviewed_proofs) != len(reviewed_bundles)
                    or not set(reviewed_bundles).issubset(referenced_prior_bundle_digests)):
                raise ValueError(f"reviewed provider-review bundle proofs do not match prior outcome references at event {audit_id}")
            for binding in reviewed_proofs:
                accepted = binding.get("acceptance_audit_event")
                accepted_details = accepted.get("details") if isinstance(accepted, dict) else None
                accepted_proof = ({key: accepted.get(key) for key in (
                    "audit_id", "occurred_at", "actor_sub", "tenant_id", "action", "record_id", "previous_hash",
                )} if isinstance(accepted, dict) else {})
                accepted_proof["details"] = accepted_details
                bundle_digest = binding.get("bundle_sha256")
                if (binding.get("status") != "accepted_for_record_preregistration"
                        or binding.get("preregistration_id") != record.get("preregistration_id")
                        or binding.get("preregistration_sha256") != record.get("preregistration_payload_sha256")
                        or binding.get("source_bytes_verified") is not True
                        or any(binding.get(key) is not False for key in (
                            "production_access_granted", "data_rights_verified", "held_out_execution_authorized",
                        ))
                        or not isinstance(accepted_details, dict)
                        or _audit_event_digest(accepted_proof) != accepted.get("event_hash")
                        or accepted.get("tenant_id") != tenant_id
                        or accepted.get("action") != "provider_review.bundle_reconciliation"
                        or accepted.get("record_id") != bundle_digest
                        or accepted_details.get("outcome") != "accepted"
                        or accepted_details.get("attempt_sha256") != binding.get("attempt_sha256")
                        or accepted_details.get("preregistration_id") != record.get("preregistration_id")
                        or accepted_details.get("preregistration_sha256") != record.get("preregistration_payload_sha256")
                        or not isinstance(accepted.get("audit_id"), int)
                        or accepted.get("audit_id") >= audit_id):
                    raise ValueError(f"reviewed provider-review bundle proof is invalid at event {audit_id}")
                attempt_body = {key: value for key, value in accepted_details.items() if key != "attempt_sha256"}
                if _audit_event_digest(attempt_body) != accepted_details.get("attempt_sha256"):
                    raise ValueError(f"reviewed provider-review bundle attempt hash mismatch at event {audit_id}")
            assessment = record.get("prediction_assessment")
            baseline_choice = assessment.get("initial_operator_choice") if isinstance(assessment, dict) else None
            measurement = event["details"].get("review_choice_measurement")
            if event["details"].get("reviewed_packet_basis_sha256") is not None and reviewed_bundles:
                if package_review_measurement_seen or previously_reviewed_bundle_digests:
                    measurement_status = "repeated_follow_up"
                elif baseline_choice is None:
                    measurement_status = "baseline_not_preregistered"
                elif event["details"].get("choice") == "defer":
                    measurement_status = "followup_deferred"
                else:
                    measurement_status = "first_packet_linked_follow_up"
                expected_measurement = {
                    "schema": "aetherstack.review-choice-measurement/1",
                    "status": measurement_status,
                    "preregistration_id": record.get("preregistration_id"),
                    "preregistration_payload_sha256": record.get("preregistration_payload_sha256"),
                    "baseline_choice": baseline_choice,
                    "baseline_source": ("preregistered_initial_operator_choice"
                                         if baseline_choice is not None else "not_preregistered"),
                    "followup_choice": event["details"].get("choice"),
                    "followup_source": "first_packet_linked_operator_decision_after_accepted_package",
                    "reviewed_provider_review_bundle_sha256s": reviewed_bundles,
                    "choice_changed": (baseline_choice != event["details"].get("choice")
                                       if baseline_choice is not None else None),
                    "followup_deferred": event["details"].get("choice") == "defer",
                    "causal_interpretation": False,
                }
                if measurement != expected_measurement:
                    raise ValueError(f"preregistered package-review choice status is invalid at event {audit_id}")
                package_review_measurement_seen = True
            elif measurement is not None:
                raise ValueError(f"package-review choice measurement is outside its preregistered first follow-up at event {audit_id}")
            previously_reviewed_bundle_digests.update(reviewed_bundles)
        reviewed_basis = event["details"].get("reviewed_packet_basis_sha256")
        if reviewed_basis is not None and (
            not isinstance(reviewed_basis, str) or len(reviewed_basis) != 64
            or not isinstance(event["details"].get("review_basis_feedback_cursor"), int)
        ):
            raise ValueError(f"reviewed packet reference is malformed at event {audit_id}")
        if audit_id - 1 in prior_hashes and event.get("previous_hash") != prior_hashes[audit_id - 1]:
            raise ValueError(f"audit chain link mismatch at event {audit_id}")
        prior_hashes[audit_id] = event["event_hash"]
    integrity = packet.get("audit_integrity_at_export")
    if not isinstance(integrity, dict) or integrity.get("verified") is not True:
        raise ValueError("packet does not report a verified audit chain at export")
    authorization = packet.get("authorization")
    required_false = ("production_access_granted", "data_rights_verified", "held_out_execution_authorized", "execution_eligible")
    if not isinstance(authorization, dict) or any(authorization.get(key) is not False for key in required_false):
        raise ValueError("decision review packet must keep all authorization gates false")
    if packet.get("evidence_origin_verified") is not False:
        raise ValueError("decision review evidence origin must remain unverified")
    if packet.get("evidence_origin_mappings_verified") is not False:
        raise ValueError("decision review evidence origin mapping claims must remain unverified")
    interpretation_limits = packet.get("interpretation_limits")
    required_interpretation_limits = (
        "record_independence_verified", "causal_interpretation",
        "policy_authorization_granted", "feedback_changes_saved_recommendation",
    )
    if not isinstance(interpretation_limits, dict) or any(
        interpretation_limits.get(key) is not False for key in required_interpretation_limits
    ):
        raise ValueError("decision review packet must preserve noncausal, nonauthorizing interpretation limits")
    return {
        "valid": True,
        "lab09_scenario_evidence_verified": scenario_evidence_verified,
        "packet_sha256": packet_hash,
        "feedback_event_count": len(events),
        "task_record_count": count,
        "evidence_status": record.get("evidence_status", "unknown"),
        "origin_mapping_count": len(evidence_mappings),
        "current_origin_mapping_count": sum(mapping["status"] == "attested" for mapping in evidence_mappings),
        "uncertainty_included": True,
        "production_access_granted": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "causal_interpretation": False,
        "policy_authorization_granted": False,
        "issuer_authentication": "not provided by packet digest",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, help="tenant-scoped JSON review packet")
    args = parser.parse_args()
    try:
        packet = decode_unique_json(args.packet.read_text(encoding="utf-8"))
        result = verify_packet(packet)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
