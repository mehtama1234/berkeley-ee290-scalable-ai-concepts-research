import hashlib, json
from pathlib import Path
from datetime import datetime, timezone

import pytest

from app.backend.auth import AuthConfig, AuthConfigurationError, Identity
from app.backend.oidc_review_bindings import load_provider_audit_oidc_roster, match_provider_audit_reviewer, ROLES

ISSUER="https://identity.example.test/"
AUDIENCE="aetherstack-workbench"
CONFIG=AuthConfig(mode="oidc_api",issuer=ISSUER,audience=AUDIENCE,jwks_url=ISSUER+"keys")


def _roster():
    return {"schema":"aetherstack.provider-audit-oidc-review-roster/1","roster_id":"test-roster",
      "issuer":ISSUER,"audience":AUDIENCE,"issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
      "bindings":[{"reviewer_role":role,"reviewer_id":f"reviewer-{role}","tenant_id":"team-a",
        "subject":f"subject-{role}","role_claim":f"aetherstack:review:{role}"} for role in ROLES]}


def _load(value=None, pin=None, **kwargs):
    raw=json.dumps(value or _roster())
    return load_provider_audit_oidc_roster(CONFIG,raw=raw,pinned_sha256=pin or hashlib.sha256(raw.encode()).hexdigest(),**kwargs)


def test_roster_requires_exact_external_pin_issuer_roles_and_current_validity():
    roster,digest=_load(now=datetime(2026,12,6,tzinfo=timezone.utc))
    assert digest==hashlib.sha256(json.dumps(_roster()).encode()).hexdigest()
    assert {item["reviewer_role"] for item in roster["bindings"]}==set(ROLES)
    with pytest.raises(AuthConfigurationError,match="does not match its independent pin"):
        _load(pin="0"*64)
    wrong_issuer=_roster(); wrong_issuer["issuer"]="https://other.example.test/"
    with pytest.raises(AuthConfigurationError,match="issuer and audience"):
        _load(wrong_issuer)
    incomplete=_roster(); incomplete["bindings"].pop()
    with pytest.raises(AuthConfigurationError,match="roster is invalid"):
        _load(incomplete)
    cross_tenant=_roster(); cross_tenant["bindings"][0]["tenant_id"]="tenant-b"
    with pytest.raises(AuthConfigurationError,match="share one tenant"):
        _load(cross_tenant)
    expired=_roster(); expired["expires_at"]="2026-01-01T00:00:00Z"
    with pytest.raises(AuthConfigurationError,match="not currently valid"):
        _load(expired,now=datetime(2026,12,6,tzinfo=timezone.utc))


def test_reviewer_match_requires_exact_signed_subject_tenant_issuer_and_role():
    roster,_=_load()
    binding=roster["bindings"][-1]
    identity=Identity(binding["subject"],binding["tenant_id"],frozenset({binding["role_claim"]}),ISSUER)
    assert match_provider_audit_reviewer(roster,reviewer_role=binding["reviewer_role"],reviewer_id=binding["reviewer_id"],identity=identity)==binding
    with pytest.raises(PermissionError):
        match_provider_audit_reviewer(roster,reviewer_role=binding["reviewer_role"],reviewer_id="forged",identity=identity)
    with pytest.raises(PermissionError):
        match_provider_audit_reviewer(roster,reviewer_role=binding["reviewer_role"],reviewer_id=binding["reviewer_id"],
            identity=Identity(binding["subject"],"other-team",frozenset({binding["role_claim"]}),ISSUER))


def test_roster_preflight_cli_checks_exact_pinned_bytes(tmp_path):
    import subprocess, sys
    root=Path(__file__).resolve().parents[3]
    path=tmp_path/"roster.json"
    raw=json.dumps(_roster())
    path.write_text(raw)
    pin=hashlib.sha256(raw.encode()).hexdigest()
    result=subprocess.run([sys.executable,str(root/"scripts/check_provider_audit_oidc_review_roster.py"),str(path),
        "--issuer",ISSUER,"--audience",AUDIENCE,"--sha256",pin],cwd=root,capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr
    report=json.loads(result.stdout)
    assert report["valid_roster"] is True and report["reviewer_binding_count"]==5
    assert report["independent_pin_origin_verified"] is False
    changed=subprocess.run([sys.executable,str(root/"scripts/check_provider_audit_oidc_review_roster.py"),str(path),
        "--issuer",ISSUER,"--audience",AUDIENCE,"--sha256","0"*64],cwd=root,capture_output=True,text=True)
    assert changed.returncode==3 and json.loads(changed.stdout)["valid_roster"] is False
