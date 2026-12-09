from datetime import datetime, timedelta, timezone
import hashlib
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import pytest
from jsonschema import Draft202012Validator
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError

from app.backend import main
from app.backend.decision_records import DecisionPreregistrationCreate, DecisionRecordStore
from app.backend.auth import (
    AuthConfig,
    AuthConfigurationError,
    Identity,
    IdentityProviderUnavailable,
    InvalidBearerToken,
    OIDCTokenVerifier,
    cors_origins_from_env,
)
from scripts.verify_trial_readiness_export import verify_export as verify_trial_readiness_export

ROOT = Path(__file__).resolve().parents[3]


ISSUER = "https://identity.example.test/"
AUDIENCE = "aetherstack-workbench"


class FakeJWKClient:
    def __init__(self, key):
        self.key = key

    def get_signing_key_from_jwt(self, token):
        header = jwt.get_unverified_header(token)
        if header.get("kid") != "test-key":
            raise PyJWKClientError("unknown key id")
        return SimpleNamespace(key=self.key)


@pytest.fixture(scope="module")
def keypair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


def config() -> AuthConfig:
    return AuthConfig(
        mode="oidc_api",
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks_url="https://identity.example.test/.well-known/jwks.json",
    )


def claims(**updates):
    now = datetime.now(timezone.utc)
    values = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "user-123",
        "tenant_id": "tenant-a",
        "roles": ["aetherstack:read", "aetherstack:write"],
        "iat": now,
        "nbf": now - timedelta(seconds=1),
        "exp": now + timedelta(minutes=5),
    }
    values.update(updates)
    return values


def token(private_key, *, kid="test-key", **updates):
    return jwt.encode(
        claims(**updates),
        private_key,
        algorithm="RS256",
        headers={"kid": kid},
    )


def verifier(keypair):
    return OIDCTokenVerifier(config(), FakeJWKClient(keypair[1]))


def test_oidc_verifier_validates_signature_and_extracts_signed_tenant_and_roles(keypair):
    identity = verifier(keypair).verify(token(keypair[0]))

    assert identity == Identity(
        subject="user-123",
        tenant_id="tenant-a",
        roles=frozenset({"aetherstack:read", "aetherstack:write"}),
        issuer=ISSUER,
        audience=AUDIENCE,
        token_lifetime_seconds=300,
    )
    assert identity.allows("aetherstack:read")
    assert not identity.allows("aetherstack:admin")


def test_oidc_verifier_rejects_tokens_with_excessive_lifetime(keypair):
    now=datetime.now(timezone.utc)
    with pytest.raises(InvalidBearerToken,match="lifetime"):
        verifier(keypair).verify(token(keypair[0],iat=now,exp=now+timedelta(minutes=16)))


@pytest.mark.parametrize(
    "updates",
    [
        {"iss": "https://wrong.example.test/"},
        {"aud": "other-service"},
        {"aud": [AUDIENCE, "other-service"]},
        {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        {"nbf": datetime.now(timezone.utc) + timedelta(minutes=1)},
        {"tenant_id": ""},
        {"tenant_id": "tenant with spaces"},
        {"roles": "aetherstack:read"},
        {"roles": ["aetherstack:read", 42]},
        {"sub": ""},
    ],
)
def test_oidc_verifier_rejects_invalid_registered_claims(keypair, updates):
    with pytest.raises(InvalidBearerToken):
        verifier(keypair).verify(token(keypair[0], **updates))


def test_oidc_verifier_rejects_wrong_signature_and_unknown_key(keypair):
    wrong_private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(InvalidBearerToken):
        verifier(keypair).verify(token(wrong_private))
    with pytest.raises(InvalidBearerToken):
        verifier(keypair).verify(
            jwt.encode(
                claims(),
                keypair[0],
                algorithm="RS256",
                headers={"kid": "rotated-key"},
            )
        )


def test_jwks_outage_is_distinguished_from_invalid_token(keypair):
    class OfflineJWKClient:
        def get_signing_key_from_jwt(self, _token):
            raise PyJWKClientConnectionError("offline")

    with pytest.raises(IdentityProviderUnavailable):
        OIDCTokenVerifier(config(), OfflineJWKClient()).verify(token(keypair[0]))


def test_jwks_rotation_accepts_new_key_and_stops_trusting_removed_key(keypair):
    old_private, old_public = keypair
    new_private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    old_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(old_public))
    old_jwk.update({"kid": "old-key", "alg": "RS256", "use": "sig"})
    new_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(new_private.public_key()))
    new_jwk.update({"kid": "new-key", "alg": "RS256", "use": "sig"})
    document = {"keys": [old_jwk]}
    fetch_count = 0
    def fetch_jwks():
        nonlocal fetch_count
        fetch_count += 1
        return document

    check = OIDCTokenVerifier(config())
    check.jwks.fetch_data = fetch_jwks
    old_token = token(old_private, kid="old-key")
    check.verify(old_token)

    document["keys"] = [new_jwk]
    check.verify(token(new_private, kid="new-key"))
    assert fetch_count == 2  # Unknown kid forces one refresh and accepts rotation.

    with pytest.raises(InvalidBearerToken):
        check.verify(old_token)


def test_oidc_mode_fails_closed_without_required_configuration(monkeypatch):
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.delenv("AETHERSTACK_OIDC_ISSUER", raising=False)
    monkeypatch.delenv("AETHERSTACK_OIDC_AUDIENCE", raising=False)
    monkeypatch.delenv("AETHERSTACK_OIDC_JWKS_URL", raising=False)

    with pytest.raises(AuthConfigurationError, match="requires AETHERSTACK_OIDC_ISSUER"):
        AuthConfig.from_env()


def test_oidc_configuration_requires_https_identity_endpoints(monkeypatch):
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", "http://identity.example.test/")
    monkeypatch.setenv("AETHERSTACK_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_OIDC_JWKS_URL", "https://identity.example.test/keys")
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", "https://workbench.example.com/")
    monkeypatch.setenv("AETHERSTACK_CORS_ORIGINS", "https://workbench.example.com")
    monkeypatch.setenv("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", "o" * 48)
    monkeypatch.setenv("AETHERSTACK_WORKBENCH_TOKEN", "w" * 48)
    monkeypatch.setenv("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", "g" * 48)
    monkeypatch.setenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", "r" * 48)
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)

    with pytest.raises(AuthConfigurationError, match="absolute HTTPS URL"):
        AuthConfig.from_env()


@pytest.mark.parametrize("value", [
    "https://workbench.example.com",
    "https://workbench.example.com,https://admin.example.com",
])
def test_oidc_cors_requires_and_accepts_explicit_https_origins(monkeypatch, value):
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("AETHERSTACK_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_OIDC_JWKS_URL", "https://identity.example.test/keys")
    monkeypatch.setenv("AETHERSTACK_CORS_ORIGINS", value)
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", value.split(",")[0] + "/")
    monkeypatch.setenv("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", "o" * 48)
    monkeypatch.setenv("AETHERSTACK_WORKBENCH_TOKEN", "w" * 48)
    monkeypatch.setenv("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", "g" * 48)
    monkeypatch.setenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", "r" * 48)
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)
    AuthConfig.from_env()
    assert cors_origins_from_env("oidc_api") == value.split(",")


@pytest.mark.parametrize(
    ("redirect_uri", "message"),
    [
        ("https://other.example.com/", "origin in AETHERSTACK_CORS_ORIGINS"),
        ("http://workbench.example.com/", "must be HTTPS"),
    ],
)
def test_oidc_redirect_uri_must_be_https_and_match_allowed_origin(monkeypatch, redirect_uri, message):
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("AETHERSTACK_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_OIDC_JWKS_URL", "https://identity.example.test/keys")
    monkeypatch.setenv("AETHERSTACK_CORS_ORIGINS", "https://workbench.example.com")
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", redirect_uri)
    monkeypatch.setenv("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", "o" * 48)
    monkeypatch.setenv("AETHERSTACK_WORKBENCH_TOKEN", "w" * 48)
    monkeypatch.setenv("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", "g" * 48)
    monkeypatch.setenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", "r" * 48)
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)
    with pytest.raises(AuthConfigurationError, match=message):
        AuthConfig.from_env()


def test_oidc_configuration_requires_long_service_tokens(monkeypatch):
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("AETHERSTACK_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_OIDC_JWKS_URL", "https://identity.example.test/keys")
    monkeypatch.setenv("AETHERSTACK_CORS_ORIGINS", "https://workbench.example.com")
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", "https://workbench.example.com/")
    monkeypatch.setenv("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", "short")
    monkeypatch.setenv("AETHERSTACK_WORKBENCH_TOKEN", "w" * 48)
    monkeypatch.setenv("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", "g" * 48)
    monkeypatch.setenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", "r" * 48)
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)
    with pytest.raises(AuthConfigurationError, match="at least 32"):
        AuthConfig.from_env()


def test_oidc_configuration_rejects_reused_workbench_and_orchestrator_tokens(monkeypatch):
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("AETHERSTACK_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_OIDC_JWKS_URL", "https://identity.example.test/keys")
    monkeypatch.setenv("AETHERSTACK_CORS_ORIGINS", "https://workbench.example.com")
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", "https://workbench.example.com/")
    monkeypatch.setenv("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", "same" * 12)
    monkeypatch.setenv("AETHERSTACK_WORKBENCH_TOKEN", "same" * 12)
    monkeypatch.setenv("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", "g" * 48)
    monkeypatch.setenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", "r" * 48)
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)
    with pytest.raises(AuthConfigurationError, match="must use distinct service tokens"):
        AuthConfig.from_env()


@pytest.mark.parametrize("value", [
    "*",
    "https://workbench.example.com/path",
    "http://workbench.example.com",
    "https://workbench.example.com:bad",
    "https://bad host.example.com",
    "https://user:pass@workbench.example.com",
    "https://workbench.example.com,",
    "https://workbench.example.com,https://workbench.example.com",
])
def test_cors_rejects_wildcards_non_origins_and_insecure_remote_hosts(value):
    with pytest.raises(AuthConfigurationError):
        cors_origins_from_env("oidc_api", value)


def test_application_startup_fails_closed_when_oidc_is_selected_without_config(monkeypatch):
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.delenv("AETHERSTACK_OIDC_ISSUER", raising=False)
    monkeypatch.delenv("AETHERSTACK_OIDC_AUDIENCE", raising=False)
    monkeypatch.delenv("AETHERSTACK_OIDC_JWKS_URL", raising=False)

    with pytest.raises(AuthConfigurationError, match="requires AETHERSTACK_OIDC_ISSUER"):
        with TestClient(main.app):
            pass


def test_oidc_api_enforces_roles_and_scopes_decision_records_by_signed_tenant(monkeypatch, tmp_path):
    from app.backend.auth import InvalidBearerToken

    class StubVerifier:
        identities = {
            "reader-a": Identity("user-a", "tenant-a", frozenset({"aetherstack:read"}),ISSUER,AUDIENCE,300),
            "reader-a-alt": Identity("user-a-alt", "tenant-a", frozenset({"aetherstack:read"})),
            "writer-a": Identity("user-a", "tenant-a", frozenset({"aetherstack:read", "aetherstack:write"})),
            "reader-b": Identity("user-b", "tenant-b", frozenset({"aetherstack:read"})),
            "read-only": Identity("user-c", "tenant-a", frozenset()),
            "admin": Identity("admin", "tenant-a", frozenset({"aetherstack:admin"})),
            "gate-identity": Identity("identity-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:gate:identity",
            })),
            "gate-audit": Identity("audit-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:gate:audit",
            })),
            "gate-isolation": Identity("isolation-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:gate:isolation",
            })),
            "gate-deployment": Identity("deployment-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:gate:deployment",
            })),
            "gate-recovery": Identity("recovery-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:gate:recovery",
            })),
            "trial-decision-owner": Identity("decision-owner", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:decision-owner",
            }), ISSUER),
            "trial-outcome-reviewer": Identity("outcome-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:outcome-reviewer",
            })),
            "trial-outcome-reviewer-b": Identity("outcome-reviewer-b", "tenant-b", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:outcome-reviewer",
            })),
            "provider-package-reviewer": Identity("provider-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:provider-review-package-reviewer",
            })),
            "trial-data-steward": Identity("data-steward", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:data-steward",
            }), ISSUER),
            "trial-data-steward-no-issuer": Identity("data-steward", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:data-steward",
            })),
            "trial-data-steward-tenant-b": Identity("data-steward", "tenant-b", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:data-steward",
            }), ISSUER),
            "rights-policy-owner": Identity("rights-policy-owner", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:source-evidence-rights-owner",
            }), ISSUER),
            "rights-policy-owner-b": Identity("rights-policy-owner-b", "tenant-b", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:source-evidence-rights-owner",
            }), ISSUER),
            "readiness-data-steward": Identity("readiness-steward", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:readiness:data-steward",
            })),
            "readiness-data-steward-b": Identity("readiness-steward-b", "tenant-b", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:readiness:data-steward",
            })),
            "readiness-coordinator": Identity("coordinator-a", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:readiness:coordinator",
            })),
            "trial-custodian": Identity("custodian", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:write", "aetherstack:trial:custodian",
            }), ISSUER),
            "governance-reviewer": Identity("governance-reviewer", "tenant-a", frozenset({
                "aetherstack:read", "aetherstack:governance:reviewer",
            })),
            "governance-reviewer-b": Identity("governance-reviewer-b", "tenant-b", frozenset({
                "aetherstack:read", "aetherstack:governance:reviewer",
            })),
        }

        def verify(self, value):
            if value not in self.identities:
                raise InvalidBearerToken("invalid")
            return self.identities[value]

    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("AETHERSTACK_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_OIDC_JWKS_URL", "https://identity.example.test/keys")
    monkeypatch.setenv("AETHERSTACK_CORS_ORIGINS", "https://workbench.example.com")
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", "https://workbench.example.com/")
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", "https://workbench.example.com/")
    monkeypatch.setenv("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", "o" * 48)
    monkeypatch.setenv("AETHERSTACK_WORKBENCH_TOKEN", "w" * 48)
    monkeypatch.setenv("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", "g" * 48)
    monkeypatch.setenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", "r" * 48)
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)
    review_bindings = [
        {"reviewer_role":"decision_owner","reviewer_id":"Decision Owner","tenant_id":"tenant-a","subject":"decision-owner","role_claim":"aetherstack:trial:decision-owner"},
        {"reviewer_role":"security_reviewer","reviewer_id":"Security Reviewer","tenant_id":"tenant-a","subject":"outcome-reviewer","role_claim":"aetherstack:trial:outcome-reviewer"},
        {"reviewer_role":"identity_reviewer","reviewer_id":"Identity Reviewer","tenant_id":"tenant-a","subject":"identity-reviewer","role_claim":"aetherstack:gate:identity"},
        {"reviewer_role":"audit_custodian","reviewer_id":"Audit Custodian","tenant_id":"tenant-a","subject":"audit-reviewer","role_claim":"aetherstack:gate:audit"},
        {"reviewer_role":"data_steward","reviewer_id":"Data Steward","tenant_id":"tenant-a","subject":"data-steward","role_claim":"aetherstack:trial:data-steward"},
    ]
    roster_raw = json.dumps({"schema":"aetherstack.provider-audit-oidc-review-roster/1","roster_id":"auth-test-roster",
        "issuer":ISSUER,"audience":AUDIENCE,"issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
        "bindings":review_bindings})
    monkeypatch.setenv("AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER", roster_raw)
    monkeypatch.setenv("AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER_SHA256", hashlib.sha256(roster_raw.encode()).hexdigest())
    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "records.sqlite3")
    monkeypatch.setattr(main, "OPERATOR_GOVERNANCE_ROOT", tmp_path / "operator-governance")
    body = {
        "evidence_status": "measured",
        "workload": "two fixed repair tasks",
        "acceptance_rule": "tests and human review",
        "deadline_rule": "60 seconds",
        "reversal_condition": "retain incumbent if cost interval crosses zero",
        "policies": {
            name: {
                "total_spend_usd": 12,
                "submitted": 2,
                "accepted": 1,
                "on_time": 1,
                "accepted_on_time": 1,
                "human_interventions": 0,
            }
            for name in ("incumbent", "servingPlanner", "aetherstack")
        },
    }

    with TestClient(main.app) as client:
        main.app.state.token_verifier = StubVerifier()
        rights_pin_path = "/api/v1/source-evidence/rights-trust-manifest-pin"
        assert client.get(rights_pin_path, headers={"Authorization": "Bearer reader-a"}).json()["status"] == "not_configured"
        rights_pin_request = {
            "action": "approve",
            "manifest_reference": "data/evidence/rights-trust-manifests/missing.json",
            "manifest_sha256": "a" * 64,
            "justification": "Synthetic API role-gate fixture.",
        }
        assert client.post(rights_pin_path, json=rights_pin_request,
                           headers={"Authorization": "Bearer reader-a"}).status_code == 403
        assert client.post(rights_pin_path, json=rights_pin_request,
                           headers={"Authorization": "Bearer trial-data-steward"}).status_code == 403
        policy_owner_missing = client.post(
            rights_pin_path, json=rights_pin_request,
            headers={"Authorization": "Bearer rights-policy-owner"},
        )
        assert policy_owner_missing.status_code == 422
        assert policy_owner_missing.json()["detail"] == "rights_trust_manifest_unreadable_or_unsafe"
        assert client.get(rights_pin_path,
                          headers={"Authorization": "Bearer rights-policy-owner-b"}).json()["status"] == "not_configured"
        original_source_root = main.DECISION_SOURCE_ROOT
        monkeypatch.setattr(main, "DECISION_SOURCE_ROOT", tmp_path)
        pin_file = tmp_path / "data/evidence/rights-trust-manifests/approved-rights-policy.json"
        pin_file.parent.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        active_from = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        active_until = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        trust_manifest = {
            "schema": "aetherstack.trial-readiness-trust-manifest/1",
            "manifest_id": "synthetic-oidc-rights-pin",
            "issued_at": active_from, "expires_at": active_until,
            "keys": [{
                "key_id": "c" * 64, "owner": "Synthetic rights signer",
                "allowed_artifacts": ["source_evidence_rights_decision"],
                "valid_from": active_from, "valid_until": active_until, "revoked": False,
            }],
        }
        pin_file.write_text(json.dumps(trust_manifest), encoding="utf-8")
        pin_update = {
            "action": "approve",
            "manifest_reference": "data/evidence/rights-trust-manifests/approved-rights-policy.json",
            "manifest_sha256": hashlib.sha256(pin_file.read_bytes()).hexdigest(),
            "justification": "Synthetic OIDC API test only.",
        }
        approved_pin = client.post(
            rights_pin_path, json=pin_update,
            headers={"Authorization": "Bearer rights-policy-owner"},
        )
        assert approved_pin.status_code == 201, approved_pin.text
        assert approved_pin.json()["status"] == "active"
        assert approved_pin.json()["authorization_role"] == "aetherstack:trial:source-evidence-rights-owner"
        assert approved_pin.json()["production_access_granted"] is False
        assert client.get(rights_pin_path,
                          headers={"Authorization": "Bearer rights-policy-owner-b"}).json()["status"] == "not_configured"
        revoked_pin = client.post(
            rights_pin_path,
            json={**pin_update, "action": "revoke", "supersedes_manifest_sha256": pin_update["manifest_sha256"]},
            headers={"Authorization": "Bearer rights-policy-owner"},
        )
        assert revoked_pin.status_code == 201, revoked_pin.text
        assert revoked_pin.json()["status"] == "revoked"
        monkeypatch.setattr(main, "DECISION_SOURCE_ROOT", original_source_root)
        review_binding_path = "/api/v1/provider-audit/review-identity-bindings"
        review_binding = {"packet_id":"packet-oidc-1","packet_sha256":"a"*64,
            "receipt_id":"review-oidc-1","receipt_sha256":"b"*64,
            "reviewer_role":"data_steward","reviewer_id":"Data Steward"}
        bound = client.post(review_binding_path,json=review_binding,headers={"Authorization":"Bearer trial-data-steward"})
        assert bound.status_code == 201, bound.text
        assert bound.json()["identity_binding_authenticated"] is True
        assert bound.json()["oidc_issuer"] == ISSUER and bound.json()["oidc_subject"] == "data-steward"
        assert bound.json()["offline_receipt_bytes_verified"] is False
        assert bound.json()["roster_digest_pin_matched"] is True
        assert bound.json()["roster_independently_controlled"] is False
        duplicate = client.post(review_binding_path,json=review_binding,headers={"Authorization":"Bearer trial-data-steward"})
        assert duplicate.status_code == 409
        mismatch = client.post(review_binding_path,json={**review_binding,"reviewer_id":"Audit Custodian"},
            headers={"Authorization":"Bearer trial-data-steward"})
        assert mismatch.status_code == 403
        cross_tenant = client.post(review_binding_path,json=review_binding,
            headers={"Authorization":"Bearer trial-data-steward-tenant-b"})
        assert cross_tenant.status_code == 403
        bindings = client.get(review_binding_path+"/"+"a"*64,headers={"Authorization":"Bearer trial-data-steward"})
        assert bindings.status_code == 200 and len(bindings.json()["identity_bindings"]) == 1
        assert bindings.json()["identity_bindings"][0]["review_roster_sha256"] == hashlib.sha256(roster_raw.encode()).hexdigest()
        assert bindings.json()["identity_bindings"][0]["current_roster_binding"] is True
        assert bindings.json()["offline_receipt_bytes_verified"] is False
        assert bindings.json()["roster_independently_controlled"] is False
        correct_roster_pin=hashlib.sha256(roster_raw.encode()).hexdigest()
        monkeypatch.setenv("AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER_SHA256","0"*64)
        pin_mismatch=client.post(review_binding_path,json={**review_binding,"receipt_id":"pin-mismatch"},
            headers={"Authorization":"Bearer trial-data-steward"})
        assert pin_mismatch.status_code == 503
        monkeypatch.setenv("AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER_SHA256",correct_roster_pin)
        governance_path = "/api/v1/governance/signer-rotation-lifecycle"
        assert client.get(governance_path, headers={"Authorization": "Bearer reader-a"}).status_code == 403
        tenant_a_governance = client.get(governance_path, headers={"Authorization": "Bearer governance-reviewer"})
        assert tenant_a_governance.status_code == 200
        assert tenant_a_governance.json()["available"] is False
        assert tenant_a_governance.json()["authorization_changed"] is False
        tenant_b_dir = tmp_path / "operator-governance" / hashlib.sha256(b"tenant-b").hexdigest()
        tenant_b_dir.mkdir(parents=True)
        (tenant_b_dir / "view-index.json").write_text('{"broken":true}')
        assert client.get(governance_path, headers={"Authorization": "Bearer governance-reviewer"}).status_code == 200
        assert client.get(governance_path, headers={"Authorization": "Bearer governance-reviewer-b"}).status_code == 503
        public_config = client.get("/api/v1/auth/config")
        assert public_config.status_code == 200
        assert public_config.json() == {
            "enabled": True,
            "issuer": ISSUER,
            "client_id": "aetherstack-browser",
            "redirect_uri": "https://workbench.example.com/",
            "scopes": ["openid", "profile", "email"],
        }
        protected_get_routes = [
            "/api/v1/flywheel/status",
            "/api/v1/decision-records",
            "/api/v1/evidence/federated-report",
            "/api/v1/evidence/federated-export-status",
            "/api/v1/trial/readiness",
            "/api/v1/trial/readiness/handoff",
            "/api/v1/trial/readiness/handoff/acknowledgements",
            "/api/v1/trial/readiness/handoff/change-summary",
            "/api/v1/trial/readiness/handoff/change-packet",
            "/api/v1/papers",
            "/api/v1/findings/summary",
            "/api/v1/vision/planes",
            "/api/v1/mml",
            "/api/v1/labs",
            "/api/v1/fleet/intelligence",
            "/api/v1/audit/verify",
            "/api/v1/production-gates",
            "/api/v1/not-a-route",
        ]
        for path in protected_get_routes:
            assert client.get(path).status_code == 401, path
        federated_report_path = "/api/v1/evidence/federated-report"
        assert client.get(
            federated_report_path, headers={"Authorization": "Bearer reader-a"}
        ).status_code == 200
        assert client.get(
            federated_report_path, headers={"Authorization": "Bearer read-only"}
        ).status_code == 403
        assert client.get(
            "/api/v1/evidence/federated-export-status", headers={"Authorization": "Bearer reader-a"}
        ).status_code == 200
        assert client.get(
            "/api/v1/evidence/federated-export-status", headers={"Authorization": "Bearer read-only"}
        ).status_code == 403
        assert client.get("/api/v1/auth/session").status_code == 401
        tenant_a_scope = client.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer reader-a"}
        )
        tenant_b_scope = client.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer reader-b"}
        )
        alternate_operator_scope = client.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer reader-a-alt"}
        )
        assert tenant_a_scope.status_code == tenant_b_scope.status_code == alternate_operator_scope.status_code == 200
        writer_scope = client.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer writer-a"}
        ).json()
        decision_owner_scope = client.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer trial-decision-owner"}
        ).json()
        outcome_reviewer_scope = client.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer trial-outcome-reviewer"}
        ).json()
        provider_reviewer_scope = client.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer provider-package-reviewer"}
        ).json()
        assert "trial_action_permissions" in writer_scope, writer_scope
        assert writer_scope["trial_action_permissions"] == {
            "can_record_operator_decision": False, "can_report_outcomes": False,
            "can_review_provider_packages": False,
        }
        assert decision_owner_scope["trial_action_permissions"] == {
            "can_record_operator_decision": True, "can_report_outcomes": False,
            "can_review_provider_packages": False,
        }
        assert outcome_reviewer_scope["trial_action_permissions"] == {
            "can_record_operator_decision": False, "can_report_outcomes": True,
            "can_review_provider_packages": False,
        }
        assert provider_reviewer_scope["trial_action_permissions"] == {
            "can_record_operator_decision": False, "can_report_outcomes": False,
            "can_review_provider_packages": True,
        }
        initial_trial_reviews = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"}
        ).json()
        assert all(not gate["can_record"] for gate in initial_trial_reviews["reviews"])
        assert initial_trial_reviews["data_rights_verified"] is False
        assert initial_trial_reviews["held_out_execution_authorized"] is False
        readiness = client.get("/api/v1/trial/readiness", headers={"Authorization": "Bearer reader-a"}).json()
        rights_action = next(
            item for item in readiness["next_actions"]
            if item["field"] == "Data rights and access authorization"
        )
        readiness_reference = {
            "protocol_sha256": readiness["protocol_sha256"],
            "field_name": rights_action["field"], "owner": "Data Steward",
            "evidence_reference": "synthetic/review-pointer.json", "evidence_sha256": "b" * 64,
            "rationale": "Synthetic OIDC mechanics fixture; cited bytes are not available here.",
        }
        evidence_reference_path = "/api/v1/trial/readiness/evidence-references"
        assert client.post(
            evidence_reference_path, json=readiness_reference,
            headers={"Authorization": "Bearer reader-a"},
        ).status_code == 403
        can_record_readiness = client.get(
            evidence_reference_path, headers={"Authorization": "Bearer readiness-data-steward"},
        ).json()
        assert "Data Steward" in can_record_readiness["can_record_owners"]
        rejected_wrong_owner = client.post(
            evidence_reference_path, json={**readiness_reference, "owner": "Policy Owner"},
            headers={"Authorization": "Bearer readiness-data-steward"},
        )
        assert rejected_wrong_owner.status_code == 403
        rejected_stale_reference = client.post(
            evidence_reference_path, json={**readiness_reference, "protocol_sha256": "f" * 64},
            headers={"Authorization": "Bearer readiness-data-steward"},
        )
        assert rejected_stale_reference.status_code == 409
        rejected_unassigned_action = client.post(
            evidence_reference_path, json={
                **readiness_reference,
                "field_name": "Policy owner",
            }, headers={"Authorization": "Bearer readiness-data-steward"},
        )
        assert rejected_unassigned_action.status_code == 409
        appended_reference = client.post(
            evidence_reference_path, json=readiness_reference,
            headers={"Authorization": "Bearer readiness-data-steward"},
        )
        assert appended_reference.status_code == 201, appended_reference.text
        assert appended_reference.json()["authorization_role"] == "aetherstack:trial:readiness:data-steward"
        assert appended_reference.json()["source_check_status"] == "outside_evidence_roots"
        assert appended_reference.json()["source_bytes_verified"] is False
        assert appended_reference.json()["data_rights_verified"] is False
        assert appended_reference.json()["held_out_execution_authorized"] is False
        listed_references = client.get(
            evidence_reference_path, headers={"Authorization": "Bearer reader-a"},
        ).json()
        assert len(listed_references["references"]) == 1
        rights_coverage = next(
            item for item in listed_references["coverage"]
            if item["field_name"] == rights_action["field"] and item["owner"] == "Data Steward"
        )
        assert rights_coverage["reference_count"] == 1
        assert rights_coverage["latest_source_check_status"] == "outside_evidence_roots"
        assert rights_coverage["latest_source_bytes_verified"] is False
        assert listed_references["coverage_summary"]["actions_with_references"] == 1
        assert listed_references["coverage_summary"]["historical_references"] == 1
        assert listed_references["data_rights_verified"] is False
        assert listed_references["held_out_execution_authorized"] is False
        handoff_a_response = client.get(
            "/api/v1/trial/readiness/handoff", headers={"Authorization": "Bearer reader-a"},
        )
        handoff_a = handoff_a_response.json()
        handoff_digest = handoff_a.pop("handoff_sha256")
        assert handoff_digest == hashlib.sha256(
            json.dumps(handoff_a, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        steward_handoff = next(
            owner for action in handoff_a["open_actions"]
            if action["field_name"] == rights_action["field"]
            for owner in action["owners"] if owner["owner"] == "Data Steward"
        )
        assert steward_handoff["required_oidc_role"] == "aetherstack:trial:readiness:data-steward"
        assert steward_handoff["references"][0]["reference"] == "synthetic/review-pointer.json"
        assert steward_handoff["references"][0]["current_source_check_status"] == "outside_evidence_roots"
        assert handoff_a["authorization"]["data_rights_verified"] is False
        assert handoff_a["authorization"]["held_out_execution_authorized"] is False
        acknowledgement_path = "/api/v1/trial/readiness/handoff/acknowledgements"
        acknowledgement = {
            "protocol_sha256": handoff_a["protocol_sha256"],
            "handoff_sha256": handoff_digest,
            "disposition": "reviewed",
            "rationale": "Synthetic fixture: coordinator reviewed this exact handoff digest.",
        }
        assert client.post(
            acknowledgement_path, json=acknowledgement,
            headers={"Authorization": "Bearer reader-a"},
        ).status_code == 403
        stale_acknowledgement = {**acknowledgement, "handoff_sha256": "f" * 64}
        assert client.post(
            acknowledgement_path, json=stale_acknowledgement,
            headers={"Authorization": "Bearer readiness-coordinator"},
        ).status_code == 409
        recorded_acknowledgement = client.post(
            acknowledgement_path, json=acknowledgement,
            headers={"Authorization": "Bearer readiness-coordinator"},
        )
        assert recorded_acknowledgement.status_code == 201, recorded_acknowledgement.text
        assert recorded_acknowledgement.json()["actor_sub"] == "coordinator-a"
        assert recorded_acknowledgement.json()["authorization_role"] == "aetherstack:trial:readiness:coordinator"
        coordinator_ack_status = client.get(
            acknowledgement_path, headers={"Authorization": "Bearer reader-a"},
        ).json()
        assert coordinator_ack_status["acknowledgements"][-1]["is_current"] is True
        assert coordinator_ack_status["data_rights_verified"] is False
        assert coordinator_ack_status["held_out_execution_authorized"] is False
        change_summary_path = "/api/v1/trial/readiness/handoff/change-summary"
        initial_change_summary = client.get(
            change_summary_path, headers={"Authorization": "Bearer reader-a"},
        ).json()
        assert initial_change_summary["status"] == "current"
        assert initial_change_summary["changes"] == []
        second_reference = {
            **readiness_reference,
            "evidence_reference": "synthetic/updated-review-pointer.json",
            "evidence_sha256": "c" * 64,
            "rationale": "Synthetic changed-citation fixture.",
        }
        assert client.post(
            evidence_reference_path, json=second_reference,
            headers={"Authorization": "Bearer readiness-data-steward"},
        ).status_code == 201
        changed_summary = client.get(
            change_summary_path, headers={"Authorization": "Bearer reader-a"},
        ).json()
        assert changed_summary["status"] == "changed_since_review"
        assert changed_summary["acknowledgement"]["is_current"] is False
        assert {change["category"] for change in changed_summary["changes"]} >= {
            "coverage_changed", "citation_count_changed", "citation_history_changed", "latest_citation_changed",
        }
        assert changed_summary["data_rights_verified"] is False
        assert changed_summary["held_out_execution_authorized"] is False
        change_packet_response = client.get(
            "/api/v1/trial/readiness/handoff/change-packet",
            headers={"Authorization": "Bearer reader-a"},
        )
        assert change_packet_response.status_code == 200
        assert 'attachment; filename="aetherstack-trial-readiness-change-packet-v1.json"' in change_packet_response.headers["content-disposition"]
        change_packet = change_packet_response.json()
        packet_digest = change_packet.pop("change_packet_sha256")
        assert packet_digest == hashlib.sha256(
            json.dumps(change_packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        packet_schema = json.loads((ROOT / "vision/schemas/trial-readiness-handoff-change-packet-v1.schema.json").read_text())
        Draft202012Validator.check_schema(packet_schema)
        Draft202012Validator(packet_schema).validate({**change_packet, "change_packet_sha256": packet_digest})
        verified_packet = verify_trial_readiness_export({**change_packet, "change_packet_sha256": packet_digest})
        assert verified_packet["valid"] is True
        assert verified_packet["change_count"] == change_packet["change_count"]
        assert change_packet["status"] == "changed_since_review"
        assert change_packet["acknowledgement"]["actor_sub"] == "coordinator-a"
        assert "synthetic/review-pointer.json" not in json.dumps(change_packet)
        assert "synthetic/updated-review-pointer.json" not in json.dumps(change_packet)
        assert change_packet["authorization"] == {
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
        }
        handoff_b = client.get(
            "/api/v1/trial/readiness/handoff", headers={"Authorization": "Bearer reader-b"},
        ).json()
        steward_b_handoff = next(
            owner for action in handoff_b["open_actions"]
            if action["field_name"] == rights_action["field"]
            for owner in action["owners"] if owner["owner"] == "Data Steward"
        )
        assert steward_b_handoff["references"] == []
        assert steward_b_handoff["citation_count"] == 0
        coordinator_ack_b = client.get(
            acknowledgement_path, headers={"Authorization": "Bearer reader-b"},
        ).json()
        assert coordinator_ack_b["acknowledgements"] == []
        assert client.get(
            "/api/v1/trial/readiness/handoff/change-packet",
            headers={"Authorization": "Bearer reader-b"},
        ).status_code == 409
        assert client.get(
            evidence_reference_path, headers={"Authorization": "Bearer readiness-data-steward-b"},
        ).json()["references"] == []
        tenant_b_trial_reviews = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-b"}
        ).json()
        tenant_b_after_reviews = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-b"}
        ).json()
        assert all(gate["status"] == "open" and gate["actor_sub"] is None
                   for gate in tenant_b_after_reviews["reviews"])
        assert tenant_a_scope.headers["cache-control"] == "private, no-store"
        assert tenant_a_scope.json()["draft_scope"] != tenant_b_scope.json()["draft_scope"]
        assert tenant_a_scope.json()["draft_scope"] != alternate_operator_scope.json()["draft_scope"]
        assert len(tenant_a_scope.json()["draft_scope"]) == 64
        gates_url = "/api/v1/production-gates"
        read_gates = client.get(gates_url, headers={"Authorization": "Bearer reader-a"})
        assert read_gates.status_code == 200
        assert read_gates.json()["production_access_granted"] is False
        assert read_gates.json()["tenant_namespace"] == hashlib.sha256(b"tenant-a").hexdigest()
        assert read_gates.json()["controller_fetch_identity"] == {
            "subject":"user-a","tenant_namespace":hashlib.sha256(b"tenant-a").hexdigest(),
            "issuer":ISSUER,"audience":AUDIENCE,"roles":["aetherstack:read"],"token_lifetime_seconds":300,
        }
        assert all(gate["status"] == "open" for gate in read_gates.json()["gates"])
        identity_gate = next(gate for gate in read_gates.json()["gates"] if gate["id"] == "identity")
        assert identity_gate["can_record"] is False
        attestation = {
            "status": "satisfied", "rationale": "Reviewed the provider configuration and role mapping.",
            "review_scope": "synthetic staging OIDC configuration",
            "expires_at": "2099-12-31T23:59:59Z",
            "evidence_reference": "approval:identity-provider-review-17",
            "evidence_sha256": hashlib.sha256(b"synthetic identity review").hexdigest(),
        }
        post_gate = lambda token, gate, payload=attestation: client.post(
            f"{gates_url}/{gate}", json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert post_gate("reader-a", "identity").status_code == 403
        assert post_gate("admin", "identity").status_code == 403
        assert post_gate("gate-identity", "audit_retention").status_code == 403
        for gate_id in ("tenant_isolation", "deployment", "recovery"):
            assert post_gate("gate-identity", gate_id).status_code == 403
        assert post_gate("gate-identity", "unknown_gate").status_code == 404
        assert post_gate("gate-identity", "identity", {
            "status": "satisfied", "rationale": "Missing external evidence.",
        }).status_code == 422
        assert post_gate("gate-identity", "identity", {
            "status": "satisfied", "rationale": "Evidence digest without its reference.",
            "evidence_sha256": hashlib.sha256(b"synthetic").hexdigest(),
        }).status_code == 422
        assert post_gate("gate-identity", "identity", {
            **attestation, "expires_at": "2099-12-31T23:59:59",
        }).status_code == 422
        assert post_gate("gate-identity", "identity", {
            **attestation, "expires_at": "2000-01-01T00:00:00Z",
        }).status_code == 422
        accepted_identity = post_gate("gate-identity", "identity")
        assert accepted_identity.status_code == 201, accepted_identity.text
        assert accepted_identity.json()["status"] == "satisfied"
        assert accepted_identity.json()["actor_sub"] == "identity-reviewer"
        assert accepted_identity.json()["review_scope"] == attestation["review_scope"]
        assert accepted_identity.json()["recorded_status"] == "satisfied"
        assert accepted_identity.json()["authorization_role"] == "aetherstack:gate:identity"
        assert post_gate("gate-audit", "audit_retention").status_code == 201
        accepted_remaining_gates = {
            "tenant_isolation": ("gate-isolation", "isolation-reviewer"),
            "deployment": ("gate-deployment", "deployment-reviewer"),
            "recovery": ("gate-recovery", "recovery-reviewer"),
        }
        for gate_id, (token, actor) in accepted_remaining_gates.items():
            response = post_gate(token, gate_id)
            assert response.status_code == 201, response.text
            assert response.json()["actor_sub"] == actor
            if gate_id == "deployment":
                assert response.json()["authorization_role"] == "aetherstack:gate:deployment"
        complete_gate_review = client.get(
            gates_url, headers={"Authorization": "Bearer reader-a"},
        ).json()
        assert complete_gate_review["production_access_granted"] is False
        assert {gate["id"] for gate in complete_gate_review["gates"]} == {
            "identity", "tenant_isolation", "audit_retention", "deployment", "recovery",
        }
        assert all(gate["status"] == gate["recorded_status"] == "satisfied"
                   for gate in complete_gate_review["gates"])
        assert all(gate["evidence_bytes_verified"] is False for gate in complete_gate_review["gates"])
        trial_reviews_after_production_review = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"},
        ).json()
        assert trial_reviews_after_production_review["data_rights_verified"] is False
        assert trial_reviews_after_production_review["held_out_execution_authorized"] is False
        assert all(review["status"] == "open" for review in trial_reviews_after_production_review["reviews"])
        other_tenant_gates = client.get(
            gates_url, headers={"Authorization": "Bearer reader-b"},
        ).json()
        assert other_tenant_gates["tenant_namespace"] == hashlib.sha256(b"tenant-b").hexdigest()
        assert other_tenant_gates["production_access_granted"] is False
        assert all(gate["status"] == "open" and gate["actor_sub"] is None
                   for gate in other_tenant_gates["gates"])
        class AfterReviewExpiry(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2100, 1, 1, tzinfo=timezone.utc if tz else None)

        monkeypatch.setattr("app.backend.decision_records.datetime", AfterReviewExpiry)
        changed_gate = client.get(gates_url, headers={"Authorization": "Bearer reader-a"}).json()
        assert changed_gate["production_access_granted"] is False
        expired_identity = next(gate for gate in changed_gate["gates"] if gate["id"] == "identity")
        assert expired_identity["status"] == "expired"
        assert expired_identity["recorded_status"] == "satisfied"
        isolated_gates = client.get(gates_url, headers={"Authorization": "Bearer reader-b"}).json()
        assert all(gate["status"] == "open" for gate in isolated_gates["gates"])
        assert client.get("/api/v1/audit/verify", headers={"Authorization": "Bearer admin"}).json()["valid"] is True
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/audit/verify", headers={"Authorization": "Bearer reader-a"}).status_code == 403
        audit = client.get("/api/v1/audit/verify", headers={"Authorization": "Bearer admin"})
        assert audit.status_code == 200 and audit.json()["valid"] is True
        denied = client.get("/api/v1/decision-records")
        assert denied.status_code == 401
        assert denied.headers["cache-control"] == "private, no-store"
        invalid = client.get(
            "/api/v1/decision-records", headers={"Authorization": "Bearer malformed"}
        )
        assert invalid.status_code == 401
        assert invalid.headers["www-authenticate"] == "Bearer"
        assert client.get(
            "/api/v1/decision-records", headers={"Authorization": "Bearer read-only"}
        ).status_code == 403
        assert client.post(
            "/api/v1/decision-records", json=body,
            headers={"Authorization": "Bearer reader-a"},
        ).status_code == 403

        created = client.post(
            "/api/v1/decision-records", json=body,
            headers={"Authorization": "Bearer writer-a", "X-Tenant-ID": "tenant-b"},
        )
        assert created.status_code == 201, created.text
        record_id = created.json()["id"]
        audit_store = DecisionRecordStore(main.DECISION_DB_PATH, main.DECISION_SOURCE_ROOT)
        before_cross_tenant_preflight = audit_store.verify_audit_chain()["event_count"]
        preflight_path = f"/api/v1/decision-records/{record_id}/outcomes/preflight"
        preflight_body = {
            "status": "not_run", "result": "not_measured", "summary": "Read-only preflight authorization probe.",
        }
        for caller in ("writer-a", "admin"):
            denied_preflight = client.post(
                preflight_path, json=preflight_body,
                headers={"Authorization": f"Bearer {caller}"},
            )
            assert denied_preflight.status_code == 403, denied_preflight.text
        allowed_preflight = client.post(
            preflight_path, json=preflight_body,
            headers={"Authorization": "Bearer trial-outcome-reviewer"},
        )
        assert allowed_preflight.status_code == 200, allowed_preflight.text
        assert allowed_preflight.json()["preflight_only"] is True
        assert allowed_preflight.json()["record_written"] is False
        assert audit_store.verify_audit_chain()["event_count"] == before_cross_tenant_preflight
        foreign_preflight = client.post(
            preflight_path,
            json={"status": "implemented", "result": "confirmed", "summary": "Tenant isolation probe."},
            headers={"Authorization": "Bearer trial-outcome-reviewer-b"},
        )
        assert foreign_preflight.status_code == 404, foreign_preflight.text
        assert audit_store.verify_audit_chain()["event_count"] == before_cross_tenant_preflight
        data_rights_review_path = "/api/v1/trial/reviews/data_rights"
        custody_review_path = "/api/v1/trial/reviews/held_out_custody"
        data_rights_review_body = {
            "status": "satisfied", "rationale": "Approval recorded for the named trial sources.",
            "review_scope": "trial-2026-01 sources and permitted internal use",
            "expires_at": "2199-12-31T23:59:59Z", "evidence_reference": "approval:data-rights",
            "evidence_sha256": "a" * 64,
            "protocol_sha256": "8e7bcdb90dcce02cc319b524186e204765d3d76b104173846f6e644779113614",
        }
        assert client.post(data_rights_review_path, json={"status": "open", "rationale": "review"},
                           headers={"Authorization": "Bearer writer-a"}).status_code == 403
        assert client.post(data_rights_review_path, json={"status": "open", "rationale": "review"},
                           headers={"Authorization": "Bearer trial-custodian"}).status_code == 403
        missing_issuer = client.post(data_rights_review_path, json={"status": "open", "rationale": "review"},
            headers={"Authorization": "Bearer trial-data-steward-no-issuer"})
        assert missing_issuer.status_code == 503
        assert client.post(custody_review_path, json={"status": "open", "rationale": "review"},
                           headers={"Authorization": "Bearer trial-data-steward"}).status_code == 403
        rejected_unfrozen_review = client.post(
            data_rights_review_path, json=data_rights_review_body,
            headers={"Authorization": "Bearer trial-data-steward"},
        )
        assert rejected_unfrozen_review.status_code == 422
        from app.backend.tests.test_trial_readiness import _freezable_trial
        from scripts.check_matched_trial_readiness import freeze_protocol
        source_dir = tmp_path / "synthetic-protocol"
        source_dir.mkdir()
        protocol, preregistration = _freezable_trial(source_dir)
        registration_root = tmp_path / "registrations"
        frozen = freeze_protocol(
            protocol, registration_root, tenant_id="tenant-a",
            workbench_preregistration_json=preregistration,
        )
        data_rights_review_body["protocol_sha256"] = frozen["protocol_sha256"]
        monkeypatch.setattr(main, "TRIAL_REGISTRATIONS_ROOT", registration_root)
        rejected_unregistered_review = client.post(
            data_rights_review_path, json=data_rights_review_body,
            headers={"Authorization": "Bearer trial-data-steward"},
        )
        assert rejected_unregistered_review.status_code == 422
        frozen_preregistration = json.loads(
            (Path(frozen["registration_dir"]) / "workbench-preregistration.json").read_text()
        )
        frozen_preregistration["frozen_trial_protocol_sha256"] = frozen["protocol_sha256"]
        DecisionRecordStore(
            main.DECISION_DB_PATH, main.DECISION_SOURCE_ROOT,
            trial_registrations_root=registration_root,
        ).create_preregistration(
            DecisionPreregistrationCreate.model_validate(frozen_preregistration),
            tenant_id="tenant-a", actor_sub="decision-owner",
        )
        data_rights_review = client.post(
            data_rights_review_path, json=data_rights_review_body,
            headers={"Authorization": "Bearer trial-data-steward"},
        )
        assert data_rights_review.status_code == 201, data_rights_review.text
        assert data_rights_review.json()["status"] == "satisfied"
        assert data_rights_review.json()["protocol_sha256"] == data_rights_review_body["protocol_sha256"]
        assert data_rights_review.json()["protocol_integrity"] == "verified"
        assert data_rights_review.json()["authorization_role"] == "aetherstack:trial:data-steward"
        assert data_rights_review.json()["actor_issuer"] == ISSUER
        custody_review = client.post(
            custody_review_path,
            json={"status": "open", "rationale": "Custodian review not yet completed."},
            headers={"Authorization": "Bearer trial-custodian"},
        )
        assert custody_review.status_code == 201
        current_trial_reviews = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"}
        ).json()
        data_rights_status = next(item for item in current_trial_reviews["reviews"] if item["id"] == "data_rights")
        assert data_rights_status["actor_sub"] == "data-steward"
        assert data_rights_status["actor_issuer"] == ISSUER
        assert current_trial_reviews["data_rights_verified"] is False
        assert current_trial_reviews["held_out_execution_authorized"] is False
        assert next(gate for gate in current_trial_reviews["reviews"] if gate["id"] == "data_rights")["status"] == "satisfied"
        second_source_dir = tmp_path / "second-synthetic-protocol"
        second_source_dir.mkdir()
        second_protocol, second_preregistration = _freezable_trial(second_source_dir)
        second_payload = json.loads(second_preregistration.read_text())
        second_payload["workload"] = "synthetic follow-up cohort"
        second_preregistration.write_text(json.dumps(second_payload))
        second_protocol.write_text(
            second_protocol.read_text().replace("synthetic fixed cohort", "synthetic follow-up cohort")
        )
        second_frozen = freeze_protocol(
            second_protocol, registration_root, tenant_id="tenant-a",
            workbench_preregistration_json=second_preregistration,
        )
        second_workbench_preregistration = json.loads(
            (Path(second_frozen["registration_dir"]) / "workbench-preregistration.json").read_text()
        )
        second_workbench_preregistration["frozen_trial_protocol_sha256"] = second_frozen["protocol_sha256"]
        DecisionRecordStore(
            main.DECISION_DB_PATH, main.DECISION_SOURCE_ROOT,
            trial_registrations_root=registration_root,
        ).create_preregistration(
            DecisionPreregistrationCreate.model_validate(second_workbench_preregistration),
            tenant_id="tenant-a", actor_sub="decision-owner",
        )
        stale_review = next(
            gate for gate in client.get(
                "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"}
            ).json()["reviews"] if gate["id"] == "data_rights"
        )
        assert stale_review["status"] == "protocol_invalid"
        assert stale_review["recorded_status"] == "satisfied"
        data_rights_review_body["protocol_sha256"] = second_frozen["protocol_sha256"]
        data_rights_review_body["review_scope"] = "synthetic follow-up trial sources and permitted internal use"
        data_rights_review = client.post(
            data_rights_review_path, json=data_rights_review_body,
            headers={"Authorization": "Bearer trial-data-steward"},
        )
        assert data_rights_review.status_code == 201, data_rights_review.text
        frozen = second_frozen
        protocol_path = Path(frozen["registration_dir"]) / "protocol.md"
        original_protocol = protocol_path.read_bytes()
        protocol_path.write_bytes(original_protocol + b"\n# tampered after review\n")
        tampered_review = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"}
        )
        tampered_data_rights = next(
            gate for gate in tampered_review.json()["reviews"] if gate["id"] == "data_rights"
        )
        assert tampered_data_rights["status"] == "protocol_invalid"
        assert tampered_data_rights["recorded_status"] == "satisfied"
        assert tampered_data_rights["protocol_integrity"] == "invalid"
        protocol_path.write_bytes(original_protocol)
        assert all(gate["status"] == "open" and gate["actor_sub"] is None
                   for gate in tenant_b_trial_reviews["reviews"])
        assert client.get("/api/v1/trial/readiness", headers={"Authorization": "Bearer reader-a"}).json()["data_rights_verified"] is False
        class AfterTrialReviewExpiry(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2200, 1, 1, tzinfo=timezone.utc if tz else None)

        monkeypatch.setattr("app.backend.decision_records.datetime", AfterTrialReviewExpiry)
        expired_trial_reviews = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"}
        ).json()
        expired_rights_review = next(gate for gate in expired_trial_reviews["reviews"] if gate["id"] == "data_rights")
        assert expired_rights_review["status"] == "expired"
        assert expired_rights_review["recorded_status"] == "satisfied"
        assert expired_trial_reviews["held_out_execution_authorized"] is False
        decision_path = f"/api/v1/decision-records/{record_id}/operator-decision"
        outcome_path = f"/api/v1/decision-records/{record_id}/outcomes"
        decision_body = {"choice": "retain_incumbent", "rationale": "keep the current policy"}
        outcome_body = {"status": "not_run", "result": "not_measured", "summary": "held-out run pending"}
        assert client.post(decision_path, json=decision_body,
                           headers={"Authorization": "Bearer writer-a"}).status_code == 403
        assert client.post(outcome_path, json=outcome_body,
                           headers={"Authorization": "Bearer writer-a"}).status_code == 403
        assert client.post(decision_path, json=decision_body,
                           headers={"Authorization": "Bearer admin"}).status_code == 403
        assert client.post(outcome_path, json=outcome_body,
                           headers={"Authorization": "Bearer admin"}).status_code == 403
        decision_event = client.post(
            decision_path, json=decision_body,
            headers={"Authorization": "Bearer trial-decision-owner"},
        )
        outcome_event = client.post(
            outcome_path, json=outcome_body,
            headers={"Authorization": "Bearer trial-outcome-reviewer"},
        )
        assert decision_event.status_code == outcome_event.status_code == 201
        assert decision_event.json()["details"]["authorization_role"] == "aetherstack:trial:decision-owner"
        assert outcome_event.json()["details"]["authorization_role"] == "aetherstack:trial:outcome-reviewer"
        tenant_a_response = client.get(
            "/api/v1/decision-records", headers={"Authorization": "Bearer reader-a"}
        )
        assert tenant_a_response.headers["cache-control"] == "private, no-store"
        tenant_a = tenant_a_response.json()["records"]
        tenant_b = client.get(
            "/api/v1/decision-records", headers={"Authorization": "Bearer reader-b"}
        ).json()["records"]
        assert [record["id"] for record in tenant_a] == [record_id]
        assert tenant_b == []
        assert client.get(
            f"/api/v1/decision-records/{record_id}",
            headers={"Authorization": "Bearer reader-b"},
        ).status_code == 404
        assert client.get(
            "/api/v1/audit/verify", headers={"Authorization": "Bearer admin"}
        ).json()["valid"] is True
        audit_path = tmp_path / "records.sqlite3"
        with sqlite3.connect(audit_path) as db:
            audit_id, details_json = db.execute(
                "SELECT audit_id, details_json FROM decision_record_audit "
                "WHERE action = 'trial_review.attestation' AND record_id = 'data_rights'"
            ).fetchone()
            details = json.loads(details_json)
            details["authorization_role"] = "aetherstack:trial:custodian"
            db.execute(
                "UPDATE decision_record_audit SET details_json = ? WHERE audit_id = ?",
                (json.dumps(details, sort_keys=True, separators=(",", ":")), audit_id),
            )
        assert client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"}
        ).status_code == 503
        assert client.get(
            "/api/v1/audit/verify", headers={"Authorization": "Bearer admin"}
        ).json()["valid"] is False


def test_service_token_only_bypasses_oidc_for_control_plane_ingestion(monkeypatch):
    from app.backend.auth import InvalidBearerToken

    class StubVerifier:
        def verify(self, value):
            if value == "writer":
                return Identity("user", "tenant", frozenset({"aetherstack:write"}))
            raise InvalidBearerToken("invalid")

    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "oidc_api")
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("AETHERSTACK_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AETHERSTACK_OIDC_JWKS_URL", "https://identity.example.test/keys")
    monkeypatch.setenv("AETHERSTACK_CORS_ORIGINS", "https://workbench.example.com")
    monkeypatch.setenv("AETHERSTACK_OIDC_CLIENT_ID", "aetherstack-browser")
    monkeypatch.setenv("AETHERSTACK_OIDC_REDIRECT_URI", "https://workbench.example.com/")
    monkeypatch.setenv("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", "o" * 48)
    monkeypatch.setenv("AETHERSTACK_WORKBENCH_TOKEN", "w" * 48)
    monkeypatch.setenv("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", "g" * 48)
    monkeypatch.setenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", "r" * 48)
    monkeypatch.setenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "t" * 48)

    with TestClient(main.app) as client:
        main.app.state.token_verifier = StubVerifier()
        route = "/api/v1/control-plane/ingest/prometheus"
        telemetry = (
            'aetherstack_plane4_p99_itl_ms{snapshot_id="auth-test"} 18.0\n'
            "aetherstack_plane4_rdma_link_gbps 400.0\n"
            'aetherstack_plane4_host_cpu_router_pct{runtime="go"} 28.0\n'
            "garak_critical_hits_total 0\n"
        )
        assert client.post(route, content=telemetry).status_code == 401
        bad_token = {"X-AetherStack-Service-Token": "x" * 48}
        assert client.post(route, content=telemetry, headers=bad_token).status_code == 401
        service_token = {"X-AetherStack-Service-Token": "w" * 48}
        assert client.post(route, content=telemetry, headers=service_token).status_code == 200
        assert client.get("/api/v1/decision-records", headers=service_token).status_code == 401
        assert client.post(
            route, content=telemetry,
            headers={"Authorization": "Bearer writer"},
        ).status_code == 200
