import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.source_evidence_contract import build_receipt, verify_receipt
from scripts.source_evidence_rights_decision import (
    create_decision, sign_decision, verify_decision)


def _signed_authority(tmp_path, *, now, receipt, content, decision="permitted"):
    key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "rights-private.pem"
    private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "rights-public.pem"
    public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    issued = now - timedelta(minutes=1)
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-data-rights-policy",
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{"key_id": key_id, "owner": "synthetic rights approver",
            "allowed_artifacts": ["source_evidence_rights_decision"],
            "valid_from": issued.isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False}]}
    trust_path = tmp_path / "rights-trust.json"
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    trust_pin = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    receipt_path = tmp_path / "source-receipt.json"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    rights = create_decision(decision_id="rights-001", decision_owner="synthetic rights approver",
        basis_reference="synthetic://rights-basis/001",
        source_evidence_receipt_sha256=receipt["receipt_sha256"],
        content_sha256=receipt["content_sha256"], requested_use="private_workload",
        decision=decision, valid_for_seconds=300, now=now)
    rights_path = tmp_path / "rights-decision.json"
    rights_path.write_text(json.dumps(rights), encoding="utf-8")
    signature = sign_decision(decision_path=rights_path, private_key_path=private_path)
    signature_path = tmp_path / "rights-signature.json"
    signature_path.write_text(json.dumps(signature), encoding="utf-8")
    return {"decision_path": rights_path, "signature_path": signature_path,
        "public_key_path": public_path, "trust_manifest_path": trust_path,
        "trust_manifest_sha256": trust_pin, "private_key_path": private_path}


def test_signed_expiring_rights_decision_is_bound_to_source_and_requested_use(tmp_path):
    now = datetime.now(timezone.utc)
    content = b"synthetic private-use evidence fixture"
    metadata = {"evidence_id": "private-fixture", "source_reference": "synthetic://private/fixture",
        "source_class": "private", "retrieved_at": now.isoformat().replace("+00:00", "Z"),
        "retrieved_by": "local-fixture-generator", "retrieval_method": "manual_export",
        "inspection_scope": "complete_source_read",
        "data_rights": {"status": "pending", "authorized_uses": [],
            "basis_reference": None, "decision_owner": None, "decided_at": None,
            "authority_sha256": None}}
    source_receipt = build_receipt(metadata=metadata, content=content, now=now)
    authority = _signed_authority(tmp_path, now=now, receipt=source_receipt, content=content)
    kwargs = {"decision_path": authority["decision_path"],
        "signature_path": authority["signature_path"], "public_key_path": authority["public_key_path"],
        "trust_manifest_path": authority["trust_manifest_path"],
        "trust_manifest_sha256": authority["trust_manifest_sha256"],
        "expected_source_evidence_receipt_sha256": source_receipt["receipt_sha256"],
        "expected_content_sha256": source_receipt["content_sha256"],
        "expected_use": "private_workload", "now": now}
    decision_report = verify_decision(**kwargs)
    assert decision_report["decision_verified"] is True
    assert decision_report["use_permitted_by_verified_decision"] is True
    assert decision_report["private_workload_eligible"] is False
    assert decision_report["held_out_execution_authorized"] is False
    report = verify_receipt(receipt=source_receipt, content=content,
        required_use="private_workload", rights_decision_path=authority["decision_path"],
        rights_decision_signature_path=authority["signature_path"],
        rights_decision_public_key_path=authority["public_key_path"],
        rights_decision_trust_manifest_path=authority["trust_manifest_path"],
        rights_decision_trust_manifest_sha256=authority["trust_manifest_sha256"], now=now)
    assert report["data_rights_cryptographically_verified"] is True
    assert report["use_permitted_by_verified_decision"] is True
    assert report["private_workload_eligible"] is False
    repo = Path(__file__).resolve().parents[3]
    receipt_path = tmp_path / "source-evidence-receipt.json"
    receipt_path.write_text(json.dumps(source_receipt), encoding="utf-8")
    content_path = tmp_path / "source-bytes.bin"
    content_path.write_bytes(content)
    cli_verify = subprocess.run([sys.executable, str(repo / "scripts/source_evidence_contract.py"),
        "verify", "--receipt", str(receipt_path), "--content", str(content_path),
        "--required-use", "private_workload", "--rights-decision", str(authority["decision_path"]),
        "--rights-decision-signature", str(authority["signature_path"]),
        "--rights-decision-public-key", str(authority["public_key_path"]),
        "--rights-decision-trust-manifest", str(authority["trust_manifest_path"]),
        "--rights-decision-trust-manifest-sha256", authority["trust_manifest_sha256"]],
        cwd=repo, capture_output=True, text=True)
    assert cli_verify.returncode == 0, cli_verify.stdout + cli_verify.stderr
    assert json.loads(cli_verify.stdout)["data_rights_cryptographically_verified"] is True

    with pytest.raises(ValueError, match="source_evidence_rights_decision_scope_mismatch"):
        verify_decision(**{**kwargs, "expected_use": "held_out_workload"})
    with pytest.raises(ValueError, match="source_evidence_rights_decision_scope_mismatch"):
        verify_decision(**{**kwargs, "expected_source_evidence_receipt_sha256": "f" * 64})
    with pytest.raises(ValueError, match="source_evidence_rights_decision_window_invalid"):
        verify_decision(**{**kwargs, "now": now + timedelta(seconds=301)})


def test_signed_denial_overrides_a_broader_undeclared_source_receipt(tmp_path):
    now = datetime.now(timezone.utc)
    content = b"synthetic denied-use fixture"
    metadata = {"evidence_id": "private-denied", "source_reference": "synthetic://private/denied",
        "source_class": "private", "retrieved_at": now.isoformat().replace("+00:00", "Z"),
        "retrieved_by": "local-fixture-generator", "retrieval_method": "manual_export",
        "inspection_scope": "complete_source_read",
        "data_rights": {"status": "permitted", "authorized_uses": ["private_workload"],
            "basis_reference": "declared-only", "decision_owner": "unverified",
            "decided_at": now.isoformat().replace("+00:00", "Z"), "authority_sha256": "a" * 64}}
    source_receipt = build_receipt(metadata=metadata, content=content, now=now)
    authority = _signed_authority(tmp_path, now=now, receipt=source_receipt,
        content=content, decision="denied")
    report = verify_receipt(receipt=source_receipt, content=content,
        required_use="private_workload", rights_decision_path=authority["decision_path"],
        rights_decision_signature_path=authority["signature_path"],
        rights_decision_public_key_path=authority["public_key_path"],
        rights_decision_trust_manifest_path=authority["trust_manifest_path"],
        rights_decision_trust_manifest_sha256=authority["trust_manifest_sha256"], now=now)
    assert report["use_declared_permitted"] is True
    assert report["data_rights_cryptographically_verified"] is True
    assert report["use_permitted_by_verified_decision"] is False
    assert report["private_workload_eligible"] is False
