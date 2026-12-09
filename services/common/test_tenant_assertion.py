import base64
import hashlib
import hmac
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.tenant_assertion import (
    TenantAssertionError,
    TenantAssertionVerifier,
    mint_tenant_assertion,
    tenant_namespace,
)


SECRET = "s" * 48


def test_assertion_is_signed_expiring_and_audience_bound():
    token = mint_tenant_assertion(
        SECRET, subject="user-17", tenant_id="team-a", audience="guardrails", now=100
    )
    claims = TenantAssertionVerifier(SECRET, "guardrails").verify(token, now=130)
    assert claims["sub"] == "user-17"
    assert claims["tenant_id"] == "team-a"
    assert claims["jti"]
    assert claims["exp"] == 160
    assert tenant_namespace("team-a") != tenant_namespace("team-b")

    with pytest.raises(TenantAssertionError, match="currently valid"):
        TenantAssertionVerifier(SECRET, "guardrails").verify(token, now=160)
    with pytest.raises(TenantAssertionError, match="claims are invalid"):
        TenantAssertionVerifier(SECRET, "orchestrator").verify(token, now=130)


def test_assertion_rejects_tampering_bad_signature_and_unsafe_claims():
    token = mint_tenant_assertion(
        SECRET, subject="user-17", tenant_id="team-a", audience="guardrails", now=100
    )
    header, payload, signature = token.split(".")
    forged = header + "." + payload[:-1] + ("A" if payload[-1] != "A" else "B") + "." + signature
    verifier = TenantAssertionVerifier(SECRET, "guardrails")
    with pytest.raises(TenantAssertionError, match="signature"):
        verifier.verify(forged, now=110)
    with pytest.raises(TenantAssertionError, match="signature"):
        TenantAssertionVerifier("x" * 48, "guardrails").verify(token, now=110)
    with pytest.raises(TenantAssertionError, match="lifetime"):
        mint_tenant_assertion(
            SECRET, subject="user-17", tenant_id="team-a", audience="guardrails", ttl_seconds=61
        )
    with pytest.raises(TenantAssertionError, match="invalid tenant"):
        mint_tenant_assertion(
            SECRET, subject="user-17", tenant_id="team a", audience="guardrails"
        )


def test_guardrails_verifier_rejects_replayed_assertion():
    token = mint_tenant_assertion(
        SECRET, subject="user-17", tenant_id="team-a", audience="guardrails", now=100
    )
    verifier = TenantAssertionVerifier(SECRET, "guardrails", consume_replay=True)
    verifier.verify(token, now=110)
    with pytest.raises(TenantAssertionError, match="replay"):
        verifier.verify(token, now=111)


@pytest.mark.parametrize("duplicate_part", ["header", "claims"])
def test_signed_assertion_rejects_duplicate_json_properties(duplicate_part):
    def encode(raw):
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    if duplicate_part == "header":
        header = b'{"alg":"none","alg":"HS256","typ":"JWT"}'
        claims = json.dumps({
            "iss": "aetherstack-workbench", "aud": "guardrails", "sub": "user-17",
            "tenant_id": "team-a", "iat": 100, "exp": 160, "jti": "unique-jti-value-12345",
        }, separators=(",", ":")).encode()
    else:
        header = b'{"alg":"HS256","typ":"JWT"}'
        claims = (
            b'{"iss":"aetherstack-workbench","aud":"guardrails","sub":"user-17",'
            b'"tenant_id":"team-b","tenant_id":"team-a","iat":100,"exp":160,'
            b'"jti":"unique-jti-value-12345"}'
        )
    signing_input = encode(header) + "." + encode(claims)
    signature = hmac.new(SECRET.encode(), signing_input.encode("ascii"), hashlib.sha256).digest()
    token = signing_input + "." + encode(signature)

    with pytest.raises(TenantAssertionError, match="invalid tenant assertion claims"):
        TenantAssertionVerifier(SECRET, "guardrails").verify(token, now=110)
