"""Build and verify strict external audit evidence inventories."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, canonical_digest
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

SCHEMA = "aetherstack.external-audit-evidence-index/1"
REQUIRED_ROLES = frozenset({
    "provider_intake", "controller_checkpoint", "retrieved_checkpoint",
    "provider_receipt", "provider_observation", "checkpoint_public_key",
    "provider_public_key", "retention_attestation", "attestor_public_key",
    "custody_receipt", "custody_signature", "custody_signer_public_key",
    "custody_trust_manifest",
})


def _relative_path(value: str) -> None:
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or ".." in path.parts or "." in path.parts
            or "\\" in value or value.startswith("/")):
        raise ValueError("external_audit_evidence_path_invalid")


def _hash(root: Path, rel: str) -> tuple[str, int]:
    digest, size, _ = _read(root, rel)
    return digest, size


def _read(root: Path, rel: str) -> tuple[str, int, bytes]:
    _relative_path(rel)
    digest, size, raw = hash_file_no_follow(root.joinpath(*PurePosixPath(rel).parts),
        max_bytes=MAX_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("external_audit_evidence_read_failed")
    return digest, size, raw


def build_inventory(package_root: Path, index_path: Path) -> dict:
    root = package_root.resolve(strict=True)
    index = index_path.absolute()
    try:
        index_rel = index.relative_to(root).as_posix()
    except ValueError:
        raise ValueError("external_audit_evidence_index_outside_package") from None
    index_digest, _, index_raw = _read(root, index_rel)
    source = decode_unique_json(index_raw.decode("utf-8"))
    if not isinstance(source, dict) or set(source) != {"schema", "package_id", "artifacts", "unknowns"}:
        raise ValueError("external_audit_evidence_index_shape_invalid")
    if source["schema"] != SCHEMA or not isinstance(source["package_id"], str) or not source["package_id"].strip():
        raise ValueError("external_audit_evidence_index_identity_invalid")
    artifacts = source["artifacts"]
    unknowns = source["unknowns"]
    if not isinstance(artifacts, dict) or not isinstance(unknowns, list):
        raise ValueError("external_audit_evidence_index_roles_invalid")
    roles = set(artifacts)
    if any(not isinstance(role, str) or role not in REQUIRED_ROLES for role in roles):
        raise ValueError("external_audit_evidence_role_unknown")
    unknown_by_role = {}
    for item in unknowns:
        if (not isinstance(item, dict)
                or set(item) != {"role", "accountable_owner", "reason", "follow_up_reference"}
                or any(not isinstance(item[field], str) or not item[field].strip()
                    for field in ("role", "accountable_owner", "reason", "follow_up_reference"))
                or item["role"] not in REQUIRED_ROLES or item["role"] in unknown_by_role):
            raise ValueError("external_audit_evidence_unknown_entry_invalid")
        unknown_by_role[item["role"]] = item
    if roles & set(unknown_by_role):
        raise ValueError("external_audit_evidence_role_cannot_be_present_and_unknown")
    if roles | set(unknown_by_role) != REQUIRED_ROLES:
        raise ValueError("external_audit_evidence_roles_must_be_explicit")
    entries = []
    seen_paths = {index_rel}
    for role, rel in sorted(artifacts.items()):
        if not isinstance(rel, str):
            raise ValueError("external_audit_evidence_path_invalid")
        _relative_path(rel)
        if rel in seen_paths:
            raise ValueError("external_audit_evidence_paths_must_be_unique")
        seen_paths.add(rel)
        digest, size = _hash(root, rel)
        entries.append({"role": role, "path": rel, "sha256": digest, "size_bytes": size})
    result = {
        "schema": "aetherstack.external-audit-evidence-inventory/1",
        "package_id": source["package_id"],
        "source_index_path": index_rel,
        "source_index_sha256": index_digest,
        "artifacts": entries,
        "unknowns": [unknown_by_role[role] for role in sorted(unknown_by_role)],
        "required_artifacts_present": not unknown_by_role,
        "external_retention_verified": False,
        "provider_identity_independently_verified": False,
        "production_access_granted": False,
        "deployment_triggered": False,
    }
    result["inventory_sha256"] = canonical_digest(result)
    return result


def verify_inventory(package_root: Path, inventory_path: Path) -> dict:
    root = package_root.resolve(strict=True)
    _, _, inventory_raw = hash_file_no_follow(inventory_path, max_bytes=MAX_BYTES, collect_bytes=True)
    if inventory_raw is None:
        raise ValueError("external_audit_evidence_inventory_read_failed")
    inventory = decode_unique_json(inventory_raw.decode("utf-8"))
    if not isinstance(inventory, dict) or inventory.get("schema") != "aetherstack.external-audit-evidence-inventory/1":
        raise ValueError("external_audit_evidence_inventory_invalid")
    expected_fields = {"schema", "package_id", "source_index_path", "source_index_sha256", "artifacts", "unknowns",
        "required_artifacts_present", "external_retention_verified", "provider_identity_independently_verified",
        "production_access_granted", "deployment_triggered", "inventory_sha256"}
    if set(inventory) != expected_fields:
        raise ValueError("external_audit_evidence_inventory_shape_invalid")
    if canonical_digest({key: value for key, value in inventory.items() if key != "inventory_sha256"}) != inventory.get("inventory_sha256"):
        raise ValueError("external_audit_evidence_inventory_digest_mismatch")
    if (not isinstance(inventory["package_id"], str) or not inventory["package_id"].strip()
            or not isinstance(inventory["source_index_path"], str)
            or not isinstance(inventory["source_index_sha256"], str)
            or len(inventory["source_index_sha256"]) != 64
            or any(ch not in "0123456789abcdef" for ch in inventory["source_index_sha256"])):
        raise ValueError("external_audit_evidence_inventory_identity_invalid")
    index_digest, _ = _hash(root, inventory["source_index_path"])
    if index_digest != inventory["source_index_sha256"]:
        raise ValueError("external_audit_evidence_index_digest_mismatch")
    if any(inventory[field] is not False for field in ("external_retention_verified",
            "provider_identity_independently_verified", "production_access_granted", "deployment_triggered")):
        raise ValueError("external_audit_evidence_inventory_authorization_flags_invalid")
    entries = inventory.get("artifacts")
    unknowns = inventory.get("unknowns")
    if not isinstance(entries, list) or not isinstance(unknowns, list):
        raise ValueError("external_audit_evidence_inventory_roles_invalid")
    seen_roles, seen_paths = set(), {inventory["source_index_path"]}
    for entry in entries:
        if (not isinstance(entry, dict) or set(entry) != {"role", "path", "sha256", "size_bytes"}
                or not isinstance(entry["role"], str) or entry["role"] not in REQUIRED_ROLES
                or entry["role"] in seen_roles or not isinstance(entry["path"], str)
                or not isinstance(entry["sha256"], str) or len(entry["sha256"]) != 64
                or any(ch not in "0123456789abcdef" for ch in entry["sha256"])
                or type(entry["size_bytes"]) is not int or entry["size_bytes"] < 0):
            raise ValueError("external_audit_evidence_inventory_entry_invalid")
        if entry["path"] in seen_paths:
            raise ValueError("external_audit_evidence_paths_must_be_unique")
        seen_roles.add(entry["role"])
        seen_paths.add(entry["path"])
        observed_digest, observed_size = _hash(root, entry["path"])
        if observed_digest != entry["sha256"] or observed_size != entry["size_bytes"]:
            raise ValueError(f"external_audit_evidence_digest_mismatch:{entry['role']}")
    unknown_roles = set()
    for item in unknowns:
        if (not isinstance(item, dict)
                or set(item) != {"role", "accountable_owner", "reason", "follow_up_reference"}
                or not isinstance(item.get("role"), str) or item["role"] not in REQUIRED_ROLES or item["role"] in unknown_roles
                or any(not isinstance(item.get(field), str) or not item[field].strip()
                    for field in ("accountable_owner", "reason", "follow_up_reference"))):
            raise ValueError("external_audit_evidence_unknown_entry_invalid")
        unknown_roles.add(item["role"])
    if seen_roles & unknown_roles or seen_roles | unknown_roles != REQUIRED_ROLES:
        raise ValueError("external_audit_evidence_roles_must_be_explicit")
    complete = not unknown_roles
    if inventory.get("required_artifacts_present") is not complete:
        raise ValueError("external_audit_evidence_completeness_mismatch")
    return {
        "inventory_integrity_verified": True,
        "package_id": inventory.get("package_id"),
        "inventory_sha256": inventory["inventory_sha256"],
        "verified_artifact_count": len(entries),
        "unknown_roles": sorted(unknown_roles),
        "required_artifacts_present": complete,
        "external_retention_verified": False,
        "provider_identity_independently_verified": False,
        "production_access_granted": False,
        "deployment_triggered": False,
    }


def main() -> int:
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("--package-root", required=True, type=Path)
    build.add_argument("--index", required=True, type=Path)
    build.add_argument("--output", required=True, type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("--package-root", required=True, type=Path)
    verify.add_argument("--inventory", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build":
            from scripts.safe_artifact import atomic_create_artifact
            inventory = build_inventory(args.package_root, args.index)
            atomic_create_artifact(args.output,
                (json.dumps(inventory, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"created": True, "inventory_sha256": inventory["inventory_sha256"],
                "required_artifacts_present": inventory["required_artifacts_present"],
                "external_retention_verified": False, "production_access_granted": False}
        else:
            report = verify_inventory(args.package_root, args.inventory)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc),
            "external_retention_verified": False, "production_access_granted": False,
            "deployment_triggered": False}, sort_keys=True))
        return 2
    print(json.dumps({"ok": True, **report}, sort_keys=True))
    return 0 if report.get("required_artifacts_present", True) else 3


if __name__ == "__main__":
    raise SystemExit(main())
