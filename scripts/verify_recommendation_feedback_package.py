#!/usr/bin/env python3
"""Rebuild and verify a recommendation feedback package from its source records."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jsonschema import ValidationError
from scripts.build_recommendation_feedback_package import build_package
from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from services.common.strict_json import decode_unique_json


def verify_package(*, package_path: Path, trial_input_manifest_path: Path,
                   source_preflight_path: Path, outcome_preflight_path: Path,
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
    raw = read_file(package_path, MAX_BYTES)
    package = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(package, dict):
        raise ValueError("package_must_be_object")
    claimed_sha = package.get("package_sha256")
    if not isinstance(claimed_sha, str) or len(claimed_sha) != 64:
        raise ValueError("package_digest_missing_or_invalid")
    digest_input = dict(package)
    del digest_input["package_sha256"]
    actual_sha = hashlib.sha256(json.dumps(
        digest_input, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    if claimed_sha != actual_sha:
        raise ValueError("package_digest_mismatch")

    expected = build_package(
        trial_input_manifest_path=trial_input_manifest_path,
        source_preflight_path=source_preflight_path,
        outcome_preflight_path=outcome_preflight_path,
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
    if package != expected:
        raise ValueError("package_does_not_match_rebuilt_source_evidence")
    return {
        "status": "verified",
        "package_sha256": actual_sha,
        "source_linkages_replayed": True,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
        "causal_interpretation": False,
        "record_independence_verified": False,
        "policy_authorization_granted": False,
        "recommendation_change_is_deployment_approval": False,
        "operator_identity_independently_authenticated": False,
        "preflight_report_signatures_verified": package.get("evidence_limits", {}).get("preflight_report_signatures_verified") is True,
        "preflight_trust_manifest_pin_approval_verified": package.get("evidence_limits", {}).get("preflight_trust_manifest_pin_approval_verified") is True,
        "pin_approval_trust_root_origin_independently_verified": False,
        "pin_approval_trust_root_pin_from_runtime_configuration": package.get("evidence_limits", {}).get("pin_approval_trust_root_pin_from_runtime_configuration") is True,
        "deployment_pin_provenance_verified": package.get("evidence_limits", {}).get("deployment_pin_provenance_verified") is True,
        "deployment_trust_manifest_origin_independently_verified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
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
    args = parser.parse_args()
    try:
        report = verify_package(
            package_path=args.package,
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
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError, ValidationError) as exc:
        print(json.dumps({"status": "invalid", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
