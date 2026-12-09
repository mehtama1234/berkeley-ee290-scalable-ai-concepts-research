#!/usr/bin/env python3
"""Create and verify a signed pin for one provider-review evidence manifest."""
from __future__ import annotations

import argparse
import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "provider_review_evidence_manifest_pin"
SCHEMA = ROOT / "vision/schemas/provider-review-evidence-manifest-pin-v1.schema.json"
MAX_VALIDITY = 30 * 86400


def _load(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(decode_unique_json(SCHEMA.read_text()), format_checker=FormatChecker()).validate(value)
    if canonical_digest({key: item for key, item in value.items() if key != "pin_sha256"}) != value["pin_sha256"]:
        raise ValueError("provider_review_manifest_pin_digest_invalid")
    return value


def create_pin(*, review_receipt_sha256: str, evidence_manifest_sha256: str,
        tenant_id: str, pinned_by: str, trust_manifest_sha256: str,
        pin_id: str, valid_for_seconds: int = 86400, now: datetime | None = None) -> dict:
    for digest in (review_receipt_sha256, evidence_manifest_sha256, trust_manifest_sha256):
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("provider_review_manifest_pin_digest_invalid")
    if not all(isinstance(value, str) and value.strip() for value in (tenant_id, pinned_by, pin_id)):
        raise ValueError("provider_review_manifest_pin_identity_invalid")
    if len(tenant_id) > 200 or len(pinned_by) > 200 or len(pin_id) > 200:
        raise ValueError("provider_review_manifest_pin_identity_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY:
        raise ValueError("provider_review_manifest_pin_validity_invalid")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {"schema": "aetherstack.provider-review-evidence-manifest-pin/1",
        "pin_id": pin_id.strip(), "review_receipt_sha256": review_receipt_sha256,
        "evidence_manifest_sha256": evidence_manifest_sha256, "tenant_id": tenant_id.strip(),
        "pinned_by": pinned_by.strip(), "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "valid_until": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "trust_manifest_sha256": trust_manifest_sha256}
    value["pin_sha256"] = canonical_digest(value)
    Draft202012Validator(decode_unique_json(SCHEMA.read_text()), format_checker=FormatChecker()).validate(value)
    return value


def sign_pin(*, pin_path: Path, private_key_path: Path) -> dict:
    pin = _load(pin_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("provider_review_manifest_pin_requires_ed25519")
    key_id = hashlib.sha256(key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{pin['pin_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": pin["pin_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_pin(*, pin_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str,
        expected_review_receipt_sha256: str, expected_evidence_manifest_sha256: str,
        expected_tenant_id: str, now: datetime | None = None) -> dict:
    pin = _load(pin_path)
    if (pin["review_receipt_sha256"] != expected_review_receipt_sha256
            or pin["evidence_manifest_sha256"] != expected_evidence_manifest_sha256
            or pin["tenant_id"] != expected_tenant_id):
        raise ValueError("provider_review_manifest_pin_binding_mismatch")
    if pin["trust_manifest_sha256"] != trust_manifest_sha256:
        raise ValueError("provider_review_manifest_pin_trust_digest_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("provider_review_manifest_pin_requires_ed25519")
    key_id = hashlib.sha256(public.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != pin["pin_sha256"] or signature.get("key_id") != key_id):
        raise ValueError("provider_review_manifest_pin_signature_binding_invalid")
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{pin['pin_sha256']}".encode()
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True), message)
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("provider_review_manifest_pin_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != pin["pinned_by"]:
        raise ValueError("provider_review_manifest_pin_trust_owner_mismatch")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pinned_at = datetime.fromisoformat(pin["pinned_at"].replace("Z", "+00:00"))
    valid_until = datetime.fromisoformat(pin["valid_until"].replace("Z", "+00:00"))
    if (pinned_at.tzinfo is None or valid_until.tzinfo is None or pinned_at > instant
            or valid_until <= instant or valid_until <= pinned_at
            or (valid_until-pinned_at).total_seconds() > MAX_VALIDITY):
        raise ValueError("provider_review_manifest_pin_validity_window_invalid")
    return {"status": "verified_signed_provider_review_manifest_pin", "pin_sha256": pin["pin_sha256"],
        "review_receipt_sha256": pin["review_receipt_sha256"],
        "evidence_manifest_sha256": pin["evidence_manifest_sha256"], "tenant_id": pin["tenant_id"],
        "pinned_by": pin["pinned_by"], "signer_key_id": key_id,
        "pin_signature_verified": True, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--review-receipt-sha256", required=True)
    create.add_argument("--evidence-manifest-sha256", required=True)
    create.add_argument("--tenant-id", required=True)
    create.add_argument("--pinned-by", required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--pin-id", required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("--pin", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--pin", type=Path, required=True)
    verify.add_argument("--signature", type=Path, required=True)
    verify.add_argument("--public-key", type=Path, required=True)
    verify.add_argument("--trust-manifest", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--review-receipt-sha256", required=True)
    verify.add_argument("--evidence-manifest-sha256", required=True)
    verify.add_argument("--tenant-id", required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            result = create_pin(review_receipt_sha256=args.review_receipt_sha256,
                evidence_manifest_sha256=args.evidence_manifest_sha256, tenant_id=args.tenant_id,
                pinned_by=args.pinned_by, trust_manifest_sha256=args.trust_manifest_sha256,
                pin_id=args.pin_id, valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode())
        elif args.command == "sign":
            result = sign_pin(pin_path=args.pin, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode())
        else:
            result = verify_pin(pin_path=args.pin, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                expected_review_receipt_sha256=args.review_receipt_sha256,
                expected_evidence_manifest_sha256=args.evidence_manifest_sha256,
                expected_tenant_id=args.tenant_id)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc), "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
