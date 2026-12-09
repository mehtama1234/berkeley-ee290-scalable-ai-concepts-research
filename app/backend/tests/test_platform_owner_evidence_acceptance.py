from datetime import datetime, timedelta, timezone
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.build_platform_owner_evidence_packet import CATEGORIES, build_packet
from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile
from test_platform_owner_evidence_packet import _lifecycle_inputs
from scripts.platform_owner_evidence_acceptance import (
    KIND, append_review, create_receipt, current_status, reconcile_registry,
    sign_receipt, verify_receipt,
)
from scripts.decision_review_registry_checkpoint import KIND as CHECKPOINT_KIND


def _fixture(tmp_path):
    files = []
    lifecycle_inputs = _lifecycle_inputs(tmp_path)
    for category in CATEGORIES:
        path = tmp_path / f"{category}.json"
        if category == "signer_lifecycle_review":
            evidence = reconcile(lifecycle_inputs["latest_snapshot_path"],
                                 lifecycle_inputs["governance_index_path"],
                                 lifecycle_inputs["acknowledgement_proofs"])
        else:
            evidence = {"synthetic": True, "category": category}
        path.write_text(json.dumps(evidence))
        files.append((category, path))
    packet = build_packet(packet_id="synthetic-owner-packet", environment_id="synthetic-env",
                          prepared_by="test fixture", evidence=files,
                          lifecycle_reconciliation_inputs=lifecycle_inputs)
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(packet, sort_keys=True))

    private_key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "owner.private.pem"
    private_path.write_bytes(private_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "owner.public.pem"
    public_path.write_bytes(private_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    der = private_key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-owner",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": key_id, "owner": "Synthetic Platform Owner",
            "allowed_artifacts": [KIND], "valid_from": "2020-01-01T00:00:00Z",
            "valid_until": "2099-01-01T00:00:00Z", "revoked": False}]}
    trust_path = tmp_path / "owner.trust.json"
    trust_path.write_text(json.dumps(trust, sort_keys=True))
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    return packet_path, private_path, public_path, trust_path, trust_sha


def _review(tmp_path, fixture, *, acceptance_id, reviewer, decision, sequence=1, predecessor=None):
    packet_path, private_path, public_path, trust_path, trust_sha = fixture
    receipt = create_receipt(acceptance_id=acceptance_id, environment_id="synthetic-env",
        packet_path=packet_path, reviewer_id=reviewer, decision=decision,
        rationale=f"synthetic {decision} decision", expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        sequence=sequence, supersedes_receipt_sha256=predecessor)
    receipt_path = tmp_path / f"{acceptance_id}.receipt.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True))
    signature_path = tmp_path / f"{acceptance_id}.signature.json"
    signature_path.write_text(json.dumps(sign_receipt(receipt_path, private_path), sort_keys=True))
    verified = verify_receipt(packet_path=packet_path, receipt_path=receipt_path,
        signature_path=signature_path, public_key_path=public_path,
        trust_manifest_path=trust_path, trust_manifest_sha256=trust_sha,
        environment_id="synthetic-env")
    return verified, public_path


def test_signed_acceptance_renewal_and_revocation_are_current_head_bound(tmp_path):
    fixture = _fixture(tmp_path)
    registry = tmp_path / "owner-acceptance.jsonl"
    first, _ = _review(tmp_path, fixture, acceptance_id="accept-1", reviewer="Synthetic Platform Owner", decision="accept")
    append_review(registry, first)
    current = current_status(registry, first)
    assert current["status"] == "accepted_uncheckpointed"
    assert current["current"] is True
    assert current["production_access_granted"] is False

    renewed, _ = _review(tmp_path, fixture, acceptance_id="accept-2", reviewer="Synthetic Platform Owner",
                         decision="accept", sequence=2, predecessor=first["receipt_sha256"])
    append_review(registry, renewed)
    assert current_status(registry, first)["status"] == "stale"
    assert current_status(registry, renewed)["status"] == "accepted_uncheckpointed"

    revoked, _ = _review(tmp_path, fixture, acceptance_id="revoke-3", reviewer="Synthetic Platform Owner",
                         decision="revoke", sequence=3, predecessor=renewed["receipt_sha256"])
    append_review(registry, revoked)
    assert current_status(registry, revoked)["status"] == "revoked_uncheckpointed"
    assert reconcile_registry(registry, environment_id="synthetic-env")["head_decision"] == "revoke"


def test_acceptance_requires_complete_matching_packet_and_rejects_forged_report(tmp_path):
    packet_path, private_path, public_path, trust_path, trust_sha = _fixture(tmp_path)
    incomplete = build_packet(packet_id="incomplete", environment_id="synthetic-env",
                              prepared_by="test fixture", evidence=[])
    incomplete_path = tmp_path / "incomplete.json"
    incomplete_path.write_text(json.dumps(incomplete))
    with pytest.raises(ValueError, match="requires_complete_packet"):
        create_receipt(acceptance_id="should-block", environment_id="synthetic-env", packet_path=incomplete_path,
            reviewer_id="Synthetic Platform Owner", decision="accept", rationale="test",
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())

    verified, _ = _review(tmp_path, (packet_path, private_path, public_path, trust_path, trust_sha),
                          acceptance_id="accept-1", reviewer="Synthetic Platform Owner", decision="accept")
    registry = tmp_path / "owner-acceptance.jsonl"
    with pytest.raises(ValueError, match="requires_verified_report"):
        append_review(registry, dict(verified))


def test_acceptance_cli_indexes_accept_and_revoke(tmp_path, monkeypatch):
    from scripts import platform_owner_evidence_acceptance as cli
    packet_path, private_path, public_path, trust_path, trust_sha = _fixture(tmp_path)
    registry = tmp_path / "owner-acceptance.jsonl"
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["platform_owner_evidence_acceptance.py", *map(str, args)])
        assert cli.main() == 0
    expires = (datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace("+00:00", "Z")
    receipt_one = tmp_path / "cli-accept.json"
    signature_one = tmp_path / "cli-accept.signature.json"
    run("create", "--packet", packet_path, "--acceptance-id", "cli-accept-1",
        "--environment-id", "synthetic-env", "--reviewer-id", "Synthetic Platform Owner",
        "--decision", "accept", "--rationale", "CLI synthetic accept", "--expires-at", expires,
        "--output", receipt_one)
    run("sign", receipt_one, "--private-key", private_path, "--output", signature_one)
    common = ("--packet", packet_path, "--receipt", receipt_one, "--signature", signature_one,
              "--public-key", public_path, "--trust-manifest", trust_path,
              "--trust-manifest-sha256", trust_sha, "--environment-id", "synthetic-env")
    run("index", *common, "--registry", registry)
    first_digest = json.loads(receipt_one.read_text())["receipt_sha256"]

    receipt_two = tmp_path / "cli-revoke.json"
    signature_two = tmp_path / "cli-revoke.signature.json"
    run("create", "--packet", packet_path, "--acceptance-id", "cli-revoke-2",
        "--environment-id", "synthetic-env", "--reviewer-id", "Synthetic Platform Owner",
        "--decision", "revoke", "--rationale", "CLI synthetic revoke", "--expires-at", expires,
        "--sequence", "2", "--supersedes-receipt-sha256", first_digest, "--output", receipt_two)
    run("sign", receipt_two, "--private-key", private_path, "--output", signature_two)
    common_two = ("--packet", packet_path, "--receipt", receipt_two, "--signature", signature_two, *common[6:])
    run("index", *common_two, "--registry", registry)
    assert reconcile_registry(registry, environment_id="synthetic-env")["head_decision"] == "revoke"


def test_checkpoint_and_runtime_pin_cli_cover_current_acceptance_registry(tmp_path, monkeypatch):
    from scripts import platform_owner_evidence_acceptance_checkpoint as cli
    packet_path, acceptance_private, acceptance_public, acceptance_trust, acceptance_sha = _fixture(tmp_path)
    registry = tmp_path / "owner-acceptance.jsonl"
    acceptance, _ = _review(tmp_path, (packet_path, acceptance_private, acceptance_public,
        acceptance_trust, acceptance_sha), acceptance_id="accept-1", reviewer="Synthetic Platform Owner", decision="accept")
    append_review(registry, acceptance)

    key = Ed25519PrivateKey.generate()
    private = tmp_path / "custodian.private.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public = tmp_path / "custodian.public.pem"
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-custodian",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": key_id, "owner": "Synthetic Registry Custodian",
            "allowed_artifacts": [CHECKPOINT_KIND], "valid_from": "2020-01-01T00:00:00Z",
            "valid_until": "2099-01-01T00:00:00Z", "revoked": False}]}
    trust_path = tmp_path / "custodian.trust.json"
    trust_path.write_text(json.dumps(trust, sort_keys=True))
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    checkpoint = tmp_path / "owner-acceptance.checkpoint.json"
    signature = tmp_path / "owner-acceptance.checkpoint.signature.json"
    pin = tmp_path / "owner-acceptance.pin.json"

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["platform_owner_evidence_acceptance_checkpoint.py", *map(str, args)])
        assert cli.main() == 0
    common = ("--registry", registry, "--checkpoint", checkpoint, "--signature", signature,
        "--public-key", public, "--trust-manifest", trust_path,
        "--trust-manifest-sha256", trust_sha, "--environment-id", "synthetic-env")
    run("create", registry, "Synthetic Registry Custodian", "--trust-manifest", trust_path,
        "--trust-manifest-sha256", trust_sha, "--output", checkpoint)
    run("sign", checkpoint, "--private-key", private, "--output", signature)
    run("verify", *common)
    run("pin-create", *common, "--pinned-by", "test runtime operator",
        "--approval-reference", "synthetic-checkpoint", "--valid-for-seconds", "3600", "--output", pin)
    monkeypatch.setattr(cli, "_read_only_mount", lambda *_args, **_kwargs: {
        "mountpoint": str(tmp_path), "filesystem_type": "testfs", "mount_options": ["ro"], "super_options": ["ro"]})
    run("pin-verify", *common, "--pin", pin)

    next_receipt = create_receipt(acceptance_id="revoke-2", environment_id="synthetic-env",
        packet_path=packet_path, reviewer_id="Synthetic Platform Owner", decision="revoke",
        rationale="synthetic revoke", expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        sequence=2, supersedes_receipt_sha256=acceptance["receipt_sha256"])
    next_path = tmp_path / "revoke.json"
    next_path.write_text(json.dumps(next_receipt, sort_keys=True))
    next_sig_path = tmp_path / "revoke.signature.json"
    next_sig_path.write_text(json.dumps(sign_receipt(next_path, acceptance_private), sort_keys=True))
    next_verified = verify_receipt(packet_path=packet_path, receipt_path=next_path,
        signature_path=next_sig_path, public_key_path=acceptance_public,
        trust_manifest_path=acceptance_trust, trust_manifest_sha256=acceptance_sha,
        environment_id="synthetic-env")
    append_review(registry, next_verified)
    from scripts.platform_owner_evidence_acceptance_checkpoint import verify_registry_checkpoint
    with pytest.raises(ValueError, match="does_not_cover_current_registry"):
        verify_registry_checkpoint(registry_path=registry, checkpoint_path=checkpoint,
            signature_path=signature, public_key_path=public, trust_manifest_path=trust_path,
            trust_manifest_sha256=trust_sha, environment_id="synthetic-env")
    next_checkpoint = tmp_path / "owner-acceptance.next.checkpoint.json"
    next_signature = tmp_path / "owner-acceptance.next.signature.json"
    run("create", registry, "Synthetic Registry Custodian", "--trust-manifest", trust_path,
        "--trust-manifest-sha256", trust_sha, "--previous-checkpoint", checkpoint,
        "--previous-signature", signature, "--previous-public-key", public,
        "--previous-trust-manifest", trust_path, "--output", next_checkpoint)
    run("sign", next_checkpoint, "--private-key", private, "--output", next_signature)
    next_common = ("--registry", registry, "--checkpoint", next_checkpoint, "--signature", next_signature,
        "--public-key", public, "--trust-manifest", trust_path,
        "--trust-manifest-sha256", trust_sha, "--environment-id", "synthetic-env",
        "--previous-checkpoint", checkpoint, "--previous-signature", signature,
        "--previous-public-key", public, "--previous-trust-manifest", trust_path)
    run("verify", *next_common)
