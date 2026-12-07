import hashlib, json
from scripts.check_external_audit_provider_adapter_acceptance import evaluate_acceptance, TEMPLATE_PATH
from test_external_audit_provider_intake import _completed_template

def _completed_acceptance(intake):
    value=json.loads(TEMPLATE_PATH.read_text())
    value.update({"status":"operator_reviewed","provider_id":intake["provider"]["provider_id"]})
    value["intake_sha256"]=hashlib.sha256(json.dumps(intake).encode()).hexdigest()
    value["api_contract"].update({"api_version":"v2","documentation_url":"https://docs.vendor.test/audit/v2",
      "documentation_sha256":"a"*64,"captured_at":"2026-12-01T12:00:00Z"})
    value["transport"].update({"certificate_validation":True,"identity_reference":"workload-identity://audit-reader",
      "audience":"audit.vendor.test","read_role_reference":"policy://audit-read-only"})
    value["receipt_validation"].update({"native_format_reference":"schema://vendor/receipt/v2",
      "trust_source_reference":"kms://reviewed-provider-signing-keys","rotation_and_revocation_reference":"runbook://provider-key-rotation",
      "native_signature_verified":True,"field_mapping_reference":"review://provider-receipt-mapping/1"})
    value["retry"]["backoff_reference"]="policy://bounded-exponential-backoff"
    value["test_evidence"].update({"fixture_suite_reference":"test://synthetic/provider-fixtures",
      "live_identity_test_reference":"evidence://reviewed/live-identity-check",
      "provider_failure_test_reference":"evidence://reviewed/provider-failure-matrix",
      "read_only_audit_reference":"evidence://reviewed/read-only-api-audit"})
    value["owners"].update({"service_owner":intake["owners"]["service_owner"],
      "security_reviewer":intake["owners"]["security_reviewer"],
      "identity_reviewer":intake["owners"]["identity_owner"],
      "audit_custodian":intake["owners"]["audit_custodian"],
      "decision_reference":"decision://provider-adapter/1"})
    return value

def test_unselected_template_is_blocked_and_cannot_open_production_gates():
    report=evaluate_acceptance(TEMPLATE_PATH.read_bytes())
    assert report["acceptance_checklist_complete"] is False
    assert "intake:reviewed_provider_intake_file_required" in report["blockers"]
    assert report["provider_adapter_implemented"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False

def test_reviewed_checklist_must_bind_to_complete_selected_intake_and_stays_non_authorizing():
    intake=_completed_template(); intake_raw=json.dumps(intake).encode()
    report=evaluate_acceptance(json.dumps(_completed_acceptance(intake)).encode(),intake_raw)
    assert report["acceptance_checklist_complete"] is True and report["blockers"]==[]
    assert report["operator_review_claimed"] is True
    assert report["provider_native_identity_verified"] is False
    assert report["external_retention_verified"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False

def test_checklist_rejects_intake_substitution_and_role_overlap():
    intake=_completed_template(); intake_raw=json.dumps(intake).encode()
    checklist=_completed_acceptance(intake); checklist["owners"]["security_reviewer"]=checklist["owners"]["service_owner"]
    report=evaluate_acceptance(json.dumps(checklist).encode(),intake_raw)
    assert "owners:service_security_identity_and_audit_roles_must_be_distinct" in report["blockers"]
    report=evaluate_acceptance(json.dumps(_completed_acceptance(intake)).encode(),intake_raw+b" ")
    assert "intake:provider_intake_digest_mismatch" in report["blockers"]
