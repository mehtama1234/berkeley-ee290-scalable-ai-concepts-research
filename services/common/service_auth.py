"""Small shared-secret helpers for authenticated service-to-service HTTP calls."""
from __future__ import annotations

import hmac
import os
from collections.abc import Mapping

SERVICE_TOKEN_HEADER = "X-AetherStack-Service-Token"
MIN_SERVICE_TOKEN_CHARS = 32


class ServiceAuthConfigurationError(ValueError):
    pass


def service_token_from_env(name: str, *, required: bool = False) -> str | None:
    token = os.getenv(name, "")
    if not token:
        if required:
            raise ServiceAuthConfigurationError(f"{name} is required for authenticated service mode")
        return None
    if len(token) < MIN_SERVICE_TOKEN_CHARS or any(char.isspace() for char in token):
        raise ServiceAuthConfigurationError(
            f"{name} must contain at least {MIN_SERVICE_TOKEN_CHARS} non-whitespace characters"
        )
    return token


def service_token_matches(expected: str | None, supplied: str | None) -> bool:
    """Allow requests without configured auth only in local development mode."""
    if expected is None:
        return True
    return isinstance(supplied, str) and hmac.compare_digest(expected, supplied)


def service_principal_for_token(
    expected_by_principal: Mapping[str, str], supplied: str | None
) -> str | None:
    """Return the configured caller identity for a matching service credential."""
    if not isinstance(supplied, str):
        return None
    principal = None
    for name, expected in expected_by_principal.items():
        if hmac.compare_digest(expected, supplied):
            principal = name
    return principal


def require_unique_service_tokens(tokens: Mapping[str, str | None]) -> None:
    """Reject shared credentials that accidentally collapse destination boundaries."""
    configured = [(name, token) for name, token in tokens.items() if token is not None]
    for index, (name, token) in enumerate(configured):
        for other_name, other_token in configured[index + 1:]:
            if hmac.compare_digest(token, other_token):
                raise ServiceAuthConfigurationError(
                    f"{name} and {other_name} must use distinct service tokens"
                )
