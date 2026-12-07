#!/usr/bin/env python3
"""Maintain and reconcile the append-only sequence of approval digest pins."""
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
from scripts.source_evidence_rights_pin_runtime_approval_pin import verify_pin_file
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
from services.common.strict_json import decode_unique_json

EVENT = "source_evidence_rights_pin_approval_digest_pinned"
SCHEMA_PATH = ROOT / "vision/schemas/source-evidence-rights-pin-approval-digest-registry-entry-v1.schema.json"
ENTRY_VALIDATOR = Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")))


def validate_registry(raw: bytes) -> list[dict]:
    if len(raw) > MAX_REGISTRY_BYTES:
        raise ValueError("rights_pin_approval_digest_registry_too_large")
    if not raw:
        return []
    if not raw.endswith(b"\n"):
        raise ValueError("rights_pin_approval_digest_registry_final_record_incomplete")
    records, previous_entry, tenant_heads = [], None, {}
    for sequence, line in enumerate(raw.splitlines(), 1):
        value = decode_unique_json(line.decode("utf-8"))
        ENTRY_VALIDATOR.validate(value)
        if not isinstance(value, dict) or value.get("sequence") != sequence or value.get("event") != EVENT:
            raise ValueError("rights_pin_approval_digest_registry_record_invalid")
        digest = value.get("entry_sha256")
        unsigned = {key: item for key, item in value.items() if key != "entry_sha256"}
        tenant_id = value.get("tenant_id")
        prior = tenant_heads.get(tenant_id)
        if (not isinstance(tenant_id, str) or not tenant_id.strip()
                or value.get("previous_entry_sha256") != previous_entry
                or value.get("tenant_sequence") != (prior[0] + 1 if prior else 1)
                or value.get("supersedes_approval_receipt_sha256") != (prior[1] if prior else None)
                or digest != canonical_digest(unsigned)
                or not isinstance(value.get("approval_receipt_sha256"), str)
                or len(value["approval_receipt_sha256"]) != 64
                or not isinstance(value.get("approval_digest_pin_sha256"), str)
                or len(value["approval_digest_pin_sha256"]) != 64):
            raise ValueError("rights_pin_approval_digest_registry_hash_or_succession_invalid")
        if (prior and value["approval_receipt_sha256"] == prior[1]
                and value["approval_digest_pin_sha256"] == prior[2]):
            raise ValueError("rights_pin_approval_digest_registry_duplicate_head")
        previous_entry = digest
        tenant_heads[tenant_id] = (value["tenant_sequence"], value["approval_receipt_sha256"], value["approval_digest_pin_sha256"])
        records.append(value)
    return records


def reconcile_registry(path: Path, *, tenant_id: str) -> dict:
    path = Path(path)
    raw = read_file(path, MAX_REGISTRY_BYTES) if path.exists() else b""
    records = validate_registry(raw)
    selected = [item for item in records if item["tenant_id"] == tenant_id]
    head = selected[-1] if selected else None
    return {
        "registry_sha256": hashlib.sha256(raw).hexdigest(),
        "registry_entry_count": len(records),
        "tenant_sequence": head["tenant_sequence"] if head else None,
        "head_approval_receipt_sha256": head["approval_receipt_sha256"] if head else None,
        "head_approval_digest_pin_sha256": head["approval_digest_pin_sha256"] if head else None,
        "hash_chain_verified": True,
    }


def verify_registry_file(path: Path, *, tenant_id: str,
                         mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=None) -> dict:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("rights_pin_approval_digest_registry_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("rights_pin_approval_digest_registry_symlink_rejected")
    if not path.is_file():
        raise ValueError("rights_pin_approval_digest_registry_file_missing")
    parent, info = path.parent.stat(), path.stat()
    if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022:
        raise ValueError("rights_pin_approval_digest_registry_parent_permissions_invalid")
    if info.st_uid != parent.st_uid or info.st_uid not in {0, os.geteuid()}:
        raise ValueError("rights_pin_approval_digest_registry_owner_mismatch")
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o022:
        raise ValueError("rights_pin_approval_digest_registry_file_permissions_invalid")
    mount = _read_only_mount(path, mountinfo_path, statvfs_fn or os.statvfs)
    return {**reconcile_registry(path, tenant_id=tenant_id), "mount": mount,
            "registry_read_only_verified": mount["runtime_read_only"],
            "registry_origin_independently_authenticated": False}


def append_pin(path: Path, pin_file: Path, *, tenant_id: str,
               mountinfo_path: Path = Path("/proc/self/mountinfo"), now: datetime | None = None) -> dict:
    pin = verify_pin_file(pin_file, tenant_id=tenant_id, mountinfo_path=mountinfo_path)
    path = Path(path).absolute()
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("rights_pin_approval_digest_registry_symlink_rejected")
    parent = path.parent.stat()
    if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022 or parent.st_uid not in {0, os.geteuid()}:
        raise ValueError("rights_pin_approval_digest_registry_parent_permissions_invalid")
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("rights_pin_approval_digest_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        raw = bytearray()
        while len(raw) <= MAX_REGISTRY_BYTES:
            chunk = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - len(raw)))
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) > MAX_REGISTRY_BYTES:
            raise ValueError("rights_pin_approval_digest_registry_too_large")
        records = validate_registry(bytes(raw))
        history = [item for item in records if item["tenant_id"] == tenant_id]
        if (history and history[-1]["approval_receipt_sha256"] == pin["approval_receipt_sha256"]
                and history[-1]["approval_digest_pin_sha256"] == pin["pin_file_sha256"]):
            raise ValueError("rights_pin_approval_digest_already_registry_head")
        value = {
            "schema": "aetherstack.source-evidence-rights-pin-approval-digest-registry-entry/1",
            "sequence": len(records) + 1,
            "event": EVENT,
            "tenant_id": tenant_id,
            "tenant_sequence": len(history) + 1,
            "approval_receipt_sha256": pin["approval_receipt_sha256"],
            "approval_digest_pin_sha256": pin["pin_file_sha256"],
            "supersedes_approval_receipt_sha256": history[-1]["approval_receipt_sha256"] if history else None,
            "recorded_at": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
            "authorization_changed": False,
            "production_access_granted": False,
        }
        record = {**value, "entry_sha256": canonical_digest(value)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if len(raw) + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("rights_pin_approval_digest_registry_capacity_exceeded")
        view = memoryview(encoded)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def verify_current_pin(path: Path, pin_report: dict, *, tenant_id: str) -> dict:
    chain = reconcile_registry(path, tenant_id=tenant_id)
    if (chain["head_approval_receipt_sha256"] != pin_report["approval_receipt_sha256"]
            or chain["head_approval_digest_pin_sha256"] != pin_report["pin_file_sha256"]):
        raise ValueError("rights_pin_approval_digest_pin_is_not_registry_head")
    return chain


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    append = sub.add_parser("append")
    append.add_argument("--registry", type=Path, required=True)
    append.add_argument("--pin-file", type=Path, required=True)
    append.add_argument("--tenant-id", required=True)
    append.add_argument("--mountinfo", type=Path, default=Path("/proc/self/mountinfo"))
    verify = sub.add_parser("verify")
    verify.add_argument("--registry", type=Path, required=True)
    verify.add_argument("--tenant-id", required=True)
    verify.add_argument("--mountinfo", type=Path, default=Path("/proc/self/mountinfo"))
    args = parser.parse_args(argv)
    try:
        result = (append_pin(args.registry, args.pin_file, tenant_id=args.tenant_id,
                             mountinfo_path=args.mountinfo) if args.command == "append"
                  else verify_registry_file(args.registry, tenant_id=args.tenant_id,
                                            mountinfo_path=args.mountinfo))
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
