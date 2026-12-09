import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.decision_review_registry_checkpoint import canonical_digest
from services.audit_retention.external_sink import (
    DOMAIN,
    write_provider_audit_export,
)
from services.audit_retention.provider_adapter_checkpoint import (
    build_provider_adapter_audit_export,
    create_provider_adapter_audit_checkpoint,
)
from test_audit_retention_provider_registry import _registration_fixture


def _key_files(tmp_path, name):
    key = Ed25519PrivateKey.generate()
    private = tmp_path / f"{name}.private.pem"
    public = tmp_path / f"{name}.public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private, 0o600)
    os.chmod(public, 0o600)
    return key, private, public, hashlib.sha256(public.read_bytes()).hexdigest()


def _fixture(tmp_path, *, now):
    _, _, _, adapter, _, _, _, _, _, intake_path, acceptance_path, registry = _registration_fixture(tmp_path)
    registry.register(adapter, acceptance_path, intake_path)
    checkpoint_key, checkpoint_private, checkpoint_public, checkpoint_pin = _key_files(tmp_path, "checkpoint")
    checkpoint, log_raw = create_provider_adapter_audit_checkpoint(
        registry._audit_log_path, "synthetic-checkpoint-custodian", checkpoint_private, now=now)
    export = build_provider_adapter_audit_export(checkpoint, log_raw)
    receipt_key, _, receipt_public, receipt_pin = _key_files(tmp_path, "sink-receipt")
    return export, checkpoint_public, checkpoint_pin, receipt_key, receipt_public, receipt_pin


def _receipt(key, *, challenge, export, checkpoint_sha256, now, sink_id="synthetic-archive"):
    stored = (now - timedelta(seconds=2)).isoformat().replace("+00:00", "Z")
    acknowledged = (now - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
    until = (now + timedelta(days=45)).isoformat().replace("+00:00", "Z")
    public_der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    item = {"schema": "aetherstack.external-audit-sink-write-receipt/1",
        "receipt_id": "receipt-001", "sink_id": sink_id, "write_challenge": challenge,
        "outcome": "stored", "object_identity": "archive://synthetic/audit/receipt-001",
        "export_sha256": hashlib.sha256(export).hexdigest(),
        "stored_artifact_sha256": hashlib.sha256(export).hexdigest(),
        "checkpoint_sha256": checkpoint_sha256, "stored_at": stored,
        "acknowledged_at": acknowledged, "retention_until": until}
    digest = canonical_digest(item)
    item["signature"] = {"schema": "aetherstack.external-audit-sink-write-receipt-signature/1",
        "algorithm": "Ed25519", "key_id": hashlib.sha256(public_der).hexdigest(),
        "signature_base64": base64.b64encode(key.sign(DOMAIN + digest.encode("ascii"))).decode("ascii")}
    return (json.dumps(item, sort_keys=True, separators=(",", ":")) + "\n").encode()


class _Sink:
    sink_id = "synthetic-archive"

    def __init__(self, callback):
        self.callback = callback
        self.calls = 0
        self.export_bytes = None
        self.readback_calls = []
        self.readback_override = None

    def store(self, export_bytes, write_challenge):
        self.calls += 1
        self.export_bytes = export_bytes
        return self.callback(export_bytes, write_challenge)

    def readback(self, object_identity):
        self.readback_calls.append(object_identity)
        return self.readback_override if self.readback_override is not None else self.export_bytes


def _write(sink, export, cp_public, cp_pin, receipt_public, receipt_pin, *, now):
    return write_provider_audit_export(sink, export, expected_sink_id="synthetic-archive",
        checkpoint_public_key_path=cp_public, expected_checkpoint_public_key_sha256=cp_pin,
        receipt_public_key_path=receipt_public, expected_receipt_public_key_sha256=receipt_pin,
        minimum_retention=timedelta(days=30), now=now)


def test_signed_sink_ack_binds_exact_export_checkpoint_and_fresh_challenge(tmp_path):
    now = datetime.now(timezone.utc)
    export, cp_public, cp_pin, receipt_key, receipt_public, receipt_pin = _fixture(tmp_path, now=now)
    from services.audit_retention.provider_adapter_checkpoint import verify_provider_adapter_audit_export_bytes
    checkpoint_sha = verify_provider_adapter_audit_export_bytes(export, cp_public, cp_pin)["checkpoint_sha256"]
    sink = _Sink(lambda data, challenge: _receipt(receipt_key, challenge=challenge,
        export=data, checkpoint_sha256=checkpoint_sha, now=now))
    report = _write(sink, export, cp_public, cp_pin, receipt_public, receipt_pin, now=now)
    assert report["sink_write_receipt_verified"] is True
    assert report["receipt_signature_verified"] is True
    assert report["exact_readback_bytes_match"] is True
    assert report["readback_identity_independently_verified"] is False
    assert report["export_sha256"] == hashlib.sha256(export).hexdigest()
    assert report["external_durability_verified"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False
    assert sink.calls == 1
    assert sink.readback_calls == ["archive://synthetic/audit/receipt-001"]


def test_sink_receipt_replay_under_new_challenge_is_rejected(tmp_path):
    now = datetime.now(timezone.utc)
    export, cp_public, cp_pin, receipt_key, receipt_public, receipt_pin = _fixture(tmp_path, now=now)
    from services.audit_retention.provider_adapter_checkpoint import verify_provider_adapter_audit_export_bytes
    checkpoint_sha = verify_provider_adapter_audit_export_bytes(export, cp_public, cp_pin)["checkpoint_sha256"]
    original_receipt = None

    def callback(data, challenge):
        nonlocal original_receipt
        if original_receipt is None:
            original_receipt = _receipt(receipt_key, challenge=challenge, export=data,
                checkpoint_sha256=checkpoint_sha, now=now)
        return original_receipt

    sink = _Sink(callback)
    _write(sink, export, cp_public, cp_pin, receipt_public, receipt_pin, now=now)
    with pytest.raises(ValueError, match="receipt_binding_mismatch"):
        _write(sink, export, cp_public, cp_pin, receipt_public, receipt_pin, now=now)
    assert sink.calls == 2


def test_sink_errors_are_sanitized_and_export_is_verified_before_write(tmp_path):
    now = datetime.now(timezone.utc)
    export, cp_public, cp_pin, _, receipt_public, receipt_pin = _fixture(tmp_path, now=now)
    sink = _Sink(lambda *_: (_ for _ in ()).throw(RuntimeError("secret endpoint response")))
    with pytest.raises(ValueError, match="external_audit_sink_write_failed") as error:
        _write(sink, export, cp_public, cp_pin, receipt_public, receipt_pin, now=now)
    assert str(error.value) == "external_audit_sink_write_failed"
    sink.calls = 0
    with pytest.raises(ValueError):
        _write(sink, export + b"tampered", cp_public, cp_pin, receipt_public, receipt_pin, now=now)
    assert sink.calls == 0


def test_sink_receipt_claim_cannot_replace_exact_object_readback(tmp_path):
    now = datetime.now(timezone.utc)
    export, cp_public, cp_pin, receipt_key, receipt_public, receipt_pin = _fixture(tmp_path, now=now)
    from services.audit_retention.provider_adapter_checkpoint import verify_provider_adapter_audit_export_bytes
    checkpoint_sha = verify_provider_adapter_audit_export_bytes(export, cp_public, cp_pin)["checkpoint_sha256"]
    sink = _Sink(lambda data, challenge: _receipt(receipt_key, challenge=challenge,
        export=data, checkpoint_sha256=checkpoint_sha, now=now))
    sink.readback_override = b"receipt claims digest matches, retrieved bytes do not"
    with pytest.raises(ValueError, match="readback_bytes_mismatch"):
        _write(sink, export, cp_public, cp_pin, receipt_public, receipt_pin, now=now)
    assert sink.calls == 1
    assert sink.readback_calls == ["archive://synthetic/audit/receipt-001"]
