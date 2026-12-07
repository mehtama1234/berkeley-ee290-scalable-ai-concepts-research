from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa

from scripts.verify_runtime_identity_acceptance import create_receipt, sign_receipt, verify_acceptance

ISSUER = "https://identity.acceptance.example.test/"
JWKS_URL = "https://identity.acceptance.example.test/keys"
AUDIENCE = "aetherstack-runtime"
CONFIG_PIN = "e" * 64


def _fixture(tmp_path: Path):
    runtime_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(runtime_key.public_key()))
    jwk.update({"kid": "runtime-key-1", "alg": "RS256", "use": "sig"})
    discovery = tmp_path / "discovery.json"
    discovery.write_text(json.dumps({"issuer": ISSUER, "jwks_uri": JWKS_URL, "id_token_signing_alg_values_supported": ["RS256"]}, sort_keys=True))
    jwks = tmp_path / "jwks.json"
    jwks.write_text(json.dumps({"keys": [jwk]}, sort_keys=True))
    reviewer = ed25519.Ed25519PrivateKey.generate()
    reviewer_id = hashlib.sha256(reviewer.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "runtime-acceptance-test",
             "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
             "keys": [{"key_id": reviewer_id, "owner": "Platform Identity Owner",
                       "allowed_artifacts": ["runtime_identity_acceptance"],
                       "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False}]}
    trust_path = tmp_path / "reviewer-trust.json"
    trust_path.write_text(json.dumps(trust, sort_keys=True))
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    now = datetime.now(timezone.utc)
    receipt = create_receipt(acceptance_id="acceptance-1", reviewer_id="Platform Identity Owner",
                             environment_id="synthetic-eu", issuer=ISSUER, jwks_url=JWKS_URL, audience=AUDIENCE,
                             discovery_path=discovery, jwks_path=jwks, deployment_trust_manifest_sha256=trust_sha,
                             runtime_source_configuration_trust_manifest_sha256=CONFIG_PIN,
                             decision="accept", rationale="Synthetic issuer and claim contract review.",
                             expires_at=(now + timedelta(days=30)).isoformat().replace("+00:00", "Z"))
    receipt_path = tmp_path / "acceptance.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True))
    token = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "service://trial-api",
                        "workload_identity": "service://trial-api", "deployment_revision": "revision-42",
                        "deployment_trust_manifest_sha256": trust_sha,
                        "runtime_source_configuration_trust_manifest_sha256": CONFIG_PIN,
                        "runtime_identity_acceptance_receipt_sha256": receipt["receipt_sha256"],
                        "iat": now, "exp": now + timedelta(minutes=10)}, runtime_key, algorithm="RS256",
                       headers={"kid": "runtime-key-1"})
    token_path = tmp_path / "identity.jwt"
    token_path.write_text(token)
    reviewer_private_path = _write_private_key(tmp_path, reviewer)
    signature = sign_receipt(receipt_path, reviewer_private_path)
    signature_path = tmp_path / "acceptance.signature.json"
    signature_path.write_text(json.dumps(signature, sort_keys=True))
    public_path = tmp_path / "reviewer-public.pem"
    public_path.write_bytes(reviewer.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return {"discovery": discovery, "jwks": jwks, "token": token_path, "receipt": receipt_path,
            "signature": signature_path, "public": public_path, "trust": trust_path,
            "trust_sha": trust_sha, "runtime_key": runtime_key,
            "reviewer_private": reviewer_private_path}


def _write_private_key(tmp_path, key):
    path = tmp_path / "reviewer-private.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return path


def _verify(f):
    return verify_acceptance(discovery_path=f["discovery"], jwks_path=f["jwks"], token_path=f["token"],
                             receipt_path=f["receipt"], signature_path=f["signature"],
                             public_key_path=f["public"], trust_manifest_path=f["trust"],
                             expected_issuer=ISSUER, expected_jwks_url=JWKS_URL,
                             expected_audience=AUDIENCE, environment_id="synthetic-eu")


def test_verifies_signed_acceptance_of_exact_discovery_jwks_and_claims(tmp_path):
    result = _verify(_fixture(tmp_path))
    assert result["status"] == "verified_operator_acceptance"
    assert result["workload_identity"] == "service://trial-api"
    assert result["deployment_revision"] == "revision-42"
    assert result["required_claims_verified"] == ["sub", "workload_identity", "deployment_revision",
                                                  "deployment_trust_manifest_sha256",
                                                  "runtime_source_configuration_trust_manifest_sha256",
                                                  "runtime_identity_acceptance_receipt_sha256"]
    assert result["issuer_origin_independently_verified"] is False
    assert result["production_access_granted"] is False


def test_rejects_changed_jwks_bytes(tmp_path):
    fixture = _fixture(tmp_path)
    fixture["jwks"].write_text(json.dumps({"keys": []}))
    with pytest.raises(ValueError, match="receipt_does_not_bind_supplied_configuration"):
        _verify(fixture)


def test_rejects_workload_token_with_different_configuration_policy_claim(tmp_path):
    fixture = _fixture(tmp_path)
    token = jwt.decode(fixture["token"].read_text(), options={"verify_signature": False})
    token["runtime_source_configuration_trust_manifest_sha256"] = "d" * 64
    # A modified unsigned token is rejected by the pinned JWKS signature check.
    fixture["token"].write_text(jwt.encode(token, "x" * 32, algorithm="HS256", headers={"kid": "runtime-key-1"}))
    with pytest.raises(ValueError, match="runtime_workload_identity_token_invalid"):
        _verify(fixture)


def test_renewal_moves_token_and_registry_head_together_and_marks_old_ack_stale(tmp_path):
    from scripts.runtime_identity_acceptance_registry import (
        acknowledgement_head_status, append_acceptance,
    )

    fixture = _fixture(tmp_path)
    first = _verify(fixture)
    registry = tmp_path / "acceptance-registry.jsonl"
    append_acceptance(registry, first)

    now = datetime.now(timezone.utc)
    second_receipt = create_receipt(
        acceptance_id="acceptance-2", reviewer_id="Platform Identity Owner",
        environment_id="synthetic-eu", issuer=ISSUER, jwks_url=JWKS_URL,
        audience=AUDIENCE, discovery_path=fixture["discovery"], jwks_path=fixture["jwks"],
        deployment_trust_manifest_sha256=fixture["trust_sha"],
        runtime_source_configuration_trust_manifest_sha256=CONFIG_PIN,
        decision="accept", rationale="Renewed synthetic issuer claim review.",
        expires_at=(now + timedelta(days=30)).isoformat().replace("+00:00", "Z"),
        sequence=2, supersedes_receipt_sha256=first["receipt_sha256"],
    )
    receipt_path = tmp_path / "acceptance-2.json"
    receipt_path.write_text(json.dumps(second_receipt, sort_keys=True))
    signature_path = tmp_path / "acceptance-2.signature.json"
    signature_path.write_text(json.dumps(sign_receipt(receipt_path, fixture["reviewer_private"]), sort_keys=True))
    token = jwt.encode({
        "iss": ISSUER, "aud": AUDIENCE, "sub": "service://trial-api",
        "workload_identity": "service://trial-api", "deployment_revision": "revision-43",
        "deployment_trust_manifest_sha256": fixture["trust_sha"],
        "runtime_source_configuration_trust_manifest_sha256": CONFIG_PIN,
        "runtime_identity_acceptance_receipt_sha256": second_receipt["receipt_sha256"],
        "iat": now, "exp": now + timedelta(minutes=10),
    }, fixture["runtime_key"], algorithm="RS256", headers={"kid": "runtime-key-1"})
    fixture["token"].write_text(token)
    fixture["receipt"] = receipt_path
    fixture["signature"] = signature_path
    second = _verify(fixture)
    append_acceptance(registry, second)

    assert second["sequence"] == 2
    assert second["runtime_identity_acceptance_receipt_sha256"] == second["receipt_sha256"]
    assert acknowledgement_head_status(
        registry, environment_id="synthetic-eu", receipt_sha256=first["receipt_sha256"],
    )["status"] == "stale"
    current = acknowledgement_head_status(
        registry, environment_id="synthetic-eu", receipt_sha256=second["receipt_sha256"],
    )
    assert current["status"] == "current"
    assert current["registry_sequence"] == 2

    second_claims = jwt.decode(fixture["token"].read_text(), options={"verify_signature": False})
    second_claims["runtime_identity_acceptance_receipt_sha256"] = first["receipt_sha256"]
    fixture["token"].write_text(jwt.encode(
        second_claims, fixture["runtime_key"], algorithm="RS256", headers={"kid": "runtime-key-1"},
    ))
    with pytest.raises(ValueError, match="runtime_identity_acceptance_token_policy_claim_mismatch"):
        _verify(fixture)
