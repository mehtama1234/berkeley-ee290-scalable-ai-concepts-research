#!/usr/bin/env python3
"""Append verified second-person approvals to a local tamper-evident JSONL registry."""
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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.verify_decision_review_compatibility_approval import verify_approval  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

MAX_REGISTRY_BYTES = 16 * 1024 * 1024


def canonical_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def validate_registry(raw: bytes) -> list[dict]:
    if len(raw) > MAX_REGISTRY_BYTES:
        raise ValueError("approval_registry_too_large")
    if not raw:
        return []
    if not raw.endswith(b"\n"):
        raise ValueError("approval_registry_final_record_is_incomplete")
    records = []
    previous = None
    for expected_sequence, line in enumerate(raw.splitlines(), start=1):
        record = decode_unique_json(line.decode("utf-8"))
        if not isinstance(record, dict):
            raise ValueError("approval_registry_record_must_be_object")
        digest = record.get("entry_sha256")
        unsigned = {key: value for key, value in record.items() if key != "entry_sha256"}
        if (record.get("sequence") != expected_sequence or record.get("previous_entry_sha256") != previous
                or digest != canonical_digest(unsigned)):
            raise ValueError("approval_registry_hash_chain_invalid")
        previous = digest
        records.append(record)
    return records


def append_verified_approval(registry_path: Path, verification: dict) -> dict:
    if verification.get("valid_second_person_approval") is not True:
        raise ValueError("only verified second-person approvals may be registered")
    flags = ("authorization_changed", "data_rights_verified", "held_out_execution_authorized", "production_access_granted")
    if any(verification.get(flag) is not False for flag in flags):
        raise ValueError("approval registry cannot carry authorization state")
    flags_open = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW
    fd = os.open(registry_path, flags_open, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("approval_registry_must_be_regular_file")
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("approval_registry_permissions_must_be_private")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            part = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not part:
                break
            chunks.append(part)
            total += len(part)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("approval_registry_too_large")
        records = validate_registry(b"".join(chunks))
        if any(item.get("approval_sha256") == verification["approval_sha256"] for item in records):
            raise ValueError("approval_already_registered")
        unsigned = {
            "sequence": len(records) + 1,
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "event": "cross_version_compatibility_approved",
            "approval_sha256": verification["approval_sha256"],
            "comparison_sha256": verification["comparison_sha256"],
            "primary_reviewer_id": verification["primary_reviewer_id"],
            "second_reviewer_id": verification["second_reviewer_id"],
            "primary_key_id": verification["primary_key_id"],
            "second_key_id": verification["second_key_id"],
            "trust_manifest_sha256": verification["trust_manifest_sha256"],
            "source_change_evidence": verification["source_change_evidence"],
            "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
            "authorization_changed": False,
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
        }
        record = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("approval_registry_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            written = os.write(fd, remaining)
            remaining = remaining[written:]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("approval", type=Path)
    parser.add_argument("registry", type=Path)
    parser.add_argument("--primary-signature", required=True, type=Path)
    parser.add_argument("--primary-public-key", required=True, type=Path)
    parser.add_argument("--second-signature", required=True, type=Path)
    parser.add_argument("--second-public-key", required=True, type=Path)
    parser.add_argument("--trust-manifest", required=True, type=Path)
    parser.add_argument("--trust-manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        verification = verify_approval(
            args.comparison, args.primary_signature, args.primary_public_key,
            args.approval, args.second_signature, args.second_public_key,
            args.trust_manifest, args.trust_manifest_sha256,
        )
        record = append_verified_approval(args.registry, verification)
    except Exception as exc:
        print(json.dumps({"appended": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"appended": True, "sequence": record["sequence"],
                      "entry_sha256": record["entry_sha256"],
                      "authorization_changed": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
