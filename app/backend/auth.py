"""Fail-closed OIDC bearer authentication for the Workbench API."""
from __future__ import annotations

from dataclasses import dataclass
import os
import re
from urllib.parse import urlsplit

import jwt
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientConnectionError, PyJWKClientError
from services.common.service_auth import (
    ServiceAuthConfigurationError,
    require_unique_service_tokens,
    service_token_from_env,
)


class AuthConfigurationError(ValueError):
    pass


_LOCAL_CORS_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
JWKS_CACHE_LIFESPAN_SECONDS = 60
JWKS_REQUEST_TIMEOUT_SECONDS = 3
MAX_TOKEN_LIFETIME_SECONDS = 900


def cors_origins_from_env(mode: str, raw: str | None = None) -> list[str]:
    """Return an exact origin allowlist; OIDC deployments must name their web origin(s)."""
    configured = os.getenv("AETHERSTACK_CORS_ORIGINS", "") if raw is None else raw
    if not configured.strip():
        if mode == "oidc_api":
            raise AuthConfigurationError("oidc_api mode requires AETHERSTACK_CORS_ORIGINS")
        return list(_LOCAL_CORS_ORIGINS)

    origins = [item.strip() for item in configured.split(",")]
    if len(origins) > 20 or any(not item for item in origins) or len(set(origins)) != len(origins):
        raise AuthConfigurationError("AETHERSTACK_CORS_ORIGINS must contain 1–20 unique origins")
    for origin in origins:
        parsed = urlsplit(origin)
        try:
            parsed.port  # Validate that any explicit port is numeric and in range.
        except ValueError as exc:
            raise AuthConfigurationError("CORS origin contains an invalid port") from exc
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or any(character.isspace() for character in origin)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or "*" in origin
            or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"})
        ):
            raise AuthConfigurationError(
                "CORS entries must be exact HTTPS origins (HTTP is allowed only for localhost)"
            )
    return [item.rstrip("/") for item in origins]


class InvalidBearerToken(ValueError):
    pass


class IdentityProviderUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class AuthConfig:
    mode: str
    issuer: str | None = None
    audience: str | None = None
    jwks_url: str | None = None
    client_id: str | None = None
    redirect_uri: str | None = None
    leeway_seconds: int = 5

    @classmethod
    def from_env(cls) -> "AuthConfig":
        mode = os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower()
        if mode == "local":
            return cls(mode="local")
        if mode != "oidc_api":
            raise AuthConfigurationError("AETHERSTACK_AUTH_MODE must be 'local' or 'oidc_api'")
        issuer = os.getenv("AETHERSTACK_OIDC_ISSUER", "").strip()
        audience = os.getenv("AETHERSTACK_OIDC_AUDIENCE", "").strip()
        jwks_url = os.getenv("AETHERSTACK_OIDC_JWKS_URL", "").strip()
        client_id = os.getenv("AETHERSTACK_OIDC_CLIENT_ID", "").strip()
        redirect_uri = os.getenv("AETHERSTACK_OIDC_REDIRECT_URI", "").strip()
        if not issuer or not audience or not jwks_url or not client_id or not redirect_uri:
            raise AuthConfigurationError(
                "oidc_api mode requires AETHERSTACK_OIDC_ISSUER, "
                "AETHERSTACK_OIDC_AUDIENCE, AETHERSTACK_OIDC_JWKS_URL, "
                "AETHERSTACK_OIDC_CLIENT_ID, and AETHERSTACK_OIDC_REDIRECT_URI"
            )
        for label, value in (("issuer", issuer), ("JWKS URL", jwks_url)):
            _validate_https_url(label, value)
        cors_origins_from_env(mode)
        redirect = urlsplit(redirect_uri)
        allowed_origins = cors_origins_from_env(mode)
        redirect_origin = f"{redirect.scheme}://{redirect.netloc}"
        if redirect.scheme != "https" or not redirect.hostname or redirect.username or redirect.password or redirect.fragment or redirect_origin not in allowed_origins:
            raise AuthConfigurationError("OIDC redirect URI must be HTTPS and use an origin in AETHERSTACK_CORS_ORIGINS")
        try:
            orchestrator_token = service_token_from_env("AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", required=True)
            workbench_token = service_token_from_env("AETHERSTACK_WORKBENCH_TOKEN", required=True)
            guardrails_token = service_token_from_env("AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", required=True)
            router_token = service_token_from_env("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", required=True)
            require_unique_service_tokens({
                "AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN": orchestrator_token,
                "AETHERSTACK_WORKBENCH_TOKEN": workbench_token,
                "AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN": guardrails_token,
                "AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN": router_token,
            })
        except ServiceAuthConfigurationError as exc:
            raise AuthConfigurationError(str(exc)) from None
        assertion_secret = os.getenv("AETHERSTACK_TENANT_ASSERTION_SECRET", "")
        if len(assertion_secret) < 32 or any(character.isspace() for character in assertion_secret):
            raise AuthConfigurationError(
                "oidc_api mode requires AETHERSTACK_TENANT_ASSERTION_SECRET with at least 32 non-whitespace characters"
            )
        return cls(mode=mode, issuer=issuer, audience=audience, jwks_url=jwks_url,
                   client_id=client_id, redirect_uri=redirect_uri)


def _validate_https_url(label: str, value: str) -> None:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise AuthConfigurationError(f"OIDC {label} must be an absolute HTTPS URL without credentials or fragment")


@dataclass(frozen=True)
class Identity:
    subject: str
    tenant_id: str
    roles: frozenset[str]
    issuer: str | None = None
    audience: str | None = None
    token_lifetime_seconds: int | None = None

    @classmethod
    def local(cls) -> "Identity":
        return cls(subject="local", tenant_id="local", roles=frozenset({"aetherstack:read", "aetherstack:write"}))

    def allows(self, role: str) -> bool:
        return role in self.roles or "aetherstack:admin" in self.roles


class OIDCTokenVerifier:
    """Validate JWT signatures and the application identity claims from configured JWKS."""

    def __init__(self, config: AuthConfig, jwks_client=None):
        if config.mode != "oidc_api" or not config.issuer or not config.audience or not config.jwks_url:
            raise AuthConfigurationError("OIDC token verifier requires complete oidc_api configuration")
        self.config = config
        self.jwks = jwks_client or PyJWKClient(
            config.jwks_url,
            # Cache the JWKS only briefly. PyJWT's per-kid cache never expires,
            # which would continue trusting a removed signing key indefinitely.
            cache_keys=False,
            cache_jwk_set=True,
            lifespan=JWKS_CACHE_LIFESPAN_SECONDS,
            timeout=JWKS_REQUEST_TIMEOUT_SECONDS,
        )

    def verify(self, token: str) -> Identity:
        if not isinstance(token, str) or not token or len(token) > 16_384:
            raise InvalidBearerToken("invalid bearer token")
        try:
            signing_key = self.jwks.get_signing_key_from_jwt(token).key
        except PyJWKClientConnectionError as exc:
            raise IdentityProviderUnavailable("identity provider key service unavailable") from exc
        except (PyJWKClientError, InvalidTokenError, ValueError, TypeError) as exc:
            raise InvalidBearerToken("invalid bearer token") from exc
        try:
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=["RS256", "ES256"],
                issuer=self.config.issuer,
                audience=self.config.audience,
                leeway=self.config.leeway_seconds,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except (InvalidTokenError, TypeError, ValueError) as exc:
            raise InvalidBearerToken("invalid bearer token") from exc

        subject = claims.get("sub")
        tenant_id = claims.get("tenant_id")
        roles = claims.get("roles")
        audiences = claims.get("aud")
        if isinstance(audiences, str):
            audiences = [audiences]
        if (
            not _stable_identifier(subject, 255)
            or not _stable_identifier(tenant_id, 200)
            or not isinstance(roles, list)
            or any(not isinstance(role, str) or not role or len(role) > 100 for role in roles)
            or audiences != [self.config.audience]
        ):
            raise InvalidBearerToken("bearer token lacks required subject, tenant_id, or roles claims")
        issued_at, expires_at = claims.get("iat"), claims.get("exp")
        if (type(issued_at) not in {int, float} or type(expires_at) not in {int, float}
                or not 0 < expires_at - issued_at <= MAX_TOKEN_LIFETIME_SECONDS):
            raise InvalidBearerToken("bearer token lifetime exceeds the configured service limit")
        return Identity(subject=subject, tenant_id=tenant_id, roles=frozenset(roles), issuer=self.config.issuer,
                        audience=self.config.audience, token_lifetime_seconds=int(expires_at-issued_at))


_IDENTIFIER = re.compile(r"^[^\s\x00]+$")


def _stable_identifier(value: object, maximum: int) -> bool:
    return isinstance(value, str) and 0 < len(value) <= maximum and bool(_IDENTIFIER.fullmatch(value))


def required_role(method: str) -> str:
    return "aetherstack:read" if method.upper() in {"GET", "HEAD"} else "aetherstack:write"
