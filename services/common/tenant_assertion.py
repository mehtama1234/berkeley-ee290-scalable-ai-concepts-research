"""Short-lived, audience-bound tenant assertions for internal HTTP hops."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Any

from services.common.strict_json import decode_unique_json


ISSUER = "aetherstack-workbench"
MAX_ASSERTION_TTL_SECONDS = 60
MAX_ASSERTION_CHARS = 8192
MAX_REPLAY_ENTRIES = 50_000


class TenantAssertionError(ValueError):
    """Invalid, expired, replayed, or misrouted tenant assertion."""


def tenant_namespace(tenant_id: str) -> str:
    if not isinstance(tenant_id, str) or not tenant_id or len(tenant_id) > 200 or any(ch.isspace() for ch in tenant_id):
        raise TenantAssertionError("invalid tenant identifier")
    return hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    if not value or any(ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for ch in value):
        raise TenantAssertionError("invalid assertion encoding")
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, TypeError):
        raise TenantAssertionError("invalid assertion encoding") from None


def mint_tenant_assertion(
    secret: str,
    *,
    subject: str,
    tenant_id: str,
    audience: str,
    ttl_seconds: int = MAX_ASSERTION_TTL_SECONDS,
    now: int | None = None,
) -> str:
    if not isinstance(secret, str) or len(secret) < 32 or any(ch.isspace() for ch in secret):
        raise TenantAssertionError("tenant assertion secret must contain at least 32 non-whitespace characters")
    if not isinstance(subject, str) or not subject or len(subject) > 255 or any(ch.isspace() for ch in subject):
        raise TenantAssertionError("invalid assertion subject")
    tenant_namespace(tenant_id)
    if not isinstance(audience, str) or not audience or len(audience) > 100 or any(ch.isspace() for ch in audience):
        raise TenantAssertionError("invalid assertion audience")
    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or not 1 <= ttl_seconds <= MAX_ASSERTION_TTL_SECONDS:
        raise TenantAssertionError("assertion lifetime must be between 1 and 60 seconds")
    issued_at = int(time.time()) if now is None else now
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {
        "iss": ISSUER,
        "aud": audience,
        "sub": subject,
        "tenant_id": tenant_id,
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
        "jti": secrets.token_urlsafe(18),
    }
    signing_input = _b64encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode()) + "." + _b64encode(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode()
    )
    signature = hmac.new(secret.encode(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return signing_input + "." + _b64encode(signature)


class TenantAssertionVerifier:
    def __init__(self, secret: str, audience: str, *, consume_replay: bool = False):
        if not isinstance(secret, str) or len(secret) < 32 or any(ch.isspace() for ch in secret):
            raise TenantAssertionError("tenant assertion secret must contain at least 32 non-whitespace characters")
        if not audience or len(audience) > 100:
            raise TenantAssertionError("invalid assertion audience")
        self.secret = secret.encode()
        self.audience = audience
        self.consume_replay = consume_replay
        self._lock = threading.Lock()
        self._seen: dict[str, int] = {}

    def verify(self, token: str, *, now: int | None = None) -> dict[str, Any]:
        if not isinstance(token, str) or not token or len(token) > MAX_ASSERTION_CHARS:
            raise TenantAssertionError("invalid tenant assertion")
        parts = token.split(".")
        if len(parts) != 3:
            raise TenantAssertionError("invalid tenant assertion")
        signing_input = parts[0] + "." + parts[1]
        signature = _b64decode(parts[2])
        expected = hmac.new(self.secret, signing_input.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, signature):
            raise TenantAssertionError("invalid tenant assertion signature")
        try:
            header = decode_unique_json(_b64decode(parts[0]).decode("utf-8"))
            claims = decode_unique_json(_b64decode(parts[1]).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise TenantAssertionError("invalid tenant assertion claims") from None
        if not isinstance(header, dict) or header != {"alg": "HS256", "typ": "JWT"} or not isinstance(claims, dict):
            raise TenantAssertionError("invalid tenant assertion header or claims")
        subject, tenant_id, jti = claims.get("sub"), claims.get("tenant_id"), claims.get("jti")
        iat, exp = claims.get("iat"), claims.get("exp")
        if (
            claims.get("iss") != ISSUER
            or claims.get("aud") != self.audience
            or not isinstance(subject, str) or not subject or len(subject) > 255 or any(ch.isspace() for ch in subject)
            or not isinstance(jti, str) or len(jti) < 16 or len(jti) > 100
            or not isinstance(iat, int) or isinstance(iat, bool)
            or not isinstance(exp, int) or isinstance(exp, bool)
            or exp <= iat or exp - iat > MAX_ASSERTION_TTL_SECONDS
        ):
            raise TenantAssertionError("tenant assertion claims are invalid")
        tenant_namespace(tenant_id)
        current = int(time.time()) if now is None else now
        if iat > current + 5 or exp <= current:
            raise TenantAssertionError("tenant assertion is not currently valid")
        if self.consume_replay:
            with self._lock:
                self._seen = {seen_jti: expiry for seen_jti, expiry in self._seen.items() if expiry > current}
                if jti in self._seen:
                    raise TenantAssertionError("tenant assertion replay rejected")
                if len(self._seen) >= MAX_REPLAY_ENTRIES:
                    raise TenantAssertionError("tenant assertion replay cache is full")
                self._seen[jti] = exp
        return claims
