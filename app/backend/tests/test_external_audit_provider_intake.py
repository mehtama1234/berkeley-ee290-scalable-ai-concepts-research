import json
from scripts.check_external_audit_provider_intake import evaluate_intake, TEMPLATE_PATH

def _completed_template():
    value=json.loads(TEMPLATE_PATH.read_text())
    value.update({"intake_id":"audit-retention-intake-2026-01","status":"operator_reviewed"})
    value["provider"].update({"provider_id":"chosen-provider","account_reference":"org/audit-prod","service_endpoint":"https://audit.vendor.test/v2",
      "api_version":"v2","documentation_reference":"docs://provider/audit/v2"})
    value["authentication"].update({"mode":"workload_identity","identity_owner":"Platform Identity Owner",
      "credential_reference":"workload-identity://aetherstack/audit-reader"})
    value["receipt_contract"].update({"format_reference":"schema://provider/retention-receipt/v2","signature_algorithm":"Ed25519",
      "signer_key_sha256":"a"*64,"trust_source_reference":"audit://trust/provider-signing-keys","provider_receipt_reference":"audit://receipts/receipt-123"})
    value["retrieval"].update({"method":"authenticated_api","object_identity_reference":"object://audit/checkpoint-123",
      "independent_readback_method":"second authenticated GET using separate audit-reader role",
      "readback_evidence_reference":"evidence://audit/readback-123"})
    value["retention"].update({"minimum_days":365,"deletion_protection":"compliance_lock",
      "legal_hold_behavior":"legal hold pauses retention expiry","policy_reference":"policy://audit/retention/365d",
      "external_receipt_id":"provider-receipt-123"})
    value["recovery"].update({"owner":"Recovery Owner","runbook_reference":"runbook://audit/recovery",
      "last_drill_at":"2026-11-01T12:00:00Z","rpo_seconds":3600,"rto_seconds":14400,
      "drill_receipt_reference":"evidence://audit/recovery-drill"})
    value["owners"].update({"service_owner":"Provider Service Owner","audit_custodian":"AetherStack Audit Custodian",
      "security_reviewer":"Platform Security Reviewer","identity_owner":"Platform Identity Owner","recovery_owner":"Recovery Owner"})
    value["review"].update({"selected_at":"2026-12-01T12:00:00Z","decision_reference":"decision://provider-selection/7",
      "reviewer_ids":["Platform Security Reviewer","Platform Identity Owner"]})
    return value

def test_blank_provider_intake_template_lists_missing_decisions_and_keeps_gates_closed():
    report=evaluate_intake(TEMPLATE_PATH.read_bytes())
    assert report["intake_complete"] is False
    assert "/provider/provider_id:unset" in report["blockers"]
    assert report["audit_retention_gate_satisfied"] is False
    assert report["provider_adapter_implemented"] is False
    assert report["production_access_granted"] is False

def test_complete_operator_contract_passes_preflight_without_claiming_provider_verification():
    report=evaluate_intake(json.dumps(_completed_template()).encode())
    assert report["intake_complete"] is True and report["blockers"]==[]
    assert report["operator_review_claimed"] is True
    assert report["provider_identity_independently_verified"] is False
    assert report["external_retention_verified"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["deployment_triggered"] is False

def test_provider_intake_rejects_inline_secrets_and_credential_bearing_endpoint():
    value=_completed_template(); value["api_token"]="fixture-secret-value"
    value["provider"]["service_endpoint"]="https://operator:secret@audit.vendor.test/api?token=secret"
    report=evaluate_intake(json.dumps(value).encode()); encoded=json.dumps(report)
    assert report["intake_complete"] is False
    assert "schema:/:additionalProperties" in report["blockers"]
    assert "provider:service_endpoint_must_be_https_without_credentials_query_or_fragment" in report["blockers"]
    assert "fixture-secret-value" not in encoded and "secret" not in encoded

def test_provider_intake_requires_distinct_service_and_audit_owners():
    value=_completed_template(); value["owners"]["audit_custodian"]=value["owners"]["service_owner"]
    report=evaluate_intake(json.dumps(value).encode())
    assert "owners:audit_custodian_must_be_distinct_from_service_owner" in report["blockers"]
