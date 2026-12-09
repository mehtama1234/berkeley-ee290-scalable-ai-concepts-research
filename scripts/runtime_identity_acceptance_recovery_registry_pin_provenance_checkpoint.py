#!/usr/bin/env python3
"""Create, sign, and verify checkpoints for recovery-pin provenance reviews."""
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

from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint
from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance_registry import verify_provenance_checkpoint
from scripts.safe_artifact import atomic_create_artifact
from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES
from scripts.decision_review_registry_checkpoint import read_file
from services.common.strict_json import decode_unique_json

PIN_SCHEMA_PATH = ROOT / "vision/schemas/runtime-identity-acceptance-recovery-provenance-runtime-pin-v1.schema.json"
MAX_PIN_SECONDS = 7 * 24 * 60 * 60


def create_provenance_runtime_pin(checkpoint_report: dict, *, environment_id: str,
                                  pinned_by: str, approval_reference: str,
                                  valid_for_seconds: int, now: datetime | None = None) -> dict:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("current_authorized") is not True
            or checkpoint_report.get("head_decision") != "authorize"
            or checkpoint_report.get("production_access_granted") is not False):
        raise ValueError("provenance_runtime_pin_requires_current_authorized_checkpoint")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_PIN_SECONDS:
        raise ValueError("provenance_runtime_pin_validity_must_be_between_1_second_and_7_days")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.runtime-identity-acceptance-recovery-provenance-runtime-pin/1",
        "environment_id": environment_id.strip(), "registry_sha256": checkpoint_report["registry_sha256"],
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "review_sequence": checkpoint_report["head_sequence"],
        "review_receipt_sha256": checkpoint_report["head_receipt_sha256"],
        "review_decision": checkpoint_report["head_decision"],
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by.strip(), "approval_reference": approval_reference.strip(),
    }
    Draft202012Validator(decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def _runtime_readonly_file(path: Path, label: str, mountinfo_path: Path, statvfs_fn):
    from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
    path = Path(path)
    if not path.is_absolute():
        raise ValueError(f"provenance_runtime_{label}_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"provenance_runtime_{label}_symlink_rejected")
    if not path.is_file():
        raise ValueError(f"provenance_runtime_{label}_file_missing")
    parent, item = path.parent.stat(), path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or item.st_uid != parent.st_uid or item.st_uid not in {0, os.geteuid()}
            or not stat.S_ISREG(item.st_mode) or stat.S_IMODE(item.st_mode) & 0o022):
        raise ValueError(f"provenance_runtime_{label}_permissions_or_owner_invalid")
    return path, _read_only_mount(path, mountinfo_path, statvfs_fn)


def verify_provenance_runtime_pin(pin_path: Path, registry_path: Path, checkpoint_path: Path,
                                 signature_path: Path, checkpoint_report: dict, *,
                                 environment_id: str, mountinfo_path: Path = Path("/proc/self/mountinfo"),
                                 statvfs_fn=os.statvfs, now: datetime | None = None) -> dict:
    observations = {}
    for path, label in ((pin_path, "pin"), (registry_path, "registry"),
                        (checkpoint_path, "checkpoint"), (signature_path, "signature")):
        _, observations[label] = _runtime_readonly_file(path, label, mountinfo_path, statvfs_fn)
    raw = read_file(pin_path, 1024 * 1024)
    value = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    registry_raw = read_file(registry_path, MAX_REGISTRY_BYTES)
    expected = {
        "environment_id": environment_id,
        "registry_sha256": hashlib.sha256(registry_raw).hexdigest(),
        "checkpoint_sha256": checkpoint_report.get("checkpoint_sha256"),
        "checkpoint_sequence": checkpoint_report.get("checkpoint_sequence"),
        "review_sequence": checkpoint_report.get("head_sequence"),
        "review_receipt_sha256": checkpoint_report.get("head_receipt_sha256"),
        "review_decision": checkpoint_report.get("head_decision"),
    }
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("current_authorized") is not True
            or any(value.get(key) != item for key, item in expected.items())):
        raise ValueError("provenance_runtime_pin_does_not_match_checkpointed_current_head")
    instant = now or datetime.now(timezone.utc)
    pinned_at = datetime.fromisoformat(value["pinned_at"].replace("Z", "+00:00"))
    expires_at = datetime.fromisoformat(value["expires_at"].replace("Z", "+00:00"))
    if (pinned_at.tzinfo is None or expires_at.tzinfo is None or pinned_at > instant
            or expires_at <= pinned_at or (expires_at-pinned_at).total_seconds() > MAX_PIN_SECONDS):
        raise ValueError("provenance_runtime_pin_validity_window_invalid")
    if instant >= expires_at:
        raise ValueError("provenance_runtime_pin_expired")
    return {"status": "verified_read_only_current_head_pin", "pin_sha256": hashlib.sha256(raw).hexdigest(),
            **expected, "expires_at": value["expires_at"], "pin_mount": observations["pin"],
            "registry_mount": observations["registry"], "checkpoint_mount": observations["checkpoint"],
            "checkpoint_signature_mount": observations["signature"],
            "pin_origin_independently_authenticated": False,
            "registry_read_only_runtime_verified": True, "checkpoint_read_only_runtime_verified": True,
            "checkpoint_signature_read_only_runtime_verified": True,
            "authorization_changed": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("registry", type=Path)
    create.add_argument("owner_id")
    create.add_argument("--trust-manifest", type=Path, required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--previous-checkpoint", type=Path)
    create.add_argument("--previous-signature", type=Path)
    create.add_argument("--previous-public-key", type=Path)
    create.add_argument("--previous-trust-manifest", type=Path)
    create.add_argument("--previous-trust-manifest-sha256")
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("checkpoint", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
        verify.add_argument(f"--{name}", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        verify.add_argument(f"--{name}", type=Path)
    verify.add_argument("--previous-trust-manifest-sha256")
    pin_create = commands.add_parser("pin-create")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
        pin_create.add_argument(f"--{name}", type=Path, required=True)
    pin_create.add_argument("--trust-manifest-sha256", required=True)
    pin_create.add_argument("--environment-id", required=True)
    pin_create.add_argument("--pinned-by", required=True)
    pin_create.add_argument("--approval-reference", required=True)
    pin_create.add_argument("--valid-for-seconds", type=int, default=86400)
    pin_create.add_argument("--output", type=Path, required=True)
    pin_verify = commands.add_parser("pin-verify")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest", "pin"):
        pin_verify.add_argument(f"--{name}", type=Path, required=True)
    pin_verify.add_argument("--trust-manifest-sha256", required=True)
    pin_verify.add_argument("--environment-id", required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            previous_fields = (args.previous_checkpoint, args.previous_signature,
                               args.previous_public_key, args.previous_trust_manifest)
            if any(previous_fields) and not all(previous_fields):
                raise ValueError("provenance_checkpoint_predecessor_inputs_incomplete")
            previous = None
            if all(previous_fields):
                previous = (*previous_fields, args.previous_trust_manifest_sha256 or args.trust_manifest_sha256)
            value = create_checkpoint(args.registry, args.owner_id,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, previous=previous)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o644)
            print(json.dumps({"created": True, "checkpoint_sha256": value["checkpoint_sha256"],
                              "sequence": value["sequence"]}, sort_keys=True))
        elif args.command == "sign":
            value = sign_checkpoint(args.checkpoint, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o644)
            print(json.dumps({"signed": True, "artifact_sha256": value["artifact_sha256"]}, sort_keys=True))
        else:
            report = verify_provenance_checkpoint(
                registry_path=args.registry, checkpoint_path=args.checkpoint,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                previous_checkpoint_path=getattr(args, "previous_checkpoint", None),
                previous_signature_path=getattr(args, "previous_signature", None),
                previous_public_key_path=getattr(args, "previous_public_key", None),
                previous_trust_manifest_path=getattr(args, "previous_trust_manifest", None),
                previous_trust_manifest_sha256=getattr(args, "previous_trust_manifest_sha256", None))
            if args.command == "pin-create":
                value = create_provenance_runtime_pin(report, environment_id=args.environment_id,
                    pinned_by=args.pinned_by, approval_reference=args.approval_reference,
                    valid_for_seconds=args.valid_for_seconds)
                atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o600)
                print(json.dumps({"created": True, "checkpoint_sequence": report["checkpoint_sequence"]}, sort_keys=True))
            elif args.command == "pin-verify":
                report = verify_provenance_runtime_pin(args.pin, args.registry, args.checkpoint,
                    args.signature, report, environment_id=args.environment_id)
                print(json.dumps(report, sort_keys=True))
            else:
                print(json.dumps(report, sort_keys=True))
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
