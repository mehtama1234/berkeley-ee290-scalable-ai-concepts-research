#!/usr/bin/env python3
"""Create, sign, and verify a reviewer-policy transition authorization."""
from __future__ import annotations

import argparse
import base64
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

KIND = "external_audit_pin_policy_rotation"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
BINDINGS = ("previous_policy_sha256", "next_policy_sha256", "previous_reviewer_key_id",
    "next_reviewer_key_id", "previous_review_sha256", "next_review_sha256", "inventory_sha256",
    "inspection_manifest_sha256")
SCHEMA_PATH = ROOT / "vision/schemas/external-audit-pin-policy-rotation-v1.schema.json"


def create_authorization(*, authorization_id: str, authorizer_id: str, bindings: dict,
                         review_sequence: int, valid_for_seconds: int,
                         now: datetime | None = None) -> dict:
    if set(bindings) != set(BINDINGS) or any(not isinstance(value, str) or len(value) != 64
            or any(char not in "0123456789abcdef" for char in value) for value in bindings.values()):
        raise ValueError("external_audit_pin_policy_rotation_binding_invalid")
    if type(review_sequence) is not int or review_sequence < 2:
        raise ValueError("external_audit_pin_policy_rotation_sequence_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("external_audit_pin_policy_rotation_validity_invalid")
    issued = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {"schema": "aetherstack.external-audit-pin-policy-rotation/1",
        "authorization_id": authorization_id.strip(), "authorizer_id": authorizer_id.strip(),
        **bindings, "review_sequence": review_sequence,
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (issued + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z")}
    if not value["authorization_id"] or not value["authorizer_id"]:
        raise ValueError("external_audit_pin_policy_rotation_identity_invalid")
    value["authorization_sha256"] = canonical_digest(value)
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def _load(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    if not isinstance(value, dict) or value.get("schema") != "aetherstack.external-audit-pin-policy-rotation/1":
        raise ValueError("external_audit_pin_policy_rotation_artifact_invalid")
    if canonical_digest({key: item for key, item in value.items() if key != "authorization_sha256"}) != value.get("authorization_sha256"):
        raise ValueError("external_audit_pin_policy_rotation_digest_mismatch")
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def sign_authorization(*, authorization_path: Path, private_key_path: Path) -> dict:
    artifact = _load(authorization_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("external_audit_pin_policy_rotation_requires_ed25519_private_key")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{artifact['authorization_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": artifact["authorization_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_authorization(*, authorization_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str,
        expected_bindings: dict, expected_sequence: int, expected_authorizer_id: str,
        now: datetime | None = None) -> dict:
    artifact = _load(authorization_path)
    if set(expected_bindings) != set(BINDINGS) or any(artifact.get(key) != value for key, value in expected_bindings.items()):
        raise ValueError("external_audit_pin_policy_rotation_scope_mismatch")
    if artifact.get("review_sequence") != expected_sequence:
        raise ValueError("external_audit_pin_policy_rotation_sequence_mismatch")
    if artifact.get("authorizer_id") != expected_authorizer_id:
        raise ValueError("external_audit_pin_policy_rotation_authorizer_mismatch")
    key = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("external_audit_pin_policy_rotation_requires_ed25519_public_key")
    key_id = hashlib.sha256(key.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    sig = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (sig.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or sig.get("algorithm") != "Ed25519" or sig.get("artifact_kind") != KIND
            or sig.get("artifact_sha256") != artifact["authorization_sha256"] or sig.get("key_id") != key_id):
        raise ValueError("external_audit_pin_policy_rotation_signature_binding_invalid")
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{artifact['authorization_sha256']}".encode()
    try:
        key.verify(base64.b64decode(sig["signature_base64"], validate=True), message)
    except (InvalidSignature, ValueError):
        raise ValueError("external_audit_pin_policy_rotation_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != expected_authorizer_id:
        raise ValueError("external_audit_pin_policy_rotation_trust_owner_mismatch")
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(artifact["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(artifact["expires_at"].replace("Z", "+00:00"))
    if issued.tzinfo is None or expires.tzinfo is None or issued > instant or expires <= instant or expires <= issued or (expires-issued).total_seconds() > MAX_VALIDITY_SECONDS:
        raise ValueError("external_audit_pin_policy_rotation_window_invalid")
    return {"status": "verified_policy_rotation_authorization", **artifact,
        "authorizer_key_id": key_id, "signature_verified": True,
        "authorization_changed": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--authorization-id", required=True)
    create.add_argument("--authorizer-id", required=True)
    create.add_argument("--bindings-json", required=True, type=Path)
    create.add_argument("--review-sequence", type=int, required=True)
    create.add_argument("--valid-for-seconds", type=int, required=True)
    create.add_argument("--output", required=True, type=Path)
    sign = commands.add_parser("sign")
    sign.add_argument("--authorization", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            value = create_authorization(authorization_id=args.authorization_id, authorizer_id=args.authorizer_id,
                bindings=decode_unique_json(read_file(args.bindings_json, MAX_BYTES).decode("utf-8")),
                review_sequence=args.review_sequence, valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            result = {"created": True, "authorization_sha256": value["authorization_sha256"]}
        else:
            value = sign_authorization(authorization_path=args.authorization, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            result = {"signed": True, "artifact_sha256": value["artifact_sha256"]}
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
