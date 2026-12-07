#!/usr/bin/env python3
"""Create, sign, or verify an expiring custodian claim for a tenant pin checkpoint."""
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
from scripts.verify_source_evidence_rights_pin_checkpoint import verify_source_evidence_rights_pin_checkpoint
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json
from scripts.safe_artifact import atomic_create_artifact

KIND = "source_evidence_rights_pin_checkpoint_head"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
SCHEMA = "aetherstack.source-evidence-rights-pin-latest-head/1"


def _schema() -> dict:
    return decode_unique_json((ROOT / "vision/schemas/source-evidence-rights-pin-latest-head-v1.schema.json").read_text())


def _load_receipt(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("latest_head_receipt_must_be_object")
    Draft202012Validator(_schema()).validate(value)
    if canonical_digest({key: item for key, item in value.items() if key != "receipt_sha256"}) != value["receipt_sha256"]:
        raise ValueError("latest_head_receipt_digest_mismatch")
    return value


def create_head(database: Path, checkpoint_path: Path, key_file: Path, *, tenant_id: str,
                custodian_id: str, trust_manifest_sha256: str, valid_for_seconds: int,
                now: datetime | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("latest_head_validity_must_be_between_1_second_and_7_days")
    if len(trust_manifest_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in trust_manifest_sha256):
        raise ValueError("latest_head_trust_manifest_sha256_invalid")
    report = verify_source_evidence_rights_pin_checkpoint(database, checkpoint_path, key_file, tenant_id)
    if report["tenant_pin_status"] == "not_configured" or report["checkpoint_covers_current_tenant_pin"] is not True:
        raise ValueError("latest_head_requires_checkpoint_covering_current_tenant_pin")
    custodian = custodian_id.strip()
    if not custodian or len(custodian) > 200:
        raise ValueError("latest_head_custodian_id_invalid")
    observed = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {
        "schema": SCHEMA,
        "custodian_id": custodian,
        "tenant_id": tenant_id,
        "observed_at": observed.isoformat().replace("+00:00", "Z"),
        "valid_until": (observed + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "checkpoint_file_sha256": hashlib.sha256(read_file(checkpoint_path, MAX_BYTES)).hexdigest(),
        "checkpointed_audit_event_count": report["checkpointed_audit_event_count"],
        "tenant_pin_sequence": report["tenant_pin_sequence"],
        "tenant_pin_action": report["tenant_pin_action"],
        "tenant_pin_manifest_sha256": report["tenant_pin_manifest_sha256"],
        "trust_manifest_sha256": trust_manifest_sha256,
        "latest_checkpoint_claim": True,
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def sign_head(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = _load_receipt(receipt_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("latest_head_signatures_require_ed25519")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode()
    return {
        "schema": "aetherstack.external-governance-receipt-signature/1",
        "algorithm": "Ed25519", "artifact_kind": KIND,
        "artifact_sha256": receipt["receipt_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode("ascii"),
    }


def verify_head(database: Path, checkpoint_path: Path, key_file: Path, *, tenant_id: str,
                receipt_path: Path, signature_path: Path, public_key_path: Path,
                trust_manifest_path: Path, trust_manifest_sha256: str,
                expected_receipt_sha256: str, now: datetime | None = None) -> dict:
    receipt = _load_receipt(receipt_path)
    if receipt["receipt_sha256"] != expected_receipt_sha256:
        raise ValueError("latest_head_receipt_does_not_match_independent_digest_pin")
    if receipt["tenant_id"] != tenant_id:
        raise ValueError("latest_head_tenant_mismatch")
    if receipt["trust_manifest_sha256"] != trust_manifest_sha256:
        raise ValueError("latest_head_trust_manifest_pin_mismatch")
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    signature_schema = decode_unique_json((ROOT / "vision/schemas/external-governance-receipt-signature-v1.schema.json").read_text())
    Draft202012Validator(signature_schema).validate(envelope)
    public_key = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("latest_head_signatures_require_ed25519")
    der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    if (envelope["artifact_kind"] != KIND or envelope["artifact_sha256"] != receipt["receipt_sha256"]
            or envelope["key_id"] != key_id):
        raise ValueError("latest_head_signature_binding_invalid")
    try:
        public_key.verify(
            base64.b64decode(envelope["signature_base64"], validate=True),
            f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode(),
        )
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("latest_head_signature_invalid") from None
    trust = verify_trust_manifest(
        read_file(trust_manifest_path, MAX_TRUST_BYTES), expected_sha256=trust_manifest_sha256,
        key_id=key_id, artifact_kind=KIND,
    )
    if trust["owner"] != receipt["custodian_id"]:
        raise ValueError("latest_head_custodian_does_not_match_trusted_owner")
    current = now or datetime.now(timezone.utc)
    observed = datetime.fromisoformat(receipt["observed_at"].replace("Z", "+00:00"))
    valid_until = datetime.fromisoformat(receipt["valid_until"].replace("Z", "+00:00"))
    if observed.tzinfo is None or valid_until.tzinfo is None or observed > current or valid_until <= current:
        raise ValueError("latest_head_receipt_expired_or_not_yet_valid")
    if (valid_until - observed).total_seconds() > MAX_VALIDITY_SECONDS:
        raise ValueError("latest_head_validity_exceeds_seven_days")
    checkpoint_digest = hashlib.sha256(read_file(checkpoint_path, MAX_BYTES)).hexdigest()
    if checkpoint_digest != receipt["checkpoint_file_sha256"]:
        raise ValueError("latest_head_checkpoint_digest_mismatch")
    checkpoint_report = verify_source_evidence_rights_pin_checkpoint(database, checkpoint_path, key_file, tenant_id)
    if (checkpoint_report["checkpoint_covers_current_tenant_pin"] is not True
            or checkpoint_report["tenant_pin_sequence"] != receipt["tenant_pin_sequence"]
            or checkpoint_report["tenant_pin_action"] != receipt["tenant_pin_action"]
            or checkpoint_report["tenant_pin_manifest_sha256"] != receipt["tenant_pin_manifest_sha256"]
            or checkpoint_report["checkpointed_audit_event_count"] != receipt["checkpointed_audit_event_count"]):
        raise ValueError("latest_head_claim_is_stale_for_current_tenant_pin")
    return {
        "status": "verified_current_head_claim",
        "receipt_sha256": receipt["receipt_sha256"],
        "custodian_id": receipt["custodian_id"],
        "tenant_pin_sequence": receipt["tenant_pin_sequence"],
        "checkpoint_file_sha256": checkpoint_digest,
        "observed_at": receipt["observed_at"], "valid_until": receipt["valid_until"],
        "signature_verified": True, "trust_manifest_verified": True,
        "expected_head_digest_matched": True,
        "latest_head_digest_source_independently_authenticated": False,
        "custodian_key_custody_independently_verified": False,
        "external_rollback_protection": "not_independently_verified",
        "production_access_granted": False, "data_rights_verified": False,
        "held_out_execution_authorized": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--database", type=Path, required=True)
    create.add_argument("--checkpoint", type=Path, required=True)
    create.add_argument("--key-file", type=Path, required=True)
    create.add_argument("--tenant-id", required=True)
    create.add_argument("--custodian-id", required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("receipt", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--database", type=Path, required=True)
    verify.add_argument("--checkpoint", type=Path, required=True)
    verify.add_argument("--key-file", type=Path, required=True)
    verify.add_argument("--tenant-id", required=True)
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--signature", type=Path, required=True)
    verify.add_argument("--public-key", type=Path, required=True)
    verify.add_argument("--trust-manifest", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--expected-receipt-sha256", required=True,
                        help="digest from a separately maintained operator pin or handoff")
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            value = create_head(args.database, args.checkpoint, args.key_file,
                                tenant_id=args.tenant_id, custodian_id=args.custodian_id,
                                trust_manifest_sha256=args.trust_manifest_sha256,
                                valid_for_seconds=args.valid_for_seconds)
            report = {"created": True, "receipt_sha256": value["receipt_sha256"], "value": value}
            output = args.output
        elif args.command == "sign":
            value = sign_head(args.receipt, args.private_key)
            report = {"signed": True, "artifact_sha256": value["artifact_sha256"], "value": value}
            output = args.output
        else:
            report = verify_head(
                args.database, args.checkpoint, args.key_file, tenant_id=args.tenant_id,
                receipt_path=args.receipt, signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest, trust_manifest_sha256=args.trust_manifest_sha256,
                expected_receipt_sha256=args.expected_receipt_sha256,
            )
            report = {"ok": True, **report}
            output = None
        if output is not None:
            atomic_create_artifact(output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
        print(json.dumps(report, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc), "external_rollback_protection": "not_verified",
                          "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
