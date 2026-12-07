"""Create and verify a protected runtime pin for the provenance registry's current head."""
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
from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES  # noqa: E402
from scripts.decision_review_registry_checkpoint import read_file  # noqa: E402
from scripts.deployment_identity_checkpoint_pin_provenance_registry import reconcile_registry  # noqa: E402
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

PIN_FILE_ENV = "AETHERSTACK_DEPLOYMENT_IDENTITY_CHECKPOINT_PIN_PROVENANCE_HEAD_PIN_FILE"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60
SCHEMA_PATH = ROOT / "vision/schemas/deployment-identity-checkpoint-pin-provenance-head-pin-v1.schema.json"


def _time(value: str, label: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"pin_provenance_head_{label}_invalid") from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"pin_provenance_head_{label}_timezone_required")
    return result.astimezone(timezone.utc)


def create_head_pin(registry_path: Path, *, pinned_by: str, approval_reference: str,
                    valid_for_seconds: int, now: datetime | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("pin_provenance_head_pin_validity_must_be_between_1_second_and_7_days")
    chain = reconcile_registry(registry_path)
    if chain["head_sequence"] is None:
        raise ValueError("pin_provenance_registry_has_no_attestation_head")
    instant = now or datetime.now(timezone.utc)
    instant = instant.astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.deployment-identity-checkpoint-pin-provenance-head-pin/1",
        "registry_sha256": chain["registry_sha256"],
        "attestation_sequence": chain["head_sequence"],
        "attestation_sha256": chain["head_attestation_sha256"],
        "pinned_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by.strip(), "approval_reference": approval_reference.strip(),
    }
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(value)
    return value


def verify_head_pin(pin_path: Path, registry_path: Path, *,
                    mountinfo_path: Path = Path("/proc/self/mountinfo"),
                    statvfs_fn=os.statvfs, now: datetime | None = None) -> dict:
    def check_runtime_file(path: Path, label: str) -> tuple[Path, dict]:
        path = Path(path)
        if not path.is_absolute():
            raise ValueError(f"pin_provenance_{label}_path_must_be_absolute")
        cursor = Path(path.anchor)
        for part in path.parts[1:]:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError(f"pin_provenance_{label}_symlink_rejected")
        if not path.is_file():
            raise ValueError(f"pin_provenance_{label}_file_missing")
        parent, file = path.parent.stat(), path.stat()
        if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022:
            raise ValueError(f"pin_provenance_{label}_parent_permissions_invalid")
        if file.st_uid != parent.st_uid or file.st_uid not in {0, os.geteuid()}:
            raise ValueError(f"pin_provenance_{label}_owner_mismatch")
        if not stat.S_ISREG(file.st_mode) or stat.S_IMODE(file.st_mode) & 0o022:
            raise ValueError(f"pin_provenance_{label}_file_permissions_invalid")
        mount = _read_only_mount(path, mountinfo_path, statvfs_fn)
        return path, mount

    pin_path, mount = check_runtime_file(Path(pin_path), "head_pin")
    registry_path, registry_mount = check_runtime_file(Path(registry_path), "registry")
    raw = read_file(pin_path, 1024 * 1024)
    value = decode_unique_json(raw.decode())
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(value)
    registry_raw = read_file(registry_path, MAX_REGISTRY_BYTES)
    chain = reconcile_registry(registry_path)
    if (hashlib.sha256(registry_raw).hexdigest() != value["registry_sha256"]
            or chain["registry_sha256"] != value["registry_sha256"]
            or chain["head_sequence"] != value["attestation_sequence"]
            or chain["head_attestation_sha256"] != value["attestation_sha256"]):
        raise ValueError("pin_provenance_registry_head_does_not_match_runtime_pin")
    instant = now or datetime.now(timezone.utc)
    pinned_at, expires_at = _time(value["pinned_at"], "pinned_at"), _time(value["expires_at"], "expires_at")
    if pinned_at > instant or expires_at <= pinned_at or (expires_at - pinned_at).total_seconds() > MAX_VALIDITY_SECONDS:
        raise ValueError("pin_provenance_head_pin_validity_window_invalid")
    if instant >= expires_at:
        raise ValueError("pin_provenance_head_pin_expired")
    return {"status": "verified_read_only_runtime_head_pin",
            "pin_file_sha256": hashlib.sha256(raw).hexdigest(),
            "registry_sha256": value["registry_sha256"],
            "attestation_sequence": value["attestation_sequence"],
            "attestation_sha256": value["attestation_sha256"],
            "expires_at": value["expires_at"], "pinned_by_claim": value["pinned_by"],
            "approval_reference": value["approval_reference"], "mount": mount,
            "registry_mount": registry_mount,
            "registry_path": str(registry_path),
            "registry_read_only_runtime_verified": True,
            "pin_origin_independently_authenticated": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("create")
    create.add_argument("registry", type=Path)
    create.add_argument("--pinned-by", required=True)
    create.add_argument("--approval-reference", required=True)
    create.add_argument("--valid-for-seconds", type=int, required=True)
    create.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("registry", type=Path)
    verify.add_argument("--pin-file", type=Path, default=Path(os.environ.get(PIN_FILE_ENV, "")))
    args = parser.parse_args()
    try:
        if args.action == "create":
            value = create_head_pin(args.registry, pinned_by=args.pinned_by,
                                    approval_reference=args.approval_reference,
                                    valid_for_seconds=args.valid_for_seconds)
            from scripts.safe_artifact import atomic_create_artifact
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"created": True, "registry_sha256": value["registry_sha256"],
                      "attestation_sequence": value["attestation_sequence"],
                      "attestation_sha256": value["attestation_sha256"]}
        else:
            report = verify_head_pin(args.pin_file, args.registry)
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
