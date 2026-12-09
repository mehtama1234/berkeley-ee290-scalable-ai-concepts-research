#!/usr/bin/env python3
"""Verify the operator-mounted runtime pin for the preflight approval trust root."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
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
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
from services.common.strict_json import decode_unique_json

PIN_FILE_ENV = "AETHERSTACK_PREFLIGHT_TRUST_ROOT_PIN_FILE"
SCHEMA_PATH = ROOT / "vision/schemas/operator-preflight-trust-root-pin-v1.schema.json"


def _timestamp(value: str, label: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"preflight_pin_{label}_invalid") from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"preflight_pin_{label}_timezone_required")
    return result.astimezone(timezone.utc)


def verify_pin_file(path: Path, expected_sha256: str, *,
                    mountinfo_path: Path = Path("/proc/self/mountinfo"),
                    statvfs_fn=os.statvfs, now: datetime | None = None) -> dict:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("preflight_pin_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("preflight_pin_symlink_rejected")
    if not path.is_file():
        raise ValueError("preflight_pin_file_missing")
    parent = path.parent
    parent_stat = parent.stat()
    file_stat = path.stat()
    if not stat.S_ISDIR(parent_stat.st_mode) or stat.S_IMODE(parent_stat.st_mode) & 0o022:
        raise ValueError("preflight_pin_parent_permissions_invalid")
    if file_stat.st_uid != parent_stat.st_uid or file_stat.st_uid not in {0, os.geteuid()}:
        raise ValueError("preflight_pin_owner_mismatch")
    if not stat.S_ISREG(file_stat.st_mode) or stat.S_IMODE(file_stat.st_mode) & 0o022:
        raise ValueError("preflight_pin_file_permissions_invalid")
    mount = _read_only_mount(path, mountinfo_path, statvfs_fn)
    raw = read_file(path, MAX_BYTES)
    digest = hashlib.sha256(raw).hexdigest()
    value = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("preflight_pin_must_be_object")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(value)
    if value["trust_manifest_sha256"] != expected_sha256:
        raise ValueError("runtime_preflight_trust_pin_value_mismatch")
    instant = now or datetime.now(timezone.utc)
    approved_at = _timestamp(value["approved_at"], "approved_at")
    expires_at = _timestamp(value["expires_at"], "expires_at")
    if approved_at > instant:
        raise ValueError("preflight_pin_not_yet_valid")
    if instant >= expires_at:
        raise ValueError("preflight_pin_expired")
    if expires_at <= approved_at:
        raise ValueError("preflight_pin_validity_window_invalid")
    return {
        "status": "verified_read_only_runtime_pin",
        "pin_file_sha256": digest,
        "trust_manifest_id": value["trust_manifest_id"],
        "trust_manifest_sha256": value["trust_manifest_sha256"],
        "approved_by_claim": value["approved_by"],
        "approval_reference": value["approval_reference"],
        "expires_at": value["expires_at"],
        "file_owner_uid": file_stat.st_uid,
        "mount": mount,
        "operator_pin_content_integrity_verified": True,
        "pin_origin_independently_authenticated": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-trust-manifest-sha256", required=True)
    parser.add_argument("--pin-file", type=Path, default=Path(os.environ.get(PIN_FILE_ENV, "")))
    args = parser.parse_args()
    try:
        report = verify_pin_file(args.pin_file, args.expected_trust_manifest_sha256)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
