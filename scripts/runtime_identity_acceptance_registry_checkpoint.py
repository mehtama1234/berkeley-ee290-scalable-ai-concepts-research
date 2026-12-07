#!/usr/bin/env python3
"""Create and verify signed checkpoints for the runtime identity acceptance registry."""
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
from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES  # noqa: E402
from scripts.runtime_identity_acceptance_registry import reconcile_registry  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

PIN_SCHEMA = ROOT / "vision/schemas/runtime-identity-acceptance-registry-runtime-pin-v1.schema.json"
MAX_PIN_SECONDS = 7 * 24 * 60 * 60


def create_runtime_pin(checkpoint_report: dict, *, environment_id: str, pinned_by: str,
                       approval_reference: str, valid_for_seconds: int,
                       recovery_report: dict | None = None,
                       now: datetime | None = None) -> dict:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("production_access_granted") is not False
            or checkpoint_report.get("authorization_changed") is not False):
        raise ValueError("runtime_pin_requires_verified_non_authorizing_acceptance_checkpoint")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_PIN_SECONDS:
        raise ValueError("runtime_identity_acceptance_pin_validity_must_be_between_1_second_and_7_days")
    recovery_sha256 = None
    if recovery_report is not None:
        if (recovery_report.get("status") != "verified_pin_recovery_review"
                or recovery_report.get("signature_verified") is not True
                or recovery_report.get("authorization_changed") is not False
                or recovery_report.get("production_access_granted") is not False
                or recovery_report.get("environment_id") != environment_id
                or recovery_report.get("checkpoint_sha256") != checkpoint_report.get("checkpoint_sha256")
                or recovery_report.get("acceptance_receipt_sha256") != checkpoint_report.get("acceptance_receipt_sha256")
                or recovery_report.get("distinct_reviewer_verified") is not True
                or pinned_by.strip() != recovery_report.get("reviewer_id")
                or approval_reference.strip() != recovery_report.get("receipt_id")):
            raise ValueError("runtime_pin_recovery_review_does_not_bind_current_checkpoint")
        recovery_sha256 = recovery_report["receipt_sha256"]
    instant = now or datetime.now(timezone.utc)
    instant = instant.astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.runtime-identity-acceptance-registry-runtime-pin/1",
        "environment_id": environment_id.strip(),
        "registry_sha256": checkpoint_report["registry_sha256"],
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "acceptance_sequence": checkpoint_report["acceptance_sequence"],
        "acceptance_receipt_sha256": checkpoint_report["acceptance_receipt_sha256"],
        "recovery_receipt_sha256": recovery_sha256,
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by.strip(), "approval_reference": approval_reference.strip(),
    }
    Draft202012Validator(decode_unique_json(PIN_SCHEMA.read_text(encoding="utf-8"))).validate(value)
    return value


def _runtime_readonly_file(path: Path, label: str, mountinfo_path: Path, statvfs_fn) -> tuple[Path, dict]:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError(f"runtime_identity_acceptance_{label}_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"runtime_identity_acceptance_{label}_symlink_rejected")
    if not path.is_file():
        raise ValueError(f"runtime_identity_acceptance_{label}_file_missing")
    parent, item = path.parent.stat(), path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or item.st_uid != parent.st_uid or item.st_uid not in {0, os.geteuid()}
            or not stat.S_ISREG(item.st_mode) or stat.S_IMODE(item.st_mode) & 0o022):
        raise ValueError(f"runtime_identity_acceptance_{label}_permissions_or_owner_invalid")
    return path, _read_only_mount(path, mountinfo_path, statvfs_fn)


def verify_runtime_pin(pin_path: Path, registry_path: Path, checkpoint_report: dict, *,
                       environment_id: str, mountinfo_path: Path = Path("/proc/self/mountinfo"),
                       statvfs_fn=os.statvfs, now: datetime | None = None,
                       recovery_report: dict | None = None) -> dict:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("authorization_changed") is not False
            or checkpoint_report.get("production_access_granted") is not False):
        raise ValueError("runtime_pin_requires_verified_non_authorizing_acceptance_checkpoint")
    pin_path, pin_mount = _runtime_readonly_file(pin_path, "pin", mountinfo_path, statvfs_fn)
    registry_path, registry_mount = _runtime_readonly_file(registry_path, "registry", mountinfo_path, statvfs_fn)
    raw_pin = read_file(pin_path, 1024 * 1024)
    value = decode_unique_json(raw_pin.decode("utf-8"))
    Draft202012Validator(decode_unique_json(PIN_SCHEMA.read_text(encoding="utf-8"))).validate(value)
    raw_registry = read_file(registry_path, MAX_REGISTRY_BYTES)
    chain = reconcile_registry(registry_path, environment_id=environment_id)
    expected = {
        "environment_id": environment_id,
        "registry_sha256": hashlib.sha256(raw_registry).hexdigest(),
        "checkpoint_sha256": checkpoint_report.get("checkpoint_sha256"),
        "checkpoint_sequence": checkpoint_report.get("checkpoint_sequence"),
        "acceptance_sequence": chain["head_sequence"],
        "acceptance_receipt_sha256": chain["head_receipt_sha256"],
    }
    recovery_sha = value.get("recovery_receipt_sha256")
    if recovery_sha is None:
        if recovery_report is not None:
            raise ValueError("runtime_identity_acceptance_pin_unexpected_recovery_review")
    elif (recovery_report is None
          or recovery_report.get("status") != "verified_pin_recovery_review"
          or recovery_report.get("signature_verified") is not True
          or recovery_report.get("authorization_changed") is not False
          or recovery_report.get("production_access_granted") is not False
          or recovery_report.get("receipt_sha256") != recovery_sha
          or recovery_report.get("environment_id") != environment_id
          or recovery_report.get("checkpoint_sha256") != checkpoint_report.get("checkpoint_sha256")
          or recovery_report.get("acceptance_receipt_sha256") != chain["head_receipt_sha256"]
          or recovery_report.get("distinct_reviewer_verified") is not True
          or value.get("pinned_by") != recovery_report.get("reviewer_id")
          or value.get("approval_reference") != recovery_report.get("receipt_id")):
        raise ValueError("runtime_identity_acceptance_pin_recovery_review_mismatch")
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("registry_sha256") != expected["registry_sha256"]
            or checkpoint_report.get("registry_entry_count") != chain["entry_count"]
            or checkpoint_report.get("acceptance_sequence") != chain["head_sequence"]
            or checkpoint_report.get("acceptance_receipt_sha256") != chain["head_receipt_sha256"]
            or any(value.get(field) != expected_value for field, expected_value in expected.items())):
        raise ValueError("runtime_identity_acceptance_pin_does_not_match_verified_current_head")
    instant = now or datetime.now(timezone.utc)
    pinned_at = datetime.fromisoformat(value["pinned_at"].replace("Z", "+00:00"))
    expires_at = datetime.fromisoformat(value["expires_at"].replace("Z", "+00:00"))
    if (pinned_at.tzinfo is None or expires_at.tzinfo is None or pinned_at > instant
            or expires_at <= pinned_at or (expires_at - pinned_at).total_seconds() > MAX_PIN_SECONDS):
        raise ValueError("runtime_identity_acceptance_pin_validity_window_invalid")
    if instant >= expires_at:
        raise ValueError("runtime_identity_acceptance_pin_expired")
    return {
        "status": "verified_read_only_current_head_pin",
        "pin_sha256": hashlib.sha256(raw_pin).hexdigest(),
        **expected, "expires_at": value["expires_at"],
        "pin_mount": pin_mount, "registry_mount": registry_mount,
        "registry_read_only_runtime_verified": True,
        "pin_origin_independently_authenticated": False,
        "production_access_granted": False, "authorization_changed": False,
    }


def verify_acceptance_checkpoint(*, registry_path: Path, checkpoint_path: Path,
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
        raise ValueError("runtime_identity_acceptance_checkpoint_predecessor_inputs_incomplete")
    if previous_trust_manifest_sha256 is not None and not all(previous):
        raise ValueError("runtime_identity_acceptance_checkpoint_predecessor_pin_without_receipt")
    current_checkpoint_signer = verify_checkpoint(
        checkpoint_path, signature_path, public_key_path, registry_path,
        trust_manifest_path, trust_manifest_sha256,
    )
    checkpoint = load_checkpoint(checkpoint_path)
    chain = reconcile_registry(registry_path, environment_id=environment_id)
    if checkpoint["registry_sha256"] != chain["registry_sha256"]:
        raise ValueError("runtime_identity_acceptance_checkpoint_does_not_cover_current_registry_bytes")
    if checkpoint["entry_count"] != chain["entry_count"]:
        raise ValueError("runtime_identity_acceptance_checkpoint_entry_count_mismatch")
    succession = "not_provided"
    previous_sequence = None
    if all(item is not None for item in previous):
        previous_pin = previous_trust_manifest_sha256 or trust_manifest_sha256
        verify_checkpoint(
            previous_checkpoint_path, previous_signature_path, previous_public_key_path,
            registry_path, previous_trust_manifest_path, previous_pin,
        )
        prior = load_checkpoint(previous_checkpoint_path)
        if checkpoint["sequence"] != prior["sequence"] + 1:
            raise ValueError("runtime_identity_acceptance_checkpoint_sequence_does_not_follow_predecessor")
        if checkpoint["previous_checkpoint_sha256"] != prior["checkpoint_sha256"]:
            raise ValueError("runtime_identity_acceptance_checkpoint_predecessor_digest_mismatch")
        if checkpoint["entry_count"] <= prior["entry_count"]:
            raise ValueError("runtime_identity_acceptance_checkpoint_has_no_registry_progress")
        succession, previous_sequence = "verified_successor", prior["sequence"]
    return {
        "status": "verified_current", "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"], "registry_sha256": chain["registry_sha256"],
        "registry_entry_count": chain["entry_count"], "acceptance_sequence": chain["head_sequence"],
        "acceptance_receipt_sha256": chain["head_receipt_sha256"],
        "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": current_checkpoint_signer["checkpoint_signer_key_id"],
        "acceptance_reviewer_ids": chain["reviewer_ids"],
        "checkpoint_succession_status": succession,
        "previous_checkpoint_sequence": previous_sequence,
        "checkpoint_signature_verified": True, "authorization_changed": False,
        "production_access_granted": False,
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
    verify = sub.add_parser("verify")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
        verify.add_argument(f"--{name}", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--environment-id", required=True)
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        verify.add_argument(f"--{name}", type=Path)
    verify.add_argument("--previous-trust-manifest-sha256")
    pin_create = sub.add_parser("pin-create")
    pin_create.add_argument("--registry", type=Path, required=True)
    pin_create.add_argument("--checkpoint", type=Path, required=True)
    pin_create.add_argument("--signature", type=Path, required=True)
    pin_create.add_argument("--public-key", type=Path, required=True)
    pin_create.add_argument("--trust-manifest", type=Path, required=True)
    pin_create.add_argument("--trust-manifest-sha256", required=True)
    pin_create.add_argument("--environment-id", required=True)
    pin_create.add_argument("--pinned-by", required=True)
    pin_create.add_argument("--approval-reference", required=True)
    pin_create.add_argument("--valid-for-seconds", type=int, required=True)
    pin_create.add_argument("--output", type=Path, required=True)
    pin_create.add_argument("--recovery-report", type=Path)
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        pin_create.add_argument(f"--{name}", type=Path)
    pin_create.add_argument("--previous-trust-manifest-sha256")
    pin_verify = sub.add_parser("pin-verify")
    pin_verify.add_argument("--pin", type=Path, required=True)
    pin_verify.add_argument("--registry", type=Path, required=True)
    pin_verify.add_argument("--checkpoint", type=Path, required=True)
    pin_verify.add_argument("--signature", type=Path, required=True)
    pin_verify.add_argument("--public-key", type=Path, required=True)
    pin_verify.add_argument("--trust-manifest", type=Path, required=True)
    pin_verify.add_argument("--trust-manifest-sha256", required=True)
    pin_verify.add_argument("--environment-id", required=True)
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        pin_verify.add_argument(f"--{name}", type=Path)
    pin_verify.add_argument("--previous-trust-manifest-sha256")
    args = parser.parse_args()
    try:
        if args.command == "create":
            prior_fields = (args.previous_checkpoint, args.previous_signature,
                            args.previous_public_key, args.previous_trust_manifest)
            if any(prior_fields) and not all(prior_fields):
                raise ValueError("runtime_identity_acceptance_checkpoint_predecessor_inputs_incomplete")
            previous = None
            if all(prior_fields):
                previous = (*prior_fields, args.previous_trust_manifest_sha256 or args.trust_manifest_sha256)
            value = create_checkpoint(
                args.registry, args.owner_id, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, previous=previous,
            )
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o644)
            print(json.dumps({"created": True, "checkpoint_sha256": value["checkpoint_sha256"],
                              "sequence": value["sequence"], "production_access_granted": False}, sort_keys=True))
        elif args.command == "sign":
            envelope = sign_checkpoint(args.checkpoint, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(envelope, sort_keys=True) + "\n").encode(), mode=0o644)
            print(json.dumps({"signed": True, "artifact_sha256": envelope["artifact_sha256"]}, sort_keys=True))
        elif args.command == "verify":
            report = verify_acceptance_checkpoint(
                registry_path=args.registry, checkpoint_path=args.checkpoint,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                environment_id=args.environment_id,
                previous_checkpoint_path=args.previous_checkpoint,
                previous_signature_path=args.previous_signature,
                previous_public_key_path=args.previous_public_key,
                previous_trust_manifest_path=args.previous_trust_manifest,
                previous_trust_manifest_sha256=args.previous_trust_manifest_sha256,
            )
            print(json.dumps(report, sort_keys=True))
        elif args.command == "pin-create":
            checkpoint_report = verify_acceptance_checkpoint(
                registry_path=args.registry, checkpoint_path=args.checkpoint,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                environment_id=args.environment_id,
                previous_checkpoint_path=args.previous_checkpoint,
                previous_signature_path=args.previous_signature,
                previous_public_key_path=args.previous_public_key,
                previous_trust_manifest_path=args.previous_trust_manifest,
                previous_trust_manifest_sha256=args.previous_trust_manifest_sha256,
            )
            recovery_report = None
            if args.recovery_report is not None:
                recovery_report = decode_unique_json(read_file(args.recovery_report, 1024 * 1024).decode("utf-8"))
            pin = create_runtime_pin(
                checkpoint_report, environment_id=args.environment_id, pinned_by=args.pinned_by,
                approval_reference=args.approval_reference, valid_for_seconds=args.valid_for_seconds,
                recovery_report=recovery_report,
            )
            atomic_create_artifact(args.output, (json.dumps(pin, sort_keys=True) + "\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "registry_sha256": pin["registry_sha256"],
                              "checkpoint_sha256": pin["checkpoint_sha256"], "expires_at": pin["expires_at"]}, sort_keys=True))
        else:
            checkpoint_report = verify_acceptance_checkpoint(
                registry_path=args.registry, checkpoint_path=args.checkpoint,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                environment_id=args.environment_id,
                previous_checkpoint_path=args.previous_checkpoint,
                previous_signature_path=args.previous_signature,
                previous_public_key_path=args.previous_public_key,
                previous_trust_manifest_path=args.previous_trust_manifest,
                previous_trust_manifest_sha256=args.previous_trust_manifest_sha256,
            )
            report = verify_runtime_pin(
                args.pin, args.registry, checkpoint_report, environment_id=args.environment_id,
            )
            print(json.dumps(report, sort_keys=True))
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
