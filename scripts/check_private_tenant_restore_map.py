#!/usr/bin/env python3
"""Check an operator-reviewed identity map against a restored private-evidence vault.

The tool verifies namespace mechanics only. It cannot authenticate the supplied identity export,
reviewer, tenant ownership, or production authorization.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.workbench_state_backup import BackupError, _verify_private_tree
from services.common.private_files import FileTooLargeError, NoFollowFileError, hash_file_no_follow, list_directory_no_follow
from services.common.strict_json import decode_unique_json

SCHEMA = "aetherstack.private-tenant-restore-map/1"
MAX_MAPPING_BYTES = 1024 * 1024
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class RestoreMapError(ValueError):
    """The operator mapping or restored namespace set is incomplete or unsafe."""


def _read_mapping(path: Path) -> tuple[dict, str]:
    try:
        if path.resolve().is_relative_to(ROOT.resolve()):
            raise RestoreMapError("restore mapping must be stored outside the repository")
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid():
            raise RestoreMapError("restore mapping must be a regular file owned by this operator")
        if stat.S_IMODE(metadata.st_mode) & 0o077 or not stat.S_IMODE(metadata.st_mode) & 0o400:
            raise RestoreMapError("restore mapping must be readable by its owner only")
        digest, _, raw = hash_file_no_follow(path, max_bytes=MAX_MAPPING_BYTES, collect_bytes=True)
        if raw is None:
            raise RestoreMapError("restore mapping could not be read")
        payload = decode_unique_json(raw.decode("utf-8"))
    except RestoreMapError:
        raise
    except (FileTooLargeError, NoFollowFileError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise RestoreMapError("restore mapping is unreadable, unstable, oversized, or invalid JSON") from exc
    if not isinstance(payload, dict) or set(payload) != {"schema", "identity_source", "review", "tenants"}:
        raise RestoreMapError("restore mapping does not match the required top-level contract")
    if payload.get("schema") != SCHEMA:
        raise RestoreMapError("unsupported restore mapping schema")
    source = payload.get("identity_source")
    review = payload.get("review")
    tenants = payload.get("tenants")
    if not isinstance(source, dict) or set(source) != {"reference", "sha256"}:
        raise RestoreMapError("identity source reference and SHA-256 are required")
    if (not isinstance(source["reference"], str) or not source["reference"].strip()
            or not isinstance(source["sha256"], str) or not _SHA256.fullmatch(source["sha256"])
            or not isinstance(review, dict)
            or set(review) != {"role", "reviewer_reference", "reviewed_at"}
            or review.get("role") != "aetherstack:gate:identity"
            or not isinstance(review.get("reviewer_reference"), str)
            or not review["reviewer_reference"].strip()
            or not isinstance(review.get("reviewed_at"), str)
            or not isinstance(tenants, list) or not tenants):
        raise RestoreMapError("identity source, identity-owner review, and tenant mappings are required")
    try:
        reviewed_at = datetime.fromisoformat(review["reviewed_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise RestoreMapError("identity-owner review time must be ISO-8601") from exc
    if reviewed_at.tzinfo is None or reviewed_at.utcoffset() is None:
        raise RestoreMapError("identity-owner review time must include a timezone")

    mapped_namespaces = set()
    tenant_ids = set()
    for item in tenants:
        if not isinstance(item, dict) or set(item) != {"tenant_id"}:
            raise RestoreMapError("each tenant mapping must contain only its verified tenant_id")
        tenant_id = item["tenant_id"]
        if (not isinstance(tenant_id, str) or not tenant_id or len(tenant_id) > 200
                or any(character.isspace() for character in tenant_id) or tenant_id in tenant_ids):
            raise RestoreMapError("tenant IDs must be unique, non-empty, and valid")
        tenant_ids.add(tenant_id)
        mapped_namespaces.add(hashlib.sha256(tenant_id.encode("utf-8")).hexdigest())
    if len(mapped_namespaces) != len(tenant_ids):
        raise RestoreMapError("tenant IDs produced a duplicate namespace")
    return payload, digest


def verify_restore_mapping(private_root: Path, mapping_path: Path) -> dict:
    """Require an operator-reviewed map to cover exactly the restored tenant namespaces."""
    mapping, _mapping_digest = _read_mapping(Path(mapping_path))
    try:
        entries = list_directory_no_follow(Path(private_root), max_entries=100_000)
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise RestoreMapError("restored private-evidence root is missing or unsafe") from exc
    namespaces = set()
    for name, entry in entries:
        if not stat.S_ISDIR(entry.st_mode) or not _SHA256.fullmatch(name):
            raise RestoreMapError("restored private-evidence root contains an invalid tenant namespace")
        namespaces.add(name)
    mapped = {
        hashlib.sha256(item["tenant_id"].encode("utf-8")).hexdigest()
        for item in mapping["tenants"]
    }
    if namespaces != mapped:
        raise RestoreMapError("operator tenant map does not exactly cover restored namespaces")
    try:
        files = _verify_private_tree(Path(private_root))
    except BackupError as exc:
        raise RestoreMapError("restored private-evidence namespace contents failed integrity checks") from exc
    object_count = sum(".receipt." not in path.name and ".deleted." not in path.name for path in files)
    tombstone_count = sum(".deleted." in path.name for path in files)
    return {
        "schema": "aetherstack.private-tenant-restore-check/1",
        "status": "namespace_mapping_matches",
        "tenant_count": len(mapped),
        "private_evidence_object_count": object_count,
        "deletion_tombstone_count": tombstone_count,
        "mapping_sha256": _mapping_digest,
        "identity_source_sha256": mapping["identity_source"]["sha256"],
        "identity_mapping_independently_verified": False,
        "production_access_granted": False,
        "held_out_execution_authorized": False,
        "limits": [
            "The source export, identity-owner review, and tenant ownership are operator-supplied assertions.",
            "A matching hashed namespace set does not authorize service startup, data access, or held-out execution.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-evidence-root", required=True, type=Path)
    parser.add_argument("--mapping", required=True, type=Path, help="owner-only operator-reviewed mapping JSON")
    args = parser.parse_args(argv)
    try:
        result = verify_restore_mapping(args.private_evidence_root, args.mapping)
    except (RestoreMapError, OSError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
