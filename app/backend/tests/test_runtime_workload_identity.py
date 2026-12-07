from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.exceptions import PyJWKClientError

from scripts.runtime_workload_identity import (
    AUDIENCE_ENV, ISSUER_ENV, JWKS_URL_ENV, TOKEN_FILE_ENV,
    load_runtime_workload_identity, verify_workload_token,
)

ISSUER = "https://platform-identity.example.test/"
AUDIENCE = "aetherstack-deployment-provenance"


class FakeJWKClient:
    def __init__(self, public_key):
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token):
        if jwt.get_unverified_header(token).get("kid") != "platform-key":
            raise PyJWKClientError("unknown key")
        return SimpleNamespace(key=self.public_key)


@pytest.fixture(scope="module")
def keypair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


def _token(private, **updates):
    now = datetime.now(timezone.utc)
    claims = {
        "iss": ISSUER, "aud": AUDIENCE, "sub": "service://aetherstack/trial-api",
        "workload_identity": "service://aetherstack/trial-api",
        "deployment_revision": "sha256:deployment-rev-42",
        "deployment_trust_manifest_sha256": "f" * 64,
        "runtime_source_configuration_trust_manifest_sha256": "e" * 64,
        "runtime_identity_acceptance_receipt_sha256": "d" * 64, "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(updates)
    return jwt.encode(claims, private, algorithm="RS256", headers={"kid": "platform-key"})


def test_verifies_platform_signed_workload_claims(keypair):
    result = verify_workload_token(_token(keypair[0]), issuer=ISSUER, audience=AUDIENCE,
                                   jwks_client=FakeJWKClient(keypair[1]))
    assert result.workload_identity == "service://aetherstack/trial-api"
    assert result.deployment_revision == "sha256:deployment-rev-42"
    assert result.deployment_trust_manifest_sha256 == "f" * 64
    assert result.runtime_source_configuration_trust_manifest_sha256 == "e" * 64
    assert result.runtime_identity_acceptance_receipt_sha256 == "d" * 64
    assert len(result.token_sha256) == 64


@pytest.mark.parametrize("updates", [
    {"iss": "https://wrong.example.test/"},
    {"aud": "wrong-audience"},
    {"sub": "service://other", "workload_identity": "service://aetherstack/trial-api"},
    {"deployment_revision": "bad revision"},
    {"deployment_trust_manifest_sha256": "not-a-digest"},
    {"runtime_source_configuration_trust_manifest_sha256": "not-a-digest"},
    {"runtime_identity_acceptance_receipt_sha256": "not-a-digest"},
    {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
])
def test_rejects_invalid_or_unbound_workload_claims(keypair, updates):
    with pytest.raises(ValueError, match="runtime_workload_identity_token_invalid|runtime_workload_identity_claims_invalid"):
        verify_workload_token(_token(keypair[0], **updates), issuer=ISSUER, audience=AUDIENCE,
                              jwks_client=FakeJWKClient(keypair[1]))


def test_runtime_loader_reads_projected_token_file_and_requires_platform_configuration(tmp_path, keypair):
    token_path = tmp_path / "identity.jwt"
    token_path.write_text(_token(keypair[0]))
    environ = {
        TOKEN_FILE_ENV: str(token_path), ISSUER_ENV: ISSUER, AUDIENCE_ENV: AUDIENCE,
        JWKS_URL_ENV: ISSUER + ".well-known/jwks.json",
    }
    identity = load_runtime_workload_identity(environ=environ, jwks_client=FakeJWKClient(keypair[1]))
    assert identity.workload_identity == "service://aetherstack/trial-api"
    with pytest.raises(ValueError, match="runtime_workload_identity_configuration_missing"):
        load_runtime_workload_identity(environ={TOKEN_FILE_ENV: str(token_path)})
    unsafe = dict(environ)
    unsafe[JWKS_URL_ENV] = "http://identity.example.test/keys"
    with pytest.raises(ValueError, match="runtime_workload_identity_configuration_invalid"):
        load_runtime_workload_identity(environ=unsafe, jwks_client=FakeJWKClient(keypair[1]))
