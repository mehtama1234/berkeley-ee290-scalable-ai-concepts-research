#!/usr/bin/env python3
"""Append verified Lab 09 pin-origin reviews and checkpoint their current head."""
from __future__ import annotations

import argparse
import base64
import binascii
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file
from scripts.lab09_runtime_trust_pin import verify_read_only_runtime_pin
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize, _timestamp
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

MAX_REGISTRY_BYTES = 8 * 1024 * 1024
REGISTRY_SCHEMA = "aetherstack.lab09-runtime-pin-origin-review-registry-entry/1"
CHECKPOINT_KIND = "lab09_runtime_pin_origin_review_registry_checkpoint"
REGISTRY_ENTRY_SCHEMA = ROOT / "vision/schemas/lab09-runtime-pin-origin-review-registry-entry-v1.schema.json"
CHECKPOINT_SCHEMA = ROOT / "vision/schemas/lab09-runtime-pin-origin-review-registry-checkpoint-v1.schema.json"


def _schema(path: Path) -> dict:
    return decode_unique_json(path.read_text(encoding="utf-8"))


def validate_registry(raw: bytes, *, expected_calibration_input_sha256: str) -> list[dict]:
    if len(raw) > MAX_REGISTRY_BYTES:
        raise ValueError("lab09_runtime_pin_origin_review_registry_too_large")
    if not raw:
        return []
    if not raw.endswith(b"\n"):
        raise ValueError("lab09_runtime_pin_origin_review_registry_final_entry_incomplete")
    records, previous, seen = [], None, set()
    now = datetime.now(timezone.utc)
    for sequence, line in enumerate(raw.splitlines(), 1):
        entry = decode_unique_json(line.decode("utf-8"))
        Draft202012Validator(_schema(REGISTRY_ENTRY_SCHEMA)).validate(entry)
        digest = canonical_digest({key: value for key, value in entry.items() if key != "entry_sha256"})
        if (entry["sequence"] != sequence or entry["previous_entry_sha256"] != previous
                or entry["entry_sha256"] != digest
                or entry["calibration_input_sha256"] != expected_calibration_input_sha256
                or entry["review_sha256"] in seen):
            raise ValueError("lab09_runtime_pin_origin_review_registry_chain_or_scope_invalid")
        recorded = datetime.fromisoformat(entry["recorded_at"].replace("Z", "+00:00"))
        if recorded.tzinfo is None or recorded.utcoffset() is None or recorded > now:
            raise ValueError("lab09_runtime_pin_origin_review_registry_timestamp_invalid")
        seen.add(entry["review_sha256"])
        records.append(entry)
        previous = digest
    return records


def reconcile_registry(path: Path, *, expected_calibration_input_sha256: str) -> dict:
    raw = read_file(path, MAX_REGISTRY_BYTES) if Path(path).exists() else b""
    records = validate_registry(raw, expected_calibration_input_sha256=expected_calibration_input_sha256)
    head = records[-1] if records else None
    return {"registry_sha256": hashlib.sha256(raw).hexdigest(), "entry_count": len(records),
        "head_sequence": head["sequence"] if head else None,
        "head_entry_sha256": head["entry_sha256"] if head else None,
        "head_review_sha256": head["review_sha256"] if head else None,
        "hash_chain_verified": True, "current_head_matched": False,
        "rollback_protection_independently_verified": False}


def append_verified_review(path: Path, review_report: dict) -> dict:
    if (review_report.get("reviewer_receipt_verified") is not True
            or review_report.get("runtime_pin_origin_independently_authenticated") is not False):
        raise ValueError("lab09_runtime_pin_origin_registry_requires_verified_non_authorizing_review")
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("lab09_runtime_pin_origin_registry_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("lab09_runtime_pin_origin_registry_symlink_rejected")
    parent = path.parent.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or parent.st_uid not in {0, os.geteuid()}):
        raise ValueError("lab09_runtime_pin_origin_registry_parent_permissions_invalid")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("lab09_runtime_pin_origin_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("lab09_runtime_pin_origin_registry_too_large")
        raw = b"".join(chunks)
        records = validate_registry(raw,
            expected_calibration_input_sha256=review_report["calibration_input_sha256"])
        if any(record["review_sha256"] == review_report["review_sha256"] for record in records):
            raise ValueError("lab09_runtime_pin_origin_review_already_registered")
        last = records[-1] if records else None
        entry = {"schema": REGISTRY_SCHEMA, "sequence": len(records) + 1,
            "calibration_input_sha256": review_report["calibration_input_sha256"],
            "review_sha256": review_report["review_sha256"],
            "reviewer_id": review_report["reviewer_id"],
            "reviewer_key_id": review_report["reviewer_key_id"],
            "review_trust_manifest_sha256": review_report["trust_manifest_sha256"],
            "previous_entry_sha256": last["entry_sha256"] if last else None,
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "authorization_changed": False, "production_access_granted": False}
        entry["entry_sha256"] = canonical_digest(entry)
        Draft202012Validator(_schema(REGISTRY_ENTRY_SCHEMA)).validate(entry)
        encoded = (json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("lab09_runtime_pin_origin_registry_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            remaining = remaining[os.write(fd, remaining):]
        os.fsync(fd)
        return entry
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def create_checkpoint(*, registry_path: Path, calibration_input_sha256: str,
        checkpoint_owner_id: str, trust_manifest_path: Path, trust_manifest_sha256: str) -> dict:
    registry_raw = read_file(registry_path, MAX_REGISTRY_BYTES)
    entries = validate_registry(registry_raw, expected_calibration_input_sha256=calibration_input_sha256)
    if not entries:
        raise ValueError("lab09_runtime_pin_origin_review_registry_empty")
    trust_raw = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    if hashlib.sha256(trust_raw).hexdigest() != trust_manifest_sha256:
        raise ValueError("lab09_runtime_pin_origin_checkpoint_trust_digest_mismatch")
    policy = decode_unique_json(validate_and_canonicalize(trust_raw).decode("utf-8"))
    owner = checkpoint_owner_id.strip()
    now = datetime.now(timezone.utc)
    if not any(key["owner"] == owner and CHECKPOINT_KIND in key["allowed_artifacts"]
            and not key["revoked"] and _timestamp(key["valid_from"], "checkpoint_key_valid_from") <= now
            and now < _timestamp(key["valid_until"], "checkpoint_key_valid_until") for key in policy["keys"]):
        raise ValueError("lab09_runtime_pin_origin_checkpoint_owner_not_authorized")
    value = {"schema": "aetherstack.lab09-runtime-pin-origin-review-registry-checkpoint/1",
        "calibration_input_sha256": calibration_input_sha256,
        "checkpoint_owner_id": owner, "trust_manifest_sha256": trust_manifest_sha256,
        "created_at": now.isoformat().replace("+00:00", "Z"),
        "registry_sha256": hashlib.sha256(registry_raw).hexdigest(),
        "entry_count": len(entries), "head_entry_sha256": entries[-1]["entry_sha256"],
        "head_review_sha256": entries[-1]["review_sha256"],
        "authorization_changed": False, "production_access_granted": False}
    value["checkpoint_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(value)
    return value


def sign_checkpoint(*, checkpoint_path: Path, private_key_path: Path) -> dict:
    checkpoint_raw = read_file(checkpoint_path, MAX_BYTES)
    checkpoint = decode_unique_json(checkpoint_raw.decode("utf-8"))
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(checkpoint)
    if canonical_digest({key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"}) != checkpoint["checkpoint_sha256"]:
        raise ValueError("lab09_runtime_pin_origin_checkpoint_digest_mismatch")
    private = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("lab09_runtime_pin_origin_checkpoint_requires_ed25519")
    key_id = hashlib.sha256(private.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{CHECKPOINT_KIND}\0{checkpoint['checkpoint_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": CHECKPOINT_KIND, "artifact_sha256": checkpoint["checkpoint_sha256"],
        "key_id": key_id, "signature_base64": base64.b64encode(private.sign(message)).decode()}


def verify_checkpoint(*, checkpoint_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, registry_path: Path,
        calibration_input_sha256: str, expected_checkpoint_sha256: str,
        expected_review_sha256: str, now: datetime | None = None) -> dict:
    checkpoint_raw = read_file(checkpoint_path, MAX_BYTES)
    checkpoint = decode_unique_json(checkpoint_raw.decode("utf-8"))
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(checkpoint)
    digest = canonical_digest({key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"})
    if digest != checkpoint["checkpoint_sha256"] or digest != expected_checkpoint_sha256:
        raise ValueError("lab09_runtime_pin_origin_checkpoint_external_digest_mismatch")
    if (checkpoint["calibration_input_sha256"] != calibration_input_sha256
            or checkpoint["trust_manifest_sha256"] != trust_manifest_sha256):
        raise ValueError("lab09_runtime_pin_origin_checkpoint_scope_mismatch")
    created = datetime.fromisoformat(checkpoint["created_at"].replace("Z", "+00:00"))
    instant = now or datetime.now(timezone.utc)
    if created.tzinfo is None or created.utcoffset() is None or created > instant:
        raise ValueError("lab09_runtime_pin_origin_checkpoint_timestamp_invalid")
    public_raw = read_file(public_key_path, MAX_KEY_BYTES)
    public = serialization.load_pem_public_key(public_raw)
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("lab09_runtime_pin_origin_checkpoint_requires_ed25519_public_key")
    key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    signature_raw = read_file(signature_path, MAX_BYTES)
    signature = decode_unique_json(signature_raw.decode("utf-8"))
    signature_schema = _schema(ROOT / "vision/schemas/external-governance-receipt-signature-v1.schema.json")
    Draft202012Validator(signature_schema).validate(signature)
    if (signature["artifact_kind"] != CHECKPOINT_KIND or signature["artifact_sha256"] != digest
            or signature["key_id"] != key_id):
        raise ValueError("lab09_runtime_pin_origin_checkpoint_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True),
            f"aetherstack-external-governance-receipt-v1\0{CHECKPOINT_KIND}\0{digest}".encode())
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("lab09_runtime_pin_origin_checkpoint_signature_invalid") from None
    trust_raw = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    trust = verify_trust_manifest(trust_raw, expected_sha256=trust_manifest_sha256,
        key_id=key_id, artifact_kind=CHECKPOINT_KIND, now=now)
    if trust["owner"] != checkpoint["checkpoint_owner_id"]:
        raise ValueError("lab09_runtime_pin_origin_checkpoint_owner_mismatch")
    registry_raw = read_file(registry_path, MAX_REGISTRY_BYTES)
    entries = validate_registry(registry_raw, expected_calibration_input_sha256=calibration_input_sha256)
    if not entries:
        raise ValueError("lab09_runtime_pin_origin_review_registry_empty")
    if (hashlib.sha256(registry_raw).hexdigest() != checkpoint["registry_sha256"]
            or len(entries) != checkpoint["entry_count"]
            or entries[-1]["entry_sha256"] != checkpoint["head_entry_sha256"]
            or entries[-1]["review_sha256"] != checkpoint["head_review_sha256"]
            or checkpoint["head_review_sha256"] != expected_review_sha256):
        raise ValueError("lab09_runtime_pin_origin_checkpoint_does_not_match_current_registry_head")
    return {"checkpoint_sha256": digest, "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": key_id, "trust_manifest_sha256": trust_manifest_sha256,
        "registry_sha256": hashlib.sha256(registry_raw).hexdigest(), "entry_count": len(entries),
        "head_entry_sha256": entries[-1]["entry_sha256"], "head_review_sha256": entries[-1]["review_sha256"],
        "current_head_matched": True,
        "rollback_protection_independently_verified": False,
        "checkpoint_origin_independently_authenticated": False,
        "evidence_file_sha256": {"checkpoint": hashlib.sha256(checkpoint_raw).hexdigest(),
            "signature": hashlib.sha256(signature_raw).hexdigest(),
            "public_key": hashlib.sha256(public_raw).hexdigest(),
            "trust_manifest": hashlib.sha256(trust_raw).hexdigest(),
            "registry": hashlib.sha256(registry_raw).hexdigest()}}


def verify_read_only_current_head(*, registry_path: Path, checkpoint_path: Path,
        mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=os.statvfs) -> dict:
    registry = verify_read_only_runtime_pin(registry_path, mountinfo_path=mountinfo_path, statvfs_fn=statvfs_fn)
    checkpoint = verify_read_only_runtime_pin(checkpoint_path, mountinfo_path=mountinfo_path, statvfs_fn=statvfs_fn)
    return {"registry_mount": registry["mount"], "checkpoint_mount": checkpoint["mount"],
        "registry_read_only_mount_verified": True, "checkpoint_read_only_mount_verified": True,
        "checkpoint_origin_independently_authenticated": False,
        "rollback_protection_independently_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    append = commands.add_parser("append")
    append.add_argument("--registry", type=Path, required=True)
    append.add_argument("--review", type=Path, required=True)
    append.add_argument("--signature", type=Path, required=True)
    append.add_argument("--public-key", type=Path, required=True)
    append.add_argument("--trust-manifest", type=Path, required=True)
    append.add_argument("--trust-manifest-sha256", required=True)
    append.add_argument("--calibration-input-sha256", required=True)
    append.add_argument("--approval-policy-manifest-sha256", required=True)
    append.add_argument("--runtime-pin-file-sha256", required=True)
    append.add_argument("--custody-approval-receipt-sha256", required=True)
    append.add_argument("--custody-trust-manifest-sha256", required=True)
    append.add_argument("--custodian-public-key-sha256", required=True)
    checkpoint = commands.add_parser("checkpoint")
    checkpoint.add_argument("--registry", type=Path, required=True)
    checkpoint.add_argument("--calibration-input-sha256", required=True)
    checkpoint.add_argument("--owner-id", required=True)
    checkpoint.add_argument("--trust-manifest", type=Path, required=True)
    checkpoint.add_argument("--trust-manifest-sha256", required=True)
    checkpoint.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign-checkpoint")
    sign.add_argument("--checkpoint", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
        verify.add_argument("--" + name, type=Path, required=True)
    for name in ("calibration-input-sha256", "checkpoint-sha256", "review-sha256", "trust-manifest-sha256"):
        verify.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        if args.command == "append":
            from scripts.lab09_runtime_pin_origin_review import verify_review
            pins = {"approval_policy_manifest": args.approval_policy_manifest_sha256,
                "runtime_pin_file": args.runtime_pin_file_sha256,
                "custody_approval_receipt": args.custody_approval_receipt_sha256,
                "custody_trust_manifest": args.custody_trust_manifest_sha256,
                "custodian_public_key": args.custodian_public_key_sha256}
            report = verify_review(review_path=args.review, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                expected_calibration_input_sha256=args.calibration_input_sha256, expected_pins=pins)
            print(json.dumps(append_verified_review(args.registry, report), sort_keys=True))
        elif args.command == "checkpoint":
            report = create_checkpoint(registry_path=args.registry,
                calibration_input_sha256=args.calibration_input_sha256,
                checkpoint_owner_id=args.owner_id, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256)
            atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "checkpoint_sha256": report["checkpoint_sha256"]}, sort_keys=True))
        elif args.command == "sign-checkpoint":
            report = sign_checkpoint(checkpoint_path=args.checkpoint, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": report["artifact_sha256"]}, sort_keys=True))
        else:
            report = verify_checkpoint(checkpoint_path=args.checkpoint, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, registry_path=args.registry,
                calibration_input_sha256=args.calibration_input_sha256,
                expected_checkpoint_sha256=args.checkpoint_sha256, expected_review_sha256=args.review_sha256)
            print(json.dumps(report, sort_keys=True))
        return 0
    except (OSError, UnicodeError, ValueError, ValidationError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
