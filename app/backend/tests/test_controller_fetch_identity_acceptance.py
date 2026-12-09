import hashlib, json, os
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.controller_fetch_identity_acceptance import create_receipt, sign_receipt
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from scripts.verify_controller_fetch_identity_acceptance import verify


def _write(path, data):
    path.write_bytes(data); os.chmod(path,0o600); return path


def _bundle(tmp_path):
    key=Ed25519PrivateKey.generate()
    private=_write(tmp_path/"reviewer-private.pem",key.private_bytes(serialization.Encoding.PEM,
      serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public_raw=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    public=_write(tmp_path/"reviewer-public.pem",public_raw)
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"identity-owner-trust",
      "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":[{
        "key_id":key_id,"owner":"identity-admin","allowed_artifacts":["controller_fetch_identity_acceptance"],
        "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    trust_raw=validate_and_canonicalize(json.dumps(trust).encode())
    trust_path=_write(tmp_path/"trust.json",trust_raw)
    runbook=_write(tmp_path/"revocation.md",b"Disable controller subject; remove issuer key; confirm JWKS cache expiry.\n")
    tenant_id="tenant-controller-prod"
    receipt=create_receipt(receipt_id="controller-identity-acceptance-1",environment_id="prod-west",
      reviewer_id="identity-admin",issuer="https://idp.example/issuer",jwks_url="https://idp.example/jwks",
      audience="aetherstack-workbench",service_subject="svc:aetherstack-controller-prod",
      tenant_namespace=hashlib.sha256(tenant_id.encode()).hexdigest(),revocation_runbook_version="1.0",
      revocation_runbook_path=runbook,trust_manifest_sha256=hashlib.sha256(trust_raw).hexdigest(),
      expires_at=(datetime.now(timezone.utc)+timedelta(days=30)).isoformat().replace("+00:00","Z"),
      rationale="Reviewed read-only controller identity and revocation procedure.")
    receipt_path=_write(tmp_path/"receipt.json",(json.dumps(receipt,sort_keys=True)+"\n").encode())
    signature=sign_receipt(receipt_path,private)
    signature_path=_write(tmp_path/"signature.json",(json.dumps(signature,sort_keys=True)+"\n").encode())
    args={"receipt_path":receipt_path,"signature_path":signature_path,"public_key_path":public,
      "trust_manifest_path":trust_path,"trust_manifest_sha256":hashlib.sha256(trust_raw).hexdigest(),
      "revocation_runbook_path":runbook,"revocation_runbook_version":"1.0","environment_id":"prod-west",
      "issuer":"https://idp.example/issuer","jwks_url":"https://idp.example/jwks",
      "audience":"aetherstack-workbench","service_subject":"svc:aetherstack-controller-prod","tenant_id":tenant_id}
    return args


def test_controller_fetch_identity_acceptance_binds_read_only_identity_and_revocation(tmp_path):
    report=verify(**_bundle(tmp_path))
    assert report["valid_receipt"] is True
    assert report["controller_fetch_identity_accepted"] is True
    assert report["roles"]==["aetherstack:read"]
    assert report["max_token_lifetime_seconds"]==300
    assert report["production_access_granted"] is False
    assert report["deployment_triggered"] is False


@pytest.mark.parametrize("field,value",[("service_subject","svc:other"),("audience","other-audience")])
def test_controller_fetch_identity_acceptance_rejects_configuration_drift(tmp_path,field,value):
    args=_bundle(tmp_path); args[field]=value
    with pytest.raises(ValueError,match="configuration_mismatch"):
        verify(**args)


def test_controller_fetch_identity_acceptance_rejects_revocation_runbook_drift(tmp_path):
    args=_bundle(tmp_path)
    args["revocation_runbook_path"].write_text("different revocation procedure\n")
    with pytest.raises(ValueError,match="configuration_mismatch"):
        verify(**args)
