import pytest

from scripts.deployment_identity_checkpoint_pin_provenance_registry import append_attestation, reconcile_registry


def _attestation(sequence, digest, supersedes, attestation_id, *, config_key_id="e" * 64, config_manifest_sha="c" * 64):
    return {
        "valid_attestation_signature": True,
        "configuration_authority_signature_verified": True,
        "configuration_authority_key_id": config_key_id,
        "configuration_authority_trust_manifest_sha256": config_manifest_sha,
        "configuration_authority_owner": "Synthetic Config Authority",
        "authorization_changed": False,
        "production_access_granted": False,
        "attestation_sha256": digest,
        "attestation_id": attestation_id,
        "attestation_sequence": sequence,
        "supersedes_attestation_sha256": supersedes,
        "reviewer_id": "Synthetic Owner",
        "pin_file_sha256": "a" * 64,
        "anchor_sequence": 1,
        "anchor_receipt_sha256": "b" * 64,
        "expires_at": "2099-01-01T00:00:00Z",
    }


def test_registry_requires_linear_supersession_and_reconciles_current_head(tmp_path):
    registry = tmp_path / "pin-provenance.jsonl"
    append_attestation(registry, _attestation(1, "1" * 64, None, "review-1"))
    append_attestation(registry, _attestation(2, "2" * 64, "1" * 64, "review-2", config_key_id="f" * 64, config_manifest_sha="d" * 64))

    head = reconcile_registry(registry)
    assert head["attestation_count"] == 2
    assert head["head_sequence"] == 2
    assert head["head_attestation_sha256"] == "2" * 64
    assert head["hash_chain_verified"] is True
    assert head["configuration_policy_rotation_count"] == 1
    assert head["head_configuration_trust_manifest_sha256"] == "d" * 64

    with pytest.raises(ValueError, match="pin_provenance_attestation_must_supersede_current_head"):
        append_attestation(registry, _attestation(2, "3" * 64, "1" * 64, "forked-review"))

    with pytest.raises(ValueError, match="pin_provenance_attestation_already_indexed"):
        append_attestation(registry, _attestation(2, "2" * 64, "1" * 64, "review-2", config_key_id="f" * 64, config_manifest_sha="d" * 64))
