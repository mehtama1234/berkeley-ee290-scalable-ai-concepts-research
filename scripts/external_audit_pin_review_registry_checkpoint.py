#!/usr/bin/env python3
"""Create, sign, and verify an independent checkpoint of the pin-review registry head."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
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
from scripts.external_audit_pin_review_registry import validate_registry
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize, _timestamp
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "external_audit_pin_review_registry_checkpoint"
SCHEMA_PATH = ROOT / "vision/schemas/external-audit-pin-review-registry-checkpoint-v1.schema.json"


def _schema():
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def _load(path: Path) -> dict:
    checkpoint = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema()).validate(checkpoint)
    if canonical_digest({key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"}) != checkpoint["checkpoint_sha256"]:
        raise ValueError("external_audit_pin_review_registry_checkpoint_digest_mismatch")
    return checkpoint


def create_checkpoint(*, registry_path: Path, owner_id: str, trust_manifest_path: Path,
        trust_manifest_sha256: str, sequence: int = 1, previous_checkpoint_sha256: str | None = None) -> dict:
    raw = read_file(registry_path, MAX_BYTES)
    entries = validate_registry(raw)
    trust_raw = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    if hashlib.sha256(trust_raw).hexdigest() != trust_manifest_sha256:
        raise ValueError("external_audit_pin_review_registry_checkpoint_trust_pin_mismatch")
    policy = decode_unique_json(validate_and_canonicalize(trust_raw).decode("utf-8"))
    owner = owner_id.strip()
    if not owner or len(owner) > 200:
        raise ValueError("external_audit_pin_review_registry_checkpoint_owner_invalid")
    now = datetime.now(timezone.utc)
    if not any(key["owner"] == owner and KIND in key["allowed_artifacts"] and not key["revoked"]
            and _timestamp(key["valid_from"], "checkpoint_key_valid_from") <= now
            and now < _timestamp(key["valid_until"], "checkpoint_key_valid_until")
            for key in policy["keys"]):
        raise ValueError("external_audit_pin_review_registry_checkpoint_owner_not_authorized")
    if type(sequence) is not int or sequence != 1 or previous_checkpoint_sha256 is not None:
        raise ValueError("external_audit_pin_review_registry_checkpoint_chain_not_implemented")
    value = {"schema": "aetherstack.external-audit-pin-review-registry-checkpoint/1",
        "sequence": sequence, "checkpoint_owner_id": owner,
        "trust_manifest_sha256": trust_manifest_sha256,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "registry_sha256": hashlib.sha256(raw).hexdigest(), "entry_count": len(entries),
        "last_entry_sha256": entries[-1]["entry_sha256"] if entries else None,
        "previous_checkpoint_sha256": previous_checkpoint_sha256,
        "authorization_changed": False, "production_access_granted": False}
    value["checkpoint_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def sign_checkpoint(*, checkpoint_path: Path, private_key_path: Path) -> dict:
    checkpoint = _load(checkpoint_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("external_audit_pin_review_registry_checkpoint_requires_ed25519")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{checkpoint['checkpoint_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": checkpoint["checkpoint_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_checkpoint(*, checkpoint_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, registry_path: Path,
        expected_checkpoint_sha256: str) -> dict:
    checkpoint = _load(checkpoint_path)
    if checkpoint["checkpoint_sha256"] != expected_checkpoint_sha256:
        raise ValueError("external_audit_pin_review_registry_checkpoint_external_pin_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("external_audit_pin_review_registry_checkpoint_requires_ed25519")
    key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != checkpoint["checkpoint_sha256"]
            or signature.get("key_id") != key_id):
        raise ValueError("external_audit_pin_review_registry_checkpoint_signature_binding_invalid")
    try:
        message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{checkpoint['checkpoint_sha256']}".encode()
        public.verify(base64.b64decode(signature["signature_base64"], validate=True), message)
    except (InvalidSignature, ValueError):
        raise ValueError("external_audit_pin_review_registry_checkpoint_signature_invalid") from None
    if checkpoint["trust_manifest_sha256"] != trust_manifest_sha256:
        raise ValueError("external_audit_pin_review_registry_checkpoint_trust_pin_mismatch")
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND)
    if trust["owner"] != checkpoint["checkpoint_owner_id"]:
        raise ValueError("external_audit_pin_review_registry_checkpoint_signer_owner_mismatch")
    raw = read_file(registry_path, MAX_BYTES)
    entries = validate_registry(raw)
    if (hashlib.sha256(raw).hexdigest() != checkpoint["registry_sha256"]
            or len(entries) != checkpoint["entry_count"]
            or (entries[-1]["entry_sha256"] if entries else None) != checkpoint["last_entry_sha256"]):
        raise ValueError("external_audit_pin_review_registry_checkpoint_head_mismatch")
    return {"valid_checkpoint": True, "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "registry_sha256": checkpoint["registry_sha256"], "entry_count": checkpoint["entry_count"],
        "last_entry_sha256": checkpoint["last_entry_sha256"], "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": key_id, "trust_manifest_sha256": trust_manifest_sha256,
        "authorization_changed": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--registry", type=Path, required=True)
    create.add_argument("--owner-id", required=True)
    create.add_argument("--trust-manifest", type=Path, required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("--checkpoint", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    for name in ("checkpoint", "signature", "public-key", "trust-manifest", "registry"):
        verify.add_argument("--" + name, type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--checkpoint-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            result = create_checkpoint(registry_path=args.registry, owner_id=args.owner_id,
                trust_manifest_path=args.trust_manifest, trust_manifest_sha256=args.trust_manifest_sha256)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "checkpoint_sha256": result["checkpoint_sha256"]}, sort_keys=True))
        elif args.command == "sign":
            result = sign_checkpoint(checkpoint_path=args.checkpoint, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": result["artifact_sha256"]}, sort_keys=True))
        else:
            result = verify_checkpoint(checkpoint_path=args.checkpoint, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, registry_path=args.registry,
                expected_checkpoint_sha256=args.checkpoint_sha256)
            print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
