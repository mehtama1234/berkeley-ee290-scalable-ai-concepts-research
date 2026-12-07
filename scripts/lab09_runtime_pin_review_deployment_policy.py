#!/usr/bin/env python3
"""Create and verify a signed deployment policy for a Lab 09 runtime pin checkpoint."""
from __future__ import annotations

import argparse
import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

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

KIND = "lab09_runtime_pin_review_deployment_policy"
SCHEMA = ROOT / "vision/schemas/lab09-runtime-pin-review-deployment-policy-v1.schema.json"
SCHEMA_V2 = ROOT / "vision/schemas/lab09-runtime-pin-review-deployment-policy-v2.schema.json"
MAX_POLICY_SECONDS = 90 * 24 * 60 * 60


def _schema(version: int = 1) -> dict:
    path = SCHEMA_V2 if version == 2 else SCHEMA
    return decode_unique_json(path.read_text(encoding="utf-8"))


def create_policy(*, policy_id: str, deployment_owner_id: str, calibration_input_sha256: str,
        checkpoint: dict, trust_manifest_sha256: str, valid_for_seconds: int = 86400,
        sequence: int | None = None, previous_policy_sha256: str | None = None,
        now: datetime | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_POLICY_SECONDS:
        raise ValueError("lab09_runtime_pin_deployment_policy_validity_invalid")
    if not isinstance(checkpoint, dict) or checkpoint.get("calibration_input_sha256") != calibration_input_sha256:
        raise ValueError("lab09_runtime_pin_deployment_policy_checkpoint_scope_invalid")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    version = 2 if sequence is not None else 1
    if version == 2:
        if type(sequence) is not int or sequence < 1:
            raise ValueError("lab09_runtime_pin_deployment_policy_sequence_invalid")
        if (sequence == 1) != (previous_policy_sha256 is None):
            raise ValueError("lab09_runtime_pin_deployment_policy_predecessor_invalid")
    policy = {"schema": f"aetherstack.lab09-runtime-pin-review-deployment-policy/{version}",
        "policy_id": policy_id.strip(), "deployment_owner_id": deployment_owner_id.strip(),
        "calibration_input_sha256": calibration_input_sha256,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_trust_manifest_sha256": checkpoint["trust_manifest_sha256"],
        "registry_sha256": checkpoint["registry_sha256"],
        "registry_entry_count": checkpoint["entry_count"],
        "head_entry_sha256": checkpoint["head_entry_sha256"],
        "head_review_sha256": checkpoint["head_review_sha256"],
        "issued_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "trust_manifest_sha256": trust_manifest_sha256,
        "authorization_changed": False, "production_access_granted": False}
    if version == 2:
        policy["sequence"] = sequence
        policy["previous_policy_sha256"] = previous_policy_sha256
    policy["policy_sha256"] = canonical_digest(policy)
    Draft202012Validator(_schema(version)).validate(policy)
    return policy


def sign_policy(*, policy_path: Path, private_key_path: Path) -> dict:
    policy = decode_unique_json(read_file(policy_path, MAX_BYTES).decode("utf-8"))
    version = 2 if policy.get("schema") == "aetherstack.lab09-runtime-pin-review-deployment-policy/2" else 1
    Draft202012Validator(_schema(version)).validate(policy)
    if canonical_digest({key: value for key, value in policy.items() if key != "policy_sha256"}) != policy["policy_sha256"]:
        raise ValueError("lab09_runtime_pin_deployment_policy_digest_mismatch")
    private = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("lab09_runtime_pin_deployment_policy_requires_ed25519")
    key_id = hashlib.sha256(private.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{policy['policy_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": policy["policy_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(private.sign(message)).decode()}


def verify_policy(*, policy_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, expected_policy_sha256: str,
        expected_calibration_input_sha256: str, checkpoint: dict,
        expected_sequence: int | None = None, expected_previous_policy_sha256: str | None = None,
        now: datetime | None = None) -> dict:
    raw = read_file(policy_path, MAX_BYTES)
    policy = decode_unique_json(raw.decode("utf-8"))
    version = 2 if policy.get("schema") == "aetherstack.lab09-runtime-pin-review-deployment-policy/2" else 1
    Draft202012Validator(_schema(version)).validate(policy)
    digest = canonical_digest({key: value for key, value in policy.items() if key != "policy_sha256"})
    if digest != policy["policy_sha256"] or digest != expected_policy_sha256:
        raise ValueError("lab09_runtime_pin_deployment_policy_external_digest_mismatch")
    if version == 2:
        if expected_sequence is None or type(expected_sequence) is not int or expected_previous_policy_sha256 is None and expected_sequence != 1:
            raise ValueError("lab09_runtime_pin_deployment_policy_external_succession_pin_missing")
        if (policy["sequence"] != expected_sequence
                or policy["previous_policy_sha256"] != expected_previous_policy_sha256
                or (policy["sequence"] == 1) != (policy["previous_policy_sha256"] is None)):
            raise ValueError("lab09_runtime_pin_deployment_policy_succession_pin_mismatch")
    expected = {"calibration_input_sha256": expected_calibration_input_sha256,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_trust_manifest_sha256": checkpoint["trust_manifest_sha256"],
        "registry_sha256": checkpoint["registry_sha256"],
        "registry_entry_count": checkpoint["entry_count"],
        "head_entry_sha256": checkpoint["head_entry_sha256"],
        "head_review_sha256": checkpoint["head_review_sha256"],
        "trust_manifest_sha256": trust_manifest_sha256}
    if any(policy[key] != value for key, value in expected.items()):
        raise ValueError("lab09_runtime_pin_deployment_policy_checkpoint_binding_mismatch")
    if policy["deployment_owner_id"].strip() == checkpoint["checkpoint_owner_id"].strip():
        raise ValueError("lab09_runtime_pin_deployment_policy_owner_not_independent")
    issued = datetime.fromisoformat(policy["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(policy["expires_at"].replace("Z", "+00:00"))
    instant = now or datetime.now(timezone.utc)
    if (issued.tzinfo is None or expires.tzinfo is None or issued > instant or expires <= instant
            or expires <= issued or (expires - issued).total_seconds() > MAX_POLICY_SECONDS):
        raise ValueError("lab09_runtime_pin_deployment_policy_validity_invalid")
    public_raw = read_file(public_key_path, MAX_KEY_BYTES)
    public = serialization.load_pem_public_key(public_raw)
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("lab09_runtime_pin_deployment_policy_requires_ed25519_public_key")
    key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if checkpoint.get("checkpoint_signer_key_id") == key_id:
        raise ValueError("lab09_runtime_pin_deployment_policy_signer_not_independent")
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    signature_schema = decode_unique_json((ROOT / "vision/schemas/external-governance-receipt-signature-v1.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(signature_schema).validate(signature)
    if (signature["artifact_kind"] != KIND or signature["artifact_sha256"] != digest
            or signature["key_id"] != key_id):
        raise ValueError("lab09_runtime_pin_deployment_policy_signature_binding_invalid")
    from cryptography.exceptions import InvalidSignature
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True),
            f"aetherstack-external-governance-receipt-v1\0{KIND}\0{digest}".encode())
    except (InvalidSignature, binascii.Error, ValueError) as exc:
        raise ValueError("lab09_runtime_pin_deployment_policy_signature_invalid") from exc
    trust_raw = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    trust = verify_trust_manifest(trust_raw, expected_sha256=trust_manifest_sha256,
        key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != policy["deployment_owner_id"]:
        raise ValueError("lab09_runtime_pin_deployment_policy_trust_owner_mismatch")
    return {"policy_sha256": digest, "calibration_input_sha256": policy["calibration_input_sha256"],
        "deployment_owner_id": policy["deployment_owner_id"],
        "deployment_signer_key_id": key_id, "checkpoint_binding_matched": True,
        "policy_sequence": policy.get("sequence"),
        "previous_policy_sha256": policy.get("previous_policy_sha256"),
        "succession_pin_matched": version == 2,
        "deployment_policy_signature_verified": True,
        "deployment_policy_trust_manifest_origin_independently_verified": False,
        "deployment_policy_rollback_protection_independently_verified": False,
        "evidence_file_sha256": {"policy": hashlib.sha256(raw).hexdigest(),
            "signature": hashlib.sha256(read_file(signature_path, MAX_BYTES)).hexdigest(),
            "public_key": hashlib.sha256(public_raw).hexdigest(),
            "trust_manifest": hashlib.sha256(trust_raw).hexdigest()}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--checkpoint", type=Path, required=True)
    create.add_argument("--calibration-input-sha256", required=True)
    create.add_argument("--policy-id", required=True)
    create.add_argument("--deployment-owner-id", required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--sequence", type=int, help="succession sequence for policy v2")
    create.add_argument("--previous-policy-sha256", help="operator-pinned predecessor digest for policy v2")
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("--policy", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--policy", type=Path, required=True)
    verify.add_argument("--signature", type=Path, required=True)
    verify.add_argument("--public-key", type=Path, required=True)
    verify.add_argument("--trust-manifest", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--policy-sha256", required=True)
    verify.add_argument("--calibration-input-sha256", required=True)
    verify.add_argument("--checkpoint", type=Path, required=True)
    verify.add_argument("--expected-sequence", type=int, help="operator-pinned expected succession sequence for policy v2")
    verify.add_argument("--expected-previous-policy-sha256", help="operator-pinned predecessor digest for policy v2")
    args = parser.parse_args()
    try:
        if args.command == "create":
            checkpoint = decode_unique_json(read_file(args.checkpoint, MAX_BYTES).decode("utf-8"))
            value = create_policy(policy_id=args.policy_id, deployment_owner_id=args.deployment_owner_id,
                calibration_input_sha256=args.calibration_input_sha256, checkpoint=checkpoint,
                trust_manifest_sha256=args.trust_manifest_sha256, valid_for_seconds=args.valid_for_seconds,
                sequence=args.sequence, previous_policy_sha256=args.previous_policy_sha256)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode())
            result = {"created": True, "policy_sha256": value["policy_sha256"], "authorization_changed": False}
        elif args.command == "sign":
            value = sign_policy(policy_path=args.policy, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode())
            result = {"signed": True, "policy_signature_created": True, "authorization_changed": False}
        else:
            checkpoint = decode_unique_json(read_file(args.checkpoint, MAX_BYTES).decode("utf-8"))
            result = verify_policy(policy_path=args.policy, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, expected_policy_sha256=args.policy_sha256,
                expected_calibration_input_sha256=args.calibration_input_sha256, checkpoint=checkpoint,
                expected_sequence=args.expected_sequence,
                expected_previous_policy_sha256=args.expected_previous_policy_sha256)
    except (OSError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
