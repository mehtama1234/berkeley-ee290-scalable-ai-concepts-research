#!/usr/bin/env python3
"""Verify two distinct reviewers' signatures and pinned identities for cross-version compatibility."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.verify_decision_review_comparison import _read, verify_comparison_file, MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "decision_review_compatibility_approval"


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _load_public_key(path: Path) -> tuple[Ed25519PublicKey, str]:
    key = serialization.load_pem_public_key(_read(path, MAX_KEY_BYTES))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("approval signatures require Ed25519 public keys")
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return key, hashlib.sha256(der).hexdigest()


def _verify_approval_signature(approval: dict, signature_path: Path, key: Ed25519PublicKey, key_id: str) -> dict:
    envelope = decode_unique_json(_read(signature_path, MAX_BYTES).decode("utf-8"))
    schema = decode_unique_json((ROOT / "vision/schemas/decision-review-compatibility-approval-signature-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(envelope)
    if envelope["artifact_kind"] != KIND or envelope["artifact_sha256"] != approval["approval_sha256"]:
        raise ValueError("signature envelope does not bind to this approval")
    if envelope["key_id"] != key_id:
        raise ValueError("signature key_id does not match the supplied public key")
    try:
        signature = base64.b64decode(envelope["signature_base64"], validate=True)
        message = f"aetherstack-decision-review-compatibility-approval-signature-v1\0{KIND}\0{approval['approval_sha256']}".encode("ascii")
        key.verify(signature, message)
    except (binascii.Error, ValueError):
        raise ValueError("signature_base64 is malformed") from None
    except InvalidSignature:
        raise ValueError("second-person Ed25519 signature is invalid") from None
    return envelope


def verify_approval(
    comparison_path: Path, primary_signature_path: Path, primary_public_key_path: Path,
    approval_path: Path, approval_signature_path: Path, approval_public_key_path: Path,
    trust_manifest_path: Path, expected_trust_manifest_sha256: str,
) -> dict:
    primary_key, primary_key_id = _load_public_key(primary_public_key_path)
    primary = verify_comparison_file(
        comparison_path, primary_signature_path, primary_public_key_path,
        trust_manifest_path=trust_manifest_path,
        expected_trust_manifest_sha256=expected_trust_manifest_sha256,
    )
    comparison = decode_unique_json(_read(comparison_path, MAX_BYTES).decode("utf-8"))
    if (not primary["reviewer_identity_authenticated"]
            or comparison["reviewer_disposition"]["compatibility"] != "comparable"
            or comparison["same_implementation"]):
        raise ValueError("second-person approval requires a trusted cross-version comparable report")

    approval = decode_unique_json(_read(approval_path, MAX_BYTES).decode("utf-8"))
    schema = decode_unique_json((ROOT / "vision/schemas/decision-review-compatibility-approval-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(approval)
    if digest({key: value for key, value in approval.items() if key != "approval_sha256"}) != approval["approval_sha256"]:
        raise ValueError("approval SHA-256 mismatch")
    left_impl = digest(comparison["left"]["calculation_implementation"])
    right_impl = digest(comparison["right"]["calculation_implementation"])
    left_sources = comparison["left"]["calculation_implementation"].get("source_sha256", {})
    right_sources = comparison["right"]["calculation_implementation"].get("source_sha256", {})
    expected_source_evidence = [{
        "path": path,
        "left_sha256": left_sources.get(path),
        "right_sha256": right_sources.get(path),
        "changed": left_sources.get(path) != right_sources.get(path),
    } for path in sorted(set(left_sources) | set(right_sources))]
    if (approval["comparison_sha256"] != comparison["comparison_sha256"]
            or approval["primary_reviewer_id"] != comparison["reviewer_disposition"]["reviewer_id"]
            or approval["left_implementation_sha256"] != left_impl
            or approval["right_implementation_sha256"] != right_impl
            or approval["source_change_evidence"] != expected_source_evidence):
        raise ValueError("approval does not bind to the current comparison and reviewer identities")
    if approval["second_reviewer_id"] == approval["primary_reviewer_id"]:
        raise ValueError("second reviewer must differ from primary reviewer")

    approval_key, approval_key_id = _load_public_key(approval_public_key_path)
    if approval_key_id == primary_key_id:
        raise ValueError("primary and second reviewers must use distinct signing keys")
    envelope = _verify_approval_signature(approval, approval_signature_path, approval_key, approval_key_id)
    trust_bytes = _read(trust_manifest_path, MAX_TRUST_BYTES)
    trust = verify_trust_manifest(trust_bytes, expected_sha256=expected_trust_manifest_sha256,
                                  key_id=approval_key_id, artifact_kind=KIND)
    if trust["owner"] != approval["second_reviewer_id"]:
        raise ValueError("pinned signer owner does not match second_reviewer_id")
    return {
        "valid_second_person_approval": True,
        "approval_sha256": approval["approval_sha256"],
        "comparison_sha256": comparison["comparison_sha256"],
        "primary_reviewer_id": approval["primary_reviewer_id"],
        "second_reviewer_id": approval["second_reviewer_id"],
        "source_change_evidence": expected_source_evidence,
        "primary_identity_authenticated": True,
        "second_identity_authenticated": True,
        "comparison_interpretable": True,
        "primary_key_id": primary_key_id,
        "second_key_id": envelope["key_id"],
        "trust_manifest_sha256": expected_trust_manifest_sha256,
        "authorization_changed": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("approval", type=Path)
    parser.add_argument("--primary-signature", required=True, type=Path)
    parser.add_argument("--primary-public-key", required=True, type=Path)
    parser.add_argument("--second-signature", required=True, type=Path)
    parser.add_argument("--second-public-key", required=True, type=Path)
    parser.add_argument("--trust-manifest", required=True, type=Path)
    parser.add_argument("--trust-manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        result = verify_approval(
            args.comparison, args.primary_signature, args.primary_public_key,
            args.approval, args.second_signature, args.second_public_key,
            args.trust_manifest, args.trust_manifest_sha256,
        )
    except Exception as exc:
        print(json.dumps({"valid_second_person_approval": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
