#!/usr/bin/env python3
"""Summarize trial evidence checks without conflating them with authorization."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from services.common.strict_json import decode_unique_json
SCHEMA_PATH = ROOT / "vision/schemas/operator-trial-status-report-v1.schema.json"


def _read_report(path: Path) -> tuple[dict, str]:
    raw = read_file(path, MAX_BYTES)
    value = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("input_report_must_be_object")
    return value, hashlib.sha256(raw).hexdigest()


def summarize(source_path: Path, outcome_path: Path | None = None, *,
              recommendation_feedback_package_path: Path | None = None,
              trial_input_manifest_path: Path | None = None,
              outcome_evidence_path: Path | None = None,
              review_packet_before_path: Path | None = None,
              review_packet_after_path: Path | None = None,
              preflight_trust_manifest_path: Path | None = None,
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
              deployment_pin_provenance_trust_manifest_path: Path | None = None,
              deployment_identity_acknowledgement_receipt_path: Path | None = None,
              deployment_identity_acknowledgement_signature_path: Path | None = None,
              deployment_identity_acknowledgement_public_key_path: Path | None = None,
              deployment_identity_acknowledgement_trust_manifest_path: Path | None = None,
              deployment_identity_acknowledgement_registry_path: Path | None = None,
              controller_fetch_identity_receipt_path: Path | None = None,
              controller_fetch_identity_signature_path: Path | None = None,
              controller_fetch_identity_public_key_path: Path | None = None,
              controller_fetch_identity_trust_manifest_path: Path | None = None,
              controller_fetch_identity_trust_manifest_sha256: str | None = None,
              controller_fetch_identity_revocation_runbook_path: Path | None = None,
              controller_fetch_identity_revocation_runbook_version: str | None = None,
              controller_fetch_identity_environment_id: str | None = None,
              controller_fetch_identity_issuer: str | None = None,
              controller_fetch_identity_jwks_url: str | None = None,
              controller_fetch_identity_audience: str | None = None,
              controller_fetch_identity_service_subject: str | None = None,
              controller_fetch_identity_tenant_id: str | None = None,
              source_evidence_rights_pin_database_path: Path | None = None,
              source_evidence_rights_pin_checkpoint_path: Path | None = None,
              source_evidence_rights_pin_key_file_path: Path | None = None,
              source_evidence_rights_pin_tenant_id: str | None = None,
              source_evidence_rights_pin_head_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_signature_path: Path | None = None,
              source_evidence_rights_pin_head_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_expected_receipt_sha256: str | None = None,
              source_evidence_rights_pin_head_runtime_pin_file_path: Path | None = None,
              source_evidence_rights_pin_head_runtime_pin_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_pin_file_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_pin_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_registry_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_registry_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_previous_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_previous_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_previous_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_checkpoint_pin_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_custody_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_custody_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_custody_signer_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_identity_binding_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_witness_identity_binding_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_mountinfo_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_root_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_signature_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_public_key_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_sha256: str | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_receipt_path: Path | None = None,
              source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_signature_path: Path | None = None,
              external_audit_evidence_package_root_path: Path | None = None,
              external_audit_evidence_inventory_path: Path | None = None,
              external_audit_evidence_inventory_sha256: str | None = None,
              external_audit_controller_ledger_path: Path | None = None,
              external_audit_checkpoint_public_key_sha256: str | None = None,
              external_audit_provider_public_key_sha256: str | None = None,
              external_audit_attestor_public_key_sha256: str | None = None,
              external_audit_custody_trust_manifest_sha256: str | None = None,
              external_audit_pin_origin_review_path: Path | None = None,
              external_audit_pin_origin_review_signature_path: Path | None = None,
              external_audit_pin_origin_review_public_key_path: Path | None = None,
              external_audit_pin_origin_review_trust_manifest_path: Path | None = None,
              external_audit_pin_origin_review_trust_manifest_sha256: str | None = None,
              external_audit_pin_origin_review_registry_path: Path | None = None,
              external_audit_pin_origin_review_registry_sha256: str | None = None,
              external_audit_pin_origin_inspection_manifest_path: Path | None = None,
              external_audit_pin_origin_inspection_manifest_sha256: str | None = None,
              external_audit_pin_origin_registry_checkpoint_path: Path | None = None,
              external_audit_pin_origin_registry_checkpoint_signature_path: Path | None = None,
              external_audit_pin_origin_registry_checkpoint_public_key_path: Path | None = None,
              external_audit_pin_origin_registry_checkpoint_trust_manifest_path: Path | None = None,
              external_audit_pin_origin_registry_checkpoint_trust_manifest_sha256: str | None = None,
              external_audit_pin_origin_registry_checkpoint_sha256: str | None = None,
              platform_owner_evidence_packet_path: Path | None = None,
              platform_owner_evidence_acceptance_receipt_path: Path | None = None,
              platform_owner_evidence_acceptance_signature_path: Path | None = None,
              platform_owner_evidence_acceptance_public_key_path: Path | None = None,
              platform_owner_evidence_acceptance_trust_manifest_path: Path | None = None,
              platform_owner_evidence_acceptance_trust_manifest_sha256: str | None = None,
              platform_owner_evidence_acceptance_registry_path: Path | None = None,
              platform_owner_evidence_acceptance_checkpoint_path: Path | None = None,
              platform_owner_evidence_acceptance_checkpoint_signature_path: Path | None = None,
              platform_owner_evidence_acceptance_checkpoint_public_key_path: Path | None = None,
              platform_owner_evidence_acceptance_checkpoint_trust_manifest_path: Path | None = None,
              platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256: str | None = None,
              platform_owner_evidence_acceptance_runtime_pin_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_receipt_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_signature_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_public_key_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_trust_manifest_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_trust_manifest_sha256: str | None = None,
              platform_owner_acceptance_deployment_provenance_registry_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_checkpoint_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_checkpoint_signature_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_checkpoint_public_key_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_path: Path | None = None,
              platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256: str | None = None,
              platform_owner_acceptance_deployment_origin_pin_path: Path | None = None,
              runtime_identity_acceptance_registry_path: Path | None = None,
              runtime_identity_acceptance_checkpoint_path: Path | None = None,
              runtime_identity_acceptance_checkpoint_signature_path: Path | None = None,
              runtime_identity_acceptance_checkpoint_public_key_path: Path | None = None,
              runtime_identity_acceptance_checkpoint_trust_manifest_path: Path | None = None,
              runtime_identity_acceptance_checkpoint_trust_manifest_sha256: str | None = None,
              runtime_identity_acceptance_registry_pin_path: Path | None = None,
              runtime_identity_acceptance_recovery_receipt_path: Path | None = None,
              runtime_identity_acceptance_recovery_signature_path: Path | None = None,
              runtime_identity_acceptance_recovery_public_key_path: Path | None = None,
              runtime_identity_acceptance_recovery_trust_manifest_path: Path | None = None,
              runtime_identity_acceptance_recovery_trust_manifest_sha256: str | None = None,
              runtime_identity_acceptance_recovery_previous_pin_path: Path | None = None,
              runtime_identity_acceptance_recovery_registry_path: Path | None = None,
              runtime_identity_acceptance_recovery_registry_pin_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_receipt_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_signature_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_public_key_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_trust_manifest_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_configuration_signature_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_configuration_public_key_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_configuration_trust_manifest_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_registry_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_checkpoint_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_checkpoint_public_key_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_path: Path | None = None,
              runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_sha256: str | None = None,
              runtime_identity_acceptance_recovery_provenance_runtime_pin_path: Path | None = None,
              runtime_identity_acceptance_recovery_checkpoint_path: Path | None = None,
              runtime_identity_acceptance_recovery_checkpoint_signature_path: Path | None = None,
              runtime_identity_acceptance_recovery_checkpoint_public_key_path: Path | None = None,
              runtime_identity_acceptance_recovery_checkpoint_trust_manifest_path: Path | None = None,
              runtime_identity_acceptance_recovery_checkpoint_trust_manifest_sha256: str | None = None,
              runtime_identity_acceptance_recovery_previous_checkpoint_path: Path | None = None,
              runtime_identity_acceptance_recovery_previous_checkpoint_signature_path: Path | None = None,
              runtime_identity_acceptance_recovery_previous_checkpoint_public_key_path: Path | None = None,
              runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_path: Path | None = None,
              runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_sha256: str | None = None,
              signer_rotation_lifecycle_snapshot_path: Path | None = None,
              signer_rotation_governance_index_path: Path | None = None,
              signer_rotation_acknowledgement_proofs: tuple[tuple, ...] = (),
              deployment_identity_acknowledgement_checkpoint_path: Path | None = None,
              deployment_identity_acknowledgement_checkpoint_signature_path: Path | None = None,
              deployment_identity_acknowledgement_checkpoint_public_key_path: Path | None = None,
              deployment_identity_acknowledgement_previous_checkpoint_path: Path | None = None,
              deployment_identity_acknowledgement_previous_checkpoint_signature_path: Path | None = None,
              deployment_identity_acknowledgement_previous_checkpoint_public_key_path: Path | None = None,
              deployment_identity_acknowledgement_previous_trust_manifest_path: Path | None = None,
              deployment_identity_acknowledgement_previous_trust_manifest_sha256: str | None = None,
              deployment_identity_acknowledgement_retention_receipt_path: Path | None = None,
              deployment_identity_acknowledgement_retention_signature_path: Path | None = None,
              deployment_identity_acknowledgement_retention_public_key_path: Path | None = None,
              deployment_identity_acknowledgement_retention_trust_manifest_path: Path | None = None,
              deployment_identity_acknowledgement_retention_trust_manifest_sha256: str | None = None,
              deployment_identity_acknowledgement_previous_retention_receipt_path: Path | None = None,
              deployment_identity_acknowledgement_previous_retention_signature_path: Path | None = None,
              deployment_identity_acknowledgement_previous_retention_public_key_path: Path | None = None,
              deployment_identity_acknowledgement_previous_retention_trust_manifest_path: Path | None = None,
              deployment_identity_acknowledgement_previous_retention_trust_manifest_sha256: str | None = None,
              deployment_identity_checkpoint_latest_anchor_receipt_path: Path | None = None,
              deployment_identity_checkpoint_latest_anchor_signature_path: Path | None = None,
              deployment_identity_checkpoint_latest_anchor_public_key_path: Path | None = None,
              deployment_identity_checkpoint_latest_anchor_trust_manifest_path: Path | None = None,
              deployment_identity_checkpoint_latest_anchor_trust_manifest_sha256: str | None = None,
              deployment_identity_checkpoint_previous_latest_anchor_receipt_path: Path | None = None,
              deployment_identity_checkpoint_previous_latest_anchor_signature_path: Path | None = None,
              deployment_identity_checkpoint_previous_latest_anchor_public_key_path: Path | None = None,
              deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_path: Path | None = None,
              deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_sha256: str | None = None,
              deployment_identity_checkpoint_pin_provenance_receipt_path: Path | None = None,
              deployment_identity_checkpoint_pin_provenance_signature_path: Path | None = None,
              deployment_identity_checkpoint_pin_provenance_public_key_path: Path | None = None,
              deployment_identity_checkpoint_pin_provenance_trust_manifest_path: Path | None = None,
              deployment_identity_checkpoint_pin_provenance_configuration_signature_path: Path | None = None,
              deployment_identity_checkpoint_pin_provenance_configuration_public_key_path: Path | None = None,
              deployment_identity_checkpoint_pin_provenance_configuration_trust_manifest_path: Path | None = None,
              deployment_identity_checkpoint_pin_provenance_registry_path: Path | None = None) -> dict:
    source, source_digest = _read_report(source_path)
    if source.get("schema") != "aetherstack.trial-input-preflight/1":
        raise ValueError("trial_input_preflight_schema_invalid")
    if any(source.get(field) is not False for field in (
        "data_rights_verified", "held_out_execution_authorized", "eligible_for_held_out_execution",
    )):
        raise ValueError("trial_input_report_must_keep_authorization_closed")
    issues = source.get("issues")
    if not isinstance(issues, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("code"), str) for item in issues
    ):
        raise ValueError("trial_input_issues_invalid")
    verified_count = source.get("verified_source_count")
    required_count = source.get("required_source_count")
    if (type(verified_count) is not int or type(required_count) is not int
            or verified_count < 0 or required_count < 1):
        raise ValueError("trial_input_source_counts_invalid")
    pins_verified = (
        source.get("source_pins_verified") is True
        and not issues
        and verified_count >= required_count
    )

    acknowledgement_paths = (deployment_identity_acknowledgement_receipt_path,
                             deployment_identity_acknowledgement_signature_path,
                             deployment_identity_acknowledgement_public_key_path,
                             deployment_identity_acknowledgement_trust_manifest_path)
    if any(acknowledgement_paths) and not all(acknowledgement_paths):
        raise ValueError("deployment_identity_acknowledgement_inputs_must_be_supplied_together")
    if deployment_identity_acknowledgement_registry_path is not None and not all(acknowledgement_paths):
        raise ValueError("deployment_identity_acknowledgement_registry_requires_verified_receipt_inputs")
    owner_acceptance_paths = (platform_owner_evidence_packet_path,
        platform_owner_evidence_acceptance_receipt_path, platform_owner_evidence_acceptance_signature_path,
        platform_owner_evidence_acceptance_public_key_path, platform_owner_evidence_acceptance_trust_manifest_path,
        platform_owner_evidence_acceptance_registry_path)
    if any(owner_acceptance_paths) and not all(owner_acceptance_paths):
        raise ValueError("platform_owner_evidence_acceptance_inputs_must_be_supplied_together")
    if any(owner_acceptance_paths) and not all(acknowledgement_paths):
        raise ValueError("platform_owner_evidence_acceptance_requires_deployment_identity_acknowledgement")
    if any(owner_acceptance_paths) and not platform_owner_evidence_acceptance_trust_manifest_sha256:
        raise ValueError("platform_owner_evidence_acceptance_trust_manifest_digest_required")
    owner_acceptance_checkpoint_paths = (
        platform_owner_evidence_acceptance_checkpoint_path,
        platform_owner_evidence_acceptance_checkpoint_signature_path,
        platform_owner_evidence_acceptance_checkpoint_public_key_path,
        platform_owner_evidence_acceptance_checkpoint_trust_manifest_path,
    )
    if any(owner_acceptance_paths) and (not all(owner_acceptance_checkpoint_paths)
            or not platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256
            or platform_owner_evidence_acceptance_runtime_pin_path is None):
        raise ValueError("platform_owner_evidence_acceptance_requires_checkpoint_and_runtime_pin")
    if any(owner_acceptance_checkpoint_paths) and not all(owner_acceptance_checkpoint_paths):
        raise ValueError("platform_owner_evidence_acceptance_checkpoint_inputs_must_be_supplied_together")
    if platform_owner_evidence_acceptance_trust_manifest_sha256 is not None and not all(owner_acceptance_paths):
        raise ValueError("platform_owner_evidence_acceptance_trust_pin_requires_receipt_inputs")
    owner_deployment_origin_paths = (platform_owner_acceptance_deployment_provenance_receipt_path,
        platform_owner_acceptance_deployment_provenance_signature_path,
        platform_owner_acceptance_deployment_provenance_public_key_path,
        platform_owner_acceptance_deployment_provenance_trust_manifest_path,
        platform_owner_acceptance_deployment_provenance_trust_manifest_sha256,
        platform_owner_acceptance_deployment_provenance_registry_path,
        platform_owner_acceptance_deployment_provenance_checkpoint_path,
        platform_owner_acceptance_deployment_provenance_checkpoint_signature_path,
        platform_owner_acceptance_deployment_provenance_checkpoint_public_key_path,
        platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_path,
        platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256,
        platform_owner_acceptance_deployment_origin_pin_path)
    if any(owner_deployment_origin_paths) and not all(owner_acceptance_paths):
        raise ValueError("platform_owner_acceptance_deployment_provenance_requires_acceptance_evidence")
    if any(owner_deployment_origin_paths) and not all(owner_deployment_origin_paths):
        raise ValueError("platform_owner_acceptance_deployment_provenance_inputs_must_be_supplied_together")
    if runtime_identity_acceptance_registry_path is not None and not all(acknowledgement_paths):
        raise ValueError("runtime_identity_acceptance_registry_requires_verified_acknowledgement")
    acceptance_checkpoint_paths = (
        runtime_identity_acceptance_checkpoint_path,
        runtime_identity_acceptance_checkpoint_signature_path,
        runtime_identity_acceptance_checkpoint_public_key_path,
        runtime_identity_acceptance_checkpoint_trust_manifest_path,
    )
    if any(acceptance_checkpoint_paths) and not all(acceptance_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_checkpoint_inputs_must_be_supplied_together")
    if any(acceptance_checkpoint_paths) and runtime_identity_acceptance_registry_path is None:
        raise ValueError("runtime_identity_acceptance_checkpoint_requires_registry")
    if runtime_identity_acceptance_checkpoint_trust_manifest_sha256 is not None and not all(acceptance_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_checkpoint_policy_pin_requires_checkpoint_inputs")
    if runtime_identity_acceptance_registry_pin_path is not None and not all(acceptance_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_runtime_pin_requires_verified_checkpoint_inputs")
    acceptance_recovery_paths = (
        runtime_identity_acceptance_recovery_receipt_path,
        runtime_identity_acceptance_recovery_signature_path,
        runtime_identity_acceptance_recovery_public_key_path,
        runtime_identity_acceptance_recovery_trust_manifest_path,
    )
    if any(acceptance_recovery_paths) and not all(acceptance_recovery_paths):
        raise ValueError("runtime_identity_acceptance_recovery_inputs_must_be_supplied_together")
    if any(acceptance_recovery_paths) and runtime_identity_acceptance_registry_pin_path is None:
        raise ValueError("runtime_identity_acceptance_recovery_review_requires_runtime_pin")
    if runtime_identity_acceptance_recovery_previous_pin_path is not None and not all(acceptance_recovery_paths):
        raise ValueError("runtime_identity_acceptance_recovery_previous_pin_requires_review_inputs")
    recovery_checkpoint_paths = (
        runtime_identity_acceptance_recovery_checkpoint_path,
        runtime_identity_acceptance_recovery_checkpoint_signature_path,
        runtime_identity_acceptance_recovery_checkpoint_public_key_path,
        runtime_identity_acceptance_recovery_checkpoint_trust_manifest_path,
    )
    if any(recovery_checkpoint_paths) and not all(recovery_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_checkpoint_inputs_must_be_supplied_together")
    if any(acceptance_recovery_paths) and (runtime_identity_acceptance_recovery_registry_path is None
                                          or not all(recovery_checkpoint_paths)
                                          or runtime_identity_acceptance_recovery_registry_pin_path is None):
        raise ValueError("runtime_identity_acceptance_recovery_requires_checkpointed_review_registry")
    recovery_provenance_paths = (
        runtime_identity_acceptance_recovery_provenance_receipt_path,
        runtime_identity_acceptance_recovery_provenance_signature_path,
        runtime_identity_acceptance_recovery_provenance_public_key_path,
        runtime_identity_acceptance_recovery_provenance_trust_manifest_path,
    )
    recovery_provenance_configuration_paths = (
        runtime_identity_acceptance_recovery_provenance_configuration_signature_path,
        runtime_identity_acceptance_recovery_provenance_configuration_public_key_path,
        runtime_identity_acceptance_recovery_provenance_configuration_trust_manifest_path,
    )
    if any(acceptance_recovery_paths) and (not all(recovery_provenance_paths)
                                           or not all(recovery_provenance_configuration_paths)):
        raise ValueError("runtime_identity_acceptance_recovery_requires_signed_deployment_provenance")
    if any(recovery_provenance_paths) and not all(recovery_provenance_paths):
        raise ValueError("runtime_identity_acceptance_recovery_provenance_inputs_must_be_supplied_together")
    if any(recovery_provenance_configuration_paths) and not all(recovery_provenance_configuration_paths):
        raise ValueError("runtime_identity_acceptance_recovery_provenance_configuration_inputs_must_be_supplied_together")
    recovery_provenance_checkpoint_paths = (
        runtime_identity_acceptance_recovery_provenance_checkpoint_path,
        runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path,
        runtime_identity_acceptance_recovery_provenance_checkpoint_public_key_path,
        runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_path,
    )
    if any(acceptance_recovery_paths) and (runtime_identity_acceptance_recovery_provenance_registry_path is None
                                           or not all(recovery_provenance_checkpoint_paths)
                                           or runtime_identity_acceptance_recovery_provenance_runtime_pin_path is None):
        raise ValueError("runtime_identity_acceptance_recovery_requires_checkpointed_provenance_registry")
    if any(recovery_provenance_checkpoint_paths) and not all(recovery_provenance_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_provenance_checkpoint_inputs_must_be_supplied_together")
    if runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_sha256 is not None and not all(recovery_provenance_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_provenance_checkpoint_pin_requires_checkpoint_inputs")
    if runtime_identity_acceptance_recovery_provenance_runtime_pin_path is not None and not all(recovery_provenance_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_provenance_runtime_pin_requires_checkpoint_inputs")
    if runtime_identity_acceptance_recovery_registry_path is not None and not all(recovery_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_registry_requires_signed_checkpoint")
    if runtime_identity_acceptance_recovery_checkpoint_trust_manifest_sha256 is not None and not all(recovery_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_checkpoint_policy_pin_requires_checkpoint_inputs")
    recovery_previous_checkpoint_paths = (
        runtime_identity_acceptance_recovery_previous_checkpoint_path,
        runtime_identity_acceptance_recovery_previous_checkpoint_signature_path,
        runtime_identity_acceptance_recovery_previous_checkpoint_public_key_path,
        runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_path,
    )
    if any(recovery_previous_checkpoint_paths) and not all(recovery_previous_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_predecessor_inputs_must_be_supplied_together")
    if runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_sha256 is not None and not all(recovery_previous_checkpoint_paths):
        raise ValueError("runtime_identity_acceptance_recovery_predecessor_pin_requires_checkpoint_inputs")
    checkpoint_paths = (deployment_identity_acknowledgement_checkpoint_path,
                        deployment_identity_acknowledgement_checkpoint_signature_path,
                        deployment_identity_acknowledgement_checkpoint_public_key_path)
    previous_checkpoint_paths = (deployment_identity_acknowledgement_previous_checkpoint_path,
                                 deployment_identity_acknowledgement_previous_checkpoint_signature_path,
                                 deployment_identity_acknowledgement_previous_checkpoint_public_key_path,
                                 deployment_identity_acknowledgement_previous_trust_manifest_path)
    previous_retention_paths = (deployment_identity_acknowledgement_previous_retention_receipt_path,
                                deployment_identity_acknowledgement_previous_retention_signature_path,
                                deployment_identity_acknowledgement_previous_retention_public_key_path,
                                deployment_identity_acknowledgement_previous_retention_trust_manifest_path)
    previous_latest_anchor_paths = (deployment_identity_checkpoint_previous_latest_anchor_receipt_path,
                                    deployment_identity_checkpoint_previous_latest_anchor_signature_path,
                                    deployment_identity_checkpoint_previous_latest_anchor_public_key_path,
                                    deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_path)
    latest_anchor_paths = (deployment_identity_checkpoint_latest_anchor_receipt_path,
                           deployment_identity_checkpoint_latest_anchor_signature_path,
                           deployment_identity_checkpoint_latest_anchor_public_key_path,
                           deployment_identity_checkpoint_latest_anchor_trust_manifest_path)
    pin_provenance_paths = (deployment_identity_checkpoint_pin_provenance_receipt_path,
                            deployment_identity_checkpoint_pin_provenance_signature_path,
                            deployment_identity_checkpoint_pin_provenance_public_key_path,
                            deployment_identity_checkpoint_pin_provenance_trust_manifest_path)
    retention_paths = (deployment_identity_acknowledgement_retention_receipt_path,
                       deployment_identity_acknowledgement_retention_signature_path,
                       deployment_identity_acknowledgement_retention_public_key_path,
                       deployment_identity_acknowledgement_retention_trust_manifest_path)
    if any(checkpoint_paths) and not all(checkpoint_paths):
        raise ValueError("deployment_acknowledgement_checkpoint_inputs_must_be_supplied_together")
    if any(previous_checkpoint_paths) and not all(previous_checkpoint_paths):
        raise ValueError("deployment_acknowledgement_predecessor_checkpoint_inputs_must_be_supplied_together")
    if deployment_identity_acknowledgement_previous_trust_manifest_sha256 is not None and not all(previous_checkpoint_paths):
        raise ValueError("deployment_acknowledgement_predecessor_pin_requires_checkpoint_inputs")
    if any(previous_checkpoint_paths) and not all(checkpoint_paths):
        raise ValueError("deployment_acknowledgement_predecessor_requires_current_checkpoint")
    if any(previous_retention_paths) and not all(previous_retention_paths):
        raise ValueError("deployment_acknowledgement_predecessor_retention_inputs_must_be_supplied_together")
    if deployment_identity_acknowledgement_previous_retention_trust_manifest_sha256 is not None and not all(previous_retention_paths):
        raise ValueError("deployment_acknowledgement_predecessor_retention_pin_requires_receipt_inputs")
    if any(latest_anchor_paths) and not all(latest_anchor_paths):
        raise ValueError("deployment_identity_checkpoint_latest_anchor_inputs_must_be_supplied_together")
    if any(pin_provenance_paths) and not all(pin_provenance_paths):
        raise ValueError("deployment_identity_checkpoint_pin_provenance_inputs_must_be_supplied_together")
    if any(latest_anchor_paths) and not all(pin_provenance_paths):
        raise ValueError("deployment_identity_checkpoint_pin_provenance_required")
    if any(pin_provenance_paths) and not all(latest_anchor_paths):
        raise ValueError("deployment_identity_checkpoint_pin_provenance_requires_latest_anchor")
    if any(pin_provenance_paths) and deployment_identity_checkpoint_pin_provenance_registry_path is None:
        raise ValueError("deployment_identity_checkpoint_pin_provenance_registry_required")
    configuration_cosignature_paths = (deployment_identity_checkpoint_pin_provenance_configuration_signature_path,
                                       deployment_identity_checkpoint_pin_provenance_configuration_public_key_path,
                                       deployment_identity_checkpoint_pin_provenance_configuration_trust_manifest_path)
    if any(pin_provenance_paths) and not all(configuration_cosignature_paths):
        raise ValueError("deployment_identity_checkpoint_pin_provenance_configuration_cosignature_required")
    if any(configuration_cosignature_paths) and not all(configuration_cosignature_paths):
        raise ValueError("deployment_identity_checkpoint_pin_provenance_configuration_inputs_must_be_supplied_together")
    if any(previous_latest_anchor_paths) and not all(previous_latest_anchor_paths):
        raise ValueError("deployment_identity_checkpoint_previous_latest_anchor_inputs_must_be_supplied_together")
    if deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_sha256 is not None and not all(previous_latest_anchor_paths):
        raise ValueError("deployment_identity_checkpoint_previous_latest_anchor_pin_requires_inputs")
    if any(previous_latest_anchor_paths) and not all(previous_checkpoint_paths):
        raise ValueError("deployment_identity_checkpoint_previous_latest_anchor_requires_previous_checkpoint")
    if deployment_identity_checkpoint_latest_anchor_trust_manifest_sha256 is not None and not all(latest_anchor_paths):
        raise ValueError("deployment_identity_checkpoint_latest_anchor_pin_requires_anchor_inputs")
    if any(latest_anchor_paths) and not all(checkpoint_paths):
        raise ValueError("deployment_identity_checkpoint_latest_anchor_requires_checkpoint")
    if any(latest_anchor_paths) and (not all(acknowledgement_paths) or deployment_identity_acknowledgement_registry_path is None):
        raise ValueError("deployment_identity_checkpoint_latest_anchor_requires_acknowledgement_registry")
    if any(previous_retention_paths) and not all(previous_checkpoint_paths):
        raise ValueError("deployment_acknowledgement_predecessor_retention_requires_predecessor_checkpoint")
    if deployment_identity_acknowledgement_retention_trust_manifest_sha256 is not None and not all(retention_paths):
        raise ValueError("deployment_acknowledgement_retention_pin_requires_receipt_inputs")
    if any(retention_paths) and not all(retention_paths):
        raise ValueError("deployment_acknowledgement_retention_inputs_must_be_supplied_together")
    if any(checkpoint_paths) and (not all(acknowledgement_paths) or deployment_identity_acknowledgement_registry_path is None):
        raise ValueError("deployment_acknowledgement_checkpoint_requires_receipt_and_registry")
    if any(retention_paths) and not all(checkpoint_paths):
        raise ValueError("deployment_acknowledgement_retention_requires_checkpoint_inputs")
    deployment_identity_acknowledgement = {"status": "not_provided", "receipt_sha256": None,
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
                                            "reviewer_id": None, "reviewed_at": None, "expires_at": None,
                                            "acknowledgement_current": False,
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
                                            "retention_status": "not_provided", "retention_renewal_status": "not_provided",
                                            "retention_receipt_sha256": None, "retention_until": None,
                                            "previous_retention_receipt_sha256": None, "previous_retention_until": None, "external_storage_independently_observed": False,
                                            "checkpoint_trust_manifest_origin_independently_verified": False,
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
            "latest_checkpoint_pin_provenance_configuration_authority_origin_independently_verified": False,
                                            "latest_checkpoint_pin_provenance_configuration_authority_owner": None,
                                            "latest_checkpoint_pin_provenance_configuration_authority_key_id": None,
                                            "latest_checkpoint_pin_provenance_configuration_trust_manifest_sha256": None,
                                            "latest_checkpoint_pin_provenance_configuration_policy_rotation_count": None,
                                            "latest_checkpoint_pin_provenance_configuration_authority_origin_independently_verified": False,
                                            "latest_checkpoint_pin_provenance_head_pin_origin_independently_verified": False,
                                            "latest_checkpoint_pin_provenance_origin_independently_verified": False,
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
                                            "platform_owner_acceptance_deployment_origin_independently_authenticated": False}
    if all(acknowledgement_paths):
        from scripts.verify_deployment_identity_configuration_acknowledgement import verify_acknowledgement
        from scripts.runtime_workload_identity import (
            AUDIENCE_ENV, ISSUER_ENV, JWKS_URL_ENV, load_runtime_workload_identity,
        )
        runtime_identity = load_runtime_workload_identity()
        acknowledgement = verify_acknowledgement(
            receipt_path=deployment_identity_acknowledgement_receipt_path,
            signature_path=deployment_identity_acknowledgement_signature_path,
            public_key_path=deployment_identity_acknowledgement_public_key_path,
            trust_manifest_path=deployment_identity_acknowledgement_trust_manifest_path,
            runtime_identity=runtime_identity,
            issuer=os.environ.get(ISSUER_ENV, "").strip(),
            jwks_url=os.environ.get(JWKS_URL_ENV, "").strip(),
            audience=os.environ.get(AUDIENCE_ENV, "").strip(),
            environment_id=os.environ.get("AETHERSTACK_ENVIRONMENT_ID", "").strip(),
        )
        deployment_identity_acknowledgement = {
            "status": acknowledgement["status"],
            "receipt_sha256": acknowledgement["receipt_sha256"],
            "runtime_identity_acceptance_receipt_sha256": acknowledgement["runtime_identity_acceptance_receipt_sha256"],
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
            "reviewer_id": acknowledgement["reviewer_id"],
            "reviewed_at": acknowledgement["reviewed_at"],
            "expires_at": acknowledgement["expires_at"],
            "acknowledgement_current": acknowledgement["acknowledgement_current"],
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
            "retention_status": "not_provided", "retention_renewal_status": "not_provided",
            "retention_receipt_sha256": None, "retention_until": None,
            "previous_retention_receipt_sha256": None, "previous_retention_until": None,
            "external_storage_independently_observed": False,
            "checkpoint_trust_manifest_origin_independently_verified": False,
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
        }
        if runtime_identity_acceptance_registry_path is not None:
            from scripts.runtime_identity_acceptance_registry import acknowledgement_head_status
            acceptance_head = acknowledgement_head_status(
                runtime_identity_acceptance_registry_path,
                environment_id=acknowledgement["environment_id"],
                receipt_sha256=acknowledgement["runtime_identity_acceptance_receipt_sha256"],
            )
            deployment_identity_acknowledgement.update({
                "runtime_identity_acceptance_registry_status": acceptance_head["status"],
                "runtime_identity_acceptance_registry_sha256": acceptance_head["registry_sha256"],
                "runtime_identity_acceptance_registry_sequence": acceptance_head["registry_sequence"],
                "runtime_identity_acceptance_registry_head_receipt_sha256": acceptance_head["head_receipt_sha256"],
                "runtime_identity_acceptance_matches_current_head": acceptance_head["matches_current_head"],
            })
        if all(acceptance_checkpoint_paths):
            from scripts.runtime_identity_acceptance_registry_checkpoint import (
                verify_acceptance_checkpoint, verify_runtime_pin,
            )
            acceptance_checkpoint = verify_acceptance_checkpoint(
                registry_path=runtime_identity_acceptance_registry_path,
                checkpoint_path=runtime_identity_acceptance_checkpoint_path,
                signature_path=runtime_identity_acceptance_checkpoint_signature_path,
                public_key_path=runtime_identity_acceptance_checkpoint_public_key_path,
                trust_manifest_path=runtime_identity_acceptance_checkpoint_trust_manifest_path,
                trust_manifest_sha256=(runtime_identity_acceptance_checkpoint_trust_manifest_sha256
                                       or runtime_identity.deployment_trust_manifest_sha256),
                environment_id=acknowledgement["environment_id"],
            )
            deployment_identity_acknowledgement.update({
                "runtime_identity_acceptance_checkpoint_status": acceptance_checkpoint["status"],
                "runtime_identity_acceptance_checkpoint_sha256": acceptance_checkpoint["checkpoint_sha256"],
                "runtime_identity_acceptance_checkpoint_sequence": acceptance_checkpoint["checkpoint_sequence"],
                "runtime_identity_acceptance_checkpoint_succession_status": acceptance_checkpoint["checkpoint_succession_status"],
            })
            recovery_report = None
            if all(acceptance_recovery_paths):
                from scripts.runtime_identity_acceptance_pin_recovery import verify_recovery_receipt
                recovery_report = verify_recovery_receipt(
                    receipt_path=runtime_identity_acceptance_recovery_receipt_path,
                    signature_path=runtime_identity_acceptance_recovery_signature_path,
                    public_key_path=runtime_identity_acceptance_recovery_public_key_path,
                    trust_manifest_path=runtime_identity_acceptance_recovery_trust_manifest_path,
                    trust_manifest_sha256=(runtime_identity_acceptance_recovery_trust_manifest_sha256
                                           or runtime_identity.deployment_trust_manifest_sha256),
                    checkpoint_report=acceptance_checkpoint,
                    environment_id=acknowledgement["environment_id"],
                    previous_pin_path=runtime_identity_acceptance_recovery_previous_pin_path,
                )
                from scripts.runtime_identity_acceptance_pin_recovery_registry_checkpoint import verify_recovery_checkpoint
                recovery_checkpoint = verify_recovery_checkpoint(
                    registry_path=runtime_identity_acceptance_recovery_registry_path,
                    checkpoint_path=runtime_identity_acceptance_recovery_checkpoint_path,
                    signature_path=runtime_identity_acceptance_recovery_checkpoint_signature_path,
                    public_key_path=runtime_identity_acceptance_recovery_checkpoint_public_key_path,
                    trust_manifest_path=runtime_identity_acceptance_recovery_checkpoint_trust_manifest_path,
                    trust_manifest_sha256=(runtime_identity_acceptance_recovery_checkpoint_trust_manifest_sha256
                                           or runtime_identity.deployment_trust_manifest_sha256),
                    environment_id=acknowledgement["environment_id"],
                    previous_checkpoint_path=runtime_identity_acceptance_recovery_previous_checkpoint_path,
                    previous_signature_path=runtime_identity_acceptance_recovery_previous_checkpoint_signature_path,
                    previous_public_key_path=runtime_identity_acceptance_recovery_previous_checkpoint_public_key_path,
                    previous_trust_manifest_path=runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_path,
                    previous_trust_manifest_sha256=runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_sha256,
                )
                if (recovery_checkpoint["recovery_review_receipt_sha256"] != recovery_report["receipt_sha256"]
                        or recovery_checkpoint["recovery_review_decision"] != "authorize"
                        or recovery_checkpoint["current_recovery_authorized"] is not True
                        or recovery_checkpoint["recovery_review_reviewer_id"] != recovery_report["reviewer_id"]
                        or recovery_checkpoint["recovery_review_expires_at"] != recovery_report["expires_at"]):
                    raise ValueError("runtime_identity_acceptance_recovery_is_not_current_authorized_head")
                from scripts.runtime_identity_acceptance_pin_recovery_registry_checkpoint import verify_recovery_registry_pin
                recovery_pin = verify_recovery_registry_pin(
                    runtime_identity_acceptance_recovery_registry_pin_path,
                    runtime_identity_acceptance_recovery_registry_path,
                    runtime_identity_acceptance_recovery_checkpoint_path,
                    runtime_identity_acceptance_recovery_checkpoint_signature_path,
                    recovery_checkpoint,
                    environment_id=acknowledgement["environment_id"],
                )
                from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance import verify_provenance
                recovery_pin_provenance = verify_provenance(
                    receipt_path=runtime_identity_acceptance_recovery_provenance_receipt_path,
                    signature_path=runtime_identity_acceptance_recovery_provenance_signature_path,
                    public_key_path=runtime_identity_acceptance_recovery_provenance_public_key_path,
                    trust_manifest_path=runtime_identity_acceptance_recovery_provenance_trust_manifest_path,
                    trust_manifest_sha256=runtime_identity.deployment_trust_manifest_sha256,
                    configuration_signature_path=runtime_identity_acceptance_recovery_provenance_configuration_signature_path,
                    configuration_public_key_path=runtime_identity_acceptance_recovery_provenance_configuration_public_key_path,
                    configuration_trust_manifest_path=runtime_identity_acceptance_recovery_provenance_configuration_trust_manifest_path,
                    runtime_identity=runtime_identity, pin_report=recovery_pin,
                )
                from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance_registry import verify_provenance_checkpoint
                provenance_checkpoint = verify_provenance_checkpoint(
                    registry_path=runtime_identity_acceptance_recovery_provenance_registry_path,
                    checkpoint_path=runtime_identity_acceptance_recovery_provenance_checkpoint_path,
                    signature_path=runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path,
                    public_key_path=runtime_identity_acceptance_recovery_provenance_checkpoint_public_key_path,
                    trust_manifest_path=runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_path,
                    trust_manifest_sha256=(runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_sha256
                                           or runtime_identity.deployment_trust_manifest_sha256),
                )
                if (provenance_checkpoint["head_receipt_sha256"] != recovery_pin_provenance["receipt_sha256"]
                        or provenance_checkpoint["head_decision"] != "authorize"
                        or provenance_checkpoint["current_authorized"] is not True):
                    raise ValueError("runtime_identity_acceptance_recovery_provenance_is_not_current_authorized_head")
                from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance_checkpoint import verify_provenance_runtime_pin
                provenance_runtime_pin = verify_provenance_runtime_pin(
                    runtime_identity_acceptance_recovery_provenance_runtime_pin_path,
                    runtime_identity_acceptance_recovery_provenance_registry_path,
                    runtime_identity_acceptance_recovery_provenance_checkpoint_path,
                    runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path,
                    provenance_checkpoint, environment_id=acknowledgement["environment_id"])
                deployment_identity_acknowledgement.update({
                    "runtime_identity_acceptance_recovery_status": recovery_report["status"],
                    "runtime_identity_acceptance_recovery_receipt_sha256": recovery_report["receipt_sha256"],
                    "runtime_identity_acceptance_recovery_reviewer_id": recovery_report["reviewer_id"],
                    "runtime_identity_acceptance_recovery_reason": recovery_report["recovery_reason"],
                    "runtime_identity_acceptance_recovery_registry_status": "verified_current",
                    "runtime_identity_acceptance_recovery_registry_pin_status": recovery_pin["status"],
                    "runtime_identity_acceptance_recovery_registry_pin_sha256": recovery_pin["pin_sha256"],
                    "runtime_identity_acceptance_recovery_registry_pin_expires_at": recovery_pin["expires_at"],
                    "runtime_identity_acceptance_recovery_registry_read_only_runtime_verified": recovery_pin["registry_read_only_runtime_verified"],
                    "runtime_identity_acceptance_recovery_checkpoint_read_only_runtime_verified": recovery_pin["checkpoint_read_only_runtime_verified"],
                    "runtime_identity_acceptance_recovery_checkpoint_signature_read_only_runtime_verified": recovery_pin["checkpoint_signature_read_only_runtime_verified"],
                    "runtime_identity_acceptance_recovery_registry_pin_origin_independently_authenticated": recovery_pin["pin_origin_independently_authenticated"],
                    "runtime_identity_acceptance_recovery_provenance_status": recovery_pin_provenance["status"],
                    "runtime_identity_acceptance_recovery_provenance_receipt_sha256": recovery_pin_provenance["receipt_sha256"],
                    "runtime_identity_acceptance_recovery_provenance_reviewer_id": recovery_pin_provenance["reviewer_id"],
                    "runtime_identity_acceptance_recovery_provenance_expires_at": recovery_pin_provenance["expires_at"],
                    "runtime_identity_acceptance_recovery_provenance_configuration_authority_owner": recovery_pin_provenance["configuration_authority_owner"],
                    "runtime_identity_acceptance_recovery_provenance_deployment_binding_verified": recovery_pin_provenance["deployment_binding_verified"],
                    "runtime_identity_acceptance_recovery_provenance_configuration_signature_verified": recovery_pin_provenance["configuration_signature_verified"],
                    "runtime_identity_acceptance_recovery_provenance_origin_independently_authenticated": recovery_pin_provenance["origin_independently_authenticated"],
                    "runtime_identity_acceptance_recovery_provenance_registry_status": "verified_current",
                    "runtime_identity_acceptance_recovery_provenance_registry_sha256": provenance_checkpoint["registry_sha256"],
                    "runtime_identity_acceptance_recovery_provenance_registry_head_sequence": provenance_checkpoint["head_sequence"],
                    "runtime_identity_acceptance_recovery_provenance_registry_head_receipt_sha256": provenance_checkpoint["head_receipt_sha256"],
                    "runtime_identity_acceptance_recovery_provenance_registry_head_decision": provenance_checkpoint["head_decision"],
                    "runtime_identity_acceptance_recovery_provenance_registry_head_current": provenance_checkpoint["current_authorized"],
                    "runtime_identity_acceptance_recovery_provenance_checkpoint_sha256": provenance_checkpoint["checkpoint_sha256"],
                    "runtime_identity_acceptance_recovery_provenance_checkpoint_sequence": provenance_checkpoint["checkpoint_sequence"],
                    "runtime_identity_acceptance_recovery_provenance_runtime_pin_status": provenance_runtime_pin["status"],
                    "runtime_identity_acceptance_recovery_provenance_runtime_pin_sha256": provenance_runtime_pin["pin_sha256"],
                    "runtime_identity_acceptance_recovery_provenance_runtime_pin_expires_at": provenance_runtime_pin["expires_at"],
                    "runtime_identity_acceptance_recovery_provenance_runtime_pin_read_only_verified": all((
                        provenance_runtime_pin["registry_read_only_runtime_verified"],
                        provenance_runtime_pin["checkpoint_read_only_runtime_verified"],
                        provenance_runtime_pin["checkpoint_signature_read_only_runtime_verified"])),
                    "runtime_identity_acceptance_recovery_provenance_runtime_pin_origin_independently_authenticated": provenance_runtime_pin["pin_origin_independently_authenticated"],
                    "runtime_identity_acceptance_recovery_registry_sha256": recovery_checkpoint["registry_sha256"],
                    "runtime_identity_acceptance_recovery_head_sequence": recovery_checkpoint["recovery_review_sequence"],
                    "runtime_identity_acceptance_recovery_head_reviewer_id": recovery_checkpoint["recovery_review_reviewer_id"],
                    "runtime_identity_acceptance_recovery_head_expires_at": recovery_checkpoint["recovery_review_expires_at"],
                    "runtime_identity_acceptance_recovery_head_status": recovery_checkpoint["recovery_review_status"],
                    "runtime_identity_acceptance_recovery_head_receipt_sha256": recovery_checkpoint["recovery_review_receipt_sha256"],
                    "runtime_identity_acceptance_recovery_head_decision": recovery_checkpoint["recovery_review_decision"],
                    "runtime_identity_acceptance_recovery_checkpoint_sha256": recovery_checkpoint["checkpoint_sha256"],
                    "runtime_identity_acceptance_recovery_checkpoint_sequence": recovery_checkpoint["checkpoint_sequence"],
                    "runtime_identity_acceptance_recovery_checkpoint_succession_status": recovery_checkpoint["checkpoint_succession_status"],
                })
            if runtime_identity_acceptance_registry_pin_path is not None:
                pin_report = verify_runtime_pin(
                    runtime_identity_acceptance_registry_pin_path,
                    runtime_identity_acceptance_registry_path,
                    acceptance_checkpoint,
                    environment_id=acknowledgement["environment_id"],
                    recovery_report=recovery_report,
                )
                deployment_identity_acknowledgement.update({
                    "runtime_identity_acceptance_runtime_pin_status": pin_report["status"],
                    "runtime_identity_acceptance_runtime_pin_sha256": pin_report["pin_sha256"],
                    "runtime_identity_acceptance_runtime_pin_expires_at": pin_report["expires_at"],
                    "runtime_identity_acceptance_registry_read_only_runtime_verified": pin_report["registry_read_only_runtime_verified"],
                })
        if deployment_identity_acknowledgement_registry_path is not None:
            from scripts.deployment_identity_acknowledgement_registry import reconcile_acknowledgement
            chain = reconcile_acknowledgement(
                deployment_identity_acknowledgement_registry_path,
                environment_id=acknowledgement["environment_id"],
                receipt_sha256=acknowledgement["receipt_sha256"],
            )
            deployment_identity_acknowledgement.update({
                "registry_status": chain["status"], "registry_sha256": chain["registry_sha256"],
                "registry_entry_count": chain["entry_count"], "latest_sequence": chain["latest_sequence"],
                "latest_receipt_sha256": chain["latest_receipt_sha256"],
                "registry_checkpoint_verified": chain["registry_checkpoint_verified"],
            })
            if all(checkpoint_paths):
                from scripts.verify_deployment_identity_acknowledgement_checkpoint import verify_acknowledgement_checkpoint
                checkpoint_report = verify_acknowledgement_checkpoint(
                    registry_path=deployment_identity_acknowledgement_registry_path,
                    checkpoint_path=deployment_identity_acknowledgement_checkpoint_path,
                    checkpoint_signature_path=deployment_identity_acknowledgement_checkpoint_signature_path,
                    checkpoint_public_key_path=deployment_identity_acknowledgement_checkpoint_public_key_path,
                    trust_manifest_path=deployment_identity_acknowledgement_trust_manifest_path,
                    trust_manifest_sha256=runtime_identity.deployment_trust_manifest_sha256,
                    environment_id=acknowledgement["environment_id"],
                    acknowledgement_receipt_sha256=acknowledgement["receipt_sha256"],
                    previous_checkpoint_path=deployment_identity_acknowledgement_previous_checkpoint_path,
                    previous_checkpoint_signature_path=deployment_identity_acknowledgement_previous_checkpoint_signature_path,
                    previous_checkpoint_public_key_path=deployment_identity_acknowledgement_previous_checkpoint_public_key_path,
                    previous_trust_manifest_path=deployment_identity_acknowledgement_previous_trust_manifest_path,
                    previous_trust_manifest_sha256=deployment_identity_acknowledgement_previous_trust_manifest_sha256,
                    retention_receipt_path=deployment_identity_acknowledgement_retention_receipt_path,
                    retention_signature_path=deployment_identity_acknowledgement_retention_signature_path,
                    retention_public_key_path=deployment_identity_acknowledgement_retention_public_key_path,
                    retention_trust_manifest_path=deployment_identity_acknowledgement_retention_trust_manifest_path,
                    retention_trust_manifest_sha256=deployment_identity_acknowledgement_retention_trust_manifest_sha256,
                    previous_retention_receipt_path=deployment_identity_acknowledgement_previous_retention_receipt_path,
                    previous_retention_signature_path=deployment_identity_acknowledgement_previous_retention_signature_path,
                    previous_retention_public_key_path=deployment_identity_acknowledgement_previous_retention_public_key_path,
                    previous_retention_trust_manifest_path=deployment_identity_acknowledgement_previous_retention_trust_manifest_path,
                    previous_retention_trust_manifest_sha256=deployment_identity_acknowledgement_previous_retention_trust_manifest_sha256,
                )
                deployment_identity_acknowledgement.update({
                    **checkpoint_report,
                    "registry_checkpoint_verified": True,
                })
                if all(latest_anchor_paths):
                    from scripts.deployment_identity_checkpoint_latest_anchor import verify_anchor
                    anchor_report = verify_anchor(
                        deployment_identity_checkpoint_latest_anchor_receipt_path,
                        deployment_identity_checkpoint_latest_anchor_signature_path,
                        deployment_identity_checkpoint_latest_anchor_public_key_path,
                        deployment_identity_checkpoint_latest_anchor_trust_manifest_path,
                        deployment_identity_checkpoint_latest_anchor_trust_manifest_sha256 or runtime_identity.deployment_trust_manifest_sha256,
                        checkpoint_path=deployment_identity_acknowledgement_checkpoint_path,
                        checkpoint_signature_path=deployment_identity_acknowledgement_checkpoint_signature_path,
                        checkpoint_public_key_path=deployment_identity_acknowledgement_checkpoint_public_key_path,
                        registry_path=deployment_identity_acknowledgement_registry_path,
                        checkpoint_trust_manifest_path=deployment_identity_acknowledgement_trust_manifest_path,
                        checkpoint_trust_manifest_sha256=runtime_identity.deployment_trust_manifest_sha256,
                        previous_anchor_receipt_path=deployment_identity_checkpoint_previous_latest_anchor_receipt_path,
                        previous_anchor_signature_path=deployment_identity_checkpoint_previous_latest_anchor_signature_path,
                        previous_anchor_public_key_path=deployment_identity_checkpoint_previous_latest_anchor_public_key_path,
                        previous_anchor_trust_manifest_path=deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_path,
                        previous_anchor_trust_manifest_sha256=deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_sha256,
                        previous_checkpoint_path=deployment_identity_acknowledgement_previous_checkpoint_path,
                        previous_checkpoint_signature_path=deployment_identity_acknowledgement_previous_checkpoint_signature_path,
                        previous_checkpoint_public_key_path=deployment_identity_acknowledgement_previous_checkpoint_public_key_path,
                        previous_checkpoint_trust_manifest_path=deployment_identity_acknowledgement_previous_trust_manifest_path,
                        previous_checkpoint_trust_manifest_sha256=deployment_identity_acknowledgement_previous_trust_manifest_sha256,
                    )
                    from scripts.verify_latest_checkpoint_anchor_runtime_pin import PIN_FILE_ENV, verify_pin_file
                    pin_path_text = os.environ.get(PIN_FILE_ENV, "").strip()
                    if not pin_path_text:
                        raise ValueError("latest_checkpoint_anchor_runtime_pin_required")
                    anchor_pin_report = verify_pin_file(
                        Path(pin_path_text), anchor_sequence=anchor_report["anchor_sequence"],
                        anchor_receipt_sha256=anchor_report["anchor_receipt_sha256"],
                    )
                    from scripts.deployment_identity_checkpoint_pin_provenance import verify_attestation
                    pin_provenance = verify_attestation(
                        receipt_path=deployment_identity_checkpoint_pin_provenance_receipt_path,
                        signature_path=deployment_identity_checkpoint_pin_provenance_signature_path,
                        public_key_path=deployment_identity_checkpoint_pin_provenance_public_key_path,
                        trust_manifest_path=deployment_identity_checkpoint_pin_provenance_trust_manifest_path,
                        pin_file_path=Path(pin_path_text), runtime_identity=runtime_identity,
                        expected_trust_manifest_sha256=runtime_identity.deployment_trust_manifest_sha256,
                        configuration_signature_path=deployment_identity_checkpoint_pin_provenance_configuration_signature_path,
                        configuration_public_key_path=deployment_identity_checkpoint_pin_provenance_configuration_public_key_path,
                        configuration_trust_manifest_path=deployment_identity_checkpoint_pin_provenance_configuration_trust_manifest_path,
                        provenance_registry_path=deployment_identity_checkpoint_pin_provenance_registry_path,
                    )
                    deployment_identity_acknowledgement.update({
                        "latest_checkpoint_anchor_status": anchor_report["freshness_status"],
                        "latest_checkpoint_anchor_receipt_sha256": anchor_report["anchor_receipt_sha256"],
                        "latest_checkpoint_anchor_sequence": anchor_report["anchor_sequence"],
                        "latest_checkpoint_anchor_succession_status": anchor_report["succession_status"],
                        "previous_latest_checkpoint_anchor_receipt_sha256": anchor_report["previous_anchor_receipt_sha256"],
                        "previous_latest_checkpoint_anchor_sequence": anchor_report["previous_anchor_sequence"],
                        "latest_checkpoint_anchor_valid_until": anchor_report["valid_until"],
                        "latest_checkpoint_anchor_window_seconds": anchor_report["validity_window_seconds"],
                        "latest_checkpoint_claim_authenticated": anchor_report["latest_checkpoint_claim_authenticated"],
                        "latest_checkpoint_anchor_origin_independently_verified": False,
                        "latest_checkpoint_anchor_pin_status": anchor_pin_report["status"],
                        "latest_checkpoint_anchor_pin_file_sha256": anchor_pin_report["pin_file_sha256"],
                        "latest_checkpoint_anchor_pin_expires_at": anchor_pin_report["expires_at"],
                        "latest_checkpoint_anchor_pin_origin_independently_verified": False,
                        "latest_checkpoint_pin_provenance_status": pin_provenance["status"],
                        "latest_checkpoint_pin_provenance_sha256": pin_provenance["attestation_sha256"],
                        "latest_checkpoint_pin_provenance_reviewer_id": pin_provenance["reviewer_id"],
                        "latest_checkpoint_pin_provenance_expires_at": pin_provenance["expires_at"],
                        "latest_checkpoint_pin_provenance_registry_sha256": pin_provenance["registry_sha256"],
                        "latest_checkpoint_pin_provenance_registry_sequence": pin_provenance["registry_sequence"],
                        "latest_checkpoint_pin_provenance_head_pin_sha256": pin_provenance["registry_head_pin_file_sha256"],
                        "latest_checkpoint_pin_provenance_head_pin_expires_at": pin_provenance["registry_head_pin_expires_at"],
                        "latest_checkpoint_pin_provenance_registry_path": pin_provenance["registry_runtime_path"],
                        "latest_checkpoint_pin_provenance_registry_mountpoint": pin_provenance["registry_runtime_mountpoint"],
                        "latest_checkpoint_pin_provenance_head_pin_mountpoint": pin_provenance["registry_head_pin_runtime_mountpoint"],
                        "latest_checkpoint_pin_provenance_registry_read_only_runtime_verified": pin_provenance["registry_read_only_runtime_verified"],
                        "latest_checkpoint_pin_provenance_source_configuration_verified": pin_provenance["reviewed_provenance_source_configuration_verified"],
                        "latest_checkpoint_pin_provenance_configuration_authority_owner": pin_provenance["configuration_authority_owner"],
                        "latest_checkpoint_pin_provenance_configuration_authority_key_id": pin_provenance["configuration_authority_key_id"],
                        "latest_checkpoint_pin_provenance_configuration_trust_manifest_sha256": pin_provenance["configuration_authority_trust_manifest_sha256"],
                        "latest_checkpoint_pin_provenance_configuration_policy_rotation_count": pin_provenance["configuration_policy_rotation_count"],
                        "latest_checkpoint_pin_provenance_configuration_authority_origin_independently_verified": False,
                        "latest_checkpoint_pin_provenance_head_pin_origin_independently_verified": False,
                        "latest_checkpoint_pin_provenance_origin_independently_verified": False,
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
                        "platform_owner_evidence_acceptance_current_head": False,
                        "platform_owner_evidence_acceptance_origin_independently_authenticated": False,
                    })

    outcome_summary = {
        "status": "not_provided",
        "evidence_status": None,
        "prediction_check_eligible": False,
        "registered_gates_clear": False,
        "executor_key_rotation_status": source.get("executor_key_rotation_status", "not_declared"),
        "report_sha256": None,
    }
    if outcome_path is not None:
        outcome, outcome_digest = _read_report(outcome_path)
        if outcome.get("schema") != "aetherstack.decision-outcome-preflight/1":
            raise ValueError("decision_outcome_preflight_schema_invalid")
        if outcome.get("preflight_only") is not True or outcome.get("record_written") is not False:
            raise ValueError("decision_outcome_report_side_effect_flags_invalid")
        if any(outcome.get(field) is not False for field in ("data_rights_verified", "held_out_execution_authorized")):
            raise ValueError("decision_outcome_report_must_keep_authorization_closed")
        evidence_status = outcome.get("evidence_status")
        if evidence_status not in {"measured", "modeled", "synthetic"}:
            raise ValueError("decision_outcome_evidence_status_invalid")
        outcome_summary = {
            "status": outcome.get("status") if outcome.get("status") in {
                "blocked", "mechanics_only", "not_measured", "preflight_complete", "gates_not_clear",
            } else "incomplete",
            "evidence_status": evidence_status,
            "prediction_check_eligible": outcome.get("prediction_check_eligible") is True,
            "registered_gates_clear": outcome.get("all_registered_gates_clear") is True,
            "executor_key_rotation_status": outcome.get(
                "executor_key_rotation_status", source.get("executor_key_rotation_status", "not_declared")
            ),
            "report_sha256": outcome_digest,
        }

    feedback_paths = (trial_input_manifest_path, outcome_evidence_path,
                      review_packet_before_path, review_packet_after_path)
    recommendation_feedback = {
        "status": "not_provided",
        "package_sha256": None,
        "recommendation_effect": None,
        "executor_key_rotation_status": source.get("executor_key_rotation_status", "not_declared"),
        "review_basis_link_verified": False,
        "assessment": None,
        "deployment_pin_provenance_status": "not_provided",
        "deployment_pin_provenance_verified": False,
        "deployment_trust_manifest_origin_independently_verified": False,
        "causal_interpretation": False,
        "record_independence_verified": False,
        "policy_authorization_granted": False,
        "recommendation_change_is_deployment_approval": False,
    }
    if recommendation_feedback_package_path is not None:
        if outcome_path is None or any(path is None for path in feedback_paths):
            raise ValueError("recommendation_feedback_requires_all_source_evidence")
        from scripts.verify_recommendation_feedback_package import verify_package
        verification = verify_package(
            package_path=recommendation_feedback_package_path,
            trial_input_manifest_path=trial_input_manifest_path,
            source_preflight_path=source_path,
            outcome_preflight_path=outcome_path,
            outcome_evidence_path=outcome_evidence_path,
            review_packet_before_path=review_packet_before_path,
            review_packet_after_path=review_packet_after_path,
            preflight_trust_manifest_path=preflight_trust_manifest_path,
            preflight_pin_approval_receipt_path=preflight_pin_approval_receipt_path,
            preflight_pin_approval_signature_path=preflight_pin_approval_signature_path,
            preflight_pin_approval_public_key_path=preflight_pin_approval_public_key_path,
            preflight_pin_approval_trust_manifest_path=preflight_pin_approval_trust_manifest_path,
            preflight_trust_manifest_rollover_packet_path=preflight_trust_manifest_rollover_packet_path,
            source_preflight_signature_path=source_preflight_signature_path,
            source_preflight_signer_public_key_path=source_preflight_signer_public_key_path,
            outcome_preflight_signature_path=outcome_preflight_signature_path,
            outcome_preflight_signer_public_key_path=outcome_preflight_signer_public_key_path,
            deployment_pin_provenance_receipt_path=deployment_pin_provenance_receipt_path,
            deployment_pin_provenance_signature_path=deployment_pin_provenance_signature_path,
            deployment_pin_provenance_public_key_path=deployment_pin_provenance_public_key_path,
            deployment_pin_provenance_trust_manifest_path=deployment_pin_provenance_trust_manifest_path,
        )
        package, _ = _read_report(recommendation_feedback_package_path)
        recommendation_feedback = {
            "status": verification["status"],
            "package_sha256": verification["package_sha256"],
            "recommendation_effect": package["operator_feedback"]["recommendation_effect"],
            "executor_key_rotation_status": package["outcome"]["executor_key_rotation_status"],
            "review_basis_link_verified": package["review_packet_linkage"]["review_basis_link_verified"],
            "assessment": package["recommendation"],
            "deployment_pin_provenance_status": "verified" if verification["deployment_pin_provenance_verified"] else "not_provided",
            "deployment_pin_provenance_verified": verification["deployment_pin_provenance_verified"],
            "deployment_trust_manifest_origin_independently_verified": False,
            "causal_interpretation": False,
            "record_independence_verified": False,
            "policy_authorization_granted": False,
            "recommendation_change_is_deployment_approval": False,
        }

    if all(owner_acceptance_paths):
        from scripts.platform_owner_evidence_acceptance import current_status, verify_receipt
        from scripts.platform_owner_evidence_acceptance_checkpoint import verify_registry_checkpoint, verify_runtime_pin
        owner_acceptance = verify_receipt(
            packet_path=platform_owner_evidence_packet_path,
            receipt_path=platform_owner_evidence_acceptance_receipt_path,
            signature_path=platform_owner_evidence_acceptance_signature_path,
            public_key_path=platform_owner_evidence_acceptance_public_key_path,
            trust_manifest_path=platform_owner_evidence_acceptance_trust_manifest_path,
            trust_manifest_sha256=platform_owner_evidence_acceptance_trust_manifest_sha256,
            environment_id=acknowledgement["environment_id"],
        )
        owner_checkpoint = verify_registry_checkpoint(
            registry_path=platform_owner_evidence_acceptance_registry_path,
            checkpoint_path=platform_owner_evidence_acceptance_checkpoint_path,
            signature_path=platform_owner_evidence_acceptance_checkpoint_signature_path,
            public_key_path=platform_owner_evidence_acceptance_checkpoint_public_key_path,
            trust_manifest_path=platform_owner_evidence_acceptance_checkpoint_trust_manifest_path,
            trust_manifest_sha256=platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256,
            environment_id=acknowledgement["environment_id"],
        )
        owner_runtime_pin = verify_runtime_pin(
            pin_path=platform_owner_evidence_acceptance_runtime_pin_path,
            registry_path=platform_owner_evidence_acceptance_registry_path,
            checkpoint_path=platform_owner_evidence_acceptance_checkpoint_path,
            signature_path=platform_owner_evidence_acceptance_checkpoint_signature_path,
            checkpoint_report=owner_checkpoint, environment_id=acknowledgement["environment_id"],
        )
        origin_paths = (platform_owner_acceptance_deployment_provenance_receipt_path,
            platform_owner_acceptance_deployment_provenance_signature_path,
            platform_owner_acceptance_deployment_provenance_public_key_path,
            platform_owner_acceptance_deployment_provenance_trust_manifest_path,
            platform_owner_acceptance_deployment_provenance_trust_manifest_sha256,
            platform_owner_acceptance_deployment_provenance_registry_path,
            platform_owner_acceptance_deployment_provenance_checkpoint_path,
            platform_owner_acceptance_deployment_provenance_checkpoint_signature_path,
            platform_owner_acceptance_deployment_provenance_checkpoint_public_key_path,
            platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_path,
            platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256,
            platform_owner_acceptance_deployment_origin_pin_path)
        deployment_origin = {"status": "not_provided", "attestation_sha256": None,
            "trust_manifest_sha256": None, "registry_sha256": None, "registry_sequence": None,
            "registry_read_only_verified": False, "registry_mountpoint": None,
            "decision": None, "pin_sha256": None, "expires_at": None,
            "origin_independently_authenticated": False, "read_only_verified": False}
        if any(item is not None for item in origin_paths):
            if not all(item is not None for item in origin_paths):
                raise ValueError("platform_owner_acceptance_deployment_provenance_inputs_incomplete")
            from scripts.platform_owner_acceptance_deployment_provenance import (verify_attestation,
                verify_provenance_checkpoint, verify_runtime_pin as verify_origin_pin)
            deployment_origin = verify_attestation(
                receipt_path=platform_owner_acceptance_deployment_provenance_receipt_path,
                signature_path=platform_owner_acceptance_deployment_provenance_signature_path,
                public_key_path=platform_owner_acceptance_deployment_provenance_public_key_path,
                trust_manifest_path=platform_owner_acceptance_deployment_provenance_trust_manifest_path,
                trust_manifest_sha256=platform_owner_acceptance_deployment_provenance_trust_manifest_sha256,
                expected_environment_id=acknowledgement["environment_id"],
                expected_workload_identity=runtime_identity.workload_identity,
                expected_deployment_revision=runtime_identity.deployment_revision,
                checkpoint_trust_manifest_sha256=platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256,
                registry_path=platform_owner_evidence_acceptance_registry_path,
                checkpoint_path=platform_owner_evidence_acceptance_checkpoint_path,
                checkpoint_signature_path=platform_owner_evidence_acceptance_checkpoint_signature_path,
                runtime_pin_path=platform_owner_evidence_acceptance_runtime_pin_path,
                checkpoint_trust_manifest_path=platform_owner_evidence_acceptance_checkpoint_trust_manifest_path,
                provenance_registry_path=platform_owner_acceptance_deployment_provenance_registry_path)
            deployment_origin_checkpoint = verify_provenance_checkpoint(
                registry_path=platform_owner_acceptance_deployment_provenance_registry_path,
                checkpoint_path=platform_owner_acceptance_deployment_provenance_checkpoint_path,
                signature_path=platform_owner_acceptance_deployment_provenance_checkpoint_signature_path,
                public_key_path=platform_owner_acceptance_deployment_provenance_checkpoint_public_key_path,
                trust_manifest_path=platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_path,
                trust_manifest_sha256=platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256,
                environment_id=acknowledgement["environment_id"], provenance_report=deployment_origin)
            origin_pin = verify_origin_pin(pin_path=platform_owner_acceptance_deployment_origin_pin_path,
                attestation_report=deployment_origin, checkpoint_report=deployment_origin_checkpoint)
            deployment_origin.update({"status": origin_pin["status"], "pin_sha256": origin_pin["pin_sha256"],
                "expires_at": origin_pin["expires_at"], "read_only_verified": origin_pin["read_only_verified"]})
        owner_state = current_status(platform_owner_evidence_acceptance_registry_path, owner_acceptance)
        if owner_state["current"] and owner_state["head_decision"] == "accept":
            owner_state["status"] = "accepted_current"
        elif owner_state["current"] and owner_state["head_decision"] == "revoke":
            owner_state["status"] = "revoked_current"
        deployment_identity_acknowledgement.update({
            "platform_owner_evidence_packet_sha256": owner_acceptance["packet_sha256"],
            "platform_owner_evidence_acceptance_status": owner_state["status"],
            "platform_owner_evidence_acceptance_decision": owner_state["head_decision"] if owner_state["current"] else "stale",
            "platform_owner_evidence_acceptance_receipt_sha256": owner_acceptance["receipt_sha256"],
            "platform_owner_evidence_acceptance_reviewer_id": owner_acceptance["reviewer_id"],
            "platform_owner_evidence_acceptance_expires_at": owner_acceptance["expires_at"],
            "platform_owner_evidence_acceptance_sequence": owner_acceptance["sequence"],
            "platform_owner_evidence_acceptance_registry_sha256": owner_state["registry_sha256"],
            "platform_owner_evidence_acceptance_registry_checkpoint_status": owner_checkpoint["status"],
            "platform_owner_evidence_acceptance_registry_hash_chain_verified": owner_state["hash_chain_verified"],
            "platform_owner_evidence_acceptance_trust_manifest_sha256": owner_acceptance["trust_manifest_sha256"],
            "platform_owner_evidence_acceptance_signer_key_id": owner_acceptance["signer_key_id"],
            "platform_owner_evidence_acceptance_signature_verified": owner_acceptance["signature_verified"],
            "platform_owner_evidence_acceptance_checkpoint_sha256": owner_checkpoint["checkpoint_sha256"],
            "platform_owner_evidence_acceptance_checkpoint_sequence": owner_checkpoint["checkpoint_sequence"],
            "platform_owner_evidence_acceptance_checkpoint_signer_key_id": owner_checkpoint["checkpoint_signer_key_id"],
            "platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256": owner_checkpoint["trust_manifest_sha256"],
            "platform_owner_evidence_acceptance_runtime_pin_status": owner_runtime_pin["status"],
            "platform_owner_evidence_acceptance_runtime_pin_sha256": owner_runtime_pin["pin_sha256"],
            "platform_owner_evidence_acceptance_runtime_pin_expires_at": owner_runtime_pin["expires_at"],
            "platform_owner_evidence_acceptance_runtime_pin_read_only_verified": True,
            "platform_owner_evidence_acceptance_runtime_pin_origin_independently_authenticated": False,
            "platform_owner_evidence_acceptance_current_head": owner_state["current"],
            "platform_owner_evidence_acceptance_origin_independently_authenticated": False,
            "platform_owner_acceptance_deployment_provenance_status": deployment_origin["status"],
            "platform_owner_acceptance_deployment_provenance_sha256": deployment_origin["attestation_sha256"],
            "platform_owner_acceptance_deployment_provenance_trust_manifest_sha256": deployment_origin["trust_manifest_sha256"],
            "platform_owner_acceptance_deployment_provenance_registry_sha256": deployment_origin["registry_sha256"],
            "platform_owner_acceptance_deployment_provenance_registry_sequence": deployment_origin["registry_sequence"],
            "platform_owner_acceptance_deployment_provenance_decision": deployment_origin["decision"],
            "platform_owner_acceptance_deployment_provenance_registry_read_only_verified": deployment_origin["registry_read_only_verified"],
            "platform_owner_acceptance_deployment_provenance_registry_mountpoint": deployment_origin["registry_mountpoint"],
            "platform_owner_acceptance_deployment_provenance_checkpoint_sha256": deployment_origin_checkpoint["checkpoint_sha256"] if deployment_origin["status"] != "not_provided" else None,
            "platform_owner_acceptance_deployment_provenance_checkpoint_sequence": deployment_origin_checkpoint["checkpoint_sequence"] if deployment_origin["status"] != "not_provided" else None,
            "platform_owner_acceptance_deployment_provenance_checkpoint_signer_key_id": deployment_origin_checkpoint["checkpoint_signer_key_id"] if deployment_origin["status"] != "not_provided" else None,
            "platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256": deployment_origin_checkpoint["trust_manifest_sha256"] if deployment_origin["status"] != "not_provided" else None,
            "platform_owner_acceptance_deployment_provenance_current_head": True,
            "platform_owner_acceptance_deployment_origin_pin_sha256": deployment_origin["pin_sha256"],
            "platform_owner_acceptance_deployment_origin_pin_expires_at": deployment_origin["expires_at"],
            "platform_owner_acceptance_deployment_origin_read_only_verified": deployment_origin["read_only_verified"],
            "platform_owner_acceptance_deployment_origin_independently_authenticated": deployment_origin["origin_independently_authenticated"],
        })

    next_actions = [
        "Resolve source integrity issues and repeat preflight if any are listed.",
        "Obtain and retain the responsible data steward's source-specific rights decision.",
        "Obtain explicit decision-owner and held-out-custodian authorization before any held-out access.",
        "Evaluate identity, audit, deployment, and recovery production gates through their operator-owned process.",
    ]
    if source.get("executor_key_rotation_status") in {
        "blocked_approval_missing", "blocked_trust_manifest_not_preregistered", "blocked_approval_invalid",
    }:
        next_actions.append("Complete and verify the dual-control executor-key rotation approval before pinning the successor key in a trial.")
    ack_state = deployment_identity_acknowledgement["status"]
    if ack_state == "not_provided":
        next_actions.append("Obtain the platform identity owner's signed configuration acknowledgment.")
    elif ack_state == "verified_expired":
        next_actions.append("Renew the expired platform identity configuration acknowledgment.")
    if (deployment_identity_acknowledgement.get("platform_owner_evidence_acceptance_status")
            in {"accepted_current", "revoked_current", "stale"}
            and deployment_identity_acknowledgement.get("platform_owner_acceptance_deployment_provenance_status") == "not_provided"):
        next_actions.append("Capture signed deployment provenance and a protected origin pin for the platform-owner acceptance checkpoint.")
    if (deployment_identity_acknowledgement["status"] != "not_provided"
            and deployment_identity_acknowledgement["registry_status"] in {"not_configured", "not_indexed", "superseded", "indexed_expired"}):
        next_actions.append("Index or supersede the platform identity acknowledgment and review registry checkpoint status.")

    lifecycle_review = {
        "status": "not_provided", "current_acknowledgement_status": "not_provided",
        "latest_snapshot_sha256": None, "governance_index_sha256": None,
        "indexed_acknowledgement_count": 0, "current_snapshot_acknowledged": False,
        "policy_activation_observed": False, "production_access_granted": False,
        "authorization_changed": False,
    }
    if (signer_rotation_lifecycle_snapshot_path is None) != (signer_rotation_governance_index_path is None):
        raise ValueError("signer_rotation_lifecycle_snapshot_and_governance_index_must_be_paired")
    if signer_rotation_lifecycle_snapshot_path is not None:
        from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile
        reconciled = reconcile(signer_rotation_lifecycle_snapshot_path,
                               signer_rotation_governance_index_path,
                               signer_rotation_acknowledgement_proofs)
        lifecycle_review.update({
            "status": "reconciled",
            "current_acknowledgement_status": reconciled["current_acknowledgement_status"],
            "latest_snapshot_sha256": reconciled["latest_snapshot_sha256"],
            "governance_index_sha256": reconciled["governance_index_sha256"],
            "indexed_acknowledgement_count": reconciled["indexed_acknowledgement_count"],
            "current_snapshot_acknowledged": reconciled["current_snapshot_acknowledged"],
        })
        if not lifecycle_review["current_snapshot_acknowledged"]:
            next_actions.append("Obtain or renew a signed lifecycle review for the exact latest snapshot, then reconcile its indexed proof.")

    controller_identity_paths = (controller_fetch_identity_receipt_path,
        controller_fetch_identity_signature_path, controller_fetch_identity_public_key_path,
        controller_fetch_identity_trust_manifest_path, controller_fetch_identity_revocation_runbook_path)
    controller_identity_config = (controller_fetch_identity_trust_manifest_sha256,
        controller_fetch_identity_revocation_runbook_version, controller_fetch_identity_environment_id,
        controller_fetch_identity_issuer, controller_fetch_identity_jwks_url,
        controller_fetch_identity_audience, controller_fetch_identity_service_subject,
        controller_fetch_identity_tenant_id)
    controller_fetch_identity = {"status":"not_provided","controller_fetch_identity_accepted":False,
        "receipt_sha256":None,"reviewer_id":None,"service_subject":None,"tenant_namespace":None,
        "roles":["aetherstack:read"],"max_token_lifetime_seconds":None,"revocation_runbook_version":None,
        "revocation_runbook_sha256":None,"signature_verified":False,"trust_manifest_verified":False,
        "authorization_changed":False,"production_access_granted":False,"deployment_triggered":False}
    if any(controller_identity_paths) or any(controller_identity_config):
        if not all(controller_identity_paths) or any(value is None for value in controller_identity_config):
            raise ValueError("controller_fetch_identity_acceptance_inputs_must_be_complete")
        from scripts.verify_controller_fetch_identity_acceptance import verify as verify_controller_identity
        controller_identity_report = verify_controller_identity(
            receipt_path=controller_fetch_identity_receipt_path,
            signature_path=controller_fetch_identity_signature_path,
            public_key_path=controller_fetch_identity_public_key_path,
            trust_manifest_path=controller_fetch_identity_trust_manifest_path,
            trust_manifest_sha256=controller_fetch_identity_trust_manifest_sha256,
            revocation_runbook_path=controller_fetch_identity_revocation_runbook_path,
            revocation_runbook_version=controller_fetch_identity_revocation_runbook_version,
            environment_id=controller_fetch_identity_environment_id,
            issuer=controller_fetch_identity_issuer,jwks_url=controller_fetch_identity_jwks_url,
            audience=controller_fetch_identity_audience,service_subject=controller_fetch_identity_service_subject,
            tenant_id=controller_fetch_identity_tenant_id)
        controller_fetch_identity = {key:controller_identity_report[key] for key in controller_fetch_identity}

    external_audit_paths = (external_audit_evidence_package_root_path,
        external_audit_evidence_inventory_path, external_audit_controller_ledger_path)
    external_audit_pins = (external_audit_evidence_inventory_sha256,
        external_audit_checkpoint_public_key_sha256, external_audit_provider_public_key_sha256,
        external_audit_attestor_public_key_sha256, external_audit_custody_trust_manifest_sha256)
    external_audit_review_inputs = (external_audit_pin_origin_review_path,
        external_audit_pin_origin_review_signature_path,
        external_audit_pin_origin_review_public_key_path,
        external_audit_pin_origin_review_trust_manifest_path,
        external_audit_pin_origin_review_trust_manifest_sha256,
        external_audit_pin_origin_review_registry_path,
        external_audit_pin_origin_review_registry_sha256,
        external_audit_pin_origin_inspection_manifest_path,
        external_audit_pin_origin_inspection_manifest_sha256)
    external_audit_registry_checkpoint_inputs = (
        external_audit_pin_origin_registry_checkpoint_path,
        external_audit_pin_origin_registry_checkpoint_signature_path,
        external_audit_pin_origin_registry_checkpoint_public_key_path,
        external_audit_pin_origin_registry_checkpoint_trust_manifest_path,
        external_audit_pin_origin_registry_checkpoint_trust_manifest_sha256,
        external_audit_pin_origin_registry_checkpoint_sha256)
    external_audit_package = {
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
    }
    if any(external_audit_paths) or any(external_audit_pins) or any(external_audit_review_inputs) or any(external_audit_registry_checkpoint_inputs):
        if not all(external_audit_paths) or any(value is None for value in external_audit_pins):
            raise ValueError("external_audit_evidence_package_inputs_must_be_complete")
        from scripts.verify_external_audit_evidence_package import verify_external_audit_evidence_package
        package_report = verify_external_audit_evidence_package(
            package_root=external_audit_evidence_package_root_path,
            inventory_path=external_audit_evidence_inventory_path,
            expected_inventory_sha256=external_audit_evidence_inventory_sha256,
            ledger_path=external_audit_controller_ledger_path,
            checkpoint_public_key_sha256=external_audit_checkpoint_public_key_sha256,
            provider_public_key_sha256=external_audit_provider_public_key_sha256,
            attestor_public_key_sha256=external_audit_attestor_public_key_sha256,
            custody_trust_manifest_sha256=external_audit_custody_trust_manifest_sha256,
            pin_origin_review_path=external_audit_pin_origin_review_path,
            pin_origin_review_signature_path=external_audit_pin_origin_review_signature_path,
            pin_origin_review_public_key_path=external_audit_pin_origin_review_public_key_path,
            pin_origin_review_trust_manifest_path=external_audit_pin_origin_review_trust_manifest_path,
            pin_origin_review_trust_manifest_sha256=external_audit_pin_origin_review_trust_manifest_sha256,
            pin_origin_review_registry_path=external_audit_pin_origin_review_registry_path,
            pin_origin_review_registry_sha256=external_audit_pin_origin_review_registry_sha256,
            pin_origin_inspection_manifest_path=external_audit_pin_origin_inspection_manifest_path,
            pin_origin_inspection_manifest_sha256=external_audit_pin_origin_inspection_manifest_sha256,
            pin_origin_registry_checkpoint_path=external_audit_pin_origin_registry_checkpoint_path,
            pin_origin_registry_checkpoint_signature_path=external_audit_pin_origin_registry_checkpoint_signature_path,
            pin_origin_registry_checkpoint_public_key_path=external_audit_pin_origin_registry_checkpoint_public_key_path,
            pin_origin_registry_checkpoint_trust_manifest_path=external_audit_pin_origin_registry_checkpoint_trust_manifest_path,
            pin_origin_registry_checkpoint_trust_manifest_sha256=external_audit_pin_origin_registry_checkpoint_trust_manifest_sha256,
            pin_origin_registry_checkpoint_sha256=external_audit_pin_origin_registry_checkpoint_sha256)
        retention = package_report["retention_verification"]
        pin_review = package_report["pin_origin_reviewer_receipt"]
        registry_checkpoint = package_report["pin_origin_registry_checkpoint"]
        external_audit_package = {
            "status": "verified_package",
            "inventory_sha256": package_report["inventory_sha256"],
            "inventory_integrity_verified": package_report["inventory_integrity_verified"],
            "required_artifacts_present": package_report["required_artifacts_present"],
            "provider_intake_preflight_passed": package_report["provider_intake_preflight_passed"],
            "provider_intake_bindings_match_retention_evidence": package_report["provider_intake_bindings_match_retention_evidence"],
            "controller_ledger_integrity_verified": retention["controller_ledger_integrity_verified"],
            "checkpoint_matches_current_ledger": retention["checkpoint_matches_current_ledger"],
            "retention_attestation_verified": retention["retention_attestation_verified"],
            "retention_window_current": retention["retention_window_current"],
            "provider_receipt_signature_verified": retention["provider_receipt_signature_verified"],
            "custodian_key_owner_independently_pinned": retention["custodian_key_owner_independently_pinned"],
            "pin_origin_independently_verified": False,
            "provider_identity_independently_verified": package_report["provider_identity_independently_verified"],
            "provider_retention_independently_verified": retention["provider_retention_independently_verified"],
            "external_anchor_independently_observed": retention["external_anchor_independently_observed"],
            "external_retention_verified": package_report["external_retention_verified"],
            "pin_origin_review_status": pin_review["status"],
            "pin_origin_review_sha256": pin_review.get("review_sha256"),
            "pin_origin_review_reviewer_id": pin_review.get("reviewer_id"),
            "pin_origin_review_trust_manifest_sha256": pin_review.get("trust_manifest_sha256"),
            "pin_origin_reviewed_pin_count": pin_review["reviewed_pin_count"],
            "pin_origin_reviewer_receipt_verified": pin_review["reviewer_receipt_verified"],
            "pin_origin_review_registry_sha256": pin_review["registry_sha256"],
            "pin_origin_review_registry_entry_count": pin_review["registry_entry_count"],
            "pin_origin_review_registry_head_sequence": pin_review["registry_head_sequence"],
            "pin_origin_reviewer_key_rotation_count": pin_review["reviewer_key_rotation_count"],
            "pin_origin_reviewer_policy_rotation_count": pin_review["reviewer_policy_rotation_count"],
            "pin_origin_policy_rotation_authorization_sha256": pin_review["policy_rotation_authorization_sha256"],
            "pin_origin_policy_rotation_authorizer_id": pin_review["policy_rotation_authorizer_id"],
            "pin_origin_policy_rotation_authorizer_key_id": pin_review["policy_rotation_authorizer_key_id"],
            "pin_origin_policy_rotation_bundle_sha256": pin_review["policy_rotation_bundle_sha256"],
            "pin_origin_policy_rotation_bundle_reference": pin_review["policy_rotation_bundle_reference"],
            "pin_origin_registry_checkpoint_status": "valid_checkpoint" if registry_checkpoint.get("valid_checkpoint") is True else "not_provided",
            "pin_origin_registry_checkpoint_sha256": registry_checkpoint["checkpoint_sha256"],
            "pin_origin_registry_checkpoint_owner_id": registry_checkpoint["checkpoint_owner_id"],
            "pin_origin_registry_checkpoint_signer_key_id": registry_checkpoint["checkpoint_signer_key_id"],
            "pin_origin_registry_checkpoint_trust_manifest_sha256": registry_checkpoint["trust_manifest_sha256"],
            "pin_origin_registry_checkpoint_registry_sha256": registry_checkpoint["registry_sha256"],
            "pin_origin_registry_checkpoint_entry_count": registry_checkpoint["entry_count"],
            "pin_origin_inspection_manifest_sha256": pin_review["inspection_manifest_sha256"],
            "pin_origin_inspection_capture_sha256": pin_review["inspection_manifest_capture_sha256"],
            "pin_origin_inspection_retrieved_by": pin_review["inspection_retrieved_by"],
            "pin_origin_inspection_source_count": pin_review["inspection_captured_source_count"],
            "pin_origin_inspection_all_pin_digests_match": pin_review["inspection_all_pin_digests_match"],
        }
        action = "Independently confirm provider identity, key-pin origins, and retention enforcement before treating external retention as verified."
        if action not in next_actions:
            if len(next_actions) >= 20:
                next_actions[-1] = action
            else:
                next_actions.append(action)
    else:
        action = "Obtain and independently review external audit provider evidence before claiming protected retention."
        if action not in next_actions:
            if len(next_actions) >= 20:
                next_actions[-1] = action
            else:
                next_actions.append(action)

    rights_pin_checkpoint_inputs = (
        source_evidence_rights_pin_database_path,
        source_evidence_rights_pin_checkpoint_path,
        source_evidence_rights_pin_key_file_path,
        source_evidence_rights_pin_tenant_id,
    )
    rights_pin_head_core_inputs = (
        source_evidence_rights_pin_head_receipt_path,
        source_evidence_rights_pin_head_signature_path,
        source_evidence_rights_pin_head_public_key_path,
        source_evidence_rights_pin_head_trust_manifest_path,
        source_evidence_rights_pin_head_trust_manifest_sha256,
    )
    rights_pin_head_inputs = rights_pin_head_core_inputs + (
        source_evidence_rights_pin_head_expected_receipt_sha256,
        source_evidence_rights_pin_head_runtime_pin_file_path,
    )
    rights_pin_head_approval_inputs = (
        source_evidence_rights_pin_head_approval_receipt_path,
        source_evidence_rights_pin_head_approval_signature_path,
        source_evidence_rights_pin_head_approval_public_key_path,
        source_evidence_rights_pin_head_approval_trust_manifest_path,
        source_evidence_rights_pin_head_approval_trust_manifest_sha256,
        source_evidence_rights_pin_head_approval_digest_pin_file_path,
        source_evidence_rights_pin_head_approval_digest_registry_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_signature_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_public_key_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_sha256,
        source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path,
        source_evidence_rights_pin_head_approval_digest_witness_receipt_path,
        source_evidence_rights_pin_head_approval_digest_witness_signature_path,
        source_evidence_rights_pin_head_approval_digest_witness_public_key_path,
        source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_sha256,
        source_evidence_rights_pin_head_approval_digest_witness_custody_receipt_path,
        source_evidence_rights_pin_head_approval_digest_witness_custody_signature_path,
        source_evidence_rights_pin_head_approval_digest_witness_custody_signer_public_key_path,
        source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_sha256,
    )
    identity_binding_inputs = (
        source_evidence_rights_pin_head_approval_digest_witness_identity_binding_receipt_path,
        source_evidence_rights_pin_head_approval_digest_witness_identity_binding_signature_path,
        source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_receipt_path,
        source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_signature_path,
        source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path,
        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_receipt_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_signature_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_public_key_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_sha256,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_path,
    )
    if any(value is not None for value in identity_binding_inputs):
        if any(value is None for value in identity_binding_inputs):
            raise ValueError("source_evidence_rights_pin_identity_binding_inputs_must_be_complete")
        if any(value is None for value in rights_pin_head_approval_inputs):
            raise ValueError("source_evidence_rights_pin_identity_binding_requires_witness_and_custody_evidence")
    if (source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_path is None):
        raise ValueError("source_evidence_rights_pin_identity_revocation_mountinfo_requires_runtime_pin")
    if (source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_path is None):
        raise ValueError("source_evidence_rights_pin_identity_revocation_head_mountinfo_requires_runtime_pin")
    if (source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path is None):
        raise ValueError("source_evidence_rights_pin_identity_revocation_anchor_mountinfo_requires_registry")
    revocation_checkpoint_inputs = (
        source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_signature_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_public_key_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_sha256,
    )
    if any(value is not None for value in revocation_checkpoint_inputs) and (
            any(value is None for value in revocation_checkpoint_inputs)
            or source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path is None):
        raise ValueError("source_evidence_rights_pin_revocation_checkpoint_inputs_must_be_complete_with_anchor_journal")
    if ((source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_path is not None
         or source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_signature_path is not None)
            and (source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path is None
                 or source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_path is None
                 or source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_signature_path is None)):
        raise ValueError("source_evidence_rights_pin_revocation_checkpoint_predecessor_inputs_must_be_complete")
    if source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_path is not None and source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path is None:
        raise ValueError("source_evidence_rights_pin_revocation_checkpoint_runtime_pin_requires_checkpoint")
    if source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_mountinfo_path is not None and source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_path is None:
        raise ValueError("source_evidence_rights_pin_revocation_checkpoint_mountinfo_requires_runtime_pin")
    floor_inputs=(source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_signature_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_public_key_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_sha256)
    if any(v is not None for v in floor_inputs) and (any(v is None for v in floor_inputs) or source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path is None):
        raise ValueError("source_evidence_rights_pin_revocation_floor_inputs_must_be_complete_with_checkpoint")
    floor_predecessor_inputs=(source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_receipt_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_signature_path)
    if any(v is not None for v in floor_predecessor_inputs) and (any(v is None for v in floor_predecessor_inputs) or source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path is None):
        raise ValueError("source_evidence_rights_pin_revocation_floor_predecessor_inputs_must_be_complete")
    provider_review_inputs=(source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_signature_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_public_key_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_sha256)
    if any(v is not None for v in provider_review_inputs) and (any(v is None for v in provider_review_inputs) or source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path is None):
        raise ValueError("source_evidence_rights_pin_revocation_provider_review_inputs_must_be_complete_with_floor_receipt")
    provider_review_identity_inputs=(source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_receipt_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_signature_path)
    if any(v is not None for v in provider_review_identity_inputs) and any(v is None for v in provider_review_identity_inputs):
        raise ValueError("source_evidence_rights_pin_provider_review_identity_binding_inputs_must_be_complete")
    if source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path is not None and (
            any(v is None for v in provider_review_identity_inputs) or any(v is None for v in identity_binding_inputs)):
        raise ValueError("source_evidence_rights_pin_provider_review_requires_authenticated_identity_binding_group")
    provider_review_evidence_inputs=(source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_manifest_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_root_path)
    if any(v is not None for v in provider_review_evidence_inputs) and (any(v is None for v in provider_review_evidence_inputs) or source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path is None):
        raise ValueError("source_evidence_rights_pin_provider_review_evidence_manifest_inputs_must_be_complete")
    provider_review_source_rights_inputs=(source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_sha256)
    if any(v is not None for v in provider_review_source_rights_inputs) and any(v is None for v in provider_review_source_rights_inputs):
        raise ValueError("source_evidence_rights_pin_provider_review_source_rights_inputs_must_be_complete")
    if any(v is not None for v in provider_review_source_rights_inputs) and not all(v is not None for v in provider_review_evidence_inputs):
        raise ValueError("source_evidence_rights_pin_provider_review_source_rights_requires_evidence_manifest")
    provider_review_capture_inputs=(source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_path,source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_sha256)
    if any(v is not None for v in provider_review_capture_inputs) and any(v is None for v in provider_review_capture_inputs):
        raise ValueError("source_evidence_rights_pin_provider_review_capture_inputs_must_be_complete")
    if any(v is not None for v in provider_review_capture_inputs) and not all(v is not None for v in provider_review_evidence_inputs):
        raise ValueError("source_evidence_rights_pin_provider_review_capture_requires_evidence_manifest")
    provider_review_manifest_pin_inputs=(
        source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_signature_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_public_key_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_sha256,
    )
    if any(v is not None for v in provider_review_manifest_pin_inputs) and (
            any(v is None for v in provider_review_manifest_pin_inputs) or not all(v is not None for v in provider_review_evidence_inputs)):
        raise ValueError("source_evidence_rights_pin_provider_review_manifest_pin_inputs_must_be_complete_with_evidence_manifest")
    previous_identity_head_inputs = (
        source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_receipt_path,
        source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_signature_path,
    )
    if any(value is not None for value in previous_identity_head_inputs) and any(value is None for value in previous_identity_head_inputs):
        raise ValueError("source_evidence_rights_pin_identity_revocation_head_predecessor_inputs_must_be_complete")
    if (source_evidence_rights_pin_head_approval_digest_pin_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_pin_file_path is None):
        raise ValueError("source_evidence_rights_pin_approval_digest_pin_mountinfo_requires_pin_file")
    if (source_evidence_rights_pin_head_approval_digest_registry_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_registry_path is None):
        raise ValueError("source_evidence_rights_pin_approval_digest_registry_mountinfo_requires_registry")
    approval_digest_checkpoint_inputs = (
        source_evidence_rights_pin_head_approval_digest_checkpoint_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_signature_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_public_key_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_sha256,
    )
    approval_digest_checkpoint_previous_inputs = (
        source_evidence_rights_pin_head_approval_digest_checkpoint_previous_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_previous_signature_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_previous_public_key_path,
        source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_path,
    )
    if any(value is not None for value in approval_digest_checkpoint_previous_inputs) and not all(
        value is not None for value in approval_digest_checkpoint_previous_inputs
    ):
        raise ValueError("source_evidence_rights_pin_approval_digest_checkpoint_predecessor_inputs_incomplete")
    if source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_sha256 is not None and not all(
        value is not None for value in approval_digest_checkpoint_previous_inputs
    ):
        raise ValueError("source_evidence_rights_pin_approval_digest_checkpoint_predecessor_policy_pin_requires_inputs")
    if any(value is not None for value in approval_digest_checkpoint_inputs):
        if any(value is None for value in approval_digest_checkpoint_inputs):
            raise ValueError("source_evidence_rights_pin_approval_digest_checkpoint_inputs_incomplete")
        if source_evidence_rights_pin_head_approval_digest_registry_path is None:
            raise ValueError("source_evidence_rights_pin_approval_digest_checkpoint_requires_registry")
    if (source_evidence_rights_pin_head_approval_digest_checkpoint_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_checkpoint_path is None):
        raise ValueError("source_evidence_rights_pin_approval_digest_checkpoint_mountinfo_requires_checkpoint")
    if (source_evidence_rights_pin_head_approval_digest_checkpoint_pin_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path is None):
        raise ValueError("source_evidence_rights_pin_approval_digest_checkpoint_pin_mountinfo_requires_pin")
    if (source_evidence_rights_pin_head_approval_digest_checkpoint_pin_mountinfo_path is not None
            and source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path is None):
        raise ValueError("source_evidence_rights_pin_approval_digest_checkpoint_pin_mountinfo_requires_pin")
    if source_evidence_rights_pin_head_runtime_pin_mountinfo_path is not None and source_evidence_rights_pin_head_runtime_pin_file_path is None:
        raise ValueError("source_evidence_rights_pin_head_runtime_pin_mountinfo_requires_pin_file")
    if any(value is not None for value in rights_pin_head_inputs) and not all(
        value is not None for value in rights_pin_checkpoint_inputs
    ):
        raise ValueError("source_evidence_rights_pin_checkpoint_inputs_must_be_complete")
    if any(value is not None for value in rights_pin_head_inputs):
        if any(value is None for value in rights_pin_head_core_inputs):
            raise ValueError("source_evidence_rights_pin_latest_head_inputs_must_be_complete")
        has_manual_digest = source_evidence_rights_pin_head_expected_receipt_sha256 is not None
        has_runtime_pin = source_evidence_rights_pin_head_runtime_pin_file_path is not None
        if has_manual_digest == has_runtime_pin:
            raise ValueError("source_evidence_rights_pin_head_requires_exactly_one_digest_pin_source")
    if any(value is not None for value in rights_pin_head_approval_inputs):
        if any(value is None for value in rights_pin_head_approval_inputs):
            raise ValueError("source_evidence_rights_pin_runtime_approval_inputs_must_be_complete")
        if source_evidence_rights_pin_head_runtime_pin_file_path is None:
            raise ValueError("source_evidence_rights_pin_runtime_approval_requires_runtime_pin_file")
    rights_pin_checkpoint = {
        "status": "not_provided", "tenant_id": None, "tenant_pin_status": "not_provided",
        "tenant_pin_checkpoint_status": "not_provided", "tenant_pin_sequence": None,
        "tenant_pin_manifest_sha256": None, "checkpointed_audit_event_count": None,
        "current_audit_event_count": None, "checkpoint_covers_current_tenant_pin": False,
        "checkpoint_key_custody_independently_verified": False,
        "current_signer_validity_checked": False,
        "external_rollback_protection": "not_provided",
        "latest_head_status": "not_provided", "latest_head_receipt_sha256": None,
        "latest_head_custodian_id": None, "latest_head_signature_verified": False,
        "latest_head_trust_manifest_verified": False, "expected_head_digest_matched": False,
        "latest_head_digest_source_independently_authenticated": False,
        "custodian_key_custody_independently_verified": False,
        "latest_head_runtime_pin_status": "not_provided", "latest_head_runtime_pin_file_sha256": None,
        "latest_head_runtime_pin_expires_at": None, "latest_head_runtime_pin_mountpoint": None,
        "latest_head_runtime_pin_read_only_verified": False,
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
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_expires_at": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_read_only_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_matches_checkpoint": False,
    }
    if any(value is not None for value in rights_pin_checkpoint_inputs):
        if any(value is None for value in rights_pin_checkpoint_inputs):
            raise ValueError("source_evidence_rights_pin_checkpoint_inputs_must_be_complete")
        from scripts.verify_source_evidence_rights_pin_checkpoint import (
            verify_source_evidence_rights_pin_checkpoint,
        )
        checkpoint_report = verify_source_evidence_rights_pin_checkpoint(
            source_evidence_rights_pin_database_path,
            source_evidence_rights_pin_checkpoint_path,
            source_evidence_rights_pin_key_file_path,
            source_evidence_rights_pin_tenant_id,
        )
        checkpoint_status = checkpoint_report["tenant_pin_checkpoint_status"]
        if checkpoint_report["tenant_pin_status"] == "not_configured":
            summary_status = "not_configured"
        elif checkpoint_status == "verified_current":
            summary_status = "verified_current_checkpoint"
        else:
            summary_status = "checkpoint_behind_current_pin"
            action = "Create and retain a fresh detached audit checkpoint after the current tenant rights-pin change."
            if action not in next_actions:
                if len(next_actions) >= 20:
                    next_actions[-1] = action
                else:
                    next_actions.append(action)
        rights_pin_checkpoint = {
            "status": summary_status,
            "tenant_id": checkpoint_report["tenant_id"],
            "tenant_pin_status": checkpoint_report["tenant_pin_status"],
            "tenant_pin_checkpoint_status": checkpoint_status,
            "tenant_pin_sequence": checkpoint_report["tenant_pin_sequence"],
            "tenant_pin_manifest_sha256": checkpoint_report["tenant_pin_manifest_sha256"],
            "checkpointed_audit_event_count": checkpoint_report["checkpointed_audit_event_count"],
            "current_audit_event_count": checkpoint_report["current_audit_event_count"],
            "checkpoint_covers_current_tenant_pin": checkpoint_report["checkpoint_covers_current_tenant_pin"],
            "checkpoint_key_custody_independently_verified": False,
            "current_signer_validity_checked": False,
            "external_rollback_protection": checkpoint_report["external_rollback_protection"],
            "latest_head_status": "not_provided", "latest_head_receipt_sha256": None,
            "latest_head_custodian_id": None, "latest_head_signature_verified": False,
            "latest_head_trust_manifest_verified": False, "expected_head_digest_matched": False,
            "latest_head_digest_source_independently_authenticated": False,
            "custodian_key_custody_independently_verified": False,
            "latest_head_runtime_pin_status": "not_provided", "latest_head_runtime_pin_file_sha256": None,
            "latest_head_runtime_pin_expires_at": None, "latest_head_runtime_pin_mountpoint": None,
            "latest_head_runtime_pin_read_only_verified": False,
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
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_status": "not_provided",
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_sha256": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_expires_at": None,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_read_only_verified": False,
        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_matches_checkpoint": False,
        }
        if any(value is not None for value in rights_pin_head_inputs):
            expected_head_digest = source_evidence_rights_pin_head_expected_receipt_sha256
            runtime_pin_report = None
            if source_evidence_rights_pin_head_runtime_pin_file_path is not None:
                from scripts.source_evidence_rights_pin_head_runtime_pin import verify_pin_file
                runtime_pin_report = verify_pin_file(
                    source_evidence_rights_pin_head_runtime_pin_file_path,
                    tenant_id=source_evidence_rights_pin_tenant_id,
                    mountinfo_path=(source_evidence_rights_pin_head_runtime_pin_mountinfo_path
                                    or Path("/proc/self/mountinfo")),
                )
                expected_head_digest = runtime_pin_report["head_receipt_sha256"]
            from scripts.source_evidence_rights_pin_latest_head import verify_head
            head_report = verify_head(
                source_evidence_rights_pin_database_path,
                source_evidence_rights_pin_checkpoint_path,
                source_evidence_rights_pin_key_file_path,
                tenant_id=source_evidence_rights_pin_tenant_id,
                receipt_path=source_evidence_rights_pin_head_receipt_path,
                signature_path=source_evidence_rights_pin_head_signature_path,
                public_key_path=source_evidence_rights_pin_head_public_key_path,
                trust_manifest_path=source_evidence_rights_pin_head_trust_manifest_path,
                trust_manifest_sha256=source_evidence_rights_pin_head_trust_manifest_sha256,
                expected_receipt_sha256=expected_head_digest,
            )
            rights_pin_checkpoint.update({
                "latest_head_status": head_report["status"],
                "latest_head_receipt_sha256": head_report["receipt_sha256"],
                "latest_head_custodian_id": head_report["custodian_id"],
                "latest_head_signature_verified": head_report["signature_verified"],
                "latest_head_trust_manifest_verified": head_report["trust_manifest_verified"],
                "expected_head_digest_matched": head_report["expected_head_digest_matched"],
                "latest_head_digest_source_independently_authenticated": False,
                "custodian_key_custody_independently_verified": False,
            })
            if runtime_pin_report is not None:
                rights_pin_checkpoint.update({
                    "latest_head_runtime_pin_status": runtime_pin_report["status"],
                    "latest_head_runtime_pin_file_sha256": runtime_pin_report["pin_file_sha256"],
                    "latest_head_runtime_pin_expires_at": runtime_pin_report["expires_at"],
                    "latest_head_runtime_pin_mountpoint": runtime_pin_report["mount"]["mountpoint"],
                    "latest_head_runtime_pin_read_only_verified": runtime_pin_report["mount"]["runtime_read_only"],
                    "latest_head_runtime_pin_origin_independently_authenticated": False,
                })
            if any(value is not None for value in rights_pin_head_approval_inputs):
                from scripts.source_evidence_rights_pin_runtime_approval_pin import verify_pin_file
                approval_digest_pin_report = verify_pin_file(
                    source_evidence_rights_pin_head_approval_digest_pin_file_path,
                    tenant_id=source_evidence_rights_pin_tenant_id,
                    mountinfo_path=(source_evidence_rights_pin_head_approval_digest_pin_mountinfo_path
                                    or Path("/proc/self/mountinfo")),
                )
                from scripts.source_evidence_rights_pin_approval_digest_registry import verify_registry_file, verify_current_pin
                approval_digest_registry_report = verify_registry_file(
                    source_evidence_rights_pin_head_approval_digest_registry_path,
                    tenant_id=source_evidence_rights_pin_tenant_id,
                    mountinfo_path=(source_evidence_rights_pin_head_approval_digest_registry_mountinfo_path
                                    or Path("/proc/self/mountinfo")),
                )
                verify_current_pin(
                    source_evidence_rights_pin_head_approval_digest_registry_path,
                    approval_digest_pin_report, tenant_id=source_evidence_rights_pin_tenant_id,
                )
                from scripts.source_evidence_rights_pin_approval_digest_checkpoint import verify_registry_checkpoint
                approval_digest_checkpoint_report = verify_registry_checkpoint(
                    registry_path=source_evidence_rights_pin_head_approval_digest_registry_path,
                    checkpoint_path=source_evidence_rights_pin_head_approval_digest_checkpoint_path,
                    signature_path=source_evidence_rights_pin_head_approval_digest_checkpoint_signature_path,
                    public_key_path=source_evidence_rights_pin_head_approval_digest_checkpoint_public_key_path,
                    trust_manifest_path=source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_path,
                    trust_manifest_sha256=source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_sha256,
                    tenant_id=source_evidence_rights_pin_tenant_id,
                    mountinfo_path=(source_evidence_rights_pin_head_approval_digest_checkpoint_mountinfo_path
                                    or Path("/proc/self/mountinfo")),
                    previous_checkpoint_path=source_evidence_rights_pin_head_approval_digest_checkpoint_previous_path,
                    previous_signature_path=source_evidence_rights_pin_head_approval_digest_checkpoint_previous_signature_path,
                    previous_public_key_path=source_evidence_rights_pin_head_approval_digest_checkpoint_previous_public_key_path,
                    previous_trust_manifest_path=source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_path,
                    previous_trust_manifest_sha256=source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_sha256,
                )
                from scripts.source_evidence_rights_pin_approval_digest_checkpoint_pin import verify_pin_file as verify_checkpoint_pin
                approval_digest_checkpoint_pin_report = verify_checkpoint_pin(
                    source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path,
                    approval_digest_checkpoint_report,
                    tenant_id=source_evidence_rights_pin_tenant_id,
                    mountinfo_path=(source_evidence_rights_pin_head_approval_digest_checkpoint_pin_mountinfo_path
                                    or Path("/proc/self/mountinfo")),
                )
                from scripts.source_evidence_rights_pin_approval_digest_checkpoint_witness import verify_witness
                approval_digest_checkpoint_witness_report = verify_witness(
                    source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path,
                    approval_digest_checkpoint_pin_report,
                    approval_digest_checkpoint_report,
                    receipt_path=source_evidence_rights_pin_head_approval_digest_witness_receipt_path,
                    signature_path=source_evidence_rights_pin_head_approval_digest_witness_signature_path,
                    public_key_path=source_evidence_rights_pin_head_approval_digest_witness_public_key_path,
                    trust_manifest_path=source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_path,
                    trust_manifest_sha256=source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_sha256,
                    tenant_id=source_evidence_rights_pin_tenant_id,
                )
                from scripts.verify_external_governance_receipt import verify_receipt
                witness_custody = verify_receipt(
                    source_evidence_rights_pin_head_approval_digest_witness_custody_receipt_path,
                    source_evidence_rights_pin_head_approval_digest_witness_custody_signature_path,
                    source_evidence_rights_pin_head_approval_digest_witness_custody_signer_public_key_path,
                    source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_path,
                    source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_sha256,
                    subject_public_key_path=source_evidence_rights_pin_head_approval_digest_witness_public_key_path,
                )
                if (witness_custody.get("receipt_type") != "operator_key_custody_attestation"
                        or witness_custody.get("key_id") != approval_digest_checkpoint_witness_report["witness_key_id"]
                        or witness_custody.get("key_algorithm") != "Ed25519"
                        or witness_custody.get("attestor_role_claim") != "Independent Pin Witness"
                        or witness_custody.get("key_owner_id") != approval_digest_checkpoint_witness_report["witness_id"]
                        or witness_custody.get("custody_scope") != "AetherStack rights-pin checkpoint pointer witness signing"):
                    raise ValueError("approval_digest_checkpoint_witness_custody_does_not_bind_witness_key")
                if any(value is not None for value in identity_binding_inputs):
                    identity_revocation_registry = verify_receipt(
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path,
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path,
                        source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path,
                        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path,
                        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256,
                    )
                    from scripts.operator_key_revocation_registry_runtime_pin import verify_pin_file as verify_revocation_runtime_pin
                    identity_revocation_runtime_pin = verify_revocation_runtime_pin(
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_path,
                        identity_revocation_registry,
                        mountinfo_path=(source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_mountinfo_path
                                        or Path("/proc/self/mountinfo")),
                    )
                    from scripts.operator_key_revocation_registry_head import verify_head
                    identity_revocation_head = verify_head(
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_receipt_path,
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_signature_path,
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_public_key_path,
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_path,
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_sha256,
                        identity_revocation_registry,
                        identity_authority_key_id=identity_revocation_registry["signer_key_id"],
                        previous_receipt_path=source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_receipt_path,
                        previous_signature_path=source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_signature_path,
                    )
                    from scripts.operator_key_revocation_head_runtime_pin import verify_pin_file as verify_revocation_head_pin
                    identity_revocation_head_pin = verify_revocation_head_pin(
                        source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_path,
                        identity_revocation_head,
                        mountinfo_path=(source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_mountinfo_path
                                        or Path("/proc/self/mountinfo")),
                    )
                    from scripts.operator_key_revocation_head_anchor_registry import verify_registry_file as verify_head_anchor_registry
                    identity_revocation_head_anchor = None
                    identity_revocation_anchor_checkpoint = None
                    identity_revocation_anchor_checkpoint_pin = None
                    identity_revocation_floor = None
                    identity_revocation_provider_review = None
                    identity_revocation_provider_reviewer_binding = None
                    identity_revocation_provider_review_evidence = None
                    identity_revocation_provider_review_manifest_pin = None
                    if source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path is not None:
                        identity_revocation_head_anchor = verify_head_anchor_registry(
                            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path,
                            identity_revocation_head,
                            mountinfo_path=(source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_mountinfo_path
                                            or Path("/proc/self/mountinfo")),
                        )
                    if source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path is not None:
                        from scripts.operator_key_revocation_head_anchor_checkpoint import verify_checkpoint as verify_anchor_checkpoint
                        previous_anchor_checkpoint = None
                        if source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_path is not None:
                            previous_anchor_checkpoint = json.loads(source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_path.read_text(encoding="utf-8"))
                        identity_revocation_anchor_checkpoint = verify_anchor_checkpoint(
                            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path,
                            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_signature_path,
                            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_public_key_path,
                            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_path,
                            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_sha256,
                            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path,
                            previous=previous_anchor_checkpoint,
                            previous_signature_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_signature_path,
                        )
                        if source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_path is not None:
                            from scripts.operator_key_revocation_head_anchor_checkpoint_runtime_pin import verify_pin_file
                            identity_revocation_anchor_checkpoint_pin = verify_pin_file(
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_path,
                                identity_revocation_anchor_checkpoint,
                                mountinfo_path=(source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_mountinfo_path or Path("/proc/self/mountinfo")),
                            )
                        if source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path is not None:
                            from scripts.operator_key_revocation_head_anchor_floor_receipt import verify_receipt as verify_anchor_floor
                            previous_floor = None
                            if source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_receipt_path is not None:
                                previous_floor = json.loads(source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_receipt_path.read_text(encoding="utf-8"))
                            identity_revocation_floor = verify_anchor_floor(
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_signature_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_public_key_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_sha256,
                                identity_revocation_anchor_checkpoint,
                                previous=previous_floor,
                                previous_signature_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_signature_path,
                            )
                        if source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path is not None:
                            from scripts.operator_key_revocation_head_anchor_provider_review import verify_review
                            identity_revocation_provider_review = verify_review(
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_signature_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_public_key_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_sha256,
                                identity_revocation_floor,
                            )
                            identity_revocation_provider_reviewer_binding = verify_receipt(
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_receipt_path,
                                source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_signature_path,
                                source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path,
                                source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path,
                                source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256,
                                subject_public_key_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_public_key_path,
                                revocation_registry_receipt_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path,
                                revocation_registry_signature_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path,
                            )
                            if (identity_revocation_provider_reviewer_binding["subject_id"]!=identity_revocation_provider_review["reviewer_id"]
                                    or identity_revocation_provider_reviewer_binding["tenant_namespace"]!=source_evidence_rights_pin_tenant_id
                                    or identity_revocation_provider_reviewer_binding["role"]!="operator_floor_provider_reviewer"
                                    or identity_revocation_provider_reviewer_binding["key_id"]!=identity_revocation_provider_review["reviewer_key_id"]):
                                raise ValueError("provider_review_identity_binding_mismatch")
                            if source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_manifest_path is not None:
                                from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import verify_manifest
                                review_receipt_value=json.loads(source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path.read_text(encoding="utf-8"))
                                identity_revocation_provider_review_evidence=verify_manifest(
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_manifest_path,
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_root_path,
                                    review_receipt_value,
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_path,
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_sha256,
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_path,
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_sha256,
                                    source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path,
                                    source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path,
                                    source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256,
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path,
                                    source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path,
                                    source_evidence_rights_pin_tenant_id,
                                )
                                if source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_path is not None:
                                    from scripts.provider_review_evidence_manifest_pin import verify_pin as verify_manifest_pin
                                    identity_revocation_provider_review_manifest_pin = verify_manifest_pin(
                                        pin_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_path,
                                        signature_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_signature_path,
                                        public_key_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_public_key_path,
                                        trust_manifest_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_path,
                                        trust_manifest_sha256=source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_sha256,
                                        expected_review_receipt_sha256=review_receipt_value["receipt_sha256"],
                                        expected_evidence_manifest_sha256=identity_revocation_provider_review_evidence["manifest_sha256"],
                                        expected_tenant_id=source_evidence_rights_pin_tenant_id,
                                    )
                    witness_identity_binding = verify_receipt(
                        source_evidence_rights_pin_head_approval_digest_witness_identity_binding_receipt_path,
                        source_evidence_rights_pin_head_approval_digest_witness_identity_binding_signature_path,
                        source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path,
                        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path,
                        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256,
                        subject_public_key_path=source_evidence_rights_pin_head_approval_digest_witness_public_key_path,
                        revocation_registry_receipt_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path,
                        revocation_registry_signature_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path,
                    )
                    attestor_identity_binding = verify_receipt(
                        source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_receipt_path,
                        source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_signature_path,
                        source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path,
                        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path,
                        source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256,
                        subject_public_key_path=source_evidence_rights_pin_head_approval_digest_witness_custody_signer_public_key_path,
                        revocation_registry_receipt_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path,
                        revocation_registry_signature_path=source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path,
                    )
                    if (witness_identity_binding.get("subject_id") != approval_digest_checkpoint_witness_report["witness_id"]
                            or witness_identity_binding.get("tenant_namespace") != source_evidence_rights_pin_tenant_id
                            or witness_identity_binding.get("role") != "rights_pin_checkpoint_pointer_witness"
                            or witness_identity_binding.get("key_id") != approval_digest_checkpoint_witness_report["witness_key_id"]):
                        raise ValueError("approval_digest_checkpoint_witness_identity_binding_mismatch")
                    if (attestor_identity_binding.get("subject_id") != witness_custody["attestor_id"]
                            or attestor_identity_binding.get("tenant_namespace") != source_evidence_rights_pin_tenant_id
                            or attestor_identity_binding.get("role") != "independent_pin_witness"
                            or attestor_identity_binding.get("key_id") != witness_custody["signer_key_id"]
                            or attestor_identity_binding.get("subject_id") == witness_identity_binding.get("subject_id")):
                        raise ValueError("approval_digest_checkpoint_attestor_identity_binding_mismatch")
                    rights_pin_checkpoint.update({
                        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_status": "verified_authenticated_claim",
                        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_receipt_sha256": witness_identity_binding["receipt_sha256"],
                        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_subject_id": witness_identity_binding["subject_id"],
                        "runtime_pin_approval_digest_checkpoint_witness_identity_binding_matches": True,
                        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_status": "verified_authenticated_claim",
                        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_receipt_sha256": attestor_identity_binding["receipt_sha256"],
                        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_subject_id": attestor_identity_binding["subject_id"],
                        "runtime_pin_approval_digest_checkpoint_attestor_identity_binding_matches": True,
                        "runtime_pin_approval_digest_identity_revocation_registry_status": "verified_fresh_signed_snapshot",
                        "runtime_pin_approval_digest_identity_revocation_registry_receipt_sha256": identity_revocation_registry["receipt_sha256"],
                        "runtime_pin_approval_digest_identity_revocation_registry_sequence": identity_revocation_registry["registry_sequence"],
                        "runtime_pin_approval_digest_identity_revocation_registry_valid_until": identity_revocation_registry["valid_until"],
                        "runtime_pin_approval_digest_identity_revocation_registry_fresh": identity_revocation_registry["snapshot_fresh"],
                        "runtime_pin_approval_digest_identity_revocation_registry_latest_head_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_status": identity_revocation_runtime_pin["status"],
                        "runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_read_only_verified": identity_revocation_runtime_pin["mount"]["runtime_read_only"],
                        "runtime_pin_approval_digest_identity_revocation_registry_runtime_pin_matches_registry": identity_revocation_runtime_pin["matches_verified_registry"],
                        "runtime_pin_approval_digest_identity_revocation_registry_pin_origin_independently_authenticated": False,
                        "runtime_pin_approval_digest_identity_revocation_registry_rollback_protection_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_head_status": "verified_signed_succession",
                        "runtime_pin_approval_digest_identity_revocation_head_receipt_sha256": identity_revocation_head["receipt_sha256"],
                        "runtime_pin_approval_digest_identity_revocation_head_attestor_id": identity_revocation_head["attestor_id"],
                        "runtime_pin_approval_digest_identity_revocation_head_attestor_key_id": identity_revocation_head["attestor_key_id"],
                        "runtime_pin_approval_digest_identity_revocation_head_succession_verified": identity_revocation_head["succession_verified"],
                        "runtime_pin_approval_digest_identity_revocation_head_matches_registry": identity_revocation_head["registry_sha256"] == identity_revocation_registry["receipt_sha256"],
                        "runtime_pin_approval_digest_identity_revocation_head_latest_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_head_runtime_pin_status": identity_revocation_head_pin["status"],
                        "runtime_pin_approval_digest_identity_revocation_head_runtime_pin_read_only_verified": identity_revocation_head_pin["mount"]["runtime_read_only"],
                        "runtime_pin_approval_digest_identity_revocation_head_runtime_pin_matches_head": identity_revocation_head_pin["matches_verified_head"],
                        "runtime_pin_approval_digest_identity_revocation_head_pin_origin_independently_authenticated": False,
                        "runtime_pin_approval_digest_identity_revocation_head_rollback_protection_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_status": identity_revocation_head_anchor["status"] if identity_revocation_head_anchor else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_sha256": identity_revocation_head_anchor["registry_sha256"] if identity_revocation_head_anchor else None,
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_entry_count": identity_revocation_head_anchor["entry_count"] if identity_revocation_head_anchor else 0,
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_head_entry_sha256": identity_revocation_head_anchor["head_entry_sha256"] if identity_revocation_head_anchor else None,
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_matches_head": identity_revocation_head_anchor["matches_verified_head"] if identity_revocation_head_anchor else False,
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_read_only_verified": identity_revocation_head_anchor["mount"]["runtime_read_only"] if identity_revocation_head_anchor else False,
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_origin_independently_authenticated": False,
                        "runtime_pin_approval_digest_identity_revocation_head_anchor_journal_rollback_protection_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_status": identity_revocation_anchor_checkpoint["status"] if identity_revocation_anchor_checkpoint else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_sha256": identity_revocation_anchor_checkpoint["checkpoint_sha256"] if identity_revocation_anchor_checkpoint else None,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_sequence": identity_revocation_anchor_checkpoint["checkpoint_sequence"] if identity_revocation_anchor_checkpoint else None,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_signature_verified": bool(identity_revocation_anchor_checkpoint),
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_matches_journal": identity_revocation_anchor_checkpoint["journal_matches"] if identity_revocation_anchor_checkpoint else False,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_signer_policy_verified": identity_revocation_anchor_checkpoint["signer_trust_policy_verified"] if identity_revocation_anchor_checkpoint else False,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_latest_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_origin_independently_authenticated": False,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_rollback_protection_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_floor_status": identity_revocation_floor["status"] if identity_revocation_floor else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_floor_receipt_sha256": identity_revocation_floor["receipt_sha256"] if identity_revocation_floor else None,
                        "runtime_pin_approval_digest_identity_revocation_floor_sequence": identity_revocation_floor["floor_sequence"] if identity_revocation_floor else None,
                        "runtime_pin_approval_digest_identity_revocation_floor_signature_verified": bool(identity_revocation_floor),
                        "runtime_pin_approval_digest_identity_revocation_floor_matches_checkpoint": identity_revocation_floor["matches_checkpoint"] if identity_revocation_floor else False,
                        "runtime_pin_approval_digest_identity_revocation_floor_signer_policy_verified": identity_revocation_floor["signer_policy_verified"] if identity_revocation_floor else False,
                        "runtime_pin_approval_digest_identity_revocation_floor_predecessor_signature_verified": identity_revocation_floor["predecessor_verified"] if identity_revocation_floor else False,
                        "runtime_pin_approval_digest_identity_revocation_floor_external_monotonic_behavior_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_status": identity_revocation_provider_review["status"] if identity_revocation_provider_review else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_provider_review_receipt_sha256": identity_revocation_provider_review["receipt_sha256"] if identity_revocation_provider_review else None,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_reviewer_id": identity_revocation_provider_review["reviewer_id"] if identity_revocation_provider_review else None,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_matches_floor_receipt": bool(identity_revocation_provider_review),
                        "runtime_pin_approval_digest_identity_revocation_provider_review_provider_identity_claim_reviewed": identity_revocation_provider_review["provider_identity_claim_reviewed"] if identity_revocation_provider_review else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_persistence_claim_reviewed": identity_revocation_provider_review["persistence_claim_reviewed"] if identity_revocation_provider_review else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_anti_rollback_claim_reviewed": identity_revocation_provider_review["anti_rollback_claim_reviewed"] if identity_revocation_provider_review else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_fail_closed_outage_claim_reviewed": identity_revocation_provider_review["fail_closed_outage_claim_reviewed"] if identity_revocation_provider_review else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_recovery_drill_claim_reviewed": identity_revocation_provider_review["recovery_drill_claim_reviewed"] if identity_revocation_provider_review else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_actual_provider_controls_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_status": "verified_authenticated_claim" if identity_revocation_provider_reviewer_binding else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_receipt_sha256": identity_revocation_provider_reviewer_binding["receipt_sha256"] if identity_revocation_provider_reviewer_binding else None,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_binding_matches": bool(identity_revocation_provider_reviewer_binding),
                        "runtime_pin_approval_digest_identity_revocation_provider_review_identity_source_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_status": identity_revocation_provider_review_evidence["status"] if identity_revocation_provider_review_evidence else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_sha256": identity_revocation_provider_review_evidence["manifest_sha256"] if identity_revocation_provider_review_evidence else None,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_status": identity_revocation_provider_review_manifest_pin["status"] if identity_revocation_provider_review_manifest_pin else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_sha256": identity_revocation_provider_review_manifest_pin["pin_sha256"] if identity_revocation_provider_review_manifest_pin else None,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_manifest_pin_matches": bool(identity_revocation_provider_review_manifest_pin),
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_count": identity_revocation_provider_review_evidence["verified_evidence_count"] if identity_revocation_provider_review_evidence else 0,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_digests_match": identity_revocation_provider_review_evidence["all_content_digests_match"] if identity_revocation_provider_review_evidence else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_semantics_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_source_receipts_verified": identity_revocation_provider_review_evidence["source_receipts_verified"] if identity_revocation_provider_review_evidence else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_source_authenticity_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_data_rights_cryptographically_verified": identity_revocation_provider_review_evidence["data_rights_cryptographically_verified"] if identity_revocation_provider_review_evidence else False,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_decisions_verified_count": identity_revocation_provider_review_evidence["rights_decisions_verified_count"] if identity_revocation_provider_review_evidence else 0,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_permitted_decisions_count": identity_revocation_provider_review_evidence["rights_permitted_decisions_count"] if identity_revocation_provider_review_evidence else 0,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_rights_denied_decisions_count": identity_revocation_provider_review_evidence["rights_denied_decisions_count"] if identity_revocation_provider_review_evidence else 0,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_source_capture_attestations_verified_count": identity_revocation_provider_review_evidence["source_capture_attestations_verified_count"] if identity_revocation_provider_review_evidence else 0,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_retriever_identity_bindings_verified_count": identity_revocation_provider_review_evidence["retriever_identity_bindings_verified_count"] if identity_revocation_provider_review_evidence else 0,
                        "runtime_pin_approval_digest_identity_revocation_provider_review_evidence_retriever_identity_policy_independently_verified": False,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_status": identity_revocation_anchor_checkpoint_pin["status"] if identity_revocation_anchor_checkpoint_pin else "not_provided",
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_sha256": identity_revocation_anchor_checkpoint_pin["pin_file_sha256"] if identity_revocation_anchor_checkpoint_pin else None,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_expires_at": identity_revocation_anchor_checkpoint_pin["expires_at"] if identity_revocation_anchor_checkpoint_pin else None,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_read_only_verified": identity_revocation_anchor_checkpoint_pin["mount"]["runtime_read_only"] if identity_revocation_anchor_checkpoint_pin else False,
                        "runtime_pin_approval_digest_identity_revocation_checkpoint_runtime_pin_matches_checkpoint": identity_revocation_anchor_checkpoint_pin["matches_checkpoint"] if identity_revocation_anchor_checkpoint_pin else False,
                    })
                from scripts.source_evidence_rights_pin_runtime_pin_approval import verify_approval
                approval_report = verify_approval(
                    source_evidence_rights_pin_head_runtime_pin_file_path,
                    receipt_path=source_evidence_rights_pin_head_approval_receipt_path,
                    signature_path=source_evidence_rights_pin_head_approval_signature_path,
                    public_key_path=source_evidence_rights_pin_head_approval_public_key_path,
                    trust_manifest_path=source_evidence_rights_pin_head_approval_trust_manifest_path,
                    trust_manifest_sha256=source_evidence_rights_pin_head_approval_trust_manifest_sha256,
                    expected_receipt_sha256=approval_digest_pin_report["approval_receipt_sha256"],
                    tenant_id=source_evidence_rights_pin_tenant_id,
                )
                rights_pin_checkpoint.update({
                    "runtime_pin_approval_status": approval_report["status"],
                    "runtime_pin_approval_receipt_sha256": approval_report["receipt_sha256"],
                    "runtime_pin_approval_approver_id": approval_report["approver_id"],
                    "runtime_pin_approval_reference": approval_report["approval_reference"],
                    "runtime_pin_approval_expires_at": approval_report["expires_at"],
                    "runtime_pin_approval_signature_verified": approval_report["signature_verified"],
                    "runtime_pin_approval_trust_manifest_verified": approval_report["trust_manifest_verified"],
                    "runtime_pin_approval_expected_digest_matched": approval_report["expected_receipt_digest_matched"],
                    "runtime_pin_approval_origin_independently_authenticated": False,
                    "runtime_pin_approval_key_custody_independently_verified": False,
                    "runtime_pin_approval_digest_pin_status": approval_digest_pin_report["status"],
                    "runtime_pin_approval_digest_pin_file_sha256": approval_digest_pin_report["pin_file_sha256"],
                    "runtime_pin_approval_digest_pin_expires_at": approval_digest_pin_report["expires_at"],
                    "runtime_pin_approval_digest_pin_mountpoint": approval_digest_pin_report["mount"]["mountpoint"],
                    "runtime_pin_approval_digest_pin_read_only_verified": approval_digest_pin_report["mount"]["runtime_read_only"],
                    "runtime_pin_approval_digest_pin_origin_independently_authenticated": False,
                    "runtime_pin_approval_digest_registry_status": "verified_current_approval_digest_pin",
                    "runtime_pin_approval_digest_registry_sha256": approval_digest_registry_report["registry_sha256"],
                    "runtime_pin_approval_digest_registry_entry_count": approval_digest_registry_report["registry_entry_count"],
                    "runtime_pin_approval_digest_registry_tenant_sequence": approval_digest_registry_report["tenant_sequence"],
                    "runtime_pin_approval_digest_registry_head_receipt_sha256": approval_digest_registry_report["head_approval_receipt_sha256"],
                    "runtime_pin_approval_digest_registry_matches_current_pin": True,
                    "runtime_pin_approval_digest_registry_mountpoint": approval_digest_registry_report["mount"]["mountpoint"],
                    "runtime_pin_approval_digest_registry_read_only_verified": approval_digest_registry_report["registry_read_only_verified"],
                    "runtime_pin_approval_digest_registry_origin_independently_authenticated": False,
                    "runtime_pin_approval_digest_checkpoint_status": approval_digest_checkpoint_report["status"],
                    "runtime_pin_approval_digest_checkpoint_sha256": approval_digest_checkpoint_report["checkpoint_sha256"],
                    "runtime_pin_approval_digest_checkpoint_sequence": approval_digest_checkpoint_report["checkpoint_sequence"],
                    "runtime_pin_approval_digest_checkpoint_owner_id": approval_digest_checkpoint_report["checkpoint_owner_id"],
                    "runtime_pin_approval_digest_checkpoint_signer_key_id": approval_digest_checkpoint_report["checkpoint_signer_key_id"],
                    "runtime_pin_approval_digest_checkpoint_trust_manifest_sha256": approval_digest_checkpoint_report["trust_manifest_sha256"],
                    "runtime_pin_approval_digest_checkpoint_succession_status": approval_digest_checkpoint_report["checkpoint_succession_status"],
                    "runtime_pin_approval_digest_checkpoint_signature_verified": approval_digest_checkpoint_report["checkpoint_signature_verified"],
                    "runtime_pin_approval_digest_checkpoint_trust_manifest_verified": approval_digest_checkpoint_report["checkpoint_trust_manifest_verified"],
                    "runtime_pin_approval_digest_checkpoint_read_only_verified": all(
                        mount["runtime_read_only"] for mount in approval_digest_checkpoint_report["mounts"].values()
                    ),
                    "runtime_pin_approval_digest_checkpoint_origin_independently_authenticated": False,
                    "runtime_pin_approval_digest_checkpoint_key_custody_independently_verified": False,
                    "runtime_pin_approval_digest_checkpoint_pin_status": approval_digest_checkpoint_pin_report["status"],
                    "runtime_pin_approval_digest_checkpoint_pin_file_sha256": approval_digest_checkpoint_pin_report["pin_file_sha256"],
                    "runtime_pin_approval_digest_checkpoint_pin_expires_at": approval_digest_checkpoint_pin_report["expires_at"],
                    "runtime_pin_approval_digest_checkpoint_pin_mountpoint": approval_digest_checkpoint_pin_report["mount"]["mountpoint"],
                    "runtime_pin_approval_digest_checkpoint_pin_read_only_verified": approval_digest_checkpoint_pin_report["mount"]["runtime_read_only"],
                    "runtime_pin_approval_digest_checkpoint_pin_matches_current_checkpoint": approval_digest_checkpoint_pin_report["matches_current_checkpoint"],
                    "runtime_pin_approval_digest_checkpoint_pin_origin_independently_authenticated": False,
                    "runtime_pin_approval_digest_checkpoint_witness_status": approval_digest_checkpoint_witness_report["status"],
                    "runtime_pin_approval_digest_checkpoint_witness_receipt_sha256": approval_digest_checkpoint_witness_report["receipt_sha256"],
                    "runtime_pin_approval_digest_checkpoint_witness_id": approval_digest_checkpoint_witness_report["witness_id"],
                    "runtime_pin_approval_digest_checkpoint_witness_reference": approval_digest_checkpoint_witness_report["witness_reference"],
                    "runtime_pin_approval_digest_checkpoint_witness_key_id": approval_digest_checkpoint_witness_report["witness_key_id"],
                    "runtime_pin_approval_digest_checkpoint_witness_trust_manifest_sha256": approval_digest_checkpoint_witness_report["trust_manifest_sha256"],
                    "runtime_pin_approval_digest_checkpoint_witness_signature_verified": approval_digest_checkpoint_witness_report["signature_verified"],
                    "runtime_pin_approval_digest_checkpoint_witness_trust_manifest_verified": approval_digest_checkpoint_witness_report["trust_manifest_verified"],
                    "runtime_pin_approval_digest_checkpoint_witness_distinct_signer_key_verified": approval_digest_checkpoint_witness_report["distinct_signer_key_verified"],
                    "runtime_pin_approval_digest_checkpoint_witness_origin_independently_authenticated": False,
                    "runtime_pin_approval_digest_checkpoint_witness_key_custody_independently_verified": False,
                    "runtime_pin_approval_digest_checkpoint_witness_custody_status": "verified_signed_key_custody_claim",
                    "runtime_pin_approval_digest_checkpoint_witness_custody_receipt_sha256": witness_custody["receipt_sha256"],
                    "runtime_pin_approval_digest_checkpoint_witness_custody_attestor_id": witness_custody["attestor_id"],
                    "runtime_pin_approval_digest_checkpoint_witness_custody_key_owner_id": witness_custody["key_owner_id"],
                    "runtime_pin_approval_digest_checkpoint_witness_custody_scope": witness_custody["custody_scope"],
                    "runtime_pin_approval_digest_checkpoint_witness_custody_provenance_method": witness_custody["provenance_method_claim"],
                    "runtime_pin_approval_digest_checkpoint_witness_custody_valid_until": witness_custody["valid_until"],
                    "runtime_pin_approval_digest_checkpoint_witness_custody_trust_manifest_sha256": witness_custody["trust_manifest_sha256"],
                    "runtime_pin_approval_digest_checkpoint_witness_custody_claim_authenticated": witness_custody["custody_claim_authenticated"],
                    "runtime_pin_approval_digest_checkpoint_witness_physical_custody_independently_observed": witness_custody["physical_custody_independently_observed"],
                })
                action = "Independently validate the runtime-pin approval source and custodian key custody."
                if action not in next_actions:
                    if len(next_actions) >= 20:
                        next_actions[-1] = action
                    else:
                        next_actions.append(action)
            action = "Independently establish the latest-head digest source and custodian key custody before claiming rollback protection."
            if action not in next_actions:
                if len(next_actions) >= 20:
                    next_actions[-1] = action
                else:
                    next_actions.append(action)
        else:
            action = "Obtain a separately pinned custodian digest for the current rights-pin checkpoint head."
            if action not in next_actions:
                if len(next_actions) >= 20:
                    next_actions[-1] = action
                else:
                    next_actions.append(action)
    else:
        action = "Supply the rights-pin database, retained checkpoint, operator key, and tenant ID to summarize checkpoint coverage."
        if action not in next_actions:
            if len(next_actions) >= 20:
                next_actions[-1] = action
            else:
                next_actions.append(action)

    result = {
        "schema": "aetherstack.operator-trial-status-report/1",
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "workflow_state": "source_integrity_attention" if not pins_verified else "source_pins_verified_authorization_pending",
        "execution_control": {
            "workflow_state_is_advisory": True,
            "next_actions_executed_automatically": False,
            "held_out_execution_triggered": False,
            "deployment_triggered": False,
        },
        "identity_acknowledgement_semantics": {
            "status_reports_freshness_and_binding_only": True,
            "grants_production_access": False,
            "activates_policy": False,
        },
        "source_integrity": {
            "status": "verified" if pins_verified else "attention",
            "verified_source_count": verified_count,
            "required_source_count": required_count,
            "issue_codes": sorted({item["code"] for item in issues}),
            "report_sha256": source_digest,
        },
        "decision_outcome": outcome_summary,
        "signer_rotation_lifecycle_review": lifecycle_review,
        "recommendation_feedback": recommendation_feedback,
        "governance_gates": {
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
            "production_gate_status": "not_evaluated_by_trial_preflight",
            "deployment_identity_configuration_acknowledgement": deployment_identity_acknowledgement,
            "controller_fetch_identity_acceptance": controller_fetch_identity,
            "external_audit_evidence_package": external_audit_package,
            "source_evidence_rights_pin_checkpoint": rights_pin_checkpoint,
        },
        "ready_for_held_out_execution": False,
        "interpretation": "Source integrity checks confirm pinned bytes and declared bindings only. They do not establish data rights, authorize held-out execution, or satisfy production gates.",
        "next_actions": next_actions,
    }
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial_input_preflight", type=Path)
    parser.add_argument("--decision-outcome-preflight", type=Path)
    parser.add_argument("--recommendation-feedback-package", type=Path)
    parser.add_argument("--trial-input-manifest", type=Path)
    parser.add_argument("--outcome-evidence", type=Path)
    parser.add_argument("--review-packet-before", type=Path)
    parser.add_argument("--review-packet-after", type=Path)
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
    parser.add_argument("--deployment-identity-acknowledgement-receipt", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-signature", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-public-key", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-registry", type=Path)
    parser.add_argument("--platform-owner-evidence-packet", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-receipt", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-signature", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-public-key", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-trust-manifest", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-trust-manifest-sha256")
    parser.add_argument("--platform-owner-evidence-acceptance-registry", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-checkpoint", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-checkpoint-signature", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-checkpoint-public-key", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--platform-owner-evidence-acceptance-checkpoint-trust-manifest-sha256")
    parser.add_argument("--platform-owner-evidence-acceptance-runtime-pin", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-receipt", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-signature", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-public-key", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-trust-manifest", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-trust-manifest-sha256")
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-registry", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-checkpoint", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-checkpoint-signature", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-checkpoint-public-key", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--platform-owner-acceptance-deployment-provenance-checkpoint-trust-manifest-sha256")
    parser.add_argument("--platform-owner-acceptance-deployment-origin-pin", type=Path)
    parser.add_argument("--runtime-identity-acceptance-registry", type=Path)
    parser.add_argument("--runtime-identity-acceptance-checkpoint", type=Path)
    parser.add_argument("--runtime-identity-acceptance-checkpoint-signature", type=Path)
    parser.add_argument("--runtime-identity-acceptance-checkpoint-public-key", type=Path)
    parser.add_argument("--runtime-identity-acceptance-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--runtime-identity-acceptance-checkpoint-trust-manifest-sha256")
    parser.add_argument("--runtime-identity-acceptance-registry-pin", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-receipt", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-signature", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-public-key", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-trust-manifest", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-trust-manifest-sha256")
    parser.add_argument("--runtime-identity-acceptance-recovery-previous-pin", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-registry", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-registry-pin", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-receipt", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-signature", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-public-key", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-trust-manifest", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-configuration-signature", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-configuration-public-key", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-configuration-trust-manifest", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-registry", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-checkpoint", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-checkpoint-signature", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-checkpoint-public-key", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-checkpoint-trust-manifest-sha256")
    parser.add_argument("--runtime-identity-acceptance-recovery-provenance-runtime-pin", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-checkpoint", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-checkpoint-signature", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-checkpoint-public-key", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-checkpoint-trust-manifest-sha256")
    parser.add_argument("--runtime-identity-acceptance-recovery-previous-checkpoint", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-previous-checkpoint-signature", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-previous-checkpoint-public-key", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-previous-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--runtime-identity-acceptance-recovery-previous-checkpoint-trust-manifest-sha256")
    parser.add_argument("--deployment-identity-acknowledgement-checkpoint", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-checkpoint-signature", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-checkpoint-public-key", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-checkpoint", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-checkpoint-signature", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-checkpoint-public-key", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-trust-manifest-sha256")
    parser.add_argument("--deployment-identity-acknowledgement-retention-receipt", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-retention-signature", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-retention-public-key", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-retention-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-retention-trust-manifest-sha256")
    parser.add_argument("--deployment-identity-acknowledgement-previous-retention-receipt", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-retention-signature", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-retention-public-key", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-retention-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-acknowledgement-previous-retention-trust-manifest-sha256")
    parser.add_argument("--deployment-identity-checkpoint-latest-anchor-receipt", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-latest-anchor-signature", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-latest-anchor-public-key", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-latest-anchor-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-latest-anchor-trust-manifest-sha256")
    parser.add_argument("--deployment-identity-checkpoint-previous-latest-anchor-receipt", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-previous-latest-anchor-signature", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-previous-latest-anchor-public-key", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-previous-latest-anchor-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-previous-latest-anchor-trust-manifest-sha256")
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-receipt", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-signature", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-public-key", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-configuration-signature", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-configuration-public-key", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-configuration-trust-manifest", type=Path)
    parser.add_argument("--deployment-identity-checkpoint-pin-provenance-registry", type=Path)
    parser.add_argument("--controller-fetch-identity-receipt", type=Path)
    parser.add_argument("--controller-fetch-identity-signature", type=Path)
    parser.add_argument("--controller-fetch-identity-public-key", type=Path)
    parser.add_argument("--controller-fetch-identity-trust-manifest", type=Path)
    parser.add_argument("--controller-fetch-identity-trust-manifest-sha256")
    parser.add_argument("--controller-fetch-identity-revocation-runbook", type=Path)
    parser.add_argument("--controller-fetch-identity-revocation-runbook-version")
    parser.add_argument("--controller-fetch-identity-environment-id")
    parser.add_argument("--controller-fetch-identity-issuer")
    parser.add_argument("--controller-fetch-identity-jwks-url")
    parser.add_argument("--controller-fetch-identity-audience")
    parser.add_argument("--controller-fetch-identity-service-subject")
    parser.add_argument("--controller-fetch-identity-tenant-id")
    parser.add_argument("--source-evidence-rights-pin-database", type=Path)
    parser.add_argument("--source-evidence-rights-pin-checkpoint", type=Path)
    parser.add_argument("--source-evidence-rights-pin-key-file", type=Path)
    parser.add_argument("--source-evidence-rights-pin-tenant-id")
    parser.add_argument("--source-evidence-rights-pin-head-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-expected-receipt-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-runtime-pin-file", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-runtime-pin-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-pin-file", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-pin-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-registry", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-registry-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-previous", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-previous-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-previous-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-previous-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-previous-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-pin", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-checkpoint-pin-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-custody-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-custody-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-custody-signer-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-custody-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-custody-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-identity-binding-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-witness-identity-binding-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-attestor-identity-binding-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-attestor-identity-binding-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-authority-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-runtime-pin", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-runtime-pin-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-runtime-pin", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-runtime-pin-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-anchor-registry", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-anchor-registry-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-previous-checkpoint", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-previous-checkpoint-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-runtime-pin", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-runtime-pin-mountinfo", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-floor-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-floor-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-floor-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-floor-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-floor-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-previous-floor-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-previous-floor-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-identity-binding-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-identity-binding-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-evidence-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-evidence-root", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-manifest-pin", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-manifest-pin-signature", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-manifest-pin-public-key", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-manifest-pin-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-manifest-pin-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-source-rights-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-source-rights-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-capture-trust-manifest", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-capture-trust-manifest-sha256")
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-previous-revocation-head-receipt", type=Path)
    parser.add_argument("--source-evidence-rights-pin-head-approval-digest-identity-previous-revocation-head-signature", type=Path)
    parser.add_argument("--external-audit-evidence-package-root", type=Path)
    parser.add_argument("--external-audit-evidence-inventory", type=Path)
    parser.add_argument("--external-audit-evidence-inventory-sha256")
    parser.add_argument("--external-audit-controller-ledger", type=Path)
    parser.add_argument("--external-audit-checkpoint-public-key-sha256")
    parser.add_argument("--external-audit-provider-public-key-sha256")
    parser.add_argument("--external-audit-attestor-public-key-sha256")
    parser.add_argument("--external-audit-custody-trust-manifest-sha256")
    parser.add_argument("--external-audit-pin-origin-review", type=Path)
    parser.add_argument("--external-audit-pin-origin-review-signature", type=Path)
    parser.add_argument("--external-audit-pin-origin-review-public-key", type=Path)
    parser.add_argument("--external-audit-pin-origin-review-trust-manifest", type=Path)
    parser.add_argument("--external-audit-pin-origin-review-trust-manifest-sha256")
    parser.add_argument("--external-audit-pin-origin-review-registry", type=Path)
    parser.add_argument("--external-audit-pin-origin-review-registry-sha256")
    parser.add_argument("--external-audit-pin-origin-inspection-manifest", type=Path)
    parser.add_argument("--external-audit-pin-origin-inspection-manifest-sha256")
    parser.add_argument("--external-audit-pin-origin-registry-checkpoint", type=Path)
    parser.add_argument("--external-audit-pin-origin-registry-checkpoint-signature", type=Path)
    parser.add_argument("--external-audit-pin-origin-registry-checkpoint-public-key", type=Path)
    parser.add_argument("--external-audit-pin-origin-registry-checkpoint-trust-manifest", type=Path)
    parser.add_argument("--external-audit-pin-origin-registry-checkpoint-trust-manifest-sha256")
    parser.add_argument("--external-audit-pin-origin-registry-checkpoint-sha256")
    parser.add_argument("--signer-rotation-lifecycle-snapshot", type=Path)
    parser.add_argument("--signer-rotation-governance-index", type=Path)
    parser.add_argument("--signer-rotation-acknowledgement", action="append", nargs=6, default=[],
                        metavar=("RECEIPT", "SIGNATURE", "PUBLIC_KEY", "TRUST_MANIFEST", "TRUST_PIN", "BOUND_SNAPSHOT"))
    parser.add_argument("--output", type=Path, help="new private report file; existing files are never replaced")
    args = parser.parse_args()
    try:
        report = summarize(
            args.trial_input_preflight, args.decision_outcome_preflight,
            signer_rotation_lifecycle_snapshot_path=args.signer_rotation_lifecycle_snapshot,
            signer_rotation_governance_index_path=args.signer_rotation_governance_index,
            signer_rotation_acknowledgement_proofs=tuple(
                (Path(receipt), Path(signature), Path(public), Path(trust), pin, Path(snapshot))
                for receipt, signature, public, trust, pin, snapshot in args.signer_rotation_acknowledgement),
            recommendation_feedback_package_path=args.recommendation_feedback_package,
            trial_input_manifest_path=args.trial_input_manifest,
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
            deployment_identity_acknowledgement_receipt_path=args.deployment_identity_acknowledgement_receipt,
            deployment_identity_acknowledgement_signature_path=args.deployment_identity_acknowledgement_signature,
            deployment_identity_acknowledgement_public_key_path=args.deployment_identity_acknowledgement_public_key,
            deployment_identity_acknowledgement_trust_manifest_path=args.deployment_identity_acknowledgement_trust_manifest,
            deployment_identity_acknowledgement_registry_path=args.deployment_identity_acknowledgement_registry,
            platform_owner_evidence_packet_path=args.platform_owner_evidence_packet,
            platform_owner_evidence_acceptance_receipt_path=args.platform_owner_evidence_acceptance_receipt,
            platform_owner_evidence_acceptance_signature_path=args.platform_owner_evidence_acceptance_signature,
            platform_owner_evidence_acceptance_public_key_path=args.platform_owner_evidence_acceptance_public_key,
            platform_owner_evidence_acceptance_trust_manifest_path=args.platform_owner_evidence_acceptance_trust_manifest,
            platform_owner_evidence_acceptance_trust_manifest_sha256=args.platform_owner_evidence_acceptance_trust_manifest_sha256,
            platform_owner_evidence_acceptance_registry_path=args.platform_owner_evidence_acceptance_registry,
            platform_owner_evidence_acceptance_checkpoint_path=args.platform_owner_evidence_acceptance_checkpoint,
            platform_owner_evidence_acceptance_checkpoint_signature_path=args.platform_owner_evidence_acceptance_checkpoint_signature,
            platform_owner_evidence_acceptance_checkpoint_public_key_path=args.platform_owner_evidence_acceptance_checkpoint_public_key,
            platform_owner_evidence_acceptance_checkpoint_trust_manifest_path=args.platform_owner_evidence_acceptance_checkpoint_trust_manifest,
            platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256=args.platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256,
            platform_owner_evidence_acceptance_runtime_pin_path=args.platform_owner_evidence_acceptance_runtime_pin,
            platform_owner_acceptance_deployment_provenance_receipt_path=args.platform_owner_acceptance_deployment_provenance_receipt,
            platform_owner_acceptance_deployment_provenance_signature_path=args.platform_owner_acceptance_deployment_provenance_signature,
            platform_owner_acceptance_deployment_provenance_public_key_path=args.platform_owner_acceptance_deployment_provenance_public_key,
            platform_owner_acceptance_deployment_provenance_trust_manifest_path=args.platform_owner_acceptance_deployment_provenance_trust_manifest,
            platform_owner_acceptance_deployment_provenance_trust_manifest_sha256=args.platform_owner_acceptance_deployment_provenance_trust_manifest_sha256,
            platform_owner_acceptance_deployment_provenance_registry_path=args.platform_owner_acceptance_deployment_provenance_registry,
            platform_owner_acceptance_deployment_provenance_checkpoint_path=args.platform_owner_acceptance_deployment_provenance_checkpoint,
            platform_owner_acceptance_deployment_provenance_checkpoint_signature_path=args.platform_owner_acceptance_deployment_provenance_checkpoint_signature,
            platform_owner_acceptance_deployment_provenance_checkpoint_public_key_path=args.platform_owner_acceptance_deployment_provenance_checkpoint_public_key,
            platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_path=args.platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest,
            platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256=args.platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256,
            platform_owner_acceptance_deployment_origin_pin_path=args.platform_owner_acceptance_deployment_origin_pin,
            runtime_identity_acceptance_registry_path=args.runtime_identity_acceptance_registry,
            runtime_identity_acceptance_checkpoint_path=args.runtime_identity_acceptance_checkpoint,
            runtime_identity_acceptance_checkpoint_signature_path=args.runtime_identity_acceptance_checkpoint_signature,
            runtime_identity_acceptance_checkpoint_public_key_path=args.runtime_identity_acceptance_checkpoint_public_key,
            runtime_identity_acceptance_checkpoint_trust_manifest_path=args.runtime_identity_acceptance_checkpoint_trust_manifest,
            runtime_identity_acceptance_checkpoint_trust_manifest_sha256=args.runtime_identity_acceptance_checkpoint_trust_manifest_sha256,
            runtime_identity_acceptance_registry_pin_path=args.runtime_identity_acceptance_registry_pin,
            runtime_identity_acceptance_recovery_receipt_path=args.runtime_identity_acceptance_recovery_receipt,
            runtime_identity_acceptance_recovery_signature_path=args.runtime_identity_acceptance_recovery_signature,
            runtime_identity_acceptance_recovery_public_key_path=args.runtime_identity_acceptance_recovery_public_key,
            runtime_identity_acceptance_recovery_trust_manifest_path=args.runtime_identity_acceptance_recovery_trust_manifest,
            runtime_identity_acceptance_recovery_trust_manifest_sha256=args.runtime_identity_acceptance_recovery_trust_manifest_sha256,
            runtime_identity_acceptance_recovery_previous_pin_path=args.runtime_identity_acceptance_recovery_previous_pin,
            runtime_identity_acceptance_recovery_registry_path=args.runtime_identity_acceptance_recovery_registry,
            runtime_identity_acceptance_recovery_registry_pin_path=args.runtime_identity_acceptance_recovery_registry_pin,
            runtime_identity_acceptance_recovery_provenance_receipt_path=args.runtime_identity_acceptance_recovery_provenance_receipt,
            runtime_identity_acceptance_recovery_provenance_signature_path=args.runtime_identity_acceptance_recovery_provenance_signature,
            runtime_identity_acceptance_recovery_provenance_public_key_path=args.runtime_identity_acceptance_recovery_provenance_public_key,
            runtime_identity_acceptance_recovery_provenance_trust_manifest_path=args.runtime_identity_acceptance_recovery_provenance_trust_manifest,
            runtime_identity_acceptance_recovery_provenance_configuration_signature_path=args.runtime_identity_acceptance_recovery_provenance_configuration_signature,
            runtime_identity_acceptance_recovery_provenance_configuration_public_key_path=args.runtime_identity_acceptance_recovery_provenance_configuration_public_key,
            runtime_identity_acceptance_recovery_provenance_configuration_trust_manifest_path=args.runtime_identity_acceptance_recovery_provenance_configuration_trust_manifest,
            runtime_identity_acceptance_recovery_provenance_registry_path=args.runtime_identity_acceptance_recovery_provenance_registry,
            runtime_identity_acceptance_recovery_provenance_checkpoint_path=args.runtime_identity_acceptance_recovery_provenance_checkpoint,
            runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path=args.runtime_identity_acceptance_recovery_provenance_checkpoint_signature,
            runtime_identity_acceptance_recovery_provenance_checkpoint_public_key_path=args.runtime_identity_acceptance_recovery_provenance_checkpoint_public_key,
            runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_path=args.runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest,
            runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_sha256=args.runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_sha256,
            runtime_identity_acceptance_recovery_provenance_runtime_pin_path=args.runtime_identity_acceptance_recovery_provenance_runtime_pin,
            runtime_identity_acceptance_recovery_checkpoint_path=args.runtime_identity_acceptance_recovery_checkpoint,
            runtime_identity_acceptance_recovery_checkpoint_signature_path=args.runtime_identity_acceptance_recovery_checkpoint_signature,
            runtime_identity_acceptance_recovery_checkpoint_public_key_path=args.runtime_identity_acceptance_recovery_checkpoint_public_key,
            runtime_identity_acceptance_recovery_checkpoint_trust_manifest_path=args.runtime_identity_acceptance_recovery_checkpoint_trust_manifest,
            runtime_identity_acceptance_recovery_checkpoint_trust_manifest_sha256=args.runtime_identity_acceptance_recovery_checkpoint_trust_manifest_sha256,
            runtime_identity_acceptance_recovery_previous_checkpoint_path=args.runtime_identity_acceptance_recovery_previous_checkpoint,
            runtime_identity_acceptance_recovery_previous_checkpoint_signature_path=args.runtime_identity_acceptance_recovery_previous_checkpoint_signature,
            runtime_identity_acceptance_recovery_previous_checkpoint_public_key_path=args.runtime_identity_acceptance_recovery_previous_checkpoint_public_key,
            runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_path=args.runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest,
            runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_sha256=args.runtime_identity_acceptance_recovery_previous_checkpoint_trust_manifest_sha256,
            deployment_identity_acknowledgement_checkpoint_path=args.deployment_identity_acknowledgement_checkpoint,
            deployment_identity_acknowledgement_checkpoint_signature_path=args.deployment_identity_acknowledgement_checkpoint_signature,
            deployment_identity_acknowledgement_checkpoint_public_key_path=args.deployment_identity_acknowledgement_checkpoint_public_key,
            deployment_identity_acknowledgement_previous_checkpoint_path=args.deployment_identity_acknowledgement_previous_checkpoint,
            deployment_identity_acknowledgement_previous_checkpoint_signature_path=args.deployment_identity_acknowledgement_previous_checkpoint_signature,
            deployment_identity_acknowledgement_previous_checkpoint_public_key_path=args.deployment_identity_acknowledgement_previous_checkpoint_public_key,
            deployment_identity_acknowledgement_previous_trust_manifest_path=args.deployment_identity_acknowledgement_previous_trust_manifest,
            deployment_identity_acknowledgement_previous_trust_manifest_sha256=args.deployment_identity_acknowledgement_previous_trust_manifest_sha256,
            deployment_identity_acknowledgement_retention_receipt_path=args.deployment_identity_acknowledgement_retention_receipt,
            deployment_identity_acknowledgement_retention_signature_path=args.deployment_identity_acknowledgement_retention_signature,
            deployment_identity_acknowledgement_retention_public_key_path=args.deployment_identity_acknowledgement_retention_public_key,
            deployment_identity_acknowledgement_retention_trust_manifest_path=args.deployment_identity_acknowledgement_retention_trust_manifest,
            deployment_identity_acknowledgement_retention_trust_manifest_sha256=args.deployment_identity_acknowledgement_retention_trust_manifest_sha256,
            deployment_identity_acknowledgement_previous_retention_receipt_path=args.deployment_identity_acknowledgement_previous_retention_receipt,
            deployment_identity_acknowledgement_previous_retention_signature_path=args.deployment_identity_acknowledgement_previous_retention_signature,
            deployment_identity_acknowledgement_previous_retention_public_key_path=args.deployment_identity_acknowledgement_previous_retention_public_key,
            deployment_identity_acknowledgement_previous_retention_trust_manifest_path=args.deployment_identity_acknowledgement_previous_retention_trust_manifest,
            deployment_identity_acknowledgement_previous_retention_trust_manifest_sha256=args.deployment_identity_acknowledgement_previous_retention_trust_manifest_sha256,
            deployment_identity_checkpoint_latest_anchor_receipt_path=args.deployment_identity_checkpoint_latest_anchor_receipt,
            deployment_identity_checkpoint_latest_anchor_signature_path=args.deployment_identity_checkpoint_latest_anchor_signature,
            deployment_identity_checkpoint_latest_anchor_public_key_path=args.deployment_identity_checkpoint_latest_anchor_public_key,
            deployment_identity_checkpoint_latest_anchor_trust_manifest_path=args.deployment_identity_checkpoint_latest_anchor_trust_manifest,
            deployment_identity_checkpoint_latest_anchor_trust_manifest_sha256=args.deployment_identity_checkpoint_latest_anchor_trust_manifest_sha256,
            deployment_identity_checkpoint_previous_latest_anchor_receipt_path=args.deployment_identity_checkpoint_previous_latest_anchor_receipt,
            deployment_identity_checkpoint_previous_latest_anchor_signature_path=args.deployment_identity_checkpoint_previous_latest_anchor_signature,
            deployment_identity_checkpoint_previous_latest_anchor_public_key_path=args.deployment_identity_checkpoint_previous_latest_anchor_public_key,
            deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_path=args.deployment_identity_checkpoint_previous_latest_anchor_trust_manifest,
            deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_sha256=args.deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_sha256,
            deployment_identity_checkpoint_pin_provenance_receipt_path=args.deployment_identity_checkpoint_pin_provenance_receipt,
            deployment_identity_checkpoint_pin_provenance_signature_path=args.deployment_identity_checkpoint_pin_provenance_signature,
            deployment_identity_checkpoint_pin_provenance_public_key_path=args.deployment_identity_checkpoint_pin_provenance_public_key,
            deployment_identity_checkpoint_pin_provenance_trust_manifest_path=args.deployment_identity_checkpoint_pin_provenance_trust_manifest,
            deployment_identity_checkpoint_pin_provenance_configuration_signature_path=args.deployment_identity_checkpoint_pin_provenance_configuration_signature,
            deployment_identity_checkpoint_pin_provenance_configuration_public_key_path=args.deployment_identity_checkpoint_pin_provenance_configuration_public_key,
            deployment_identity_checkpoint_pin_provenance_configuration_trust_manifest_path=args.deployment_identity_checkpoint_pin_provenance_configuration_trust_manifest,
            deployment_identity_checkpoint_pin_provenance_registry_path=args.deployment_identity_checkpoint_pin_provenance_registry,
            controller_fetch_identity_receipt_path=args.controller_fetch_identity_receipt,
            controller_fetch_identity_signature_path=args.controller_fetch_identity_signature,
            controller_fetch_identity_public_key_path=args.controller_fetch_identity_public_key,
            controller_fetch_identity_trust_manifest_path=args.controller_fetch_identity_trust_manifest,
            controller_fetch_identity_trust_manifest_sha256=args.controller_fetch_identity_trust_manifest_sha256,
            controller_fetch_identity_revocation_runbook_path=args.controller_fetch_identity_revocation_runbook,
            controller_fetch_identity_revocation_runbook_version=args.controller_fetch_identity_revocation_runbook_version,
            controller_fetch_identity_environment_id=args.controller_fetch_identity_environment_id,
            controller_fetch_identity_issuer=args.controller_fetch_identity_issuer,
            controller_fetch_identity_jwks_url=args.controller_fetch_identity_jwks_url,
            controller_fetch_identity_audience=args.controller_fetch_identity_audience,
            controller_fetch_identity_service_subject=args.controller_fetch_identity_service_subject,
            controller_fetch_identity_tenant_id=args.controller_fetch_identity_tenant_id,
            source_evidence_rights_pin_database_path=args.source_evidence_rights_pin_database,
            source_evidence_rights_pin_checkpoint_path=args.source_evidence_rights_pin_checkpoint,
            source_evidence_rights_pin_key_file_path=args.source_evidence_rights_pin_key_file,
            source_evidence_rights_pin_tenant_id=args.source_evidence_rights_pin_tenant_id,
            source_evidence_rights_pin_head_receipt_path=args.source_evidence_rights_pin_head_receipt,
            source_evidence_rights_pin_head_signature_path=args.source_evidence_rights_pin_head_signature,
            source_evidence_rights_pin_head_public_key_path=args.source_evidence_rights_pin_head_public_key,
            source_evidence_rights_pin_head_trust_manifest_path=args.source_evidence_rights_pin_head_trust_manifest,
            source_evidence_rights_pin_head_trust_manifest_sha256=args.source_evidence_rights_pin_head_trust_manifest_sha256,
            source_evidence_rights_pin_head_expected_receipt_sha256=args.source_evidence_rights_pin_head_expected_receipt_sha256,
            source_evidence_rights_pin_head_runtime_pin_file_path=args.source_evidence_rights_pin_head_runtime_pin_file,
            source_evidence_rights_pin_head_runtime_pin_mountinfo_path=args.source_evidence_rights_pin_head_runtime_pin_mountinfo,
            source_evidence_rights_pin_head_approval_receipt_path=args.source_evidence_rights_pin_head_approval_receipt,
            source_evidence_rights_pin_head_approval_signature_path=args.source_evidence_rights_pin_head_approval_signature,
            source_evidence_rights_pin_head_approval_public_key_path=args.source_evidence_rights_pin_head_approval_public_key,
            source_evidence_rights_pin_head_approval_trust_manifest_path=args.source_evidence_rights_pin_head_approval_trust_manifest,
            source_evidence_rights_pin_head_approval_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_pin_file_path=args.source_evidence_rights_pin_head_approval_digest_pin_file,
            source_evidence_rights_pin_head_approval_digest_pin_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_pin_mountinfo,
            source_evidence_rights_pin_head_approval_digest_registry_path=args.source_evidence_rights_pin_head_approval_digest_registry,
            source_evidence_rights_pin_head_approval_digest_registry_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_registry_mountinfo,
            source_evidence_rights_pin_head_approval_digest_checkpoint_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint,
            source_evidence_rights_pin_head_approval_digest_checkpoint_signature_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_signature,
            source_evidence_rights_pin_head_approval_digest_checkpoint_public_key_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_public_key,
            source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_checkpoint_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_checkpoint_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_mountinfo,
            source_evidence_rights_pin_head_approval_digest_checkpoint_previous_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_previous,
            source_evidence_rights_pin_head_approval_digest_checkpoint_previous_signature_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_previous_signature,
            source_evidence_rights_pin_head_approval_digest_checkpoint_previous_public_key_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_previous_public_key,
            source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_checkpoint_previous_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_checkpoint_pin_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_pin,
            source_evidence_rights_pin_head_approval_digest_checkpoint_pin_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_checkpoint_pin_mountinfo,
            source_evidence_rights_pin_head_approval_digest_witness_receipt_path=args.source_evidence_rights_pin_head_approval_digest_witness_receipt,
            source_evidence_rights_pin_head_approval_digest_witness_signature_path=args.source_evidence_rights_pin_head_approval_digest_witness_signature,
            source_evidence_rights_pin_head_approval_digest_witness_public_key_path=args.source_evidence_rights_pin_head_approval_digest_witness_public_key,
            source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_witness_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_witness_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_witness_custody_receipt_path=args.source_evidence_rights_pin_head_approval_digest_witness_custody_receipt,
            source_evidence_rights_pin_head_approval_digest_witness_custody_signature_path=args.source_evidence_rights_pin_head_approval_digest_witness_custody_signature,
            source_evidence_rights_pin_head_approval_digest_witness_custody_signer_public_key_path=args.source_evidence_rights_pin_head_approval_digest_witness_custody_signer_public_key,
            source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_witness_custody_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_witness_identity_binding_receipt_path=args.source_evidence_rights_pin_head_approval_digest_witness_identity_binding_receipt,
            source_evidence_rights_pin_head_approval_digest_witness_identity_binding_signature_path=args.source_evidence_rights_pin_head_approval_digest_witness_identity_binding_signature,
            source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_receipt_path=args.source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_receipt,
            source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_signature_path=args.source_evidence_rights_pin_head_approval_digest_attestor_identity_binding_signature,
            source_evidence_rights_pin_head_approval_digest_identity_authority_public_key_path=args.source_evidence_rights_pin_head_approval_digest_identity_authority_public_key,
            source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_receipt,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_registry_runtime_pin_mountinfo,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_receipt_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_receipt,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_public_key_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_public_key,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_runtime_pin_mountinfo,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_head_anchor_registry_mountinfo,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_public_key_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_public_key,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_checkpoint_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_mountinfo_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_checkpoint_runtime_pin_mountinfo,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_receipt,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_public_key_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_public_key,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_floor_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_receipt_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_receipt,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_previous_floor_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_public_key_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_public_key,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_receipt_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_receipt,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_identity_binding_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_root_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_evidence_root,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_signature,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_public_key_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_public_key,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_manifest_pin_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_source_rights_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_path=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest,
            source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_sha256=args.source_evidence_rights_pin_head_approval_digest_identity_revocation_provider_review_capture_trust_manifest_sha256,
            source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_receipt_path=args.source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_receipt,
            source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_signature_path=args.source_evidence_rights_pin_head_approval_digest_identity_previous_revocation_head_signature,
            external_audit_evidence_package_root_path=args.external_audit_evidence_package_root,
            external_audit_evidence_inventory_path=args.external_audit_evidence_inventory,
            external_audit_evidence_inventory_sha256=args.external_audit_evidence_inventory_sha256,
            external_audit_controller_ledger_path=args.external_audit_controller_ledger,
            external_audit_checkpoint_public_key_sha256=args.external_audit_checkpoint_public_key_sha256,
            external_audit_provider_public_key_sha256=args.external_audit_provider_public_key_sha256,
            external_audit_attestor_public_key_sha256=args.external_audit_attestor_public_key_sha256,
            external_audit_custody_trust_manifest_sha256=args.external_audit_custody_trust_manifest_sha256,
            external_audit_pin_origin_review_path=args.external_audit_pin_origin_review,
            external_audit_pin_origin_review_signature_path=args.external_audit_pin_origin_review_signature,
            external_audit_pin_origin_review_public_key_path=args.external_audit_pin_origin_review_public_key,
            external_audit_pin_origin_review_trust_manifest_path=args.external_audit_pin_origin_review_trust_manifest,
            external_audit_pin_origin_review_trust_manifest_sha256=args.external_audit_pin_origin_review_trust_manifest_sha256,
            external_audit_pin_origin_review_registry_path=args.external_audit_pin_origin_review_registry,
            external_audit_pin_origin_review_registry_sha256=args.external_audit_pin_origin_review_registry_sha256,
            external_audit_pin_origin_inspection_manifest_path=args.external_audit_pin_origin_inspection_manifest,
            external_audit_pin_origin_inspection_manifest_sha256=args.external_audit_pin_origin_inspection_manifest_sha256,
            external_audit_pin_origin_registry_checkpoint_path=args.external_audit_pin_origin_registry_checkpoint,
            external_audit_pin_origin_registry_checkpoint_signature_path=args.external_audit_pin_origin_registry_checkpoint_signature,
            external_audit_pin_origin_registry_checkpoint_public_key_path=args.external_audit_pin_origin_registry_checkpoint_public_key,
            external_audit_pin_origin_registry_checkpoint_trust_manifest_path=args.external_audit_pin_origin_registry_checkpoint_trust_manifest,
            external_audit_pin_origin_registry_checkpoint_trust_manifest_sha256=args.external_audit_pin_origin_registry_checkpoint_trust_manifest_sha256,
            external_audit_pin_origin_registry_checkpoint_sha256=args.external_audit_pin_origin_registry_checkpoint_sha256,
        )
        raw = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode("utf-8")
        if args.output is None:
            sys.stdout.buffer.write(raw)
        else:
            from scripts.safe_artifact import atomic_create_artifact
            atomic_create_artifact(args.output, raw, mode=0o600)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, ValidationError) as exc:
        print(f"operator trial summary failed: {str(exc).replace(' ', '_')}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
