import json, os, stat
import pytest
from scripts.export_provider_audit_identity_bindings import canonical_export, main

def _report():
    digest="a"*64
    return {"schema":"aetherstack.provider-audit-review-identity-bindings/1",
        "packet_sha256":digest,"current_roster_sha256":"b"*64,
        "current_roster_issuer":"https://issuer.example","tenant_id":"tenant-a",
        "roster_digest_pin_matched":True,"roster_independently_controlled":False,
        "offline_receipt_bytes_verified":False,"authorization_changed":False,
        "production_access_granted":False,"identity_provider_authenticated":True,
        "identity_bindings":[{"audit_id":1,"occurred_at":"2026-12-06T00:00:00Z",
            "actor_sub":"reviewer-1","tenant_id":"tenant-a","packet_id":"packet-1",
            "packet_sha256":digest,"receipt_id":"receipt-1","receipt_sha256":"c"*64,
            "reviewer_role":"security_reviewer","reviewer_id":"Reviewer One",
            "oidc_issuer":"https://issuer.example","oidc_subject":"reviewer-1",
            "role_claim":"security","review_roster_sha256":"b"*64,
            "identity_authenticated":True,"offline_receipt_bytes_verified":False,
            "authorization_changed":False,"production_access_granted":False,
            "current_roster_binding":True}]}

def test_export_is_deterministic_and_restrictive(tmp_path):
    source=tmp_path/"report.json"; source.write_text(json.dumps(_report(),indent=2))
    first,digest=canonical_export(source)
    source.write_text(json.dumps(_report(),sort_keys=True))
    second,digest2=canonical_export(source)
    assert first==second and digest==digest2
    output=tmp_path/"private-export.json"
    source.write_text(json.dumps(_report()))
    assert main([str(source),"--output",str(output)])==0
    assert output.read_bytes()==first
    assert stat.S_IMODE(output.stat().st_mode)==0o600
    assert main([str(source),"--output",str(output)])==2

def test_export_rejects_cross_tenant_or_open_gate_rows(tmp_path):
    report=_report(); report["identity_bindings"][0]["tenant_id"]="tenant-b"
    source=tmp_path/"bad.json"; source.write_text(json.dumps(report))
    with pytest.raises(ValueError,match="row_invalid"):
        canonical_export(source)
    report=_report(); report["production_access_granted"]=True
    source.write_text(json.dumps(report))
    with pytest.raises(ValueError,match="invalid_or_unsafe"):
        canonical_export(source)

def test_export_preserves_prior_roster_binding_history(tmp_path):
    report=_report(); row=report["identity_bindings"][0]
    row["current_roster_binding"]=False
    row["oidc_issuer"]="https://previous-issuer.example"
    row["review_roster_sha256"]="d"*64
    source=tmp_path/"history.json"; source.write_text(json.dumps(report))
    exported,_=canonical_export(source)
    assert json.loads(exported)["identity_bindings"][0]["current_roster_binding"] is False
