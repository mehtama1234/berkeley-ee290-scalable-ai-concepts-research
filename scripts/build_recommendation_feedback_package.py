#!/usr/bin/env python3
"""Bind source-pinned trial outcomes to the packet-reviewed operator choice."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from scripts.verify_decision_review_packet import verify_packet
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/recommendation-feedback-package-v1.schema.json"
HEX = set("0123456789abcdef")
CHOICE_POLICY = {
    "adopt_aetherstack": "aetherstack",
    "adopt_serving_planner": "servingPlanner",
    "retain_incumbent": "incumbent",
}
PIN_APPROVAL_TRUST_SHA_ENV = "AETHERSTACK_PREFLIGHT_PIN_APPROVAL_TRUST_MANIFEST_SHA256"


def _load(path: Path) -> tuple[dict, str]:
    raw = read_file(path, MAX_BYTES)
    value = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("package_input_must_be_object")
    return value, hashlib.sha256(raw).hexdigest()


def _sha(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(char in HEX for char in value)


def build_package(*, trial_input_manifest_path: Path, source_preflight_path: Path, outcome_preflight_path: Path,
                  outcome_evidence_path: Path, review_packet_before_path: Path,
                  review_packet_after_path: Path, preflight_trust_manifest_path: Path | None = None,
                  preflight_pin_approval_receipt_path: Path | None = None,
                  preflight_pin_approval_signature_path: Path | None = None,
                  preflight_pin_approval_public_key_path: Path | None = None,
                  preflight_pin_approval_trust_manifest_path: Path | None = None,
                  preflight_trust_manifest_rollover_packet_path: Path | None = None,
                  source_preflight_signature_path: Path | None = None,
                  source_preflight_signer_public_key_path: Path | None = None,
                  outcome_preflight_signature_path: Path | None = None,
                  outcome_preflight_signer_public_key_path: Path | None = None,
                  deployment_pin_provenance_receipt_path: Path | None = None,
                  deployment_pin_provenance_signature_path: Path | None = None,
                  deployment_pin_provenance_public_key_path: Path | None = None,
                  deployment_pin_provenance_trust_manifest_path: Path | None = None) -> dict:
    source, source_file_sha = _load(source_preflight_path)
    _, manifest_file_sha = _load(trial_input_manifest_path)
    outcome, outcome_report_sha = _load(outcome_preflight_path)
    evidence, outcome_evidence_sha = _load(outcome_evidence_path)
    before, before_file_sha = _load(review_packet_before_path)
    after, after_file_sha = _load(review_packet_after_path)

    signature_inputs = (preflight_trust_manifest_path, preflight_pin_approval_receipt_path,
                        preflight_pin_approval_signature_path, preflight_pin_approval_public_key_path,
                        preflight_pin_approval_trust_manifest_path,
                        preflight_trust_manifest_rollover_packet_path,
                        source_preflight_signature_path, source_preflight_signer_public_key_path,
                        outcome_preflight_signature_path, outcome_preflight_signer_public_key_path)
    signatures_provided = all(value is not None for value in signature_inputs)
    if any(value is not None for value in signature_inputs) and not signatures_provided:
        raise ValueError("preflight_signature_inputs_must_be_supplied_together")

    provenance_inputs = (deployment_pin_provenance_receipt_path, deployment_pin_provenance_signature_path,
                         deployment_pin_provenance_public_key_path, deployment_pin_provenance_trust_manifest_path)
    provenance_provided = all(value is not None for value in provenance_inputs)
    if any(value is not None for value in provenance_inputs) and not provenance_provided:
        raise ValueError("deployment_pin_provenance_inputs_must_be_supplied_together")
    deployment_pin_provenance = None
    if provenance_provided:
        from scripts.verify_preflight_pin_deployment_provenance import verify_provenance
        from scripts.runtime_workload_identity import load_runtime_workload_identity
        deployment_pin_provenance = verify_provenance(
            receipt_path=deployment_pin_provenance_receipt_path,
            signature_path=deployment_pin_provenance_signature_path,
            public_key_path=deployment_pin_provenance_public_key_path,
            trust_manifest_path=deployment_pin_provenance_trust_manifest_path,
            expected_pin_manifest_sha256=os.environ.get(PIN_APPROVAL_TRUST_SHA_ENV, ""),
            pin_file_path=Path(os.environ.get("AETHERSTACK_PREFLIGHT_TRUST_ROOT_PIN_FILE", "")),
            runtime_identity=load_runtime_workload_identity(),
        )

    if source.get("schema") != "aetherstack.trial-input-preflight/1":
        raise ValueError("trial_input_preflight_schema_invalid")
    if source.get("source_pins_verified") is not True or source.get("issues") != []:
        raise ValueError("trial_input_sources_not_clean")
    manifest_sha = source.get("manifest_sha256")
    if not _sha(manifest_sha) or manifest_file_sha != manifest_sha or any(source.get(key) is not False for key in (
        "data_rights_verified", "held_out_execution_authorized", "eligible_for_held_out_execution",
    )):
        raise ValueError("trial_input_report_binding_or_authorization_invalid")
    if outcome.get("schema") != "aetherstack.decision-outcome-preflight/1":
        raise ValueError("decision_outcome_preflight_schema_invalid")
    evidence_status = outcome.get("evidence_status")
    mechanics_only = evidence_status == "synthetic"
    if (outcome.get("preflight_only") is not True or outcome.get("record_written") is not False
            or evidence_status not in {"measured", "synthetic"}
            or (mechanics_only and (outcome.get("status") != "mechanics_only"
                                    or outcome.get("prediction_check_eligible") is not False))
            or (not mechanics_only and (outcome.get("status") != "preflight_complete"
                                        or outcome.get("prediction_check_eligible") is not True))
            or any(outcome.get(key) is not False for key in ("data_rights_verified", "held_out_execution_authorized"))):
        raise ValueError("outcome_preflight_not_eligible_or_authorization_open")
    signature_verification = None
    if signatures_provided:
        from scripts.verify_external_governance_receipt import verify_receipt
        from scripts.preflight_report_signatures import verify_report_signature
        from scripts.verify_operator_preflight_trust_root_pin import PIN_FILE_ENV, verify_pin_file
        preflight_pin_approval_trust_manifest_sha256 = os.environ.get(PIN_APPROVAL_TRUST_SHA_ENV, "")
        if not _sha(preflight_pin_approval_trust_manifest_sha256):
            raise ValueError("operator_preflight_pin_trust_digest_missing_or_invalid")
        pin_file_raw_path = os.environ.get(PIN_FILE_ENV, "")
        if not pin_file_raw_path:
            raise ValueError("operator_preflight_trust_pin_file_missing")
        pin_file_verification = verify_pin_file(
            Path(pin_file_raw_path), preflight_pin_approval_trust_manifest_sha256,
        )
        _, target_manifest_sha256 = _load(preflight_trust_manifest_path)
        pin_approval = verify_receipt(
            preflight_pin_approval_receipt_path,
            preflight_pin_approval_signature_path,
            preflight_pin_approval_public_key_path,
            preflight_pin_approval_trust_manifest_path,
            preflight_pin_approval_trust_manifest_sha256,
            manifest_path=preflight_trust_manifest_path,
            rollover_packet_path=preflight_trust_manifest_rollover_packet_path,
        )
        if (pin_approval.get("pin_approval_authenticated") is not True
                or pin_approval.get("manifest_sha256") != target_manifest_sha256):
            raise ValueError("preflight_report_trust_manifest_pin_not_approved")
        source_sig = verify_report_signature(
            report_path=source_preflight_path, signature_path=source_preflight_signature_path,
            public_key_path=source_preflight_signer_public_key_path,
            trust_manifest_path=preflight_trust_manifest_path,
            trust_manifest_sha256=target_manifest_sha256,
            expected_kind="trial_input_preflight_report",
        )
        outcome_sig = verify_report_signature(
            report_path=outcome_preflight_path, signature_path=outcome_preflight_signature_path,
            public_key_path=outcome_preflight_signer_public_key_path,
            trust_manifest_path=preflight_trust_manifest_path,
            trust_manifest_sha256=target_manifest_sha256,
            expected_kind="decision_outcome_preflight_report",
        )
        if (source_sig["key_id"] == outcome_sig["key_id"]
                or source_sig["signer_owner_claim"] == outcome_sig["signer_owner_claim"]):
            raise ValueError("preflight_report_signers_must_be_distinct")
        signature_verification = {
            "trial_input_report_sha256": source_sig["report_sha256"],
            "decision_outcome_report_sha256": outcome_sig["report_sha256"],
            "trust_manifest_sha256": target_manifest_sha256,
            "pin_approval_receipt_sha256": pin_approval["receipt_sha256"],
            "pin_approval_trust_manifest_sha256": preflight_pin_approval_trust_manifest_sha256,
            "distinct_signers_verified": True,
            "pin_approval_authenticated": True,
            "pin_approval_trust_root_origin_independently_verified": False,
            "pin_approval_trust_root_pin_source": PIN_APPROVAL_TRUST_SHA_ENV,
            "pin_file_sha256": pin_file_verification["pin_file_sha256"],
            "pin_file_mountpoint": pin_file_verification["mount"]["mountpoint"],
            "pin_file_owner_uid": pin_file_verification["file_owner_uid"],
            "pin_file_expires_at": pin_file_verification["expires_at"],
        }
    elif not mechanics_only:
        raise ValueError("measured_package_requires_pinned_preflight_report_signatures")
    if outcome.get("outcome_sha256") != outcome_evidence_sha:
        raise ValueError("outcome_evidence_digest_differs_from_preflight")
    if evidence.get("evidence_status") != evidence_status:
        raise ValueError("outcome_evidence_status_mismatch")
    if not mechanics_only and evidence.get("trial_input_manifest_sha256") != manifest_sha:
        raise ValueError("outcome_does_not_bind_trial_input_manifest")
    context = outcome.get("execution_context_verification")
    context_verified = (isinstance(context, dict) and context.get("verified") is True
                        and context.get("manifest_sha256") == manifest_sha
                        and context.get("execution_context_sha256") == evidence.get("execution_context_sha256"))
    if not mechanics_only and not context_verified:
        raise ValueError("outcome_execution_context_binding_invalid")
    rotation_status = outcome.get(
        "executor_key_rotation_status", source.get("executor_key_rotation_status", "not_declared")
    )
    context_rotation_status = context.get("executor_key_rotation_status", "not_declared") if isinstance(context, dict) else "not_declared"
    if not mechanics_only and rotation_status != context_rotation_status:
        raise ValueError("executor_key_rotation_status_differs_from_execution_context")
    if rotation_status != source.get("executor_key_rotation_status", "not_declared") and not mechanics_only:
        raise ValueError("executor_key_rotation_status_differs_from_trial_input_preflight")
    if not mechanics_only and rotation_status not in {"not_declared", "same_key_no_rotation", "verified"}:
        raise ValueError("executor_key_rotation_not_approved")
    if outcome.get("source_integrity", {}).get("source_bytes_verified") is not True:
        raise ValueError("outcome_source_bytes_not_verified")
    rate_card_verified = outcome.get("cost_rate_card_verification", {}).get("verified") is True
    if not mechanics_only and not rate_card_verified:
        raise ValueError("pinned_rate_card_not_reconciled")
    runner_verified = outcome.get("execution_observation_verification", {}).get("runner_authenticity_verified") is True
    if not mechanics_only and not runner_verified:
        raise ValueError("runner_authenticity_not_verified")

    before_check = verify_packet(before)
    after_check = verify_packet(after)
    if before_check.get("valid") is not True or after_check.get("valid") is not True:
        raise ValueError("decision_review_packet_invalid")
    if (before.get("record_id") != after.get("record_id")
            or before.get("tenant_id") != after.get("tenant_id")
            or before.get("record") != after.get("record")
            or before.get("evidence_origin_mappings") != after.get("evidence_origin_mappings")):
        raise ValueError("review_packets_do_not_describe_same_unchanged_decision_basis")
    if any(packet.get("authorization", {}).get(key) is not False for packet in (before, after)
           for key in ("production_access_granted", "data_rights_verified", "held_out_execution_authorized", "execution_eligible")):
        raise ValueError("review_packet_authorization_flags_invalid")
    prior_events = before.get("feedback_events", [])
    later_events = after.get("feedback_events", [])
    if later_events[:len(prior_events)] != prior_events:
        raise ValueError("review_packet_feedback_history_not_preserved")

    record = before["record"]
    prediction = record.get("prediction_assessment")
    comparison = record.get("comparison")
    uncertainty = comparison.get("uncertainty") if isinstance(comparison, dict) else None
    if record.get("evidence_status") != evidence_status or not isinstance(prediction, dict) or not isinstance(uncertainty, dict):
        raise ValueError("review_packet_evidence_status_prediction_or_uncertainty_mismatch")
    if outcome.get("matched_block_count") != record.get("matched_block_count", len(record.get("matched_blocks", []))):
        raise ValueError("matched_block_count_differs_between_preflights_and_packet")
    planned = outcome.get("planned_matched_block_count")
    observed = outcome.get("matched_block_count")
    if (type(planned) is not int or type(observed) is not int or observed < 2
            or observed != planned or outcome.get("matched_block_plan_matches") is not True):
        raise ValueError("registered_matched_block_plan_not_complete")
    outcome_prediction = outcome.get("prediction_assessment")
    if isinstance(outcome_prediction, dict):
        if ("predicted_policy" in outcome_prediction
                and prediction.get("predicted_policy") != outcome_prediction["predicted_policy"]):
            raise ValueError("review_packet_prediction_differs_from_outcome_preflight")
        for field in ("status", "observed_lowest_cost_feasible_policy"):
            if field in outcome_prediction and prediction.get(field) != outcome_prediction[field]:
                raise ValueError("review_packet_prediction_assessment_mismatch")
    outcome_uncertainty = outcome.get("uncertainty")
    if not isinstance(outcome_uncertainty, dict):
        raise ValueError("outcome_preflight_uncertainty_missing")
    for field in ("method", "resamples", "seed", "pairwise_cost_comparisons",
                  "quality_rate_comparisons_vs_incumbent"):
        if field in outcome_uncertainty and outcome_uncertainty[field] != uncertainty.get(field):
            raise ValueError("matched_uncertainty_differs_between_preflight_and_review_packet")
    registered_prediction = prediction.get("predicted_policy")
    if not isinstance(registered_prediction, str):
        raise ValueError("no_registered_prediction_to_review")

    before_basis = before.get("review_basis_sha256")
    before_cursor = before.get("review_basis_feedback_cursor")
    linked = [event for event in later_events[len(prior_events):]
              if isinstance(event, dict) and isinstance(event.get("details"), dict)
              and event["details"].get("reviewed_packet_basis_sha256") == before_basis]
    if len(linked) != 1:
        raise ValueError("no_unique_operator_decision_linked_to_reviewed_packet")
    event = linked[0]
    details = event["details"]
    accepted_review_roles = {"aetherstack:trial:decision-owner"}
    if mechanics_only:
        accepted_review_roles.add("local_synthetic")
    if (event.get("action") != "decision_record.operator_decision"
            or details.get("review_basis_feedback_cursor") != before_cursor
            or not isinstance(event.get("actor_sub"), str) or not event["actor_sub"]
            or details.get("authorization_role") not in accepted_review_roles):
        raise ValueError("operator_feedback_attribution_or_review_cursor_invalid")
    choice = details.get("choice")
    if choice == "defer":
        expected_effect = "deferred"
    elif registered_prediction is None:
        expected_effect = "no_registered_recommendation"
    elif CHOICE_POLICY.get(choice) == registered_prediction:
        expected_effect = "retained_recommendation"
    else:
        expected_effect = "changed_recommendation"
    if details.get("recommendation_effect") != expected_effect or expected_effect != "changed_recommendation":
        raise ValueError("operator_choice_did_not_change_the_registered_recommendation")
    rationale = details.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ValueError("operator_feedback_rationale_missing")

    uncertainty_projection = {
        key: uncertainty.get(key) for key in (
            "method", "resamples", "seed", "pairwise_cost_comparisons",
            "quality_rate_comparisons_vs_incumbent", "absolute_quality_rate_95_pct",
        ) if key in uncertainty
    }
    uncertainty_digest = hashlib.sha256(json.dumps(
        uncertainty_projection, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    package = {
        "schema": "aetherstack.recommendation-feedback-package/1",
        "trial_input": {"manifest_sha256": manifest_sha, "preflight_report_sha256": source_file_sha},
        "outcome": {
            "evidence_status": evidence_status,
            "mechanics_only": mechanics_only,
            "outcome_evidence_sha256": outcome_evidence_sha,
            "preflight_report_sha256": outcome_report_sha,
            "trial_input_manifest_bound": not mechanics_only and evidence.get("trial_input_manifest_sha256") == manifest_sha,
            "execution_context_sha256": context.get("execution_context_sha256") if isinstance(context, dict) else None,
            "matched_block_count": observed,
            "planned_matched_block_count": planned,
            "pinned_rate_card_reconciled": rate_card_verified,
            "runner_authenticity_verified": runner_verified,
            "executor_key_rotation_status": rotation_status,
        },
        "recommendation": {
            "predicted_policy": registered_prediction,
            "prediction_status": prediction.get("status"),
            "observed_lowest_cost_feasible_policy": prediction.get("observed_lowest_cost_feasible_policy"),
            "uncertainty": uncertainty_projection,
            "uncertainty_sha256": uncertainty_digest,
        },
        "operator_feedback": {
            "actor_sub": event["actor_sub"],
            "authorization_role_claim": details["authorization_role"],
            "occurred_at": event.get("occurred_at"),
            "choice": choice,
            "recommendation_effect": expected_effect,
            "rationale_sha256": hashlib.sha256(rationale.encode("utf-8")).hexdigest(),
            "reviewed_packet_basis_sha256": before_basis,
            "review_basis_feedback_cursor": before_cursor,
            "audit_event_id": event.get("audit_id"),
            "audit_event_sha256": event.get("event_hash"),
        },
        "review_packet_linkage": {
            "record_id": before["record_id"],
            "tenant_id": before["tenant_id"],
            "before_packet_sha256": before_check["packet_sha256"],
            "after_packet_sha256": after_check["packet_sha256"],
            "before_feedback_cursor": before_cursor,
            "after_feedback_cursor": after.get("review_basis_feedback_cursor"),
            "history_prefix_preserved": True,
            "review_basis_link_verified": True,
        },
        "preflight_report_signatures": signature_verification,
        "deployment_pin_provenance": deployment_pin_provenance,
        "evidence_limits": {
            "mechanics_only": mechanics_only,
            "causal_interpretation": False,
            "record_independence_verified": False,
            "policy_authorization_granted": False,
            "recommendation_change_is_deployment_approval": False,
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
            "evidence_origin_verified": False,
            "preflight_report_signatures_verified": signatures_provided,
            "preflight_report_signer_independence_verified": bool(
                signature_verification and signature_verification["distinct_signers_verified"]
            ),
            "preflight_trust_manifest_pin_approval_verified": bool(
                signature_verification and signature_verification["pin_approval_authenticated"]
            ),
            "pin_approval_trust_root_origin_independently_verified": False,
            "pin_approval_trust_root_pin_from_runtime_configuration": bool(signature_verification),
            "preflight_trust_root_pin_file_read_only_mount_verified": bool(
                signature_verification and pin_file_verification["mount"]["runtime_read_only"]
            ),
            "preflight_trust_root_pin_file_owner_verified": bool(signature_verification),
            "deployment_pin_provenance_verified": bool(deployment_pin_provenance and deployment_pin_provenance["signature_verified"]),
            "deployment_trust_manifest_origin_independently_verified": False,
            "operator_identity_independently_authenticated_by_package": False,
        },
    }
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    canonical = json.dumps(package, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    package["package_sha256"] = hashlib.sha256(canonical).hexdigest()
    Draft202012Validator(schema).validate(package)
    return package


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial-input-manifest", type=Path, required=True)
    parser.add_argument("--trial-input-preflight", type=Path, required=True)
    parser.add_argument("--decision-outcome-preflight", type=Path, required=True)
    parser.add_argument("--outcome-evidence", type=Path, required=True)
    parser.add_argument("--review-packet-before", type=Path, required=True)
    parser.add_argument("--review-packet-after", type=Path, required=True)
    parser.add_argument("--preflight-trust-manifest", type=Path)
    parser.add_argument("--preflight-pin-approval-receipt", type=Path)
    parser.add_argument("--preflight-pin-approval-signature", type=Path)
    parser.add_argument("--preflight-pin-approval-public-key", type=Path)
    parser.add_argument("--preflight-pin-approval-trust-manifest", type=Path)
    parser.add_argument("--preflight-trust-manifest-rollover-packet", type=Path)
    parser.add_argument("--trial-input-preflight-signature", type=Path)
    parser.add_argument("--trial-input-preflight-signer-public-key", type=Path)
    parser.add_argument("--decision-outcome-preflight-signature", type=Path)
    parser.add_argument("--decision-outcome-preflight-signer-public-key", type=Path)
    parser.add_argument("--deployment-pin-provenance-receipt", type=Path)
    parser.add_argument("--deployment-pin-provenance-signature", type=Path)
    parser.add_argument("--deployment-pin-provenance-public-key", type=Path)
    parser.add_argument("--deployment-pin-provenance-trust-manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        package = build_package(
            trial_input_manifest_path=args.trial_input_manifest,
            source_preflight_path=args.trial_input_preflight,
            outcome_preflight_path=args.decision_outcome_preflight,
            outcome_evidence_path=args.outcome_evidence,
            review_packet_before_path=args.review_packet_before,
            review_packet_after_path=args.review_packet_after,
            preflight_trust_manifest_path=args.preflight_trust_manifest,
            preflight_pin_approval_receipt_path=args.preflight_pin_approval_receipt,
            preflight_pin_approval_signature_path=args.preflight_pin_approval_signature,
            preflight_pin_approval_public_key_path=args.preflight_pin_approval_public_key,
            preflight_pin_approval_trust_manifest_path=args.preflight_pin_approval_trust_manifest,
            preflight_trust_manifest_rollover_packet_path=args.preflight_trust_manifest_rollover_packet,
            source_preflight_signature_path=args.trial_input_preflight_signature,
            source_preflight_signer_public_key_path=args.trial_input_preflight_signer_public_key,
            outcome_preflight_signature_path=args.decision_outcome_preflight_signature,
            outcome_preflight_signer_public_key_path=args.decision_outcome_preflight_signer_public_key,
            deployment_pin_provenance_receipt_path=args.deployment_pin_provenance_receipt,
            deployment_pin_provenance_signature_path=args.deployment_pin_provenance_signature,
            deployment_pin_provenance_public_key_path=args.deployment_pin_provenance_public_key,
            deployment_pin_provenance_trust_manifest_path=args.deployment_pin_provenance_trust_manifest,
        )
        from scripts.safe_artifact import atomic_create_artifact
        atomic_create_artifact(args.output,
                               (json.dumps(package, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError, ValidationError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps({"status": "review_package_created", "package_sha256": package["package_sha256"],
                      "recommendation_change_is_deployment_approval": False,
                      "policy_authorization_granted": False, "data_rights_verified": False,
                      "held_out_execution_authorized": False, "production_access_granted": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
