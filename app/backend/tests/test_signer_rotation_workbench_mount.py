import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.backend.tests.test_signer_rotation_ack_reconciliation import _fixture
from scripts.publish_signer_rotation_workbench_bundle import publish_bundle
from scripts.verify_signer_rotation_workbench_mount import verify_mounted_bundle


def _published_bundle(tmp_path):
    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    root = tmp_path / "mounted"
    publish_bundle("tenant-a", current, index, [old_proof, current_proof], root)
    return root


def _readonly_mountinfo(path: Path, target: Path):
    mountinfo = path / "mountinfo"
    mountinfo.write_text(f"36 25 0:32 / {target} ro,nosuid - tmpfs tmpfs ro\n")
    return mountinfo


def test_runtime_verifier_checks_readonly_mount_bundle_and_emits_digests(tmp_path):
    root = _published_bundle(tmp_path)
    mountinfo = _readonly_mountinfo(tmp_path, root)
    report = verify_mounted_bundle(root, "tenant-a", mountinfo_path=mountinfo,
                                   statvfs_fn=lambda _path: SimpleNamespace(f_flag=os.ST_RDONLY))
    assert report["verified"] is True
    assert report["tenant_namespace"] == hashlib.sha256(b"tenant-a").hexdigest()
    assert len(report["snapshot_sha256"]) == len(report["governance_index_sha256"]) == 64
    assert report["indexed_acknowledgement_count"] == 2
    assert report["checklist_requires_operator_confirmation"] is True
    assert report["production_readiness"] is False
    assert any(item["path"] == "view-index.json" for item in report["files"])


def test_runtime_verifier_rejects_writable_mount_even_with_valid_bundle(tmp_path):
    root = _published_bundle(tmp_path)
    mountinfo = _readonly_mountinfo(tmp_path, root)
    with pytest.raises(ValueError, match="runtime_filesystem_reports_writable"):
        verify_mounted_bundle(root, "tenant-a", mountinfo_path=mountinfo,
                              statvfs_fn=lambda _path: SimpleNamespace(f_flag=0))


def test_runtime_verifier_rejects_unreferenced_files_and_modified_checklist(tmp_path):
    root = _published_bundle(tmp_path)
    tenant_root = root / hashlib.sha256(b"tenant-a").hexdigest()
    (tenant_root / "unexpected-secret.pem").write_text("not part of the bundle")
    mountinfo = _readonly_mountinfo(tmp_path, root)
    with pytest.raises(ValueError, match="unreferenced_bundle_file"):
        verify_mounted_bundle(root, "tenant-a", mountinfo_path=mountinfo,
                              statvfs_fn=lambda _path: SimpleNamespace(f_flag=os.ST_RDONLY))
    (tenant_root / "unexpected-secret.pem").unlink()
    checklist_path = tenant_root / "operator-checklist.json"
    checklist = checklist_path.read_text().replace('"production_access_granted": false', '"production_access_granted": true')
    checklist_path.write_text(checklist)
    with pytest.raises(ValueError, match="operator_checklist_gate_values_invalid"):
        verify_mounted_bundle(root, "tenant-a", mountinfo_path=mountinfo,
                              statvfs_fn=lambda _path: SimpleNamespace(f_flag=os.ST_RDONLY))
