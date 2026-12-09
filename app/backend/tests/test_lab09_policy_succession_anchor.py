from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.lab09_runtime_pin_review_deployment_policy_registry import append_verified_policy
from scripts.lab09_runtime_pin_review_deployment_policy_succession_anchor import (
    KIND,
    create_checkpoint,
    create_head_pin,
    sign_checkpoint,
    verify_checkpoint,
    verify_head_pin,
)


def _write_json(path: Path, value: object) -> bytes:
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    path.write_bytes(raw)
    return raw


def test_deployment_policy_checkpoint_and_short_lived_head_pin(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    registry = tmp_path / "policy-registry.jsonl"
    input_sha = "a" * 64
    first_policy_sha = "b" * 64
    first_report = {"deployment_policy_signature_verified": True,
        "policy_sha256": first_policy_sha, "calibration_input_sha256": input_sha,
        "deployment_owner_id": "deployment owner", "deployment_signer_key_id": "c" * 64,
        "policy_sequence": 1, "previous_policy_sha256": None}
    append_verified_policy(registry, first_report, calibration_input_sha256=input_sha)

    key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "checkpoint-private.pem"
    private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "checkpoint-public.pem"
    public_raw = key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    public_path.write_bytes(public_raw)
    key_id = hashlib.sha256(key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-policy-succession-checkpoint",
        "issued_at": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{"key_id": key_id, "owner": "independent succession custodian",
            "allowed_artifacts": [KIND],
            "valid_from": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False}]}
    trust_path = tmp_path / "checkpoint-trust.json"
    trust_raw = _write_json(trust_path, trust)
    trust_sha = hashlib.sha256(trust_raw).hexdigest()

    checkpoint1 = create_checkpoint(registry, owner_id="independent succession custodian",
        trust_manifest_sha256=trust_sha, now=now)
    checkpoint1_path = tmp_path / "checkpoint-1.json"
    _write_json(checkpoint1_path, checkpoint1)
    signature1 = sign_checkpoint(checkpoint1_path, private_path)
    signature1_path = tmp_path / "checkpoint-1.signature.json"
    _write_json(signature1_path, signature1)
    report1 = verify_checkpoint(checkpoint1_path, signature1_path, public_path, trust_path,
        trust_sha, registry, expected_checkpoint_sha256=checkpoint1["checkpoint_sha256"], now=now)
    assert report1["checkpoint_signature_verified"] is True
    assert report1["registry_current_head_matched"] is True
    assert report1["checkpoint_origin_independently_authenticated"] is False
    pin1 = create_head_pin(report1, pinned_by="operator fixture",
        approval_reference="synthetic review", valid_for_seconds=300, now=now)

    second_policy_sha = "d" * 64
    second_report = {**first_report, "policy_sha256": second_policy_sha,
        "policy_sequence": 2, "previous_policy_sha256": first_policy_sha}
    append_verified_policy(registry, second_report, calibration_input_sha256=input_sha)
    checkpoint2 = create_checkpoint(registry, owner_id="independent succession custodian",
        trust_manifest_sha256=trust_sha, previous=checkpoint1, now=now + timedelta(minutes=1))
    checkpoint2_path = tmp_path / "checkpoint-2.json"
    _write_json(checkpoint2_path, checkpoint2)
    signature2 = sign_checkpoint(checkpoint2_path, private_path)
    signature2_path = tmp_path / "checkpoint-2.signature.json"
    _write_json(signature2_path, signature2)
    report2 = verify_checkpoint(checkpoint2_path, signature2_path, public_path, trust_path,
        trust_sha, registry, expected_checkpoint_sha256=checkpoint2["checkpoint_sha256"],
        previous_checkpoint_path=checkpoint1_path, previous_signature_path=signature1_path,
        now=now + timedelta(minutes=1))
    assert report2["checkpoint_sequence"] == 2
    assert report2["head_policy_sha256"] == second_policy_sha
    pin2 = create_head_pin(report2, pinned_by="operator fixture",
        approval_reference="synthetic successor review", valid_for_seconds=300,
        now=now + timedelta(minutes=1))
    pin_path = tmp_path / "current-head-pin.json"
    pin_raw = _write_json(pin_path, pin2)
    monkeypatch.setattr("scripts.lab09_runtime_pin_review_deployment_policy_succession_anchor._read_only_mount",
        lambda *args, **kwargs: {"runtime_read_only": True})
    pin_report = verify_head_pin(pin_path, report2,
        expected_pin_sha256=hashlib.sha256(pin_raw).hexdigest(), now=now + timedelta(minutes=1))
    assert pin_report["head_pin_read_only_mount_verified"] is True
    assert pin_report["head_pin_origin_independently_authenticated"] is False
    with pytest.raises(ValueError, match="head_pin_mismatch"):
        verify_head_pin(pin_path, report1,
            expected_pin_sha256=hashlib.sha256(pin_raw).hexdigest(), now=now + timedelta(minutes=1))
    with pytest.raises(ValueError, match="external_digest_mismatch"):
        verify_head_pin(pin_path, report2, expected_pin_sha256="0" * 64, now=now + timedelta(minutes=1))
