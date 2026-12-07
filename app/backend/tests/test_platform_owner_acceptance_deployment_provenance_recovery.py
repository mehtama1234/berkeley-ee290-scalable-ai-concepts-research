from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts import platform_owner_acceptance_deployment_provenance as provenance
from scripts import platform_owner_acceptance_deployment_provenance_recovery as recovery
from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint


def _identity_files(tmp_path, label, owner, artifact_kind):
    key = Ed25519PrivateKey.generate()
    private = tmp_path / f"{label}.private.pem"
    public = tmp_path / f"{label}.public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    trust = tmp_path / f"{label}.trust.json"
    trust.write_text(json.dumps({"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": label, "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": key_id, "owner": owner, "allowed_artifacts": [artifact_kind],
            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
            "revoked": False}]}, sort_keys=True))
    return private, public, trust, hashlib.sha256(trust.read_bytes()).hexdigest()


def _fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(provenance, "_runtime_readonly_file", lambda path, _label, *_args:
        {"mountpoint": str(path.parent), "mount_options": ["ro"], "super_options": ["ro"]})
    owner_private, owner_public, owner_trust, owner_trust_sha = _identity_files(
        tmp_path, "deployment-owner", "Deployment Custodian", provenance.KIND)
    checkpoint_private, checkpoint_public, checkpoint_trust, checkpoint_trust_sha = _identity_files(
        tmp_path, "checkpoint-owner", "Checkpoint Custodian", "decision_review_registry_checkpoint")
    recovery_private, recovery_public, recovery_trust, recovery_trust_sha = _identity_files(
        tmp_path, "recovery-owner", "Recovery Custodian", recovery.KIND)
    files = {name: tmp_path / f"{name}.json" for name in ("owner-registry", "owner-checkpoint", "owner-signature", "owner-pin", "checkpoint-policy")}
    for name, path in files.items():
        path.write_text(json.dumps({"synthetic": name}))
    checkpoint_policy_sha = hashlib.sha256(files["checkpoint-policy"].read_bytes()).hexdigest()
    receipt = provenance.create_attestation(reviewer_id="Deployment Custodian", environment_id="synthetic-env",
        workload_identity="service://synthetic/platform", deployment_revision="rev-1",
        checkpoint_trust_manifest_sha256=checkpoint_policy_sha, registry_path=files["owner-registry"],
        checkpoint_path=files["owner-checkpoint"], signature_path=files["owner-signature"],
        runtime_pin_path=files["owner-pin"], checkpoint_trust_manifest_path=files["checkpoint-policy"])
    receipt_path, signature_path = tmp_path / "provenance.json", tmp_path / "provenance.signature.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True))
    signature_path.write_text(json.dumps(provenance.sign_attestation(receipt_path, owner_private), sort_keys=True))
    registry = tmp_path / "provenance.jsonl"
    signed = provenance.verify_attestation(receipt_path=receipt_path, signature_path=signature_path,
        public_key_path=owner_public, trust_manifest_path=owner_trust, trust_manifest_sha256=owner_trust_sha,
        expected_environment_id="synthetic-env", expected_workload_identity="service://synthetic/platform",
        expected_deployment_revision="rev-1", checkpoint_trust_manifest_sha256=checkpoint_policy_sha,
        registry_path=files["owner-registry"], checkpoint_path=files["owner-checkpoint"],
        checkpoint_signature_path=files["owner-signature"], runtime_pin_path=files["owner-pin"],
        checkpoint_trust_manifest_path=files["checkpoint-policy"])
    provenance.append_review(registry, signed)
    current = provenance.verify_attestation(receipt_path=receipt_path, signature_path=signature_path,
        public_key_path=owner_public, trust_manifest_path=owner_trust, trust_manifest_sha256=owner_trust_sha,
        expected_environment_id="synthetic-env", expected_workload_identity="service://synthetic/platform",
        expected_deployment_revision="rev-1", checkpoint_trust_manifest_sha256=checkpoint_policy_sha,
        registry_path=files["owner-registry"], checkpoint_path=files["owner-checkpoint"],
        checkpoint_signature_path=files["owner-signature"], runtime_pin_path=files["owner-pin"],
        checkpoint_trust_manifest_path=files["checkpoint-policy"], provenance_registry_path=registry)
    checkpoint = tmp_path / "provenance.checkpoint.json"
    checkpoint_signature = tmp_path / "provenance.checkpoint.signature.json"
    checkpoint.write_text(json.dumps(create_checkpoint(registry, "Checkpoint Custodian",
        trust_manifest_path=checkpoint_trust, trust_manifest_sha256=checkpoint_trust_sha), sort_keys=True))
    checkpoint_signature.write_text(json.dumps(sign_checkpoint(checkpoint, checkpoint_private), sort_keys=True))
    snapshot = tmp_path / "provenance.snapshot.jsonl"
    snapshot.write_bytes(registry.read_bytes())
    checkpoint_report = recovery.checkpoint_snapshot_report(snapshot_path=snapshot,
        checkpoint_path=checkpoint, signature_path=checkpoint_signature, public_key_path=checkpoint_public,
        trust_manifest_path=checkpoint_trust, trust_manifest_sha256=checkpoint_trust_sha,
        environment_id="synthetic-env")
    return locals()


def test_checkpointed_recovery_restores_registry_and_reissues_origin_pin(tmp_path, monkeypatch):
    f = _fixture(tmp_path, monkeypatch)
    old_pin = tmp_path / "expired.pin.json"
    old_pin.write_text(json.dumps(provenance.create_runtime_pin(f["current"], f["checkpoint_report"],
        pinned_by="previous operator", approval_reference="previous", valid_for_seconds=300,
        now=datetime.now(timezone.utc)-timedelta(days=2)), sort_keys=True))
    receipt = recovery.create_recovery_receipt(checkpoint_report=f["checkpoint_report"],
        provenance_report=f["current"], receipt_id="recover-expired-origin-pin", reviewer_id="Recovery Custodian",
        reason="expired", trust_manifest_sha256=f["recovery_trust_sha"],
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        previous_pin_path=old_pin)
    receipt_path, recovery_signature = tmp_path / "recovery.json", tmp_path / "recovery.signature.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True))
    recovery_signature.write_text(json.dumps(recovery.sign_recovery_receipt(receipt_path, f["recovery_private"]), sort_keys=True))

    restored_registry, restored_pin = tmp_path / "restored.jsonl", tmp_path / "restored-origin.pin.json"
    report = recovery.restore_registry_and_origin_pin(snapshot_path=f["snapshot"], output_registry_path=restored_registry,
        checkpoint_path=f["checkpoint"], checkpoint_signature_path=f["checkpoint_signature"],
        checkpoint_public_key_path=f["checkpoint_public"], checkpoint_trust_manifest_path=f["checkpoint_trust"],
        checkpoint_trust_manifest_sha256=f["checkpoint_trust_sha"],
        recovery_receipt_path=receipt_path, recovery_signature_path=recovery_signature,
        recovery_public_key_path=f["recovery_public"], recovery_trust_manifest_path=f["recovery_trust"],
        recovery_trust_manifest_sha256=f["recovery_trust_sha"],
        provenance_receipt_path=f["receipt_path"], provenance_signature_path=f["signature_path"],
        provenance_public_key_path=f["owner_public"], provenance_trust_manifest_path=f["owner_trust"],
        provenance_trust_manifest_sha256=f["owner_trust_sha"], environment_id="synthetic-env",
        workload_identity="service://synthetic/platform", deployment_revision="rev-1",
        acceptance_registry_path=f["files"]["owner-registry"],
        acceptance_checkpoint_path=f["files"]["owner-checkpoint"],
        acceptance_checkpoint_signature_path=f["files"]["owner-signature"],
        acceptance_runtime_pin_path=f["files"]["owner-pin"],
        acceptance_checkpoint_trust_manifest_path=f["files"]["checkpoint-policy"],
        acceptance_checkpoint_trust_manifest_sha256=f["checkpoint_policy_sha"],
        origin_pin_output_path=restored_pin, pinned_by="Recovery Custodian",
        approval_reference="recovery receipt", previous_pin_path=old_pin)
    assert report["restored"] is True
    assert hashlib.sha256(restored_registry.read_bytes()).hexdigest() == f["checkpoint_report"]["registry_sha256"]
    pin = json.loads(restored_pin.read_text())
    assert pin["registry_checkpoint_sha256"] == f["checkpoint_report"]["checkpoint_sha256"]
    assert report["authorization_changed"] is False
    assert report["production_access_granted"] is False

    tampered = tmp_path / "tampered.snapshot.jsonl"
    tampered.write_bytes(f["snapshot"].read_bytes() + b"{}\n")
    with pytest.raises(ValueError, match="registry_is_behind_checkpoint|does_not_match_exact_signed_checkpoint|hash_chain_invalid"):
        recovery.checkpoint_snapshot_report(snapshot_path=tampered,
            checkpoint_path=f["checkpoint"], signature_path=f["checkpoint_signature"],
            public_key_path=f["checkpoint_public"], trust_manifest_path=f["checkpoint_trust"],
            trust_manifest_sha256=f["checkpoint_trust_sha"], environment_id="synthetic-env")
