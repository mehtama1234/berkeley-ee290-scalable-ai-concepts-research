"""Validate an independently pinned OIDC identity roster for provider-audit reviews."""
from __future__ import annotations
import hashlib, os, re
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from .auth import AuthConfig, AuthConfigurationError
from services.common.strict_json import decode_unique_json

ROOT=Path(__file__).resolve().parents[2]
SCHEMA=ROOT/"vision/schemas/provider-audit-oidc-review-roster-v1.schema.json"
ROLES=("decision_owner","security_reviewer","identity_reviewer","audit_custodian","data_steward")
MAX_ROSTER_BYTES=64*1024

def load_provider_audit_oidc_roster(config:AuthConfig,*,raw:str|None=None,pinned_sha256:str|None=None,now=None)->tuple[dict,str]:
    source=os.getenv("AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER","") if raw is None else raw
    pin=os.getenv("AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER_SHA256","") if pinned_sha256 is None else pinned_sha256
    if config.mode!="oidc_api" or not config.issuer or not config.audience:
        raise AuthConfigurationError("provider-audit reviewer binding requires configured OIDC mode")
    if not source or len(source.encode("utf-8"))>MAX_ROSTER_BYTES or not re.fullmatch(r"[0-9a-f]{64}",pin):
        raise AuthConfigurationError("provider-audit reviewer roster and exact SHA-256 pin are required")
    observed=hashlib.sha256(source.encode("utf-8")).hexdigest()
    if observed!=pin: raise AuthConfigurationError("provider-audit reviewer roster digest does not match its independent pin")
    try:
        roster=decode_unique_json(source)
        schema=decode_unique_json(SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema,format_checker=FormatChecker()).validate(roster)
    except Exception as exc:
        raise AuthConfigurationError("provider-audit reviewer roster is invalid") from None
    if roster["issuer"]!=config.issuer or roster["audience"]!=config.audience:
        raise AuthConfigurationError("provider-audit reviewer roster does not match the configured OIDC issuer and audience")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    try:
        issued=datetime.fromisoformat(roster["issued_at"].replace("Z","+00:00"))
        expires=datetime.fromisoformat(roster["expires_at"].replace("Z","+00:00"))
    except (ValueError,TypeError): raise AuthConfigurationError("provider-audit reviewer roster validity interval is invalid") from None
    if issued.utcoffset() is None or expires.utcoffset() is None or issued>instant or expires<=instant:
        raise AuthConfigurationError("provider-audit reviewer roster is not currently valid")
    bindings=roster["bindings"]
    if ({entry["reviewer_role"] for entry in bindings}!=set(ROLES)
            or len({entry["reviewer_id"] for entry in bindings})!=len(ROLES)
            or len({(entry["tenant_id"],entry["subject"]) for entry in bindings})!=len(ROLES)
            or len({entry["tenant_id"] for entry in bindings})!=1
            or len({entry["role_claim"] for entry in bindings})!=len(ROLES)):
        raise AuthConfigurationError("provider-audit reviewer roster roles and identities must be complete and all reviewers must share one tenant")
    return roster,observed

def match_provider_audit_reviewer(roster:dict,*,reviewer_role:str,reviewer_id:str,identity)->dict:
    binding=next((item for item in roster["bindings"] if item["reviewer_role"]==reviewer_role),None)
    if (binding is None or binding["reviewer_id"]!=reviewer_id or binding["subject"]!=identity.subject
            or binding["tenant_id"]!=identity.tenant_id or binding["role_claim"] not in identity.roles
            or identity.issuer!=roster["issuer"]):
        raise PermissionError("authenticated OIDC identity does not match the pinned reviewer roster")
    return binding
