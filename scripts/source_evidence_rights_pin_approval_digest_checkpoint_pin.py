#!/usr/bin/env python3
"""Create or verify a short-lived read-only pointer to the current signed registry checkpoint."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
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

from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
from services.common.strict_json import decode_unique_json

PIN_SCHEMA = ROOT / "vision/schemas/source-evidence-rights-pin-approval-digest-checkpoint-pin-v1.schema.json"
MAX_PIN_SECONDS = 7 * 24 * 60 * 60


def create_pin(checkpoint_report: dict, *, tenant_id: str, pinned_by: str,
               approval_reference: str, valid_for_seconds: int,
               now: datetime | None = None) -> dict:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("tenant_id") != tenant_id
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("checkpoint_trust_manifest_verified") is not True
            or checkpoint_report.get("authorization_changed") is not False
            or checkpoint_report.get("production_access_granted") is not False):
        raise ValueError("approval_digest_checkpoint_pin_requires_verified_non_authorizing_checkpoint")
    if not isinstance(tenant_id, str) or not tenant_id.strip() or len(tenant_id) > 200:
        raise ValueError("approval_digest_checkpoint_pin_tenant_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_PIN_SECONDS:
        raise ValueError("approval_digest_checkpoint_pin_validity_must_be_between_1_second_and_7_days")
    pinned_by, approval_reference = pinned_by.strip(), approval_reference.strip()
    if not pinned_by or len(pinned_by) > 200 or not approval_reference or len(approval_reference) > 500:
        raise ValueError("approval_digest_checkpoint_pin_review_fields_invalid")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.source-evidence-rights-pin-approval-digest-checkpoint-pin/1",
        "tenant_id": tenant_id,
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "registry_sha256": checkpoint_report["registry_sha256"],
        "tenant_sequence": checkpoint_report["tenant_sequence"],
        "head_approval_receipt_sha256": checkpoint_report["head_approval_receipt_sha256"],
        "head_approval_digest_pin_sha256": checkpoint_report["head_approval_digest_pin_sha256"],
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by,
        "approval_reference": approval_reference,
    }
    Draft202012Validator(decode_unique_json(PIN_SCHEMA.read_text(encoding="utf-8"))).validate(value)
    return value


def _timestamp(value: str, name: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"approval_digest_checkpoint_pin_{name}_invalid") from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"approval_digest_checkpoint_pin_{name}_timezone_required")
    return result.astimezone(timezone.utc)


def verify_pin_file(path: Path, checkpoint_report: dict, *, tenant_id: str,
                    mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=None,
                    now: datetime | None = None) -> dict:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("approval_digest_checkpoint_pin_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("approval_digest_checkpoint_pin_symlink_rejected")
    if not path.is_file():
        raise ValueError("approval_digest_checkpoint_pin_file_missing")
    parent, info = path.parent.stat(), path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or info.st_uid != parent.st_uid or info.st_uid not in {0, os.geteuid()}
            or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o022):
        raise ValueError("approval_digest_checkpoint_pin_permissions_or_owner_invalid")
    mount = _read_only_mount(path, mountinfo_path, statvfs_fn or os.statvfs)
    raw = read_file(path, MAX_BYTES)
    value = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(decode_unique_json(PIN_SCHEMA.read_text(encoding="utf-8"))).validate(value)
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("tenant_id") != tenant_id
            or value["tenant_id"] != tenant_id
            or any(value.get(key) != checkpoint_report.get(source) for key, source in {
                "checkpoint_sha256": "checkpoint_sha256",
                "checkpoint_sequence": "checkpoint_sequence",
                "registry_sha256": "registry_sha256",
                "tenant_sequence": "tenant_sequence",
                "head_approval_receipt_sha256": "head_approval_receipt_sha256",
                "head_approval_digest_pin_sha256": "head_approval_digest_pin_sha256",
            }.items())):
        raise ValueError("approval_digest_checkpoint_pin_does_not_match_current_checkpoint")
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pinned_at, expires_at = _timestamp(value["pinned_at"], "pinned_at"), _timestamp(value["expires_at"], "expires_at")
    if pinned_at > now or expires_at <= pinned_at:
        raise ValueError("approval_digest_checkpoint_pin_validity_window_invalid")
    if (expires_at - pinned_at).total_seconds() > MAX_PIN_SECONDS or now >= expires_at:
        raise ValueError("approval_digest_checkpoint_pin_expired_or_overlong")
    return {
        "status": "verified_read_only_current_checkpoint_pin",
        "pin_file_sha256": hashlib.sha256(raw).hexdigest(),
        "tenant_id": tenant_id, "checkpoint_sha256": value["checkpoint_sha256"],
        "checkpoint_sequence": value["checkpoint_sequence"],
        "registry_sha256": value["registry_sha256"], "tenant_sequence": value["tenant_sequence"],
        "expires_at": value["expires_at"], "pinned_by_claim": value["pinned_by"],
        "approval_reference": value["approval_reference"], "mount": mount,
        "matches_current_checkpoint": True,
        "pin_origin_independently_authenticated": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--checkpoint-report", type=Path, required=True)
    create.add_argument("--tenant-id", required=True)
    create.add_argument("--pinned-by", required=True)
    create.add_argument("--approval-reference", required=True)
    create.add_argument("--valid-for-seconds", type=int, required=True)
    create.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--pin-file", type=Path, required=True)
    verify.add_argument("--checkpoint-report", type=Path, required=True)
    verify.add_argument("--tenant-id", required=True)
    verify.add_argument("--mountinfo", type=Path, default=Path("/proc/self/mountinfo"))
    args = parser.parse_args(argv)
    try:
        report = json.loads(args.checkpoint_report.read_text(encoding="utf-8"))
        if args.command == "create":
            value = create_pin(report, tenant_id=args.tenant_id, pinned_by=args.pinned_by,
                               approval_reference=args.approval_reference,
                               valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            result = {"created": True, "checkpoint_sha256": value["checkpoint_sha256"], "output": str(args.output)}
        else:
            result = verify_pin_file(args.pin_file, report, tenant_id=args.tenant_id,
                                     mountinfo_path=args.mountinfo)
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
