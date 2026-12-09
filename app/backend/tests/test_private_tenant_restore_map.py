import hashlib
import json
from pathlib import Path

import pytest

from scripts import check_private_tenant_restore_map as restore_map_module
from scripts.check_private_tenant_restore_map import RestoreMapError, verify_restore_mapping


def _mapping(root: Path, tenant_ids: list[str]) -> Path:
    payload = {
        "schema": "aetherstack.private-tenant-restore-map/1",
        "identity_source": {
            "reference": "change-record:restore-42/identity-export",
            "sha256": "a" * 64,
        },
        "review": {
            "role": "aetherstack:gate:identity",
            "reviewer_reference": "identity-owner:review-17",
            "reviewed_at": "2026-12-06T12:00:00Z",
        },
        "tenants": [{"tenant_id": tenant_id} for tenant_id in tenant_ids],
    }
    path = root / "operator-map.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    path.chmod(0o600)
    return path


def _vault(root: Path, tenant_ids: list[str]) -> Path:
    vault = root / "private-evidence"
    vault.mkdir(mode=0o700)
    for tenant_id in tenant_ids:
        namespace = hashlib.sha256(tenant_id.encode()).hexdigest()
        (vault / namespace).mkdir(mode=0o700)
    return vault


def test_restore_map_matches_exact_tenant_namespace_set_without_disclosing_ids(tmp_path):
    tenant_ids = ["tenant-alpha", "tenant-beta"]
    vault = _vault(tmp_path, tenant_ids)
    mapping = _mapping(tmp_path, tenant_ids)

    result = verify_restore_mapping(vault, mapping)

    assert result["status"] == "namespace_mapping_matches"
    assert result["tenant_count"] == 2
    assert result["identity_source_sha256"] == "a" * 64
    assert result["identity_mapping_independently_verified"] is False
    assert result["production_access_granted"] is False
    assert result["held_out_execution_authorized"] is False
    assert all(tenant_id not in json.dumps(result) for tenant_id in tenant_ids)


def test_restore_map_rejects_missing_or_unmapped_tenant_namespace(tmp_path):
    vault = _vault(tmp_path, ["tenant-alpha", "tenant-unmapped"])
    mapping = _mapping(tmp_path, ["tenant-alpha"])

    with pytest.raises(RestoreMapError, match="does not exactly cover"):
        verify_restore_mapping(vault, mapping)


def test_restore_map_requires_private_mapping_file(tmp_path):
    vault = _vault(tmp_path, ["tenant-alpha"])
    mapping = _mapping(tmp_path, ["tenant-alpha"])
    mapping.chmod(0o644)

    with pytest.raises(RestoreMapError, match="owner only"):
        verify_restore_mapping(vault, mapping)


def test_restore_map_rejects_duplicate_tenant_ids_and_wrong_review_role(tmp_path):
    vault = _vault(tmp_path, ["tenant-alpha"])
    mapping = _mapping(tmp_path, ["tenant-alpha", "tenant-alpha"])
    with pytest.raises(RestoreMapError, match="unique"):
        verify_restore_mapping(vault, mapping)

    payload = json.loads(mapping.read_text(encoding="utf-8"))
    payload["tenants"] = [{"tenant_id": "tenant-alpha"}]
    payload["review"]["role"] = "aetherstack:admin"
    mapping.write_text(json.dumps(payload), encoding="utf-8")
    mapping.chmod(0o600)
    with pytest.raises(RestoreMapError, match="identity-owner review"):
        verify_restore_mapping(vault, mapping)


def test_restore_map_rejects_unsafe_or_malformed_vault_namespace(tmp_path):
    vault = _vault(tmp_path, ["tenant-alpha"])
    mapping = _mapping(tmp_path, ["tenant-alpha"])
    (vault / "unhashed-name").mkdir()

    with pytest.raises(RestoreMapError, match="invalid tenant namespace"):
        verify_restore_mapping(vault, mapping)


def test_restore_map_must_be_stored_outside_repository(tmp_path, monkeypatch):
    monkeypatch.setattr(restore_map_module, "ROOT", tmp_path)
    vault = _vault(tmp_path, ["tenant-alpha"])
    mapping = _mapping(tmp_path, ["tenant-alpha"])

    with pytest.raises(RestoreMapError, match="outside the repository"):
        verify_restore_mapping(vault, mapping)
