#!/usr/bin/env python3
"""Create and verify signed checkpoints for acceptance pin recovery reviews."""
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
from scripts.decision_review_registry_checkpoint import (  # noqa: E402
    create_checkpoint, load_checkpoint, read_file, sign_checkpoint, verify_checkpoint,
)
from scripts.runtime_identity_acceptance_pin_recovery_registry import reconcile_registry  # noqa: E402
from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

PIN_FILE_ENV = "AETHERSTACK_RUNTIME_IDENTITY_ACCEPTANCE_RECOVERY_REGISTRY_PIN_FILE"
PIN_SCHEMA_PATH = ROOT / "vision/schemas/runtime-identity-acceptance-recovery-registry-runtime-pin-v1.schema.json"
MAX_PIN_SECONDS = 7 * 24 * 60 * 60


def verify_recovery_checkpoint(*, registry_path: Path, checkpoint_path: Path,
                                signature_path: Path, public_key_path: Path,
                                trust_manifest_path: Path, trust_manifest_sha256: str,
                                environment_id: str,
                                previous_checkpoint_path: Path | None = None,
                                previous_signature_path: Path | None = None,
                                previous_public_key_path: Path | None = None,
                                previous_trust_manifest_path: Path | None = None,
                                previous_trust_manifest_sha256: str | None = None) -> dict:
    previous = (previous_checkpoint_path, previous_signature_path,
                previous_public_key_path, previous_trust_manifest_path)
    if any(item is not None for item in previous) and not all(item is not None for item in previous):
        raise ValueError("pin_recovery_checkpoint_predecessor_inputs_incomplete")
    current_signer = verify_checkpoint(
        checkpoint_path, signature_path, public_key_path, registry_path,
        trust_manifest_path, trust_manifest_sha256,
    )
    checkpoint = load_checkpoint(checkpoint_path)
    chain = reconcile_registry(registry_path, environment_id=environment_id)
    if (checkpoint["registry_sha256"] != chain["registry_sha256"]
            or checkpoint["entry_count"] != chain["entry_count"]):
        raise ValueError("pin_recovery_checkpoint_does_not_cover_current_registry")
    succession, previous_sequence = "not_provided", None
    if all(item is not None for item in previous):
        verify_checkpoint(
            previous_checkpoint_path, previous_signature_path, previous_public_key_path,
            registry_path, previous_trust_manifest_path,
            previous_trust_manifest_sha256 or trust_manifest_sha256,
        )
        prior = load_checkpoint(previous_checkpoint_path)
        if (checkpoint["sequence"] != prior["sequence"] + 1
                or checkpoint["previous_checkpoint_sha256"] != prior["checkpoint_sha256"]):
            raise ValueError("pin_recovery_checkpoint_successor_link_invalid")
        if checkpoint["entry_count"] <= prior["entry_count"]:
            raise ValueError("pin_recovery_checkpoint_has_no_registry_progress")
        succession, previous_sequence = "verified_successor", prior["sequence"]
    return {
        "status": "verified_current", "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"], "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": current_signer["checkpoint_signer_key_id"],
        "registry_sha256": chain["registry_sha256"], "registry_entry_count": chain["entry_count"],
        "recovery_review_sequence": chain["head_sequence"],
        "recovery_review_reviewer_id": chain["head_reviewer_id"],
        "recovery_review_expires_at": chain["head_expires_at"],
        "recovery_review_status": chain["head_status"],
        "recovery_review_receipt_sha256": chain["head_receipt_sha256"],
        "recovery_review_decision": chain["head_decision"],
        "current_recovery_authorized": chain["current_recovery_authorized"],
        "checkpoint_succession_status": succession, "previous_checkpoint_sequence": previous_sequence,
        "checkpoint_signature_verified": True, "authorization_changed": False,
        "production_access_granted": False,
    }


def create_recovery_registry_pin(checkpoint_report: dict, *, environment_id: str,
                                 pinned_by: str, approval_reference: str,
                                 valid_for_seconds: int,
                                 now: datetime | None = None) -> dict:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("production_access_granted") is not False
            or checkpoint_report.get("authorization_changed") is not False
            or checkpoint_report.get("current_recovery_authorized") is not True
            or checkpoint_report.get("recovery_review_decision") != "authorize"):
        raise ValueError("recovery_registry_pin_requires_current_authorized_checkpoint")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_PIN_SECONDS:
        raise ValueError("recovery_registry_pin_validity_must_be_between_1_second_and_7_days")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.runtime-identity-acceptance-recovery-registry-runtime-pin/1",
        "environment_id": environment_id,
        "registry_sha256": checkpoint_report["registry_sha256"],
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "review_sequence": checkpoint_report["recovery_review_sequence"],
        "review_receipt_sha256": checkpoint_report["recovery_review_receipt_sha256"],
        "review_decision": checkpoint_report["recovery_review_decision"],
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by.strip(), "approval_reference": approval_reference.strip(),
    }
    Draft202012Validator(decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def _runtime_readonly_file(path: Path, label: str, mountinfo_path: Path, statvfs_fn):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError(f"recovery_registry_runtime_{label}_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"recovery_registry_runtime_{label}_symlink_rejected")
    if not path.is_file():
        raise ValueError(f"recovery_registry_runtime_{label}_file_missing")
    parent, item = path.parent.stat(), path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or item.st_uid != parent.st_uid or item.st_uid not in {0, os.geteuid()}
            or not stat.S_ISREG(item.st_mode) or stat.S_IMODE(item.st_mode) & 0o022):
        raise ValueError(f"recovery_registry_runtime_{label}_permissions_or_owner_invalid")
    return path, _read_only_mount(path, mountinfo_path, statvfs_fn)


def verify_recovery_registry_pin(pin_path: Path, registry_path: Path,
                                 checkpoint_path: Path, signature_path: Path,
                                 checkpoint_report: dict, *,
                                 environment_id: str,
                                 mountinfo_path: Path = Path("/proc/self/mountinfo"),
                                 statvfs_fn=os.statvfs,
                                 now: datetime | None = None) -> dict:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("current_recovery_authorized") is not True
            or checkpoint_report.get("production_access_granted") is not False):
        raise ValueError("recovery_registry_runtime_pin_requires_current_authorized_checkpoint")
    pin_path, pin_mount = _runtime_readonly_file(pin_path, "pin", mountinfo_path, statvfs_fn)
    registry_path, registry_mount = _runtime_readonly_file(registry_path, "registry", mountinfo_path, statvfs_fn)
    checkpoint_path, checkpoint_mount = _runtime_readonly_file(checkpoint_path, "checkpoint", mountinfo_path, statvfs_fn)
    signature_path, signature_mount = _runtime_readonly_file(signature_path, "signature", mountinfo_path, statvfs_fn)
    raw = read_file(pin_path, 1024 * 1024)
    value = decode_unique_json(raw.decode("utf-8"))
    schema = decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(value)
    raw_registry = read_file(registry_path, MAX_REGISTRY_BYTES)
    registry_digest = hashlib.sha256(raw_registry).hexdigest()
    expected = {
        "environment_id": environment_id, "registry_sha256": registry_digest,
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "review_sequence": checkpoint_report["recovery_review_sequence"],
        "review_receipt_sha256": checkpoint_report["recovery_review_receipt_sha256"],
        "review_decision": checkpoint_report["recovery_review_decision"],
    }
    if any(value.get(key) != expected_value for key, expected_value in expected.items()):
        raise ValueError("recovery_registry_runtime_pin_does_not_match_current_head")
    instant = now or datetime.now(timezone.utc)
    pinned_at = datetime.fromisoformat(value["pinned_at"].replace("Z", "+00:00"))
    expires_at = datetime.fromisoformat(value["expires_at"].replace("Z", "+00:00"))
    if (pinned_at.tzinfo is None or expires_at.tzinfo is None or pinned_at > instant
            or expires_at <= pinned_at or (expires_at - pinned_at).total_seconds() > MAX_PIN_SECONDS):
        raise ValueError("recovery_registry_runtime_pin_validity_window_invalid")
    if instant >= expires_at:
        raise ValueError("recovery_registry_runtime_pin_expired")
    return {
        "status": "verified_read_only_current_head_pin",
        "pin_sha256": hashlib.sha256(raw).hexdigest(), **expected,
        "pin_path": str(pin_path), "registry_path": str(registry_path),
        "checkpoint_path": str(checkpoint_path), "signature_path": str(signature_path),
        "pinned_by_claim": value["pinned_by"], "approval_reference": value["approval_reference"],
        "expires_at": value["expires_at"], "pin_mount": pin_mount,
        "registry_mount": registry_mount, "checkpoint_mount": checkpoint_mount,
        "checkpoint_signature_mount": signature_mount,
        "registry_read_only_runtime_verified": True, "checkpoint_read_only_runtime_verified": True,
        "checkpoint_signature_read_only_runtime_verified": True,
        "pin_origin_independently_authenticated": False,
        "authorization_changed": False, "production_access_granted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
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
    sign = sub.add_parser("sign")
    sign.add_argument("checkpoint", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    pin_create = sub.add_parser("pin-create")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
        pin_create.add_argument(f"--{name}", type=Path, required=True)
    pin_create.add_argument("--trust-manifest-sha256", required=True)
    pin_create.add_argument("--environment-id", required=True)
    pin_create.add_argument("--pinned-by", required=True)
    pin_create.add_argument("--approval-reference", required=True)
    pin_create.add_argument("--valid-for-seconds", type=int, default=86400)
    pin_create.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
        verify.add_argument(f"--{name}", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--environment-id", required=True)
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        verify.add_argument(f"--{name}", type=Path)
    verify.add_argument("--previous-trust-manifest-sha256")
    args = parser.parse_args()
    try:
        if args.command == "create":
            previous_fields = (args.previous_checkpoint, args.previous_signature,
                               args.previous_public_key, args.previous_trust_manifest)
            if any(previous_fields) and not all(previous_fields):
                raise ValueError("pin_recovery_checkpoint_predecessor_inputs_incomplete")
            previous = None
            if all(previous_fields):
                previous = (*previous_fields, args.previous_trust_manifest_sha256 or args.trust_manifest_sha256)
            value = create_checkpoint(args.registry, args.owner_id,
                                      trust_manifest_path=args.trust_manifest,
                                      trust_manifest_sha256=args.trust_manifest_sha256,
                                      previous=previous)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o644)
            print(json.dumps({"created": True, "checkpoint_sha256": value["checkpoint_sha256"],
                              "sequence": value["sequence"]}, sort_keys=True))
        elif args.command == "sign":
            envelope = sign_checkpoint(args.checkpoint, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(envelope, sort_keys=True) + "\n").encode(), mode=0o644)
            print(json.dumps({"signed": True, "artifact_sha256": envelope["artifact_sha256"]}, sort_keys=True))
        elif args.command in {"pin-create", "verify"}:
            report = verify_recovery_checkpoint(
                registry_path=args.registry, checkpoint_path=args.checkpoint,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                environment_id=args.environment_id,
                previous_checkpoint_path=getattr(args, "previous_checkpoint", None),
                previous_signature_path=getattr(args, "previous_signature", None),
                previous_public_key_path=getattr(args, "previous_public_key", None),
                previous_trust_manifest_path=getattr(args, "previous_trust_manifest", None),
                previous_trust_manifest_sha256=getattr(args, "previous_trust_manifest_sha256", None),
            )
            if args.command == "pin-create":
                value = create_recovery_registry_pin(
                    report, environment_id=args.environment_id, pinned_by=args.pinned_by,
                    approval_reference=args.approval_reference,
                    valid_for_seconds=args.valid_for_seconds,
                )
                atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o600)
                print(json.dumps({"created": True, "checkpoint_sequence": report["checkpoint_sequence"],
                                  "review_sequence": report["recovery_review_sequence"]}, sort_keys=True))
            else:
                print(json.dumps(report, sort_keys=True))
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
