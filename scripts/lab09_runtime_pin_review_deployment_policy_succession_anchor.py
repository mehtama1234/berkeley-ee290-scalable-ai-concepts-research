#!/usr/bin/env python3
"""Create signed succession checkpoints and short-lived pins for the Lab 09 policy registry."""
from __future__ import annotations

import argparse
import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_approval_registry import canonical_digest
from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, read_file
from scripts.lab09_runtime_pin_review_deployment_policy_registry import validate_registry
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "lab09_runtime_pin_review_deployment_policy_succession_checkpoint"
CHECKPOINT_SCHEMA = ROOT / "vision/schemas/lab09-runtime-pin-review-deployment-policy-succession-checkpoint-v1.schema.json"
HEAD_PIN_SCHEMA = ROOT / "vision/schemas/lab09-runtime-pin-review-deployment-policy-succession-head-pin-v1.schema.json"
SIGNATURE_SCHEMA = ROOT / "vision/schemas/external-governance-receipt-signature-v1.schema.json"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
MAX_PIN_SECONDS = 24 * 60 * 60


def _schema(path: Path) -> dict:
    return decode_unique_json(path.read_text(encoding="utf-8"))


def _time(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise ValueError(f"lab09_policy_succession_{label}_invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"lab09_policy_succession_{label}_timezone_required")
    return parsed.astimezone(timezone.utc)


def _digest_file(path: Path) -> str:
    return hashlib.sha256(read_file(path, MAX_BYTES)).hexdigest()


def create_checkpoint(registry_path: Path, *, owner_id: str, trust_manifest_sha256: str,
        valid_for_seconds: int = 86400, previous: dict | None = None,
        now: datetime | None = None) -> dict:
    registry_raw = read_file(registry_path, MAX_BYTES)
    entries = validate_registry(registry_raw)
    if not entries:
        raise ValueError("lab09_policy_succession_checkpoint_requires_nonempty_registry")
    owner = owner_id.strip()
    if not owner or len(owner) > 200:
        raise ValueError("lab09_policy_succession_checkpoint_owner_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("lab09_policy_succession_checkpoint_validity_invalid")
    previous_digest = None
    sequence = 1
    if previous is not None:
        Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(previous)
        if canonical_digest({key: value for key, value in previous.items() if key != "checkpoint_sha256"}) != previous["checkpoint_sha256"]:
            raise ValueError("lab09_policy_succession_previous_checkpoint_digest_invalid")
        previous_digest = previous["checkpoint_sha256"]
        sequence = previous["checkpoint_sequence"] + 1
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.lab09-runtime-pin-review-deployment-policy-succession-checkpoint/1",
        "checkpoint_sequence": sequence,
        "registry_sha256": hashlib.sha256(registry_raw).hexdigest(),
        "entry_count": len(entries),
        "head_entry_sha256": entries[-1]["entry_sha256"],
        "head_policy_sha256": entries[-1]["policy_sha256"],
        "head_policy_sequence": entries[-1]["policy_sequence"],
        "checkpoint_owner_id": owner,
        "checkpointed_at": instant.isoformat().replace("+00:00", "Z"),
        "valid_until": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "signer_trust_manifest_sha256": trust_manifest_sha256,
        "previous_checkpoint_sha256": previous_digest,
        "authorization_changed": False,
        "production_access_granted": False,
    }
    value["checkpoint_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(value)
    return value


def sign_checkpoint(checkpoint_path: Path, private_key_path: Path) -> dict:
    checkpoint = decode_unique_json(read_file(checkpoint_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(checkpoint)
    if canonical_digest({key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"}) != checkpoint["checkpoint_sha256"]:
        raise ValueError("lab09_policy_succession_checkpoint_digest_invalid")
    private = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("lab09_policy_succession_checkpoint_requires_ed25519")
    key_id = hashlib.sha256(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{checkpoint['checkpoint_sha256']}".encode()
    signature = {"schema": "aetherstack.external-governance-receipt-signature/1",
        "algorithm": "Ed25519", "artifact_kind": KIND,
        "artifact_sha256": checkpoint["checkpoint_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(private.sign(message)).decode()}
    Draft202012Validator(_schema(SIGNATURE_SCHEMA)).validate(signature)
    return signature


def _verify_signed_checkpoint(checkpoint: dict, signature: dict, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, *, now: datetime,
        require_current: bool = True) -> dict:
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(checkpoint)
    digest = canonical_digest({key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"})
    if digest != checkpoint["checkpoint_sha256"] or checkpoint["signer_trust_manifest_sha256"] != trust_manifest_sha256:
        raise ValueError("lab09_policy_succession_checkpoint_digest_or_trust_pin_invalid")
    Draft202012Validator(_schema(SIGNATURE_SCHEMA)).validate(signature)
    public_raw = read_file(public_key_path, MAX_KEY_BYTES)
    public = serialization.load_pem_public_key(public_raw)
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("lab09_policy_succession_checkpoint_requires_ed25519_public_key")
    key_id = hashlib.sha256(public.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if signature["artifact_kind"] != KIND or signature["artifact_sha256"] != digest or signature["key_id"] != key_id:
        raise ValueError("lab09_policy_succession_checkpoint_signature_binding_invalid")
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{digest}".encode()
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True), message)
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("lab09_policy_succession_checkpoint_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != checkpoint["checkpoint_owner_id"]:
        raise ValueError("lab09_policy_succession_checkpoint_signer_owner_mismatch")
    issued, expires = _time(checkpoint["checkpointed_at"], "checkpointed_at"), _time(checkpoint["valid_until"], "valid_until")
    if (issued > now or expires <= issued or (require_current and expires <= now)
            or (expires - issued).total_seconds() > MAX_VALIDITY_SECONDS):
        raise ValueError("lab09_policy_succession_checkpoint_expired_or_invalid_window")
    return {"checkpoint_sha256": digest, "checkpoint_sequence": checkpoint["checkpoint_sequence"],
        "registry_sha256": checkpoint["registry_sha256"], "entry_count": checkpoint["entry_count"],
        "head_entry_sha256": checkpoint["head_entry_sha256"],
        "head_policy_sha256": checkpoint["head_policy_sha256"],
        "head_policy_sequence": checkpoint["head_policy_sequence"],
        "checkpoint_owner_id": checkpoint["checkpoint_owner_id"], "signer_key_id": key_id,
        "valid_until": checkpoint["valid_until"], "trust_manifest_sha256": trust_manifest_sha256}


def verify_checkpoint(checkpoint_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, registry_path: Path, *,
        expected_checkpoint_sha256: str, previous_checkpoint_path: Path | None = None,
        previous_signature_path: Path | None = None, now: datetime | None = None) -> dict:
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    checkpoint = decode_unique_json(read_file(checkpoint_path, MAX_BYTES).decode("utf-8"))
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    report = _verify_signed_checkpoint(checkpoint, signature, public_key_path, trust_manifest_path,
        trust_manifest_sha256, now=instant)
    if report["checkpoint_sha256"] != expected_checkpoint_sha256:
        raise ValueError("lab09_policy_succession_checkpoint_external_digest_mismatch")
    if (previous_checkpoint_path is None) != (previous_signature_path is None):
        raise ValueError("lab09_policy_succession_checkpoint_predecessor_pair_required")
    if report["checkpoint_sequence"] == 1:
        if checkpoint["previous_checkpoint_sha256"] is not None or previous_checkpoint_path is not None:
            raise ValueError("lab09_policy_succession_initial_checkpoint_chain_invalid")
    else:
        if previous_checkpoint_path is None:
            raise ValueError("lab09_policy_succession_checkpoint_predecessor_required")
        previous = decode_unique_json(read_file(previous_checkpoint_path, MAX_BYTES).decode("utf-8"))
        previous_signature = decode_unique_json(read_file(previous_signature_path, MAX_BYTES).decode("utf-8"))
        prior = _verify_signed_checkpoint(previous, previous_signature, public_key_path,
            trust_manifest_path, trust_manifest_sha256, now=instant, require_current=False)
        if (report["checkpoint_sequence"] != prior["checkpoint_sequence"] + 1
                or checkpoint["previous_checkpoint_sha256"] != prior["checkpoint_sha256"]
                or report["checkpoint_owner_id"] != prior["checkpoint_owner_id"]):
            raise ValueError("lab09_policy_succession_checkpoint_chain_mismatch")
    registry_raw = read_file(registry_path, MAX_BYTES)
    entries = validate_registry(registry_raw)
    if (hashlib.sha256(registry_raw).hexdigest() != report["registry_sha256"]
            or len(entries) != report["entry_count"]
            or entries[-1]["entry_sha256"] != report["head_entry_sha256"]
            or entries[-1]["policy_sha256"] != report["head_policy_sha256"]
            or entries[-1]["policy_sequence"] != report["head_policy_sequence"]):
        raise ValueError("lab09_policy_succession_checkpoint_does_not_match_current_registry")
    if entries[-1]["deployment_owner_id"] == report["checkpoint_owner_id"]:
        raise ValueError("lab09_policy_succession_checkpoint_owner_not_independent")
    return {**report, "checkpoint_signature_verified": True, "registry_current_head_matched": True,
        "checkpoint_origin_independently_authenticated": False,
        "rollback_protection_independently_verified": False,
        "authorization_changed": False, "production_access_granted": False}


def create_head_pin(checkpoint_report: dict, *, pinned_by: str, approval_reference: str,
        valid_for_seconds: int = 3600, now: datetime | None = None) -> dict:
    if checkpoint_report.get("checkpoint_signature_verified") is not True or checkpoint_report.get("registry_current_head_matched") is not True:
        raise ValueError("lab09_policy_succession_head_pin_requires_verified_checkpoint")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_PIN_SECONDS:
        raise ValueError("lab09_policy_succession_head_pin_validity_invalid")
    owner, reference = pinned_by.strip(), approval_reference.strip()
    if not owner or len(owner) > 200 or not reference or len(reference) > 500:
        raise ValueError("lab09_policy_succession_head_pin_review_fields_invalid")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    expires = min(instant + timedelta(seconds=valid_for_seconds), _time(checkpoint_report["valid_until"], "checkpoint_valid_until"))
    if expires <= instant:
        raise ValueError("lab09_policy_succession_checkpoint_expired")
    value = {"schema": "aetherstack.lab09-runtime-pin-review-deployment-policy-succession-head-pin/1",
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "registry_sha256": checkpoint_report["registry_sha256"],
        "head_policy_sha256": checkpoint_report["head_policy_sha256"],
        "head_policy_sequence": checkpoint_report["head_policy_sequence"],
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
        "pinned_by": owner, "approval_reference": reference}
    Draft202012Validator(_schema(HEAD_PIN_SCHEMA)).validate(value)
    return value


def verify_head_pin(path: Path, checkpoint_report: dict, *, expected_pin_sha256: str,
        mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=os.statvfs,
        now: datetime | None = None) -> dict:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("lab09_policy_succession_head_pin_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("lab09_policy_succession_head_pin_symlink_rejected")
    parent, info = path.parent.stat(), path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or info.st_uid != parent.st_uid or info.st_uid not in {0, os.geteuid()}
            or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o022):
        raise ValueError("lab09_policy_succession_head_pin_permissions_or_owner_invalid")
    raw = read_file(path, MAX_BYTES)
    if hashlib.sha256(raw).hexdigest() != expected_pin_sha256:
        raise ValueError("lab09_policy_succession_head_pin_external_digest_mismatch")
    value = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(_schema(HEAD_PIN_SCHEMA)).validate(value)
    if any(value[key] != checkpoint_report.get(report_key) for key, report_key in {
        "checkpoint_sha256": "checkpoint_sha256", "checkpoint_sequence": "checkpoint_sequence",
        "registry_sha256": "registry_sha256", "head_policy_sha256": "head_policy_sha256",
        "head_policy_sequence": "head_policy_sequence"}.items()):
        raise ValueError("lab09_policy_succession_head_pin_mismatch")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pinned, expires = _time(value["pinned_at"], "pinned_at"), _time(value["expires_at"], "expires_at")
    checkpoint_expires = _time(checkpoint_report["valid_until"], "checkpoint_valid_until")
    if (pinned > instant or expires <= instant or expires <= pinned
            or (expires-pinned).total_seconds() > MAX_PIN_SECONDS or expires > checkpoint_expires):
        raise ValueError("lab09_policy_succession_head_pin_expired_or_invalid_window")
    mount = _read_only_mount(path, mountinfo_path, statvfs_fn)
    return {"head_pin_sha256": expected_pin_sha256, "checkpoint_sha256": value["checkpoint_sha256"],
        "checkpoint_sequence": value["checkpoint_sequence"], "registry_sha256": value["registry_sha256"],
        "head_policy_sha256": value["head_policy_sha256"], "head_policy_sequence": value["head_policy_sequence"],
        "head_pin_read_only_mount_verified": mount["runtime_read_only"],
        "head_pin_origin_independently_authenticated": False,
        "rollback_protection_independently_verified": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("checkpoint")
    create.add_argument("--registry", type=Path, required=True)
    create.add_argument("--owner-id", required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--previous-checkpoint", type=Path)
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("--checkpoint", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    for name in ("checkpoint", "signature", "public-key", "trust-manifest", "registry"):
        verify.add_argument("--" + name, type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--checkpoint-sha256", required=True)
    verify.add_argument("--previous-checkpoint", type=Path)
    verify.add_argument("--previous-signature", type=Path)
    pin = sub.add_parser("pin")
    pin.add_argument("--checkpoint-report", type=Path, required=True)
    pin.add_argument("--pinned-by", required=True)
    pin.add_argument("--approval-reference", required=True)
    pin.add_argument("--output", type=Path, required=True)
    verify_pin = sub.add_parser("verify-pin")
    verify_pin.add_argument("--pin-file", type=Path, required=True)
    verify_pin.add_argument("--pin-sha256", required=True)
    verify_pin.add_argument("--checkpoint-report", type=Path, required=True)
    verify_pin.add_argument("--mountinfo", type=Path, default=Path("/proc/self/mountinfo"))
    args = parser.parse_args(argv)
    try:
        if args.command == "checkpoint":
            previous = decode_unique_json(read_file(args.previous_checkpoint, MAX_BYTES).decode("utf-8")) if args.previous_checkpoint else None
            value = create_checkpoint(args.registry, owner_id=args.owner_id,
                trust_manifest_sha256=args.trust_manifest_sha256,
                valid_for_seconds=args.valid_for_seconds, previous=previous)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            result = {"created": True, "checkpoint_sha256": value["checkpoint_sha256"], "checkpoint_sequence": value["checkpoint_sequence"]}
        elif args.command == "sign":
            value = sign_checkpoint(args.checkpoint, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            result = {"signed": True, "artifact_sha256": value["artifact_sha256"], "key_id": value["key_id"]}
        elif args.command == "verify":
            result = verify_checkpoint(args.checkpoint, args.signature, args.public_key,
                args.trust_manifest, args.trust_manifest_sha256, args.registry,
                expected_checkpoint_sha256=args.checkpoint_sha256,
                previous_checkpoint_path=args.previous_checkpoint,
                previous_signature_path=args.previous_signature)
        elif args.command == "pin":
            report = decode_unique_json(read_file(args.checkpoint_report, MAX_BYTES).decode("utf-8"))
            value = create_head_pin(report, pinned_by=args.pinned_by, approval_reference=args.approval_reference)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            result = {"created": True, "checkpoint_sha256": value["checkpoint_sha256"], "expires_at": value["expires_at"]}
        else:
            report = decode_unique_json(read_file(args.checkpoint_report, MAX_BYTES).decode("utf-8"))
            result = verify_head_pin(args.pin_file, report, expected_pin_sha256=args.pin_sha256,
                mountinfo_path=args.mountinfo)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
