import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance import (
    CONFIGURATION_KIND, DOMAIN, KIND, CONFIG_DOMAIN, create_provenance, sign_receipt,
    verify_provenance,
)


def _material(tmp_path, owner, artifact):
    key = Ed25519PrivateKey.generate()
    private = tmp_path / f"{owner}.private.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public = tmp_path / f"{owner}.public.pem"
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    trust = {"schema":"aetherstack.trial-readiness-trust-manifest/1", "manifest_id":f"synthetic-{owner}",
             "issued_at":"2020-01-01T00:00:00Z", "expires_at":"2099-01-01T00:00:00Z",
             "keys":[{"key_id":hashlib.sha256(der).hexdigest(),"owner":owner,"allowed_artifacts":[artifact],
                      "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    trust_path=tmp_path/f"{owner}.trust.json"; trust_path.write_text(json.dumps(trust,sort_keys=True))
    return private, public, trust_path, hashlib.sha256(trust_path.read_bytes()).hexdigest()


def _pin_report():
    return {"status":"verified_read_only_current_head_pin", "pin_sha256":"a"*64,
            "pin_path":"/run/aether/recovery.pin", "pin_mount":{"mountpoint":"/run/aether"},
            "registry_sha256":"b"*64,"registry_path":"/run/aether/reviews.jsonl",
            "registry_mount":{"mountpoint":"/run/aether"},"checkpoint_sha256":"c"*64,
            "checkpoint_sequence":2,"checkpoint_path":"/run/aether/checkpoint.json",
            "checkpoint_mount":{"mountpoint":"/run/aether"},
            "signature_path":"/run/aether/checkpoint.signature.json",
            "checkpoint_signature_mount":{"mountpoint":"/run/aether"},
            "review_sequence":3,"review_receipt_sha256":"d"*64,
            "registry_read_only_runtime_verified":True,"checkpoint_read_only_runtime_verified":True,
            "checkpoint_signature_read_only_runtime_verified":True,
            "pin_origin_independently_authenticated":False,"environment_id":"synthetic-env"}


def test_signed_owner_and_distinct_configuration_authority_bind_current_pin(tmp_path):
    owner = _material(tmp_path,"Synthetic Deployment Owner",KIND)
    config = _material(tmp_path,"Synthetic Configuration Authority",CONFIGURATION_KIND)
    identity=SimpleNamespace(workload_identity="service://aetherstack/test",deployment_revision="rev-synthetic",
                             deployment_trust_manifest_sha256=owner[3],
                             runtime_source_configuration_trust_manifest_sha256=config[3])
    receipt=create_provenance(receipt_id="synthetic-recovery-pin-provenance",reviewer_id="Synthetic Deployment Owner",
                              deployment_system="synthetic-ci",pin_report=_pin_report(),runtime_identity=identity,
                              valid_for_seconds=3600)
    receipt_path=tmp_path/"provenance.json"; receipt_path.write_text(json.dumps(receipt,sort_keys=True))
    owner_sig=tmp_path/"owner.sig.json"; owner_sig.write_text(json.dumps(sign_receipt(receipt_path,owner[0])))
    config_sig=tmp_path/"config.sig.json"; config_sig.write_text(json.dumps(sign_receipt(receipt_path,config[0],configuration=True)))
    result=verify_provenance(receipt_path=receipt_path,signature_path=owner_sig,public_key_path=owner[1],
        trust_manifest_path=owner[2],trust_manifest_sha256=owner[3],configuration_signature_path=config_sig,
        configuration_public_key_path=config[1],configuration_trust_manifest_path=config[2],
        runtime_identity=identity,pin_report=_pin_report())
    assert result["status"]=="verified"
    assert result["deployment_binding_verified"] is True
    assert result["configuration_signature_verified"] is True
    assert result["origin_independently_authenticated"] is False
    assert result["production_access_granted"] is False
    with pytest.raises(ValueError,match="current_runtime_mismatch"):
        verify_provenance(receipt_path=receipt_path,signature_path=owner_sig,public_key_path=owner[1],
            trust_manifest_path=owner[2],trust_manifest_sha256=owner[3],configuration_signature_path=config_sig,
            configuration_public_key_path=config[1],configuration_trust_manifest_path=config[2],
            runtime_identity=identity,pin_report=_pin_report() | {"pin_sha256":"e"*64})
