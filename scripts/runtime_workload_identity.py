"""Verify a platform-issued OIDC workload token for deployment provenance."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import jwt
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientError

from scripts.decision_review_registry_checkpoint import read_file

TOKEN_FILE_ENV = "AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_TOKEN_FILE"
ISSUER_ENV = "AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_ISSUER"
AUDIENCE_ENV = "AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_AUDIENCE"
JWKS_URL_ENV = "AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_JWKS_URL"
MAX_TOKEN_BYTES = 16 * 1024


@dataclass(frozen=True)
class RuntimeWorkloadIdentity:
    workload_identity: str
    deployment_revision: str
    issuer: str
    audience: str
    token_sha256: str
    deployment_trust_manifest_sha256: str
    runtime_source_configuration_trust_manifest_sha256: str | None = None
    runtime_identity_acceptance_receipt_sha256: str | None = None


def verify_workload_token(token: str, *, issuer: str, audience: str,
                          jwks_client, leeway_seconds: int = 30) -> RuntimeWorkloadIdentity:
    if not all(isinstance(value, str) and value for value in (token, issuer, audience)):
        raise ValueError("runtime_workload_identity_configuration_missing")
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token, signing_key, algorithms=["RS256", "ES256"], issuer=issuer,
            audience=audience, leeway=leeway_seconds,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "workload_identity", "deployment_revision", "deployment_trust_manifest_sha256", "runtime_source_configuration_trust_manifest_sha256", "runtime_identity_acceptance_receipt_sha256"]},
        )
    except (InvalidTokenError, PyJWKClientError, ValueError, TypeError) as exc:
        raise ValueError("runtime_workload_identity_token_invalid") from exc
    identity = claims.get("workload_identity")
    subject = claims.get("sub")
    revision = claims.get("deployment_revision")
    deployment_pin = claims.get("deployment_trust_manifest_sha256")
    source_configuration_pin = claims.get("runtime_source_configuration_trust_manifest_sha256")
    acceptance_receipt_pin = claims.get("runtime_identity_acceptance_receipt_sha256")
    if (not isinstance(identity, str) or not identity or len(identity) > 500
            or not re.fullmatch(r"[^\s\x00]+", identity) or subject != identity
            or not isinstance(revision, str) or not revision or len(revision) > 200
            or not re.fullmatch(r"[^\s\x00]+", revision)
            or not isinstance(deployment_pin, str) or not re.fullmatch(r"[0-9a-f]{64}", deployment_pin)
            or not isinstance(source_configuration_pin, str) or not re.fullmatch(r"[0-9a-f]{64}", source_configuration_pin)):
        raise ValueError("runtime_workload_identity_claims_invalid")
    if not isinstance(acceptance_receipt_pin, str) or not re.fullmatch(r"[0-9a-f]{64}", acceptance_receipt_pin):
        raise ValueError("runtime_workload_identity_claims_invalid")
    return RuntimeWorkloadIdentity(
        workload_identity=identity,
        deployment_revision=revision,
        issuer=issuer,
        audience=audience,
        token_sha256=hashlib.sha256(token.encode("ascii")).hexdigest(),
        deployment_trust_manifest_sha256=deployment_pin,
        runtime_source_configuration_trust_manifest_sha256=source_configuration_pin,
        runtime_identity_acceptance_receipt_sha256=acceptance_receipt_pin,
    )


def load_runtime_workload_identity(*, environ=os.environ, jwks_client=None) -> RuntimeWorkloadIdentity:
    token_path = Path(environ.get(TOKEN_FILE_ENV, ""))
    issuer = environ.get(ISSUER_ENV, "").strip()
    audience = environ.get(AUDIENCE_ENV, "").strip()
    jwks_url = environ.get(JWKS_URL_ENV, "").strip()
    if not token_path.is_absolute() or not issuer or not audience or not jwks_url:
        raise ValueError("runtime_workload_identity_configuration_missing")
    issuer_url = urlsplit(issuer)
    jwks = urlsplit(jwks_url)
    if (issuer_url.scheme != "https" or not issuer_url.hostname or issuer_url.username or issuer_url.password
            or jwks.scheme != "https" or not jwks.hostname or jwks.username or jwks.password
            or jwks.fragment or not re.fullmatch(r"[^\s\x00]+", audience)):
        raise ValueError("runtime_workload_identity_configuration_invalid")
    token_raw = read_file(token_path, MAX_TOKEN_BYTES)
    try:
        token = token_raw.decode("ascii").strip()
    except UnicodeDecodeError:
        raise ValueError("runtime_workload_identity_token_encoding_invalid") from None
    client = jwks_client or PyJWKClient(jwks_url, cache_keys=False, cache_jwk_set=True, lifespan=60, timeout=5)
    return verify_workload_token(token, issuer=issuer, audience=audience, jwks_client=client)
