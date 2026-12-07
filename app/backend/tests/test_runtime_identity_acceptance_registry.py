import pytest
import hashlib
import json
from datetime import datetime, timedelta, timezone
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.runtime_identity_acceptance_registry_checkpoint import (
    create_runtime_pin, verify_acceptance_checkpoint, verify_runtime_pin,
)
from scripts.runtime_identity_acceptance_registry import (
    acknowledgement_head_status, append_acceptance, reconcile_registry, verify_current_receipt,
)
from scripts.runtime_identity_acceptance_pin_recovery_registry import (
    _append_review_record, append_review, reconcile_registry as reconcile_recovery_registry,
)
from scripts.runtime_identity_acceptance_pin_recovery_registry_checkpoint import verify_recovery_checkpoint


def _report(sequence, digest, supersedes, acceptance_id, environment="synthetic-env"):
    return {
        "status": "verified_operator_acceptance", "signature_verified": True,
        "operator_acceptance_verified": True, "production_access_granted": False,
        "authorization_changed": False, "environment_id": environment,
        "acceptance_id": acceptance_id, "sequence": sequence,
        "supersedes_receipt_sha256": supersedes, "receipt_sha256": digest,
        "reviewer_id": "Platform Identity Owner", "issuer": "https://id.example.test/",
        "jwks_url": "https://id.example.test/keys", "audience": "aetherstack",
        "discovery_sha256": "a" * 64, "jwks_sha256": "b" * 64,
        "review_expires_at": "2099-01-01T00:00:00Z",
    }


def test_acceptance_registry_appends_superseding_receipts_and_rejects_forks(tmp_path):
    registry = tmp_path / "identity-acceptances.jsonl"
    first = _report(1, "1" * 64, None, "acceptance-1")
    append_acceptance(registry, first)
    second = _report(2, "2" * 64, "1" * 64, "acceptance-2")
    append_acceptance(registry, second)

    chain = reconcile_registry(registry, environment_id="synthetic-env")
    assert chain["acceptance_count"] == 2
    assert chain["head_sequence"] == 2
    assert chain["head_receipt_sha256"] == "2" * 64
    assert chain["hash_chain_verified"] is True
    assert verify_current_receipt(registry, second)["head_receipt_sha256"] == "2" * 64
    assert acknowledgement_head_status(
        registry, environment_id="synthetic-env", receipt_sha256="2" * 64,
    )["status"] == "current"
    stale = acknowledgement_head_status(
        registry, environment_id="synthetic-env", receipt_sha256="1" * 64,
    )
    assert stale["status"] == "stale"
    assert stale["matches_current_head"] is False

    with pytest.raises(ValueError, match="runtime_identity_acceptance_must_supersede_current_head"):
        append_acceptance(registry, _report(2, "3" * 64, "1" * 64, "fork"))
    with pytest.raises(ValueError, match="runtime_identity_acceptance_is_not_registry_head"):
        verify_current_receipt(registry, first)


def test_acceptance_registry_tracks_environment_chains_independently(tmp_path):
    registry = tmp_path / "identity-acceptances.jsonl"
    append_acceptance(registry, _report(1, "1" * 64, None, "a-env1", "env-1"))
    append_acceptance(registry, _report(1, "2" * 64, None, "a-env2", "env-2"))
    assert reconcile_registry(registry, environment_id="env-1")["head_sequence"] == 1
    assert reconcile_registry(registry, environment_id="env-2")["head_receipt_sha256"] == "2" * 64


def test_signed_acceptance_checkpoints_follow_registry_and_detect_rollback(tmp_path):
    from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint

    registry = tmp_path / "identity-acceptances.jsonl"
    first_record = append_acceptance(registry, _report(1, "1" * 64, None, "acceptance-1"))
    key = Ed25519PrivateKey.generate()
    public_der = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_id = hashlib.sha256(public_der).hexdigest()
    trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-acceptance-checkpoint-policy",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{
            "key_id": key_id, "owner": "Independent Registry Custodian",
            "allowed_artifacts": ["decision_review_registry_checkpoint"],
            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
            "revoked": False,
        }],
    }
    trust_path = tmp_path / "checkpoint-trust.json"
    trust_path.write_text(json.dumps(trust, sort_keys=True))
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    private_path = tmp_path / "checkpoint-private.pem"
    private_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    public_path = tmp_path / "checkpoint-public.pem"
    public_path.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))

    first_path = tmp_path / "checkpoint-1.json"
    first_path.write_text(json.dumps(create_checkpoint(
        registry, "Independent Registry Custodian", trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_sha,
    )))
    first_signature = tmp_path / "checkpoint-1.signature.json"
    first_signature.write_text(json.dumps(sign_checkpoint(first_path, private_path)))
    append_acceptance(registry, _report(2, "2" * 64, "1" * 64, "acceptance-2"))
    second_path = tmp_path / "checkpoint-2.json"
    second_path.write_text(json.dumps(create_checkpoint(
        registry, "Independent Registry Custodian", trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_sha,
        previous=(first_path, first_signature, public_path, trust_path, trust_sha),
    )))
    second_signature = tmp_path / "checkpoint-2.signature.json"
    second_signature.write_text(json.dumps(sign_checkpoint(second_path, private_path)))

    result = verify_acceptance_checkpoint(
        registry_path=registry, checkpoint_path=second_path, signature_path=second_signature,
        public_key_path=public_path, trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_sha, environment_id="synthetic-env",
        previous_checkpoint_path=first_path, previous_signature_path=first_signature,
        previous_public_key_path=public_path, previous_trust_manifest_path=trust_path,
        previous_trust_manifest_sha256=trust_sha,
    )
    assert result["checkpoint_sequence"] == 2
    assert result["acceptance_sequence"] == 2
    assert result["checkpoint_succession_status"] == "verified_successor"
    from scripts.runtime_identity_acceptance_pin_recovery import (
        create_recovery_receipt, sign_recovery_receipt, verify_recovery_receipt,
    )
    recovery_key = Ed25519PrivateKey.generate()
    recovery_der = recovery_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    recovery_key_id = hashlib.sha256(recovery_der).hexdigest()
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
    recovery_trust_path = tmp_path / "recovery-trust.json"
    recovery_trust_path.write_text(json.dumps(recovery_trust, sort_keys=True))
    recovery_trust_sha = hashlib.sha256(recovery_trust_path.read_bytes()).hexdigest()
    recovery_private = tmp_path / "recovery-private.pem"
    recovery_private.write_bytes(recovery_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    recovery_public = tmp_path / "recovery-public.pem"
    recovery_public.write_bytes(recovery_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    now = datetime.now(timezone.utc)
    recovery_receipt = create_recovery_receipt(
        result, environment_id="synthetic-env", receipt_id="recovery-lost-pin-1",
        reviewer_id="Recovery Custodian", recovery_reason="lost",
        rationale="Synthetic lost-pin recovery mechanics.",
        trust_manifest_sha256=recovery_trust_sha,
        expires_at=(now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
    )
    recovery_receipt_path = tmp_path / "recovery.json"
    recovery_receipt_path.write_text(json.dumps(recovery_receipt, sort_keys=True))
    recovery_signature_path = tmp_path / "recovery.signature.json"
    recovery_signature_path.write_text(json.dumps(sign_recovery_receipt(recovery_receipt_path, recovery_private)))
    recovery_report = verify_recovery_receipt(
        receipt_path=recovery_receipt_path, signature_path=recovery_signature_path,
        public_key_path=recovery_public, trust_manifest_path=recovery_trust_path,
        trust_manifest_sha256=recovery_trust_sha, checkpoint_report=result,
        environment_id="synthetic-env",
    )
    assert recovery_report["distinct_reviewer_verified"] is True
    expired_pin = create_runtime_pin(
        result, environment_id="synthetic-env", pinned_by="Synthetic Runtime Owner",
        approval_reference="old-pin", valid_for_seconds=60, now=now - timedelta(days=2),
    )
    expired_pin_path = tmp_path / "registry.expired-pin.json"
    expired_pin_path.write_text(json.dumps(expired_pin, sort_keys=True))
    expired_review = create_recovery_receipt(
        result, environment_id="synthetic-env", receipt_id="recovery-expired-pin-1",
        reviewer_id="Recovery Custodian", recovery_reason="expired",
        rationale="Synthetic expired-pin recovery mechanics.",
        trust_manifest_sha256=recovery_trust_sha,
        expires_at=(now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        previous_pin_path=expired_pin_path,
    )
    expired_review_path = tmp_path / "recovery-expired.json"
    expired_review_path.write_text(json.dumps(expired_review, sort_keys=True))
    expired_signature_path = tmp_path / "recovery-expired.signature.json"
    expired_signature_path.write_text(json.dumps(sign_recovery_receipt(expired_review_path, recovery_private)))
    expired_report = verify_recovery_receipt(
        receipt_path=expired_review_path, signature_path=expired_signature_path,
        public_key_path=recovery_public, trust_manifest_path=recovery_trust_path,
        trust_manifest_sha256=recovery_trust_sha, checkpoint_report=result,
        environment_id="synthetic-env", previous_pin_path=expired_pin_path,
    )
    assert expired_report["recovery_reason"] == "expired"
    pin = create_runtime_pin(
        result, environment_id="synthetic-env", pinned_by="Synthetic Runtime Owner",
        approval_reference="fixture-only", valid_for_seconds=3600,
    )
    pin_path = tmp_path / "registry.pin.json"
    pin_path.write_text(json.dumps(pin, sort_keys=True))
    recovered_pin = create_runtime_pin(
        result, environment_id="synthetic-env", pinned_by="Recovery Custodian",
        approval_reference=recovery_report["receipt_id"], valid_for_seconds=3600,
        recovery_report=recovery_report,
    )
    recovered_pin_path = tmp_path / "registry.recovered-pin.json"
    recovered_pin_path.write_text(json.dumps(recovered_pin, sort_keys=True))
    from scripts import runtime_identity_acceptance_registry_checkpoint as pin_module
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(pin_module, "_read_only_mount", lambda *_args: {"read_only": True})
    try:
        pin_result = verify_runtime_pin(
            pin_path, registry, result, environment_id="synthetic-env",
        )
        recovered_pin_result = verify_runtime_pin(
            recovered_pin_path, registry, result, environment_id="synthetic-env",
            recovery_report=recovery_report,
        )
        with pytest.raises(ValueError, match="does_not_match_verified_current_head"):
            verify_runtime_pin(
                pin_path, registry, result | {"checkpoint_sha256": "f" * 64},
                environment_id="synthetic-env",
            )
    finally:
        monkeypatch.undo()
    assert pin_result["status"] == "verified_read_only_current_head_pin"
    assert recovered_pin_result["status"] == "verified_read_only_current_head_pin"
    assert recovered_pin_result["registry_read_only_runtime_verified"] is True
    assert pin_result["registry_read_only_runtime_verified"] is True

    registry.write_text(json.dumps(first_record, sort_keys=True, separators=(",", ":")) + "\n")
    with pytest.raises(ValueError, match="registry_is_behind_checkpoint|does_not_cover_current_registry"):
        verify_acceptance_checkpoint(
            registry_path=registry, checkpoint_path=second_path, signature_path=second_signature,
            public_key_path=public_path, trust_manifest_path=trust_path,
            trust_manifest_sha256=trust_sha, environment_id="synthetic-env",
        )


def test_recovery_reviews_supersede_revoke_and_checkpoint_the_current_head(tmp_path):
    from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint

    registry = tmp_path / "pin-recovery-reviews.jsonl"
    with pytest.raises(ValueError, match="requires_verified_receipt_report"):
        append_review(registry, {"signature_verified": True})

    def report(sequence, digest, supersedes, reviewer, decision):
        return {
            "status": "verified_pin_recovery_review" if decision == "authorize" else "verified_pin_recovery_revocation",
            "signature_verified": True, "distinct_reviewer_verified": True,
            "authorization_changed": False, "production_access_granted": False,
            "environment_id": "synthetic-env", "receipt_id": f"recovery-{sequence}",
            "receipt_sha256": digest, "sequence": sequence,
            "supersedes_receipt_sha256": supersedes, "reviewer_id": reviewer,
            "review_decision": decision, "recovery_reason": "lost",
            "previous_pin_sha256": None, "registry_sha256": "a" * 64,
            "checkpoint_sha256": "b" * 64, "checkpoint_sequence": 1,
            "acceptance_sequence": 1, "acceptance_receipt_sha256": "c" * 64,
            "expires_at": "2099-01-01T00:00:00Z",
        }

    first = _append_review_record(registry, report(1, "1" * 64, None, "Recovery A", "authorize"))
    checkpoint_key = Ed25519PrivateKey.generate()
    key_der = checkpoint_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_id = hashlib.sha256(key_der).hexdigest()
    policy = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-recovery-checkpoint-policy",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": key_id, "owner": "Audit Checkpoint Custodian",
                  "allowed_artifacts": ["decision_review_registry_checkpoint"],
                  "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
                  "revoked": False}],
    }
    policy_path = tmp_path / "recovery-checkpoint-trust.json"
    policy_path.write_text(json.dumps(policy, sort_keys=True))
    policy_sha = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    private_path = tmp_path / "recovery-checkpoint-private.pem"
    private_path.write_bytes(checkpoint_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    public_path = tmp_path / "recovery-checkpoint-public.pem"
    public_path.write_bytes(checkpoint_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    checkpoint_one = tmp_path / "recovery-checkpoint-1.json"
    checkpoint_one.write_text(json.dumps(create_checkpoint(
        registry, "Audit Checkpoint Custodian", trust_manifest_path=policy_path,
        trust_manifest_sha256=policy_sha,
    )))
    signature_one = tmp_path / "recovery-checkpoint-1.signature.json"
    signature_one.write_text(json.dumps(sign_checkpoint(checkpoint_one, private_path)))

    _append_review_record(registry, report(2, "2" * 64, "1" * 64, "Recovery B", "revoke"))
    state = reconcile_recovery_registry(registry, environment_id="synthetic-env")
    assert state["head_sequence"] == 2
    assert state["head_decision"] == "revoke"
    assert state["current_recovery_authorized"] is False
    with pytest.raises(ValueError, match="review_must_supersede_current_environment_head"):
        _append_review_record(registry, report(3, "3" * 64, "1" * 64, "Recovery C", "authorize"))

    checkpoint_two = tmp_path / "recovery-checkpoint-2.json"
    checkpoint_two.write_text(json.dumps(create_checkpoint(
        registry, "Audit Checkpoint Custodian", trust_manifest_path=policy_path,
        trust_manifest_sha256=policy_sha,
        previous=(checkpoint_one, signature_one, public_path, policy_path, policy_sha),
    )))
    signature_two = tmp_path / "recovery-checkpoint-2.signature.json"
    signature_two.write_text(json.dumps(sign_checkpoint(checkpoint_two, private_path)))
    report_two = verify_recovery_checkpoint(
        registry_path=registry, checkpoint_path=checkpoint_two, signature_path=signature_two,
        public_key_path=public_path, trust_manifest_path=policy_path,
        trust_manifest_sha256=policy_sha, environment_id="synthetic-env",
        previous_checkpoint_path=checkpoint_one, previous_signature_path=signature_one,
        previous_public_key_path=public_path, previous_trust_manifest_path=policy_path,
        previous_trust_manifest_sha256=policy_sha,
    )
    assert report_two["checkpoint_succession_status"] == "verified_successor"
    assert report_two["recovery_review_decision"] == "revoke"

    registry.write_text(json.dumps(first, sort_keys=True, separators=(",", ":")) + "\n")
    with pytest.raises(ValueError, match="registry_is_behind_checkpoint|does_not_cover_current_registry"):
        verify_recovery_checkpoint(
            registry_path=registry, checkpoint_path=checkpoint_two, signature_path=signature_two,
            public_key_path=public_path, trust_manifest_path=policy_path,
            trust_manifest_sha256=policy_sha, environment_id="synthetic-env",
        )
