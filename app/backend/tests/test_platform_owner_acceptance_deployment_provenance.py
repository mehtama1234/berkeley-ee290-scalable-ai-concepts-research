import hashlib
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts import platform_owner_acceptance_deployment_provenance as provenance


def _key_files(tmp_path, owner="Synthetic Deployment Custodian", *, revoked=False):
    private = Ed25519PrivateKey.generate()
    private_path, public_path = tmp_path / "custodian.private.pem", tmp_path / "custodian.public.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(private.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    manifest_path = tmp_path / "custodian.trust.json"
    manifest_path.write_text(json.dumps({"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-deployment-custodian", "issued_at": "2020-01-01T00:00:00Z",
        "expires_at": "2099-01-01T00:00:00Z", "keys": [{"key_id": key_id, "owner": owner,
            "allowed_artifacts": [provenance.KIND], "valid_from": "2020-01-01T00:00:00Z",
            "valid_until": "2099-01-01T00:00:00Z", "revoked": revoked}]}, sort_keys=True))
    return private_path, public_path, manifest_path, hashlib.sha256(manifest_path.read_bytes()).hexdigest()


def _checkpoint_files(tmp_path, suffix="checkpoint"):
    private = Ed25519PrivateKey.generate()
    private_path, public_path = tmp_path / f"{suffix}.private.pem", tmp_path / f"{suffix}.public.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(private.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    trust_path = tmp_path / f"{suffix}.trust.json"
    trust_path.write_text(json.dumps({"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": f"synthetic-{suffix}", "issued_at": "2020-01-01T00:00:00Z",
        "expires_at": "2099-01-01T00:00:00Z", "keys": [{"key_id": key_id,
            "owner": f"Synthetic {suffix.title()}", "allowed_artifacts": ["decision_review_registry_checkpoint"],
            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
            "revoked": False}]}, sort_keys=True))
    return private_path, public_path, trust_path, hashlib.sha256(trust_path.read_bytes()).hexdigest()


def test_deployment_origin_attestation_and_pin_bind_checkpoint_policy_and_mounts(tmp_path, monkeypatch):
    monkeypatch.setattr(provenance, "_runtime_readonly_file", lambda path, _label, *_args:
        {"mountpoint": str(path.parent), "mount_options": ["ro"], "super_options": ["ro"]})
    files = {name: tmp_path / f"{name}.json" for name in ("registry", "checkpoint", "signature", "runtime_pin", "checkpoint_trust")}
    for name, path in files.items():
        path.write_text(json.dumps({"synthetic": name}))
    private, public, trust, trust_sha = _key_files(tmp_path)
    checkpoint_sha = hashlib.sha256(files["checkpoint_trust"].read_bytes()).hexdigest()
    receipt = provenance.create_attestation(reviewer_id="Synthetic Deployment Custodian",
        environment_id="synthetic-env", workload_identity="synthetic-workload", deployment_revision="rev-17",
        checkpoint_trust_manifest_sha256=checkpoint_sha, registry_path=files["registry"],
        checkpoint_path=files["checkpoint"], signature_path=files["signature"],
        runtime_pin_path=files["runtime_pin"], checkpoint_trust_manifest_path=files["checkpoint_trust"])
    receipt_path, signature_path = tmp_path / "provenance.json", tmp_path / "provenance.sig.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True))
    signature_path.write_text(json.dumps(provenance.sign_attestation(receipt_path, private), sort_keys=True))
    ledger = tmp_path / "deployment-provenance.jsonl"

    def verify(ledger_path=None, receipt_file=receipt_path, signature_file=signature_path):
        return provenance.verify_attestation(receipt_path=receipt_file, signature_path=signature_file,
            public_key_path=public, trust_manifest_path=trust, trust_manifest_sha256=trust_sha,
            expected_environment_id="synthetic-env", expected_workload_identity="synthetic-workload",
            expected_deployment_revision="rev-17", checkpoint_trust_manifest_sha256=checkpoint_sha,
            registry_path=files["registry"], checkpoint_path=files["checkpoint"],
            checkpoint_signature_path=files["signature"], runtime_pin_path=files["runtime_pin"],
            checkpoint_trust_manifest_path=files["checkpoint_trust"], provenance_registry_path=ledger_path)

    signed_report = verify()
    provenance.append_review(ledger, signed_report)
    report = verify(ledger)
    assert report["origin_independently_authenticated"] is False
    assert report["production_access_granted"] is False
    assert report["registry_hash_chain_verified"] is True
    assert report["registry_read_only_verified"] is True
    from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint
    checkpoint_private, checkpoint_public, checkpoint_trust, checkpoint_trust_sha = _checkpoint_files(tmp_path)
    checkpoint_path, checkpoint_signature_path = tmp_path / "registry.checkpoint.json", tmp_path / "registry.checkpoint.signature.json"
    checkpoint_path.write_text(json.dumps(create_checkpoint(ledger, "Synthetic Checkpoint",
        trust_manifest_path=checkpoint_trust, trust_manifest_sha256=checkpoint_trust_sha), sort_keys=True))
    checkpoint_signature_path.write_text(json.dumps(sign_checkpoint(checkpoint_path, checkpoint_private), sort_keys=True))
    checkpoint_report = provenance.verify_provenance_checkpoint(registry_path=ledger,
        checkpoint_path=checkpoint_path, signature_path=checkpoint_signature_path,
        public_key_path=checkpoint_public, trust_manifest_path=checkpoint_trust,
        trust_manifest_sha256=checkpoint_trust_sha, environment_id="synthetic-env", provenance_report=report)
    pin_path = tmp_path / "origin.pin.json"
    pin_path.write_text(json.dumps(provenance.create_runtime_pin(report, checkpoint_report, pinned_by="synthetic operator",
        approval_reference="synthetic review"), sort_keys=True))
    assert provenance.verify_runtime_pin(pin_path=pin_path, attestation_report=report,
        checkpoint_report=checkpoint_report)["read_only_verified"] is True

    revoked_receipt = provenance.create_attestation(reviewer_id="Synthetic Deployment Custodian",
        environment_id="synthetic-env", workload_identity="synthetic-workload", deployment_revision="rev-17",
        checkpoint_trust_manifest_sha256=checkpoint_sha, registry_path=files["registry"],
        checkpoint_path=files["checkpoint"], signature_path=files["signature"],
        runtime_pin_path=files["runtime_pin"], checkpoint_trust_manifest_path=files["checkpoint_trust"],
        decision="revoke", sequence=2, supersedes_attestation_sha256=report["attestation_sha256"])
    revoked_receipt_path, revoked_signature_path = tmp_path / "provenance-revoked.json", tmp_path / "provenance-revoked.sig.json"
    revoked_receipt_path.write_text(json.dumps(revoked_receipt, sort_keys=True))
    revoked_signature_path.write_text(json.dumps(provenance.sign_attestation(revoked_receipt_path, private), sort_keys=True))
    revoked_review = verify(receipt_file=revoked_receipt_path, signature_file=revoked_signature_path)
    provenance.append_review(ledger, revoked_review)
    revoked_current = verify(ledger, receipt_file=revoked_receipt_path, signature_file=revoked_signature_path)
    assert revoked_current["status"] == "revoked_current"
    assert revoked_current["registry_sequence"] == 2
    revoked_checkpoint_path, revoked_checkpoint_signature_path = tmp_path / "registry.revoked.checkpoint.json", tmp_path / "registry.revoked.checkpoint.signature.json"
    revoked_checkpoint_path.write_text(json.dumps(create_checkpoint(ledger, "Synthetic Checkpoint",
        trust_manifest_path=checkpoint_trust, trust_manifest_sha256=checkpoint_trust_sha,
        previous=(checkpoint_path, checkpoint_signature_path, checkpoint_public, checkpoint_trust, checkpoint_trust_sha)), sort_keys=True))
    revoked_checkpoint_signature_path.write_text(json.dumps(sign_checkpoint(revoked_checkpoint_path, checkpoint_private), sort_keys=True))
    revoked_checkpoint_report = provenance.verify_provenance_checkpoint(registry_path=ledger,
        checkpoint_path=revoked_checkpoint_path, signature_path=revoked_checkpoint_signature_path,
        public_key_path=checkpoint_public, trust_manifest_path=checkpoint_trust,
        trust_manifest_sha256=checkpoint_trust_sha, environment_id="synthetic-env", provenance_report=revoked_current)
    with pytest.raises(ValueError, match="not_current_registry_head"):
        verify(ledger)
    revoked_pin = tmp_path / "origin-revoked.pin.json"
    revoked_pin_value = provenance.create_runtime_pin(revoked_current, revoked_checkpoint_report,
        pinned_by="synthetic operator", approval_reference="synthetic revoke review")
    revoked_pin.write_text(json.dumps(revoked_pin_value, sort_keys=True))
    assert provenance.verify_runtime_pin(pin_path=revoked_pin, attestation_report=revoked_current,
        checkpoint_report=revoked_checkpoint_report)["status"] == "verified_read_only_current_origin_pin"

    successor_private, successor_public, successor_trust, successor_trust_sha = _key_files(
        tmp_path, owner="Successor Deployment Custodian")
    successor_receipt = provenance.create_attestation(reviewer_id="Successor Deployment Custodian",
        environment_id="synthetic-env", workload_identity="synthetic-workload", deployment_revision="rev-17",
        checkpoint_trust_manifest_sha256=checkpoint_sha, registry_path=files["registry"],
        checkpoint_path=files["checkpoint"], signature_path=files["signature"],
        runtime_pin_path=files["runtime_pin"], checkpoint_trust_manifest_path=files["checkpoint_trust"],
        sequence=3, supersedes_attestation_sha256=revoked_current["attestation_sha256"])
    successor_receipt_path, successor_signature_path = tmp_path / "provenance-successor.json", tmp_path / "provenance-successor.sig.json"
    successor_receipt_path.write_text(json.dumps(successor_receipt, sort_keys=True))
    successor_signature_path.write_text(json.dumps(provenance.sign_attestation(successor_receipt_path, successor_private), sort_keys=True))
    successor_review = provenance.verify_attestation(receipt_path=successor_receipt_path,
        signature_path=successor_signature_path, public_key_path=successor_public,
        trust_manifest_path=successor_trust, trust_manifest_sha256=successor_trust_sha,
        expected_environment_id="synthetic-env", expected_workload_identity="synthetic-workload",
        expected_deployment_revision="rev-17", checkpoint_trust_manifest_sha256=checkpoint_sha,
        registry_path=files["registry"], checkpoint_path=files["checkpoint"],
        checkpoint_signature_path=files["signature"], runtime_pin_path=files["runtime_pin"],
        checkpoint_trust_manifest_path=files["checkpoint_trust"])
    provenance.append_review(ledger, successor_review)
    successor_current = provenance.verify_attestation(receipt_path=successor_receipt_path,
        signature_path=successor_signature_path, public_key_path=successor_public,
        trust_manifest_path=successor_trust, trust_manifest_sha256=successor_trust_sha,
        expected_environment_id="synthetic-env", expected_workload_identity="synthetic-workload",
        expected_deployment_revision="rev-17", checkpoint_trust_manifest_sha256=checkpoint_sha,
        registry_path=files["registry"], checkpoint_path=files["checkpoint"],
        checkpoint_signature_path=files["signature"], runtime_pin_path=files["runtime_pin"],
        checkpoint_trust_manifest_path=files["checkpoint_trust"], provenance_registry_path=ledger)
    assert successor_current["status"] == "authorize_current"
    assert successor_current["registry_sequence"] == 3
    assert successor_current["reviewer_id"] == "Successor Deployment Custodian"

    files["runtime_pin"].write_text("{}\n")
    with pytest.raises(ValueError, match="source_or_mount_drift"):
        provenance.verify_attestation(receipt_path=successor_receipt_path,
            signature_path=successor_signature_path, public_key_path=successor_public,
            trust_manifest_path=successor_trust, trust_manifest_sha256=successor_trust_sha,
            expected_environment_id="synthetic-env", expected_workload_identity="synthetic-workload",
            expected_deployment_revision="rev-17", checkpoint_trust_manifest_sha256=checkpoint_sha,
            registry_path=files["registry"], checkpoint_path=files["checkpoint"],
            checkpoint_signature_path=files["signature"], runtime_pin_path=files["runtime_pin"],
            checkpoint_trust_manifest_path=files["checkpoint_trust"], provenance_registry_path=ledger)


def test_deployment_origin_trust_rotation_revocation_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(provenance, "_runtime_readonly_file", lambda path, _label, *_args:
        {"mountpoint": str(path.parent), "mount_options": ["ro"], "super_options": ["ro"]})
    files = {name: tmp_path / f"{name}.json" for name in ("registry", "checkpoint", "signature", "runtime_pin", "checkpoint_trust")}
    for name, path in files.items():
        path.write_text(json.dumps({"synthetic": name}))
    private, public, trust, trust_sha = _key_files(tmp_path, revoked=True)
    checkpoint_sha = hashlib.sha256(files["checkpoint_trust"].read_bytes()).hexdigest()
    receipt = provenance.create_attestation(reviewer_id="Synthetic Deployment Custodian",
        environment_id="synthetic-env", workload_identity="synthetic-workload", deployment_revision="rev-17",
        checkpoint_trust_manifest_sha256=checkpoint_sha, registry_path=files["registry"],
        checkpoint_path=files["checkpoint"], signature_path=files["signature"],
        runtime_pin_path=files["runtime_pin"], checkpoint_trust_manifest_path=files["checkpoint_trust"])
    receipt_path, signature_path = tmp_path / "provenance.json", tmp_path / "provenance.sig.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True))
    signature_path.write_text(json.dumps(provenance.sign_attestation(receipt_path, private), sort_keys=True))
    with pytest.raises(ValueError, match="revoked"):
        provenance.verify_attestation(receipt_path=receipt_path, signature_path=signature_path,
            public_key_path=public, trust_manifest_path=trust, trust_manifest_sha256=trust_sha,
            expected_environment_id="synthetic-env", expected_workload_identity="synthetic-workload",
            expected_deployment_revision="rev-17", checkpoint_trust_manifest_sha256=checkpoint_sha,
            registry_path=files["registry"], checkpoint_path=files["checkpoint"],
            checkpoint_signature_path=files["signature"], runtime_pin_path=files["runtime_pin"],
            checkpoint_trust_manifest_path=files["checkpoint_trust"])
