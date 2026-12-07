#!/usr/bin/env python3
"""Verify an already mounted read-only lifecycle bundle from the runtime namespace."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES
from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile
from scripts.signer_rotation_lifecycle_artifact import MAX_SNAPSHOT_BYTES, verify_snapshot
from scripts.review_feedback_anchor_transition_chain import load_entry, review_chain
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

REQUIRED_ROLES = {"Governance Reviewer", "Key Custodian", "Platform Security Owner"}
FALSE_GATES = ("policy_activation_observed", "production_access_granted", "authorization_changed", "production_readiness")


def _read(path: Path, limit: int) -> bytes:
    _, _, data = hash_file_no_follow(path, max_bytes=limit, collect_bytes=True)
    if data is None:
        raise ValueError("bundle_file_read_failed")
    return data


def _safe_file(root: Path, reference: object) -> Path:
    if not isinstance(reference, str) or not reference or "\\" in reference:
        raise ValueError("invalid_bundle_reference")
    relative = PurePosixPath(reference)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        raise ValueError("invalid_bundle_reference")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("bundle_symlink_rejected")
    if not current.is_file():
        raise ValueError("bundle_file_missing")
    return current


def _mountpoint_decode(value: str) -> str:
    # mountinfo escapes space, tab, newline, and backslash as octal sequences.
    return value.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def _read_only_mount(path: Path, mountinfo_path: Path, statvfs_fn=os.statvfs) -> dict:
    target = path.resolve(strict=True)
    matches = []
    for line in mountinfo_path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        separator = fields.index("-")
        mountpoint = Path(_mountpoint_decode(fields[4])).resolve(strict=False)
        if target == mountpoint or target.is_relative_to(mountpoint):
            matches.append((len(str(mountpoint)), mountpoint, fields, separator))
    if not matches:
        raise ValueError("covering_mount_not_found")
    _, mountpoint, fields, separator = max(matches, key=lambda item: item[0])
    mount_options = set(fields[5].split(","))
    if "ro" not in mount_options:
        raise ValueError("governance_mount_is_writable")
    flags = statvfs_fn(path).f_flag
    if not flags & getattr(os, "ST_RDONLY", 1):
        raise ValueError("runtime_filesystem_reports_writable")
    return {"mountpoint": str(mountpoint), "filesystem_type": fields[separator + 1],
            "mount_options": sorted(mount_options), "runtime_read_only": True}


def _validate_checklist(raw: bytes) -> dict:
    checklist = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(checklist, dict) or checklist.get("schema") != "aetherstack.signer-rotation-workbench-operator-checklist/1":
        raise ValueError("operator_checklist_schema_invalid")
    if checklist.get("bundle_integrity_verified") is not True or any(checklist.get(name) is not False for name in FALSE_GATES):
        raise ValueError("operator_checklist_gate_values_invalid")
    reviews = checklist.get("responsible_reviews")
    if not isinstance(reviews, list):
        raise ValueError("operator_checklist_roles_invalid")
    transition_count = checklist.get("feedback_anchor_transition_count", 0)
    transition_verified = checklist.get("feedback_anchor_transition_review_verified", False)
    if (not isinstance(transition_count, int) or transition_count < 0
            or not isinstance(transition_verified, bool)
            or transition_verified != (transition_count > 0)):
        raise ValueError("operator_checklist_feedback_transition_status_invalid")
    by_role = {}
    for item in reviews:
        if not isinstance(item, dict) or set(item) != {"role", "identity_mapping", "evidence_needed", "status"}:
            raise ValueError("operator_checklist_role_entry_invalid")
        if item["role"] in by_role or not all(isinstance(item[key], str) and item[key] for key in ("identity_mapping", "evidence_needed")):
            raise ValueError("operator_checklist_role_entry_invalid")
        if item["status"] != "operator_confirmation_required":
            raise ValueError("operator_confirmation_cannot_be_inferred")
        by_role[item["role"]] = item
    expected_roles = REQUIRED_ROLES | ({"Feedback Anchor Transition Reviewer"} if transition_count else set())
    if set(by_role) != expected_roles:
        raise ValueError("operator_checklist_required_roles_missing_or_unexpected")
    return checklist


def verify_mounted_bundle(root: Path, tenant_id: str, *, mountinfo_path: Path = Path("/proc/self/mountinfo"),
                          statvfs_fn=os.statvfs) -> dict:
    """Verify integrity and read-only mount state without making any filesystem changes."""
    if not tenant_id or tenant_id != tenant_id.strip() or "\x00" in tenant_id:
        raise ValueError("tenant_id_must_be_exact_nonempty_identity")
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("governance_root_must_be_real_directory")
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise ValueError("governance_root_permissions_too_open")
    expected = hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
    tenant_root = root / expected
    if tenant_root.is_symlink() or not tenant_root.is_dir():
        raise ValueError("tenant_bundle_directory_missing_or_symlinked")
    if stat.S_IMODE(tenant_root.stat().st_mode) & 0o077:
        raise ValueError("tenant_bundle_permissions_too_open")

    # Verify both mountinfo's per-mount ro bit and the kernel-reported filesystem
    # flag. The CLI runs this inside the target service/container namespace.
    mount = _read_only_mount(tenant_root, mountinfo_path, statvfs_fn)

    index_path = _safe_file(tenant_root, "view-index.json")
    checklist_path = _safe_file(tenant_root, "operator-checklist.json")
    index_bytes = _read(index_path, 64 * 1024)
    checklist_bytes = _read(checklist_path, 64 * 1024)
    bundle = decode_unique_json(index_bytes.decode("utf-8"))
    required_index = {"schema", "snapshot", "governance_index", "acknowledgements"}
    allowed_index = required_index | {"feedback_anchor_transitions"}
    if (not isinstance(bundle, dict) or not required_index <= set(bundle) or not set(bundle) <= allowed_index
            or bundle["schema"] != "aetherstack.signer-rotation-workbench-bundle/1"
            or not isinstance(bundle["acknowledgements"], list)
            or not isinstance(bundle.get("feedback_anchor_transitions", []), list)):
        raise ValueError("workbench_bundle_index_invalid")
    checklist = _validate_checklist(checklist_bytes)

    snapshot_path = _safe_file(tenant_root, bundle["snapshot"])
    governance_index_path = _safe_file(tenant_root, bundle["governance_index"])
    proofs = []
    references = ["view-index.json", "operator-checklist.json", bundle["snapshot"], bundle["governance_index"]]
    for item in bundle["acknowledgements"]:
        if not isinstance(item, dict) or set(item) != {"receipt", "signature", "public_key", "trust_manifest", "trust_manifest_sha256", "bound_snapshot"}:
            raise ValueError("workbench_acknowledgement_reference_invalid")
        if not isinstance(item["trust_manifest_sha256"], str) or len(item["trust_manifest_sha256"]) != 64 or any(ch not in "0123456789abcdef" for ch in item["trust_manifest_sha256"]):
            raise ValueError("workbench_trust_manifest_pin_invalid")
        paths = {key: _safe_file(tenant_root, item[key]) for key in ("receipt", "signature", "public_key", "trust_manifest", "bound_snapshot")}
        proofs.append((paths["receipt"], paths["signature"], paths["public_key"], paths["trust_manifest"],
                       item["trust_manifest_sha256"], paths["bound_snapshot"]))
        references.extend(item[key] for key in ("receipt", "signature", "public_key", "trust_manifest", "bound_snapshot"))
    transition_entries = []
    for item in bundle.get("feedback_anchor_transitions", []):
        expected_transition_fields = {
            "receipt", "previous_anchor", "previous_public_key", "previous_public_key_sha256",
            "successor_public_key", "successor_public_key_sha256", "reviewer_public_key",
            "reviewer_public_key_sha256", "expected_transition_sha256",
        }
        if not isinstance(item, dict) or set(item) != expected_transition_fields:
            raise ValueError("feedback_anchor_transition_reference_invalid")
        pins = (item["previous_public_key_sha256"], item["successor_public_key_sha256"],
                item["reviewer_public_key_sha256"], item["expected_transition_sha256"])
        if any(not isinstance(pin, str) or len(pin) != 64 or any(ch not in "0123456789abcdef" for ch in pin)
               for pin in pins):
            raise ValueError("feedback_anchor_transition_pin_invalid")
        paths = {key: _safe_file(tenant_root, item[key]) for key in
                 ("receipt", "previous_anchor", "previous_public_key", "successor_public_key", "reviewer_public_key")}
        transition_entries.append(load_entry([
            paths["receipt"], paths["previous_anchor"], paths["previous_public_key"], pins[0],
            paths["successor_public_key"], pins[1], paths["reviewer_public_key"], pins[2], pins[3],
        ]))
        references.extend(item[key] for key in
                          ("receipt", "previous_anchor", "previous_public_key", "successor_public_key", "reviewer_public_key"))
    feedback_transition_review = review_chain(transition_entries) if transition_entries else None
    verified_transition_count = (feedback_transition_review or {}).get("transition_count", 0)
    if (checklist.get("feedback_anchor_transition_count", 0) != verified_transition_count
            or checklist.get("feedback_anchor_transition_review_verified", False) != (verified_transition_count > 0)):
        raise ValueError("operator_checklist_feedback_transition_status_mismatch")
    expected_files = set(references)
    expected_directories = {str(parent) for reference in expected_files for parent in PurePosixPath(reference).parents if str(parent) != "."}
    for entry in tenant_root.rglob("*"):
        if entry.is_symlink():
            raise ValueError("bundle_symlink_rejected")
        relative = entry.relative_to(tenant_root).as_posix()
        if entry.is_dir():
            if relative not in expected_directories:
                raise ValueError("unexpected_bundle_directory")
            if stat.S_IMODE(entry.stat().st_mode) & 0o077:
                raise ValueError("bundle_directory_permissions_too_open")
        elif relative not in expected_files:
            raise ValueError("unexpected_unreferenced_bundle_file")
    snapshot = verify_snapshot(snapshot_path)
    reconciliation = reconcile(snapshot_path, governance_index_path, proofs)
    if reconciliation["indexed_acknowledgement_count"] != len(proofs) or reconciliation["unverified_indexed_acknowledgements"]:
        raise ValueError("indexed_acknowledgements_not_fully_verified")

    files = []
    for reference in sorted(set(references)):
        path = _safe_file(tenant_root, reference)
        limit = MAX_SNAPSHOT_BYTES if reference.startswith("snapshots/") else MAX_REGISTRY_BYTES
        digest, size, _ = hash_file_no_follow(path, max_bytes=limit)
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            raise ValueError("bundle_file_permissions_too_open")
        files.append({"path": reference, "sha256": digest, "bytes": size, "mode": oct(mode)})

    return {"verified": True, "tenant_namespace": expected,
            "snapshot_sha256": snapshot["snapshot_sha256"],
            "governance_index_sha256": reconciliation["governance_index_sha256"],
            "indexed_acknowledgement_count": reconciliation["indexed_acknowledgement_count"],
            "current_snapshot_acknowledged": reconciliation["current_snapshot_acknowledged"],
            "feedback_anchor_transition_review": feedback_transition_review,
            "files": files, "mount": mount,
            "checklist_requires_operator_confirmation": True,
            "policy_activation_observed": False, "production_access_granted": False,
            "authorization_changed": False, "production_readiness": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Configured governance root as visible in the target runtime namespace")
    parser.add_argument("--tenant-id", required=True, help="Exact tenant ID from authenticated runtime configuration")
    args = parser.parse_args()
    try:
        result = verify_mounted_bundle(args.root, args.tenant_id)
    except Exception as exc:
        print(json.dumps({"verified": False, "error": str(exc),
                          "policy_activation_observed": False,
                          "production_access_granted": False,
                          "authorization_changed": False,
                          "production_readiness": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
