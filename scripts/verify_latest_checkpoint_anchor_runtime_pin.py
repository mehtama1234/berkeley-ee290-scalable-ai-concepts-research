"""Verify the read-only runtime anti-rollback pin for the current latest checkpoint anchor."""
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
from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file  # noqa: E402
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

PIN_FILE_ENV = "AETHERSTACK_DEPLOYMENT_IDENTITY_CHECKPOINT_LATEST_PIN_FILE"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
SCHEMA_PATH = ROOT / "vision/schemas/deployment-identity-checkpoint-latest-anchor-runtime-pin-v1.schema.json"


def _timestamp(value: str, name: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"latest_anchor_pin_{name}_invalid") from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"latest_anchor_pin_{name}_timezone_required")
    return result.astimezone(timezone.utc)


def create_pin(*, anchor_sequence: int, anchor_receipt_sha256: str, pinned_by: str,
               approval_reference: str, valid_for_seconds: int,
               now: datetime | None = None) -> dict:
    if type(anchor_sequence) is not int or anchor_sequence < 1:
        raise ValueError("latest_anchor_pin_sequence_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("latest_anchor_pin_validity_must_be_between_1_second_and_7_days")
    instant = now or datetime.now(timezone.utc)
    instant = instant.astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.deployment-identity-checkpoint-latest-anchor-runtime-pin/1",
        "anchor_sequence": anchor_sequence, "anchor_receipt_sha256": anchor_receipt_sha256,
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by.strip(), "approval_reference": approval_reference.strip(),
    }
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(value)
    return value


def verify_pin_file(path: Path, *, anchor_sequence: int, anchor_receipt_sha256: str,
                    mountinfo_path: Path = Path("/proc/self/mountinfo"),
                    statvfs_fn=os.statvfs, now: datetime | None = None) -> dict:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("latest_anchor_pin_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("latest_anchor_pin_symlink_rejected")
    if not path.is_file():
        raise ValueError("latest_anchor_pin_file_missing")
    parent_stat, file_stat = path.parent.stat(), path.stat()
    if not stat.S_ISDIR(parent_stat.st_mode) or stat.S_IMODE(parent_stat.st_mode) & 0o022:
        raise ValueError("latest_anchor_pin_parent_permissions_invalid")
    if file_stat.st_uid != parent_stat.st_uid or file_stat.st_uid not in {0, os.geteuid()}:
        raise ValueError("latest_anchor_pin_owner_mismatch")
    if not stat.S_ISREG(file_stat.st_mode) or stat.S_IMODE(file_stat.st_mode) & 0o022:
        raise ValueError("latest_anchor_pin_file_permissions_invalid")
    mount = _read_only_mount(path, mountinfo_path, statvfs_fn)
    raw = read_file(path, MAX_BYTES)
    value = decode_unique_json(raw.decode("utf-8"))
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(value)
    if (value["anchor_sequence"] != anchor_sequence
            or value["anchor_receipt_sha256"] != anchor_receipt_sha256):
        raise ValueError("latest_anchor_runtime_pin_does_not_match_current_anchor")
    instant = now or datetime.now(timezone.utc)
    pinned_at, expires_at = _timestamp(value["pinned_at"], "pinned_at"), _timestamp(value["expires_at"], "expires_at")
    if pinned_at > instant or expires_at <= pinned_at:
        raise ValueError("latest_anchor_runtime_pin_validity_window_invalid")
    validity = (expires_at - pinned_at).total_seconds()
    if validity > MAX_VALIDITY_SECONDS:
        raise ValueError("latest_anchor_runtime_pin_validity_window_exceeds_limit")
    if instant >= expires_at:
        raise ValueError("latest_anchor_runtime_pin_expired")
    return {
        "status": "verified_read_only_runtime_pin",
        "pin_file_sha256": hashlib.sha256(raw).hexdigest(),
        "anchor_sequence": anchor_sequence, "anchor_receipt_sha256": anchor_receipt_sha256,
        "pinned_at": value["pinned_at"], "expires_at": value["expires_at"],
        "pinned_by_claim": value["pinned_by"], "approval_reference": value["approval_reference"],
        "file_owner_uid": file_stat.st_uid, "mount": mount,
        "operator_pin_content_integrity_verified": True,
        "pin_origin_independently_authenticated": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor-sequence", type=int, required=True)
    parser.add_argument("--anchor-receipt-sha256", required=True)
    parser.add_argument("--pin-file", type=Path, default=Path(os.environ.get(PIN_FILE_ENV, "")))
    args = parser.parse_args()
    try:
        report = verify_pin_file(args.pin_file, anchor_sequence=args.anchor_sequence,
                                 anchor_receipt_sha256=args.anchor_receipt_sha256)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
