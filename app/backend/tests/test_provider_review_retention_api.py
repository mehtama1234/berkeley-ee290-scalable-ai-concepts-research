import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.backend import main
from app.backend.auth import AuthConfig, Identity
from app.backend.tests.test_private_evidence import _bundle_upload
from app.backend.tests.test_provider_review_history_export import BUNDLE, _export, _page
from scripts.provider_review_checkpoint_retention import DOMAIN, canonical_digest


@pytest.fixture
def tenant_client(monkeypatch, tmp_path):
    class MockVerifier:
        def verify(self, token):
            tenants = {"alpha": "tenant-alpha", "beta": "tenant-beta", "reader": "tenant-alpha"}
            if token not in tenants:
                from app.backend.auth import InvalidBearerToken
                raise InvalidBearerToken("bad test token")
            roles = {"aetherstack:read", "aetherstack:write"}
            if token in {"alpha", "beta"}:
                roles.add("aetherstack:trial:provider-review-package-reviewer")
            return Identity(f"operator-{token}", tenants[token], frozenset(roles))

    with TestClient(main.app) as client:
        monkeypatch.setattr(client.app.state, "auth_config", AuthConfig(mode="oidc_api"))
        monkeypatch.setattr(client.app.state, "token_verifier", MockVerifier())
        monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
        monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
        yield client


def _retention_artifacts():
    now = datetime.now(timezone.utc)
    history = _export([_page([3, 2, 1])])
    checkpoint_core = {
        "schema": "aetherstack.provider-review-history-checkpoint/1",
        "sequence": 1,
        "custodian_id": "Synthetic custodian",
        "created_at": now.isoformat().replace("+00:00", "Z"),
        "tenant_id": "tenant-alpha",
        "bundle_sha256": BUNDLE,
        "export_sha256": history["artifact_sha256"],
        "signer_trust_manifest_sha256": "a" * 64,
        "page_count": 1,
        "attempt_count": 3,
        "newest_attempt_audit_id": 3,
        "oldest_attempt_audit_id": 1,
        "previous_checkpoint_sha256": None,
        "evidence_use_authorized": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    checkpoint = {**checkpoint_core, "checkpoint_sha256": canonical_digest(checkpoint_core)}
    private = Ed25519PrivateKey.generate()
    public_pem = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_der = private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_id = hashlib.sha256(public_der).hexdigest()
    receipt = {
        "schema": "aetherstack.provider-review-checkpoint-retention-receipt/1",
        "service_id": "synthetic-retention-service",
        "service_key_id": key_id,
        "tenant_id": "tenant-alpha",
        "bundle_sha256": BUNDLE,
        "checkpoint_sequence": 1,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "previous_checkpoint_sha256": None,
        "export_sha256": history["artifact_sha256"],
        "generation": 1,
        "published_at": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
    }
    receipt_digest = canonical_digest(receipt)
    signature = {
        "schema": "aetherstack.provider-review-checkpoint-retention-signature/1",
        "algorithm": "Ed25519",
        "receipt_sha256": receipt_digest,
        "key_id": key_id,
        "signature_base64": base64.b64encode(
            private.sign(DOMAIN + receipt_digest.encode("ascii")),
        ).decode("ascii"),
    }
    files = [
        ("receipt.json", json.dumps(receipt).encode()),
        ("signature.json", json.dumps(signature).encode()),
        ("checkpoint.json", json.dumps(checkpoint).encode()),
        ("history.json", json.dumps(history).encode()),
        ("retention.pub", public_pem),
    ]
    request_body = {
        "receipt_artifact": "receipt.json",
        "signature_artifact": "signature.json",
        "checkpoint_artifact": "checkpoint.json",
        "export_artifact": "history.json",
        "service_public_key_artifact": "retention.pub",
        "service_public_key_sha256": hashlib.sha256(public_pem).hexdigest(),
        "expected_service_id": "synthetic-retention-service",
        "provider_bundle_sha256": BUNDLE,
    }
    return files, request_body


def test_retention_receipt_review_is_authenticated_scoped_and_read_only(tenant_client):
    files, body = _retention_artifacts()
    uploaded = _bundle_upload(*files)
    upload_digest = hashlib.sha256(uploaded).hexdigest()
    headers = {"Authorization": "Bearer alpha", "Content-Type": "application/json",
               "X-AetherStack-Content-SHA256": upload_digest}
    stored = tenant_client.post("/api/v1/private-evidence/bundles", content=uploaded, headers=headers)
    assert stored.status_code == 201, stored.text
    storage_bundle = stored.json()["bundle_sha256"]
    route = f"/api/v1/private-evidence/bundles/{storage_bundle}/retention/verify"
    result = tenant_client.post(route, json=body, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["valid"] is True
    assert result.json()["signature_verified_under_caller_pinned_key"] is True
    assert result.json()["service_identity_authenticated"] is False
    assert result.json()["external_durability_verified"] is False
    assert result.json()["production_access_granted"] is False

    unauthorized = tenant_client.post(route, json=body, headers={"Authorization": "Bearer reader"})
    assert unauthorized.status_code == 403
    cross_tenant = tenant_client.post(route, json=body, headers={"Authorization": "Bearer beta"})
    assert cross_tenant.status_code == 404
    wrong_key_pin = {**body, "service_public_key_sha256": "0" * 64}
    rejected = tenant_client.post(route, json=wrong_key_pin, headers=headers)
    assert rejected.status_code == 422
