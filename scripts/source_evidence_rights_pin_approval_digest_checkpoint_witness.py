#!/usr/bin/env python3
"""Create, sign, and verify a second-person witness receipt for a checkpoint pointer."""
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
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "source_evidence_rights_pin_approval_digest_checkpoint_pin_witness"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
RECEIPT_SCHEMA = ROOT / "vision/schemas/source-evidence-rights-pin-approval-digest-checkpoint-witness-v1.schema.json"
PIN_SCHEMA = ROOT / "vision/schemas/source-evidence-rights-pin-approval-digest-checkpoint-pin-v1.schema.json"
SIGNATURE_SCHEMA = ROOT / "vision/schemas/external-governance-receipt-signature-v1.schema.json"


def _schema(path: Path) -> dict:
    return decode_unique_json(path.read_text(encoding="utf-8"))


def _time(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"approval_digest_checkpoint_witness_{label}_invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"approval_digest_checkpoint_witness_{label}_timezone_required")
    return parsed.astimezone(timezone.utc)


def _load_receipt(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(RECEIPT_SCHEMA)).validate(value)
    if canonical_digest({k: v for k, v in value.items() if k != "receipt_sha256"}) != value["receipt_sha256"]:
        raise ValueError("approval_digest_checkpoint_witness_receipt_digest_mismatch")
    return value


def create_witness(pin_path: Path, checkpoint_pin_report: dict, checkpoint_report: dict, *,
                   witness_id: str, witness_reference: str, trust_manifest_sha256: str,
                   valid_for_seconds: int, now: datetime | None = None) -> dict:
    witness_id, witness_reference = witness_id.strip(), witness_reference.strip()
    if (not witness_id or len(witness_id) > 200 or not witness_reference or len(witness_reference) > 500
            or witness_id == checkpoint_report.get("checkpoint_owner_id")):
        raise ValueError("approval_digest_checkpoint_witness_identity_or_reference_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("approval_digest_checkpoint_witness_validity_must_be_between_1_second_and_7_days")
    if len(trust_manifest_sha256) != 64 or any(c not in "0123456789abcdef" for c in trust_manifest_sha256):
        raise ValueError("approval_digest_checkpoint_witness_trust_manifest_digest_invalid")
    raw_pin = read_file(pin_path, MAX_BYTES)
    pin = decode_unique_json(raw_pin.decode("utf-8"))
    Draft202012Validator(_schema(PIN_SCHEMA)).validate(pin)
    if (checkpoint_pin_report.get("status") != "verified_read_only_current_checkpoint_pin"
            or checkpoint_pin_report.get("matches_current_checkpoint") is not True
            or checkpoint_pin_report.get("tenant_id") != checkpoint_report.get("tenant_id")
            or hashlib.sha256(raw_pin).hexdigest() != checkpoint_pin_report.get("pin_file_sha256")
            or pin.get("checkpoint_sha256") != checkpoint_report.get("checkpoint_sha256")
            or pin.get("tenant_id") != checkpoint_report.get("tenant_id")):
        raise ValueError("approval_digest_checkpoint_witness_requires_current_verified_pointer")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pinned_at, pin_expires = _time(pin["pinned_at"], "pointer_pinned_at"), _time(pin["expires_at"], "pointer_expires_at")
    if pinned_at > instant or pin_expires <= instant:
        raise ValueError("approval_digest_checkpoint_witness_pointer_expired_or_not_yet_valid")
    value = {
        "schema": "aetherstack.source-evidence-rights-pin-approval-digest-checkpoint-witness/1",
        "witness_id": witness_id,
        "tenant_id": pin["tenant_id"],
        "checkpoint_pin_file_sha256": hashlib.sha256(raw_pin).hexdigest(),
        "checkpoint_sha256": pin["checkpoint_sha256"],
        "checkpoint_sequence": pin["checkpoint_sequence"],
        "registry_sha256": pin["registry_sha256"],
        "tenant_sequence": pin["tenant_sequence"],
        "head_approval_receipt_sha256": pin["head_approval_receipt_sha256"],
        "witness_reference": witness_reference,
        "witnessed_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": min(instant + timedelta(seconds=valid_for_seconds), pin_expires).isoformat().replace("+00:00", "Z"),
        "trust_manifest_sha256": trust_manifest_sha256,
        "authorization_changed": False,
        "production_access_granted": False,
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema(RECEIPT_SCHEMA)).validate(value)
    return value


def sign_witness(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = _load_receipt(receipt_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("approval_digest_checkpoint_witness_requires_ed25519")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode()
    return {
        "schema": "aetherstack.external-governance-receipt-signature/1",
        "algorithm": "Ed25519", "artifact_kind": KIND,
        "artifact_sha256": receipt["receipt_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode("ascii"),
    }


def verify_witness(pin_path: Path, checkpoint_pin_report: dict, checkpoint_report: dict, *,
                   receipt_path: Path, signature_path: Path, public_key_path: Path,
                   trust_manifest_path: Path, trust_manifest_sha256: str,
                   tenant_id: str, now: datetime | None = None) -> dict:
    receipt = _load_receipt(receipt_path)
    raw_pin = read_file(pin_path, MAX_BYTES)
    pin = decode_unique_json(raw_pin.decode("utf-8"))
    if (receipt["tenant_id"] != tenant_id or pin["tenant_id"] != tenant_id
            or checkpoint_pin_report.get("tenant_id") != tenant_id
            or checkpoint_report.get("tenant_id") != tenant_id
            or receipt["trust_manifest_sha256"] != trust_manifest_sha256
            or receipt["checkpoint_pin_file_sha256"] != hashlib.sha256(raw_pin).hexdigest()
            or checkpoint_pin_report.get("pin_file_sha256") != receipt["checkpoint_pin_file_sha256"]
            or checkpoint_pin_report.get("matches_current_checkpoint") is not True
            or receipt["checkpoint_sha256"] != checkpoint_report.get("checkpoint_sha256")
            or receipt["checkpoint_sequence"] != checkpoint_report.get("checkpoint_sequence")
            or receipt["registry_sha256"] != checkpoint_report.get("registry_sha256")
            or receipt["tenant_sequence"] != checkpoint_report.get("tenant_sequence")
            or receipt["head_approval_receipt_sha256"] != checkpoint_report.get("head_approval_receipt_sha256")
            or receipt["witness_id"] == checkpoint_report.get("checkpoint_owner_id")):
        raise ValueError("approval_digest_checkpoint_witness_does_not_bind_current_pointer")
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(SIGNATURE_SCHEMA)).validate(envelope)
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("approval_digest_checkpoint_witness_requires_ed25519")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    if key_id == checkpoint_report.get("checkpoint_signer_key_id"):
        raise ValueError("approval_digest_checkpoint_witness_requires_distinct_signer_key")
    if (envelope["artifact_kind"] != KIND or envelope["artifact_sha256"] != receipt["receipt_sha256"]
            or envelope["key_id"] != key_id):
        raise ValueError("approval_digest_checkpoint_witness_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(envelope["signature_base64"], validate=True),
                      f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode())
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("approval_digest_checkpoint_witness_signature_invalid") from None
    trusted = verify_trust_manifest(
        read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND,
    )
    if trusted["owner"] != receipt["witness_id"]:
        raise ValueError("approval_digest_checkpoint_witness_trusted_owner_mismatch")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    witnessed_at, expires_at = _time(receipt["witnessed_at"], "witnessed_at"), _time(receipt["expires_at"], "expires_at")
    if witnessed_at > instant or expires_at <= instant or expires_at <= witnessed_at:
        raise ValueError("approval_digest_checkpoint_witness_expired_or_not_yet_valid")
    if (expires_at - witnessed_at).total_seconds() > MAX_VALIDITY_SECONDS:
        raise ValueError("approval_digest_checkpoint_witness_validity_exceeds_limit")
    pin_expiry = _time(pin["expires_at"], "pointer_expires_at")
    if expires_at > pin_expiry:
        raise ValueError("approval_digest_checkpoint_witness_outlives_pointer")
    return {
        "status": "verified_current_checkpoint_pointer_witness",
        "receipt_sha256": receipt["receipt_sha256"], "witness_id": receipt["witness_id"],
        "witness_reference": receipt["witness_reference"], "witness_key_id": key_id,
        "trust_manifest_sha256": trust_manifest_sha256,
        "signature_verified": True, "trust_manifest_verified": True,
        "distinct_signer_key_verified": True,
        "witness_origin_independently_authenticated": False,
        "physical_key_custody_independently_verified": False,
        "authorization_changed": False, "production_access_granted": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--pin-file", type=Path, required=True)
    create.add_argument("--pin-report", type=Path, required=True)
    create.add_argument("--checkpoint-report", type=Path, required=True)
    create.add_argument("--witness-id", required=True)
    create.add_argument("--witness-reference", required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("--receipt", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--pin-file", type=Path, required=True)
    verify.add_argument("--pin-report", type=Path, required=True)
    verify.add_argument("--checkpoint-report", type=Path, required=True)
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--signature", type=Path, required=True)
    verify.add_argument("--public-key", type=Path, required=True)
    verify.add_argument("--trust-manifest", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--tenant-id", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            receipt = create_witness(
                args.pin_file, json.loads(args.pin_report.read_text(encoding="utf-8")),
                json.loads(args.checkpoint_report.read_text(encoding="utf-8")),
                witness_id=args.witness_id, witness_reference=args.witness_reference,
                trust_manifest_sha256=args.trust_manifest_sha256,
                valid_for_seconds=args.valid_for_seconds,
            )
            atomic_create_artifact(args.output, (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            result = {"created": True, "receipt_sha256": receipt["receipt_sha256"], "output": str(args.output)}
        elif args.command == "sign":
            signature = sign_witness(args.receipt, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(signature, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            result = {"signed": True, "receipt_sha256": signature["artifact_sha256"], "output": str(args.output)}
        else:
            result = verify_witness(
                args.pin_file, json.loads(args.pin_report.read_text(encoding="utf-8")),
                json.loads(args.checkpoint_report.read_text(encoding="utf-8")),
                receipt_path=args.receipt, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, tenant_id=args.tenant_id,
            )
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc), "production_access_granted": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
