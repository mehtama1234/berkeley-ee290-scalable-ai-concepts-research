import json
from pathlib import Path

import pytest

from scripts.external_audit_evidence_inventory import (
    REQUIRED_ROLES,
    build_inventory,
    verify_inventory,
)
from scripts.safe_artifact import atomic_create_artifact
TEMPLATE_PATH = Path(__file__).resolve().parents[3] / "vision/templates/external-audit-evidence-index-v1.json"

def _write_index(root, value):
    path = root / "evidence-index.json"
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    return path


def test_blank_evidence_index_preserves_unknowns_and_keeps_claims_false(tmp_path):
    value = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
    index = _write_index(tmp_path, value)
    inventory = build_inventory(tmp_path, index)
    inventory_path = tmp_path / "inventory.json"
    atomic_create_artifact(inventory_path, (json.dumps(inventory, sort_keys=True) + "\n").encode())
    report = verify_inventory(tmp_path, inventory_path)
    assert set(report["unknown_roles"]) == REQUIRED_ROLES
    assert report["required_artifacts_present"] is False
    assert report["external_retention_verified"] is False
    assert report["production_access_granted"] is False


def test_complete_inventory_hashes_exact_files_and_detects_tampering(tmp_path):
    artifacts = {}
    for role in sorted(REQUIRED_ROLES):
        filename = f"{role}.evidence"
        (tmp_path / filename).write_bytes(f"synthetic evidence for {role}\n".encode())
        artifacts[role] = filename
    index = _write_index(tmp_path, {
        "schema": "aetherstack.external-audit-evidence-index/1",
        "package_id": "synthetic-complete-package",
        "artifacts": artifacts,
        "unknowns": [],
    })
    inventory = build_inventory(tmp_path, index)
    inventory_path = tmp_path / "inventory.json"
    atomic_create_artifact(inventory_path, (json.dumps(inventory, sort_keys=True) + "\n").encode())
    report = verify_inventory(tmp_path, inventory_path)
    assert report["required_artifacts_present"] is True
    assert report["verified_artifact_count"] == len(REQUIRED_ROLES)
    assert report["external_retention_verified"] is False
    (tmp_path / artifacts["provider_receipt"]).write_text("substituted\n", encoding="utf-8")
    with pytest.raises(ValueError, match="digest_mismatch:provider_receipt"):
        verify_inventory(tmp_path, inventory_path)


def test_index_must_account_for_each_required_role_exactly_once(tmp_path):
    value = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
    value["unknowns"].pop()
    index = _write_index(tmp_path, value)
    with pytest.raises(ValueError, match="roles_must_be_explicit"):
        build_inventory(tmp_path, index)


def test_inventory_detects_changed_source_index(tmp_path):
    value = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
    index = _write_index(tmp_path, value)
    inventory = build_inventory(tmp_path, index)
    inventory_path = tmp_path / "inventory.json"
    atomic_create_artifact(inventory_path, (json.dumps(inventory, sort_keys=True) + "\n").encode())
    value["package_id"] = "changed-after-build"
    _write_index(tmp_path, value)
    with pytest.raises(ValueError, match="index_digest_mismatch"):
        verify_inventory(tmp_path, inventory_path)
