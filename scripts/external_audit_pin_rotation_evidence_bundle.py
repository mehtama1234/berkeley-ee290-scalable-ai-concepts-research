#!/usr/bin/env python3
"""Build and verify a portable reviewer-policy transition evidence bundle."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/external-audit-pin-rotation-evidence-bundle-v1.schema.json"
ROLES = ("authorization", "authorization_signature", "proposed_review", "proposed_review_signature",
    "previous_reviewer_public_key", "previous_policy", "next_reviewer_public_key", "next_policy",
    "inventory", "inspection_manifest")


def _schema():
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_bundle(*, output_dir: Path, previous_registry_sha256: str,
                  artifacts: dict[str, Path], source_references: list[str] | None = None) -> dict:
    if set(artifacts) != set(ROLES):
        raise ValueError("external_audit_pin_rotation_bundle_artifacts_incomplete")
    if len(previous_registry_sha256) != 64 or any(c not in "0123456789abcdef" for c in previous_registry_sha256):
        raise ValueError("external_audit_pin_rotation_bundle_registry_digest_invalid")
    refs = source_references or []
    if not isinstance(refs, list) or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
        raise ValueError("external_audit_pin_rotation_bundle_source_references_invalid")
    output_dir = Path(output_dir)
    output_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
    os.chmod(output_dir, 0o700)
    items = []
    try:
        for role in ROLES:
            raw = read_file(Path(artifacts[role]), MAX_BYTES)
            filename = f"{role}.artifact"
            atomic_create_artifact(output_dir / filename, raw, mode=0o600)
            items.append({"role": role, "path": filename, "sha256": hashlib.sha256(raw).hexdigest(),
                "size_bytes": len(raw)})
        manifest = {"schema": "aetherstack.external-audit-pin-rotation-evidence-bundle/1",
            "bundle_id": output_dir.name, "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "previous_registry_sha256": previous_registry_sha256, "source_references": refs,
            "artifacts": items, "authorization_changed": False, "production_access_granted": False}
        manifest["bundle_sha256"] = canonical_digest(manifest)
        Draft202012Validator(_schema()).validate(manifest)
        atomic_create_artifact(output_dir / "bundle.json",
            (json.dumps(manifest, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
        return {"bundle_sha256": manifest["bundle_sha256"], "manifest_sha256": hashlib.sha256(
            (output_dir / "bundle.json").read_bytes()).hexdigest(), "artifact_count": len(items)}
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise


def verify_bundle(*, bundle_dir: Path, expected_bundle_sha256: str,
        expected_previous_registry_sha256: str, expected_authorization_sha256: str,
        expected_review_sha256: str) -> dict:
    bundle_dir = Path(bundle_dir)
    if bundle_dir.is_symlink() or not bundle_dir.is_dir() or bundle_dir.stat().st_mode & 0o077:
        raise ValueError("external_audit_pin_rotation_bundle_directory_permissions_invalid")
    manifest_path = bundle_dir / "bundle.json"
    raw = read_file(manifest_path, MAX_BYTES)
    manifest = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(_schema()).validate(manifest)
    actual = canonical_digest({key: value for key, value in manifest.items() if key != "bundle_sha256"})
    if actual != manifest["bundle_sha256"] or actual != expected_bundle_sha256:
        raise ValueError("external_audit_pin_rotation_bundle_digest_mismatch")
    if manifest["previous_registry_sha256"] != expected_previous_registry_sha256:
        raise ValueError("external_audit_pin_rotation_bundle_registry_scope_mismatch")
    by_role = {entry["role"]: entry for entry in manifest["artifacts"]}
    if len(by_role) != len(manifest["artifacts"]) or set(by_role) != set(ROLES):
        raise ValueError("external_audit_pin_rotation_bundle_roles_invalid")
    for role, item in by_role.items():
        path = bundle_dir / item["path"]
        if path.parent != bundle_dir or path.is_symlink():
            raise ValueError("external_audit_pin_rotation_bundle_path_invalid")
        content = read_file(path, MAX_BYTES)
        if len(content) != item["size_bytes"] or hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise ValueError("external_audit_pin_rotation_bundle_artifact_digest_mismatch")
    authorization = decode_unique_json(read_file(bundle_dir / by_role["authorization"]["path"], MAX_BYTES).decode())
    review = decode_unique_json(read_file(bundle_dir / by_role["proposed_review"]["path"], MAX_BYTES).decode())
    if not isinstance(authorization, dict) or not isinstance(review, dict):
        raise ValueError("external_audit_pin_rotation_bundle_receipts_invalid")
    if authorization.get("authorization_sha256") != expected_authorization_sha256:
        raise ValueError("external_audit_pin_rotation_bundle_authorization_mismatch")
    if review.get("review_sha256") != expected_review_sha256:
        raise ValueError("external_audit_pin_rotation_bundle_review_mismatch")
    if (authorization.get("next_review_sha256") != expected_review_sha256
            or authorization.get("previous_policy_sha256") == authorization.get("next_policy_sha256")
            and authorization.get("previous_reviewer_key_id") == authorization.get("next_reviewer_key_id")):
        raise ValueError("external_audit_pin_rotation_bundle_transition_invalid")
    return {"status": "verified_rotation_evidence_bundle", "bundle_sha256": actual,
        "previous_registry_sha256": manifest["previous_registry_sha256"],
        "authorization_sha256": expected_authorization_sha256,
        "proposed_review_sha256": expected_review_sha256,
        "artifact_count": len(by_role), "source_references": manifest["source_references"],
        "artifact_sha256_by_role": {role: entry["sha256"] for role, entry in by_role.items()},
        "authorization_changed": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--output-dir", type=Path, required=True)
    create.add_argument("--previous-registry-sha256", required=True)
    create.add_argument("--source-reference", action="append", default=[])
    for role in ROLES:
        create.add_argument("--" + role.replace("_", "-"), type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--bundle-dir", type=Path, required=True)
    verify.add_argument("--bundle-sha256", required=True)
    verify.add_argument("--previous-registry-sha256", required=True)
    verify.add_argument("--authorization-sha256", required=True)
    verify.add_argument("--review-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            created = create_bundle(output_dir=args.output_dir,
                previous_registry_sha256=args.previous_registry_sha256,
                artifacts={role: getattr(args, role) for role in ROLES},
                source_references=args.source_reference)
            print(json.dumps({"created": True, **created}, sort_keys=True))
        else:
            verified = verify_bundle(bundle_dir=args.bundle_dir,
                expected_bundle_sha256=args.bundle_sha256,
                expected_previous_registry_sha256=args.previous_registry_sha256,
                expected_authorization_sha256=args.authorization_sha256,
                expected_review_sha256=args.review_sha256)
            print(json.dumps(verified, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
