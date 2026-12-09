import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import stat
import shutil

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.verify_trial_readiness_export import (
    ROOT, detached_signature_message, verify_detached_signature, verify_export, verify_file,
)
from scripts.verify_decision_review_comparison import verify_comparison_file
from scripts.verify_decision_review_compatibility_approval import verify_approval
from scripts.decision_review_approval_registry import append_verified_approval, validate_registry
from scripts.decision_review_registry_checkpoint import verify_checkpoint, load_checkpoint
from scripts.import_decision_review_checkpoint_receipt import import_receipt
from scripts.index_decision_review_checkpoint_receipt import append_receipt
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.index_external_governance_receipt import append_governance_receipt


def _digest(value, field):
    without_digest = {key: item for key, item in value.items() if key != field}
    return hashlib.sha256(json.dumps(
        without_digest, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()


def _handoff():
    value = {
        "schema": "aetherstack.trial-readiness-coordinator-handoff/1",
        "protocol": "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md",
        "protocol_sha256": "a" * 64,
        "registration_status": "incomplete",
        "completed_field_count": 0,
        "required_field_count": 1,
        "missing_or_placeholder_fields": ["Workload and task population"],
        "coverage_summary": {
            "open_owner_actions": 0,
            "actions_with_references": 0,
            "actions_without_references": 0,
            "latest_byte_pins_verified": 0,
            "latest_byte_pins_unverified": 0,
            "historical_references": 0,
        },
        "open_actions": [],
        "authorization": {
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
        },
        "evidence_boundary": "No evidence bytes are included.",
    }
    value["handoff_sha256"] = _digest(value, "handoff_sha256")
    return value


def _change_packet():
    value = {
        "schema": "aetherstack.trial-readiness-handoff-change-packet/1",
        "acknowledgement": {
            "audit_id": 7,
            "actor_sub": "coordinator-fixture",
            "occurred_at": "2026-12-06T00:00:00+00:00",
            "protocol_sha256": "a" * 64,
            "handoff_sha256": "b" * 64,
            "is_current": False,
        },
        "current_protocol_sha256": "a" * 64,
        "current_handoff_sha256": "c" * 64,
        "status": "changed_since_review",
        "change_count": 1,
        "changes": [{"category": "citation_count_changed", "field_name": "Workload", "owner": "Trial Coordinator", "before": 0, "after": 1}],
        "authorization": {
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
        },
        "evidence_boundary": "Sanitized metadata delta only.",
    }
    value["change_packet_sha256"] = _digest(value, "change_packet_sha256")
    return value


def test_offline_verifier_checks_handoff_shape_and_digest():
    verified = verify_export(_handoff())
    assert verified["valid"] is True
    assert verified["artifact_kind"] == "coordinator_handoff"
    assert verified["data_rights_verified"] is False
    assert "not established" in verified["issuer_authentication"]


def test_offline_verifier_checks_change_packet_shape_and_digest():
    verified = verify_export(_change_packet())
    assert verified["valid"] is True
    assert verified["artifact_kind"] == "coordinator_change_packet"
    assert verified["status"] == "changed_since_review"


@pytest.mark.parametrize("mutate, message", [
    (lambda packet: packet.update(handoff_sha256="f" * 64), "SHA-256 mismatch"),
    (lambda packet: packet["authorization"].update(data_rights_verified=True), "does not match"),
    (lambda packet: packet.update(unexpected="field"), "does not match"),
])
def test_offline_verifier_rejects_tampered_or_unsupported_handoffs(mutate, message):
    packet = _handoff()
    mutate(packet)
    with pytest.raises(ValueError, match=message):
        verify_export(packet)


def test_offline_verifier_rejects_change_packet_flag_mismatch():
    packet = _change_packet()
    packet["acknowledgement"]["is_current"] = True
    packet["change_packet_sha256"] = _digest(packet, "change_packet_sha256")
    with pytest.raises(ValueError, match="current flag"):
        verify_export(packet)


def test_offline_verifier_rejects_unsupported_schema():
    with pytest.raises(ValueError, match="unsupported"):
        verify_export({"schema": "unknown"})


def test_offline_verifier_rechecks_false_authorization_after_valid_digest():
    packet = _handoff()
    packet["authorization"]["data_rights_verified"] = True
    packet["handoff_sha256"] = _digest(packet, "handoff_sha256")
    with pytest.raises(ValueError, match="does not match"):
        verify_export(packet)


def test_offline_verifier_reads_regular_export_file_without_following_symlinks(tmp_path: Path):
    export = tmp_path / "handoff.json"
    export.write_text(json.dumps(_handoff()), encoding="utf-8")
    assert verify_file(export)["valid"] is True
    packet = tmp_path / "change-packet.json"
    packet.write_text(json.dumps(_change_packet()), encoding="utf-8")
    assert verify_file(packet)["artifact_kind"] == "coordinator_change_packet"
    symlink = tmp_path / "handoff-link.json"
    symlink.symlink_to(export)
    with pytest.raises((OSError, ValueError)):
        verify_file(symlink)


def test_offline_verifier_rejects_duplicate_json_properties(tmp_path: Path):
    export = tmp_path / "duplicate.json"
    export.write_text('{"schema":"unknown","schema":"unknown"}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        verify_file(export)


def test_verifier_cli_emits_machine_readable_success_and_failure(tmp_path: Path):
    script = ROOT / "scripts/verify_trial_readiness_export.py"
    export = tmp_path / "handoff.json"
    export.write_text(json.dumps(_handoff()), encoding="utf-8")
    valid = subprocess.run(
        [sys.executable, str(script), str(export)], cwd=ROOT,
        capture_output=True, text=True, check=False,
    )
    assert valid.returncode == 0, valid.stderr
    assert json.loads(valid.stdout)["valid"] is True
    export.write_text('{"schema":"unknown"}', encoding="utf-8")
    invalid = subprocess.run(
        [sys.executable, str(script), str(export)], cwd=ROOT,
        capture_output=True, text=True, check=False,
    )
    assert invalid.returncode == 2
    assert json.loads(invalid.stdout)["valid"] is False


def _signed_envelope(export):
    kind = "coordinator_handoff" if export["schema"].endswith("coordinator-handoff/1") else "coordinator_change_packet"
    digest_field = "handoff_sha256" if kind == "coordinator_handoff" else "change_packet_sha256"
    artifact_digest = export[digest_field]
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    signature = private_key.sign(detached_signature_message(kind, artifact_digest))
    envelope = {
        "schema": "aetherstack.trial-readiness-export-signature/1",
        "algorithm": "Ed25519",
        "artifact_kind": kind,
        "artifact_sha256": artifact_digest,
        "key_id": hashlib.sha256(public_der).hexdigest(),
        "signature_base64": base64.b64encode(signature).decode("ascii"),
    }
    return envelope, public_pem


def _trust_manifest(envelope, **overrides):
    key = {
        "key_id": envelope["key_id"], "owner": "Trial Operations",
        "allowed_artifacts": [envelope["artifact_kind"]],
        "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
        "revoked": False,
    }
    key.update(overrides.pop("key", {}))
    manifest = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "org-fixture-v1",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [key],
    }
    manifest.update(overrides)
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()


def test_detached_signature_verifies_export_digest_and_key_fingerprint():
    export = _handoff()
    envelope, public_key_pem = _signed_envelope(export)
    verified = verify_detached_signature(export, envelope, public_key_pem)
    assert verified["status"] == "verified"
    assert verified["algorithm"] == "Ed25519"
    assert verified["key_trust"].startswith("public-key provenance")


def test_detached_signature_rejects_wrong_artifact_key_and_signature():
    export = _handoff()
    envelope, public_key_pem = _signed_envelope(export)
    with pytest.raises(ValueError, match="does not bind"):
        verify_detached_signature(export, {**envelope, "artifact_sha256": "f" * 64}, public_key_pem)
    with pytest.raises(ValueError, match="signature key_id"):
        verify_detached_signature(export, {**envelope, "key_id": "e" * 64}, public_key_pem)
    with pytest.raises(ValueError, match="signature is invalid"):
        verify_detached_signature(export, {**envelope, "signature_base64": base64.b64encode(b"x" * 64).decode()}, public_key_pem)


def test_cli_verifies_optional_signature_envelope_and_public_key(tmp_path: Path):
    export = _handoff()
    envelope, public_key_pem = _signed_envelope(export)
    export_path = tmp_path / "handoff.json"
    signature_path = tmp_path / "handoff.sig.json"
    public_key_path = tmp_path / "trusted-public-key.pem"
    export_path.write_text(json.dumps(export), encoding="utf-8")
    signature_path.write_text(json.dumps(envelope), encoding="utf-8")
    public_key_path.write_bytes(public_key_pem)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_trial_readiness_export.py"), str(export_path),
         "--signature", str(signature_path), "--public-key", str(public_key_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["signature_verification"]["status"] == "verified"
    assert "trust must be established externally" in report["issuer_authentication"]


def test_cli_accepts_only_pinned_scoped_organization_trust_manifest(tmp_path: Path):
    export = _handoff()
    envelope, public_pem = _signed_envelope(export)
    manifest_bytes = _trust_manifest(envelope)
    export_path, signature_path = tmp_path / "export.json", tmp_path / "signature.json"
    key_path, manifest_path = tmp_path / "public.pem", tmp_path / "trust.json"
    export_path.write_text(json.dumps(export), encoding="utf-8")
    signature_path.write_text(json.dumps(envelope), encoding="utf-8")
    key_path.write_bytes(public_pem)
    manifest_path.write_bytes(manifest_bytes)
    args = [sys.executable, str(ROOT / "scripts/verify_trial_readiness_export.py"), str(export_path),
            "--signature", str(signature_path), "--public-key", str(key_path),
            "--trust-manifest", str(manifest_path), "--trust-manifest-sha256", hashlib.sha256(manifest_bytes).hexdigest()]
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["signature_verification"]["trust"]["status"] == "trusted_by_pinned_manifest"
    assert report["signature_verification"]["trust"]["owner"] == "Trial Operations"
    assert "pin provenance must be independently established" in report["issuer_authentication"]

    for bad_bytes, expected_pin in [
        (manifest_bytes, "0" * 64),
        (_trust_manifest(envelope, key={"revoked": True}), None),
        (_trust_manifest(envelope, key={"allowed_artifacts": ["coordinator_change_packet"]}), None),
        (_trust_manifest(envelope, expires_at="2020-01-02T00:00:00Z"), None),
    ]:
        manifest_path.write_bytes(bad_bytes)
        pin = expected_pin or hashlib.sha256(bad_bytes).hexdigest()
        rejected = subprocess.run(args[:-1] + [pin], cwd=ROOT, capture_output=True, text=True, check=False)
        assert rejected.returncode == 2
        assert json.loads(rejected.stdout)["valid"] is False


def test_repeatability_comparison_signature_requires_independently_pinned_owner_policy(tmp_path: Path):
    comparison = {
        "schema": "aetherstack.decision-review-repeatability-comparison/1", "valid_input": True,
        "left": {"manifest_sha256": "1" * 64, "file_sha256": "2" * 64,
                 "origin_packet_sha256": "3" * 64, "calculation_implementation": {"version": "v1"}},
        "right": {"manifest_sha256": "4" * 64, "file_sha256": "5" * 64,
                  "origin_packet_sha256": "6" * 64, "calculation_implementation": {"version": "v2"}},
        "same_implementation": False, "projection_comparison": {},
        "reviewer_disposition": {"compatibility": "comparable", "reviewer_id": "Trial Operations",
                                  "rationale": "Fixture only", "authenticated": False,
                                  "cross_version_compatibility_asserted_by_reviewer": True},
        "comparison_interpretable": False, "second_person_approval_required": True,
        "source_evidence_reauthenticated": False,
        "task_rows_included": False, "authorization_changed": False, "data_rights_verified": False,
        "held_out_execution_authorized": False, "production_access_granted": False,
    }
    comparison["comparison_sha256"] = _digest(comparison, "comparison_sha256")
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(encoding=serialization.Encoding.PEM,
                                         format=serialization.PublicFormat.SubjectPublicKeyInfo)
    public_der = public_key.public_bytes(encoding=serialization.Encoding.DER,
                                         format=serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    kind = "decision_review_repeatability_comparison"
    message = f"aetherstack-decision-review-repeatability-comparison-signature-v1\0{kind}\0{comparison['comparison_sha256']}".encode()
    envelope = {
        "schema": "aetherstack.decision-review-repeatability-comparison-signature/1",
        "algorithm": "Ed25519", "artifact_kind": kind, "artifact_sha256": comparison["comparison_sha256"],
        "key_id": key_id, "signature_base64": base64.b64encode(private_key.sign(message)).decode(),
    }
    comparison_path, signature_path = tmp_path / "comparison.json", tmp_path / "signature.json"
    key_path, trust_path = tmp_path / "public.pem", tmp_path / "trust.json"
    private_path, signed_path = tmp_path / "private.pem", tmp_path / "signed-envelope.json"
    comparison_path.write_text(json.dumps(comparison), encoding="utf-8")
    signature_path.write_text(json.dumps(envelope), encoding="utf-8")
    key_path.write_bytes(public_pem)
    private_path.write_bytes(private_key.private_bytes(
        encoding=serialization.Encoding.PEM, format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ))
    signed = subprocess.run(
        [sys.executable, str(ROOT / "scripts/sign_decision_review_comparison.py"), str(comparison_path),
         "--private-key", str(private_path), "--output", str(signed_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert signed.returncode == 0, signed.stderr + signed.stdout
    assert signed_path.stat().st_mode & 0o777 == 0o600
    assert json.loads(signed_path.read_text()) == envelope
    verified_signature_only = verify_comparison_file(comparison_path, signature_path, key_path)
    assert verified_signature_only["signature_verification"]["status"] == "verified"
    assert verified_signature_only["reviewer_identity_authenticated"] is False
    trust_bytes = _trust_manifest(envelope)
    trust_path.write_bytes(trust_bytes)
    trusted = verify_comparison_file(
        comparison_path, signature_path, key_path, trust_manifest_path=trust_path,
        expected_trust_manifest_sha256=hashlib.sha256(trust_bytes).hexdigest(),
    )
    assert trusted["reviewer_identity_authenticated"] is True
    assert trusted["trust"]["owner"] == "Trial Operations"

    approval_path = tmp_path / "second-review-approval.json"
    approval_result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/create_decision_review_compatibility_approval.py"),
         str(comparison_path), "--second-reviewer-id", "Review Officer", "--rationale",
         "Reviewed implementation fingerprints and migration rationale.", "--output", str(approval_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert approval_result.returncode == 0, approval_result.stderr + approval_result.stdout
    assert approval_path.stat().st_mode & 0o777 == 0o600
    second_private = Ed25519PrivateKey.generate()
    second_public_pem = second_private.public_key().public_bytes(
        encoding=serialization.Encoding.PEM, format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    second_der = second_private.public_key().public_bytes(
        encoding=serialization.Encoding.DER, format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    second_key_id = hashlib.sha256(second_der).hexdigest()
    second_private_path, second_public_path = tmp_path / "second-private.pem", tmp_path / "second-public.pem"
    second_private_path.write_bytes(second_private.private_bytes(
        encoding=serialization.Encoding.PEM, format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ))
    second_public_path.write_bytes(second_public_pem)
    approval_signature_path = tmp_path / "second-signature.json"
    second_signed = subprocess.run(
        [sys.executable, str(ROOT / "scripts/sign_decision_review_compatibility_approval.py"),
         str(approval_path), "--private-key", str(second_private_path), "--output", str(approval_signature_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert second_signed.returncode == 0, second_signed.stderr + second_signed.stdout
    trust_manifest = json.loads(trust_bytes)
    trust_manifest["keys"].append({
        "key_id": second_key_id, "owner": "Review Officer",
        "allowed_artifacts": ["decision_review_compatibility_approval", "decision_review_registry_checkpoint"],
        "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
        "revoked": False,
    })
    trust_bytes = json.dumps(trust_manifest, sort_keys=True, separators=(",", ":")).encode()
    trust_path.write_bytes(trust_bytes)
    checkpoint_trust_path = tmp_path / "checkpoint-trust.json"
    checkpoint_trust_path.write_bytes(trust_bytes)
    checkpoint_trust_pin = hashlib.sha256(trust_bytes).hexdigest()
    complete = verify_approval(
        comparison_path, signature_path, key_path, approval_path, approval_signature_path,
        second_public_path, trust_path, hashlib.sha256(trust_bytes).hexdigest(),
    )
    assert complete["valid_second_person_approval"] is True
    assert complete["primary_identity_authenticated"] is True
    assert complete["second_identity_authenticated"] is True
    assert complete["authorization_changed"] is False
    registry_path = tmp_path / "compatibility-reviews.jsonl"
    registry_record = append_verified_approval(registry_path, complete)
    assert registry_record["sequence"] == 1
    assert registry_path.stat().st_mode & 0o777 == 0o600
    assert len(validate_registry(registry_path.read_bytes())) == 1
    registry_check = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_decision_review_approval_registry.py"), str(registry_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert registry_check.returncode == 0, registry_check.stderr
    assert json.loads(registry_check.stdout)["entry_count"] == 1
    with pytest.raises(ValueError, match="already_registered"):
        append_verified_approval(registry_path, complete)

    checkpoint1_path, checkpoint1_signature = tmp_path / "checkpoint-1.json", tmp_path / "checkpoint-1.signature.json"
    created_checkpoint1 = subprocess.run(
        [sys.executable, str(ROOT / "scripts/create_decision_review_registry_checkpoint.py"), str(registry_path),
         "--checkpoint-owner-id", "Review Officer", "--trust-manifest", str(checkpoint_trust_path),
         "--trust-manifest-sha256", checkpoint_trust_pin, "--output", str(checkpoint1_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert created_checkpoint1.returncode == 0, created_checkpoint1.stderr + created_checkpoint1.stdout
    signed_checkpoint1 = subprocess.run(
        [sys.executable, str(ROOT / "scripts/sign_decision_review_registry_checkpoint.py"), str(checkpoint1_path),
         "--private-key", str(second_private_path), "--output", str(checkpoint1_signature)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert signed_checkpoint1.returncode == 0, signed_checkpoint1.stderr + signed_checkpoint1.stdout
    checkpoint1_verification = verify_checkpoint(
        checkpoint1_path, checkpoint1_signature, second_public_path, registry_path,
        checkpoint_trust_path, checkpoint_trust_pin,
    )
    assert checkpoint1_verification["valid_checkpoint"] is True
    assert checkpoint1_verification["entry_count"] == 1
    external_registry_snapshot = tmp_path / "external-registry-snapshot.jsonl"
    external_registry_snapshot.write_bytes(registry_path.read_bytes())

    later_verification = {**complete, "approval_sha256": "a" * 64}
    append_verified_approval(registry_path, later_verification)
    checkpoint2_path, checkpoint2_signature = tmp_path / "checkpoint-2.json", tmp_path / "checkpoint-2.signature.json"
    created_checkpoint2 = subprocess.run(
        [sys.executable, str(ROOT / "scripts/create_decision_review_registry_checkpoint.py"), str(registry_path),
         "--checkpoint-owner-id", "Review Officer", "--output", str(checkpoint2_path),
         "--previous-checkpoint", str(checkpoint1_path), "--previous-signature", str(checkpoint1_signature),
         "--previous-public-key", str(second_public_path), "--previous-trust-manifest", str(checkpoint_trust_path),
         "--previous-trust-manifest-sha256", checkpoint_trust_pin,
         "--trust-manifest", str(checkpoint_trust_path), "--trust-manifest-sha256", checkpoint_trust_pin],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert created_checkpoint2.returncode == 0, created_checkpoint2.stderr + created_checkpoint2.stdout
    assert load_checkpoint(checkpoint2_path)["sequence"] == 2
    signed_checkpoint2 = subprocess.run(
        [sys.executable, str(ROOT / "scripts/sign_decision_review_registry_checkpoint.py"), str(checkpoint2_path),
         "--private-key", str(second_private_path), "--output", str(checkpoint2_signature)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert signed_checkpoint2.returncode == 0, signed_checkpoint2.stderr + signed_checkpoint2.stdout
    assert verify_checkpoint(checkpoint1_path, checkpoint1_signature, second_public_path, registry_path,
                             checkpoint_trust_path, checkpoint_trust_pin)["registry_has_later_entries"] is True
    assert verify_checkpoint(checkpoint2_path, checkpoint2_signature, second_public_path, registry_path,
                             checkpoint_trust_path, checkpoint_trust_pin)["entry_count"] == 2

    custodian_private = Ed25519PrivateKey.generate()
    custodian_public = custodian_private.public_key()
    custodian_pem = custodian_public.public_bytes(encoding=serialization.Encoding.PEM,
                                                 format=serialization.PublicFormat.SubjectPublicKeyInfo)
    custodian_der = custodian_public.public_bytes(encoding=serialization.Encoding.DER,
                                                 format=serialization.PublicFormat.SubjectPublicKeyInfo)
    custodian_key_id = hashlib.sha256(custodian_der).hexdigest()
    checkpoint1 = load_checkpoint(checkpoint1_path)
    receipt = {
        "schema": "aetherstack.decision-review-checkpoint-acceptance-receipt/1",
        "receipt_id": "audit-fixture-001", "custodian_id": "External Audit Custodian",
        "accepted_at": "2026-12-06T00:00:00Z", "acceptance_reference": "audit-store://fixture/001",
        "checkpoint_sha256": checkpoint1["checkpoint_sha256"],
        "checkpoint_signature_sha256": hashlib.sha256(checkpoint1_signature.read_bytes()).hexdigest(),
        "registry_sha256": checkpoint1["registry_sha256"], "entry_count": checkpoint1["entry_count"],
        "accepted": True,
    }
    receipt["receipt_sha256"] = _digest(receipt, "receipt_sha256")
    receipt_kind = "decision_review_checkpoint_acceptance_receipt"
    receipt_message = f"aetherstack-decision-review-checkpoint-acceptance-signature-v1\0{receipt_kind}\0{receipt['receipt_sha256']}".encode()
    receipt_envelope = {
        "schema": "aetherstack.decision-review-checkpoint-acceptance-signature/1", "algorithm": "Ed25519",
        "artifact_kind": receipt_kind, "artifact_sha256": receipt["receipt_sha256"],
        "key_id": custodian_key_id, "signature_base64": base64.b64encode(custodian_private.sign(receipt_message)).decode(),
    }
    custodian_trust = json.loads(trust_bytes)
    custodian_trust["keys"].append({
        "key_id": custodian_key_id, "owner": "External Audit Custodian",
        "allowed_artifacts": [receipt_kind, "decision_review_checkpoint_retention_receipt"], "valid_from": "2020-01-01T00:00:00Z",
        "valid_until": "2099-01-01T00:00:00Z", "revoked": False,
    })
    trust_bytes = json.dumps(custodian_trust, sort_keys=True, separators=(",", ":")).encode()
    trust_path.write_bytes(trust_bytes)
    with pytest.raises(ValueError, match="checkpoint_trust_manifest_pin_mismatch"):
        verify_checkpoint(checkpoint1_path, checkpoint1_signature, second_public_path, registry_path,
                          trust_path, hashlib.sha256(trust_bytes).hexdigest())
    receipt_path, receipt_signature_path = tmp_path / "acceptance-receipt.json", tmp_path / "acceptance-receipt.signature.json"
    custodian_key_path = tmp_path / "custodian-public.pem"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    receipt_signature_path.write_text(json.dumps(receipt_envelope), encoding="utf-8")
    custodian_key_path.write_bytes(custodian_pem)
    imported_receipt = import_receipt(
        receipt_path, receipt_signature_path, custodian_key_path, checkpoint1_path,
        checkpoint1_signature, second_public_path, registry_path, trust_path,
        hashlib.sha256(trust_bytes).hexdigest(), checkpoint_trust_path, checkpoint_trust_pin,
    )
    assert imported_receipt["external_receipt_claim_verified"] is True
    assert imported_receipt["external_storage_independently_observed"] is False
    retention_receipt = {
        "schema": "aetherstack.decision-review-checkpoint-retention-receipt/1",
        "receipt_id": "retention-fixture-001", "custodian_id": "External Audit Custodian",
        "recorded_at": "2026-12-06T00:00:00Z", "retention_until": "2099-01-01T00:00:00Z",
        "retention_reference": "audit-vault://fixture/001", "checkpoint_sha256": checkpoint1["checkpoint_sha256"],
        "checkpoint_signature_sha256": hashlib.sha256(checkpoint1_signature.read_bytes()).hexdigest(),
        "registry_sha256": checkpoint1["registry_sha256"], "entry_count": checkpoint1["entry_count"],
        "event": "retained",
    }
    retention_receipt["receipt_sha256"] = _digest(retention_receipt, "receipt_sha256")
    retention_kind = "decision_review_checkpoint_retention_receipt"
    retention_message = f"aetherstack-external-governance-receipt-v1\0{retention_kind}\0{retention_receipt['receipt_sha256']}".encode()
    retention_signature = {
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": retention_kind, "artifact_sha256": retention_receipt["receipt_sha256"],
        "key_id": custodian_key_id, "signature_base64": base64.b64encode(custodian_private.sign(retention_message)).decode(),
    }
    retention_path, retention_signature_path = tmp_path / "retention-receipt.json", tmp_path / "retention-signature.json"
    retention_path.write_text(json.dumps(retention_receipt), encoding="utf-8")
    retention_signature_path.write_text(json.dumps(retention_signature), encoding="utf-8")
    retention_report = verify_receipt(
        retention_path, retention_signature_path, custodian_key_path, trust_path,
        hashlib.sha256(trust_bytes).hexdigest(), checkpoint_path=checkpoint1_path,
        checkpoint_signature_path=checkpoint1_signature, checkpoint_public_key_path=second_public_path,
        registry_path=registry_path, checkpoint_trust_manifest_path=checkpoint_trust_path,
        checkpoint_trust_manifest_sha256=checkpoint_trust_pin,
    )
    assert retention_report["retention_claim_authenticated"] is True
    assert retention_report["external_storage_independently_observed"] is False
    indexed_retention = append_governance_receipt(registry_path, retention_report)
    assert indexed_retention["sequence"] == 3
    assert len(validate_registry(registry_path.read_bytes())) == 3
    restored_registry = tmp_path / "restored-compatibility-reviews.jsonl"
    restored = subprocess.run(
        [sys.executable, str(ROOT / "scripts/restore_decision_review_registry.py"),
         str(external_registry_snapshot), str(checkpoint1_path), str(restored_registry),
         "--checkpoint-signature", str(checkpoint1_signature), "--checkpoint-public-key", str(second_public_path),
         "--checkpoint-trust-manifest", str(checkpoint_trust_path), "--checkpoint-trust-manifest-sha256", checkpoint_trust_pin,
         "--retention-receipt", str(retention_path), "--retention-signature", str(retention_signature_path),
         "--custodian-public-key", str(custodian_key_path), "--custodian-trust-manifest", str(trust_path),
         "--custodian-trust-manifest-sha256", hashlib.sha256(trust_bytes).hexdigest()],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert restored.returncode == 0, restored.stderr + restored.stdout
    assert restored_registry.read_bytes() == external_registry_snapshot.read_bytes()
    assert restored_registry.stat().st_mode & 0o777 == 0o600

    package_root = tmp_path / "recovery-package"
    package_root.mkdir(mode=0o700)
    package_sources = {
        "registry-snapshot": external_registry_snapshot,
        "checkpoint": checkpoint1_path,
        "checkpoint-signature": checkpoint1_signature,
        "checkpoint-public-key": second_public_path,
        "checkpoint-trust-manifest": checkpoint_trust_path,
        "retention-receipt": retention_path,
        "retention-signature": retention_signature_path,
        "custodian-public-key": custodian_key_path,
        "custodian-trust-manifest": trust_path,
    }
    package_files = {}
    for role, source in package_sources.items():
        target = package_root / f"{role}.json"
        shutil.copyfile(source, target)
        package_files[role] = target
    package_manifest = package_root / "recovery-package.json"
    create_args = [sys.executable, str(ROOT / "scripts/create_decision_review_recovery_package_manifest.py"),
                   "--package-root", str(package_root), "--output", str(package_manifest),
                   "--checkpoint-trust-manifest-sha256", checkpoint_trust_pin,
                   "--custodian-trust-manifest-sha256", hashlib.sha256(trust_bytes).hexdigest()]
    for role, path in package_files.items():
        create_args.extend(["--" + role, str(path)])
    package_created = subprocess.run(create_args, cwd=ROOT, capture_output=True, text=True, check=False)
    assert package_created.returncode == 0, package_created.stderr + package_created.stdout
    package_restore_path = tmp_path / "package-restored-registry.jsonl"
    package_verified = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_decision_review_recovery_package.py"), str(package_manifest),
         "--checkpoint-trust-manifest-sha256", checkpoint_trust_pin,
         "--custodian-trust-manifest-sha256", hashlib.sha256(trust_bytes).hexdigest(),
         "--restore-to", str(package_restore_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert package_verified.returncode == 0, package_verified.stderr + package_verified.stdout
    assert package_restore_path.read_bytes() == external_registry_snapshot.read_bytes()
    package_snapshot = package_files["registry-snapshot"]
    original_snapshot = package_snapshot.read_bytes()
    package_snapshot.write_bytes(original_snapshot + b"tamper")
    tampered_package = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_decision_review_recovery_package.py"), str(package_manifest),
         "--checkpoint-trust-manifest-sha256", checkpoint_trust_pin,
         "--custodian-trust-manifest-sha256", hashlib.sha256(trust_bytes).hexdigest()],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert tampered_package.returncode == 2
    package_snapshot.write_bytes(original_snapshot)
    incomplete = json.loads(package_manifest.read_text())
    incomplete["files"] = [item for item in incomplete["files"] if item["role"] != "retention_signature"]
    incomplete["package_manifest_sha256"] = _digest(incomplete, "package_manifest_sha256")
    incomplete_path = package_root / "incomplete-package.json"
    incomplete_path.write_text(json.dumps(incomplete), encoding="utf-8")
    incomplete_result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_decision_review_recovery_package.py"), str(incomplete_path),
         "--checkpoint-trust-manifest-sha256", checkpoint_trust_pin,
         "--custodian-trust-manifest-sha256", hashlib.sha256(trust_bytes).hexdigest()],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert incomplete_result.returncode == 2

    receipt_index_path = registry_path
    indexed_receipt = append_receipt(receipt_index_path, imported_receipt)
    assert indexed_receipt["sequence"] == 4
    assert receipt_index_path.stat().st_mode & 0o777 == 0o600
    index_check = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_decision_review_checkpoint_receipt_index.py"),
         str(receipt_index_path)], cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert index_check.returncode == 0, index_check.stderr
    assert json.loads(index_check.stdout)["entry_count"] == 4
    with pytest.raises(ValueError, match="already_indexed"):
        append_receipt(receipt_index_path, imported_receipt)
    registry_path.write_bytes(registry_path.read_bytes().replace(b"Review Officer", b"Review Official"))
    with pytest.raises(ValueError, match="hash_chain_invalid"):
        validate_registry(registry_path.read_bytes())
    with pytest.raises(ValueError, match="distinct signing keys"):
        verify_approval(
            comparison_path, signature_path, key_path, approval_path, approval_signature_path,
            key_path, trust_path, hashlib.sha256(trust_bytes).hexdigest(),
        )

    with pytest.raises(ValueError, match="does not match"):
        wrong_owner = _trust_manifest(envelope, key={"owner": "Different Owner"})
        trust_path.write_bytes(wrong_owner)
        verify_comparison_file(comparison_path, signature_path, key_path, trust_manifest_path=trust_path,
                               expected_trust_manifest_sha256=hashlib.sha256(wrong_owner).hexdigest())


def test_manifest_publisher_canonicalizes_and_never_overwrites(tmp_path: Path):
    export = _handoff()
    envelope, _ = _signed_envelope(export)
    draft = _trust_manifest(envelope)
    draft_path, output_path = tmp_path / "draft.json", tmp_path / "published.json"
    draft_path.write_bytes(draft)
    cmd = [sys.executable, str(ROOT / "scripts/publish_trial_readiness_trust_manifest.py"),
           str(draft_path), "--output", str(output_path)]
    first = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
    assert first.returncode == 0, first.stderr
    report = json.loads(first.stdout)
    assert report["pin_must_be_independently_approved"] is True
    assert stat.S_IMODE(output_path.stat().st_mode) == 0o600
    first_bytes = output_path.read_bytes()
    assert report["manifest_sha256"] == hashlib.sha256(first_bytes).hexdigest()

    second_path = tmp_path / "published-again.json"
    repeated = subprocess.run(cmd[:-1] + [str(second_path)], cwd=ROOT, capture_output=True, text=True, check=False)
    assert repeated.returncode == 0, repeated.stderr
    assert second_path.read_bytes() == first_bytes

    refused = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
    assert refused.returncode == 2
    assert output_path.read_bytes() == first_bytes


@pytest.mark.parametrize("manifest, message", [
    (lambda env: _trust_manifest(env, key={"valid_until": "2019-01-01T00:00:00Z"}), "key_expiry"),
    (lambda env: _trust_manifest(env, expires_at="2019-01-01T00:00:00Z"), "manifest_expiry"),
    (lambda env: _trust_manifest(env, keys=[
        {"key_id": env["key_id"], "owner": "A", "allowed_artifacts": [env["artifact_kind"]],
         "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False},
        {"key_id": env["key_id"], "owner": "B", "allowed_artifacts": [env["artifact_kind"]],
         "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False},
    ]), "duplicate_signer"),
])
def test_manifest_publisher_rejects_invalid_reviewed_drafts(tmp_path: Path, manifest, message):
    envelope, _ = _signed_envelope(_handoff())
    raw = manifest(envelope)
    draft = tmp_path / "draft.json"
    output = tmp_path / "published.json"
    draft.write_bytes(raw)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/publish_trial_readiness_trust_manifest.py"),
         str(draft), "--output", str(output)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert message in result.stderr
    assert not output.exists()


def test_read_only_manifest_transition_reports_changes_without_approval(tmp_path: Path):
    envelope, _ = _signed_envelope(_handoff())
    original = json.loads(_trust_manifest(envelope))
    retired = {**original["keys"][0], "key_id": "d" * 64, "owner": "Retired Owner"}
    original["keys"].append(retired)
    proposed = json.loads(json.dumps(original))
    proposed["manifest_id"] = "org-fixture-v2"
    proposed["keys"] = [proposed["keys"][0], {
        **original["keys"][0], "key_id": "e" * 64, "owner": "New Owner",
        "allowed_artifacts": ["coordinator_change_packet"],
    }]
    proposed["keys"][0]["revoked"] = True
    proposed["keys"][0]["allowed_artifacts"] = ["coordinator_change_packet"]
    current_path, proposed_path = tmp_path / "current.json", tmp_path / "proposed.json"
    current_path.write_text(json.dumps(original), encoding="utf-8")
    proposed_path.write_text(json.dumps(proposed), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/review_trial_readiness_trust_transition.py"),
         str(current_path), str(proposed_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["review_required"] is True
    assert report["proposed_manifest_approved"] is False
    assert report["proposed_manifest_active"] is False
    assert report["authorization_changed"] is False
    assert report["policy_findings_are_advisory"] is True
    assert "active_signer_revoked" in {item["code"] for item in report["policy_findings"]}
    assert "issue_time_not_advanced" in {item["code"] for item in report["policy_findings"]}
    assert report["added_signers"][0]["key_id"] == "e" * 64
    assert report["removed_signers"][0]["key_id"] == "d" * 64
    changed = report["changed_signers"][0]
    assert changed["key_id"] == envelope["key_id"]
    assert changed["changes"]["revoked"] == {"before": False, "after": True}
    assert "allowed_artifacts" in changed["changes"]

    rollover_path = tmp_path / "trust-rollover.json"
    current_sha = hashlib.sha256(current_path.read_bytes()).hexdigest()
    proposed_sha = hashlib.sha256(proposed_path.read_bytes()).hexdigest()
    rollover = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trust_manifest_rollover_packet.py"),
         str(current_path), str(proposed_path), "--current-manifest-sha256", current_sha,
         "--proposed-manifest-sha256", proposed_sha, "--output", str(rollover_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rollover.returncode == 0, rollover.stderr + rollover.stdout
    rollover_report = json.loads(rollover_path.read_text())
    assert rollover_report["exact_bytes_match_supplied_digests"] is True
    assert rollover_report["proposed_pin_independently_approved"] is False
    assert rollover_report["proposed_manifest_activated"] is False
    assert rollover_path.stat().st_mode & 0o777 == 0o600
    wrong_pin = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trust_manifest_rollover_packet.py"),
         str(current_path), str(proposed_path), "--current-manifest-sha256", current_sha,
         "--proposed-manifest-sha256", "0" * 64, "--output", str(tmp_path / "bad-rollover.json")],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert wrong_pin.returncode == 2

    bad_path = tmp_path / "symlink.json"
    bad_path.symlink_to(proposed_path)
    rejected = subprocess.run(
        [sys.executable, str(ROOT / "scripts/review_trial_readiness_trust_transition.py"),
         str(current_path), str(bad_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rejected.returncode == 2


def test_transition_policy_warns_on_reactivated_revoked_key_and_shortened_expiry(tmp_path: Path):
    envelope, _ = _signed_envelope(_handoff())
    current = json.loads(_trust_manifest(envelope, key={"revoked": True}))
    proposed = json.loads(_trust_manifest(envelope, expires_at="2098-01-01T00:00:00Z"))
    proposed["manifest_id"] = "org-fixture-v2"
    proposed["issued_at"] = "2021-01-01T00:00:00Z"
    current_path, proposed_path = tmp_path / "old.json", tmp_path / "new.json"
    current_path.write_text(json.dumps(current), encoding="utf-8")
    proposed_path.write_text(json.dumps(proposed), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/review_trial_readiness_trust_transition.py"),
         str(current_path), str(proposed_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    codes = {item["code"] for item in json.loads(result.stdout)["policy_findings"]}
    assert "revoked_signer_reactivated" in codes
    assert "manifest_expiry_shortened" in codes


def test_multi_generation_trust_lineage_binds_pins_and_finds_removed_key_reintroduction(tmp_path: Path):
    envelope, _ = _signed_envelope(_handoff())
    first = json.loads(_trust_manifest(envelope))
    first["manifest_id"] = "lineage-v1"
    first["issued_at"] = "2020-01-01T00:00:00Z"
    second = json.loads(_trust_manifest(envelope))
    second["manifest_id"] = "lineage-v2"
    second["issued_at"] = "2021-01-01T00:00:00Z"
    second["keys"] = [{
        "key_id": "e" * 64, "owner": "Replacement", "allowed_artifacts": ["coordinator_handoff"],
        "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False,
    }]
    third = json.loads(_trust_manifest(envelope))
    third["manifest_id"] = "lineage-v3"
    third["issued_at"] = "2022-01-01T00:00:00Z"
    paths = [tmp_path / f"lineage-v{i}.json" for i in (1, 2, 3)]
    for path, value in zip(paths, (first, second, third)):
        path.write_text(json.dumps(value), encoding="utf-8")
    pins = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/review_trust_manifest_lineage.py"),
         "--generation", str(paths[0]), pins[0], "--generation", str(paths[1]), pins[1],
         "--generation", str(paths[2]), pins[2]],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["supplied_pins_match_exact_bytes"] is True
    assert report["all_generation_pins_independently_approved"] is False
    assert "removed_key_reintroduced_later" in {item["code"] for item in report["lineage_findings"]}
    rejected = subprocess.run(
        [sys.executable, str(ROOT / "scripts/review_trust_manifest_lineage.py"),
         "--generation", str(paths[0]), "0" * 64, "--generation", str(paths[1]), pins[1]],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rejected.returncode == 2


def test_external_manifest_pin_approval_receipt_authenticates_exact_rollover_candidate(tmp_path: Path):
    export = _handoff()
    envelope, _ = _signed_envelope(export)
    current = json.loads(_trust_manifest(envelope))
    current["keys"][0]["allowed_artifacts"].append("trust_manifest_pin_approval_receipt")
    proposed = json.loads(json.dumps(current))
    proposed["manifest_id"] = "org-fixture-rollover-v2"
    proposed["issued_at"] = "2021-01-01T00:00:00Z"
    current_path, proposed_path = tmp_path / "current-trust.json", tmp_path / "proposed-trust.json"
    current_path.write_text(json.dumps(current), encoding="utf-8")
    proposed_path.write_text(json.dumps(proposed), encoding="utf-8")
    current_sha = hashlib.sha256(current_path.read_bytes()).hexdigest()
    proposed_sha = hashlib.sha256(proposed_path.read_bytes()).hexdigest()
    rollover_path = tmp_path / "rollover-packet.json"
    built = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trust_manifest_rollover_packet.py"),
         str(current_path), str(proposed_path), "--current-manifest-sha256", current_sha,
         "--proposed-manifest-sha256", proposed_sha, "--output", str(rollover_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert built.returncode == 0, built.stderr + built.stdout
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(encoding=serialization.Encoding.PEM,
                                        format=serialization.PublicFormat.SubjectPublicKeyInfo)
    public_der = public_key.public_bytes(encoding=serialization.Encoding.DER,
                                        format=serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    # Trust the proposed approver key from the current, independently pinned policy.
    current["keys"].append({
        "key_id": key_id, "owner": "Manifest Approver",
        "allowed_artifacts": ["trust_manifest_pin_approval_receipt"],
        "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
        "revoked": False,
    })
    # Rebuild exact source bytes and rollover packet after the currently pinned policy change.
    current_path.write_text(json.dumps(current), encoding="utf-8")
    current_sha = hashlib.sha256(current_path.read_bytes()).hexdigest()
    rollover_path = tmp_path / "rollover-packet-current-policy.json"
    built = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trust_manifest_rollover_packet.py"),
         str(current_path), str(proposed_path), "--current-manifest-sha256", current_sha,
         "--proposed-manifest-sha256", proposed_sha, "--output", str(rollover_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert built.returncode == 0, built.stderr + built.stdout
    rollover = json.loads(rollover_path.read_text())
    trust_path = tmp_path / "current-pinned-trust.json"
    trust_path.write_bytes(current_path.read_bytes())
    trust_pin = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    receipt = {
        "schema": "aetherstack.trust-manifest-pin-approval-receipt/1",
        "receipt_id": "pin-approval-001", "approver_id": "Manifest Approver",
        "approved_at": "2026-12-06T00:00:00Z", "approval_reference": "governance-ticket://approved/001",
        "rollover_packet_sha256": rollover["rollover_packet_sha256"],
        "manifest_id": proposed["manifest_id"], "manifest_sha256": proposed_sha,
        "previous_manifest_sha256": current_sha, "decision": "approved",
    }
    receipt["receipt_sha256"] = _digest(receipt, "receipt_sha256")
    kind = "trust_manifest_pin_approval_receipt"
    message = f"aetherstack-external-governance-receipt-v1\0{kind}\0{receipt['receipt_sha256']}".encode()
    signature = {
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": kind, "artifact_sha256": receipt["receipt_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(private_key.sign(message)).decode(),
    }
    receipt_path, signature_path, key_path = tmp_path / "pin-receipt.json", tmp_path / "pin-receipt.sig.json", tmp_path / "approver.pem"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    signature_path.write_text(json.dumps(signature), encoding="utf-8")
    key_path.write_bytes(public_pem)
    result = verify_receipt(receipt_path, signature_path, key_path, trust_path, trust_pin,
                            manifest_path=proposed_path, rollover_packet_path=rollover_path)
    assert result["pin_approval_authenticated"] is True
    assert result["manifest_activated"] is False
    # The key-custody verifier consumes this same signed receipt through exact
    # artifacts referenced by its operator handoff.
    import shutil
    from scripts.operator_key_custody_handoff import create_handoff
    evidence_root = tmp_path / "key-custody-evidence"
    evidence_root.mkdir()
    evidence_sources = {
        "current_policy_pin_provenance": ("current-trust.json", trust_path),
        "successor_signer_provenance": ("proposed-trust.json", proposed_path),
        "rotation_approval_and_pin": ("pin-receipt.json", receipt_path),
    }
    key_handoff = create_handoff("pin-approval-fixture")
    for control in key_handoff["controls"]:
        if control["control_id"] not in evidence_sources:
            continue
        name, source = evidence_sources[control["control_id"]]
        shutil.copyfile(source, evidence_root / name)
        raw_artifact = (evidence_root / name).read_bytes()
        control.update({"evidence_status": "provided", "evidence_reference": name,
                        "evidence_sha256": hashlib.sha256(raw_artifact).hexdigest()})
    handoff_path = evidence_root / "key-custody-handoff.json"
    handoff_path.write_text(json.dumps(key_handoff), encoding="utf-8")
    for name, source in (("pin-receipt.sig.json", signature_path), ("approver.pem", key_path),
                         ("rollover-packet.json", rollover_path)):
        shutil.copyfile(source, evidence_root / name)
    authenticated = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_operator_key_custody_pin_approval.py"),
         str(handoff_path), "--evidence-root", str(evidence_root),
         "--receipt", "pin-receipt.json", "--signature", "pin-receipt.sig.json",
         "--approver-public-key", "approver.pem", "--current-policy", "current-trust.json",
         "--current-policy-sha256", trust_pin, "--proposed-policy", "proposed-trust.json",
         "--rollover-packet", "rollover-packet.json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert authenticated.returncode == 0, authenticated.stderr + authenticated.stdout
    authenticated_report = json.loads(authenticated.stdout)
    assert authenticated_report["pin_approval_authenticated"] is True
    assert authenticated_report["production_key_custody_ready"] is False
    assert authenticated_report["production_access_granted"] is False
    assert authenticated_report["proposed_manifest_activated"] is False
    wrong_pin = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_operator_key_custody_pin_approval.py"),
         str(handoff_path), "--evidence-root", str(evidence_root),
         "--receipt", "pin-receipt.json", "--signature", "pin-receipt.sig.json",
         "--approver-public-key", "approver.pem", "--current-policy", "current-trust.json",
         "--current-policy-sha256", "0" * 64, "--proposed-policy", "proposed-trust.json",
         "--rollover-packet", "rollover-packet.json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert wrong_pin.returncode == 2
    assert json.loads(wrong_pin.stdout)["pin_approval_authenticated"] is False
    governance_index = tmp_path / "governance-events.jsonl"
    indexed = append_governance_receipt(governance_index, result)
    assert indexed["event"] == "trust_manifest_pin_approval_imported"
    assert len(validate_registry(governance_index.read_bytes())) == 1
    with pytest.raises(ValueError, match="does_not_bind_rollover_candidate"):
        verify_receipt(receipt_path, signature_path, key_path, trust_path, trust_pin,
                       manifest_path=current_path, rollover_packet_path=rollover_path)
