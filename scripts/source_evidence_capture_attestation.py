#!/usr/bin/env python3
"""Create, sign, and verify an accountable claim about source evidence capture."""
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
from scripts.source_evidence_contract import _validate_receipt
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "source_evidence_capture_attestation"
SCHEMA = ROOT / "vision/schemas/source-evidence-capture-attestation-v1.schema.json"
MAX_VALIDITY = 30 * 86400


def _load_attestation(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(decode_unique_json(SCHEMA.read_text()), format_checker=FormatChecker()).validate(value)
    if canonical_digest({k: v for k, v in value.items() if k != "attestation_sha256"}) != value["attestation_sha256"]:
        raise ValueError("source_evidence_capture_attestation_digest_invalid")
    return value


def create_attestation(*, source_receipt: dict, attestation_id: str, retrieved_by: str,
        capture_system_id: str, signer_trust_manifest_sha256: str,
        valid_for_seconds: int = 86400, now: datetime | None = None) -> dict:
    _validate_receipt(source_receipt, now=now)
    if not all(isinstance(v, str) and v.strip() for v in (attestation_id, retrieved_by, capture_system_id)):
        raise ValueError("source_evidence_capture_attestation_identity_invalid")
    if retrieved_by.strip() != source_receipt["retrieved_by"]:
        raise ValueError("source_evidence_capture_attestation_retriever_mismatch")
    if source_receipt["retrieval_method"] not in {"synthetic_fixture", "manual_export", "authenticated_adapter"}:
        raise ValueError("source_evidence_capture_attestation_method_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY:
        raise ValueError("source_evidence_capture_attestation_validity_invalid")
    if not isinstance(signer_trust_manifest_sha256, str) or len(signer_trust_manifest_sha256) != 64 or any(c not in "0123456789abcdef" for c in signer_trust_manifest_sha256):
        raise ValueError("source_evidence_capture_attestation_policy_pin_invalid")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {"schema": "aetherstack.source-evidence-capture-attestation/1",
        "attestation_id": attestation_id.strip(),
        "source_evidence_receipt_sha256": source_receipt["receipt_sha256"],
        "content_sha256": source_receipt["content_sha256"],
        "source_reference": source_receipt["source_reference"],
        "retrieved_by": retrieved_by.strip(),
        "retrieval_method": source_receipt["retrieval_method"],
        "capture_system_id": capture_system_id.strip(),
        "captured_at": instant.isoformat().replace("+00:00", "Z"),
        "valid_until": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "signer_trust_manifest_sha256": signer_trust_manifest_sha256}
    value["attestation_sha256"] = canonical_digest(value)
    Draft202012Validator(decode_unique_json(SCHEMA.read_text()), format_checker=FormatChecker()).validate(value)
    return value


def sign_attestation(*, attestation_path: Path, private_key_path: Path) -> dict:
    value = _load_attestation(attestation_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("source_evidence_capture_attestation_requires_ed25519")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{value['attestation_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": value["attestation_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_attestation(*, attestation_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, source_receipt_path: Path,
        content_path: Path, now: datetime | None = None) -> dict:
    value = _load_attestation(attestation_path)
    receipt = decode_unique_json(read_file(source_receipt_path, MAX_BYTES).decode("utf-8"))
    content = read_file(content_path, MAX_BYTES)
    _validate_receipt(receipt, now=now)
    content_sha = hashlib.sha256(content).hexdigest()
    if (content_sha != receipt["content_sha256"] or value["source_evidence_receipt_sha256"] != receipt["receipt_sha256"]
            or value["content_sha256"] != content_sha or value["source_reference"] != receipt["source_reference"]
            or value["retrieved_by"] != receipt["retrieved_by"] or value["retrieval_method"] != receipt["retrieval_method"]):
        raise ValueError("source_evidence_capture_attestation_source_binding_mismatch")
    if value["signer_trust_manifest_sha256"] != trust_manifest_sha256:
        raise ValueError("source_evidence_capture_attestation_policy_pin_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("source_evidence_capture_attestation_requires_ed25519")
    key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != value["attestation_sha256"] or signature.get("key_id") != key_id):
        raise ValueError("source_evidence_capture_attestation_signature_binding_invalid")
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{value['attestation_sha256']}".encode()
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True), message)
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("source_evidence_capture_attestation_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != value["retrieved_by"]:
        raise ValueError("source_evidence_capture_attestation_trust_owner_mismatch")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    captured = datetime.fromisoformat(value["captured_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(value["valid_until"].replace("Z", "+00:00"))
    if captured.tzinfo is None or expires.tzinfo is None or captured > instant or expires <= instant or expires <= captured or (expires-captured).total_seconds() > MAX_VALIDITY:
        raise ValueError("source_evidence_capture_attestation_window_invalid")
    return {"status": "verified_signed_source_capture_claim", "attestation_sha256": value["attestation_sha256"],
        "source_evidence_receipt_sha256": receipt["receipt_sha256"], "content_sha256": content_sha,
        "retrieved_by": value["retrieved_by"], "capture_system_id": value["capture_system_id"],
        "capture_signer_key_id": key_id, "capture_signer_policy_verified": True,
        "source_authenticity_independently_verified": False, "production_access_granted": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--source-receipt", type=Path, required=True); create.add_argument("--attestation-id", required=True)
    create.add_argument("--retrieved-by", required=True); create.add_argument("--capture-system-id", required=True)
    create.add_argument("--trust-manifest-sha256", required=True); create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign"); sign.add_argument("--attestation", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True); sign.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    for name in ("attestation", "signature", "public-key", "trust-manifest", "source-receipt", "content"):
        verify.add_argument("--" + name, type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            receipt = decode_unique_json(read_file(args.source_receipt, MAX_BYTES).decode("utf-8"))
            result = create_attestation(source_receipt=receipt, attestation_id=args.attestation_id,
                retrieved_by=args.retrieved_by, capture_system_id=args.capture_system_id,
                signer_trust_manifest_sha256=args.trust_manifest_sha256, valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
        elif args.command == "sign":
            result = sign_attestation(attestation_path=args.attestation, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
        else:
            result = verify_attestation(attestation_path=args.attestation, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, source_receipt_path=args.source_receipt,
                content_path=args.content)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc), "source_authenticity_independently_verified": False,
            "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
