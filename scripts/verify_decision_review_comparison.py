#!/usr/bin/env python3
"""Verify an Ed25519 signature and optional externally pinned reviewer trust policy."""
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

from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

ARTIFACT_KIND = "decision_review_repeatability_comparison"
MAX_BYTES = 8 * 1024 * 1024
MAX_KEY_BYTES = 64 * 1024
MAX_TRUST_BYTES = 1024 * 1024


def _canonical_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _read(path: Path, max_bytes: int) -> bytes:
    _, _, content = hash_file_no_follow(path, max_bytes=max_bytes, collect_bytes=True)
    if content is None:
        raise ValueError("input_read_failed")
    return content


def verify_comparison_file(
    comparison_path: Path, signature_path: Path, public_key_path: Path, *,
    trust_manifest_path: Path | None = None, expected_trust_manifest_sha256: str | None = None,
) -> dict:
    if bool(trust_manifest_path) != bool(expected_trust_manifest_sha256):
        raise ValueError("trust manifest and independent SHA-256 pin must be supplied together")
    comparison = decode_unique_json(_read(comparison_path, MAX_BYTES).decode("utf-8"))
    if not isinstance(comparison, dict):
        raise ValueError("comparison must be a JSON object")
    comparison_schema = decode_unique_json((ROOT / "vision/schemas/decision-review-repeatability-comparison-v1.schema.json").read_text())
    Draft202012Validator.check_schema(comparison_schema)
    Draft202012Validator(comparison_schema).validate(comparison)
    actual = _canonical_digest({key: value for key, value in comparison.items() if key != "comparison_sha256"})
    if actual != comparison["comparison_sha256"]:
        raise ValueError("comparison SHA-256 mismatch")

    envelope = decode_unique_json(_read(signature_path, MAX_BYTES).decode("utf-8"))
    signature_schema = decode_unique_json((ROOT / "vision/schemas/decision-review-repeatability-comparison-signature-v1.schema.json").read_text())
    Draft202012Validator.check_schema(signature_schema)
    Draft202012Validator(signature_schema).validate(envelope)
    if envelope["artifact_kind"] != ARTIFACT_KIND or envelope["artifact_sha256"] != actual:
        raise ValueError("signature envelope does not bind to this comparison")
    public_key = serialization.load_pem_public_key(_read(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("comparison signatures require an Ed25519 public key")
    public_der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    if envelope["key_id"] != key_id:
        raise ValueError("signature key_id does not match the supplied public key")
    try:
        signature = base64.b64decode(envelope["signature_base64"], validate=True)
        public_key.verify(signature, f"aetherstack-decision-review-repeatability-comparison-signature-v1\0{ARTIFACT_KIND}\0{actual}".encode("ascii"))
    except (binascii.Error, ValueError):
        raise ValueError("signature_base64 is malformed") from None
    except InvalidSignature:
        raise ValueError("detached Ed25519 comparison signature is invalid") from None

    result = {
        "valid_comparison": True,
        "comparison_sha256": actual,
        "signature_verification": {"status": "verified", "algorithm": "Ed25519", "key_id": key_id},
        "reviewer_identity_authenticated": False,
        "reviewer_id": comparison["reviewer_disposition"]["reviewer_id"],
        "organization_policy_trusted": False,
        "comparison_interpretable": comparison["comparison_interpretable"],
        "second_person_approval_required": comparison["second_person_approval_required"],
        "authorization_changed": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    if trust_manifest_path is not None:
        trust_bytes = _read(trust_manifest_path, MAX_TRUST_BYTES)
        trust = verify_trust_manifest(trust_bytes, expected_sha256=expected_trust_manifest_sha256,
                                      key_id=key_id, artifact_kind=ARTIFACT_KIND)
        reviewer_id = comparison["reviewer_disposition"]["reviewer_id"]
        if trust["owner"] != reviewer_id:
            raise ValueError("pinned signer owner does not match the comparison reviewer_id")
        result["organization_policy_trusted"] = True
        result["reviewer_identity_authenticated"] = True
        result["comparison_interpretable"] = (
            comparison["comparison_interpretable"] and not comparison["second_person_approval_required"]
        )
        result["trust"] = trust
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("--signature", required=True, type=Path)
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--trust-manifest", type=Path)
    parser.add_argument("--trust-manifest-sha256")
    args = parser.parse_args()
    try:
        report = verify_comparison_file(
            args.comparison, args.signature, args.public_key,
            trust_manifest_path=args.trust_manifest,
            expected_trust_manifest_sha256=args.trust_manifest_sha256,
        )
    except Exception as exc:
        print(json.dumps({"valid_comparison": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
