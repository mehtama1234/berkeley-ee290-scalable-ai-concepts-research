import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from scripts.summarize_operator_trial_status import summarize


def _write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_external_audit_status_rejects_partial_configuration(tmp_path):
    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": True,
        "verified_source_count": 15,
        "required_source_count": 14,
        "issues": [],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    })
    with pytest.raises(ValueError, match="external_audit_evidence_package_inputs_must_be_complete"):
        summarize(source, external_audit_evidence_package_root_path=tmp_path)


def test_verified_pins_and_measured_outcome_still_show_closed_governance_gates(tmp_path):
    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": True,
        "verified_source_count": 15,
        "required_source_count": 14,
        "issues": [],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    })
    outcome = _write(tmp_path / "outcome.json", {
        "schema": "aetherstack.decision-outcome-preflight/1",
        "status": "preflight_complete", "preflight_only": True, "record_written": False,
        "evidence_status": "measured", "prediction_check_eligible": True,
        "all_registered_gates_clear": True,
        "data_rights_verified": False, "held_out_execution_authorized": False,
    })

    report = summarize(source, outcome)

    assert report["source_integrity"]["status"] == "verified"
    assert report["decision_outcome"]["prediction_check_eligible"] is True
    assert report["decision_outcome"]["registered_gates_clear"] is True
    assert {key: value for key, value in report["governance_gates"].items()
            if key != "source_evidence_rights_pin_checkpoint"} == {
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
        "production_gate_status": "not_evaluated_by_trial_preflight",
        "deployment_identity_configuration_acknowledgement": {
            "status": "not_provided", "receipt_sha256": None,
            "runtime_identity_acceptance_receipt_sha256": None,
            "runtime_identity_acceptance_registry_status": "not_configured",
            "runtime_identity_acceptance_registry_sha256": None,
            "runtime_identity_acceptance_registry_sequence": None,
            "runtime_identity_acceptance_registry_head_receipt_sha256": None,
            "runtime_identity_acceptance_matches_current_head": False,
            "runtime_identity_acceptance_checkpoint_status": "not_configured",
            "runtime_identity_acceptance_checkpoint_sha256": None,
            "runtime_identity_acceptance_checkpoint_sequence": None,
            "runtime_identity_acceptance_checkpoint_succession_status": "not_provided",
            "runtime_identity_acceptance_runtime_pin_status": "not_configured",
            "runtime_identity_acceptance_runtime_pin_sha256": None,
            "runtime_identity_acceptance_runtime_pin_expires_at": None,
            "runtime_identity_acceptance_registry_read_only_runtime_verified": False,
            "runtime_identity_acceptance_recovery_status": "not_provided",
            "runtime_identity_acceptance_recovery_receipt_sha256": None,
            "runtime_identity_acceptance_recovery_reviewer_id": None,
            "runtime_identity_acceptance_recovery_reason": None,
            "runtime_identity_acceptance_recovery_registry_status": "not_configured",
            "runtime_identity_acceptance_recovery_registry_pin_status": "not_configured",
            "runtime_identity_acceptance_recovery_registry_pin_sha256": None,
            "runtime_identity_acceptance_recovery_registry_pin_expires_at": None,
            "runtime_identity_acceptance_recovery_registry_read_only_runtime_verified": False,
            "runtime_identity_acceptance_recovery_checkpoint_read_only_runtime_verified": False,
            "runtime_identity_acceptance_recovery_checkpoint_signature_read_only_runtime_verified": False,
            "runtime_identity_acceptance_recovery_registry_pin_origin_independently_authenticated": False,
            "runtime_identity_acceptance_recovery_provenance_status": "not_provided",
            "runtime_identity_acceptance_recovery_provenance_receipt_sha256": None,
            "runtime_identity_acceptance_recovery_provenance_reviewer_id": None,
            "runtime_identity_acceptance_recovery_provenance_expires_at": None,
            "runtime_identity_acceptance_recovery_provenance_configuration_authority_owner": None,
            "runtime_identity_acceptance_recovery_provenance_deployment_binding_verified": False,
            "runtime_identity_acceptance_recovery_provenance_configuration_signature_verified": False,
            "runtime_identity_acceptance_recovery_provenance_origin_independently_authenticated": False,
            "runtime_identity_acceptance_recovery_provenance_registry_status": "not_configured",
            "runtime_identity_acceptance_recovery_provenance_registry_sha256": None,
            "runtime_identity_acceptance_recovery_provenance_registry_head_sequence": None,
            "runtime_identity_acceptance_recovery_provenance_registry_head_receipt_sha256": None,
            "runtime_identity_acceptance_recovery_provenance_registry_head_decision": None,
            "runtime_identity_acceptance_recovery_provenance_registry_head_current": False,
            "runtime_identity_acceptance_recovery_provenance_checkpoint_sha256": None,
            "runtime_identity_acceptance_recovery_provenance_checkpoint_sequence": None,
            "runtime_identity_acceptance_recovery_provenance_runtime_pin_status": "not_provided",
            "runtime_identity_acceptance_recovery_provenance_runtime_pin_sha256": None,
            "runtime_identity_acceptance_recovery_provenance_runtime_pin_expires_at": None,
            "runtime_identity_acceptance_recovery_provenance_runtime_pin_read_only_verified": False,
            "runtime_identity_acceptance_recovery_provenance_runtime_pin_origin_independently_authenticated": False,
            "platform_owner_evidence_packet_sha256": None,
            "platform_owner_evidence_acceptance_status": "not_provided",
            "platform_owner_evidence_acceptance_decision": None,
            "platform_owner_evidence_acceptance_receipt_sha256": None,
            "platform_owner_evidence_acceptance_reviewer_id": None,
            "platform_owner_evidence_acceptance_expires_at": None,
            "platform_owner_evidence_acceptance_sequence": None,
            "platform_owner_evidence_acceptance_registry_sha256": None,
            "platform_owner_evidence_acceptance_registry_checkpoint_status": "not_provided",
            "platform_owner_evidence_acceptance_registry_hash_chain_verified": False,
            "platform_owner_evidence_acceptance_trust_manifest_sha256": None,
            "platform_owner_evidence_acceptance_signer_key_id": None,
            "platform_owner_evidence_acceptance_signature_verified": False,
            "platform_owner_evidence_acceptance_checkpoint_sha256": None,
            "platform_owner_evidence_acceptance_checkpoint_sequence": None,
            "platform_owner_evidence_acceptance_checkpoint_signer_key_id": None,
            "platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256": None,
            "platform_owner_evidence_acceptance_runtime_pin_status": "not_provided",
            "platform_owner_evidence_acceptance_runtime_pin_sha256": None,
            "platform_owner_evidence_acceptance_runtime_pin_expires_at": None,
            "platform_owner_evidence_acceptance_runtime_pin_read_only_verified": False,
            "platform_owner_evidence_acceptance_runtime_pin_origin_independently_authenticated": False,
            "platform_owner_evidence_acceptance_checkpoint_sha256": None,
            "platform_owner_evidence_acceptance_checkpoint_sequence": None,
            "platform_owner_evidence_acceptance_checkpoint_signer_key_id": None,
            "platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256": None,
            "platform_owner_evidence_acceptance_runtime_pin_status": "not_provided",
            "platform_owner_evidence_acceptance_runtime_pin_sha256": None,
            "platform_owner_evidence_acceptance_runtime_pin_expires_at": None,
            "platform_owner_evidence_acceptance_runtime_pin_read_only_verified": False,
            "platform_owner_evidence_acceptance_runtime_pin_origin_independently_authenticated": False,
            "platform_owner_evidence_acceptance_current_head": False,
            "platform_owner_evidence_acceptance_origin_independently_authenticated": False,
            "platform_owner_acceptance_deployment_provenance_status": "not_provided",
            "platform_owner_acceptance_deployment_provenance_sha256": None,
            "platform_owner_acceptance_deployment_provenance_trust_manifest_sha256": None,
            "platform_owner_acceptance_deployment_provenance_registry_sha256": None,
            "platform_owner_acceptance_deployment_provenance_registry_sequence": None,
            "platform_owner_acceptance_deployment_provenance_decision": None,
            "platform_owner_acceptance_deployment_provenance_current_head": False,
            "platform_owner_acceptance_deployment_provenance_registry_read_only_verified": False,
            "platform_owner_acceptance_deployment_provenance_registry_mountpoint": None,
            "platform_owner_acceptance_deployment_provenance_checkpoint_sha256": None,
            "platform_owner_acceptance_deployment_provenance_checkpoint_sequence": None,
            "platform_owner_acceptance_deployment_provenance_checkpoint_signer_key_id": None,
            "platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256": None,
            "platform_owner_acceptance_deployment_origin_pin_sha256": None,
            "platform_owner_acceptance_deployment_origin_pin_expires_at": None,
            "platform_owner_acceptance_deployment_origin_read_only_verified": False,
            "platform_owner_acceptance_deployment_origin_independently_authenticated": False,
            "runtime_identity_acceptance_recovery_registry_sha256": None,
            "runtime_identity_acceptance_recovery_head_sequence": None,
            "runtime_identity_acceptance_recovery_head_reviewer_id": None,
            "runtime_identity_acceptance_recovery_head_expires_at": None,
            "runtime_identity_acceptance_recovery_head_status": "not_reviewed",
            "runtime_identity_acceptance_recovery_head_receipt_sha256": None,
            "runtime_identity_acceptance_recovery_head_decision": None,
            "runtime_identity_acceptance_recovery_checkpoint_sha256": None,
            "runtime_identity_acceptance_recovery_checkpoint_sequence": None,
            "runtime_identity_acceptance_recovery_checkpoint_succession_status": "not_provided",
            "reviewer_id": None,
            "reviewed_at": None, "expires_at": None, "acknowledgement_current": False,
            "independent_origin_review_completed": False,
            "registry_status": "not_configured", "registry_sha256": None,
            "registry_entry_count": 0, "latest_sequence": None,
            "latest_receipt_sha256": None, "registry_checkpoint_verified": False,
                "checkpoint_status": "not_provided", "checkpoint_sha256": None,
                "checkpoint_succession_status": "not_provided",
                "previous_checkpoint_sha256": None, "previous_checkpoint_sequence": None,
                "checkpoint_sequence": None, "checkpoint_entry_count": 0,
                "checkpoint_registry_has_later_entries": False,
                "acknowledgement_checkpoint_covered": False,
                "retention_status": "not_provided", "retention_receipt_sha256": None,
                "retention_renewal_status": "not_provided",
                "retention_until": None, "external_storage_independently_observed": False,
                "previous_retention_receipt_sha256": None, "previous_retention_until": None,
                "latest_checkpoint_anchor_status": "not_provided",
                "latest_checkpoint_anchor_receipt_sha256": None,
                "latest_checkpoint_anchor_sequence": None,
                "latest_checkpoint_anchor_succession_status": "not_provided",
                "previous_latest_checkpoint_anchor_receipt_sha256": None,
                "previous_latest_checkpoint_anchor_sequence": None,
                "latest_checkpoint_anchor_valid_until": None,
                "latest_checkpoint_anchor_window_seconds": None,
                "latest_checkpoint_claim_authenticated": False,
                "latest_checkpoint_anchor_origin_independently_verified": False,
                "latest_checkpoint_anchor_pin_status": "not_provided",
                "latest_checkpoint_anchor_pin_file_sha256": None,
                "latest_checkpoint_anchor_pin_expires_at": None,
                "latest_checkpoint_anchor_pin_origin_independently_verified": False,
                "latest_checkpoint_pin_provenance_status": "not_provided",
                "latest_checkpoint_pin_provenance_sha256": None,
                "latest_checkpoint_pin_provenance_reviewer_id": None,
                "latest_checkpoint_pin_provenance_expires_at": None,
                "latest_checkpoint_pin_provenance_registry_sha256": None,
                "latest_checkpoint_pin_provenance_registry_sequence": None,
                "latest_checkpoint_pin_provenance_head_pin_sha256": None,
                "latest_checkpoint_pin_provenance_head_pin_expires_at": None,
                "latest_checkpoint_pin_provenance_registry_path": None,
                "latest_checkpoint_pin_provenance_registry_mountpoint": None,
                "latest_checkpoint_pin_provenance_head_pin_mountpoint": None,
                "latest_checkpoint_pin_provenance_registry_read_only_runtime_verified": False,
                "latest_checkpoint_pin_provenance_source_configuration_verified": False,
                "latest_checkpoint_pin_provenance_configuration_authority_owner": None,
                "latest_checkpoint_pin_provenance_configuration_authority_key_id": None,
                "latest_checkpoint_pin_provenance_configuration_trust_manifest_sha256": None,
                "latest_checkpoint_pin_provenance_configuration_policy_rotation_count": None,
                "latest_checkpoint_pin_provenance_configuration_authority_origin_independently_verified": False,
                "latest_checkpoint_pin_provenance_head_pin_origin_independently_verified": False,
                "latest_checkpoint_pin_provenance_origin_independently_verified": False,
                "checkpoint_trust_manifest_origin_independently_verified": False,
        },
        "controller_fetch_identity_acceptance": {
            "status": "not_provided", "controller_fetch_identity_accepted": False,
            "receipt_sha256": None, "reviewer_id": None, "service_subject": None,
            "tenant_namespace": None, "roles": ["aetherstack:read"],
            "max_token_lifetime_seconds": None, "revocation_runbook_version": None,
            "revocation_runbook_sha256": None, "signature_verified": False,
            "trust_manifest_verified": False, "authorization_changed": False,
            "production_access_granted": False, "deployment_triggered": False,
        },
        "external_audit_evidence_package": {
            "status": "not_provided", "inventory_sha256": None,
            "inventory_integrity_verified": False, "required_artifacts_present": False,
            "provider_intake_preflight_passed": False,
            "provider_intake_bindings_match_retention_evidence": False,
            "controller_ledger_integrity_verified": False,
            "checkpoint_matches_current_ledger": False,
            "retention_attestation_verified": False, "retention_window_current": False,
            "provider_receipt_signature_verified": False,
            "custodian_key_owner_independently_pinned": False,
            "pin_origin_independently_verified": False,
            "provider_identity_independently_verified": False,
            "provider_retention_independently_verified": False,
            "external_anchor_independently_observed": False,
            "external_retention_verified": False,
            "pin_origin_review_status": "not_provided",
            "pin_origin_review_sha256": None,
            "pin_origin_review_reviewer_id": None,
            "pin_origin_review_trust_manifest_sha256": None,
            "pin_origin_reviewed_pin_count": 0,
            "pin_origin_reviewer_receipt_verified": False,
            "pin_origin_review_registry_sha256": None,
            "pin_origin_review_registry_entry_count": 0,
            "pin_origin_review_registry_head_sequence": None,
            "pin_origin_reviewer_key_rotation_count": 0,
            "pin_origin_reviewer_policy_rotation_count": 0,
            "pin_origin_policy_rotation_authorization_sha256": None,
            "pin_origin_policy_rotation_authorizer_id": None,
            "pin_origin_policy_rotation_authorizer_key_id": None,
            "pin_origin_policy_rotation_bundle_sha256": None,
            "pin_origin_policy_rotation_bundle_reference": None,
            "pin_origin_registry_checkpoint_status": "not_provided",
            "pin_origin_registry_checkpoint_sha256": None,
            "pin_origin_registry_checkpoint_owner_id": None,
            "pin_origin_registry_checkpoint_signer_key_id": None,
            "pin_origin_registry_checkpoint_trust_manifest_sha256": None,
            "pin_origin_registry_checkpoint_registry_sha256": None,
            "pin_origin_registry_checkpoint_entry_count": None,
            "pin_origin_inspection_manifest_sha256": None,
            "pin_origin_inspection_capture_sha256": None,
            "pin_origin_inspection_retrieved_by": None,
            "pin_origin_inspection_source_count": 0,
            "pin_origin_inspection_all_pin_digests_match": False,
        },
    }
    assert report["governance_gates"]["source_evidence_rights_pin_checkpoint"] == {
        "status": "not_provided", "tenant_id": None, "tenant_pin_status": "not_provided",
        "tenant_pin_checkpoint_status": "not_provided", "tenant_pin_sequence": None,
        "tenant_pin_manifest_sha256": None, "checkpointed_audit_event_count": None,
        "current_audit_event_count": None, "checkpoint_covers_current_tenant_pin": False,
        "checkpoint_key_custody_independently_verified": False,
        "current_signer_validity_checked": False, "external_rollback_protection": "not_provided",
        "latest_head_status": "not_provided", "latest_head_receipt_sha256": None,
        "latest_head_custodian_id": None, "latest_head_signature_verified": False,
        "latest_head_trust_manifest_verified": False, "expected_head_digest_matched": False,
        "latest_head_digest_source_independently_authenticated": False,
        "custodian_key_custody_independently_verified": False,
        "latest_head_runtime_pin_status": "not_provided",
        "latest_head_runtime_pin_file_sha256": None, "latest_head_runtime_pin_expires_at": None,
        "latest_head_runtime_pin_mountpoint": None, "latest_head_runtime_pin_read_only_verified": False,
        "latest_head_runtime_pin_origin_independently_authenticated": False,
        "runtime_pin_approval_status": "not_provided", "runtime_pin_approval_receipt_sha256": None,
        "runtime_pin_approval_approver_id": None, "runtime_pin_approval_reference": None,
        "runtime_pin_approval_expires_at": None, "runtime_pin_approval_signature_verified": False,
        "runtime_pin_approval_trust_manifest_verified": False,
        "runtime_pin_approval_expected_digest_matched": False,
        "runtime_pin_approval_origin_independently_authenticated": False,
        "runtime_pin_approval_key_custody_independently_verified": False,
        "runtime_pin_approval_digest_pin_status": "not_provided",
        "runtime_pin_approval_digest_pin_file_sha256": None,
        "runtime_pin_approval_digest_pin_expires_at": None,
        "runtime_pin_approval_digest_pin_mountpoint": None,
        "runtime_pin_approval_digest_pin_read_only_verified": False,
        "runtime_pin_approval_digest_pin_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_registry_status": "not_provided",
        "runtime_pin_approval_digest_registry_sha256": None,
        "runtime_pin_approval_digest_registry_entry_count": 0,
        "runtime_pin_approval_digest_registry_tenant_sequence": None,
        "runtime_pin_approval_digest_registry_head_receipt_sha256": None,
        "runtime_pin_approval_digest_registry_matches_current_pin": False,
        "runtime_pin_approval_digest_registry_mountpoint": None,
        "runtime_pin_approval_digest_registry_read_only_verified": False,
        "runtime_pin_approval_digest_registry_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_checkpoint_status": "not_provided",
        "runtime_pin_approval_digest_checkpoint_sha256": None,
        "runtime_pin_approval_digest_checkpoint_sequence": None,
        "runtime_pin_approval_digest_checkpoint_owner_id": None,
        "runtime_pin_approval_digest_checkpoint_signer_key_id": None,
        "runtime_pin_approval_digest_checkpoint_trust_manifest_sha256": None,
        "runtime_pin_approval_digest_checkpoint_succession_status": "not_provided",
        "runtime_pin_approval_digest_checkpoint_signature_verified": False,
        "runtime_pin_approval_digest_checkpoint_trust_manifest_verified": False,
        "runtime_pin_approval_digest_checkpoint_read_only_verified": False,
        "runtime_pin_approval_digest_checkpoint_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_checkpoint_key_custody_independently_verified": False,
        "runtime_pin_approval_digest_checkpoint_pin_status": "not_provided",
        "runtime_pin_approval_digest_checkpoint_pin_file_sha256": None,
        "runtime_pin_approval_digest_checkpoint_pin_expires_at": None,
        "runtime_pin_approval_digest_checkpoint_pin_mountpoint": None,
        "runtime_pin_approval_digest_checkpoint_pin_read_only_verified": False,
        "runtime_pin_approval_digest_checkpoint_pin_matches_current_checkpoint": False,
        "runtime_pin_approval_digest_checkpoint_pin_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_checkpoint_witness_status": "not_provided",
        "runtime_pin_approval_digest_checkpoint_witness_receipt_sha256": None,
        "runtime_pin_approval_digest_checkpoint_witness_id": None,
        "runtime_pin_approval_digest_checkpoint_witness_reference": None,
        "runtime_pin_approval_digest_checkpoint_witness_key_id": None,
        "runtime_pin_approval_digest_checkpoint_witness_trust_manifest_sha256": None,
        "runtime_pin_approval_digest_checkpoint_witness_signature_verified": False,
        "runtime_pin_approval_digest_checkpoint_witness_trust_manifest_verified": False,
        "runtime_pin_approval_digest_checkpoint_witness_distinct_signer_key_verified": False,
        "runtime_pin_approval_digest_checkpoint_witness_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_checkpoint_witness_key_custody_independently_verified": False,
        "runtime_pin_approval_digest_checkpoint_witness_custody_status": "not_provided",
        "runtime_pin_approval_digest_checkpoint_witness_custody_receipt_sha256": None,
        "runtime_pin_approval_digest_checkpoint_witness_custody_attestor_id": None,
        "runtime_pin_approval_digest_checkpoint_witness_custody_key_owner_id": None,
        "runtime_pin_approval_digest_checkpoint_witness_custody_scope": None,
        "runtime_pin_approval_digest_checkpoint_witness_custody_provenance_method": None,
        "runtime_pin_approval_digest_checkpoint_witness_custody_valid_until": None,
        "runtime_pin_approval_digest_checkpoint_witness_custody_trust_manifest_sha256": None,
        "runtime_pin_approval_digest_checkpoint_witness_custody_claim_authenticated": False,
        "runtime_pin_approval_digest_checkpoint_witness_physical_custody_independently_observed": False,
        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_status": "not_provided",
        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_receipt_sha256": None,
        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_subject_id": None,
        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_matches": False,
        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_status": "not_provided",
        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_receipt_sha256": None,
        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_subject_id": None,
        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_matches": False,
        "runtime_pin_approval_digest_identity_revocation_registry_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_registry_receipt_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_registry_sequence": None,
        "runtime_pin_approval_digest_identity_revocation_registry_valid_until": None,
        "runtime_pin_approval_digest_identity_revocation_registry_fresh": False,
        "runtime_pin_approval_digest_identity_revocation_registry_latest_head_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_read_only_verified": False,
        "runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_matches_registry": False,
        "runtime_pin_approval_digest_identity_revocation_registry_pin_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_identity_revocation_registry_rollback_protection_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_head_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_head_receipt_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_head_attestor_id": None,
        "runtime_pin_approval_digest_identity_revocation_head_attestor_key_id": None,
        "runtime_pin_approval_digest_identity_revocation_head_succession_verified": False,
        "runtime_pin_approval_digest_identity_revocation_head_matches_registry": False,
        "runtime_pin_approval_digest_identity_revocation_head_latest_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_head_runtime_pin_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_head_runtime_pin_read_only_verified": False,
        "runtime_pin_approval_digest_identity_revocation_head_runtime_pin_matches_head": False,
        "runtime_pin_approval_digest_identity_revocation_head_pin_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_identity_revocation_head_rollback_protection_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_entry_count": 0,
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_head_entry_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_matches_head": False,
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_read_only_verified": False,
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_rollback_protection_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_checkpoint_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_sequence": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_signature_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_matches_journal": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_signer_policy_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_latest_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_origin_independently_authenticated": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_rollback_protection_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_expires_at": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_read_only_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_matches_checkpoint": False,
        "runtime_pin_approval_digest_identity_revocation_floor_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_floor_receipt_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_floor_sequence": None,
        "runtime_pin_approval_digest_identity_revocation_floor_signature_verified": False,
        "runtime_pin_approval_digest_identity_revocation_floor_matches_checkpoint": False,
        "runtime_pin_approval_digest_identity_revocation_floor_signer_policy_verified": False,
        "runtime_pin_approval_digest_identity_revocation_floor_predecessor_signature_verified": False,
        "runtime_pin_approval_digest_identity_revocation_floor_external_monotonic_behavior_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_provider_review_receipt_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_provider_review_reviewer_id": None,
        "runtime_pin_approval_digest_identity_revocation_provider_review_matches_floor_receipt": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_provider_identity_claim_reviewed": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_persistence_claim_reviewed": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_anti_rollback_claim_reviewed": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_fail_closed_outage_claim_reviewed": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_recovery_drill_claim_reviewed": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_actual_provider_controls_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_receipt_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_matches": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_source_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_matches": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_count": 0,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_digests_match": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_semantics_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_source_receipts_verified": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_source_authenticity_independently_verified": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_data_rights_cryptographically_verified": False,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_decisions_verified_count": 0,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_permitted_decisions_count": 0,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_denied_decisions_count": 0,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_source_capture_attestations_verified_count": 0,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_retriever_identity_bindings_verified_count": 0,
        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_retriever_identity_policy_independently_verified": False,
    }
    assert report["workflow_state"] == "source_pins_verified_authorization_pending"
    assert report["execution_control"] == {
        "workflow_state_is_advisory": True,
        "next_actions_executed_automatically": False,
        "held_out_execution_triggered": False,
        "deployment_triggered": False,
    }
    assert report["identity_acknowledgement_semantics"] == {
        "status_reports_freshness_and_binding_only": True,
        "grants_production_access": False,
        "activates_policy": False,
    }
    assert report["ready_for_held_out_execution"] is False
    schema = json.loads((Path(__file__).resolve().parents[3] / "vision/schemas/operator-trial-status-report-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(report)
    promoted = json.loads(json.dumps(report))
    promoted["execution_control"]["deployment_triggered"] = True
    with pytest.raises(ValidationError):
        Draft202012Validator(schema).validate(promoted)


def test_report_surfaces_source_issues_without_echoing_paths(tmp_path):
    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": False,
        "verified_source_count": 13,
        "required_source_count": 14,
        "issues": [{"role": "private-source-path", "code": "source_hash_mismatch"}],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    })

    report = summarize(source)

    encoded = json.dumps(report)
    assert report["workflow_state"] == "source_integrity_attention"
    assert report["execution_control"]["held_out_execution_triggered"] is False
    assert report["execution_control"]["deployment_triggered"] is False
    assert report["source_integrity"]["issue_codes"] == ["source_hash_mismatch"]
    assert "private-source-path" not in encoded
    assert report["ready_for_held_out_execution"] is False


def test_operator_status_reconciles_current_and_stale_rights_pin_checkpoints(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import hashlib
    import os
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from decision_records import (
        DecisionRecordStore, SOURCE_RIGHTS_TRUST_PIN_ROLE, SourceEvidenceRightsTrustPinUpdate,
    )
    from scripts.audit_checkpoint import create_checkpoint
    from scripts.source_evidence_rights_pin_latest_head import create_head, sign_head
    from scripts.source_evidence_rights_pin_head_runtime_pin import create_pin
    from scripts.source_evidence_rights_pin_runtime_pin_approval import create_approval, sign_approval
    from scripts.source_evidence_rights_pin_runtime_approval_pin import create_pin as create_approval_digest_pin
    from scripts.source_evidence_rights_pin_runtime_approval_pin import verify_pin_file as verify_approval_digest_pin
    from scripts.source_evidence_rights_pin_approval_digest_registry import append_pin
    from scripts.source_evidence_rights_pin_approval_digest_checkpoint import (
        create_registry_checkpoint, sign_registry_checkpoint, verify_registry_checkpoint,
    )
    from scripts.source_evidence_rights_pin_approval_digest_checkpoint_pin import (
        create_pin as create_checkpoint_pin, verify_pin_file as verify_checkpoint_pin,
    )
    from scripts.source_evidence_rights_pin_approval_digest_checkpoint_witness import (
        create_witness, sign_witness,
    )
    from scripts.operator_key_revocation_head_anchor_registry import append_head as append_revocation_head_anchor
    from scripts.operator_key_revocation_head_anchor_checkpoint import create_checkpoint as create_revocation_anchor_checkpoint, sign_checkpoint as sign_revocation_anchor_checkpoint
    from scripts.operator_key_revocation_head_anchor_checkpoint_runtime_pin import create_pin as create_revocation_anchor_checkpoint_pin
    from scripts.operator_key_revocation_head_anchor_floor_receipt import create_receipt as create_revocation_floor_receipt, sign_receipt as sign_revocation_floor_receipt
    from scripts.operator_key_revocation_head_anchor_provider_review import create_review as create_floor_provider_review, sign_review as sign_floor_provider_review
    from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import create_manifest as create_provider_review_evidence_manifest
    from scripts.source_evidence_capture_attestation import create_attestation, sign_attestation
    from scripts.decision_review_registry_checkpoint import canonical_digest
    from types import SimpleNamespace

    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": True, "verified_source_count": 14, "required_source_count": 14,
        "issues": [], "data_rights_verified": False, "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    })
    database = tmp_path / "decision-records.sqlite3"
    store = DecisionRecordStore(database, tmp_path)
    manifest_path = tmp_path / "data/evidence/rights-trust-manifests/operator-pin.json"
    manifest_path.parent.mkdir(parents=True)
    now = datetime.now(timezone.utc)
    start = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    end = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    manifest_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-operator-status-rights-pin",
        "issued_at": start, "expires_at": end,
        "keys": [{
            "key_id": "d" * 64, "owner": "Synthetic rights custodian",
            "allowed_artifacts": ["source_evidence_rights_decision"],
            "valid_from": start, "valid_until": end, "revoked": False,
        }],
    }), encoding="utf-8")
    manifest_digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    update = SourceEvidenceRightsTrustPinUpdate(
        action="approve", manifest_reference=manifest_path.relative_to(tmp_path).as_posix(),
        manifest_sha256=manifest_digest, justification="Synthetic status integration test.",
    )
    store.record_source_evidence_rights_trust_manifest_pin(
        update, tenant_id="tenant-status", actor_sub="synthetic-rights-owner",
        authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
    )
    key = tmp_path / "audit-hmac.key"
    key.write_bytes(b"synthetic integration test HMAC key for audit checkpoint")
    os.chmod(key, 0o600)
    checkpoint = tmp_path / "operator-checkpoints" / "current.json"
    checkpoint.parent.mkdir()
    create_checkpoint(database, checkpoint, key)
    custodian_private = Ed25519PrivateKey.generate()
    private_path = tmp_path / "custodian-private.pem"
    private_path.write_bytes(custodian_private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    public_path = tmp_path / "custodian-public.pem"
    public_path.write_bytes(custodian_private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    key_id = hashlib.sha256(custodian_private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    custodian_manifest_path = tmp_path / "custodian-trust-manifest.json"
    custodian_manifest_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-rights-pin-custodian-policy",
        "issued_at": start, "expires_at": end,
        "keys": [{
            "key_id": key_id, "owner": "Synthetic audit custodian",
            "allowed_artifacts": ["source_evidence_rights_pin_checkpoint_head"],
            "valid_from": start, "valid_until": end, "revoked": False,
        }],
    }), encoding="utf-8")
    custodian_trust_digest = hashlib.sha256(custodian_manifest_path.read_bytes()).hexdigest()
    head = create_head(
        database, checkpoint, key, tenant_id="tenant-status", custodian_id="Synthetic audit custodian",
        trust_manifest_sha256=custodian_trust_digest, valid_for_seconds=3600,
    )
    head_path = tmp_path / "latest-head.json"
    head_path.write_text(json.dumps(head), encoding="utf-8")
    signature = sign_head(head_path, private_path)
    signature_path = tmp_path / "latest-head-signature.json"
    signature_path.write_text(json.dumps(signature), encoding="utf-8")
    expected_head_digest = head["receipt_sha256"]
    inputs = {
        "source_evidence_rights_pin_database_path": database,
        "source_evidence_rights_pin_checkpoint_path": checkpoint,
        "source_evidence_rights_pin_key_file_path": key,
        "source_evidence_rights_pin_tenant_id": "tenant-status",
    }
    head_inputs = {
        "source_evidence_rights_pin_head_receipt_path": head_path,
        "source_evidence_rights_pin_head_signature_path": signature_path,
        "source_evidence_rights_pin_head_public_key_path": public_path,
        "source_evidence_rights_pin_head_trust_manifest_path": custodian_manifest_path,
        "source_evidence_rights_pin_head_trust_manifest_sha256": custodian_trust_digest,
        "source_evidence_rights_pin_head_expected_receipt_sha256": expected_head_digest,
    }
    runtime_pin_path = tmp_path / "read-only-head-pin" / "latest-head-pin.json"
    runtime_pin_path.parent.mkdir()
    runtime_pin_value = create_pin(
        tenant_id="tenant-status", head_receipt_sha256=expected_head_digest,
        pinned_by="Synthetic governance reviewer", approval_reference="test approval fixture",
        valid_for_seconds=3600,
    )
    runtime_pin_path.write_text(json.dumps(runtime_pin_value), encoding="utf-8")
    runtime_pin_path.chmod(0o600)
    mountinfo_path = tmp_path / "mountinfo"
    mountinfo_path.write_text(f"36 25 0:32 / {tmp_path} ro,relatime - tmpfs tmpfs ro\n", encoding="utf-8")
    from scripts import source_evidence_rights_pin_head_runtime_pin as runtime_pin_module
    monkeypatch.setattr(runtime_pin_module.os, "statvfs", lambda _path: SimpleNamespace(f_flag=os.ST_RDONLY))
    runtime_inputs = {
        "source_evidence_rights_pin_head_runtime_pin_file_path": runtime_pin_path,
        "source_evidence_rights_pin_head_runtime_pin_mountinfo_path": mountinfo_path,
    }
    approval_private = Ed25519PrivateKey.generate()
    approval_private_path = tmp_path / "runtime-pin-approver-private.pem"
    approval_private_path.write_bytes(approval_private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    approval_public_path = tmp_path / "runtime-pin-approver-public.pem"
    approval_public_path.write_bytes(approval_private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    approval_key_id = hashlib.sha256(approval_private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    approval_trust_path = tmp_path / "runtime-pin-approval-trust.json"
    approval_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-rights-runtime-pin-approval-policy",
        "issued_at": start, "expires_at": end,
        "keys": [{
            "key_id": approval_key_id, "owner": "Synthetic runtime-pin approver",
            "allowed_artifacts": ["source_evidence_rights_pin_runtime_pin_approval"],
            "valid_from": start, "valid_until": end, "revoked": False,
        }],
    }), encoding="utf-8")
    approval_trust_sha = hashlib.sha256(approval_trust_path.read_bytes()).hexdigest()
    approval = create_approval(
        runtime_pin_path, approver_id="Synthetic runtime-pin approver",
        approval_reference="synthetic reviewed runtime pin", trust_manifest_sha256=approval_trust_sha,
        valid_for_seconds=1800,
    )
    approval_path = tmp_path / "runtime-pin-approval.json"
    approval_path.write_text(json.dumps(approval), encoding="utf-8")
    approval_signature = sign_approval(approval_path, approval_private_path)
    approval_signature_path = tmp_path / "runtime-pin-approval-signature.json"
    approval_signature_path.write_text(json.dumps(approval_signature), encoding="utf-8")
    approval_digest_pin_path = tmp_path / "read-only-approval-digest-pin" / "approval-digest-pin.json"
    approval_digest_pin_path.parent.mkdir()
    approval_digest_pin_path.write_text(json.dumps(create_approval_digest_pin(
        tenant_id="tenant-status", approval_receipt_sha256=approval["receipt_sha256"],
        pinned_by="Synthetic governance reviewer", approval_reference="test approval digest pin",
        valid_for_seconds=1800,
    )), encoding="utf-8")
    approval_digest_pin_path.chmod(0o600)
    approval_digest_registry_path = tmp_path / "read-only-approval-digest-registry" / "approval-digests.jsonl"
    approval_digest_registry_path.parent.mkdir()
    append_pin(approval_digest_registry_path, approval_digest_pin_path,
               tenant_id="tenant-status", mountinfo_path=mountinfo_path)
    approval_digest_registry_path.chmod(0o600)
    approval_digest_pin_report_for_test = verify_approval_digest_pin(
        approval_digest_pin_path, tenant_id="tenant-status", mountinfo_path=mountinfo_path,
    )
    registry_checkpoint_private = Ed25519PrivateKey.generate()
    registry_checkpoint_private_path = tmp_path / "registry-checkpoint-private.pem"
    registry_checkpoint_private_path.write_bytes(registry_checkpoint_private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    registry_checkpoint_public_path = tmp_path / "registry-checkpoint-public.pem"
    registry_checkpoint_public_path.write_bytes(registry_checkpoint_private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    registry_checkpoint_key_id = hashlib.sha256(registry_checkpoint_private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    registry_checkpoint_trust_path = tmp_path / "registry-checkpoint-trust.json"
    registry_checkpoint_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-approval-digest-registry-checkpoint-policy",
        "issued_at": start, "expires_at": end,
        "keys": [{
            "key_id": registry_checkpoint_key_id, "owner": "Synthetic registry custodian",
            "allowed_artifacts": ["decision_review_registry_checkpoint"],
            "valid_from": start, "valid_until": end, "revoked": False,
        }],
    }), encoding="utf-8")
    registry_checkpoint_trust_sha = hashlib.sha256(registry_checkpoint_trust_path.read_bytes()).hexdigest()
    registry_checkpoint = create_registry_checkpoint(
        approval_digest_registry_path, "Synthetic registry custodian",
        trust_manifest_path=registry_checkpoint_trust_path,
        trust_manifest_sha256=registry_checkpoint_trust_sha,
    )
    registry_checkpoint_path = tmp_path / "approval-digest-registry-checkpoint.json"
    registry_checkpoint_path.write_text(json.dumps(registry_checkpoint), encoding="utf-8")
    registry_checkpoint_signature = sign_registry_checkpoint(registry_checkpoint_path, registry_checkpoint_private_path)
    registry_checkpoint_signature_path = tmp_path / "approval-digest-registry-checkpoint-signature.json"
    registry_checkpoint_signature_path.write_text(json.dumps(registry_checkpoint_signature), encoding="utf-8")
    registry_checkpoint_report = verify_registry_checkpoint(
        registry_path=approval_digest_registry_path,
        checkpoint_path=registry_checkpoint_path,
        signature_path=registry_checkpoint_signature_path,
        public_key_path=registry_checkpoint_public_path,
        trust_manifest_path=registry_checkpoint_trust_path,
        trust_manifest_sha256=registry_checkpoint_trust_sha,
        tenant_id="tenant-status", mountinfo_path=mountinfo_path,
    )
    registry_checkpoint_pin_path = tmp_path / "separate-checkpoint-pin" / "approval-digest-checkpoint-pin.json"
    registry_checkpoint_pin_path.parent.mkdir()
    registry_checkpoint_pin_path.write_text(json.dumps(create_checkpoint_pin(
        registry_checkpoint_report, tenant_id="tenant-status",
        pinned_by="Synthetic external witness", approval_reference="test witnessed checkpoint pointer",
        valid_for_seconds=1800,
    )), encoding="utf-8")
    registry_checkpoint_pin_path.chmod(0o600)
    registry_checkpoint_pin_report = verify_checkpoint_pin(
        registry_checkpoint_pin_path, registry_checkpoint_report,
        tenant_id="tenant-status", mountinfo_path=mountinfo_path,
    )
    witness_private = Ed25519PrivateKey.generate()
    witness_private_path = tmp_path / "pointer-witness-private.pem"
    witness_private_path.write_bytes(witness_private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    witness_public_path = tmp_path / "pointer-witness-public.pem"
    witness_public_path.write_bytes(witness_private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    witness_key_id = hashlib.sha256(witness_private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    witness_trust_path = tmp_path / "pointer-witness-trust.json"
    witness_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-approval-digest-checkpoint-pointer-witness-policy",
        "issued_at": start, "expires_at": end,
        "keys": [{
            "key_id": witness_key_id, "owner": "Synthetic external witness",
            "allowed_artifacts": ["source_evidence_rights_pin_approval_digest_checkpoint_pin_witness"],
            "valid_from": start, "valid_until": end, "revoked": False,
        }],
    }), encoding="utf-8")
    witness_trust_sha = hashlib.sha256(witness_trust_path.read_bytes()).hexdigest()
    witness_receipt = create_witness(
        registry_checkpoint_pin_path, registry_checkpoint_pin_report, registry_checkpoint_report,
        witness_id="Synthetic external witness", witness_reference="test witnessed pointer",
        trust_manifest_sha256=witness_trust_sha, valid_for_seconds=1800,
    )
    witness_receipt_path = tmp_path / "pointer-witness-receipt.json"
    witness_receipt_path.write_text(json.dumps(witness_receipt), encoding="utf-8")
    witness_signature = sign_witness(witness_receipt_path, witness_private_path)
    witness_signature_path = tmp_path / "pointer-witness-signature.json"
    witness_signature_path.write_text(json.dumps(witness_signature), encoding="utf-8")
    custody_signer = Ed25519PrivateKey.generate()
    custody_signer_private_path = tmp_path / "witness-custody-attestor-private.pem"
    custody_signer_private_path.write_bytes(custody_signer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    custody_signer_public_path = tmp_path / "witness-custody-attestor-public.pem"
    custody_signer_public_path.write_bytes(custody_signer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    custody_signer_key_id = hashlib.sha256(custody_signer.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    witness_custody_trust_path = tmp_path / "witness-custody-trust.json"
    witness_custody_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-witness-key-custody-policy",
        "issued_at": start, "expires_at": end,
        "keys": [{
            "key_id": custody_signer_key_id, "owner": "Synthetic independent key reviewer",
            "allowed_artifacts": ["operator_key_custody_attestation", "operator_key_revocation_registry_head"],
            "valid_from": start, "valid_until": end, "revoked": False,
        }],
    }), encoding="utf-8")
    witness_custody_trust_sha = hashlib.sha256(witness_custody_trust_path.read_bytes()).hexdigest()
    witness_custody_value = {
        "schema": "aetherstack.operator-key-custody-attestation/1",
        "receipt_id": "synthetic-pointer-witness-custody-1",
        "attestor_id": "Synthetic independent key reviewer",
        "attestor_role": "Independent Pin Witness", "attested_at": start,
        "key_owner_id": "Synthetic external witness", "key_id": witness_key_id,
        "key_algorithm": "Ed25519",
        "public_key_sha256": hashlib.sha256(witness_public_path.read_bytes()).hexdigest(),
        "provenance_method": "offline_generation",
        "custody_scope": "AetherStack rights-pin checkpoint pointer witness signing",
        "access_review_reference": "synthetic-review://pointer-witness/1",
        "valid_until": end, "trust_manifest_sha256": witness_custody_trust_sha,
    }
    witness_custody_value["receipt_sha256"] = canonical_digest(witness_custody_value)
    witness_custody_receipt_path = tmp_path / "pointer-witness-custody-receipt.json"
    witness_custody_receipt_path.write_text(json.dumps(witness_custody_value), encoding="utf-8")
    custody_message = (
        f"aetherstack-external-governance-receipt-v1\0operator_key_custody_attestation\0"
        f"{witness_custody_value['receipt_sha256']}"
    ).encode()
    import base64
    witness_custody_signature_path = tmp_path / "pointer-witness-custody-signature.json"
    witness_custody_signature_path.write_text(json.dumps({
        "schema": "aetherstack.external-governance-receipt-signature/1",
        "algorithm": "Ed25519", "artifact_kind": "operator_key_custody_attestation",
        "artifact_sha256": witness_custody_value["receipt_sha256"],
        "key_id": custody_signer_key_id,
        "signature_base64": base64.b64encode(custody_signer.sign(custody_message)).decode(),
    }), encoding="utf-8")
    approval_inputs = {
        "source_evidence_rights_pin_head_approval_receipt_path": approval_path,
        "source_evidence_rights_pin_head_approval_signature_path": approval_signature_path,
        "source_evidence_rights_pin_head_approval_public_key_path": approval_public_path,
        "source_evidence_rights_pin_head_approval_trust_manifest_path": approval_trust_path,
        "source_evidence_rights_pin_head_approval_trust_manifest_sha256": approval_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_pin_file_path": approval_digest_pin_path,
        "source_evidence_rights_pin_head_approval_digest_pin_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_registry_path": approval_digest_registry_path,
        "source_evidence_rights_pin_head_approval_digest_registry_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_path": registry_checkpoint_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_signature_path": registry_checkpoint_signature_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_public_key_path": registry_checkpoint_public_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_path": registry_checkpoint_trust_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_sha256": registry_checkpoint_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path": registry_checkpoint_pin_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_pin_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_witness_receipt_path": witness_receipt_path,
        "source_evidence_rights_pin_head_approval_digest_witness_signature_path": witness_signature_path,
        "source_evidence_rights_pin_head_approval_digest_witness_public_key_path": witness_public_path,
        "source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_path": witness_trust_path,
        "source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_sha256": witness_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_witness_custody_receipt_path": witness_custody_receipt_path,
        "source_evidence_rights_pin_head_approval_digest_witness_custody_signature_path": witness_custody_signature_path,
        "source_evidence_rights_pin_head_approval_digest_witness_custody_signer_public_key_path": custody_signer_public_path,
        "source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_path": witness_custody_trust_path,
        "source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_sha256": witness_custody_trust_sha,
    }

    provider_reviewer = Ed25519PrivateKey.generate()
    provider_reviewer_private_path = tmp_path / "provider-reviewer-private.pem"
    provider_reviewer_private_path.write_bytes(provider_reviewer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    provider_reviewer_public_path = tmp_path / "provider-reviewer-public.pem"
    provider_reviewer_public_path.write_bytes(provider_reviewer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    provider_reviewer_key_id = hashlib.sha256(provider_reviewer.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    provider_reviewer_id = "Synthetic Accountable Provider Reviewer"
    identity_authority = Ed25519PrivateKey.generate()
    identity_authority_public_path = tmp_path / "identity-authority-public.pem"
    identity_authority_public_path.write_bytes(identity_authority.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    identity_authority_key_id = hashlib.sha256(identity_authority.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    identity_trust_path = tmp_path / "identity-authority-trust.json"
    identity_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-operator-identity-authority-policy",
        "issued_at": start, "expires_at": end,
        "keys": [{"key_id": identity_authority_key_id, "owner": "Synthetic Identity Authority",
            "allowed_artifacts": ["operator_key_identity_binding", "operator_key_revocation_registry"],
            "valid_from": start, "valid_until": end, "revoked": False}],
    }), encoding="utf-8")
    identity_trust_sha = hashlib.sha256(identity_trust_path.read_bytes()).hexdigest()
    witness_der = witness_private.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    witness_identity_key_id = hashlib.sha256(witness_der).hexdigest()
    attestor_der = custody_signer.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    attestor_identity_key_id = hashlib.sha256(attestor_der).hexdigest()
    identity_registry = {
        "schema": "aetherstack.operator-key-revocation-registry/1", "receipt_id": "synthetic-identity-revocations-1",
        "identity_authority_id": "Synthetic Identity Authority",
        "identity_source_issuer": "https://identity.example.test", "identity_source_audience": "aetherstack-operator",
        "identity_source_policy_sha256": "c" * 64, "registry_sequence": 1,
        "previous_registry_sha256": None, "generated_at": start,
        "valid_until": end, "trust_manifest_sha256": identity_trust_sha,
        "entries": [
            {"subject_id": "Synthetic external witness", "tenant_namespace": "tenant-status",
             "role": "rights_pin_checkpoint_pointer_witness", "key_id": witness_identity_key_id, "status": "active"},
            {"subject_id": "Synthetic external witness", "tenant_namespace": "another-tenant",
             "role": "rights_pin_checkpoint_pointer_witness", "key_id": witness_identity_key_id, "status": "active"},
            {"subject_id": "Synthetic independent key reviewer", "tenant_namespace": "tenant-status",
             "role": "independent_pin_witness", "key_id": attestor_identity_key_id, "status": "active"},
            {"subject_id": provider_reviewer_id, "tenant_namespace": "tenant-status",
             "role": "operator_floor_provider_reviewer", "key_id": provider_reviewer_key_id, "status": "active"},
            {"subject_id": provider_reviewer_id, "tenant_namespace": "tenant-status",
             "role": "source_evidence_retriever", "key_id": provider_reviewer_key_id, "status": "active"},
        ],
    }
    identity_registry["receipt_sha256"] = canonical_digest(identity_registry)
    identity_registry_path = tmp_path / "identity-revocation-registry.json"
    identity_registry_path.write_text(json.dumps(identity_registry), encoding="utf-8")
    identity_registry_message = (f"aetherstack-external-governance-receipt-v1\0operator_key_revocation_registry\0"
                                 f"{identity_registry['receipt_sha256']}").encode()
    identity_registry_signature_path = tmp_path / "identity-revocation-registry-signature.json"
    identity_registry_signature_path.write_text(json.dumps({
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": "operator_key_revocation_registry", "artifact_sha256": identity_registry["receipt_sha256"],
        "key_id": identity_authority_key_id,
        "signature_base64": base64.b64encode(identity_authority.sign(identity_registry_message)).decode(),
    }), encoding="utf-8")
    from scripts.operator_key_revocation_registry_head import create_head as create_identity_registry_head, sign_head as sign_identity_registry_head
    verified_identity_registry = {
        "receipt_type": "operator_key_revocation_registry", "identity_authority_id": "Synthetic Identity Authority",
        "receipt_sha256": identity_registry["receipt_sha256"], "registry_sequence": 1,
        "previous_registry_sha256": None, "valid_until": end, "snapshot_fresh": True,
        "signer_key_id": identity_authority_key_id,
    }
    identity_head = create_identity_registry_head(
        verified_identity_registry, attestor_id="Synthetic independent key reviewer",
        trust_manifest_sha256=witness_custody_trust_sha,
    )
    identity_head_path = tmp_path / "identity-registry-head.json"
    identity_head_path.write_text(json.dumps(identity_head), encoding="utf-8")
    identity_head_signature_path = tmp_path / "identity-registry-head-signature.json"
    identity_head_signature_path.write_text(json.dumps(sign_identity_registry_head(
        identity_head_path, custody_signer_private_path,
    )), encoding="utf-8")
    from scripts.operator_key_revocation_head_runtime_pin import create_pin as create_identity_head_runtime_pin
    identity_head_runtime_pin_path = tmp_path / "identity-revocation-head-runtime-pin.json"
    identity_head_runtime_pin_path.write_text(json.dumps(create_identity_head_runtime_pin({
        "receipt_type": "operator_key_revocation_registry_head", "attestation_current": True,
        "receipt_sha256": identity_head["receipt_sha256"], "registry_sha256": identity_head["registry_sha256"],
        "registry_sequence": identity_head["registry_sequence"], "valid_until": identity_head["valid_until"],
    }, pinned_by="Synthetic runtime head policy", approval_reference="test current head pin",
       valid_for_seconds=1800)), encoding="utf-8")
    identity_head_runtime_pin_path.chmod(0o600)
    revocation_anchor_journal = tmp_path / "revocation-head-anchors.jsonl"
    append_revocation_head_anchor(revocation_anchor_journal, {
        "valid_receipt": True, "succession_verified": True, "authorization_changed": False,
        "production_access_granted": False, "receipt_sha256": identity_head["receipt_sha256"],
        "registry_sha256": identity_head["registry_sha256"], "registry_sequence": 1,
        "previous_head_receipt_sha256": None, "attestor_id": identity_head["attestor_id"],
        "attestor_key_id": attestor_identity_key_id,
    })
    revocation_checkpoint_signer = Ed25519PrivateKey.generate()
    revocation_checkpoint_private_path = tmp_path / "revocation-checkpoint-private.pem"
    revocation_checkpoint_private_path.write_bytes(revocation_checkpoint_signer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    revocation_checkpoint_public_path = tmp_path / "revocation-checkpoint-public.pem"
    revocation_checkpoint_public_path.write_bytes(revocation_checkpoint_signer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    revocation_checkpoint_key_id = hashlib.sha256(revocation_checkpoint_signer.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    revocation_checkpoint_trust_path = tmp_path / "revocation-checkpoint-trust.json"
    revocation_checkpoint_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-revocation-anchor-checkpoint-policy",
        "issued_at": start, "expires_at": end, "keys": [{"key_id": revocation_checkpoint_key_id,
        "owner": "Synthetic revocation checkpoint signer", "allowed_artifacts": ["operator_key_revocation_head_anchor_checkpoint"],
        "valid_from": start, "valid_until": end, "revoked": False}],
    }), encoding="utf-8")
    revocation_checkpoint_trust_sha = hashlib.sha256(revocation_checkpoint_trust_path.read_bytes()).hexdigest()
    revocation_checkpoint_value = create_revocation_anchor_checkpoint(
        revocation_anchor_journal, owner_id="Synthetic revocation checkpoint signer",
        trust_manifest_sha256=revocation_checkpoint_trust_sha,
    )
    revocation_checkpoint_path = tmp_path / "revocation-head-anchor-checkpoint.json"
    revocation_checkpoint_path.write_text(json.dumps(revocation_checkpoint_value), encoding="utf-8")
    revocation_checkpoint_signature_path = tmp_path / "revocation-head-anchor-checkpoint-signature.json"
    revocation_checkpoint_signature_path.write_text(json.dumps(sign_revocation_anchor_checkpoint(
        revocation_checkpoint_path, revocation_checkpoint_private_path,
    )), encoding="utf-8")
    revocation_floor_signer = Ed25519PrivateKey.generate()
    revocation_floor_private_path = tmp_path / "revocation-floor-private.pem"
    revocation_floor_private_path.write_bytes(revocation_floor_signer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    revocation_floor_public_path = tmp_path / "revocation-floor-public.pem"
    revocation_floor_public_path.write_bytes(revocation_floor_signer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    revocation_floor_key_id = hashlib.sha256(revocation_floor_signer.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    revocation_floor_trust_path = tmp_path / "revocation-floor-trust.json"
    revocation_floor_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-revocation-floor-policy",
        "issued_at": start, "expires_at": end, "keys": [{"key_id": revocation_floor_key_id,
        "owner": "Synthetic monotonic floor", "allowed_artifacts": ["operator_key_revocation_head_anchor_floor_receipt"],
        "valid_from": start, "valid_until": end, "revoked": False}],
    }), encoding="utf-8")
    revocation_floor_trust_sha = hashlib.sha256(revocation_floor_trust_path.read_bytes()).hexdigest()
    revocation_checkpoint_report_for_floor = {**revocation_checkpoint_value, "signer_key_id": revocation_checkpoint_key_id}
    revocation_floor_value = create_revocation_floor_receipt(
        revocation_checkpoint_report_for_floor, floor_sequence=1, service_id="Synthetic monotonic floor",
        trust_manifest_sha256=revocation_floor_trust_sha,
    )
    revocation_floor_path = tmp_path / "revocation-floor-receipt.json"
    revocation_floor_path.write_text(json.dumps(revocation_floor_value), encoding="utf-8")
    revocation_floor_signature_path = tmp_path / "revocation-floor-signature.json"
    revocation_floor_signature_path.write_text(json.dumps(sign_revocation_floor_receipt(
        revocation_floor_path, revocation_floor_private_path,
    )), encoding="utf-8")
    provider_review_trust_path = tmp_path / "provider-review-trust.json"
    provider_review_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-provider-review-policy",
        "issued_at": start, "expires_at": end, "keys": [{"key_id": provider_reviewer_key_id,
        "owner": provider_reviewer_id, "allowed_artifacts": ["operator_key_revocation_head_anchor_provider_review", "source_evidence_capture_attestation"],
        "valid_from": start, "valid_until": end, "revoked": False}],
    }), encoding="utf-8")
    provider_review_trust_sha = hashlib.sha256(provider_review_trust_path.read_bytes()).hexdigest()
    floor_report_for_review = {"status": "verified_signed_monotonic_floor_receipt", "matches_checkpoint": True,
        "receipt_sha256": revocation_floor_value["receipt_sha256"], "service_id": revocation_floor_value["service_id"],
        "signer_key_id": revocation_floor_key_id}
    provider_review_evidence_root = tmp_path / "provider-review-evidence"
    provider_review_evidence_root.mkdir()
    provider_review_evidence = {
        "provider_identity": ("synthetic://provider-identity", "provider-identity.json", b"synthetic provider identity evidence"),
        "persistence": ("synthetic://persistence", "persistence.json", b"synthetic persistence evidence"),
        "anti_rollback": ("synthetic://anti-rollback", "anti-rollback.json", b"synthetic anti rollback evidence"),
        "recovery_drill": ("synthetic://recovery-drill", "recovery-drill.json", b"synthetic recovery drill evidence"),
    }
    provider_review_evidence_paths = {}
    provider_review_source_receipt_paths = {}
    provider_review_capture_files = {}
    capture_signer = provider_reviewer
    capture_private_path = provider_reviewer_private_path
    capture_public_path = provider_review_evidence_root / "synthetic-capture-public.pem"
    capture_public_path.write_bytes(provider_reviewer_public_path.read_bytes())
    capture_trust_path = provider_review_trust_path
    capture_trust_sha = provider_review_trust_sha
    for claim, (_reference, filename, content) in provider_review_evidence.items():
        evidence_path = provider_review_evidence_root / filename
        evidence_path.write_bytes(content)
        provider_review_evidence_paths[claim] = evidence_path
        from scripts.source_evidence_contract import build_receipt
        metadata = {"evidence_id": f"synthetic-{claim}", "source_reference": _reference,
            "source_class": "synthetic", "retrieved_at": start, "retrieved_by": provider_reviewer_id,
            "retrieval_method": "synthetic_fixture", "inspection_scope": "complete_source_read",
            "data_rights": {"status": "not_applicable_synthetic", "authorized_uses": ["synthetic_validation"],
                "basis_reference": None, "decision_owner": None, "decided_at": None, "authority_sha256": None}}
        receipt_path = provider_review_evidence_root / f"{claim}-source-receipt.json"
        source_receipt = build_receipt(metadata=metadata, content=content)
        receipt_path.write_text(json.dumps(source_receipt), encoding="utf-8")
        provider_review_source_receipt_paths[claim] = receipt_path
        capture_attestation = create_attestation(source_receipt=source_receipt,
            attestation_id=f"synthetic-capture-{claim}", retrieved_by=provider_reviewer_id,
            capture_system_id="synthetic-fixture-capture", signer_trust_manifest_sha256=capture_trust_sha)
        attestation_path = provider_review_evidence_root / f"{claim}-capture-attestation.json"
        attestation_path.write_text(json.dumps(capture_attestation), encoding="utf-8")
        capture_signature_path = provider_review_evidence_root / f"{claim}-capture-signature.json"
        capture_signature_path.write_text(json.dumps(sign_attestation(attestation_path=attestation_path,
            private_key_path=capture_private_path)), encoding="utf-8")
        provider_review_capture_files[claim] = {"attestation": attestation_path,
            "signature": capture_signature_path, "public_key": capture_public_path}
    provider_review_evidence_hashes = {claim: hashlib.sha256(path.read_bytes()).hexdigest()
                                       for claim, path in provider_review_evidence_paths.items()}
    provider_review_value = create_floor_provider_review(
        floor_report_for_review, review_id="synthetic-provider-review-1", reviewer_id=provider_reviewer_id,
        reviewer_role="security_operator", provider_identity_reference=provider_review_evidence["provider_identity"][0],
        provider_identity_evidence_sha256=provider_review_evidence_hashes["provider_identity"], provider_identity_source_receipt_sha256=json.loads(provider_review_source_receipt_paths["provider_identity"].read_text())["receipt_sha256"],
        provider_identity_capture_attestation_sha256=json.loads(provider_review_capture_files["provider_identity"]["attestation"].read_text())["attestation_sha256"],
        persistence_evidence_reference=provider_review_evidence["persistence"][0], persistence_evidence_sha256=provider_review_evidence_hashes["persistence"], persistence_source_receipt_sha256=json.loads(provider_review_source_receipt_paths["persistence"].read_text())["receipt_sha256"],
        persistence_capture_attestation_sha256=json.loads(provider_review_capture_files["persistence"]["attestation"].read_text())["attestation_sha256"],
        anti_rollback_evidence_reference=provider_review_evidence["anti_rollback"][0], anti_rollback_evidence_sha256=provider_review_evidence_hashes["anti_rollback"], anti_rollback_source_receipt_sha256=json.loads(provider_review_source_receipt_paths["anti_rollback"].read_text())["receipt_sha256"],
        anti_rollback_capture_attestation_sha256=json.loads(provider_review_capture_files["anti_rollback"]["attestation"].read_text())["attestation_sha256"],
        recovery_drill_reference=provider_review_evidence["recovery_drill"][0], recovery_drill_evidence_sha256=provider_review_evidence_hashes["recovery_drill"], recovery_drill_source_receipt_sha256=json.loads(provider_review_source_receipt_paths["recovery_drill"].read_text())["receipt_sha256"],
        recovery_drill_capture_attestation_sha256=json.loads(provider_review_capture_files["recovery_drill"]["attestation"].read_text())["attestation_sha256"], trust_manifest_sha256=provider_review_trust_sha,
    )
    provider_review_path = tmp_path / "provider-review.json"
    provider_review_path.write_text(json.dumps(provider_review_value), encoding="utf-8")
    provider_review_signature_path = tmp_path / "provider-review-signature.json"
    provider_review_signature_path.write_text(json.dumps(sign_floor_provider_review(provider_review_path, provider_reviewer_private_path)), encoding="utf-8")
    revocation_checkpoint_pin_path = tmp_path / "revocation-head-anchor-checkpoint.pin.json"
    revocation_checkpoint_pin_path.write_text(json.dumps(create_revocation_anchor_checkpoint_pin(
        revocation_checkpoint_value, pinned_by="Synthetic runtime administrator",
        approval_reference="synthetic read-only checkpoint pin", valid_for_seconds=1800,
    )), encoding="utf-8")
    revocation_checkpoint_pin_path.chmod(0o600)
    from scripts.operator_key_revocation_registry_runtime_pin import create_pin as create_identity_registry_runtime_pin
    identity_registry_runtime_pin_path = tmp_path / "identity-revocation-registry-runtime-pin.json"
    identity_registry_runtime_pin_path.write_text(json.dumps(create_identity_registry_runtime_pin({
        "receipt_type": "operator_key_revocation_registry", "snapshot_fresh": True,
        "receipt_sha256": identity_registry["receipt_sha256"], "registry_sequence": 1,
    }, pinned_by="Synthetic runtime policy", approval_reference="test current registry pin",
       valid_for_seconds=1800)), encoding="utf-8")
    identity_registry_runtime_pin_path.chmod(0o600)

    def write_identity_binding(name, subject_public_path, subject_id, role, tenant="tenant-status"):
        subject_bytes = subject_public_path.read_bytes()
        subject_public = serialization.load_pem_public_key(subject_bytes)
        subject_der = subject_public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        key_id = hashlib.sha256(subject_der).hexdigest()
        binding = {
            "schema": "aetherstack.operator-key-identity-binding/1", "receipt_id": f"synthetic-{name}-binding",
            "identity_authority_id": "Synthetic Identity Authority",
            "identity_source_issuer": "https://identity.example.test", "identity_source_audience": "aetherstack-operator",
            "identity_source_policy_sha256": "c" * 64, "subject_id": subject_id,
            "tenant_namespace": tenant, "role": role, "key_id": key_id, "key_algorithm": "Ed25519",
            "public_key_sha256": hashlib.sha256(subject_bytes).hexdigest(),
            "revocation_registry_sha256": identity_registry["receipt_sha256"], "revocation_checked_at": start,
            "revocation_status": "active", "issued_at": start, "valid_until": end,
            "trust_manifest_sha256": identity_trust_sha,
        }
        binding["receipt_sha256"] = canonical_digest(binding)
        receipt_path = tmp_path / f"{name}-identity-binding.json"
        receipt_path.write_text(json.dumps(binding), encoding="utf-8")
        message = (f"aetherstack-external-governance-receipt-v1\0operator_key_identity_binding\0"
                   f"{binding['receipt_sha256']}").encode()
        signature_path = tmp_path / f"{name}-identity-binding-signature.json"
        signature_path.write_text(json.dumps({
            "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": "operator_key_identity_binding", "artifact_sha256": binding["receipt_sha256"],
            "key_id": identity_authority_key_id,
            "signature_base64": base64.b64encode(identity_authority.sign(message)).decode(),
        }), encoding="utf-8")
        return receipt_path, signature_path

    witness_identity_paths = write_identity_binding(
        "witness", witness_public_path, "Synthetic external witness", "rights_pin_checkpoint_pointer_witness",
    )
    attestor_identity_paths = write_identity_binding(
        "attestor", custody_signer_public_path, "Synthetic independent key reviewer", "independent_pin_witness",
    )
    provider_reviewer_identity_paths = write_identity_binding(
        "provider-reviewer", provider_reviewer_public_path, provider_reviewer_id,
        "operator_floor_provider_reviewer",
    )
    capture_retriever_identity_paths = write_identity_binding(
        "capture-retriever", provider_reviewer_public_path, provider_reviewer_id,
        "source_evidence_retriever",
    )
    for claim, capture_files in provider_review_capture_files.items():
        binding_path = provider_review_evidence_root / f"{claim}-retriever-identity-binding.json"
        binding_path.write_bytes(capture_retriever_identity_paths[0].read_bytes())
        binding_signature_path = provider_review_evidence_root / f"{claim}-retriever-identity-binding-signature.json"
        binding_signature_path.write_bytes(capture_retriever_identity_paths[1].read_bytes())
        capture_files["identity_binding_receipt"] = binding_path
        capture_files["identity_binding_signature"] = binding_signature_path
    provider_review_evidence_manifest = create_provider_review_evidence_manifest(
        provider_review_path, provider_review_evidence_root, provider_review_evidence_paths,
        provider_review_source_receipt_paths, capture_files=provider_review_capture_files,
    )
    provider_review_evidence_manifest_path = tmp_path / "provider-review-evidence-manifest.json"
    provider_review_evidence_manifest_path.write_text(json.dumps(provider_review_evidence_manifest), encoding="utf-8")
    # The review receipt cannot embed the digest of a manifest that already
    # contains the receipt, so pin the two digests in a separately signed record.
    import hashlib
    from datetime import datetime, timedelta, timezone
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from scripts.provider_review_evidence_manifest_pin import create_pin, sign_pin
    pin_now = datetime.now(timezone.utc)
    pin_start = (pin_now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    pin_end = (pin_now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    pin_key = Ed25519PrivateKey.generate()
    pin_private_path = tmp_path / "provider-review-manifest-pin-private.pem"
    pin_private_path.write_bytes(pin_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    pin_public_path = tmp_path / "provider-review-manifest-pin-public.pem"
    pin_public_path.write_bytes(pin_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    pin_key_id = hashlib.sha256(pin_key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    pin_trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "fixture-provider-review-manifest-pin",
        "issued_at": pin_start, "expires_at": pin_end, "keys": [{"key_id": pin_key_id,
        "owner": "Synthetic manifest pin custodian", "allowed_artifacts": ["provider_review_evidence_manifest_pin"],
        "valid_from": pin_start, "valid_until": pin_end, "revoked": False}]}
    pin_trust_path = tmp_path / "provider-review-manifest-pin-trust.json"
    pin_trust_path.write_text(json.dumps(pin_trust), encoding="utf-8")
    pin_trust_sha = hashlib.sha256(pin_trust_path.read_bytes()).hexdigest()
    review_receipt = json.loads(provider_review_path.read_text(encoding="utf-8"))
    provider_review_manifest_pin = create_pin(review_receipt_sha256=review_receipt["receipt_sha256"],
        evidence_manifest_sha256=provider_review_evidence_manifest["manifest_sha256"], tenant_id="tenant-status",
        pinned_by="Synthetic manifest pin custodian", trust_manifest_sha256=pin_trust_sha,
        pin_id="fixture-provider-review-manifest-pin", now=pin_now)
    provider_review_manifest_pin_path = tmp_path / "provider-review-manifest-pin.json"
    provider_review_manifest_pin_path.write_text(json.dumps(provider_review_manifest_pin), encoding="utf-8")
    provider_review_manifest_pin_signature_path = tmp_path / "provider-review-manifest-pin-signature.json"
    provider_review_manifest_pin_signature_path.write_text(json.dumps(sign_pin(
        pin_path=provider_review_manifest_pin_path, private_key_path=pin_private_path)), encoding="utf-8")
    identity_binding_inputs = {
        "source_evidence_rights_pin_head_approval_digest_witness_identity_binding_receipt_path": witness_identity_paths[0],
        "source_evidence_rights_pin_head_approval_digest_witness_identity_binding_signature_path": witness_identity_paths[1],
        "source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_receipt_path": attestor_identity_paths[0],
        "source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_signature_path": attestor_identity_paths[1],
        "source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path": identity_authority_public_path,
        "source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path": identity_trust_path,
        "source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256": identity_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path": identity_registry_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path": identity_registry_signature_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_path": identity_registry_runtime_pin_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_receipt_path": identity_head_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_signature_path": identity_head_signature_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_public_key_path": custody_signer_public_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_path": witness_custody_trust_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_sha256": witness_custody_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_path": identity_head_runtime_pin_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path": revocation_anchor_journal,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path": revocation_checkpoint_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_signature_path": revocation_checkpoint_signature_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_public_key_path": revocation_checkpoint_public_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_path": revocation_checkpoint_trust_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_sha256": revocation_checkpoint_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_path": revocation_checkpoint_pin_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_mountinfo_path": mountinfo_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path": revocation_floor_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_signature_path": revocation_floor_signature_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_public_key_path": revocation_floor_public_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_path": revocation_floor_trust_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_sha256": revocation_floor_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path": provider_review_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_signature_path": provider_review_signature_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_public_key_path": provider_reviewer_public_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_path": provider_review_trust_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_sha256": provider_review_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_receipt_path": provider_reviewer_identity_paths[0],
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_signature_path": provider_reviewer_identity_paths[1],
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_manifest_path": provider_review_evidence_manifest_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_root_path": provider_review_evidence_root,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_path": capture_trust_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_sha256": capture_trust_sha,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_path": provider_review_manifest_pin_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_signature_path": provider_review_manifest_pin_signature_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_public_key_path": pin_public_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_path": pin_trust_path,
        "source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_sha256": pin_trust_sha,
    }
    wrong_witness_binding = write_identity_binding(
        "wrong-tenant-witness", witness_public_path, "Synthetic external witness",
        "rights_pin_checkpoint_pointer_witness", tenant="another-tenant",
    )

    head_core_inputs = {key: value for key, value in head_inputs.items()
                        if key != "source_evidence_rights_pin_head_expected_receipt_sha256"}
    current = summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs)["governance_gates"]["source_evidence_rights_pin_checkpoint"]
    assert current["status"] == "verified_current_checkpoint"
    assert current["checkpoint_covers_current_tenant_pin"] is True
    assert current["external_rollback_protection"] == "not_independently_verified"
    assert current["checkpoint_key_custody_independently_verified"] is False
    assert current["current_signer_validity_checked"] is False
    assert current["latest_head_status"] == "verified_current_head_claim"
    assert current["latest_head_signature_verified"] is True
    assert current["latest_head_trust_manifest_verified"] is True
    assert current["expected_head_digest_matched"] is True
    assert current["latest_head_digest_source_independently_authenticated"] is False
    assert current["custodian_key_custody_independently_verified"] is False
    assert current["latest_head_runtime_pin_status"] == "verified_read_only_runtime_pin"
    assert current["latest_head_runtime_pin_read_only_verified"] is True
    assert current["latest_head_runtime_pin_origin_independently_authenticated"] is False
    assert current["runtime_pin_approval_status"] == "verified_current_pin_approval"
    assert current["runtime_pin_approval_signature_verified"] is True
    assert current["runtime_pin_approval_trust_manifest_verified"] is True
    assert current["runtime_pin_approval_expected_digest_matched"] is True
    assert current["runtime_pin_approval_origin_independently_authenticated"] is False
    assert current["runtime_pin_approval_key_custody_independently_verified"] is False
    assert current["runtime_pin_approval_digest_pin_status"] == "verified_read_only_approval_digest_pin"
    assert current["runtime_pin_approval_digest_pin_read_only_verified"] is True
    assert current["runtime_pin_approval_digest_pin_origin_independently_authenticated"] is False
    assert current["runtime_pin_approval_digest_registry_status"] == "verified_current_approval_digest_pin"
    assert current["runtime_pin_approval_digest_registry_tenant_sequence"] == 1
    assert current["runtime_pin_approval_digest_registry_matches_current_pin"] is True
    assert current["runtime_pin_approval_digest_registry_read_only_verified"] is True
    assert current["runtime_pin_approval_digest_registry_origin_independently_authenticated"] is False
    assert current["runtime_pin_approval_digest_checkpoint_status"] == "verified_current"
    assert current["runtime_pin_approval_digest_checkpoint_signature_verified"] is True
    assert current["runtime_pin_approval_digest_checkpoint_trust_manifest_verified"] is True
    assert current["runtime_pin_approval_digest_checkpoint_read_only_verified"] is True
    assert current["runtime_pin_approval_digest_checkpoint_origin_independently_authenticated"] is False
    assert current["runtime_pin_approval_digest_checkpoint_key_custody_independently_verified"] is False
    assert current["runtime_pin_approval_digest_checkpoint_pin_status"] == "verified_read_only_current_checkpoint_pin"
    assert current["runtime_pin_approval_digest_checkpoint_pin_read_only_verified"] is True
    assert current["runtime_pin_approval_digest_checkpoint_pin_matches_current_checkpoint"] is True
    assert current["runtime_pin_approval_digest_checkpoint_pin_origin_independently_authenticated"] is False
    assert current["runtime_pin_approval_digest_checkpoint_witness_status"] == "verified_current_checkpoint_pointer_witness"
    assert current["runtime_pin_approval_digest_checkpoint_witness_signature_verified"] is True
    assert current["runtime_pin_approval_digest_checkpoint_witness_trust_manifest_verified"] is True
    assert current["runtime_pin_approval_digest_checkpoint_witness_distinct_signer_key_verified"] is True
    assert current["runtime_pin_approval_digest_checkpoint_witness_origin_independently_authenticated"] is False
    assert current["runtime_pin_approval_digest_checkpoint_witness_key_custody_independently_verified"] is False
    assert current["runtime_pin_approval_digest_checkpoint_witness_custody_status"] == "verified_signed_key_custody_claim"
    assert current["runtime_pin_approval_digest_checkpoint_witness_custody_claim_authenticated"] is True
    assert current["runtime_pin_approval_digest_checkpoint_witness_custody_key_owner_id"] == "Synthetic external witness"
    assert current["runtime_pin_approval_digest_checkpoint_witness_physical_custody_independently_observed"] is False
    bound = summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs,
                      **identity_binding_inputs)["governance_gates"]["source_evidence_rights_pin_checkpoint"]
    assert bound["runtime_pin_approval_digest_checkpoint_witness_identity_binding_status"] == "verified_authenticated_claim"
    assert bound["runtime_pin_approval_digest_checkpoint_witness_identity_binding_matches"] is True
    assert bound["runtime_pin_approval_digest_checkpoint_attestor_identity_binding_status"] == "verified_authenticated_claim"
    assert bound["runtime_pin_approval_digest_checkpoint_attestor_identity_binding_matches"] is True
    assert bound["runtime_pin_approval_digest_checkpoint_witness_origin_independently_authenticated"] is False
    assert bound["runtime_pin_approval_digest_checkpoint_witness_key_custody_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_status"] == "verified_fresh_signed_snapshot"
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_fresh"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_sequence"] == 1
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_latest_head_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_status"] == "verified_read_only_registry_runtime_pin"
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_read_only_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_matches_registry"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_registry_rollback_protection_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_head_status"] == "verified_signed_succession"
    assert bound["runtime_pin_approval_digest_identity_revocation_head_succession_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_head_matches_registry"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_head_latest_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_head_runtime_pin_status"] == "verified_read_only_registry_head_runtime_pin"
    assert bound["runtime_pin_approval_digest_identity_revocation_head_runtime_pin_read_only_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_head_runtime_pin_matches_head"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_head_rollback_protection_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_head_anchor_journal_status"] == "verified_read_only_head_anchor_journal"
    assert bound["runtime_pin_approval_digest_identity_revocation_head_anchor_journal_matches_head"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_status"] == "verified_signed_anchor_checkpoint"
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_signature_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_matches_journal"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_signer_policy_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_latest_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_status"] == "verified_read_only_anchor_checkpoint_runtime_pin"
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_read_only_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_matches_checkpoint"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_floor_status"] == "verified_signed_monotonic_floor_receipt"
    assert bound["runtime_pin_approval_digest_identity_revocation_floor_signature_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_floor_signer_policy_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_floor_matches_checkpoint"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_floor_external_monotonic_behavior_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_status"] == "verified_operator_provider_review_claim"
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_matches_floor_receipt"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_recovery_drill_claim_reviewed"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_actual_provider_controls_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_status"] == "verified_authenticated_claim"
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_matches"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_identity_source_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_status"] == "verified_content_addressed_provider_review_evidence"
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_count"] == 4
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_status"] == "verified_signed_provider_review_manifest_pin"
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_matches"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_digests_match"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_semantics_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_source_receipts_verified"] is True
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_source_authenticity_independently_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_data_rights_cryptographically_verified"] is False
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_decisions_verified_count"] == 0
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_permitted_decisions_count"] == 0
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_denied_decisions_count"] == 0
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_source_capture_attestations_verified_count"] == 4
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_retriever_identity_bindings_verified_count"] == 4
    assert bound["runtime_pin_approval_digest_identity_revocation_provider_review_evidence_retriever_identity_policy_independently_verified"] is False
    capture_identity_receipt = provider_review_capture_files["persistence"]["identity_binding_receipt"].read_bytes()
    capture_identity_signature = provider_review_capture_files["persistence"]["identity_binding_signature"].read_bytes()
    wrong_tenant_capture_binding = write_identity_binding("wrong-tenant-capture-retriever",
        capture_public_path, provider_reviewer_id, "source_evidence_retriever", tenant="another-tenant")
    provider_review_capture_files["persistence"]["identity_binding_receipt"].write_bytes(wrong_tenant_capture_binding[0].read_bytes())
    provider_review_capture_files["persistence"]["identity_binding_signature"].write_bytes(wrong_tenant_capture_binding[1].read_bytes())
    with pytest.raises(ValueError, match="provider_review_manifest_artifact_digest_mismatch"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    provider_review_capture_files["persistence"]["identity_binding_receipt"].write_bytes(capture_identity_receipt)
    provider_review_capture_files["persistence"]["identity_binding_signature"].write_bytes(capture_identity_signature)
    original_evidence_content = provider_review_evidence_paths["persistence"].read_bytes()
    provider_review_evidence_paths["persistence"].write_bytes(b"changed persistence evidence")
    with pytest.raises(ValueError, match="provider_review_evidence_content_digest_mismatch"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    provider_review_evidence_paths["persistence"].write_bytes(original_evidence_content)
    original_capture_attestation = provider_review_capture_files["persistence"]["attestation"].read_bytes()
    altered_capture = json.loads(original_capture_attestation)
    altered_capture["capture_system_id"] = "different-capture-system"
    altered_capture["attestation_sha256"] = canonical_digest({k: v for k, v in altered_capture.items() if k != "attestation_sha256"})
    provider_review_capture_files["persistence"]["attestation"].write_text(json.dumps(altered_capture), encoding="utf-8")
    original_capture_signature = provider_review_capture_files["persistence"]["signature"].read_bytes()
    provider_review_capture_files["persistence"]["signature"].write_text(json.dumps(sign_attestation(
        attestation_path=provider_review_capture_files["persistence"]["attestation"],
        private_key_path=capture_private_path)), encoding="utf-8")
    with pytest.raises(ValueError, match="provider_review_manifest_artifact_digest_mismatch"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    provider_review_capture_files["persistence"]["attestation"].write_bytes(original_capture_attestation)
    provider_review_capture_files["persistence"]["signature"].write_bytes(original_capture_signature)
    original_provider_binding_signature = provider_reviewer_identity_paths[1].read_bytes()
    invalid_provider_binding_signature = json.loads(original_provider_binding_signature)
    prior_signature = invalid_provider_binding_signature["signature_base64"]
    invalid_provider_binding_signature["signature_base64"] = ("A" if prior_signature[0] != "A" else "B") + prior_signature[1:]
    provider_reviewer_identity_paths[1].write_text(json.dumps(invalid_provider_binding_signature), encoding="utf-8")
    with pytest.raises(ValueError, match="external_governance_receipt_signature_invalid"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    provider_reviewer_identity_paths[1].write_bytes(original_provider_binding_signature)
    provider_signature_original = provider_review_signature_path.read_bytes()
    bad_provider_signature = json.loads(provider_signature_original)
    original_provider_signature_text = bad_provider_signature["signature_base64"]
    bad_provider_signature["signature_base64"] = (
        ("A" if original_provider_signature_text[0] != "A" else "B")
        + original_provider_signature_text[1:]
    )
    provider_review_signature_path.write_text(json.dumps(bad_provider_signature), encoding="utf-8")
    with pytest.raises(ValueError, match="provider_review_signature_invalid"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    provider_review_signature_path.write_bytes(provider_signature_original)
    original_floor_signature = revocation_floor_signature_path.read_bytes()
    tampered_floor_signature = json.loads(original_floor_signature)
    original_floor_signature_text = tampered_floor_signature["signature_base64"]
    tampered_floor_signature["signature_base64"] = (
        ("B" if original_floor_signature_text[0] == "A" else "A")
        + original_floor_signature_text[1:]
    )
    revocation_floor_signature_path.write_text(json.dumps(tampered_floor_signature), encoding="utf-8")
    with pytest.raises(ValueError, match="anchor_floor_signature_invalid"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    revocation_floor_signature_path.write_bytes(original_floor_signature)
    with pytest.raises(ValueError, match="source_evidence_rights_pin_identity_revocation_head_predecessor_inputs_must_be_complete"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs,
            **identity_binding_inputs,
            source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_receipt_path=tmp_path / "partial-predecessor.json")
    original_head_pin = identity_head_runtime_pin_path.read_bytes()
    tampered_head_pin = json.loads(original_head_pin)
    tampered_head_pin["head_receipt_sha256"] = "f" * 64
    identity_head_runtime_pin_path.write_text(json.dumps(tampered_head_pin), encoding="utf-8")
    with pytest.raises(ValueError, match="revocation_head_runtime_pin_does_not_match_verified_head"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    identity_head_runtime_pin_path.write_bytes(original_head_pin)
    original_registry_pin = identity_registry_runtime_pin_path.read_bytes()
    stale_registry_pin = json.loads(original_registry_pin)
    stale_registry_pin["registry_sequence"] = 2
    identity_registry_runtime_pin_path.write_text(json.dumps(stale_registry_pin), encoding="utf-8")
    with pytest.raises(ValueError, match="revocation_runtime_pin_does_not_match_verified_registry"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs)
    identity_registry_runtime_pin_path.write_bytes(original_registry_pin)
    status_schema = json.loads((Path(__file__).resolve().parents[3] / "vision/schemas/operator-trial-status-report-v1.schema.json").read_text())
    Draft202012Validator(status_schema).validate(summarize(
        source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs, **identity_binding_inputs,
    ))
    with pytest.raises(ValueError, match="approval_digest_checkpoint_witness_identity_binding_mismatch"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs,
            **{**identity_binding_inputs,
               "source_evidence_rights_pin_head_approval_digest_witness_identity_binding_receipt_path": wrong_witness_binding[0],
               "source_evidence_rights_pin_head_approval_digest_witness_identity_binding_signature_path": wrong_witness_binding[1]})
    witness_signature_bytes = witness_signature_path.read_bytes()
    tampered_witness_signature = json.loads(witness_signature_bytes)
    tampered_witness_signature["signature_base64"] = (
        ("B" if tampered_witness_signature["signature_base64"][0] != "B" else "A")
        + tampered_witness_signature["signature_base64"][1:]
    )
    witness_signature_path.write_text(json.dumps(tampered_witness_signature), encoding="utf-8")
    with pytest.raises(ValueError, match="approval_digest_checkpoint_witness_signature_invalid"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs)
    witness_signature_path.write_bytes(witness_signature_bytes)
    with pytest.raises(ValueError, match="approval_digest_checkpoint_pin_does_not_match_current_checkpoint"):
        verify_checkpoint_pin(registry_checkpoint_pin_path, registry_checkpoint_report,
                              tenant_id="other-tenant", mountinfo_path=mountinfo_path)
    bad_digest_pin_path = tmp_path / "read-only-approval-digest-pin" / "wrong-approval-digest-pin.json"
    bad_digest_pin_path.write_text(json.dumps(create_approval_digest_pin(
        tenant_id="tenant-status", approval_receipt_sha256="0" * 64,
        pinned_by="Synthetic governance reviewer", approval_reference="wrong digest test",
        valid_for_seconds=1800,
    )), encoding="utf-8")
    bad_digest_pin_path.chmod(0o600)
    with pytest.raises(ValueError, match="rights_pin_approval_digest_pin_is_not_registry_head"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **{
            **approval_inputs, "source_evidence_rights_pin_head_approval_digest_pin_file_path": bad_digest_pin_path,
        })
    runtime_pin_path.write_text(json.dumps(runtime_pin_value, indent=2), encoding="utf-8")
    runtime_pin_path.chmod(0o600)
    with pytest.raises(ValueError, match="rights_pin_runtime_approval_does_not_bind_current_pin"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **approval_inputs)
    runtime_pin_path.write_text(json.dumps(runtime_pin_value), encoding="utf-8")
    runtime_pin_path.chmod(0o600)
    with pytest.raises(ValueError, match="latest_head_receipt_does_not_match_independent_digest_pin"):
        summarize(source, **inputs, **{
            **head_inputs, "source_evidence_rights_pin_head_expected_receipt_sha256": "0" * 64,
        })
    output = tmp_path / "operator-status-with-rights-pin.json"
    script = Path(__file__).resolve().parents[3] / "scripts/summarize_operator_trial_status.py"
    completed = subprocess.run([
        sys.executable, str(script), str(source),
        "--source-evidence-rights-pin-database", str(database),
        "--source-evidence-rights-pin-checkpoint", str(checkpoint),
        "--source-evidence-rights-pin-key-file", str(key),
        "--source-evidence-rights-pin-tenant-id", "tenant-status",
        "--source-evidence-rights-pin-head-receipt", str(head_path),
        "--source-evidence-rights-pin-head-signature", str(signature_path),
        "--source-evidence-rights-pin-head-public-key", str(public_path),
        "--source-evidence-rights-pin-head-trust-manifest", str(custodian_manifest_path),
        "--source-evidence-rights-pin-head-trust-manifest-sha256", custodian_trust_digest,
        "--source-evidence-rights-pin-head-expected-receipt-sha256", expected_head_digest,
        "--output", str(output),
    ], capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    cli_report = json.loads(output.read_text(encoding="utf-8"))
    assert cli_report["governance_gates"]["source_evidence_rights_pin_checkpoint"]["status"] == "verified_current_checkpoint"

    renewal_pin_path = tmp_path / "read-only-approval-digest-pin" / "renewed-approval-digest-pin.json"
    renewal_pin_path.write_text(json.dumps(create_approval_digest_pin(
        tenant_id="tenant-status", approval_receipt_sha256=approval["receipt_sha256"],
        pinned_by="Synthetic governance reviewer", approval_reference="renewed fixture pin",
        valid_for_seconds=1800,
    )), encoding="utf-8")
    renewal_pin_path.chmod(0o600)
    append_pin(approval_digest_registry_path, renewal_pin_path,
               tenant_id="tenant-status", mountinfo_path=mountinfo_path)
    renewal_checkpoint = create_registry_checkpoint(
        approval_digest_registry_path, "Synthetic registry custodian",
        trust_manifest_path=registry_checkpoint_trust_path,
        trust_manifest_sha256=registry_checkpoint_trust_sha,
        previous=(registry_checkpoint_path, registry_checkpoint_signature_path,
                  registry_checkpoint_public_path, registry_checkpoint_trust_path,
                  registry_checkpoint_trust_sha),
    )
    renewal_checkpoint_path = tmp_path / "approval-digest-registry-checkpoint-2.json"
    renewal_checkpoint_path.write_text(json.dumps(renewal_checkpoint), encoding="utf-8")
    renewal_checkpoint_signature = sign_registry_checkpoint(
        renewal_checkpoint_path, registry_checkpoint_private_path,
    )
    renewal_checkpoint_signature_path = tmp_path / "approval-digest-registry-checkpoint-signature-2.json"
    renewal_checkpoint_signature_path.write_text(json.dumps(renewal_checkpoint_signature), encoding="utf-8")
    renewal_checkpoint_report = verify_registry_checkpoint(
        registry_path=approval_digest_registry_path,
        checkpoint_path=renewal_checkpoint_path,
        signature_path=renewal_checkpoint_signature_path,
        public_key_path=registry_checkpoint_public_path,
        trust_manifest_path=registry_checkpoint_trust_path,
        trust_manifest_sha256=registry_checkpoint_trust_sha,
        tenant_id="tenant-status", mountinfo_path=mountinfo_path,
        previous_checkpoint_path=registry_checkpoint_path,
        previous_signature_path=registry_checkpoint_signature_path,
        previous_public_key_path=registry_checkpoint_public_path,
        previous_trust_manifest_path=registry_checkpoint_trust_path,
        previous_trust_manifest_sha256=registry_checkpoint_trust_sha,
    )
    renewal_checkpoint_pin_path = tmp_path / "separate-checkpoint-pin" / "approval-digest-checkpoint-pin-2.json"
    renewal_checkpoint_pin_path.write_text(json.dumps(create_checkpoint_pin(
        renewal_checkpoint_report, tenant_id="tenant-status",
        pinned_by="Synthetic external witness", approval_reference="test witnessed checkpoint pointer renewal",
        valid_for_seconds=1800,
    )), encoding="utf-8")
    renewal_checkpoint_pin_path.chmod(0o600)
    renewal_checkpoint_pin_report = verify_checkpoint_pin(
        renewal_checkpoint_pin_path, renewal_checkpoint_report,
        tenant_id="tenant-status", mountinfo_path=mountinfo_path,
    )
    renewal_witness_receipt = create_witness(
        renewal_checkpoint_pin_path, renewal_checkpoint_pin_report, renewal_checkpoint_report,
        witness_id="Synthetic external witness", witness_reference="test witnessed pointer renewal",
        trust_manifest_sha256=witness_trust_sha, valid_for_seconds=1800,
    )
    renewal_witness_receipt_path = tmp_path / "pointer-witness-receipt-2.json"
    renewal_witness_receipt_path.write_text(json.dumps(renewal_witness_receipt), encoding="utf-8")
    renewal_witness_signature = sign_witness(renewal_witness_receipt_path, witness_private_path)
    renewal_witness_signature_path = tmp_path / "pointer-witness-signature-2.json"
    renewal_witness_signature_path.write_text(json.dumps(renewal_witness_signature), encoding="utf-8")
    renewed_approval_inputs = {
        **approval_inputs,
        "source_evidence_rights_pin_head_approval_digest_pin_file_path": renewal_pin_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_path": renewal_checkpoint_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path": renewal_checkpoint_pin_path,
        "source_evidence_rights_pin_head_approval_digest_witness_receipt_path": renewal_witness_receipt_path,
        "source_evidence_rights_pin_head_approval_digest_witness_signature_path": renewal_witness_signature_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_signature_path": renewal_checkpoint_signature_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_previous_path": registry_checkpoint_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_previous_signature_path": registry_checkpoint_signature_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_previous_public_key_path": registry_checkpoint_public_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_path": registry_checkpoint_trust_path,
        "source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_sha256": registry_checkpoint_trust_sha,
    }
    renewed = summarize(
        source, **inputs, **head_core_inputs, **runtime_inputs, **renewed_approval_inputs,
    )["governance_gates"]["source_evidence_rights_pin_checkpoint"]
    assert renewed["runtime_pin_approval_digest_registry_tenant_sequence"] == 2
    assert renewed["runtime_pin_approval_digest_checkpoint_succession_status"] == "verified_successor"
    assert renewed["runtime_pin_approval_digest_checkpoint_sequence"] == 2
    assert renewed["runtime_pin_approval_digest_checkpoint_pin_matches_current_checkpoint"] is True
    assert renewed["runtime_pin_approval_digest_checkpoint_pin_read_only_verified"] is True
    assert renewed["runtime_pin_approval_digest_checkpoint_witness_status"] == "verified_current_checkpoint_pointer_witness"
    assert renewed["runtime_pin_approval_digest_checkpoint_witness_distinct_signer_key_verified"] is True
    with pytest.raises(ValueError, match="approval_digest_checkpoint_witness_does_not_bind_current_pointer"):
        summarize(source, **inputs, **head_core_inputs, **runtime_inputs, **{
            **renewed_approval_inputs,
            "source_evidence_rights_pin_head_approval_digest_witness_receipt_path": witness_receipt_path,
            "source_evidence_rights_pin_head_approval_digest_witness_signature_path": witness_signature_path,
        })

    store.record_source_evidence_rights_trust_manifest_pin(
        SourceEvidenceRightsTrustPinUpdate(
            action="revoke", manifest_reference=update.manifest_reference,
            manifest_sha256=manifest_digest, supersedes_manifest_sha256=manifest_digest,
            justification="Advance fixture history past the retained checkpoint.",
        ), tenant_id="tenant-status", actor_sub="synthetic-rights-owner",
        authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
    )
    stale = summarize(source, **inputs)["governance_gates"]["source_evidence_rights_pin_checkpoint"]
    assert stale["status"] == "checkpoint_behind_current_pin"
    assert stale["checkpoint_covers_current_tenant_pin"] is False
    assert stale["external_rollback_protection"] == "not_verified"
    with pytest.raises(ValueError, match="latest_head_claim_is_stale_for_current_tenant_pin"):
        summarize(source, **inputs, **head_inputs)

    from scripts.source_evidence_rights_pin_approval_digest_registry import (
        reconcile_registry, verify_current_pin,
    )
    history = reconcile_registry(approval_digest_registry_path, tenant_id="tenant-status")
    assert history["tenant_sequence"] == 2
    renewed_pin_report = verify_approval_digest_pin(
        renewal_pin_path, tenant_id="tenant-status", mountinfo_path=mountinfo_path,
    )
    assert verify_current_pin(approval_digest_registry_path, renewed_pin_report,
                              tenant_id="tenant-status")["head_approval_digest_pin_sha256"] == renewed_pin_report["pin_file_sha256"]
    with pytest.raises(ValueError, match="rights_pin_approval_digest_pin_is_not_registry_head"):
        verify_current_pin(approval_digest_registry_path, approval_digest_pin_report_for_test,
                           tenant_id="tenant-status")
    with pytest.raises(ValueError, match="approval_digest_checkpoint_pin_does_not_match_current_checkpoint"):
        verify_checkpoint_pin(registry_checkpoint_pin_path, renewal_checkpoint_report,
                              tenant_id="tenant-status", mountinfo_path=mountinfo_path)


def test_summary_rejects_claims_that_preflight_should_never_make(tmp_path):
    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": True, "verified_source_count": 14, "required_source_count": 14,
        "issues": [], "data_rights_verified": True,
        "held_out_execution_authorized": False, "eligible_for_held_out_execution": False,
    })
    with pytest.raises(ValueError, match="authorization_closed"):
        summarize(source)


def test_summary_reconciles_lifecycle_review_without_opening_gates(tmp_path):
    from test_signer_rotation_ack_reconciliation import _fixture
    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1", "source_pins_verified": True,
        "verified_source_count": 14, "required_source_count": 14, "issues": [],
        "data_rights_verified": False, "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    })

    report = summarize(source, signer_rotation_lifecycle_snapshot_path=current,
                       signer_rotation_governance_index_path=index,
                       signer_rotation_acknowledgement_proofs=(old_proof, current_proof))

    review = report["signer_rotation_lifecycle_review"]
    assert review["status"] == "reconciled"
    assert review["current_acknowledgement_status"] == "accepted_current"
    assert review["current_snapshot_acknowledged"] is True
    assert review["policy_activation_observed"] is False
    assert review["production_access_granted"] is False
    assert review["authorization_changed"] is False
    assert report["governance_gates"]["production_access_granted"] is False


def test_summary_cli_writes_private_no_overwrite_artifact(tmp_path):
    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": True, "verified_source_count": 14, "required_source_count": 14,
        "issues": [], "data_rights_verified": False,
        "held_out_execution_authorized": False, "eligible_for_held_out_execution": False,
    })
    output = tmp_path / "operator-status.json"
    script = Path(__file__).resolve().parents[3] / "scripts/summarize_operator_trial_status.py"
    command = [sys.executable, str(script), str(source), "--output", str(output)]
    first = subprocess.run(command, capture_output=True, text=True, check=False)
    assert first.returncode == 0, first.stderr
    assert output.stat().st_mode & 0o777 == 0o600
    second = subprocess.run(command, capture_output=True, text=True, check=False)
    assert second.returncode == 2
    assert json.loads(output.read_text())["ready_for_held_out_execution"] is False


def test_summary_cli_rejects_partial_external_audit_inputs_before_writing(tmp_path):
    source = _write(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": True,
        "verified_source_count": 14,
        "required_source_count": 14,
        "issues": [],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    })
    output = tmp_path / "must-not-be-written.json"
    script = Path(__file__).resolve().parents[3] / "scripts/summarize_operator_trial_status.py"
    result = subprocess.run([
        sys.executable, str(script), str(source), "--output", str(output),
        "--external-audit-evidence-package-root", str(tmp_path),
    ], capture_output=True, text=True, check=False)
    assert result.returncode == 2
    assert "external_audit_evidence_package_inputs_must_be_complete" in result.stderr
    assert not output.exists()


def test_operator_status_accepts_only_verified_controller_identity_receipt(tmp_path):
    from app.backend.tests.test_controller_fetch_identity_acceptance import _bundle
    identity_dir=tmp_path/"identity"; identity_dir.mkdir()
    identity=_bundle(identity_dir)
    source=_write(tmp_path/"source.json",{
        "schema":"aetherstack.trial-input-preflight/1","source_pins_verified":True,
        "verified_source_count":14,"required_source_count":14,"issues":[],
        "data_rights_verified":False,"held_out_execution_authorized":False,
        "eligible_for_held_out_execution":False})
    report=summarize(source,
        controller_fetch_identity_receipt_path=identity["receipt_path"],
        controller_fetch_identity_signature_path=identity["signature_path"],
        controller_fetch_identity_public_key_path=identity["public_key_path"],
        controller_fetch_identity_trust_manifest_path=identity["trust_manifest_path"],
        controller_fetch_identity_trust_manifest_sha256=identity["trust_manifest_sha256"],
        controller_fetch_identity_revocation_runbook_path=identity["revocation_runbook_path"],
        controller_fetch_identity_revocation_runbook_version=identity["revocation_runbook_version"],
        controller_fetch_identity_environment_id=identity["environment_id"],
        controller_fetch_identity_issuer=identity["issuer"],
        controller_fetch_identity_jwks_url=identity["jwks_url"],
        controller_fetch_identity_audience=identity["audience"],
        controller_fetch_identity_service_subject=identity["service_subject"],
        controller_fetch_identity_tenant_id=identity["tenant_id"])
    gate=report["governance_gates"]["controller_fetch_identity_acceptance"]
    assert gate["controller_fetch_identity_accepted"] is True
    assert gate["status"]=="verified_current" and gate["signature_verified"] is True
    assert gate["production_access_granted"] is False and gate["deployment_triggered"] is False
    audit=report["governance_gates"]["external_audit_evidence_package"]
    assert audit["status"]=="not_provided"
    assert audit["external_retention_verified"] is False
    assert audit["pin_origin_independently_verified"] is False
