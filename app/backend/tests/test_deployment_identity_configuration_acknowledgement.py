import base64
import hashlib
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint
from scripts.deployment_identity_acknowledgement_registry import append_acknowledgement, reconcile_acknowledgement
from scripts.deployment_identity_configuration_acknowledgement import create_acknowledgement, sign_acknowledgement
from scripts.runtime_workload_identity import RuntimeWorkloadIdentity
from scripts.verify_deployment_identity_configuration_acknowledgement import verify_acknowledgement
from scripts.summarize_operator_trial_status import summarize

ISSUER = "https://platform.identity.example.test/"
JWKS = "https://platform.identity.example.test/keys"
AUDIENCE = "aetherstack-deployment-provenance"
ENVIRONMENT = "prod-eu-synthetic-test"


def _fixture(tmp_path: Path, *, expires_at="2099-01-01T00:00:00Z"):
    key = Ed25519PrivateKey.generate()
    public_der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    successor_key = Ed25519PrivateKey.generate()
    successor_der = successor_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    successor_id = hashlib.sha256(successor_der).hexdigest()
    allowed = ["deployment_identity_configuration_acknowledgement", "decision_review_registry_checkpoint",
               "deployment_identity_checkpoint_pin_provenance", "runtime_identity_acceptance_recovery_registry_pin_provenance",
               "platform_owner_evidence_acceptance"]
    trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-platform-owner-policy",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [
            {"key_id": key_id, "owner": "Platform Identity Owner", "allowed_artifacts": allowed,
             "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False},
            {"key_id": successor_id, "owner": "Platform Identity Owner Successor", "allowed_artifacts": allowed,
             "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False},
        ],
    }
    trust_path = tmp_path / "platform-owner-trust.json"
    trust_path.write_text(json.dumps(trust, sort_keys=True))
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    receipt = {
        "schema": "aetherstack.deployment-identity-configuration-acknowledgement/1",
        "receipt_id": "ack-synthetic-1", "environment_id": ENVIRONMENT,
        "reviewer_id": "Platform Identity Owner", "reviewer_role": "platform_identity_owner",
        "issuer": ISSUER, "jwks_url": JWKS, "audience": AUDIENCE,
        "workload_identity_claim": "workload_identity", "deployment_revision_claim": "deployment_revision",
        "deployment_trust_manifest_sha256": trust_sha,
        "runtime_identity_acceptance_receipt_sha256": "b" * 64,
        "reviewed_at": "2026-12-01T00:00:00Z", "expires_at": expires_at,
        "rationale": "Synthetic config review fixture.", "trust_manifest_sha256": trust_sha,
        "supersedes_receipt_sha256": None,
    }
    receipt["receipt_sha256"] = canonical_digest(receipt)
    receipt_path = tmp_path / "ack.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True))
    signature = {
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": "deployment_identity_configuration_acknowledgement",
        "artifact_sha256": receipt["receipt_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(
            f"aetherstack-external-governance-receipt-v1\0deployment_identity_configuration_acknowledgement\0{receipt['receipt_sha256']}".encode(),
        )).decode(),
    }
    signature_path = tmp_path / "ack.signature.json"
    signature_path.write_text(json.dumps(signature))
    public_path = tmp_path / "owner-public.pem"
    public_path.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    config_key = Ed25519PrivateKey.generate()
    config_public_der = config_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    config_key_id = hashlib.sha256(config_public_der).hexdigest()
    config_trust_path = tmp_path / "runtime-source-configuration-trust.json"
    config_trust_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-runtime-source-config-policy",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": config_key_id, "owner": "Independent Runtime Config Authority",
                  "allowed_artifacts": ["deployment_identity_runtime_source_configuration", "runtime_identity_acceptance_recovery_registry_pin_configuration"],
                  "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False}],
    }, sort_keys=True))
    source_config_trust_sha = hashlib.sha256(config_trust_path.read_bytes()).hexdigest()
    identity = RuntimeWorkloadIdentity(
        workload_identity="service://aetherstack/trial-api", deployment_revision="rev-test",
        issuer=ISSUER, audience=AUDIENCE, token_sha256="a" * 64,
        deployment_trust_manifest_sha256=trust_sha,
        runtime_source_configuration_trust_manifest_sha256=source_config_trust_sha,
        runtime_identity_acceptance_receipt_sha256="b" * 64,
    )
    config_private_path = tmp_path / "runtime-config-authority.pem"
    config_private_path.write_bytes(config_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    config_public_path = tmp_path / "runtime-config-authority-public.pem"
    config_public_path.write_bytes(config_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    successor_private_path = tmp_path / "runtime-configured-successor-owner.pem"
    successor_private_path.write_bytes(successor_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    successor_public_path = tmp_path / "runtime-configured-successor-owner.pub.pem"
    successor_public_path.write_bytes(successor_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return {
        "receipt_path": receipt_path, "signature_path": signature_path, "public_key_path": public_path,
        "trust_manifest_path": trust_path, "runtime_identity": identity, "private_key": key,
        "configuration_trust_manifest_path": config_trust_path,
        "configuration_private_key_path": config_private_path,
        "configuration_public_key_path": config_public_path,
        "successor_private_key_path": successor_private_path,
        "successor_public_key_path": successor_public_path,
        "issuer": ISSUER, "jwks_url": JWKS, "audience": AUDIENCE, "environment_id": ENVIRONMENT,
    }


def _verify_fixture(kwargs):
    return verify_acknowledgement(**{key: value for key, value in kwargs.items() if key not in {"private_key", "configuration_trust_manifest_path", "configuration_private_key_path", "configuration_public_key_path", "successor_private_key_path", "successor_public_key_path"}})


def test_verifies_current_platform_owner_acknowledgement(tmp_path):
    result = _verify_fixture(_fixture(tmp_path))
    assert result["status"] == "verified_current"
    assert result["acknowledgement_current"] is True
    assert result["independent_origin_review_completed"] is False


def test_reports_signed_acknowledgement_expiry(tmp_path):
    result = _verify_fixture(_fixture(tmp_path, expires_at="2026-12-05T00:00:00Z"))
    assert result["status"] == "verified_expired"
    assert result["acknowledgement_current"] is False


def test_rejects_acknowledgement_for_different_runtime_configuration(tmp_path):
    kwargs = _fixture(tmp_path)
    kwargs["jwks_url"] = "https://other.identity.example.test/keys"
    with pytest.raises(ValueError, match="deployment_identity_acknowledgement_configuration_mismatch"):
        _verify_fixture(kwargs)


def test_rejects_acknowledgement_from_prior_acceptance_generation(tmp_path):
    from dataclasses import replace

    kwargs = _fixture(tmp_path)
    kwargs["runtime_identity"] = replace(
        kwargs["runtime_identity"], runtime_identity_acceptance_receipt_sha256="c" * 64,
    )
    with pytest.raises(ValueError, match="deployment_identity_acknowledgement_configuration_mismatch"):
        _verify_fixture(kwargs)


def test_creator_and_signer_build_contract_receipt(tmp_path):
    kwargs = _fixture(tmp_path)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    private = Ed25519PrivateKey.generate()
    private_path = tmp_path / "reviewer-private.pem"
    private_path.write_bytes(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    trust_sha = hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest()
    receipt = create_acknowledgement(
        receipt_id="created-ack", environment_id=ENVIRONMENT, reviewer_id="Platform Identity Owner",
        issuer=ISSUER, jwks_url=JWKS, audience=AUDIENCE,
        deployment_trust_manifest_sha256=trust_sha, trust_manifest_sha256=trust_sha,
        runtime_identity_acceptance_receipt_sha256="b" * 64,
        expires_at="2099-01-01T00:00:00Z", rationale="Reviewed synthetic configuration fixture.",
    )
    receipt_path = tmp_path / "created-ack.json"
    receipt_path.write_text(json.dumps(receipt))
    envelope = sign_acknowledgement(receipt_path, private_path)
    assert envelope["artifact_kind"] == "deployment_identity_configuration_acknowledgement"


def test_status_summary_surfaces_acknowledgement_freshness(tmp_path, monkeypatch):
    kwargs = _fixture(tmp_path)
    from scripts import runtime_workload_identity
    monkeypatch.setattr(runtime_workload_identity, "load_runtime_workload_identity", lambda: kwargs["runtime_identity"])
    monkeypatch.setenv("AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_ISSUER", ISSUER)
    monkeypatch.setenv("AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_JWKS_URL", JWKS)
    monkeypatch.setenv("AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_ENVIRONMENT_ID", ENVIRONMENT)
    verified = _verify_fixture(kwargs)
    registry = tmp_path / "acknowledgements.jsonl"
    append_acknowledgement(registry, verified)
    private_path = tmp_path / "checkpoint-owner.pem"
    private_path.write_bytes(kwargs["private_key"].private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    previous_checkpoint = tmp_path / "ack-registry-checkpoint-previous.json"
    previous_checkpoint.write_text(json.dumps(create_checkpoint(
        registry, "Platform Identity Owner", trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
    )))
    previous_checkpoint_signature = tmp_path / "ack-registry-checkpoint-previous.signature.json"
    previous_checkpoint_signature.write_text(json.dumps(sign_checkpoint(previous_checkpoint, private_path)))
    checkpoint = tmp_path / "ack-registry-checkpoint.json"
    checkpoint.write_text(json.dumps(create_checkpoint(
        registry, "Platform Identity Owner", trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        previous=(previous_checkpoint, previous_checkpoint_signature, kwargs["public_key_path"],
                  kwargs["trust_manifest_path"], hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest()),
    )))
    checkpoint_signature = tmp_path / "ack-registry-checkpoint.signature.json"
    checkpoint_signature.write_text(json.dumps(sign_checkpoint(checkpoint, private_path)))
    anchor_key = Ed25519PrivateKey.generate()
    anchor_key_der = anchor_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    anchor_key_id = hashlib.sha256(anchor_key_der).hexdigest()
    anchor_private_path = tmp_path / "latest-anchor-custodian.pem"
    anchor_private_path.write_bytes(anchor_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    anchor_public_path = tmp_path / "latest-anchor-custodian-public.pem"
    anchor_public_path.write_bytes(anchor_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    anchor_trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-latest-checkpoint-custodian-policy",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": anchor_key_id, "owner": "Synthetic Checkpoint Custodian",
                  "allowed_artifacts": ["decision_review_checkpoint_latest_anchor"],
                  "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
                  "revoked": False}],
    }
    anchor_trust_path = tmp_path / "latest-anchor-trust.json"
    anchor_trust_path.write_text(json.dumps(anchor_trust, sort_keys=True))
    anchor_trust_sha = hashlib.sha256(anchor_trust_path.read_bytes()).hexdigest()
    from scripts.deployment_identity_checkpoint_latest_anchor import create_anchor, sign_anchor
    previous_anchor_path = tmp_path / "previous-latest-checkpoint-anchor.json"
    previous_anchor_path.write_text(json.dumps(create_anchor(
        previous_checkpoint, anchor_id="synthetic-latest-anchor-1",
        custodian_id="Synthetic Checkpoint Custodian", anchor_reference="external-audit://synthetic/previous",
        valid_for_seconds=3600,
    ), sort_keys=True))
    previous_anchor_signature_path = tmp_path / "previous-latest-checkpoint-anchor.signature.json"
    previous_anchor_signature_path.write_text(json.dumps(sign_anchor(previous_anchor_path, anchor_private_path), sort_keys=True))
    anchor_path = tmp_path / "latest-checkpoint-anchor.json"
    anchor_path.write_text(json.dumps(create_anchor(
        checkpoint, anchor_id="synthetic-latest-anchor", custodian_id="Synthetic Checkpoint Custodian",
        anchor_reference="external-audit://synthetic/latest", valid_for_seconds=3600,
        previous_anchor_path=previous_anchor_path,
    ), sort_keys=True))
    anchor_signature_path = tmp_path / "latest-checkpoint-anchor.signature.json"
    anchor_signature_path.write_text(json.dumps(sign_anchor(anchor_path, anchor_private_path), sort_keys=True))
    from scripts.verify_latest_checkpoint_anchor_runtime_pin import PIN_FILE_ENV, create_pin
    pin_path = tmp_path / "runtime-mount" / "latest-anchor-pin.json"
    pin_path.parent.mkdir(mode=0o700)
    pin_path.write_text(json.dumps(create_pin(
        anchor_sequence=json.loads(anchor_path.read_text())["anchor_sequence"],
        anchor_receipt_sha256=json.loads(anchor_path.read_text())["receipt_sha256"],
        pinned_by="Synthetic Runtime Operator", approval_reference="change://synthetic/latest-anchor",
        valid_for_seconds=3600,
    ), sort_keys=True))
    pin_path.chmod(0o600)
    monkeypatch.setenv(PIN_FILE_ENV, str(pin_path))
    from scripts import verify_latest_checkpoint_anchor_runtime_pin
    monkeypatch.setattr(verify_latest_checkpoint_anchor_runtime_pin, "_read_only_mount",
                        lambda *_args, **_kwargs: {"mountpoint": str(pin_path.parent), "filesystem_type": "testfs",
                                                   "mount_options": ["ro"], "super_options": ["ro"]})
    from scripts.deployment_identity_checkpoint_pin_provenance import create_attestation, sign_attestation, sign_configuration_attestation
    observed_pin = verify_latest_checkpoint_anchor_runtime_pin.verify_pin_file(
        pin_path, anchor_sequence=json.loads(anchor_path.read_text())["anchor_sequence"],
        anchor_receipt_sha256=json.loads(anchor_path.read_text())["receipt_sha256"],
    )
    pin_provenance_path = tmp_path / "latest-anchor-pin-provenance.json"
    pin_provenance_registry = tmp_path / "latest-anchor-pin-provenance.jsonl"
    head_pin_path = tmp_path / "runtime-mount" / "latest-anchor-provenance-head-pin.json"
    pin_provenance_path.write_text(json.dumps(create_attestation(
        attestation_id="synthetic-deployment-pin-review", reviewer_id="Platform Identity Owner",
        deployment_system="synthetic-deployment-controller",
        anchor_sequence=json.loads(anchor_path.read_text())["anchor_sequence"],
        anchor_receipt_sha256=json.loads(anchor_path.read_text())["receipt_sha256"],
        pin_file_sha256=observed_pin["pin_file_sha256"], mountpoint=observed_pin["mount"]["mountpoint"],
        workload_identity=kwargs["runtime_identity"].workload_identity,
        deployment_revision=kwargs["runtime_identity"].deployment_revision,
        deployment_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
        valid_for_seconds=86400,
        provenance_registry_path=str(pin_provenance_registry),
        provenance_registry_mountpoint=str(head_pin_path.parent),
        provenance_head_pin_path=str(head_pin_path),
        provenance_head_pin_mountpoint=str(head_pin_path.parent),
    ), sort_keys=True))
    pin_provenance_signature_path = tmp_path / "latest-anchor-pin-provenance.signature.json"
    pin_provenance_signature_path.write_text(json.dumps(sign_attestation(pin_provenance_path, private_path), sort_keys=True))
    configuration_signature_path = tmp_path / "latest-anchor-pin-provenance.configuration-signature.json"
    configuration_signature_path.write_text(json.dumps(sign_configuration_attestation(pin_provenance_path, kwargs["configuration_private_key_path"]), sort_keys=True))
    from scripts.deployment_identity_checkpoint_pin_provenance import verify_attestation_signature, verify_configuration_signature
    from scripts.deployment_identity_checkpoint_pin_provenance_registry import append_attestation
    attestation_verification = verify_attestation_signature(
        receipt_path=pin_provenance_path, signature_path=pin_provenance_signature_path,
        public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
        expected_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
    )
    attestation_verification.update(verify_configuration_signature(
        receipt_path=pin_provenance_path, signature_path=configuration_signature_path,
        public_key_path=kwargs["configuration_public_key_path"],
        trust_manifest_path=kwargs["configuration_trust_manifest_path"],
        expected_trust_manifest_sha256=kwargs["runtime_identity"].runtime_source_configuration_trust_manifest_sha256,
        owner_key_id=attestation_verification["key_id"], owner_reviewer_id=attestation_verification["reviewer_id"],
    ))
    append_attestation(pin_provenance_registry, attestation_verification)
    from scripts.deployment_identity_checkpoint_pin_provenance_head_pin import PIN_FILE_ENV as HEAD_PIN_ENV, create_head_pin
    head_pin_path.parent.mkdir(mode=0o700, exist_ok=True)
    head_pin_path.write_text(json.dumps(create_head_pin(
        pin_provenance_registry, pinned_by="Synthetic Runtime Operator",
        approval_reference="change://synthetic/pin-provenance-head", valid_for_seconds=3600,
    ), sort_keys=True))
    head_pin_path.chmod(0o600)
    monkeypatch.setenv(HEAD_PIN_ENV, str(head_pin_path))
    from scripts import deployment_identity_checkpoint_pin_provenance_head_pin
    monkeypatch.setattr(deployment_identity_checkpoint_pin_provenance_head_pin, "_read_only_mount",
                        lambda *_args, **_kwargs: {"mountpoint": str(head_pin_path.parent), "filesystem_type": "testfs",
                                                   "mount_options": ["ro"], "super_options": ["ro"]})
    source = tmp_path / "source-report.json"
    source.write_text(json.dumps({
        "schema": "aetherstack.trial-input-preflight/1", "source_pins_verified": True,
        "verified_source_count": 1, "required_source_count": 1, "issues": [],
        "data_rights_verified": False, "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    }))
    with pytest.raises(ValueError, match="deployment_identity_checkpoint_pin_provenance_required"):
        summarize(
            source,
            deployment_identity_checkpoint_latest_anchor_receipt_path=anchor_path,
            deployment_identity_checkpoint_latest_anchor_signature_path=anchor_signature_path,
            deployment_identity_checkpoint_latest_anchor_public_key_path=anchor_public_path,
            deployment_identity_checkpoint_latest_anchor_trust_manifest_path=anchor_trust_path,
        )
    from scripts.runtime_identity_acceptance_registry import append_acceptance
    acceptance_registry = tmp_path / "runtime-identity-acceptances.jsonl"
    append_acceptance(acceptance_registry, {
        "status": "verified_operator_acceptance", "signature_verified": True,
        "operator_acceptance_verified": True, "production_access_granted": False,
        "authorization_changed": False, "environment_id": ENVIRONMENT,
        "acceptance_id": "synthetic-acceptance-1", "sequence": 1,
        "supersedes_receipt_sha256": None, "receipt_sha256": "b" * 64,
        "reviewer_id": "Platform Identity Owner", "issuer": ISSUER,
        "jwks_url": JWKS, "audience": AUDIENCE,
        "discovery_sha256": "a" * 64, "jwks_sha256": "c" * 64,
        "review_expires_at": "2099-01-01T00:00:00Z",
    })
    from scripts.runtime_identity_acceptance_registry_checkpoint import create_runtime_pin, verify_acceptance_checkpoint
    acceptance_checkpoint = tmp_path / "runtime-identity-acceptances.checkpoint.json"
    acceptance_checkpoint.write_text(json.dumps(create_checkpoint(
        acceptance_registry, "Platform Identity Owner",
        trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
    )))
    acceptance_checkpoint_signature = tmp_path / "runtime-identity-acceptances.checkpoint.signature.json"
    acceptance_checkpoint_signature.write_text(json.dumps(sign_checkpoint(acceptance_checkpoint, private_path)))
    acceptance_checkpoint_report = verify_acceptance_checkpoint(
        registry_path=acceptance_registry, checkpoint_path=acceptance_checkpoint,
        signature_path=acceptance_checkpoint_signature, public_key_path=kwargs["public_key_path"],
        trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        environment_id=ENVIRONMENT,
    )
    recovery_key = Ed25519PrivateKey.generate()
    recovery_key_der = recovery_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    recovery_key_id = hashlib.sha256(recovery_key_der).hexdigest()
    recovery_trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-acceptance-pin-recovery-policy",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{
            "key_id": recovery_key_id, "owner": "Recovery Custodian",
            "allowed_artifacts": ["runtime_identity_acceptance_pin_recovery"],
            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
            "revoked": False,
        }],
    }
    recovery_trust_path = tmp_path / "acceptance-recovery-trust.json"
    recovery_trust_path.write_text(json.dumps(recovery_trust, sort_keys=True))
    recovery_trust_sha = hashlib.sha256(recovery_trust_path.read_bytes()).hexdigest()
    recovery_private_path = tmp_path / "acceptance-recovery-private.pem"
    recovery_private_path.write_bytes(recovery_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    recovery_public_path = tmp_path / "acceptance-recovery-public.pem"
    recovery_public_path.write_bytes(recovery_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    from scripts.runtime_identity_acceptance_pin_recovery import (
        create_recovery_receipt, sign_recovery_receipt, verify_recovery_receipt,
    )
    recovery_receipt = create_recovery_receipt(
        acceptance_checkpoint_report, environment_id=ENVIRONMENT,
        receipt_id="synthetic-status-lost-pin-recovery", reviewer_id="Recovery Custodian",
        recovery_reason="lost", rationale="Synthetic integrated status recovery.",
        trust_manifest_sha256=recovery_trust_sha,
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
    )
    recovery_receipt_path = tmp_path / "acceptance-pin-recovery.json"
    recovery_receipt_path.write_text(json.dumps(recovery_receipt, sort_keys=True))
    recovery_signature_path = tmp_path / "acceptance-pin-recovery.signature.json"
    recovery_signature_path.write_text(json.dumps(sign_recovery_receipt(recovery_receipt_path, recovery_private_path)))
    recovery_report = verify_recovery_receipt(
        receipt_path=recovery_receipt_path, signature_path=recovery_signature_path,
        public_key_path=recovery_public_path, trust_manifest_path=recovery_trust_path,
        trust_manifest_sha256=recovery_trust_sha, checkpoint_report=acceptance_checkpoint_report,
        environment_id=ENVIRONMENT,
    )
    recovery_registry = tmp_path / "acceptance-pin-recovery-reviews.jsonl"
    from scripts import runtime_identity_acceptance_pin_recovery as recovery_cli
    import sys
    checkpoint_args = [
        "--registry", str(acceptance_registry),
        "--checkpoint", str(acceptance_checkpoint),
        "--signature", str(acceptance_checkpoint_signature),
        "--public-key", str(kwargs["public_key_path"]),
        "--trust-manifest", str(kwargs["trust_manifest_path"]),
        "--trust-manifest-sha256", hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        "--environment-id", ENVIRONMENT,
    ]
    def recovery_command(*arguments):
        monkeypatch.setattr(sys, "argv", ["runtime_identity_acceptance_pin_recovery.py", *map(str, arguments)])
        assert recovery_cli.main() == 0

    recovery_command(
        "index", *checkpoint_args, "--recovery-registry", recovery_registry,
        "--receipt", recovery_receipt_path, "--recovery-signature", recovery_signature_path,
        "--recovery-public-key", recovery_public_path, "--recovery-trust-manifest", recovery_trust_path,
        "--recovery-trust-manifest-sha256", recovery_trust_sha,
    )
    recovery_checkpoint = tmp_path / "acceptance-pin-recovery.checkpoint.json"
    recovery_checkpoint.write_text(json.dumps(create_checkpoint(
        recovery_registry, "Platform Identity Owner",
        trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
    )))
    recovery_checkpoint_signature = tmp_path / "acceptance-pin-recovery.checkpoint.signature.json"
    recovery_checkpoint_signature.write_text(json.dumps(sign_checkpoint(recovery_checkpoint, private_path)))
    from scripts.runtime_identity_acceptance_pin_recovery_registry_checkpoint import (
        create_recovery_registry_pin, verify_recovery_checkpoint,
    )
    recovery_checkpoint_report = verify_recovery_checkpoint(
        registry_path=recovery_registry, checkpoint_path=recovery_checkpoint,
        signature_path=recovery_checkpoint_signature, public_key_path=kwargs["public_key_path"],
        trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        environment_id=ENVIRONMENT,
    )
    recovery_registry_pin = tmp_path / "acceptance-pin-recovery-registry.pin.json"
    from scripts import runtime_identity_acceptance_pin_recovery_registry_checkpoint as recovery_checkpoint_cli
    monkeypatch.setattr(sys, "argv", [
        "runtime_identity_acceptance_pin_recovery_registry_checkpoint.py", "pin-create",
        "--registry", str(recovery_registry), "--checkpoint", str(recovery_checkpoint),
        "--signature", str(recovery_checkpoint_signature), "--public-key", str(kwargs["public_key_path"]),
        "--trust-manifest", str(kwargs["trust_manifest_path"]),
        "--trust-manifest-sha256", hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        "--environment-id", ENVIRONMENT, "--pinned-by", "Recovery Custodian",
        "--approval-reference", recovery_report["receipt_id"], "--valid-for-seconds", "3600",
        "--output", str(recovery_registry_pin),
    ])
    assert recovery_checkpoint_cli.main() == 0
    recovery_registry_pin.chmod(0o600)
    from scripts import runtime_identity_acceptance_pin_recovery_registry_checkpoint as recovery_pin_module
    monkeypatch.setattr(recovery_pin_module, "_read_only_mount",
                        lambda *_args, **_kwargs: {"mountpoint": str(tmp_path), "filesystem_type": "testfs",
                                                   "mount_options": ["ro"], "super_options": ["ro"]})
    from scripts import runtime_identity_acceptance_recovery_registry_pin_provenance as recovery_provenance_cli
    runtime_recovery_pin_provenance_path = tmp_path / "recovery-registry-pin-provenance.json"
    runtime_recovery_pin_provenance_signature_path = tmp_path / "recovery-registry-pin-provenance.signature.json"
    runtime_recovery_pin_configuration_signature_path = tmp_path / "recovery-registry-pin-configuration.signature.json"
    provenance_private_path = tmp_path / "recovery-registry-provenance-owner.pem"
    provenance_private_path.write_bytes(kwargs["private_key"].private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    provenance_registry = tmp_path / "recovery-pin-provenance.jsonl"
    provenance_args = [
        "--registry", str(recovery_registry), "--pin", str(recovery_registry_pin),
        "--checkpoint", str(recovery_checkpoint), "--checkpoint-signature", str(recovery_checkpoint_signature),
        "--checkpoint-public-key", str(kwargs["public_key_path"]),
        "--checkpoint-trust-manifest", str(kwargs["trust_manifest_path"]),
        "--checkpoint-trust-manifest-sha256", hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        "--environment-id", ENVIRONMENT,
    ]
    def provenance_command(*arguments):
        monkeypatch.setattr(sys, "argv", ["runtime_identity_acceptance_recovery_registry_pin_provenance.py", *map(str, arguments)])
        assert recovery_provenance_cli.main() == 0

    provenance_command("create", *provenance_args,
        "--receipt-id", "synthetic-recovery-registry-pin-provenance",
        "--reviewer-id", "Platform Identity Owner", "--deployment-system", "synthetic-test-deployer",
        "--valid-for-seconds", "3600", "--provenance-registry", provenance_registry,
        "--output", runtime_recovery_pin_provenance_path)
    provenance_command("sign", runtime_recovery_pin_provenance_path,
        "--private-key", provenance_private_path, "--output", runtime_recovery_pin_provenance_signature_path)
    provenance_command("sign-configuration", runtime_recovery_pin_provenance_path,
        "--private-key", kwargs["configuration_private_key_path"],
        "--output", runtime_recovery_pin_configuration_signature_path)
    provenance_command("verify", *provenance_args,
        "--receipt", runtime_recovery_pin_provenance_path,
        "--signature", runtime_recovery_pin_provenance_signature_path,
        "--public-key", kwargs["public_key_path"], "--trust-manifest", kwargs["trust_manifest_path"],
        "--configuration-signature", runtime_recovery_pin_configuration_signature_path,
        "--configuration-public-key", kwargs["configuration_public_key_path"],
        "--configuration-trust-manifest", kwargs["configuration_trust_manifest_path"])
    provenance_command("index", *provenance_args,
        "--provenance-registry", provenance_registry,
        "--receipt", runtime_recovery_pin_provenance_path,
        "--signature", runtime_recovery_pin_provenance_signature_path,
        "--public-key", kwargs["public_key_path"], "--trust-manifest", kwargs["trust_manifest_path"],
        "--configuration-signature", runtime_recovery_pin_configuration_signature_path,
        "--configuration-public-key", kwargs["configuration_public_key_path"],
        "--configuration-trust-manifest", kwargs["configuration_trust_manifest_path"])
    from scripts import runtime_identity_acceptance_recovery_registry_pin_provenance_checkpoint as provenance_checkpoint_cli
    def provenance_checkpoint_command(*arguments):
        monkeypatch.setattr(sys, "argv", ["runtime_identity_acceptance_recovery_registry_pin_provenance_checkpoint.py", *map(str, arguments)])
        assert provenance_checkpoint_cli.main() == 0
    provenance_checkpoint = tmp_path / "recovery-pin-provenance.checkpoint.json"
    provenance_checkpoint_command("create", provenance_registry, "Platform Identity Owner",
        "--trust-manifest", kwargs["trust_manifest_path"], "--trust-manifest-sha256",
        hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(), "--output", provenance_checkpoint)
    provenance_checkpoint_signature = tmp_path / "recovery-pin-provenance.checkpoint.signature.json"
    provenance_checkpoint_command("sign", provenance_checkpoint, "--private-key", private_path,
                                  "--output", provenance_checkpoint_signature)
    provenance_checkpoint_command("verify", "--registry", provenance_registry,
        "--checkpoint", provenance_checkpoint, "--signature", provenance_checkpoint_signature,
        "--public-key", kwargs["public_key_path"], "--trust-manifest", kwargs["trust_manifest_path"],
        "--trust-manifest-sha256", hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest())
    provenance_runtime_pin = tmp_path / "recovery-pin-provenance.runtime-pin.json"
    provenance_checkpoint_command("pin-create", "--registry", provenance_registry,
        "--checkpoint", provenance_checkpoint, "--signature", provenance_checkpoint_signature,
        "--public-key", kwargs["public_key_path"], "--trust-manifest", kwargs["trust_manifest_path"],
        "--trust-manifest-sha256", hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        "--environment-id", ENVIRONMENT, "--pinned-by", "Recovery Custodian",
        "--approval-reference", "synthetic-provenance-checkpoint-review", "--output", provenance_runtime_pin)
    acceptance_pin = tmp_path / "runtime-identity-acceptances.pin.json"
    acceptance_pin.write_text(json.dumps(create_runtime_pin(
        acceptance_checkpoint_report, environment_id=ENVIRONMENT,
        pinned_by="Recovery Custodian", approval_reference=recovery_report["receipt_id"],
        valid_for_seconds=3600, recovery_report=recovery_report,
    )))
    acceptance_pin.chmod(0o600)
    from scripts import runtime_identity_acceptance_registry_checkpoint
    monkeypatch.setattr(runtime_identity_acceptance_registry_checkpoint, "_read_only_mount",
                        lambda *_args, **_kwargs: {"mountpoint": str(tmp_path), "filesystem_type": "testfs",
                                                   "mount_options": ["ro"], "super_options": ["ro"]})
    from scripts import verify_signer_rotation_workbench_mount
    monkeypatch.setattr(verify_signer_rotation_workbench_mount, "_read_only_mount",
                        lambda *_args, **_kwargs: {"mountpoint": str(tmp_path), "filesystem_type": "testfs",
                                                   "mount_options": ["ro"], "super_options": ["ro"]})
    from scripts import platform_owner_evidence_acceptance_checkpoint
    monkeypatch.setattr(platform_owner_evidence_acceptance_checkpoint, "_read_only_mount",
                        lambda *_args, **_kwargs: {"mountpoint": str(tmp_path), "filesystem_type": "testfs",
                                                   "mount_options": ["ro"], "super_options": ["ro"]})
    status_inputs = dict(
        deployment_identity_acknowledgement_receipt_path=kwargs["receipt_path"],
        deployment_identity_acknowledgement_signature_path=kwargs["signature_path"],
        deployment_identity_acknowledgement_public_key_path=kwargs["public_key_path"],
        deployment_identity_acknowledgement_trust_manifest_path=kwargs["trust_manifest_path"],
        deployment_identity_acknowledgement_registry_path=registry,
        runtime_identity_acceptance_registry_path=acceptance_registry,
        runtime_identity_acceptance_checkpoint_path=acceptance_checkpoint,
        runtime_identity_acceptance_checkpoint_signature_path=acceptance_checkpoint_signature,
        runtime_identity_acceptance_checkpoint_public_key_path=kwargs["public_key_path"],
        runtime_identity_acceptance_checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
        runtime_identity_acceptance_registry_pin_path=acceptance_pin,
        runtime_identity_acceptance_recovery_receipt_path=recovery_receipt_path,
        runtime_identity_acceptance_recovery_signature_path=recovery_signature_path,
        runtime_identity_acceptance_recovery_public_key_path=recovery_public_path,
        runtime_identity_acceptance_recovery_trust_manifest_path=recovery_trust_path,
        runtime_identity_acceptance_recovery_trust_manifest_sha256=recovery_trust_sha,
        runtime_identity_acceptance_recovery_registry_path=recovery_registry,
        runtime_identity_acceptance_recovery_registry_pin_path=recovery_registry_pin,
        runtime_identity_acceptance_recovery_provenance_receipt_path=runtime_recovery_pin_provenance_path,
        runtime_identity_acceptance_recovery_provenance_signature_path=runtime_recovery_pin_provenance_signature_path,
        runtime_identity_acceptance_recovery_provenance_public_key_path=kwargs["public_key_path"],
        runtime_identity_acceptance_recovery_provenance_trust_manifest_path=kwargs["trust_manifest_path"],
        runtime_identity_acceptance_recovery_provenance_configuration_signature_path=runtime_recovery_pin_configuration_signature_path,
        runtime_identity_acceptance_recovery_provenance_configuration_public_key_path=kwargs["configuration_public_key_path"],
        runtime_identity_acceptance_recovery_provenance_configuration_trust_manifest_path=kwargs["configuration_trust_manifest_path"],
        runtime_identity_acceptance_recovery_provenance_registry_path=provenance_registry,
        runtime_identity_acceptance_recovery_provenance_checkpoint_path=provenance_checkpoint,
        runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path=provenance_checkpoint_signature,
        runtime_identity_acceptance_recovery_provenance_checkpoint_public_key_path=kwargs["public_key_path"],
        runtime_identity_acceptance_recovery_provenance_checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
        runtime_identity_acceptance_recovery_provenance_runtime_pin_path=provenance_runtime_pin,
        runtime_identity_acceptance_recovery_checkpoint_path=recovery_checkpoint,
        runtime_identity_acceptance_recovery_checkpoint_signature_path=recovery_checkpoint_signature,
        runtime_identity_acceptance_recovery_checkpoint_public_key_path=kwargs["public_key_path"],
        runtime_identity_acceptance_recovery_checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
        deployment_identity_acknowledgement_checkpoint_path=checkpoint,
        deployment_identity_acknowledgement_checkpoint_signature_path=checkpoint_signature,
        deployment_identity_acknowledgement_checkpoint_public_key_path=kwargs["public_key_path"],
        deployment_identity_acknowledgement_previous_checkpoint_path=previous_checkpoint,
        deployment_identity_acknowledgement_previous_checkpoint_signature_path=previous_checkpoint_signature,
        deployment_identity_acknowledgement_previous_checkpoint_public_key_path=kwargs["public_key_path"],
        deployment_identity_acknowledgement_previous_trust_manifest_path=kwargs["trust_manifest_path"],
        deployment_identity_checkpoint_latest_anchor_receipt_path=anchor_path,
        deployment_identity_checkpoint_latest_anchor_signature_path=anchor_signature_path,
        deployment_identity_checkpoint_latest_anchor_public_key_path=anchor_public_path,
        deployment_identity_checkpoint_latest_anchor_trust_manifest_path=anchor_trust_path,
        deployment_identity_checkpoint_latest_anchor_trust_manifest_sha256=anchor_trust_sha,
        deployment_identity_checkpoint_previous_latest_anchor_receipt_path=previous_anchor_path,
        deployment_identity_checkpoint_previous_latest_anchor_signature_path=previous_anchor_signature_path,
        deployment_identity_checkpoint_previous_latest_anchor_public_key_path=anchor_public_path,
        deployment_identity_checkpoint_previous_latest_anchor_trust_manifest_path=anchor_trust_path,
        deployment_identity_checkpoint_pin_provenance_receipt_path=pin_provenance_path,
        deployment_identity_checkpoint_pin_provenance_signature_path=pin_provenance_signature_path,
        deployment_identity_checkpoint_pin_provenance_public_key_path=kwargs["public_key_path"],
        deployment_identity_checkpoint_pin_provenance_trust_manifest_path=kwargs["trust_manifest_path"],
        deployment_identity_checkpoint_pin_provenance_registry_path=pin_provenance_registry,
        deployment_identity_checkpoint_pin_provenance_configuration_signature_path=configuration_signature_path,
        deployment_identity_checkpoint_pin_provenance_configuration_public_key_path=kwargs["configuration_public_key_path"],
        deployment_identity_checkpoint_pin_provenance_configuration_trust_manifest_path=kwargs["configuration_trust_manifest_path"],
    )
    from scripts.build_platform_owner_evidence_packet import CATEGORIES, build_packet
    from scripts.platform_owner_evidence_acceptance import append_review, create_receipt, sign_receipt, verify_receipt
    from test_platform_owner_evidence_packet import _lifecycle_inputs, _write_evidence
    lifecycle_inputs = _lifecycle_inputs(tmp_path)
    evidence_files = []
    for category in CATEGORIES:
        evidence_path = tmp_path / f"platform-owner-{category}.json"
        _write_evidence(evidence_path, category, lifecycle_inputs)
        evidence_files.append((category, evidence_path))
    owner_packet_path = tmp_path / "platform-owner-evidence-packet.json"
    owner_packet_path.write_text(json.dumps(build_packet(packet_id="synthetic-platform-owner-packet",
        environment_id=ENVIRONMENT, prepared_by="synthetic test", evidence=evidence_files,
        lifecycle_reconciliation_inputs=lifecycle_inputs), sort_keys=True))
    owner_acceptance_receipt = tmp_path / "platform-owner-acceptance.json"
    owner_acceptance_receipt.write_text(json.dumps(create_receipt(
        acceptance_id="synthetic-platform-owner-acceptance", environment_id=ENVIRONMENT,
        packet_path=owner_packet_path, reviewer_id="Platform Identity Owner", decision="accept",
        rationale="synthetic test acceptance", expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace("+00:00", "Z")), sort_keys=True))
    owner_acceptance_signature = tmp_path / "platform-owner-acceptance.signature.json"
    owner_acceptance_signature.write_text(json.dumps(sign_receipt(owner_acceptance_receipt, private_path), sort_keys=True))
    owner_acceptance_trust_sha = hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest()
    owner_acceptance = verify_receipt(packet_path=owner_packet_path,
        receipt_path=owner_acceptance_receipt, signature_path=owner_acceptance_signature,
        public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=owner_acceptance_trust_sha, environment_id=ENVIRONMENT)
    owner_acceptance_registry = tmp_path / "platform-owner-acceptance.jsonl"
    append_review(owner_acceptance_registry, owner_acceptance)
    from scripts.decision_review_registry_checkpoint import create_checkpoint as create_review_checkpoint, sign_checkpoint as sign_review_checkpoint
    from scripts.platform_owner_evidence_acceptance_checkpoint import create_runtime_pin, verify_registry_checkpoint
    owner_checkpoint_trust_sha = hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest()
    owner_checkpoint_path = tmp_path / "platform-owner-acceptance.checkpoint.json"
    owner_checkpoint_path.write_text(json.dumps(create_review_checkpoint(
        owner_acceptance_registry, "Platform Identity Owner Successor",
        trust_manifest_path=kwargs["trust_manifest_path"], trust_manifest_sha256=owner_checkpoint_trust_sha), sort_keys=True))
    owner_checkpoint_signature = tmp_path / "platform-owner-acceptance.checkpoint.signature.json"
    owner_checkpoint_signature.write_text(json.dumps(sign_review_checkpoint(
        owner_checkpoint_path, kwargs["successor_private_key_path"]), sort_keys=True))
    owner_checkpoint_report = verify_registry_checkpoint(registry_path=owner_acceptance_registry,
        checkpoint_path=owner_checkpoint_path, signature_path=owner_checkpoint_signature,
        public_key_path=kwargs["successor_public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=owner_checkpoint_trust_sha, environment_id=ENVIRONMENT,
        acceptance_report=owner_acceptance)
    owner_runtime_pin = tmp_path / "platform-owner-acceptance.runtime-pin.json"
    owner_runtime_pin.write_text(json.dumps(create_runtime_pin(owner_checkpoint_report,
        environment_id=ENVIRONMENT, pinned_by="Synthetic Registry Custodian",
        approval_reference="synthetic-acceptance-checkpoint", valid_for_seconds=3600), sort_keys=True))
    owner_runtime_pin.chmod(0o600)
    status_inputs.update(
        platform_owner_evidence_packet_path=owner_packet_path,
        platform_owner_evidence_acceptance_receipt_path=owner_acceptance_receipt,
        platform_owner_evidence_acceptance_signature_path=owner_acceptance_signature,
        platform_owner_evidence_acceptance_public_key_path=kwargs["public_key_path"],
        platform_owner_evidence_acceptance_trust_manifest_path=kwargs["trust_manifest_path"],
        platform_owner_evidence_acceptance_trust_manifest_sha256=owner_acceptance_trust_sha,
        platform_owner_evidence_acceptance_registry_path=owner_acceptance_registry,
        platform_owner_evidence_acceptance_checkpoint_path=owner_checkpoint_path,
        platform_owner_evidence_acceptance_checkpoint_signature_path=owner_checkpoint_signature,
        platform_owner_evidence_acceptance_checkpoint_public_key_path=kwargs["successor_public_key_path"],
        platform_owner_evidence_acceptance_checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
        platform_owner_evidence_acceptance_checkpoint_trust_manifest_sha256=owner_checkpoint_trust_sha,
        platform_owner_evidence_acceptance_runtime_pin_path=owner_runtime_pin,
    )
    from scripts import platform_owner_acceptance_deployment_provenance as owner_deployment_origin
    origin_key = Ed25519PrivateKey.generate()
    origin_private = tmp_path / "deployment-origin.private.pem"
    origin_public = tmp_path / "deployment-origin.public.pem"
    origin_private.write_bytes(origin_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    origin_public.write_bytes(origin_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    origin_key_id = hashlib.sha256(origin_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    origin_trust = tmp_path / "deployment-origin.trust.json"
    origin_trust.write_text(json.dumps({"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-deployment-origin", "issued_at": "2020-01-01T00:00:00Z",
        "expires_at": "2099-01-01T00:00:00Z", "keys": [{"key_id": origin_key_id,
            "owner": "Deployment Custodian", "allowed_artifacts": [owner_deployment_origin.KIND],
            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
            "revoked": False}]}, sort_keys=True))
    origin_trust_sha = hashlib.sha256(origin_trust.read_bytes()).hexdigest()
    origin_receipt = tmp_path / "platform-owner-acceptance.deployment-provenance.json"
    origin_signature = tmp_path / "platform-owner-acceptance.deployment-provenance.signature.json"
    origin_pin = tmp_path / "platform-owner-acceptance.deployment-origin-pin.json"
    origin_registry = tmp_path / "platform-owner-acceptance.deployment-provenance.jsonl"
    origin_head = {"sequence": 0, "attestation_sha256": None,
        "checkpoint_path": None, "checkpoint_signature_path": None}

    def refresh_owner_origin():
        sequence = origin_head["sequence"] + 1
        from scripts.platform_owner_evidence_acceptance import reconcile_registry as reconcile_owner_registry
        owner_decision = reconcile_owner_registry(owner_acceptance_registry, environment_id=ENVIRONMENT)["head_decision"]
        decision = "revoke" if owner_decision == "revoke" else "authorize"
        receipt = owner_deployment_origin.create_attestation(
            reviewer_id="Deployment Custodian", environment_id=ENVIRONMENT,
            workload_identity="service://aetherstack/trial-api", deployment_revision="rev-test",
            checkpoint_trust_manifest_sha256=owner_checkpoint_trust_sha,
            decision=decision, sequence=sequence,
            supersedes_attestation_sha256=origin_head["attestation_sha256"],
            registry_path=owner_acceptance_registry, checkpoint_path=status_inputs["platform_owner_evidence_acceptance_checkpoint_path"],
            signature_path=status_inputs["platform_owner_evidence_acceptance_checkpoint_signature_path"],
            runtime_pin_path=status_inputs["platform_owner_evidence_acceptance_runtime_pin_path"],
            checkpoint_trust_manifest_path=kwargs["trust_manifest_path"])
        origin_receipt.write_text(json.dumps(receipt, sort_keys=True))
        origin_signature.write_text(json.dumps(owner_deployment_origin.sign_attestation(origin_receipt, origin_private), sort_keys=True))
        verified = owner_deployment_origin.verify_attestation(
            receipt_path=origin_receipt, signature_path=origin_signature, public_key_path=origin_public,
            trust_manifest_path=origin_trust, trust_manifest_sha256=origin_trust_sha,
            expected_environment_id=ENVIRONMENT, expected_workload_identity="service://aetherstack/trial-api",
            expected_deployment_revision="rev-test", checkpoint_trust_manifest_sha256=owner_checkpoint_trust_sha,
            registry_path=owner_acceptance_registry,
            checkpoint_path=status_inputs["platform_owner_evidence_acceptance_checkpoint_path"],
            checkpoint_signature_path=status_inputs["platform_owner_evidence_acceptance_checkpoint_signature_path"],
            runtime_pin_path=status_inputs["platform_owner_evidence_acceptance_runtime_pin_path"],
            checkpoint_trust_manifest_path=kwargs["trust_manifest_path"])
        owner_deployment_origin.append_review(origin_registry, verified)
        verified = owner_deployment_origin.verify_attestation(
            receipt_path=origin_receipt, signature_path=origin_signature, public_key_path=origin_public,
            trust_manifest_path=origin_trust, trust_manifest_sha256=origin_trust_sha,
            expected_environment_id=ENVIRONMENT, expected_workload_identity="service://aetherstack/trial-api",
            expected_deployment_revision="rev-test", checkpoint_trust_manifest_sha256=owner_checkpoint_trust_sha,
            registry_path=owner_acceptance_registry,
            checkpoint_path=status_inputs["platform_owner_evidence_acceptance_checkpoint_path"],
            checkpoint_signature_path=status_inputs["platform_owner_evidence_acceptance_checkpoint_signature_path"],
            runtime_pin_path=status_inputs["platform_owner_evidence_acceptance_runtime_pin_path"],
            checkpoint_trust_manifest_path=kwargs["trust_manifest_path"], provenance_registry_path=origin_registry)
        origin_head.update({"sequence": sequence, "attestation_sha256": verified["attestation_sha256"]})
        from scripts.decision_review_registry_checkpoint import create_checkpoint as create_origin_checkpoint, sign_checkpoint as sign_origin_checkpoint
        origin_checkpoint_path = tmp_path / f"platform-owner-deployment-provenance-{sequence}.checkpoint.json"
        origin_checkpoint_signature = tmp_path / f"platform-owner-deployment-provenance-{sequence}.checkpoint.signature.json"
        previous_checkpoint = None
        if origin_head["checkpoint_path"] is not None:
            previous_checkpoint = (origin_head["checkpoint_path"], origin_head["checkpoint_signature_path"],
                kwargs["successor_public_key_path"], kwargs["trust_manifest_path"], owner_checkpoint_trust_sha)
        origin_checkpoint_path.write_text(json.dumps(create_origin_checkpoint(
            origin_registry, "Platform Identity Owner Successor", trust_manifest_path=kwargs["trust_manifest_path"],
            trust_manifest_sha256=owner_checkpoint_trust_sha, previous=previous_checkpoint), sort_keys=True))
        origin_checkpoint_signature.write_text(json.dumps(sign_origin_checkpoint(
            origin_checkpoint_path, kwargs["successor_private_key_path"]), sort_keys=True))
        origin_checkpoint_report = owner_deployment_origin.verify_provenance_checkpoint(
            registry_path=origin_registry, checkpoint_path=origin_checkpoint_path,
            signature_path=origin_checkpoint_signature, public_key_path=kwargs["successor_public_key_path"],
            trust_manifest_path=kwargs["trust_manifest_path"], trust_manifest_sha256=owner_checkpoint_trust_sha,
            environment_id=ENVIRONMENT, provenance_report=verified)
        origin_head.update({"checkpoint_path": origin_checkpoint_path,
            "checkpoint_signature_path": origin_checkpoint_signature})
        origin_pin.write_text(json.dumps(owner_deployment_origin.create_runtime_pin(verified, origin_checkpoint_report,
            pinned_by="Synthetic deployment operator", approval_reference="synthetic owner deployment review"), sort_keys=True))
        origin_pin.chmod(0o600)
        status_inputs.update(
            platform_owner_acceptance_deployment_provenance_receipt_path=origin_receipt,
            platform_owner_acceptance_deployment_provenance_signature_path=origin_signature,
            platform_owner_acceptance_deployment_provenance_public_key_path=origin_public,
            platform_owner_acceptance_deployment_provenance_trust_manifest_path=origin_trust,
            platform_owner_acceptance_deployment_provenance_trust_manifest_sha256=origin_trust_sha,
            platform_owner_acceptance_deployment_provenance_registry_path=origin_registry,
            platform_owner_acceptance_deployment_provenance_checkpoint_path=origin_checkpoint_path,
            platform_owner_acceptance_deployment_provenance_checkpoint_signature_path=origin_checkpoint_signature,
            platform_owner_acceptance_deployment_provenance_checkpoint_public_key_path=kwargs["successor_public_key_path"],
            platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
            platform_owner_acceptance_deployment_provenance_checkpoint_trust_manifest_sha256=owner_checkpoint_trust_sha,
            platform_owner_acceptance_deployment_origin_pin_path=origin_pin)

    refresh_owner_origin()
    report = summarize(source, **status_inputs)
    acknowledgement = report["governance_gates"]["deployment_identity_configuration_acknowledgement"]
    assert report["governance_gates"]["data_rights_verified"] is False
    assert report["governance_gates"]["held_out_execution_authorized"] is False
    assert report["governance_gates"]["production_access_granted"] is False
    assert acknowledgement["status"] == "verified_current"
    assert acknowledgement["acknowledgement_current"] is True
    assert acknowledgement["runtime_identity_acceptance_receipt_sha256"] == "b" * 64
    assert acknowledgement["runtime_identity_acceptance_matches_current_head"] is True
    assert acknowledgement["runtime_identity_acceptance_checkpoint_status"] == "verified_current"
    assert acknowledgement["runtime_identity_acceptance_runtime_pin_status"] == "verified_read_only_current_head_pin"
    assert acknowledgement["runtime_identity_acceptance_registry_read_only_runtime_verified"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_status"] == "verified_pin_recovery_review"
    assert acknowledgement["runtime_identity_acceptance_recovery_reviewer_id"] == "Recovery Custodian"
    assert acknowledgement["runtime_identity_acceptance_recovery_reason"] == "lost"
    assert acknowledgement["runtime_identity_acceptance_recovery_registry_status"] == "verified_current"
    assert acknowledgement["runtime_identity_acceptance_recovery_registry_pin_status"] == "verified_read_only_current_head_pin"
    assert acknowledgement["runtime_identity_acceptance_recovery_registry_read_only_runtime_verified"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_checkpoint_read_only_runtime_verified"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_checkpoint_signature_read_only_runtime_verified"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_registry_pin_origin_independently_authenticated"] is False
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_status"] == "verified"
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_reviewer_id"] == "Platform Identity Owner"
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_configuration_authority_owner"] == "Independent Runtime Config Authority"
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_deployment_binding_verified"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_configuration_signature_verified"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_origin_independently_authenticated"] is False
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_registry_status"] == "verified_current"
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_registry_head_decision"] == "authorize"
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_registry_head_current"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_runtime_pin_status"] == "verified_read_only_current_head_pin"
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_runtime_pin_read_only_verified"] is True
    assert acknowledgement["runtime_identity_acceptance_recovery_provenance_runtime_pin_origin_independently_authenticated"] is False
    assert acknowledgement["platform_owner_evidence_acceptance_status"] == "accepted_current"
    assert acknowledgement["platform_owner_evidence_acceptance_decision"] == "accept"
    assert acknowledgement["platform_owner_evidence_acceptance_current_head"] is True
    assert acknowledgement["platform_owner_evidence_acceptance_origin_independently_authenticated"] is False
    assert acknowledgement["platform_owner_evidence_acceptance_registry_checkpoint_status"] == "verified_current"
    assert acknowledgement["platform_owner_evidence_acceptance_runtime_pin_status"] == "verified_read_only_current_head_pin"
    assert acknowledgement["platform_owner_evidence_acceptance_runtime_pin_read_only_verified"] is True
    assert acknowledgement["platform_owner_acceptance_deployment_provenance_status"] == "verified_read_only_current_origin_pin"
    assert acknowledgement["platform_owner_acceptance_deployment_origin_read_only_verified"] is True
    assert acknowledgement["platform_owner_acceptance_deployment_origin_independently_authenticated"] is False
    assert acknowledgement["platform_owner_acceptance_deployment_provenance_registry_sequence"] == 1
    assert acknowledgement["platform_owner_acceptance_deployment_provenance_decision"] == "authorize"
    assert acknowledgement["platform_owner_acceptance_deployment_provenance_current_head"] is True
    assert acknowledgement["platform_owner_acceptance_deployment_provenance_registry_read_only_verified"] is True
    assert acknowledgement["platform_owner_acceptance_deployment_provenance_registry_mountpoint"] == str(tmp_path)
    owner_pin_value = json.loads(owner_runtime_pin.read_text())
    owner_runtime_pin.write_text(json.dumps(owner_pin_value | {"packet_sha256": "0" * 64}))
    with pytest.raises(ValueError, match="platform_owner_acceptance_runtime_pin_does_not_match_current_head"):
        summarize(source, **status_inputs)
    owner_runtime_pin.write_text(json.dumps(owner_pin_value))
    pin_value = json.loads(provenance_runtime_pin.read_text())
    provenance_runtime_pin.write_text(json.dumps(pin_value | {"registry_sha256": "0" * 64}))
    with pytest.raises(ValueError, match="provenance_runtime_pin_does_not_match_checkpointed_current_head"):
        summarize(source, **status_inputs)
    provenance_runtime_pin.write_text(json.dumps(pin_value))
    owner_revoke_receipt = tmp_path / "platform-owner-revocation.json"
    owner_revoke_receipt.write_text(json.dumps(create_receipt(
        acceptance_id="synthetic-platform-owner-revocation", environment_id=ENVIRONMENT,
        packet_path=owner_packet_path, reviewer_id="Platform Identity Owner", decision="revoke",
        rationale="synthetic test revocation", expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        sequence=2, supersedes_receipt_sha256=owner_acceptance["receipt_sha256"]), sort_keys=True))
    owner_revoke_signature = tmp_path / "platform-owner-revocation.signature.json"
    owner_revoke_signature.write_text(json.dumps(sign_receipt(owner_revoke_receipt, private_path), sort_keys=True))
    owner_revoke = verify_receipt(packet_path=owner_packet_path, receipt_path=owner_revoke_receipt,
        signature_path=owner_revoke_signature, public_key_path=kwargs["public_key_path"],
        trust_manifest_path=kwargs["trust_manifest_path"], trust_manifest_sha256=owner_acceptance_trust_sha,
        environment_id=ENVIRONMENT)
    append_review(owner_acceptance_registry, owner_revoke)
    revoked_owner_checkpoint_path = tmp_path / "platform-owner-acceptance-revoked.checkpoint.json"
    revoked_owner_checkpoint_path.write_text(json.dumps(create_review_checkpoint(
        owner_acceptance_registry, "Platform Identity Owner Successor",
        trust_manifest_path=kwargs["trust_manifest_path"], trust_manifest_sha256=owner_checkpoint_trust_sha,
        previous=(owner_checkpoint_path, owner_checkpoint_signature, kwargs["successor_public_key_path"],
                  kwargs["trust_manifest_path"], owner_checkpoint_trust_sha)), sort_keys=True))
    revoked_owner_checkpoint_signature = tmp_path / "platform-owner-acceptance-revoked.checkpoint.signature.json"
    revoked_owner_checkpoint_signature.write_text(json.dumps(sign_review_checkpoint(
        revoked_owner_checkpoint_path, kwargs["successor_private_key_path"]), sort_keys=True))
    revoked_owner_checkpoint_report = verify_registry_checkpoint(registry_path=owner_acceptance_registry,
        checkpoint_path=revoked_owner_checkpoint_path, signature_path=revoked_owner_checkpoint_signature,
        public_key_path=kwargs["successor_public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=owner_checkpoint_trust_sha, environment_id=ENVIRONMENT)
    revoked_owner_runtime_pin = tmp_path / "platform-owner-acceptance-revoked.runtime-pin.json"
    revoked_owner_runtime_pin.write_text(json.dumps(create_runtime_pin(revoked_owner_checkpoint_report,
        environment_id=ENVIRONMENT, pinned_by="Synthetic Registry Custodian",
        approval_reference="synthetic-revocation-checkpoint", valid_for_seconds=3600), sort_keys=True))
    revoked_owner_runtime_pin.chmod(0o600)
    status_inputs["platform_owner_evidence_acceptance_checkpoint_path"] = revoked_owner_checkpoint_path
    status_inputs["platform_owner_evidence_acceptance_checkpoint_signature_path"] = revoked_owner_checkpoint_signature
    status_inputs["platform_owner_evidence_acceptance_runtime_pin_path"] = revoked_owner_runtime_pin
    status_inputs["platform_owner_evidence_acceptance_receipt_path"] = owner_revoke_receipt
    status_inputs["platform_owner_evidence_acceptance_signature_path"] = owner_revoke_signature
    refresh_owner_origin()
    revoked_owner_report = summarize(source, **status_inputs)
    revoked_owner = revoked_owner_report["governance_gates"]["deployment_identity_configuration_acknowledgement"]
    assert revoked_owner["platform_owner_evidence_acceptance_status"] == "revoked_current"
    assert revoked_owner["platform_owner_evidence_acceptance_decision"] == "revoke"
    assert revoked_owner["platform_owner_acceptance_deployment_provenance_decision"] == "revoke"
    assert revoked_owner["platform_owner_acceptance_deployment_provenance_registry_sequence"] == 2
    assert revoked_owner["platform_owner_acceptance_deployment_provenance_registry_read_only_verified"] is True
    status_inputs["platform_owner_evidence_acceptance_receipt_path"] = owner_acceptance_receipt
    status_inputs["platform_owner_evidence_acceptance_signature_path"] = owner_acceptance_signature
    stale_owner_report = summarize(source, **status_inputs)
    assert stale_owner_report["governance_gates"]["deployment_identity_configuration_acknowledgement"]["platform_owner_evidence_acceptance_status"] == "stale"
    status_inputs["platform_owner_evidence_acceptance_receipt_path"] = owner_revoke_receipt
    status_inputs["platform_owner_evidence_acceptance_signature_path"] = owner_revoke_signature
    revoked_receipt = tmp_path / "recovery-pin-provenance-revoked.json"
    revoked_signature = tmp_path / "recovery-pin-provenance-revoked.signature.json"
    revoked_configuration_signature = tmp_path / "recovery-pin-provenance-revoked.configuration.signature.json"
    provenance_command("create", *provenance_args, "--receipt-id", "synthetic-recovery-pin-provenance-revoked",
        "--reviewer-id", "Platform Identity Owner Successor", "--deployment-system", "synthetic-test-deployer",
        "--decision", "revoke", "--provenance-registry", provenance_registry,
        "--output", revoked_receipt)
    provenance_command("sign", revoked_receipt, "--private-key", kwargs["successor_private_key_path"],
        "--output", revoked_signature)
    provenance_command("sign-configuration", revoked_receipt,
        "--private-key", kwargs["configuration_private_key_path"],
        "--output", revoked_configuration_signature)
    provenance_command("index", *provenance_args, "--provenance-registry", provenance_registry,
        "--receipt", revoked_receipt, "--signature", revoked_signature,
        "--public-key", kwargs["successor_public_key_path"], "--trust-manifest", kwargs["trust_manifest_path"],
        "--configuration-signature", revoked_configuration_signature,
        "--configuration-public-key", kwargs["configuration_public_key_path"],
        "--configuration-trust-manifest", kwargs["configuration_trust_manifest_path"])
    revoked_provenance_checkpoint = tmp_path / "recovery-pin-provenance-revoked.checkpoint.json"
    provenance_checkpoint_command("create", provenance_registry, "Platform Identity Owner",
        "--trust-manifest", kwargs["trust_manifest_path"], "--trust-manifest-sha256",
        hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        "--previous-checkpoint", provenance_checkpoint, "--previous-signature", provenance_checkpoint_signature,
        "--previous-public-key", kwargs["public_key_path"], "--previous-trust-manifest", kwargs["trust_manifest_path"],
        "--output", revoked_provenance_checkpoint)
    revoked_provenance_checkpoint_signature = tmp_path / "recovery-pin-provenance-revoked.checkpoint.signature.json"
    provenance_checkpoint_command("sign", revoked_provenance_checkpoint, "--private-key", private_path,
                                  "--output", revoked_provenance_checkpoint_signature)
    provenance_checkpoint_command("verify", "--registry", provenance_registry,
        "--checkpoint", revoked_provenance_checkpoint, "--signature", revoked_provenance_checkpoint_signature,
        "--public-key", kwargs["public_key_path"], "--trust-manifest", kwargs["trust_manifest_path"],
        "--trust-manifest-sha256", hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        "--previous-checkpoint", provenance_checkpoint, "--previous-signature", provenance_checkpoint_signature,
        "--previous-public-key", kwargs["public_key_path"], "--previous-trust-manifest", kwargs["trust_manifest_path"])
    status_inputs["runtime_identity_acceptance_recovery_provenance_checkpoint_path"] = revoked_provenance_checkpoint
    status_inputs["runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path"] = revoked_provenance_checkpoint_signature
    with pytest.raises(ValueError, match="runtime_identity_acceptance_recovery_provenance_is_not_current_authorized_head"):
        summarize(source, **status_inputs)
    status_inputs["runtime_identity_acceptance_recovery_provenance_checkpoint_path"] = provenance_checkpoint
    status_inputs["runtime_identity_acceptance_recovery_provenance_checkpoint_signature_path"] = provenance_checkpoint_signature
    from scripts.runtime_identity_acceptance_pin_recovery_registry_checkpoint import verify_recovery_registry_pin
    with pytest.raises(ValueError, match="recovery_registry_runtime_pin_does_not_match_current_head"):
        verify_recovery_registry_pin(
            recovery_registry_pin, recovery_registry, recovery_checkpoint, recovery_checkpoint_signature,
            recovery_checkpoint_report | {"recovery_review_sequence": 99}, environment_id=ENVIRONMENT,
        )
    assert acknowledgement["runtime_identity_acceptance_recovery_head_decision"] == "authorize"
    assert acknowledgement["runtime_identity_acceptance_recovery_head_reviewer_id"] == "Recovery Custodian"
    assert acknowledgement["runtime_identity_acceptance_recovery_head_expires_at"] == recovery_report["expires_at"]
    assert acknowledgement["runtime_identity_acceptance_recovery_head_status"] == "current"
    assert acknowledgement["runtime_identity_acceptance_recovery_checkpoint_sequence"] == 1
    indexed_ack = json.loads(registry.read_text().splitlines()[0])
    assert indexed_ack["subject"]["runtime_identity_acceptance_receipt_sha256"] == "b" * 64
    assert acknowledgement["independent_origin_review_completed"] is False
    assert acknowledgement["registry_status"] == "indexed_current"
    assert acknowledgement["registry_checkpoint_verified"] is True
    assert acknowledgement["checkpoint_status"] == "verified_current_prefix"
    assert acknowledgement["checkpoint_succession_status"] == "verified_successor"
    assert acknowledgement["previous_checkpoint_sequence"] == 1
    assert acknowledgement["acknowledgement_checkpoint_covered"] is True
    assert acknowledgement["checkpoint_entry_count"] == 1
    assert acknowledgement["latest_checkpoint_anchor_status"] == "verified_current"
    assert acknowledgement["latest_checkpoint_anchor_sequence"] == 2
    assert acknowledgement["latest_checkpoint_anchor_succession_status"] == "verified_successor"
    assert acknowledgement["previous_latest_checkpoint_anchor_sequence"] == 1
    assert acknowledgement["latest_checkpoint_claim_authenticated"] is True
    assert acknowledgement["latest_checkpoint_anchor_origin_independently_verified"] is False
    assert acknowledgement["latest_checkpoint_anchor_pin_status"] == "verified_read_only_runtime_pin"
    assert acknowledgement["latest_checkpoint_anchor_pin_origin_independently_verified"] is False
    assert acknowledgement["latest_checkpoint_pin_provenance_status"] == "verified"
    assert acknowledgement["latest_checkpoint_pin_provenance_reviewer_id"] == "Platform Identity Owner"
    assert acknowledgement["latest_checkpoint_pin_provenance_registry_sequence"] == 1
    assert acknowledgement["latest_checkpoint_pin_provenance_registry_read_only_runtime_verified"] is True
    assert acknowledgement["latest_checkpoint_pin_provenance_source_configuration_verified"] is True
    assert acknowledgement["latest_checkpoint_pin_provenance_configuration_authority_owner"] == "Independent Runtime Config Authority"
    assert acknowledgement["latest_checkpoint_pin_provenance_configuration_policy_rotation_count"] == 0
    assert acknowledgement["latest_checkpoint_pin_provenance_configuration_authority_origin_independently_verified"] is False
    assert acknowledgement["latest_checkpoint_pin_provenance_registry_path"] == str(pin_provenance_registry)
    assert acknowledgement["latest_checkpoint_pin_provenance_head_pin_origin_independently_verified"] is False
    assert acknowledgement["latest_checkpoint_pin_provenance_origin_independently_verified"] is False

    def create_and_index_recovery_review(sequence, decision):
        reviewer = f"Recovery Reviewer {sequence}"
        reviewer_key = Ed25519PrivateKey.generate()
        reviewer_private = tmp_path / f"recovery-reviewer-{sequence}.pem"
        reviewer_private.write_bytes(reviewer_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ))
        reviewer_public = tmp_path / f"recovery-reviewer-{sequence}.pub.pem"
        reviewer_public.write_bytes(reviewer_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
        ))
        reviewer_der = reviewer_key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        reviewer_trust = {
            "schema": "aetherstack.trial-readiness-trust-manifest/1",
            "manifest_id": f"synthetic-recovery-reviewer-policy-{sequence}",
            "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
            "keys": [{"key_id": hashlib.sha256(reviewer_der).hexdigest(), "owner": reviewer,
                      "allowed_artifacts": ["runtime_identity_acceptance_pin_recovery"],
                      "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
                      "revoked": False}],
        }
        reviewer_trust_path = tmp_path / f"recovery-reviewer-{sequence}-trust.json"
        reviewer_trust_path.write_text(json.dumps(reviewer_trust, sort_keys=True))
        reviewer_trust_sha = hashlib.sha256(reviewer_trust_path.read_bytes()).hexdigest()
        next_receipt = tmp_path / f"recovery-review-{sequence}.json"
        next_signature = tmp_path / f"recovery-review-{sequence}.signature.json"
        recovery_command(
            "create", *checkpoint_args, "--recovery-registry", recovery_registry,
            "--receipt-id", f"synthetic-status-recovery-{sequence}", "--reviewer-id", reviewer,
            "--reason", "lost", "--decision", decision, "--rationale", "Synthetic CLI recovery review.",
            "--recovery-trust-manifest-sha256", reviewer_trust_sha,
            "--expires-at", (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace("+00:00", "Z"),
            "--output", next_receipt,
        )
        recovery_command("sign", next_receipt, "--private-key", reviewer_private, "--output", next_signature)
        recovery_command(
            "index", *checkpoint_args, "--recovery-registry", recovery_registry,
            "--receipt", next_receipt, "--recovery-signature", next_signature,
            "--recovery-public-key", reviewer_public, "--recovery-trust-manifest", reviewer_trust_path,
            "--recovery-trust-manifest-sha256", reviewer_trust_sha,
        )
        return next_receipt, next_signature, reviewer_public, reviewer_trust_path, reviewer_trust_sha

    recovery_checkpoint_one = recovery_checkpoint
    recovery_signature_one = recovery_checkpoint_signature
    recovery_checkpoint_two = recovery_checkpoint_one
    revocation_artifacts = None
    for sequence, decision in ((2, "revoke"), (3, "authorize")):
        artifacts = create_and_index_recovery_review(sequence, decision)
        previous_cp, previous_sig = recovery_checkpoint_two, recovery_signature_one
        recovery_checkpoint_two = tmp_path / f"acceptance-pin-recovery-checkpoint-{sequence}.json"
        recovery_checkpoint_two.write_text(json.dumps(create_checkpoint(
            recovery_registry, "Platform Identity Owner",
            trust_manifest_path=kwargs["trust_manifest_path"],
            trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
            previous=(previous_cp, previous_sig, kwargs["public_key_path"],
                      kwargs["trust_manifest_path"],
                      hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest()),
        )))
        recovery_signature_one = tmp_path / f"acceptance-pin-recovery-checkpoint-{sequence}.signature.json"
        recovery_signature_one.write_text(json.dumps(sign_checkpoint(recovery_checkpoint_two, private_path)))
        status_inputs["runtime_identity_acceptance_recovery_checkpoint_path"] = recovery_checkpoint_two
        status_inputs["runtime_identity_acceptance_recovery_checkpoint_signature_path"] = recovery_signature_one
        if sequence == 2:
            revocation_artifacts = artifacts
            (status_inputs["runtime_identity_acceptance_recovery_receipt_path"],
             status_inputs["runtime_identity_acceptance_recovery_signature_path"],
             status_inputs["runtime_identity_acceptance_recovery_public_key_path"],
             status_inputs["runtime_identity_acceptance_recovery_trust_manifest_path"],
             status_inputs["runtime_identity_acceptance_recovery_trust_manifest_sha256"]) = artifacts
            with pytest.raises(ValueError, match="runtime_identity_acceptance_recovery_is_not_current_authorized_head"):
                summarize(source, **status_inputs)
        else:
            with pytest.raises(ValueError, match="runtime_identity_acceptance_recovery_is_not_current_authorized_head"):
                summarize(source, **status_inputs)

    status_inputs["runtime_identity_acceptance_recovery_checkpoint_path"] = tmp_path / "acceptance-pin-recovery-checkpoint-2.json"
    status_inputs["runtime_identity_acceptance_recovery_checkpoint_signature_path"] = tmp_path / "acceptance-pin-recovery-checkpoint-2.signature.json"
    with pytest.raises(ValueError, match="pin_recovery_checkpoint_does_not_cover_current_registry"):
        summarize(source, **status_inputs)

    from scripts.deployment_identity_checkpoint_pin_provenance import verify_attestation
    from scripts import deployment_identity_checkpoint_pin_provenance_head_pin
    monkeypatch.setattr(deployment_identity_checkpoint_pin_provenance_head_pin, "_read_only_mount",
                        lambda path, *_args, **_kwargs: {"mountpoint": "/unexpected/mount", "filesystem_type": "testfs",
                                                          "mount_options": ["ro"], "super_options": ["ro"]})
    with pytest.raises(ValueError, match="deployment_pin_provenance_source_configuration_mismatch"):
        verify_attestation(
            receipt_path=pin_provenance_path, signature_path=pin_provenance_signature_path,
            public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
            pin_file_path=pin_path, runtime_identity=kwargs["runtime_identity"],
            expected_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
            provenance_registry_path=pin_provenance_registry,
            configuration_signature_path=configuration_signature_path,
            configuration_public_key_path=kwargs["configuration_public_key_path"],
            configuration_trust_manifest_path=kwargs["configuration_trust_manifest_path"],
        )
    monkeypatch.setattr(deployment_identity_checkpoint_pin_provenance_head_pin, "_read_only_mount",
                        lambda *_args, **_kwargs: {"mountpoint": str(head_pin_path.parent), "filesystem_type": "testfs",
                                                   "mount_options": ["ro"], "super_options": ["ro"]})
    revoked_policy = json.loads(kwargs["configuration_trust_manifest_path"].read_text())
    revoked_policy["keys"][0]["revoked"] = True
    revoked_policy_path = tmp_path / "runtime-source-configuration-trust-revoked.json"
    revoked_policy_path.write_text(json.dumps(revoked_policy, sort_keys=True))
    revoked_runtime_identity = type(kwargs["runtime_identity"])(
        **{**vars(kwargs["runtime_identity"]),
           "runtime_source_configuration_trust_manifest_sha256": hashlib.sha256(revoked_policy_path.read_bytes()).hexdigest()},
    )
    with pytest.raises(ValueError, match="signing key is revoked by the trust manifest"):
        verify_attestation(
            receipt_path=pin_provenance_path, signature_path=pin_provenance_signature_path,
            public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
            pin_file_path=pin_path, runtime_identity=revoked_runtime_identity,
            expected_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
            provenance_registry_path=pin_provenance_registry,
            configuration_signature_path=configuration_signature_path,
            configuration_public_key_path=kwargs["configuration_public_key_path"],
            configuration_trust_manifest_path=revoked_policy_path,
        )
    from scripts.deployment_identity_checkpoint_pin_provenance import sign_configuration_attestation
    successor_key = Ed25519PrivateKey.generate()
    successor_der = successor_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    successor_key_id = hashlib.sha256(successor_der).hexdigest()
    successor_policy = json.loads(kwargs["configuration_trust_manifest_path"].read_text())
    successor_policy["manifest_id"] = "synthetic-runtime-source-config-policy-successor"
    successor_policy["keys"][0]["revoked"] = True
    successor_policy["keys"].append({
        "key_id": successor_key_id, "owner": "Successor Runtime Config Authority",
        "allowed_artifacts": ["deployment_identity_runtime_source_configuration", "runtime_identity_acceptance_recovery_registry_pin_configuration"],
        "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False,
    })
    successor_policy_path = tmp_path / "runtime-source-configuration-trust-successor.json"
    successor_policy_path.write_text(json.dumps(successor_policy, sort_keys=True))
    successor_private_path = tmp_path / "runtime-config-authority-successor.pem"
    successor_private_path.write_bytes(successor_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    successor_public_path = tmp_path / "runtime-config-authority-successor-public.pem"
    successor_public_path.write_bytes(successor_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    # Renew the owner attestation with sequence linkage, then index the successor signature and policy digest.
    from scripts.deployment_identity_checkpoint_pin_provenance import create_attestation, sign_attestation, verify_attestation_signature, verify_configuration_signature
    current_receipt = json.loads(pin_provenance_path.read_text())
    successor_receipt_path = tmp_path / "latest-anchor-pin-provenance-successor.json"
    successor_receipt_path.write_text(json.dumps(create_attestation(
        attestation_id="synthetic-deployment-pin-review-successor", reviewer_id=current_receipt["reviewer_id"],
        deployment_system=current_receipt["deployment_system"], anchor_sequence=current_receipt["anchor_sequence"],
        anchor_receipt_sha256=current_receipt["anchor_receipt_sha256"], pin_file_sha256=current_receipt["pin_file_sha256"],
        mountpoint=current_receipt["mountpoint"], workload_identity=current_receipt["workload_identity"],
        deployment_revision=current_receipt["deployment_revision"],
        deployment_trust_manifest_sha256=current_receipt["deployment_trust_manifest_sha256"],
        valid_for_seconds=86400, provenance_registry_path=current_receipt["provenance_registry_path"],
        provenance_registry_mountpoint=current_receipt["provenance_registry_mountpoint"],
        provenance_head_pin_path=current_receipt["provenance_head_pin_path"],
        provenance_head_pin_mountpoint=current_receipt["provenance_head_pin_mountpoint"],
        sequence=2, supersedes_attestation_sha256=current_receipt["attestation_sha256"],
    ), sort_keys=True))
    successor_owner_signature_path = tmp_path / "latest-anchor-pin-provenance-successor.signature.json"
    successor_owner_signature_path.write_text(json.dumps(sign_attestation(successor_receipt_path, private_path), sort_keys=True))
    successor_signature_path = tmp_path / "latest-anchor-pin-provenance.successor-configuration-signature.json"
    successor_signature_path.write_text(json.dumps(sign_configuration_attestation(successor_receipt_path, successor_private_path), sort_keys=True))
    successor_identity = type(kwargs["runtime_identity"])(
        **{**vars(kwargs["runtime_identity"]),
           "runtime_source_configuration_trust_manifest_sha256": hashlib.sha256(successor_policy_path.read_bytes()).hexdigest()},
    )
    successor_owner_verification = verify_attestation_signature(
        receipt_path=successor_receipt_path, signature_path=successor_owner_signature_path,
        public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
        expected_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
    )
    successor_owner_verification.update(verify_configuration_signature(
        receipt_path=successor_receipt_path, signature_path=successor_signature_path,
        public_key_path=successor_public_path, trust_manifest_path=successor_policy_path,
        expected_trust_manifest_sha256=successor_identity.runtime_source_configuration_trust_manifest_sha256,
        owner_key_id=successor_owner_verification["key_id"], owner_reviewer_id=successor_owner_verification["reviewer_id"],
    ))
    append_attestation(pin_provenance_registry, successor_owner_verification)
    from scripts.deployment_identity_checkpoint_pin_provenance_head_pin import create_head_pin
    head_pin_path.write_text(json.dumps(create_head_pin(
        pin_provenance_registry, pinned_by="Synthetic Runtime Operator",
        approval_reference="change://synthetic/config-authority-rotation", valid_for_seconds=3600,
    ), sort_keys=True))
    successor_verification = verify_attestation(
        receipt_path=successor_receipt_path, signature_path=successor_owner_signature_path,
        public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
        pin_file_path=pin_path, runtime_identity=successor_identity,
        expected_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
        provenance_registry_path=pin_provenance_registry,
        configuration_signature_path=successor_signature_path,
        configuration_public_key_path=successor_public_path,
        configuration_trust_manifest_path=successor_policy_path,
    )
    assert successor_verification["configuration_authority_owner"] == "Successor Runtime Config Authority"
    assert successor_verification["registry_sequence"] == 2
    assert successor_verification["configuration_policy_rotation_count"] == 1
    mismatched_config_pin = type(kwargs["runtime_identity"])(
        **{**vars(kwargs["runtime_identity"]), "runtime_source_configuration_trust_manifest_sha256": "d" * 64},
    )
    with pytest.raises(ValueError, match="trust-manifest SHA-256 does not match"):
        verify_attestation(
            receipt_path=pin_provenance_path, signature_path=pin_provenance_signature_path,
            public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
            pin_file_path=pin_path, runtime_identity=mismatched_config_pin,
            expected_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
            provenance_registry_path=pin_provenance_registry,
            configuration_signature_path=configuration_signature_path,
            configuration_public_key_path=kwargs["configuration_public_key_path"],
            configuration_trust_manifest_path=kwargs["configuration_trust_manifest_path"],
        )
    mismatched_identity = type(kwargs["runtime_identity"])(
        **{**vars(kwargs["runtime_identity"]), "deployment_revision": "different-revision"},
    )
    with pytest.raises(ValueError, match="deployment_pin_provenance_runtime_identity_mismatch"):
        verify_attestation(
            receipt_path=pin_provenance_path, signature_path=pin_provenance_signature_path,
            public_key_path=kwargs["public_key_path"], trust_manifest_path=kwargs["trust_manifest_path"],
            pin_file_path=pin_path, runtime_identity=mismatched_identity,
            expected_trust_manifest_sha256=kwargs["runtime_identity"].deployment_trust_manifest_sha256,
            provenance_registry_path=pin_provenance_registry,
            configuration_signature_path=configuration_signature_path,
            configuration_public_key_path=kwargs["configuration_public_key_path"],
            configuration_trust_manifest_path=kwargs["configuration_trust_manifest_path"],
        )
    assert acknowledgement["external_storage_independently_observed"] is False
    assert report["governance_gates"]["production_access_granted"] is False
    from scripts.verify_latest_checkpoint_anchor_runtime_pin import verify_pin_file
    with pytest.raises(ValueError, match="latest_anchor_runtime_pin_does_not_match_current_anchor"):
        verify_pin_file(pin_path, anchor_sequence=1, anchor_receipt_sha256=json.loads(anchor_path.read_text())["receipt_sha256"])
    from scripts.deployment_identity_checkpoint_latest_anchor import verify_anchor
    with pytest.raises(ValueError, match="latest_checkpoint_anchor_does_not_bind_supplied_checkpoint"):
        verify_anchor(
            anchor_path, anchor_signature_path, anchor_public_path, anchor_trust_path, anchor_trust_sha,
            checkpoint_path=previous_checkpoint, checkpoint_signature_path=previous_checkpoint_signature,
            checkpoint_public_key_path=kwargs["public_key_path"], registry_path=registry,
            checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
            checkpoint_trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        )
    alternate_anchor = tmp_path / "alternate-previous-anchor.json"
    alternate_anchor.write_text(json.dumps(create_anchor(
        previous_checkpoint, anchor_id="synthetic-alternate-anchor",
        custodian_id="Synthetic Checkpoint Custodian", anchor_reference="external-audit://synthetic/alternate",
        valid_for_seconds=3600,
    ), sort_keys=True))
    alternate_anchor_signature = tmp_path / "alternate-previous-anchor.signature.json"
    alternate_anchor_signature.write_text(json.dumps(sign_anchor(alternate_anchor, anchor_private_path), sort_keys=True))
    with pytest.raises(ValueError, match="latest_checkpoint_anchor_hash_link_invalid"):
        verify_anchor(
            anchor_path, anchor_signature_path, anchor_public_path, anchor_trust_path, anchor_trust_sha,
            checkpoint_path=checkpoint, checkpoint_signature_path=checkpoint_signature,
            checkpoint_public_key_path=kwargs["public_key_path"], registry_path=registry,
            checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
            checkpoint_trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
            previous_anchor_receipt_path=alternate_anchor,
            previous_anchor_signature_path=alternate_anchor_signature,
            previous_anchor_public_key_path=anchor_public_path,
            previous_anchor_trust_manifest_path=anchor_trust_path,
            previous_checkpoint_path=previous_checkpoint,
            previous_checkpoint_signature_path=previous_checkpoint_signature,
            previous_checkpoint_public_key_path=kwargs["public_key_path"],
            previous_checkpoint_trust_manifest_path=kwargs["trust_manifest_path"],
            previous_checkpoint_trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        )

    custodian_key = Ed25519PrivateKey.generate()
    custodian_der = custodian_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    custodian_id = hashlib.sha256(custodian_der).hexdigest()
    custodian_private_path = tmp_path / "retention-custodian.pem"
    custodian_private_path.write_bytes(custodian_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    custodian_public_path = tmp_path / "retention-custodian-public.pem"
    custodian_public_path.write_bytes(custodian_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    custodian_trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-retention-custodian-policy",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": custodian_id, "owner": "Synthetic Audit Custodian",
                  "allowed_artifacts": ["decision_review_checkpoint_retention_receipt"],
                  "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
                  "revoked": False}],
    }
    custodian_trust_path = tmp_path / "retention-custodian-trust.json"
    custodian_trust_path.write_text(json.dumps(custodian_trust, sort_keys=True))
    custodian_trust_sha = hashlib.sha256(custodian_trust_path.read_bytes()).hexdigest()

    def retention_artifacts(prefix: str, cp: Path, cp_sig: Path):
        checkpoint_value = json.loads(cp.read_text())
        receipt = {
            "schema": "aetherstack.decision-review-checkpoint-retention-receipt/1",
            "receipt_id": f"retention-{prefix}", "custodian_id": "Synthetic Audit Custodian",
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "retention_until": "2099-01-01T00:00:00Z",
            "retention_reference": f"archive://synthetic/{prefix}",
            "checkpoint_sha256": checkpoint_value["checkpoint_sha256"],
            "checkpoint_signature_sha256": hashlib.sha256(cp_sig.read_bytes()).hexdigest(),
            "registry_sha256": checkpoint_value["registry_sha256"],
            "entry_count": checkpoint_value["entry_count"], "event": "retained",
        }
        receipt["receipt_sha256"] = canonical_digest(receipt)
        kind = "decision_review_checkpoint_retention_receipt"
        message = f"aetherstack-external-governance-receipt-v1\0{kind}\0{receipt['receipt_sha256']}".encode()
        envelope = {
            "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": kind, "artifact_sha256": receipt["receipt_sha256"],
            "key_id": custodian_id, "signature_base64": base64.b64encode(custodian_key.sign(message)).decode(),
        }
        receipt_path = tmp_path / f"retention-{prefix}.json"
        signature_path = tmp_path / f"retention-{prefix}.signature.json"
        receipt_path.write_text(json.dumps(receipt, sort_keys=True))
        signature_path.write_text(json.dumps(envelope, sort_keys=True))
        return receipt_path, signature_path

    prior_retention, prior_retention_sig = retention_artifacts(
        "previous", previous_checkpoint, previous_checkpoint_signature,
    )
    current_retention, current_retention_sig = retention_artifacts("current", checkpoint, checkpoint_signature)
    from scripts.verify_deployment_identity_acknowledgement_checkpoint import verify_acknowledgement_checkpoint
    renewal_needed = verify_acknowledgement_checkpoint(
        registry_path=registry, checkpoint_path=checkpoint,
        checkpoint_signature_path=checkpoint_signature,
        checkpoint_public_key_path=kwargs["public_key_path"],
        trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        environment_id=ENVIRONMENT, acknowledgement_receipt_sha256=verified["receipt_sha256"],
        previous_checkpoint_path=previous_checkpoint,
        previous_checkpoint_signature_path=previous_checkpoint_signature,
        previous_checkpoint_public_key_path=kwargs["public_key_path"],
        previous_trust_manifest_path=kwargs["trust_manifest_path"],
        previous_retention_receipt_path=prior_retention,
        previous_retention_signature_path=prior_retention_sig,
        previous_retention_public_key_path=custodian_public_path,
        previous_retention_trust_manifest_path=custodian_trust_path,
        previous_retention_trust_manifest_sha256=custodian_trust_sha,
    )
    assert renewal_needed["retention_renewal_status"] == "renewal_needed"
    renewed = verify_acknowledgement_checkpoint(
        registry_path=registry, checkpoint_path=checkpoint,
        checkpoint_signature_path=checkpoint_signature,
        checkpoint_public_key_path=kwargs["public_key_path"],
        trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
        environment_id=ENVIRONMENT, acknowledgement_receipt_sha256=verified["receipt_sha256"],
        previous_checkpoint_path=previous_checkpoint,
        previous_checkpoint_signature_path=previous_checkpoint_signature,
        previous_checkpoint_public_key_path=kwargs["public_key_path"],
        previous_trust_manifest_path=kwargs["trust_manifest_path"],
        retention_receipt_path=current_retention,
        retention_signature_path=current_retention_sig,
        retention_public_key_path=custodian_public_path,
        retention_trust_manifest_path=custodian_trust_path,
        retention_trust_manifest_sha256=custodian_trust_sha,
        previous_retention_receipt_path=prior_retention,
        previous_retention_signature_path=prior_retention_sig,
        previous_retention_public_key_path=custodian_public_path,
        previous_retention_trust_manifest_path=custodian_trust_path,
        previous_retention_trust_manifest_sha256=custodian_trust_sha,
    )
    assert renewed["retention_renewal_status"] == "renewed_current"
    assert renewed["external_storage_independently_observed"] is False

    checkpoint_value = json.loads(checkpoint.read_text())
    checkpoint_value["previous_checkpoint_sha256"] = "f" * 64
    checkpoint_value["checkpoint_sha256"] = canonical_digest({
        key: value for key, value in checkpoint_value.items() if key != "checkpoint_sha256"
    })
    checkpoint.write_text(json.dumps(checkpoint_value))
    checkpoint_signature.write_text(json.dumps(sign_checkpoint(checkpoint, private_path)))
    from scripts.verify_deployment_identity_acknowledgement_checkpoint import verify_acknowledgement_checkpoint
    with pytest.raises(ValueError, match="checkpoint_hash_link_does_not_match_predecessor"):
        verify_acknowledgement_checkpoint(
            registry_path=registry, checkpoint_path=checkpoint,
            checkpoint_signature_path=checkpoint_signature,
            checkpoint_public_key_path=kwargs["public_key_path"],
            trust_manifest_path=kwargs["trust_manifest_path"],
            trust_manifest_sha256=hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest(),
            environment_id=ENVIRONMENT,
            acknowledgement_receipt_sha256=verified["receipt_sha256"],
            previous_checkpoint_path=previous_checkpoint,
            previous_checkpoint_signature_path=previous_checkpoint_signature,
            previous_checkpoint_public_key_path=kwargs["public_key_path"],
            previous_trust_manifest_path=kwargs["trust_manifest_path"],
        )


def test_registry_enforces_linear_supersession_and_reports_latest_head(tmp_path):
    from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint
    from scripts.verify_deployment_identity_acknowledgement_checkpoint import verify_acknowledgement_checkpoint

    kwargs = _fixture(tmp_path)
    first = _verify_fixture(kwargs)
    registry = tmp_path / "acknowledgements.jsonl"
    first_record = append_acknowledgement(registry, first)
    assert reconcile_acknowledgement(registry, environment_id=ENVIRONMENT,
                                     receipt_sha256=first["receipt_sha256"])["status"] == "indexed_current"
    owner_private = tmp_path / "checkpoint-owner.pem"
    owner_private.write_bytes(kwargs["private_key"].private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    trust_sha = hashlib.sha256(kwargs["trust_manifest_path"].read_bytes()).hexdigest()
    checkpoint_one = tmp_path / "ack-checkpoint-1.json"
    checkpoint_one.write_text(json.dumps(create_checkpoint(
        registry, "Platform Identity Owner", trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=trust_sha,
    )))
    signature_one = tmp_path / "ack-checkpoint-1.signature.json"
    signature_one.write_text(json.dumps(sign_checkpoint(checkpoint_one, owner_private)))

    receipt = json.loads(kwargs["receipt_path"].read_text())
    receipt["receipt_id"] = "ack-synthetic-2"
    receipt["supersedes_receipt_sha256"] = first["receipt_sha256"]
    receipt["runtime_identity_acceptance_receipt_sha256"] = "c" * 64
    receipt["receipt_sha256"] = canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"})
    second_path = tmp_path / "ack-second.json"
    second_path.write_text(json.dumps(receipt, sort_keys=True))
    private_path = tmp_path / "platform-owner.pem"
    private_path.write_bytes(kwargs["private_key"].private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    second_signature = tmp_path / "ack-second.signature.json"
    second_signature.write_text(json.dumps(sign_acknowledgement(second_path, private_path)))
    from dataclasses import replace
    second_identity = replace(
        kwargs["runtime_identity"], runtime_identity_acceptance_receipt_sha256="c" * 64,
    )
    second_kwargs = {
        **kwargs, "receipt_path": second_path, "signature_path": second_signature,
        "runtime_identity": second_identity,
    }
    second = _verify_fixture(second_kwargs)
    second_record = append_acknowledgement(registry, second)
    assert second_record["sequence"] == first_record["sequence"] + 1
    assert reconcile_acknowledgement(registry, environment_id=ENVIRONMENT,
                                     receipt_sha256=first["receipt_sha256"])["status"] == "superseded"
    result = reconcile_acknowledgement(registry, environment_id=ENVIRONMENT,
                                       receipt_sha256=second["receipt_sha256"])
    assert result["status"] == "indexed_current"
    assert result["latest_receipt_sha256"] == second["receipt_sha256"]
    entries = [json.loads(line) for line in registry.read_text().splitlines()]
    assert entries[0]["subject"]["runtime_identity_acceptance_receipt_sha256"] == "b" * 64
    assert entries[1]["subject"]["runtime_identity_acceptance_receipt_sha256"] == "c" * 64
    checkpoint_two = tmp_path / "ack-checkpoint-2.json"
    checkpoint_two.write_text(json.dumps(create_checkpoint(
        registry, "Platform Identity Owner", trust_manifest_path=kwargs["trust_manifest_path"],
        trust_manifest_sha256=trust_sha,
        previous=(checkpoint_one, signature_one, kwargs["public_key_path"], kwargs["trust_manifest_path"], trust_sha),
    )))
    signature_two = tmp_path / "ack-checkpoint-2.signature.json"
    signature_two.write_text(json.dumps(sign_checkpoint(checkpoint_two, owner_private)))
    checkpoint_report = verify_acknowledgement_checkpoint(
        registry_path=registry, checkpoint_path=checkpoint_two,
        checkpoint_signature_path=signature_two, checkpoint_public_key_path=kwargs["public_key_path"],
        trust_manifest_path=kwargs["trust_manifest_path"], trust_manifest_sha256=trust_sha,
        environment_id=ENVIRONMENT, acknowledgement_receipt_sha256=second["receipt_sha256"],
        previous_checkpoint_path=checkpoint_one, previous_checkpoint_signature_path=signature_one,
        previous_checkpoint_public_key_path=kwargs["public_key_path"],
        previous_trust_manifest_path=kwargs["trust_manifest_path"],
        previous_trust_manifest_sha256=trust_sha,
    )
    assert checkpoint_report["checkpoint_sequence"] == 2
    assert checkpoint_report["checkpoint_succession_status"] == "verified_successor"
    assert checkpoint_report["acknowledgement_checkpoint_covered"] is True


def test_registry_rejects_forks_and_hash_chain_tampering(tmp_path):
    kwargs = _fixture(tmp_path)
    verified = _verify_fixture(kwargs)
    registry = tmp_path / "acknowledgements.jsonl"
    append_acknowledgement(registry, verified)
    with pytest.raises(ValueError, match="deployment_acknowledgement_must_supersede_current_environment_head"):
        append_acknowledgement(registry, verified | {"receipt_sha256": "f" * 64, "receipt_id": "fork"})
    raw = registry.read_text()
    registry.write_text(raw.replace('"entry_sha256":"', '"entry_sha256":"f', 1))
    with pytest.raises(ValueError, match="hash_chain_invalid"):
        reconcile_acknowledgement(registry, environment_id=ENVIRONMENT)
