import base64, hashlib, json, os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.external_audit_retention import create_retention_attestation
from services.audit_retention.provider_adapter import RECEIPT_DOMAIN
from services.audit_retention.provider_adapter_audit_log import append_provider_adapter_audit_event
from services.audit_retention.provider_adapter_checkpoint import create_provider_adapter_audit_checkpoint, build_provider_adapter_audit_export
from test_external_audit_provider_intake import _completed_template
from test_external_audit_provider_adapter_acceptance import _completed_acceptance
from test_signer_rotation_controller import _custody_receipt_files

from scripts.check_provider_audit_operator_review_packet import check_packet, _safe_reference, _Blocker
from scripts.check_provider_audit_operator_review_packet import SCHEMA_PATH
import pytest

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = ROOT / "vision/templates/provider-audit-operator-review-packet-v1.json"


def test_blank_operator_review_packet_is_explicitly_blocked_and_non_authorizing(tmp_path):
    report = check_packet(TEMPLATE.read_bytes(), tmp_path)
    assert report["ready_for_operator_review"] is False
    assert report["operator_review_completed"] is False
    assert "packet_contains_unset_fields" in report["blockers"]
    assert report["review_status"] == "pending_operator_review"
    for gate in ("provider_native_receipt_semantics_verified", "provider_transport_identity_verified",
                 "provider_identity_independently_verified", "external_retention_independently_verified",
                 "data_rights_verified", "audit_retention_gate_satisfied", "production_access_granted",
                 "deployment_triggered"):
        assert report[gate] is False


def test_packet_cannot_claim_review_complete_and_schema_is_valid():
    packet = json.loads(TEMPLATE.read_text())
    packet["review_status"] = "operator_review_completed"
    report = check_packet(json.dumps(packet).encode(), ROOT)
    assert report["ready_for_operator_review"] is False
    assert any(item.startswith("packet_schema:/review_status:const") for item in report["blockers"])
    from jsonschema import Draft202012Validator
    Draft202012Validator.check_schema(json.loads(SCHEMA_PATH.read_text()))


@pytest.mark.parametrize("reference", ["/etc/passwd", "../outside", "a/../../b", "a\\b", "."])
def test_packet_artifact_references_reject_path_escape(reference):
    with pytest.raises(_Blocker):
        _safe_reference(reference)


def _key(root, name):
    key = Ed25519PrivateKey.generate()
    private = root / f"{name}-private.pem"
    public = root / f"{name}-public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private, 0o600); os.chmod(public, 0o600)
    return key, private, public


def _write(root, relative, raw):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(raw, (dict, list)):
        raw = (json.dumps(raw, sort_keys=True, indent=2) + "\n").encode()
    path.write_bytes(raw); os.chmod(path, 0o600)
    return {"reference": relative, "sha256": hashlib.sha256(raw).hexdigest()}


def _complete_packet(root):
    now = datetime.now(timezone.utc)
    provider_key, _, provider_public = _key(root, "provider")
    intake = _completed_template()
    intake["receipt_contract"]["signer_key_sha256"] = hashlib.sha256(provider_public.read_bytes()).hexdigest()
    intake["retention"]["minimum_days"] = 30
    intake_raw = json.dumps(intake).encode()
    acceptance_raw = json.dumps(_completed_acceptance(intake)).encode()

    checkpoint_key, checkpoint_private, checkpoint_public = _key(root, "checkpoint")
    audit_log = root / "audit.jsonl"
    append_provider_adapter_audit_event(audit_log, actor_id="fixture-operator", configuration_id="fixture-v1",
        action="registration", outcome="accepted", provider_id=intake["provider"]["provider_id"],
        acceptance_sha256=hashlib.sha256(acceptance_raw).hexdigest(), intake_sha256=hashlib.sha256(intake_raw).hexdigest(),
        adapter_version="synthetic-provider/1")
    checkpoint, log_raw = create_provider_adapter_audit_checkpoint(audit_log, "Checkpoint Custodian", checkpoint_private, now=now)
    export_raw = build_provider_adapter_audit_export(checkpoint, log_raw)
    checkpoint_raw = (json.dumps(checkpoint, sort_keys=True, indent=2) + "\n").encode()
    export_path = _write(root, "audit/export.zip", export_raw)

    observed = now - timedelta(seconds=1)
    expiry = now + timedelta(days=45)
    body = {"schema": "aetherstack.external-audit-provider-readback-observation/1",
        "provider_id": intake["provider"]["provider_id"],
        "external_receipt_id": intake["retention"]["external_receipt_id"],
        "object_identity": intake["retrieval"]["object_identity_reference"],
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "stored_artifact_sha256": hashlib.sha256(export_raw).hexdigest(),
        "retention_until": expiry.isoformat().replace("+00:00", "Z"),
        "observed_at": observed.isoformat().replace("+00:00", "Z"),
        "retrieval_reference": "readback://fixture/export"}
    receipt = {**body, "receipt_sha256": canonical_digest(body)}
    der = provider_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    receipt["signature"] = {"schema": "aetherstack.external-audit-provider-retention-signature/1", "algorithm": "Ed25519",
        "key_id": hashlib.sha256(der).hexdigest(),
        "signature_base64": base64.b64encode(provider_key.sign(RECEIPT_DOMAIN + receipt["receipt_sha256"].encode())).decode()}
    receipt_raw = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()

    attestor_key, attestor_private, attestor_public = _key(root, "attestor")
    checkpoint_path = _write(root, "audit/checkpoint.json", checkpoint_raw)
    receipt_ref = _write(root, "provider/receipt.json", receipt_raw)
    observation_ref = _write(root, "provider/observation.json", receipt_raw)
    checkpoint_pub_ref = _write(root, "keys/checkpoint.pem", checkpoint_public.read_bytes())
    provider_pub_ref = _write(root, "keys/provider.pem", provider_public.read_bytes())
    attestor_pub_ref = _write(root, "keys/attestor.pem", attestor_public.read_bytes())
    attestation = create_retention_attestation(root / "audit/checkpoint.json", root / "audit/export.zip",
        root / "provider/receipt.json", root / "provider/observation.json", root / "keys/checkpoint.pem",
        checkpoint_pub_ref["sha256"], root / "keys/provider.pem", provider_pub_ref["sha256"],
        intake["provider"]["provider_id"], intake["retention"]["external_receipt_id"], intake["owners"]["audit_custodian"],
        body["retrieval_reference"], body["observed_at"], body["retention_until"], attestor_private, now=now)
    attestation_ref = _write(root, "custody/retention.json", attestation)
    custody = _custody_receipt_files(root / "custody-proof", attestor_key, owner=intake["owners"]["audit_custodian"])
    custody_refs = [_write(root, f"custody-proof/{p.name}", p.read_bytes()) for p in custody[:4]]

    packet = {"schema": "aetherstack.provider-audit-operator-review-packet/1", "packet_id": "synthetic-packet-1",
        "created_at": now.isoformat(), "review_status": "pending_operator_review",
        "provider_intake": _write(root, "intake.json", intake_raw),
        "adapter_acceptance": _write(root, "acceptance.json", acceptance_raw),
        "audit_export": export_path, "checkpoint": checkpoint_path,
        "provider_receipt_evidence": receipt_ref, "provider_observation": observation_ref,
        "checkpoint_public_key": checkpoint_pub_ref, "provider_public_key": provider_pub_ref,
        "retention_attestation": attestation_ref, "custodian_public_key": attestor_pub_ref,
        "custodian_key_custody": {"receipt": custody_refs[0], "signature": custody_refs[1],
            "signer_public_key": custody_refs[2], "trust_manifest": custody_refs[3],
            "trust_manifest_sha256": custody[4]},
        "review_assignments": {"decision_owner": intake["owners"]["service_owner"],
            "security_reviewer": intake["owners"]["security_reviewer"],
            "identity_reviewer": intake["owners"]["identity_owner"],
            "audit_custodian": intake["owners"]["audit_custodian"], "data_steward": "Synthetic Data Steward"}}
    return packet, now


def test_complete_synthetic_packet_is_ready_for_review_but_not_approval(tmp_path):
    packet, now = _complete_packet(tmp_path)
    report = check_packet(json.dumps(packet).encode(), tmp_path, now=now)
    assert report["ready_for_operator_review"] is True, report
    assert report["operator_review_completed"] is False
    assert report["provider_receipt_signature_verified"] is True
    assert report["custodian_attestation_valid"] is True
    assert report["custodian_key_owner_independently_pinned"] is True
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False


def test_complete_packet_rejects_artifact_digest_and_custody_tampering(tmp_path):
    packet, now = _complete_packet(tmp_path)
    changed = json.loads(json.dumps(packet))
    changed["provider_observation"]["sha256"] = "f" * 64
    report = check_packet(json.dumps(changed).encode(), tmp_path, now=now)
    assert "artifact_digest_mismatch:provider_observation" in report["blockers"]
    changed = json.loads(json.dumps(packet))
    changed["custodian_key_custody"]["trust_manifest_sha256"] = "e" * 64
    report = check_packet(json.dumps(changed).encode(), tmp_path, now=now)
    assert "custody_manifest_pin_mismatch" in report["blockers"]


def test_complete_packet_rejects_bad_provider_signature_after_digest_is_updated(tmp_path):
    packet, now = _complete_packet(tmp_path)
    path = tmp_path / packet["provider_observation"]["reference"]
    value = json.loads(path.read_text())
    value["signature"]["signature_base64"] = base64.b64encode(b"\x00" * 64).decode()
    ref = _write(tmp_path, packet["provider_observation"]["reference"], value)
    packet["provider_observation"] = ref
    report = check_packet(json.dumps(packet).encode(), tmp_path, now=now)
    assert report["ready_for_operator_review"] is False
    assert report["provider_receipt_signature_verified"] is False


def test_complete_packet_rejects_bad_custody_signature_after_digest_is_updated(tmp_path):
    packet, now = _complete_packet(tmp_path)
    ref = packet["custodian_key_custody"]["signature"]
    path = tmp_path / ref["reference"]
    value = json.loads(path.read_text())
    value["signature_base64"] = base64.b64encode(b"\x00" * 64).decode()
    packet["custodian_key_custody"]["signature"] = _write(tmp_path, ref["reference"], value)
    report = check_packet(json.dumps(packet).encode(), tmp_path, now=now)
    assert report["ready_for_operator_review"] is False
    assert report["custodian_key_owner_independently_pinned"] is False
