#!/usr/bin/env python3
"""Maintain a local append-only, hash-linked succession record for Lab 09 deployment policies."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES, canonical_digest
from scripts.decision_review_registry_checkpoint import read_file
from services.common.strict_json import decode_unique_json

EVENT_SCHEMA = "aetherstack.lab09-runtime-pin-review-deployment-policy-registry-entry/1"
SCHEMA_PATH = ROOT / "vision/schemas/lab09-runtime-pin-review-deployment-policy-registry-entry-v1.schema.json"
ENTRY_VALIDATOR = Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")))


def validate_registry(raw: bytes) -> list[dict]:
    if len(raw) > MAX_REGISTRY_BYTES:
        raise ValueError("lab09_deployment_policy_registry_too_large")
    if not raw:
        return []
    if not raw.endswith(b"\n"):
        raise ValueError("lab09_deployment_policy_registry_final_entry_incomplete")
    entries: list[dict] = []
    previous_entry_sha256 = None
    previous_policy_sha256 = None
    previous_policy_sequence = 0
    seen_policies: set[str] = set()
    for sequence, line in enumerate(raw.splitlines(), 1):
        entry = decode_unique_json(line.decode("utf-8"))
        ENTRY_VALIDATOR.validate(entry)
        unsigned = {key: value for key, value in entry.items() if key != "entry_sha256"}
        if (entry["sequence"] != sequence
                or entry["policy_sequence"] != previous_policy_sequence + 1
                or entry["previous_policy_sha256"] != previous_policy_sha256
                or entry["previous_entry_sha256"] != previous_entry_sha256
                or entry["entry_sha256"] != canonical_digest(unsigned)
                or entry["policy_sha256"] in seen_policies):
            raise ValueError("lab09_deployment_policy_registry_chain_or_succession_invalid")
        recorded_at = datetime.fromisoformat(entry["recorded_at"].replace("Z", "+00:00"))
        if recorded_at.tzinfo is None or recorded_at.utcoffset() is None or recorded_at > datetime.now(timezone.utc):
            raise ValueError("lab09_deployment_policy_registry_timestamp_invalid")
        entries.append(entry)
        seen_policies.add(entry["policy_sha256"])
        previous_entry_sha256 = entry["entry_sha256"]
        previous_policy_sha256 = entry["policy_sha256"]
        previous_policy_sequence = entry["policy_sequence"]
    return entries


def _safe_parent(path: Path, *, prefix: str) -> None:
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"{prefix}_symlink_rejected")
    parent = path.parent.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or parent.st_uid not in {0, os.geteuid()}):
        raise ValueError(f"{prefix}_parent_permissions_invalid")


def _entry_from_report(report: dict, calibration_input_sha256: str, previous: dict | None) -> dict:
    if report.get("deployment_policy_signature_verified") is not True:
        raise ValueError("lab09_deployment_policy_registry_requires_verified_signature")
    if report.get("calibration_input_sha256") != calibration_input_sha256:
        raise ValueError("lab09_deployment_policy_registry_calibration_input_mismatch")
    sequence = report.get("policy_sequence")
    policy_sha256 = report.get("policy_sha256")
    predecessor = report.get("previous_policy_sha256")
    if (type(sequence) is not int or sequence < 1 or not isinstance(policy_sha256, str)
            or len(policy_sha256) != 64 or not isinstance(report.get("deployment_owner_id"), str)
            or not isinstance(report.get("deployment_signer_key_id"), str)):
        raise ValueError("lab09_deployment_policy_registry_verified_report_incomplete")
    expected_sequence = previous["policy_sequence"] + 1 if previous else 1
    expected_predecessor = previous["policy_sha256"] if previous else None
    if sequence != expected_sequence or predecessor != expected_predecessor:
        raise ValueError("lab09_deployment_policy_registry_policy_does_not_succeed_current_head")
    unsigned = {
        "schema": EVENT_SCHEMA,
        "sequence": previous["sequence"] + 1 if previous else 1,
        "policy_sha256": policy_sha256,
        "policy_sequence": sequence,
        "previous_policy_sha256": predecessor,
        "calibration_input_sha256": calibration_input_sha256,
        "deployment_owner_id": report["deployment_owner_id"],
        "deployment_signer_key_id": report["deployment_signer_key_id"],
        "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "previous_entry_sha256": previous["entry_sha256"] if previous else None,
        "authorization_changed": False,
        "production_access_granted": False,
    }
    entry = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
    ENTRY_VALIDATOR.validate(entry)
    return entry


def append_verified_policy(path: Path, report: dict, *, calibration_input_sha256: str) -> dict:
    path = Path(path).absolute()
    _safe_parent(path, prefix="lab09_deployment_policy_registry")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077
                or info.st_uid not in {0, os.geteuid()}):
            raise ValueError("lab09_deployment_policy_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        raw = bytearray()
        while len(raw) <= MAX_REGISTRY_BYTES:
            chunk = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - len(raw)))
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) > MAX_REGISTRY_BYTES:
            raise ValueError("lab09_deployment_policy_registry_too_large")
        entries = validate_registry(bytes(raw))
        entry = _entry_from_report(report, calibration_input_sha256, entries[-1] if entries else None)
        encoded = (json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if len(raw) + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("lab09_deployment_policy_registry_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            remaining = remaining[os.write(fd, remaining):]
        os.fsync(fd)
        return entry
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def verify_current_head(path: Path, *, expected_registry_sha256: str,
                        expected_policy_sha256: str, expected_policy_sequence: int,
                        expected_previous_policy_sha256: str | None) -> dict:
    raw = read_file(path, MAX_REGISTRY_BYTES)
    if hashlib.sha256(raw).hexdigest() != expected_registry_sha256:
        raise ValueError("lab09_deployment_policy_registry_external_digest_mismatch")
    entries = validate_registry(raw)
    if not entries:
        raise ValueError("lab09_deployment_policy_registry_empty")
    head = entries[-1]
    if (head["policy_sha256"] != expected_policy_sha256
            or head["policy_sequence"] != expected_policy_sequence
            or head["previous_policy_sha256"] != expected_previous_policy_sha256):
        raise ValueError("lab09_deployment_policy_registry_current_head_mismatch")
    return {"registry_sha256": expected_registry_sha256, "registry_entry_count": len(entries),
        "registry_head_entry_sha256": head["entry_sha256"],
        "registry_head_policy_sha256": head["policy_sha256"],
        "registry_head_policy_sequence": head["policy_sequence"],
        "registry_current_head_matched": True,
        "registry_origin_independently_authenticated": False,
        "rollback_protection_independently_verified": False,
        "authorization_changed": False, "production_access_granted": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    append = sub.add_parser("append")
    append.add_argument("--registry", type=Path, required=True)
    append.add_argument("--verified-policy-report", type=Path, required=True)
    append.add_argument("--calibration-input-sha256", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--registry", type=Path, required=True)
    verify.add_argument("--registry-sha256", required=True)
    verify.add_argument("--policy-sha256", required=True)
    verify.add_argument("--policy-sequence", type=int, required=True)
    verify.add_argument("--previous-policy-sha256")
    args = parser.parse_args(argv)
    try:
        result = (append_verified_policy(args.registry,
            decode_unique_json(read_file(args.verified_policy_report, 1024 * 1024).decode("utf-8")),
            calibration_input_sha256=args.calibration_input_sha256) if args.command == "append" else
            verify_current_head(args.registry, expected_registry_sha256=args.registry_sha256,
                expected_policy_sha256=args.policy_sha256, expected_policy_sequence=args.policy_sequence,
                expected_previous_policy_sha256=args.previous_policy_sha256))
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
