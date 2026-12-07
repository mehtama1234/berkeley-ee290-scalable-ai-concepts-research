import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.decision_feedback_audit_anchor import create_anchor, verify_anchor
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.external_audit_retention import _verify_checkpoint_signature, _verify_retrieved_artifact
from scripts.external_audit_retention import create_retention_attestation, verify_retention_attestation
from scripts.feedback_anchor_key_transition import create_transition, verify_transition
from scripts.review_feedback_anchor_transition_chain import review_chain
from services.audit_retention.provider_adapter import RECEIPT_DOMAIN


def _keys(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    private = Ed25519PrivateKey.generate()
    private_path = tmp_path / "custodian-private.pem"
    public_path = tmp_path / "custodian-public.pem"
    private_path.write_bytes(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    public_raw = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_path.write_bytes(public_raw)
    os.chmod(private_path, 0o600)
    return private_path, public_path, hashlib.sha256(public_raw).hexdigest()


def _proof():
    event = {
        "audit_id": 2, "occurred_at": "2026-12-07T12:00:00Z", "actor_sub": "synthetic-operator",
        "tenant_id": "synthetic-team", "action": "decision_record.feedback_report.export", "record_id": None,
        "previous_hash": "1" * 64, "details": {"report_sha256": "2" * 64, "report_schema_version": 1},
    }
    event["event_hash"] = hashlib.sha256(json.dumps(event, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    proof = {
        "schema": "aetherstack.decision-feedback-audit-proof/1", "schema_version": 1,
        "tenant_id": "synthetic-team", "report_sha256": "2" * 64, "audit_event": event,
        "predecessor": {"audit_id": 1, "event_hash": "1" * 64},
        "current_chain_head": {"audit_id": 2, "event_hash": event["event_hash"]},
        "audit_chain_event_count": 2, "local_chain_verified": True,
        "issuer_authenticated": False, "independently_anchored": False, "anti_rollback_protection": False,
    }
    proof["proof_sha256"] = canonical_digest(proof)
    return proof


def test_signed_feedback_anchor_verifies_pin_and_monotonic_successor(tmp_path):
    private_path, public_path, public_pin = _keys(tmp_path)
    first = create_anchor(_proof(), "synthetic-custodian", private_path, sequence=1)
    assert verify_anchor(first, public_path, public_pin, expected_anchor_sha256=first["anchor_sha256"])["valid_signature"]
    second = create_anchor(_proof(), "synthetic-custodian", private_path, sequence=2, previous_anchor=first)
    verified = verify_anchor(second, public_path, public_pin, previous_anchor=first,
                             expected_anchor_sha256=second["anchor_sha256"])
    assert verified["history_continuity_checked"] is True
    assert verified["anti_rollback_protection"] is True
    assert verified["issuer_authenticated"] is False
    assert verified["independent_durability_verified"] is False

    with pytest.raises(ValueError, match="latest_pin_mismatch"):
        verify_anchor(first, public_path, public_pin, expected_anchor_sha256=second["anchor_sha256"])
    with pytest.raises(ValueError, match="history_discontinuity"):
        alternate_first = create_anchor(_proof(), "synthetic-custodian", private_path, sequence=1,
                                        now=datetime(2026, 12, 7, 12, 1, tzinfo=timezone.utc))
        verify_anchor(second, public_path, public_pin, previous_anchor=alternate_first,
                      expected_anchor_sha256=second["anchor_sha256"])
    with pytest.raises(ValueError, match="sequence_not_monotonic"):
        create_anchor(_proof(), "synthetic-custodian", private_path, sequence=9, previous_anchor=first)
    with pytest.raises(ValueError, match="public_key_pin_mismatch"):
        verify_anchor(first, public_path, "0" * 64, expected_anchor_sha256=first["anchor_sha256"])


def test_signed_feedback_anchor_rejects_rehashed_proof_and_modified_signature(tmp_path):
    private_path, public_path, public_pin = _keys(tmp_path)
    proof = _proof()
    proof["audit_event"] = {**proof["audit_event"], "actor_sub": "changed"}
    proof["proof_sha256"] = canonical_digest({k: v for k, v in proof.items() if k != "proof_sha256"})
    with pytest.raises(ValueError, match="proof_event_hash_mismatch"):
        create_anchor(proof, "synthetic-custodian", private_path, sequence=1)
    anchor = create_anchor(_proof(), "synthetic-custodian", private_path, sequence=1)
    damaged = {**anchor, "signature": {**anchor["signature"],
                                       "signature_base64": base64.b64encode(b"x" * 64).decode()}}
    with pytest.raises(ValueError, match="signature_invalid"):
        verify_anchor(damaged, public_path, public_pin, expected_anchor_sha256=damaged["anchor_sha256"])


def test_signed_feedback_anchor_flows_through_external_retention_readback_verifier(tmp_path):
    private_path, public_path, public_pin = _keys(tmp_path)
    anchor = create_anchor(_proof(), "synthetic-custodian", private_path, sequence=1)
    raw = (json.dumps(anchor, sort_keys=True, separators=(",", ":")) + "\n").encode()
    checkpoint_path = tmp_path / "feedback-anchor.json"
    checkpoint_path.write_bytes(raw)
    retrieved = tmp_path / "retrieved-feedback-anchor.json"
    retrieved.write_bytes(raw)

    checkpoint_raw, checked, key_id = _verify_checkpoint_signature(checkpoint_path, public_path, public_pin)
    digest, bytes_match = _verify_retrieved_artifact(checked, checkpoint_raw, retrieved.read_bytes(), public_path, public_pin)
    assert digest == hashlib.sha256(raw).hexdigest()
    assert bytes_match is True
    assert key_id == anchor["signature"]["key_id"]

    retrieved.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="feedback_audit_anchor_readback_bytes_mismatch"):
        _verify_retrieved_artifact(checked, checkpoint_raw, retrieved.read_bytes(), public_path, public_pin)


def test_feedback_anchor_external_retention_attestation_binds_readback(tmp_path):
    now = datetime.now(timezone.utc)
    anchor_dir, provider_dir, attestor_dir = (tmp_path / name for name in ("anchor", "provider", "attestor"))
    anchor_dir.mkdir(); provider_dir.mkdir(); attestor_dir.mkdir()
    anchor_private, anchor_public, anchor_pin = _keys(anchor_dir)
    provider_private, provider_public, provider_pin = _keys(provider_dir)
    attestor_private, attestor_public, attestor_pin = _keys(attestor_dir)
    anchor = create_anchor(_proof(), "synthetic-custodian", anchor_private, sequence=1, now=now)
    anchor_raw = (json.dumps(anchor, sort_keys=True, separators=(",", ":")) + "\n").encode()
    checkpoint_path = tmp_path / "feedback-anchor.json"; checkpoint_path.write_bytes(anchor_raw)
    retrieved_path = tmp_path / "provider-readback.json"; retrieved_path.write_bytes(anchor_raw)
    provider_evidence_path = tmp_path / "provider-native-receipt.json"; provider_evidence_path.write_text('{"synthetic":true}')
    observed_at = now - timedelta(seconds=1); retention_until = now + timedelta(days=60)
    observation = {
        "schema": "aetherstack.external-audit-provider-readback-observation/1",
        "provider_id": "synthetic-object-store", "external_receipt_id": "synthetic-receipt-1",
        "object_identity": "object://synthetic/archive/feedback-anchor-1",
        "checkpoint_sha256": anchor["anchor_sha256"],
        "stored_artifact_sha256": hashlib.sha256(anchor_raw).hexdigest(),
        "retention_until": retention_until.isoformat().replace("+00:00", "Z"),
        "observed_at": observed_at.isoformat().replace("+00:00", "Z"),
        "retrieval_reference": "object://synthetic/archive/feedback-anchor-1",
    }
    observation["receipt_sha256"] = canonical_digest(observation)
    provider_der = serialization.load_pem_private_key(
        provider_private.read_bytes(), password=None,
    ).public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    provider_key = serialization.load_pem_private_key(provider_private.read_bytes(), password=None)
    observation["signature"] = {
        "schema": "aetherstack.external-audit-provider-retention-signature/1", "algorithm": "Ed25519",
        "key_id": hashlib.sha256(provider_der).hexdigest(),
        "signature_base64": base64.b64encode(provider_key.sign(RECEIPT_DOMAIN + observation["receipt_sha256"].encode())).decode(),
    }
    observation_path = tmp_path / "provider-observation.json"
    observation_path.write_text(json.dumps(observation, sort_keys=True))
    attestation = create_retention_attestation(
        checkpoint_path, retrieved_path, provider_evidence_path, observation_path,
        anchor_public, anchor_pin, provider_public, provider_pin,
        observation["provider_id"], observation["external_receipt_id"], "synthetic-custodian",
        observation["retrieval_reference"], observation["observed_at"], observation["retention_until"],
        attestor_private, now=now,
    )
    attestation_path = tmp_path / "retention-attestation.json"
    attestation_path.write_text(json.dumps(attestation, sort_keys=True))
    verified = verify_retention_attestation(
        attestation_path, checkpoint_path, retrieved_path, provider_evidence_path, observation_path,
        anchor_public, anchor_pin, provider_public, provider_pin, attestor_public, attestor_pin, now=now,
    )
    assert verified["feedback_audit_anchor_verified"] is True
    assert verified["retrieved_checkpoint_bytes_match"] is True
    assert verified["provider_receipt_signature_verified"] is True
    assert verified["provider_retention_independently_verified"] is False
    assert verified["production_access_granted"] is False


def test_feedback_anchor_rotation_requires_old_successor_and_review_signatures(tmp_path):
    old_private, old_public, old_pin = _keys(tmp_path / "old")
    successor_private, successor_public, successor_pin = _keys(tmp_path / "successor")
    reviewer_private, reviewer_public, reviewer_pin = _keys(tmp_path / "reviewer")
    previous = create_anchor(_proof(), "synthetic-custodian", old_private, sequence=1)
    transition = create_transition(previous, "synthetic-custodian-v2", old_private, successor_private,
                                   "synthetic-reviewer", reviewer_private, "scheduled custodian rollover",
                                   effective_at="2099-01-01T00:00:00Z")
    result = verify_transition(transition, previous,
        previous_public_key_path=old_public, previous_public_key_sha256=old_pin,
        successor_public_key_path=successor_public, successor_public_key_sha256=successor_pin,
        reviewer_public_key_path=reviewer_public, reviewer_public_key_sha256=reviewer_pin,
        expected_transition_sha256=transition["transition_sha256"])
    assert result["valid_transition"] is True
    assert result["effective"] is False
    assert result["anchor_key_activated"] is False
    assert result["reviewer_identity_independently_verified"] is False
    assert result["production_access_granted"] is False

    with pytest.raises(ValueError, match="expected_digest_mismatch"):
        verify_transition(transition, previous,
            previous_public_key_path=old_public, previous_public_key_sha256=old_pin,
            successor_public_key_path=successor_public, successor_public_key_sha256=successor_pin,
            reviewer_public_key_path=reviewer_public, reviewer_public_key_sha256=reviewer_pin,
            expected_transition_sha256="f" * 64)
    altered_transition = {**transition, "signatures": [
        {**item, **({"signature_base64": base64.b64encode(b"z" * 64).decode()} if item["role"] == "independent_reviewer" else {})}
        for item in transition["signatures"]
    ]}
    with pytest.raises(ValueError, match="signature_invalid"):
        verify_transition(altered_transition, previous,
            previous_public_key_path=old_public, previous_public_key_sha256=old_pin,
            successor_public_key_path=successor_public, successor_public_key_sha256=successor_pin,
            reviewer_public_key_path=reviewer_public, reviewer_public_key_sha256=reviewer_pin,
            expected_transition_sha256=transition["transition_sha256"])
    with pytest.raises(ValueError, match="signers_must_be_distinct"):
        create_transition(previous, "synthetic-custodian-v2", old_private, successor_private,
                          "synthetic-old-custodian", old_private, "invalid self review")

    active_transition = create_transition(previous, "synthetic-custodian-v2", old_private, successor_private,
        "synthetic-reviewer", reviewer_private, "approved custodian rollover", effective_at="2026-01-01T00:00:00Z")
    inputs = {
        "previous_public_key_path": old_public, "previous_public_key_sha256": old_pin,
        "successor_public_key_path": successor_public, "successor_public_key_sha256": successor_pin,
        "reviewer_public_key_path": reviewer_public, "reviewer_public_key_sha256": reviewer_pin,
        "expected_transition_sha256": active_transition["transition_sha256"],
    }
    future_inputs = {**inputs, "expected_transition_sha256": transition["transition_sha256"]}
    with pytest.raises(ValueError, match="not_yet_effective"):
        create_anchor(_proof(), "synthetic-custodian-v2", successor_private, sequence=2,
            previous_anchor=previous, key_transition=transition, transition_key_inputs=future_inputs)
    successor_anchor = create_anchor(_proof(), "synthetic-custodian-v2", successor_private,
        sequence=2, previous_anchor=previous, key_transition=active_transition, transition_key_inputs=inputs)
    assert successor_anchor["key_transition_sha256"] == active_transition["transition_sha256"]
    verified_anchor = verify_anchor(successor_anchor, successor_public, successor_pin,
        previous_anchor=previous, expected_anchor_sha256=successor_anchor["anchor_sha256"],
        key_transition=active_transition, transition_key_inputs=inputs)
    assert verified_anchor["valid_signature"] is True
    assert verified_anchor["key_transition_verified"] is True
    assert verified_anchor["production_access_granted"] is False
    with pytest.raises(ValueError, match="custodian_changed_without_transition"):
        create_anchor(_proof(), "synthetic-custodian-v2", successor_private,
                     sequence=2, previous_anchor=previous)


def test_feedback_anchor_transition_chain_review_checks_signed_successor_history(tmp_path):
    old_private, old_public, old_pin = _keys(tmp_path / "old")
    successor_private, successor_public, successor_pin = _keys(tmp_path / "successor")
    next_private, next_public, next_pin = _keys(tmp_path / "next")
    first_reviewer_private, first_reviewer_public, first_reviewer_pin = _keys(tmp_path / "reviewer-1")
    second_reviewer_private, second_reviewer_public, second_reviewer_pin = _keys(tmp_path / "reviewer-2")
    previous = create_anchor(_proof(), "custodian-one", old_private, sequence=1)
    first = create_transition(previous, "custodian-two", old_private, successor_private,
        "reviewer-one", first_reviewer_private, "planned rotation one", effective_at="2026-01-01T00:00:00Z")
    first_inputs = {
        "previous_public_key_path": old_public, "previous_public_key_sha256": old_pin,
        "successor_public_key_path": successor_public, "successor_public_key_sha256": successor_pin,
        "reviewer_public_key_path": first_reviewer_public, "reviewer_public_key_sha256": first_reviewer_pin,
        "expected_transition_sha256": first["transition_sha256"],
    }
    successor_anchor = create_anchor(_proof(), "custodian-two", successor_private,
        sequence=2, previous_anchor=previous, key_transition=first, transition_key_inputs=first_inputs)
    second = create_transition(successor_anchor, "custodian-three", successor_private, next_private,
        "reviewer-two", second_reviewer_private, "planned rotation two", effective_at="2026-01-01T00:00:00Z")
    entries = [
        {"transition": first, "previous_anchor": previous,
         "previous_public_key_path": old_public, "previous_public_key_sha256": old_pin,
         "successor_public_key_path": successor_public, "successor_public_key_sha256": successor_pin,
         "reviewer_public_key_path": first_reviewer_public, "reviewer_public_key_sha256": first_reviewer_pin,
         "expected_transition_sha256": first["transition_sha256"]},
        {"transition": second, "previous_anchor": successor_anchor,
         "previous_public_key_path": successor_public, "previous_public_key_sha256": successor_pin,
         "successor_public_key_path": next_public, "successor_public_key_sha256": next_pin,
         "reviewer_public_key_path": second_reviewer_public, "reviewer_public_key_sha256": second_reviewer_pin,
         "expected_transition_sha256": second["transition_sha256"]},
    ]
    report = review_chain(entries)
    assert report["transition_count"] == 2
    assert report["all_signatures_verified"] is True
    assert report["chain_continuity_verified"] is True
    assert [row["sequence"] for row in report["transitions"]] == [2, 3]
    assert report["anchor_key_activated"] is False
    assert report["production_access_granted"] is False

    forked_anchor = {**successor_anchor, "custodian_id": "unexpected-custodian"}
    with pytest.raises(ValueError, match="successor_anchor_mismatch"):
        review_chain([entries[0], {**entries[1], "previous_anchor": forked_anchor}])

    with pytest.raises(ValueError, match="duplicate_entry"):
        review_chain([entries[0], entries[0]])
