from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.source_evidence_contract import build_receipt, verify_receipt


def _metadata(*, source_class="synthetic", rights_status="not_applicable_synthetic",
        authorized_uses=None, retrieval_method=None):
    synthetic = source_class == "synthetic"
    return {
        "evidence_id": "fixture-001",
        "source_reference": "synthetic://fixture/001" if synthetic else "https://public.example/source/1",
        "source_class": source_class,
        "retrieved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "retrieved_by": "local-test-operator",
        "retrieval_method": retrieval_method or ("synthetic_fixture" if synthetic else "manual_export"),
        "inspection_scope": "complete_source_read",
        "data_rights": {
            "status": rights_status,
            "authorized_uses": authorized_uses if authorized_uses is not None else ["synthetic_validation"],
            "basis_reference": None, "decision_owner": None, "decided_at": None, "authority_sha256": None,
        },
    }


def test_synthetic_source_contract_binds_bytes_but_keeps_rights_and_execution_closed():
    content = b"synthetic-only source bytes"
    receipt = build_receipt(metadata=_metadata(), content=content)
    report = verify_receipt(receipt=receipt, content=content, required_use="synthetic_validation")
    assert report["status"] == "content_digest_matched"
    assert report["use_declared_permitted"] is True
    assert report["data_rights_cryptographically_verified"] is False
    assert report["source_authenticity_verified"] is False
    assert report["private_workload_eligible"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["production_access_granted"] is False
    with pytest.raises(ValueError, match="source_evidence_content_digest_mismatch"):
        verify_receipt(receipt=receipt, content=content + b"changed", required_use="synthetic_validation")


def test_declared_private_permission_is_not_cryptographic_rights_verification():
    metadata = _metadata(source_class="private", rights_status="permitted",
        authorized_uses=["private_workload"])
    metadata["data_rights"].update({"basis_reference": "ticket://approval/42",
        "decision_owner": "synthetic-reviewer",
        "decided_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "authority_sha256": "a" * 64})
    receipt = build_receipt(metadata=metadata, content=b"synthetic private-workload fixture")
    report = verify_receipt(receipt=receipt, content=b"synthetic private-workload fixture",
        required_use="private_workload")
    assert report["use_declared_permitted"] is True
    assert report["data_rights_cryptographically_verified"] is False
    assert report["private_workload_eligible"] is False
    assert report["held_out_execution_authorized"] is False


def test_source_contract_rejects_missing_rights_basis_and_synthetic_scope_escalation():
    private = _metadata(source_class="private", rights_status="permitted",
        authorized_uses=["private_workload"])
    with pytest.raises(ValueError, match="permitted_source_rights_declaration_incomplete"):
        build_receipt(metadata=private, content=b"fixture")
    synthetic = _metadata(authorized_uses=["synthetic_validation", "held_out_workload"])
    with pytest.raises(ValueError, match="synthetic_source_rights_declaration_invalid"):
        build_receipt(metadata=synthetic, content=b"fixture")
    credential_url = _metadata()
    credential_url["source_reference"] = "https://user:secret@example.com/source"
    with pytest.raises(ValueError, match="source_evidence_reference_must_not_embed_credentials"):
        build_receipt(metadata=credential_url, content=b"fixture")


def test_source_evidence_cli_uses_local_bytes_and_reports_only_digest_consistency(tmp_path):
    repo = Path(__file__).resolve().parents[3]
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(json.dumps(_metadata()), encoding="utf-8")
    content_path = tmp_path / "fixture.txt"
    content_path.write_bytes(b"local synthetic evidence")
    receipt_path = tmp_path / "receipt.json"
    create = subprocess.run([sys.executable, str(repo / "scripts/source_evidence_contract.py"),
        "create", "--metadata", str(metadata_path), "--content", str(content_path),
        "--output", str(receipt_path)], cwd=repo, capture_output=True, text=True)
    assert create.returncode == 0, create.stdout + create.stderr
    verify = subprocess.run([sys.executable, str(repo / "scripts/source_evidence_contract.py"),
        "verify", "--receipt", str(receipt_path), "--content", str(content_path),
        "--required-use", "synthetic_validation"], cwd=repo, capture_output=True, text=True)
    assert verify.returncode == 0, verify.stdout + verify.stderr
    report = json.loads(verify.stdout)
    assert report["status"] == "content_digest_matched"
    assert report["source_authenticity_verified"] is False
    assert report["data_rights_cryptographically_verified"] is False
    assert report["held_out_execution_authorized"] is False
