import base64
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.verify_preflight_pin_deployment_provenance import ARTIFACT_KIND, DOMAIN, verify_provenance
from scripts.runtime_workload_identity import RuntimeWorkloadIdentity


def _fixture(tmp_path):
    now = "2026-12-06T12:00:00Z"
    pin_root = tmp_path / "mounted-pin"
    pin_root.mkdir(mode=0o700)
    pin_path = pin_root / "pin.json"
    pin_path.write_text(json.dumps({
        "schema": "aetherstack.operator-preflight-trust-root-pin/1",
        "purpose": "preflight_report_signature_approval_trust_root",
        "trust_manifest_id": "synthetic-preflight-root", "trust_manifest_sha256": "a" * 64,
        "approved_by": "Synthetic Reviewer", "approved_at": now,
        "expires_at": "2099-01-01T00:00:00Z", "approval_reference": "synthetic only",
    }))
    pin_path.chmod(0o400)
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(f"36 25 0:32 / {pin_root} ro,relatime - tmpfs tmpfs ro\n")
    statvfs = lambda _path: SimpleNamespace(f_flag=getattr(os, "ST_RDONLY", 1))

    key = Ed25519PrivateKey.generate()
    public_der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    public_path = tmp_path / "deployer.pem"
    public_path.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    key_id = hashlib.sha256(public_der).hexdigest()
    manifest = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-deployer-root", "issued_at": "2020-01-01T00:00:00Z",
        "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": key_id, "owner": "Synthetic Deployment Owner",
                  "allowed_artifacts": [ARTIFACT_KIND], "valid_from": "2020-01-01T00:00:00Z",
                  "valid_until": "2099-01-01T00:00:00Z", "revoked": False}],
    }
    manifest_path = tmp_path / "deployment-trust.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True))
    manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    receipt = {
        "schema": "aetherstack.preflight-pin-deployment-provenance/1",
        "attestation_id": "synthetic-deployment-attestation",
        "pin_file_sha256": hashlib.sha256(pin_path.read_bytes()).hexdigest(),
        "mountpoint": str(pin_root), "workload_identity": "service://aetherstack/trial-api",
        "deployment_revision": "revision-synthetic-42", "deployment_system": "synthetic-deploy",
        "issued_at": now, "expires_at": "2099-01-01T00:00:00Z",
    }
    receipt_path = tmp_path / "provenance.json"
    receipt_raw = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
    receipt_path.write_bytes(receipt_raw)
    receipt_sha = hashlib.sha256(receipt_raw).hexdigest()
    signature = {
        "schema": "aetherstack.preflight-pin-deployment-signature/1", "algorithm": "Ed25519",
        "artifact_kind": ARTIFACT_KIND, "receipt_sha256": receipt_sha, "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(DOMAIN + ARTIFACT_KIND.encode() + b"\0" + receipt_sha.encode())).decode(),
    }
    signature_path = tmp_path / "provenance.signature.json"
    signature_path.write_text(json.dumps(signature))
    return {
        "receipt_path": receipt_path, "signature_path": signature_path, "public_key_path": public_path,
        "trust_manifest_path": manifest_path,
        "expected_pin_manifest_sha256": "a" * 64, "pin_file_path": pin_path,
        "runtime_identity": RuntimeWorkloadIdentity(
            workload_identity=receipt["workload_identity"],
            deployment_revision=receipt["deployment_revision"], issuer="https://platform.identity.test/",
            audience="aetherstack-workload", token_sha256="c" * 64,
            deployment_trust_manifest_sha256=manifest_sha,
        ),
        "mountinfo_path": mountinfo, "statvfs_fn": statvfs,
        "now": __import__("datetime").datetime.fromisoformat(now.replace("Z", "+00:00")),
    }


def test_verifies_signed_deployment_pin_provenance(tmp_path):
    kwargs = _fixture(tmp_path)
    result = verify_provenance(**kwargs)
    assert result["status"] == "verified_deployment_pin_provenance"
    assert result["signature_verified"] is True
    assert result["deployment_trust_manifest_origin_independently_verified"] is False


@pytest.mark.parametrize(("field", "value", "message"), [
    ("workload_identity", "service://other", "deployment_attestation_workload_identity_mismatch"),
    ("deployment_revision", "revision-other", "deployment_attestation_revision_mismatch"),
])
def test_rejects_provenance_bound_to_other_runtime(tmp_path, field, value, message):
    kwargs = _fixture(tmp_path)
    identity = kwargs["runtime_identity"]
    kwargs["runtime_identity"] = RuntimeWorkloadIdentity(
        workload_identity=value if field == "workload_identity" else identity.workload_identity,
        deployment_revision=value if field == "deployment_revision" else identity.deployment_revision,
        issuer=identity.issuer, audience=identity.audience, token_sha256=identity.token_sha256,
        deployment_trust_manifest_sha256=identity.deployment_trust_manifest_sha256,
    )
    with pytest.raises(ValueError, match=message):
        verify_provenance(**kwargs)
