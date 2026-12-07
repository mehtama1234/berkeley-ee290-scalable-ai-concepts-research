#!/usr/bin/env python3
"""Checkpoint and runtime-pin the platform-owner acceptance registry."""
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

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES
from scripts.decision_review_registry_checkpoint import (
    MAX_BYTES, create_checkpoint, load_checkpoint, read_file, sign_checkpoint, verify_checkpoint,
)
from scripts.platform_owner_evidence_acceptance import reconcile_registry
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
from services.common.strict_json import decode_unique_json

ROOT = Path(__file__).resolve().parents[1]
PIN_SCHEMA_PATH = ROOT / "vision/schemas/platform-owner-evidence-acceptance-runtime-pin-v1.schema.json"
MAX_PIN_SECONDS = 7 * 24 * 60 * 60


def verify_registry_checkpoint(*, registry_path: Path, checkpoint_path: Path, signature_path: Path,
        public_key_path: Path, trust_manifest_path: Path, trust_manifest_sha256: str,
        environment_id: str, acceptance_report: dict | None = None,
        previous_checkpoint_path: Path | None = None, previous_signature_path: Path | None = None,
        previous_public_key_path: Path | None = None, previous_trust_manifest_path: Path | None = None,
        previous_trust_manifest_sha256: str | None = None) -> dict:
    previous = (previous_checkpoint_path, previous_signature_path,
                previous_public_key_path, previous_trust_manifest_path)
    if any(item is not None for item in previous) and not all(item is not None for item in previous):
        raise ValueError("platform_owner_acceptance_checkpoint_predecessor_inputs_incomplete")
    signer = verify_checkpoint(checkpoint_path, signature_path, public_key_path, registry_path,
                               trust_manifest_path, trust_manifest_sha256)
    checkpoint = load_checkpoint(checkpoint_path)
    chain = reconcile_registry(registry_path, environment_id=environment_id)
    if (checkpoint["registry_sha256"] != chain["registry_sha256"]
            or checkpoint["entry_count"] != chain["entry_count"]):
        raise ValueError("platform_owner_acceptance_checkpoint_does_not_cover_current_registry")
    if chain["head_sequence"] is None:
        raise ValueError("platform_owner_acceptance_checkpoint_requires_review_head")
    if chain["head_signer_key_id"] == signer["checkpoint_signer_key_id"]:
        raise ValueError("platform_owner_acceptance_checkpoint_custodian_must_use_distinct_key")
    if acceptance_report is not None:
        if (acceptance_report["receipt_sha256"] != chain["head_receipt_sha256"]
                or acceptance_report["packet_sha256"] != chain["head_packet_sha256"]):
            raise ValueError("platform_owner_acceptance_checkpoint_head_or_custodian_mismatch")
    succession, previous_sequence = "not_provided", None
    if all(item is not None for item in previous):
        verify_checkpoint(previous_checkpoint_path, previous_signature_path, previous_public_key_path,
            registry_path, previous_trust_manifest_path,
            previous_trust_manifest_sha256 or trust_manifest_sha256)
        prior = load_checkpoint(previous_checkpoint_path)
        if (checkpoint["sequence"] != prior["sequence"] + 1
                or checkpoint["previous_checkpoint_sha256"] != prior["checkpoint_sha256"]
                or checkpoint["entry_count"] <= prior["entry_count"]):
            raise ValueError("platform_owner_acceptance_checkpoint_successor_link_invalid")
        succession, previous_sequence = "verified_successor", prior["sequence"]
    return {"status": "verified_current", "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"], "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": signer["checkpoint_signer_key_id"],
        "trust_manifest_sha256": trust_manifest_sha256, "registry_sha256": chain["registry_sha256"],
        "registry_entry_count": chain["entry_count"], "head_sequence": chain["head_sequence"],
        "head_receipt_sha256": chain["head_receipt_sha256"], "head_packet_sha256": chain["head_packet_sha256"],
        "head_decision": chain["head_decision"], "head_reviewer_id": chain["head_reviewer_id"],
        "head_expires_at": chain["head_expires_at"], "checkpoint_succession_status": succession,
        "previous_checkpoint_sequence": previous_sequence, "checkpoint_signature_verified": True,
        "authorization_changed": False, "production_access_granted": False}


def create_runtime_pin(checkpoint_report: dict, *, environment_id: str, pinned_by: str,
                       approval_reference: str, valid_for_seconds: int,
                       now: datetime | None = None) -> dict:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("head_decision") not in {"accept", "revoke"}
            or checkpoint_report.get("production_access_granted") is not False):
        raise ValueError("platform_owner_acceptance_pin_requires_verified_current_checkpoint")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_PIN_SECONDS:
        raise ValueError("platform_owner_acceptance_pin_validity_must_be_between_1_second_and_7_days")
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {"schema": "aetherstack.platform-owner-evidence-acceptance-runtime-pin/1",
        "environment_id": environment_id, "registry_sha256": checkpoint_report["registry_sha256"],
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "review_sequence": checkpoint_report["head_sequence"],
        "review_receipt_sha256": checkpoint_report["head_receipt_sha256"],
        "packet_sha256": checkpoint_report["head_packet_sha256"],
        "review_decision": checkpoint_report["head_decision"],
        "pinned_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": (now+timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by.strip(), "approval_reference": approval_reference.strip()}
    Draft202012Validator(decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def _runtime_readonly_file(path: Path, label: str, mountinfo_path: Path, statvfs_fn):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError(f"platform_owner_acceptance_runtime_{label}_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"platform_owner_acceptance_runtime_{label}_symlink_rejected")
    if not path.is_file():
        raise ValueError(f"platform_owner_acceptance_runtime_{label}_file_missing")
    parent, item = path.parent.stat(), path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or item.st_uid != parent.st_uid or item.st_uid not in {0, os.geteuid()}
            or not stat.S_ISREG(item.st_mode) or stat.S_IMODE(item.st_mode) & 0o022):
        raise ValueError(f"platform_owner_acceptance_runtime_{label}_permissions_or_owner_invalid")
    return _read_only_mount(path, mountinfo_path, statvfs_fn)


def verify_runtime_pin(*, pin_path: Path, registry_path: Path, checkpoint_path: Path,
        signature_path: Path, checkpoint_report: dict, environment_id: str,
        mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=os.statvfs,
        now: datetime | None = None) -> dict:
    mounts = {name: _runtime_readonly_file(path, name, mountinfo_path, statvfs_fn)
        for name, path in (("pin", pin_path), ("registry", registry_path),
                           ("checkpoint", checkpoint_path), ("signature", signature_path))}
    raw = read_file(pin_path, MAX_BYTES)
    pin = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(pin)
    registry_raw = read_file(registry_path, MAX_REGISTRY_BYTES)
    expected = {"environment_id": environment_id,
        "registry_sha256": hashlib.sha256(registry_raw).hexdigest(),
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "review_sequence": checkpoint_report["head_sequence"],
        "review_receipt_sha256": checkpoint_report["head_receipt_sha256"],
        "packet_sha256": checkpoint_report["head_packet_sha256"],
        "review_decision": checkpoint_report["head_decision"]}
    if (checkpoint_report.get("status") != "verified_current"
            or any(pin.get(key) != value for key, value in expected.items())):
        raise ValueError("platform_owner_acceptance_runtime_pin_does_not_match_current_head")
    now = now or datetime.now(timezone.utc)
    pinned_at = datetime.fromisoformat(pin["pinned_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(pin["expires_at"].replace("Z", "+00:00"))
    if (pinned_at.tzinfo is None or expires.tzinfo is None or pinned_at > now or expires <= pinned_at
            or (expires-pinned_at).total_seconds() > MAX_PIN_SECONDS):
        raise ValueError("platform_owner_acceptance_runtime_pin_validity_invalid")
    if now >= expires:
        raise ValueError("platform_owner_acceptance_runtime_pin_expired")
    return {"status": "verified_read_only_current_head_pin", "pin_sha256": hashlib.sha256(raw).hexdigest(),
        **expected, "expires_at": pin["expires_at"], "mounts": mounts,
        "origin_independently_authenticated": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("registry", type=Path); create.add_argument("owner_id")
    create.add_argument("--trust-manifest", type=Path, required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        create.add_argument(f"--{name}", type=Path)
    create.add_argument("--previous-trust-manifest-sha256")
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign"); sign.add_argument("checkpoint", type=Path)
    sign.add_argument("--private-key", type=Path, required=True); sign.add_argument("--output", type=Path, required=True)
    for name in ("verify", "pin-create", "pin-verify"):
        command = sub.add_parser(name)
        for arg in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
            command.add_argument(f"--{arg}", type=Path, required=True)
        command.add_argument("--trust-manifest-sha256", required=True)
        command.add_argument("--environment-id", required=True)
        for arg in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
            command.add_argument(f"--{arg}", type=Path)
        command.add_argument("--previous-trust-manifest-sha256")
        if name == "pin-create":
            command.add_argument("--pinned-by", required=True); command.add_argument("--approval-reference", required=True)
            command.add_argument("--valid-for-seconds", type=int, default=86400); command.add_argument("--output", type=Path, required=True)
        if name == "pin-verify":
            command.add_argument("--pin", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            prior_fields = (args.previous_checkpoint, args.previous_signature,
                args.previous_public_key, args.previous_trust_manifest)
            if any(prior_fields) and not all(prior_fields):
                raise ValueError("platform_owner_acceptance_checkpoint_predecessor_inputs_incomplete")
            prior = (*prior_fields, args.previous_trust_manifest_sha256 or args.trust_manifest_sha256) if all(prior_fields) else None
            checkpoint = create_checkpoint(args.registry, args.owner_id,
                trust_manifest_path=args.trust_manifest, trust_manifest_sha256=args.trust_manifest_sha256, previous=prior)
            atomic_create_artifact(args.output, (json.dumps(checkpoint, sort_keys=True)+"\n").encode(), mode=0o600)
            report = {"created": True, "checkpoint_sha256": checkpoint["checkpoint_sha256"], "sequence": checkpoint["sequence"]}
        elif args.command == "sign":
            signature = sign_checkpoint(args.checkpoint, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(signature, sort_keys=True)+"\n").encode(), mode=0o600)
            report = {"signed": True, "checkpoint_sha256": signature["artifact_sha256"]}
        else:
            report = verify_registry_checkpoint(registry_path=args.registry, checkpoint_path=args.checkpoint,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest, trust_manifest_sha256=args.trust_manifest_sha256,
                environment_id=args.environment_id, previous_checkpoint_path=args.previous_checkpoint,
                previous_signature_path=args.previous_signature, previous_public_key_path=args.previous_public_key,
                previous_trust_manifest_path=args.previous_trust_manifest,
                previous_trust_manifest_sha256=args.previous_trust_manifest_sha256)
            if args.command == "pin-create":
                pin = create_runtime_pin(report, environment_id=args.environment_id, pinned_by=args.pinned_by,
                    approval_reference=args.approval_reference, valid_for_seconds=args.valid_for_seconds)
                atomic_create_artifact(args.output, (json.dumps(pin, sort_keys=True)+"\n").encode(), mode=0o600)
                report = {"created": True, "checkpoint_sequence": report["checkpoint_sequence"],
                          "review_sequence": report["head_sequence"]}
            elif args.command == "pin-verify":
                report = verify_runtime_pin(pin_path=args.pin, registry_path=args.registry,
                    checkpoint_path=args.checkpoint, signature_path=args.signature,
                    checkpoint_report=report, environment_id=args.environment_id)
        print(json.dumps(report, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
