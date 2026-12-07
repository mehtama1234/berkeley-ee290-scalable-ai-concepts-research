#!/usr/bin/env python3
"""Reconcile a restored provider-review package under an explicit pin policy."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import verify_manifest
from scripts.provider_review_evidence_manifest_pin import verify_pin
from services.common.strict_json import decode_unique_json


def reconcile_package(*, package_root: Path, review_path: Path,
        require_manifest_pin: bool = False,
        package_policy: dict | None = None,
        pin_path: Path | None = None, pin_signature_path: Path | None = None,
        pin_public_key_path: Path | None = None, pin_trust_manifest_path: Path | None = None,
        pin_trust_manifest_sha256: str | None = None,
        rights_trust_manifest_path: Path | None = None, rights_trust_manifest_sha256: str | None = None,
        capture_trust_manifest_path: Path | None = None, capture_trust_manifest_sha256: str | None = None,
        identity_authority_public_key_path: Path | None = None,
        identity_trust_manifest_path: Path | None = None, identity_trust_manifest_sha256: str | None = None,
        revocation_registry_receipt_path: Path | None = None,
        revocation_registry_signature_path: Path | None = None,
        expected_tenant_id: str | None = None) -> dict:
    policy_report = {"status": "not_supplied", "policy_sha256": None,
        "require_manifest_pin": False}
    if package_policy is not None:
        required_fields = {"status", "tenant_id", "sequence", "require_manifest_pin",
            "policy_sha256", "supersedes_policy_sha256", "justification", "authorization_role",
            "authorization_changed", "production_access_granted", "held_out_execution_authorized",
            "data_rights_verified", "audit_chain_integrity", "external_rollback_protection"}
        if (not isinstance(package_policy, dict) or not required_fields.issubset(package_policy)
                or package_policy.get("tenant_id") != expected_tenant_id
                or package_policy.get("audit_chain_integrity") != "verified"
                or type(package_policy.get("require_manifest_pin")) is not bool
                or package_policy.get("authorization_changed") is not False
                or package_policy.get("production_access_granted") is not False
                or package_policy.get("held_out_execution_authorized") is not False
                or package_policy.get("data_rights_verified") is not False):
            raise ValueError("provider_review_manifest_pin_policy_invalid_or_wrong_tenant")
        policy_status = package_policy.get("status")
        if policy_status == "not_configured":
            if package_policy.get("require_manifest_pin") is not False:
                raise ValueError("provider_review_manifest_pin_policy_invalid_or_wrong_tenant")
        elif policy_status == "configured":
            core = {"sequence": package_policy["sequence"],
                "require_manifest_pin": package_policy["require_manifest_pin"],
                "supersedes_policy_sha256": package_policy["supersedes_policy_sha256"],
                "justification": package_policy["justification"],
                "authorization_role": package_policy["authorization_role"],
                "authorization_changed": package_policy["authorization_changed"],
                "production_access_granted": package_policy["production_access_granted"],
                "held_out_execution_authorized": package_policy["held_out_execution_authorized"],
                "data_rights_verified": package_policy["data_rights_verified"]}
            observed_policy_sha = hashlib.sha256(json.dumps(core, sort_keys=True,
                separators=(",", ":")).encode("utf-8")).hexdigest()
            if (package_policy.get("authorization_role") != "aetherstack:trial:provider-review-package-policy-owner"
                    or type(package_policy.get("sequence")) is not int
                    or package_policy["sequence"] < 1
                    or not isinstance(package_policy.get("justification"), str)
                    or not package_policy["justification"].strip()
                    or package_policy.get("policy_sha256") != observed_policy_sha):
                raise ValueError("provider_review_manifest_pin_policy_digest_invalid")
        else:
            raise ValueError("provider_review_manifest_pin_policy_invalid_or_wrong_tenant")
        policy_report = {"status": policy_status,
            "policy_sha256": package_policy.get("policy_sha256"),
            "require_manifest_pin": package_policy["require_manifest_pin"]}
        require_manifest_pin = require_manifest_pin or package_policy["require_manifest_pin"]
    root = Path(package_root).resolve(strict=True)
    review = decode_unique_json(read_file(review_path, MAX_BYTES).decode("utf-8"))
    manifest_path = root / "provider-review-evidence-manifest.json"
    evidence_report = verify_manifest(manifest_path, root, review,
        rights_trust_manifest_path, rights_trust_manifest_sha256,
        capture_trust_manifest_path, capture_trust_manifest_sha256,
        identity_authority_public_key_path, identity_trust_manifest_path,
        identity_trust_manifest_sha256, revocation_registry_receipt_path,
        revocation_registry_signature_path, expected_tenant_id)

    pin_inputs = (pin_path, pin_signature_path, pin_public_key_path,
        pin_trust_manifest_path, pin_trust_manifest_sha256)
    pin_supplied = any(value is not None for value in pin_inputs)
    if not pin_supplied:
        packaged = (
            root / "provider-review-manifest-pin.json",
            root / "provider-review-manifest-pin-signature.json",
            root / "provider-review-manifest-pin-public-key.pem",
            root / "provider-review-manifest-pin-trust.json",
        )
        if any(path.exists() or path.is_symlink() for path in packaged):
            if not all(path.is_file() and not path.is_symlink() for path in packaged):
                raise ValueError("provider_review_manifest_pin_package_artifacts_incomplete")
            pin_path, pin_signature_path, pin_public_key_path, pin_trust_manifest_path = packaged
            pin_trust_manifest_sha256 = hashlib.sha256(
                read_file(pin_trust_manifest_path, MAX_BYTES)).hexdigest()
            pin_inputs = (pin_path, pin_signature_path, pin_public_key_path,
                pin_trust_manifest_path, pin_trust_manifest_sha256)
            pin_supplied = True
    if pin_supplied and any(value is None for value in pin_inputs):
        raise ValueError("provider_review_manifest_pin_inputs_incomplete")
    if require_manifest_pin and not pin_supplied:
        raise ValueError("provider_review_manifest_pin_required")
    if pin_supplied:
        if not expected_tenant_id:
            raise ValueError("provider_review_manifest_pin_tenant_id_required")
        pin_report = verify_pin(pin_path=pin_path, signature_path=pin_signature_path,
            public_key_path=pin_public_key_path, trust_manifest_path=pin_trust_manifest_path,
            trust_manifest_sha256=pin_trust_manifest_sha256,
            expected_review_receipt_sha256=review["receipt_sha256"],
            expected_evidence_manifest_sha256=evidence_report["manifest_sha256"],
            expected_tenant_id=expected_tenant_id)
        package_status = "verified_with_signed_manifest_pin"
    else:
        pin_report = {"status": "not_provided", "pin_sha256": None,
            "manifest_pin_verified": False}
        package_status = "verified_legacy_unpinned"
    return {"status": package_status, "evidence_manifest": evidence_report,
        "manifest_pin": pin_report, "production_authorized": False,
        "held_out_authorized": False, "data_rights_authorized": False,
        "package_policy": policy_report}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-root", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--require-manifest-pin", action="store_true")
    parser.add_argument("--package-policy-response", type=Path,
        help="Tenant-scoped JSON response from GET /provider-review/package-pin-policy")
    parser.add_argument("--manifest-pin", type=Path)
    parser.add_argument("--manifest-pin-signature", type=Path)
    parser.add_argument("--manifest-pin-public-key", type=Path)
    parser.add_argument("--manifest-pin-trust-manifest", type=Path)
    parser.add_argument("--manifest-pin-trust-manifest-sha256")
    parser.add_argument("--rights-trust-manifest", type=Path)
    parser.add_argument("--rights-trust-manifest-sha256")
    parser.add_argument("--capture-trust-manifest", type=Path)
    parser.add_argument("--capture-trust-manifest-sha256")
    parser.add_argument("--identity-authority-public-key", type=Path)
    parser.add_argument("--identity-trust-manifest", type=Path)
    parser.add_argument("--identity-trust-manifest-sha256")
    parser.add_argument("--revocation-registry-receipt", type=Path)
    parser.add_argument("--revocation-registry-signature", type=Path)
    args = parser.parse_args(argv)
    try:
        policy = (decode_unique_json(read_file(args.package_policy_response, MAX_BYTES).decode("utf-8"))
            if args.package_policy_response else None)
        report = reconcile_package(package_root=args.package_root, review_path=args.review,
            require_manifest_pin=args.require_manifest_pin, package_policy=policy,
            pin_path=args.manifest_pin,
            pin_signature_path=args.manifest_pin_signature, pin_public_key_path=args.manifest_pin_public_key,
            pin_trust_manifest_path=args.manifest_pin_trust_manifest,
            pin_trust_manifest_sha256=args.manifest_pin_trust_manifest_sha256,
            rights_trust_manifest_path=args.rights_trust_manifest,
            rights_trust_manifest_sha256=args.rights_trust_manifest_sha256,
            capture_trust_manifest_path=args.capture_trust_manifest,
            capture_trust_manifest_sha256=args.capture_trust_manifest_sha256,
            identity_authority_public_key_path=args.identity_authority_public_key,
            identity_trust_manifest_path=args.identity_trust_manifest,
            identity_trust_manifest_sha256=args.identity_trust_manifest_sha256,
            revocation_registry_receipt_path=args.revocation_registry_receipt,
            revocation_registry_signature_path=args.revocation_registry_signature,
            expected_tenant_id=args.tenant_id)
        print(json.dumps(report, sort_keys=True))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "blocked", "error": str(exc),
            "production_authorized": False, "held_out_authorized": False,
            "data_rights_authorized": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
