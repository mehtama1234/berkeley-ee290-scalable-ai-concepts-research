"""Verify signed checkpoint and retention coverage for the acknowledgment index."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from scripts.decision_review_registry_checkpoint import load_checkpoint, verify_checkpoint
from scripts.deployment_identity_acknowledgement_registry import reconcile_acknowledgement
from scripts.verify_external_governance_receipt import verify_receipt


def verify_acknowledgement_checkpoint(*, registry_path: Path, checkpoint_path: Path,
                                      checkpoint_signature_path: Path, checkpoint_public_key_path: Path,
                                      trust_manifest_path: Path, trust_manifest_sha256: str,
                                      environment_id: str, acknowledgement_receipt_sha256: str,
                                      previous_checkpoint_path: Path | None = None,
                                      previous_checkpoint_signature_path: Path | None = None,
                                      previous_checkpoint_public_key_path: Path | None = None,
                                      previous_trust_manifest_path: Path | None = None,
                                      previous_trust_manifest_sha256: str | None = None,
                                      retention_receipt_path: Path | None = None,
                                      retention_signature_path: Path | None = None,
                                      retention_public_key_path: Path | None = None,
                                      retention_trust_manifest_path: Path | None = None,
                                      retention_trust_manifest_sha256: str | None = None,
                                      previous_retention_receipt_path: Path | None = None,
                                      previous_retention_signature_path: Path | None = None,
                                      previous_retention_public_key_path: Path | None = None,
                                      previous_retention_trust_manifest_path: Path | None = None,
                                      previous_retention_trust_manifest_sha256: str | None = None) -> dict:
    retention_inputs = (retention_receipt_path, retention_signature_path,
                        retention_public_key_path, retention_trust_manifest_path)
    if any(value is not None for value in retention_inputs) and not all(value is not None for value in retention_inputs):
        raise ValueError("checkpoint_retention_proof_inputs_must_be_supplied_together")
    previous_inputs = (previous_checkpoint_path, previous_checkpoint_signature_path,
                       previous_checkpoint_public_key_path, previous_trust_manifest_path)
    if any(value is not None for value in previous_inputs) and not all(value is not None for value in previous_inputs):
        raise ValueError("checkpoint_predecessor_inputs_must_be_supplied_together")
    if previous_trust_manifest_sha256 is not None and not all(previous_inputs):
        raise ValueError("checkpoint_predecessor_pin_requires_predecessor_inputs")
    previous_retention_inputs = (previous_retention_receipt_path, previous_retention_signature_path,
                                 previous_retention_public_key_path, previous_retention_trust_manifest_path)
    if any(value is not None for value in previous_retention_inputs) and not all(previous_retention_inputs):
        raise ValueError("checkpoint_predecessor_retention_inputs_must_be_supplied_together")
    if previous_retention_trust_manifest_sha256 is not None and not all(previous_retention_inputs):
        raise ValueError("checkpoint_predecessor_retention_pin_requires_receipt_inputs")
    if all(previous_retention_inputs) and not all(previous_inputs):
        raise ValueError("checkpoint_predecessor_retention_requires_predecessor_checkpoint")
    if retention_trust_manifest_sha256 is not None and not all(retention_inputs):
        raise ValueError("checkpoint_retention_pin_requires_receipt_inputs")
    checkpoint_result = verify_checkpoint(
        checkpoint_path, checkpoint_signature_path, checkpoint_public_key_path,
        registry_path, trust_manifest_path, trust_manifest_sha256,
    )
    checkpoint = load_checkpoint(checkpoint_path)
    succession_status = "not_provided"
    previous_checkpoint_sha256 = None
    previous_checkpoint_sequence = None
    if all(previous_inputs):
        predecessor_pin = previous_trust_manifest_sha256 or trust_manifest_sha256
        previous_result = verify_checkpoint(
            previous_checkpoint_path, previous_checkpoint_signature_path,
            previous_checkpoint_public_key_path, registry_path,
            previous_trust_manifest_path, predecessor_pin,
        )
        predecessor = load_checkpoint(previous_checkpoint_path)
        if checkpoint["sequence"] != predecessor["sequence"] + 1:
            raise ValueError("checkpoint_sequence_does_not_follow_predecessor")
        if checkpoint["previous_checkpoint_sha256"] != predecessor["checkpoint_sha256"]:
            raise ValueError("checkpoint_hash_link_does_not_match_predecessor")
        if checkpoint["entry_count"] < previous_result["entry_count"]:
            raise ValueError("checkpoint_registry_prefix_shrank_from_predecessor")
        current_time = datetime.fromisoformat(checkpoint["created_at"].replace("Z", "+00:00"))
        previous_time = datetime.fromisoformat(predecessor["created_at"].replace("Z", "+00:00"))
        if current_time < previous_time:
            raise ValueError("checkpoint_timestamp_precedes_predecessor")
        succession_status = "verified_successor"
        previous_checkpoint_sha256 = predecessor["checkpoint_sha256"]
        previous_checkpoint_sequence = predecessor["sequence"]
    registry_state = reconcile_acknowledgement(
        registry_path, environment_id=environment_id,
        receipt_sha256=acknowledgement_receipt_sha256,
    )
    selected_sequence = registry_state["selected_sequence"]
    if selected_sequence is None or selected_sequence > checkpoint_result["entry_count"]:
        raise ValueError("acknowledgement_not_covered_by_signed_checkpoint_prefix")
    retention = None
    previous_retention = None
    current_retention_pin = retention_trust_manifest_sha256 or trust_manifest_sha256
    if all(retention_inputs):
        retention = verify_receipt(
            retention_receipt_path, retention_signature_path, retention_public_key_path,
            retention_trust_manifest_path, current_retention_pin,
            checkpoint_path=checkpoint_path,
            checkpoint_signature_path=checkpoint_signature_path,
            checkpoint_public_key_path=checkpoint_public_key_path,
            registry_path=registry_path,
            checkpoint_trust_manifest_path=trust_manifest_path,
            checkpoint_trust_manifest_sha256=trust_manifest_sha256,
        )
        if retention.get("receipt_type") != "checkpoint_retention":
            raise ValueError("retention_proof_is_not_a_checkpoint_retention_receipt")
    previous_retention_pin = previous_retention_trust_manifest_sha256 or previous_trust_manifest_sha256 or trust_manifest_sha256
    if all(previous_retention_inputs):
        previous_retention = verify_receipt(
            previous_retention_receipt_path, previous_retention_signature_path,
            previous_retention_public_key_path, previous_retention_trust_manifest_path,
            previous_retention_pin,
            checkpoint_path=previous_checkpoint_path,
            checkpoint_signature_path=previous_checkpoint_signature_path,
            checkpoint_public_key_path=previous_checkpoint_public_key_path,
            registry_path=registry_path,
            checkpoint_trust_manifest_path=previous_trust_manifest_path,
            checkpoint_trust_manifest_sha256=previous_trust_manifest_sha256 or trust_manifest_sha256,
        )
        if previous_retention.get("receipt_type") != "checkpoint_retention":
            raise ValueError("predecessor_retention_proof_is_not_a_checkpoint_retention_receipt")
    if previous_retention and not retention:
        retention_renewal_status = "renewal_needed"
    elif retention and previous_retention:
        current_until = datetime.fromisoformat(retention["retention_until"].replace("Z", "+00:00"))
        prior_until = datetime.fromisoformat(previous_retention["retention_until"].replace("Z", "+00:00"))
        retention_renewal_status = "renewal_window_regressed" if current_until < prior_until else (
            "renewed_current" if retention["retention_window_current"] else "renewed_expired")
    elif retention:
        retention_renewal_status = "current_checkpoint_only"
    else:
        retention_renewal_status = "not_provided"
    return {
        "checkpoint_status": "verified_prefix_with_later_entries" if checkpoint_result["registry_has_later_entries"] else "verified_current_prefix",
        "checkpoint_succession_status": succession_status,
        "previous_checkpoint_sha256": previous_checkpoint_sha256,
        "previous_checkpoint_sequence": previous_checkpoint_sequence,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"],
        "checkpoint_entry_count": checkpoint_result["entry_count"],
        "checkpoint_registry_has_later_entries": checkpoint_result["registry_has_later_entries"],
        "acknowledgement_checkpoint_covered": True,
        "retention_status": ("not_provided" if retention is None else
                             "verified_current" if retention["retention_window_current"] else "verified_expired"),
        "retention_renewal_status": retention_renewal_status,
        "retention_receipt_sha256": retention["receipt_sha256"] if retention else None,
        "retention_until": retention["retention_until"] if retention else None,
        "previous_retention_receipt_sha256": previous_retention["receipt_sha256"] if previous_retention else None,
        "previous_retention_until": previous_retention["retention_until"] if previous_retention else None,
        "external_storage_independently_observed": False,
        "checkpoint_trust_manifest_origin_independently_verified": False,
    }
