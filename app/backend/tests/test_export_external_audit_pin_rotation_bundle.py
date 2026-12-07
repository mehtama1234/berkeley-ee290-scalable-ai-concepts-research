import json

import pytest

from scripts.export_external_audit_pin_rotation_bundle import _resolve_bundle


def _mapping(path, value):
    path.write_text(json.dumps({"bundle://rotation": value}), encoding="utf-8")
    return path


def test_export_reference_resolution_rejects_traversal_and_unmapped_names(tmp_path):
    root = tmp_path / "controlled"
    root.mkdir(mode=0o700)
    (tmp_path / "outside").mkdir(mode=0o700)
    mapping = _mapping(tmp_path / "mapping.json", "../outside")
    with pytest.raises(ValueError, match="external_audit_pin_rotation_bundle_export_path_invalid"):
        _resolve_bundle(root, "bundle://rotation", mapping)

    mapping = _mapping(tmp_path / "mapping.json", "child")
    with pytest.raises(ValueError, match="external_audit_pin_rotation_bundle_export_reference_unmapped"):
        _resolve_bundle(root, "bundle://missing", mapping)


def test_export_reference_resolution_rejects_root_and_child_symlinks(tmp_path):
    real_root = tmp_path / "real-root"
    real_root.mkdir(mode=0o700)
    child = real_root / "child"
    child.mkdir(mode=0o700)
    root_link = tmp_path / "root-link"
    root_link.symlink_to(real_root, target_is_directory=True)
    mapping = _mapping(tmp_path / "mapping.json", "child")
    with pytest.raises(ValueError, match="external_audit_pin_rotation_bundle_export_root_invalid"):
        _resolve_bundle(root_link, "bundle://rotation", mapping)

    child_link = real_root / "linked-child"
    child_link.symlink_to(child, target_is_directory=True)
    mapping = _mapping(tmp_path / "mapping.json", "linked-child")
    with pytest.raises(ValueError, match="external_audit_pin_rotation_bundle_export_source_invalid"):
        _resolve_bundle(real_root, "bundle://rotation", mapping)
