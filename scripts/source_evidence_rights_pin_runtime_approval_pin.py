#!/usr/bin/env python3
"""Create or verify the read-only runtime pin for a custodian approval receipt."""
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

PIN_FILE_ENV = "AETHERSTACK_SOURCE_EVIDENCE_RIGHTS_PIN_APPROVAL_DIGEST_PIN_FILE"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
SCHEMA_PATH = ROOT / "vision/schemas/source-evidence-rights-pin-runtime-approval-digest-pin-v1.schema.json"


def _time(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"rights_pin_approval_digest_pin_{label}_invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"rights_pin_approval_digest_pin_{label}_timezone_required")
    return parsed.astimezone(timezone.utc)


def create_pin(*, tenant_id: str, approval_receipt_sha256: str, pinned_by: str,
               approval_reference: str, valid_for_seconds: int,
               now: datetime | None = None) -> dict:
    if not isinstance(tenant_id, str) or not tenant_id.strip() or len(tenant_id) > 200:
        raise ValueError("rights_pin_approval_digest_pin_tenant_invalid")
    if len(approval_receipt_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in approval_receipt_sha256):
        raise ValueError("rights_pin_approval_digest_pin_digest_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("rights_pin_approval_digest_pin_validity_must_be_between_1_second_and_7_days")
    pinned_by, approval_reference = pinned_by.strip(), approval_reference.strip()
    if not pinned_by or len(pinned_by) > 200 or not approval_reference or len(approval_reference) > 500:
        raise ValueError("rights_pin_approval_digest_pin_review_fields_invalid")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.source-evidence-rights-pin-runtime-approval-digest-pin/1",
        "tenant_id": tenant_id, "approval_receipt_sha256": approval_receipt_sha256,
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by, "approval_reference": approval_reference,
    }
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def verify_pin_file(path: Path, *, tenant_id: str, approval_receipt_sha256: str | None = None,
                    mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=None,
                    now: datetime | None = None) -> dict:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("rights_pin_approval_digest_pin_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("rights_pin_approval_digest_pin_symlink_rejected")
    if not path.is_file():
        raise ValueError("rights_pin_approval_digest_pin_file_missing")
    parent_stat, file_stat = path.parent.stat(), path.stat()
    if not stat.S_ISDIR(parent_stat.st_mode) or stat.S_IMODE(parent_stat.st_mode) & 0o022:
        raise ValueError("rights_pin_approval_digest_pin_parent_permissions_invalid")
    if file_stat.st_uid != parent_stat.st_uid or file_stat.st_uid not in {0, os.geteuid()}:
        raise ValueError("rights_pin_approval_digest_pin_owner_mismatch")
    if not stat.S_ISREG(file_stat.st_mode) or stat.S_IMODE(file_stat.st_mode) & 0o022:
        raise ValueError("rights_pin_approval_digest_pin_file_permissions_invalid")
    mount = _read_only_mount(path, mountinfo_path, statvfs_fn or os.statvfs)
    raw = read_file(path, MAX_BYTES)
    value = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    pinned_digest = value["approval_receipt_sha256"]
    if value["tenant_id"] != tenant_id or (approval_receipt_sha256 is not None and pinned_digest != approval_receipt_sha256):
        raise ValueError("rights_pin_approval_digest_pin_does_not_match_current_receipt")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pinned_at, expires_at = _time(value["pinned_at"], "pinned_at"), _time(value["expires_at"], "expires_at")
    if pinned_at > instant or expires_at <= pinned_at:
        raise ValueError("rights_pin_approval_digest_pin_validity_window_invalid")
    if (expires_at - pinned_at).total_seconds() > MAX_VALIDITY_SECONDS or instant >= expires_at:
        raise ValueError("rights_pin_approval_digest_pin_expired_or_overlong")
    return {
        "status": "verified_read_only_approval_digest_pin",
        "pin_file_sha256": hashlib.sha256(raw).hexdigest(),
        "tenant_id": tenant_id, "approval_receipt_sha256": pinned_digest,
        "expires_at": value["expires_at"], "pinned_by_claim": value["pinned_by"],
        "approval_reference": value["approval_reference"], "mount": mount,
        "pin_content_integrity_verified": True, "pin_origin_independently_authenticated": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--tenant-id", required=True)
    create.add_argument("--approval-receipt-sha256", required=True)
    create.add_argument("--pinned-by", required=True)
    create.add_argument("--approval-reference", required=True)
    create.add_argument("--valid-for-seconds", type=int, required=True)
    create.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--pin-file", type=Path, default=Path(os.environ.get(PIN_FILE_ENV, "")))
    verify.add_argument("--tenant-id", required=True)
    verify.add_argument("--approval-receipt-sha256", required=True)
    verify.add_argument("--mountinfo", type=Path, default=Path("/proc/self/mountinfo"))
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            value = create_pin(tenant_id=args.tenant_id, approval_receipt_sha256=args.approval_receipt_sha256,
                               pinned_by=args.pinned_by, approval_reference=args.approval_reference,
                               valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"created": True, "tenant_id": value["tenant_id"],
                      "approval_receipt_sha256": value["approval_receipt_sha256"], "output": str(args.output)}
        else:
            report = verify_pin_file(args.pin_file, tenant_id=args.tenant_id,
                                     approval_receipt_sha256=args.approval_receipt_sha256,
                                     mountinfo_path=args.mountinfo)
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
