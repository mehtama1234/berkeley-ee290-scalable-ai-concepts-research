#!/usr/bin/env python3
"""Create and verify a custodian-signed checkpoint for approval digest succession."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import (
    create_checkpoint as _create_checkpoint,
    load_checkpoint,
    read_file,
    sign_checkpoint as _sign_checkpoint,
    verify_checkpoint as _verify_checkpoint,
)
from scripts.source_evidence_rights_pin_approval_digest_registry import reconcile_registry
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount


def create_registry_checkpoint(registry_path: Path, owner_id: str, *, trust_manifest_path: Path,
                               trust_manifest_sha256: str, previous: tuple | None = None) -> dict:
    chain = reconcile_registry(registry_path, tenant_id="__registry_checkpoint_all_tenants__")
    if chain["registry_entry_count"] == 0:
        raise ValueError("rights_pin_approval_digest_checkpoint_requires_nonempty_registry")
    checkpoint = _create_checkpoint(
        registry_path, owner_id, trust_manifest_path=trust_manifest_path,
        trust_manifest_sha256=trust_manifest_sha256, previous=previous,
    )
    if (checkpoint["registry_sha256"] != chain["registry_sha256"]
            or checkpoint["entry_count"] != chain["registry_entry_count"]):
        raise ValueError("rights_pin_approval_digest_checkpoint_does_not_cover_registry")
    return checkpoint


def sign_registry_checkpoint(checkpoint_path: Path, private_key_path: Path) -> dict:
    return _sign_checkpoint(checkpoint_path, private_key_path)


def _read_only_file(path: Path, label: str, mountinfo_path: Path, statvfs_fn) -> dict:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError(f"rights_pin_approval_digest_checkpoint_{label}_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"rights_pin_approval_digest_checkpoint_{label}_symlink_rejected")
    if not path.is_file():
        raise ValueError(f"rights_pin_approval_digest_checkpoint_{label}_file_missing")
    parent, info = path.parent.stat(), path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or info.st_uid != parent.st_uid or info.st_uid not in {0, os.geteuid()}
            or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o022):
        raise ValueError(f"rights_pin_approval_digest_checkpoint_{label}_permissions_or_owner_invalid")
    return _read_only_mount(path, mountinfo_path, statvfs_fn)


def verify_registry_checkpoint(*, registry_path: Path, checkpoint_path: Path,
                               signature_path: Path, public_key_path: Path,
                               trust_manifest_path: Path, trust_manifest_sha256: str,
                               tenant_id: str, mountinfo_path: Path = Path("/proc/self/mountinfo"),
                               statvfs_fn=None,
                               previous_checkpoint_path: Path | None = None,
                               previous_signature_path: Path | None = None,
                               previous_public_key_path: Path | None = None,
                               previous_trust_manifest_path: Path | None = None,
                               previous_trust_manifest_sha256: str | None = None) -> dict:
    previous_paths = (previous_checkpoint_path, previous_signature_path, previous_public_key_path,
                      previous_trust_manifest_path)
    if any(item is not None for item in previous_paths) and not all(item is not None for item in previous_paths):
        raise ValueError("rights_pin_approval_digest_checkpoint_predecessor_inputs_incomplete")
    if previous_trust_manifest_sha256 is not None and not all(item is not None for item in previous_paths):
        raise ValueError("rights_pin_approval_digest_checkpoint_predecessor_policy_pin_requires_receipt")
    mounts = {
        "checkpoint": _read_only_file(checkpoint_path, "receipt", mountinfo_path, statvfs_fn or os.statvfs),
        "signature": _read_only_file(signature_path, "signature", mountinfo_path, statvfs_fn or os.statvfs),
        "registry": _read_only_file(registry_path, "registry", mountinfo_path, statvfs_fn or os.statvfs),
    }
    signed = _verify_checkpoint(
        checkpoint_path, signature_path, public_key_path, registry_path,
        trust_manifest_path, trust_manifest_sha256,
    )
    checkpoint = load_checkpoint(checkpoint_path)
    chain = reconcile_registry(registry_path, tenant_id=tenant_id)
    raw = read_file(registry_path, 16 * 1024 * 1024)
    if (checkpoint["registry_sha256"] != hashlib.sha256(raw).hexdigest()
            or checkpoint["entry_count"] != chain["registry_entry_count"]
            or (chain["registry_entry_count"] and checkpoint["last_entry_sha256"] != _last_entry(raw))):
        raise ValueError("rights_pin_approval_digest_checkpoint_does_not_cover_current_registry_head")
    if chain["tenant_sequence"] is None:
        raise ValueError("rights_pin_approval_digest_checkpoint_tenant_missing_from_registry")

    succession, previous_sequence = "not_provided", None
    if all(item is not None for item in previous_paths):
        _verify_checkpoint(
            previous_checkpoint_path, previous_signature_path, previous_public_key_path,
            registry_path, previous_trust_manifest_path,
            previous_trust_manifest_sha256 or trust_manifest_sha256,
        )
        prior = load_checkpoint(previous_checkpoint_path)
        if (checkpoint["sequence"] != prior["sequence"] + 1
                or checkpoint["previous_checkpoint_sha256"] != prior["checkpoint_sha256"]
                or checkpoint["entry_count"] <= prior["entry_count"]):
            raise ValueError("rights_pin_approval_digest_checkpoint_successor_link_invalid")
        succession, previous_sequence = "verified_successor", prior["sequence"]
    return {
        "status": "verified_current",
        "tenant_id": tenant_id,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"],
        "registry_sha256": chain["registry_sha256"],
        "registry_entry_count": chain["registry_entry_count"],
        "tenant_sequence": chain["tenant_sequence"],
        "head_approval_receipt_sha256": chain["head_approval_receipt_sha256"],
        "head_approval_digest_pin_sha256": chain["head_approval_digest_pin_sha256"],
        "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": signed["checkpoint_signer_key_id"],
        "trust_manifest_sha256": trust_manifest_sha256,
        "checkpoint_succession_status": succession,
        "previous_checkpoint_sequence": previous_sequence,
        "checkpoint_signature_verified": True,
        "checkpoint_trust_manifest_verified": True,
        "checkpoint_origin_independently_authenticated": False,
        "checkpoint_key_custody_independently_verified": False,
        "mounts": mounts,
        "authorization_changed": False,
        "production_access_granted": False,
    }


def _last_entry(raw: bytes) -> str | None:
    if not raw:
        return None
    from scripts.source_evidence_rights_pin_approval_digest_registry import validate_registry
    return validate_registry(raw)[-1]["entry_sha256"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--registry", type=Path, required=True)
    create.add_argument("--owner-id", required=True)
    create.add_argument("--trust-manifest", type=Path, required=True)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--output", type=Path, required=True)
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        create.add_argument(f"--{name}", type=Path)
    create.add_argument("--previous-trust-manifest-sha256")
    sign = sub.add_parser("sign")
    sign.add_argument("--checkpoint", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    for name in ("registry", "checkpoint", "signature", "public-key", "trust-manifest"):
        verify.add_argument(f"--{name}", type=Path, required=True)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--tenant-id", required=True)
    verify.add_argument("--mountinfo", type=Path, default=Path("/proc/self/mountinfo"))
    for name in ("previous-checkpoint", "previous-signature", "previous-public-key", "previous-trust-manifest"):
        verify.add_argument(f"--{name}", type=Path)
    verify.add_argument("--previous-trust-manifest-sha256")
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            previous_items = (args.previous_checkpoint, args.previous_signature,
                              args.previous_public_key, args.previous_trust_manifest)
            if any(item is not None for item in previous_items) and not all(item is not None for item in previous_items):
                raise ValueError("rights_pin_approval_digest_checkpoint_predecessor_inputs_incomplete")
            previous = ((*previous_items, args.previous_trust_manifest_sha256 or args.trust_manifest_sha256)
                        if all(item is not None for item in previous_items) else None)
            value = create_registry_checkpoint(
                args.registry, args.owner_id, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, previous=previous,
            )
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"created": True, "checkpoint_sha256": value["checkpoint_sha256"], "output": str(args.output)}
        elif args.command == "sign":
            value = sign_registry_checkpoint(args.checkpoint, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"signed": True, "artifact_sha256": value["artifact_sha256"], "output": str(args.output)}
        else:
            report = verify_registry_checkpoint(
                registry_path=args.registry, checkpoint_path=args.checkpoint,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, tenant_id=args.tenant_id,
                mountinfo_path=args.mountinfo,
                previous_checkpoint_path=args.previous_checkpoint,
                previous_signature_path=args.previous_signature,
                previous_public_key_path=args.previous_public_key,
                previous_trust_manifest_path=args.previous_trust_manifest,
                previous_trust_manifest_sha256=args.previous_trust_manifest_sha256,
            )
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
