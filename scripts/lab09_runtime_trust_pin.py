#!/usr/bin/env python3
"""Verify a Lab 09 approval-policy digest against an externally pinned runtime file."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import argparse
from pathlib import Path
import re
from datetime import timedelta
import sys

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json
from scripts.safe_artifact import atomic_create_artifact

SCHEMA_PATH = ROOT / "vision/schemas/lab09-approval-trust-runtime-pin-v1.schema.json"
MAX_BYTES = 1024 * 1024


def create_runtime_pin(*, approval_policy_manifest_sha256: str, pinned_by: str,
        approval_reference: str, valid_for_seconds: int = 86400,
        now: datetime | None = None) -> dict:
    if not re.fullmatch(r"[0-9a-f]{64}", approval_policy_manifest_sha256):
        raise ValueError("lab09_runtime_trust_policy_digest_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= 90 * 24 * 60 * 60:
        raise ValueError("lab09_runtime_trust_pin_validity_invalid")
    if not isinstance(pinned_by, str) or not pinned_by.strip() or not isinstance(approval_reference, str) or not approval_reference.strip():
        raise ValueError("lab09_runtime_trust_pin_review_fields_invalid")
    instant = now or datetime.now(timezone.utc)
    value = {"schema":"aetherstack.lab09-approval-trust-runtime-pin/1",
        "approval_policy_manifest_sha256":approval_policy_manifest_sha256,
        "pinned_at":instant.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
        "expires_at":(instant.astimezone(timezone.utc)+timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00","Z"),
        "pinned_by":pinned_by.strip(), "approval_reference":approval_reference.strip()}
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")),
        format_checker=FormatChecker()).validate(value)
    return value


def verify_runtime_pin(pin_path: Path, expected_file_sha256: str,
        expected_policy_sha256: str, *, now: datetime | None = None) -> dict:
    path = Path(pin_path)
    if not path.is_absolute():
        raise ValueError("lab09_runtime_trust_pin_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("lab09_runtime_trust_pin_symlink_rejected")
    observed, _, raw = hash_file_no_follow(path, max_bytes=MAX_BYTES, collect_bytes=True)
    if raw is None or not re.fullmatch(r"[0-9a-f]{64}", expected_file_sha256) or observed != expected_file_sha256:
        raise ValueError("lab09_runtime_trust_pin_file_digest_mismatch")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_policy_sha256):
        raise ValueError("lab09_runtime_trust_policy_digest_invalid")
    value = decode_unique_json(raw.decode("utf-8"))
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(value)
    if value["approval_policy_manifest_sha256"] != expected_policy_sha256:
        raise ValueError("lab09_runtime_pin_does_not_match_approval_policy")
    instant = now or datetime.now(timezone.utc)
    pinned = datetime.fromisoformat(value["pinned_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(value["expires_at"].replace("Z", "+00:00"))
    if pinned > instant or expires <= instant or expires <= pinned:
        raise ValueError("lab09_runtime_trust_pin_expired_or_invalid")
    if (expires-pinned).total_seconds() > 90 * 24 * 60 * 60:
        raise ValueError("lab09_runtime_trust_pin_validity_too_long")
    return {"runtime_pin_file_sha256":observed,
        "approval_policy_manifest_sha256":expected_policy_sha256,
        "runtime_pin_matches_external_file_digest":True,
        "runtime_pin_matches_approval_policy":True,
        "pin_owner_claim":value["pinned_by"],
        "pin_origin_independently_authenticated":False,
        "read_only_runtime_mount_verified":False}


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval-policy-manifest-sha256",required=True)
    parser.add_argument("--pinned-by",required=True)
    parser.add_argument("--approval-reference",required=True)
    parser.add_argument("--valid-for-seconds",type=int,default=86400)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    try:
        value=create_runtime_pin(approval_policy_manifest_sha256=args.approval_policy_manifest_sha256,
            pinned_by=args.pinned_by,approval_reference=args.approval_reference,
            valid_for_seconds=args.valid_for_seconds)
        raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
        atomic_create_artifact(args.output,raw,mode=0o600)
        print(json.dumps({"created":True,"runtime_pin_file_sha256":hashlib.sha256(raw).hexdigest(),
            "approval_policy_manifest_sha256":value["approval_policy_manifest_sha256"],
            "pin_origin_independently_authenticated":False},sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"created":False,"error":str(exc)},sort_keys=True))
        return 2


if __name__=="__main__":
    raise SystemExit(main())
