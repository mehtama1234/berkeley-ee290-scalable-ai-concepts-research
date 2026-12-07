#!/usr/bin/env python3
"""Read-only export of a registered reviewer-transition bundle from a controlled local root."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_external_audit_pin_rotation_bundle import verify_registered_bundle
from services.common.strict_json import decode_unique_json


def _resolve_bundle(root: Path, reference: str, mapping_path: Path) -> Path:
    mapping = decode_unique_json(read_file(mapping_path, MAX_BYTES).decode("utf-8"))
    if not isinstance(mapping, dict) or any(not isinstance(key, str) or not isinstance(value, str)
            for key, value in mapping.items()):
        raise ValueError("external_audit_pin_rotation_bundle_export_mapping_invalid")
    relative = mapping.get(reference)
    if not isinstance(relative, str) or not relative:
        raise ValueError("external_audit_pin_rotation_bundle_export_reference_unmapped")
    rel_path = Path(relative)
    if rel_path.is_absolute() or len(rel_path.parts) != 1 or rel_path.parts[0] in {".", ".."}:
        raise ValueError("external_audit_pin_rotation_bundle_export_path_invalid")
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("external_audit_pin_rotation_bundle_export_root_invalid")
    if stat.S_IMODE(root.stat().st_mode) & 0o022:
        raise ValueError("external_audit_pin_rotation_bundle_export_root_permissions_invalid")
    candidate = root / rel_path
    if candidate.is_symlink() or not candidate.is_dir():
        raise ValueError("external_audit_pin_rotation_bundle_export_source_invalid")
    return candidate


def export_registered_bundle(*, registry_path: Path, registry_sha256: str,
        bundle_reference: str, bundle_sha256: str, bundle_root: Path,
        reference_mapping_path: Path, output_dir: Path) -> dict:
    source = _resolve_bundle(bundle_root, bundle_reference, reference_mapping_path)
    before = verify_registered_bundle(registry_path=registry_path,
        expected_registry_sha256=registry_sha256, bundle_dir=source,
        expected_bundle_sha256=bundle_sha256, bundle_reference=bundle_reference)
    manifest_raw = read_file(source / "bundle.json", MAX_BYTES)
    manifest = decode_unique_json(manifest_raw.decode("utf-8"))
    filenames = ["bundle.json", *(entry["path"] for entry in manifest["artifacts"])]
    output_dir = Path(output_dir)
    output_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
    os.chmod(output_dir, 0o700)
    try:
        for filename in filenames:
            source_path = source / filename
            if source_path.parent != source or source_path.is_symlink():
                raise ValueError("external_audit_pin_rotation_bundle_export_file_invalid")
            atomic_create_artifact(output_dir / filename,
                read_file(source_path, MAX_BYTES), mode=0o600)
        after = verify_registered_bundle(registry_path=registry_path,
            expected_registry_sha256=registry_sha256, bundle_dir=source,
            expected_bundle_sha256=bundle_sha256, bundle_reference=bundle_reference)
        exported = verify_registered_bundle(registry_path=registry_path,
            expected_registry_sha256=registry_sha256, bundle_dir=output_dir,
            expected_bundle_sha256=bundle_sha256, bundle_reference=bundle_reference)
        if before["bundle_sha256"] != after["bundle_sha256"]:
            raise ValueError("external_audit_pin_rotation_bundle_export_source_changed")
        return {"exported": True, "bundle_sha256": exported["bundle_sha256"],
            "registry_sha256": registry_sha256, "bundle_reference": bundle_reference,
            "exported_artifact_count": len(filenames) - 1,
            "historical_entry": exported["historical_entry"],
            "source_modified": False, "production_access_granted": False}
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--registry-sha256", required=True)
    parser.add_argument("--bundle-reference", required=True)
    parser.add_argument("--bundle-sha256", required=True)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--reference-mapping", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = export_registered_bundle(registry_path=args.registry,
            registry_sha256=args.registry_sha256, bundle_reference=args.bundle_reference,
            bundle_sha256=args.bundle_sha256, bundle_root=args.bundle_root,
            reference_mapping_path=args.reference_mapping, output_dir=args.output_dir)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"exported": False, "error": str(exc),
            "source_modified": False, "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
