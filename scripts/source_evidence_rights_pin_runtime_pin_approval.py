#!/usr/bin/env python3
"""Create, sign, and verify custodian approval for one exact rights-pin runtime pin."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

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

KIND = "source_evidence_rights_pin_runtime_pin_approval"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
SCHEMA_PATH = ROOT / "vision/schemas/source-evidence-rights-pin-runtime-pin-approval-v1.schema.json"
PIN_SCHEMA_PATH = ROOT / "vision/schemas/source-evidence-rights-pin-latest-head-runtime-pin-v1.schema.json"


def _schema(path: Path) -> dict:
    return decode_unique_json(path.read_text(encoding="utf-8"))


def _time(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"rights_pin_runtime_approval_{label}_invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"rights_pin_runtime_approval_{label}_timezone_required")
    return parsed.astimezone(timezone.utc)


def _load_pin(path: Path) -> tuple[dict, bytes]:
    raw = read_file(path, MAX_BYTES)
    value = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(_schema(PIN_SCHEMA_PATH)).validate(value)
    return value, raw


def _load_receipt(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("rights_pin_runtime_approval_receipt_must_be_object")
    Draft202012Validator(_schema(SCHEMA_PATH)).validate(value)
    if canonical_digest({key: item for key, item in value.items() if key != "receipt_sha256"}) != value["receipt_sha256"]:
        raise ValueError("rights_pin_runtime_approval_receipt_digest_mismatch")
    return value


def create_approval(pin_path: Path, *, approver_id: str, approval_reference: str,
                    trust_manifest_sha256: str, valid_for_seconds: int,
                    now: datetime | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("rights_pin_runtime_approval_validity_must_be_between_1_second_and_7_days")
    approver, reference = approver_id.strip(), approval_reference.strip()
    if not approver or len(approver) > 200 or not reference or len(reference) > 500:
        raise ValueError("rights_pin_runtime_approval_review_fields_invalid")
    if len(trust_manifest_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in trust_manifest_sha256):
        raise ValueError("rights_pin_runtime_approval_trust_manifest_sha256_invalid")
    pin, raw = _load_pin(pin_path)
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pin_expiry = _time(pin["expires_at"], "pin_expiry")
    if pin_expiry <= instant:
        raise ValueError("rights_pin_runtime_approval_pin_expired")
    expires = min(instant + timedelta(seconds=valid_for_seconds), pin_expiry)
    value = {
        "schema": "aetherstack.source-evidence-rights-pin-runtime-pin-approval/1",
        "approver_id": approver, "tenant_id": pin["tenant_id"],
        "runtime_pin_file_sha256": hashlib.sha256(raw).hexdigest(),
        "head_receipt_sha256": pin["head_receipt_sha256"],
        "approval_reference": reference,
        "reviewed_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
        "trust_manifest_sha256": trust_manifest_sha256,
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema(SCHEMA_PATH)).validate(value)
    return value


def sign_approval(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = _load_receipt(receipt_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("rights_pin_runtime_approval_requires_ed25519")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode()
    return {
        "schema": "aetherstack.external-governance-receipt-signature/1",
        "algorithm": "Ed25519", "artifact_kind": KIND,
        "artifact_sha256": receipt["receipt_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode("ascii"),
    }


def verify_approval(pin_path: Path, *, receipt_path: Path, signature_path: Path,
                    public_key_path: Path, trust_manifest_path: Path,
                    trust_manifest_sha256: str, expected_receipt_sha256: str,
                    tenant_id: str, now: datetime | None = None) -> dict:
    receipt = _load_receipt(receipt_path)
    if receipt["receipt_sha256"] != expected_receipt_sha256:
        raise ValueError("rights_pin_runtime_approval_expected_digest_mismatch")
    if receipt["tenant_id"] != tenant_id or receipt["trust_manifest_sha256"] != trust_manifest_sha256:
        raise ValueError("rights_pin_runtime_approval_tenant_or_trust_pin_mismatch")
    pin, pin_raw = _load_pin(pin_path)
    if (hashlib.sha256(pin_raw).hexdigest() != receipt["runtime_pin_file_sha256"]
            or pin["tenant_id"] != receipt["tenant_id"]
            or pin["head_receipt_sha256"] != receipt["head_receipt_sha256"]):
        raise ValueError("rights_pin_runtime_approval_does_not_bind_current_pin")
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    signature_schema = _schema(ROOT / "vision/schemas/external-governance-receipt-signature-v1.schema.json")
    Draft202012Validator(signature_schema).validate(envelope)
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("rights_pin_runtime_approval_requires_ed25519")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    if (envelope["artifact_kind"] != KIND or envelope["artifact_sha256"] != receipt["receipt_sha256"]
            or envelope["key_id"] != key_id):
        raise ValueError("rights_pin_runtime_approval_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(envelope["signature_base64"], validate=True),
                      f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode())
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("rights_pin_runtime_approval_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
                                  expected_sha256=trust_manifest_sha256, key_id=key_id,
                                  artifact_kind=KIND)
    if trust["owner"] != receipt["approver_id"]:
        raise ValueError("rights_pin_runtime_approval_trusted_owner_mismatch")
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pin_pinned_at, pin_expires_at = _time(pin["pinned_at"], "pin_pinned_at"), _time(pin["expires_at"], "pin_expiry")
    if pin_pinned_at > current or pin_expires_at <= pin_pinned_at:
        raise ValueError("rights_pin_runtime_approval_pin_validity_window_invalid")
    if (pin_expires_at - pin_pinned_at).total_seconds() > MAX_VALIDITY_SECONDS or current >= pin_expires_at:
        raise ValueError("rights_pin_runtime_approval_pin_expired_or_overlong")
    reviewed_at, expires_at = _time(receipt["reviewed_at"], "reviewed_at"), _time(receipt["expires_at"], "expires_at")
    if reviewed_at > current or expires_at <= current or expires_at <= reviewed_at:
        raise ValueError("rights_pin_runtime_approval_expired_or_not_yet_valid")
    if (expires_at - reviewed_at).total_seconds() > MAX_VALIDITY_SECONDS:
        raise ValueError("rights_pin_runtime_approval_validity_exceeds_limit")
    if expires_at > _time(pin["expires_at"], "pin_expiry"):
        raise ValueError("rights_pin_runtime_approval_outlives_pin")
    return {
        "status": "verified_current_pin_approval", "receipt_sha256": receipt["receipt_sha256"],
        "approver_id": receipt["approver_id"], "approval_reference": receipt["approval_reference"],
        "runtime_pin_file_sha256": receipt["runtime_pin_file_sha256"],
        "head_receipt_sha256": receipt["head_receipt_sha256"], "expires_at": receipt["expires_at"],
        "signature_verified": True, "trust_manifest_verified": True,
        "expected_receipt_digest_matched": True, "approval_origin_independently_authenticated": False,
        "physical_key_custody_independently_verified": False,
        "production_access_granted": False, "data_rights_verified": False,
        "held_out_execution_authorized": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--pin-file", type=Path, required=True)
    create.add_argument("--approver-id", required=True)
    create.add_argument("--approval-reference", required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("receipt", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--pin-file", type=Path, required=True)
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--signature", type=Path, required=True)
    verify.add_argument("--public-key", type=Path, required=True)
    verify.add_argument("--trust-manifest", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--expected-receipt-sha256", required=True)
    verify.add_argument("--tenant-id", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            value = create_approval(args.pin_file, approver_id=args.approver_id,
                                    approval_reference=args.approval_reference,
                                    trust_manifest_sha256=args.trust_manifest_sha256,
                                    valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"created": True, "receipt_sha256": value["receipt_sha256"], "output": str(args.output)}
        elif args.command == "sign":
            value = sign_approval(args.receipt, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"signed": True, "receipt_sha256": value["artifact_sha256"], "output": str(args.output)}
        else:
            report = verify_approval(args.pin_file, receipt_path=args.receipt,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest, trust_manifest_sha256=args.trust_manifest_sha256,
                expected_receipt_sha256=args.expected_receipt_sha256, tenant_id=args.tenant_id)
        print(json.dumps(report, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc), "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
