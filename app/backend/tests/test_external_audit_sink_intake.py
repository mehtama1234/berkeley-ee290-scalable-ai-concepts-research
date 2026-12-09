import json
from datetime import datetime, timedelta, timezone

from scripts.check_external_audit_sink_intake import evaluate_intake, TEMPLATE_PATH


def _completed():
    item = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    item.update(intake_id="archive-selection-1", status="operator_reviewed")
    item["sink"].update(sink_id="archive-prod", service="Example Archive",
        account_reference="org-account/audit", service_endpoint="https://archive.example.net",
        api_version="2026-01", documentation_reference="https://docs.example.net/audit-v2")
    item["authentication"].update(mode="workload_identity", identity_owner="identity-team",
        credential_reference="workload-identity://audit-archive", inline_secret_present=False)
    item["write_contract"].update(method_reference="PUT /objects/{key}", overwrite_policy="create_only",
        idempotency_reference="conditional create keyed by challenge", idempotency_window_seconds=604800,
        checksum_algorithm="SHA-256",
        object_identity_reference="tenant/audit/{export_sha256}",
        independent_readback_method="separate read role retrieves exact object",
        readback_evidence_reference="change/ARCHIVE-1/readback")
    item["receipt_contract"].update(format_reference="signed native receipt v2",
        signature_algorithm="Ed25519", signer_key_sha256="a" * 64,
        trust_source_reference="security change/ARCHIVE-1", native_semantics_reference="provider doc section 4.2")
    item["retention"].update(minimum_days=180, deletion_protection="compliance_lock",
        legal_hold_behavior="hold blocks deletion and expiry", policy_reference="policy/AUDIT-RETENTION-1")
    item["recovery"].update(owner="recovery-owner", runbook_reference="runbook/AUDIT-RESTORE-1",
        last_drill_at=(now - timedelta(days=20)).isoformat(), rpo_seconds=3600,
        rto_seconds=14400, drill_receipt_reference="drill/RECOVERY-1")
    item["owners"].update(service_owner="archive-owner", audit_custodian="audit-custodian",
        security_reviewer="security-reviewer", identity_owner="identity-owner", recovery_owner="recovery-owner")
    item["review"].update(selected_at=(now - timedelta(days=1)).isoformat(),
        decision_reference="change/ARCHIVE-1", reviewer_ids=["audit-custodian", "security-reviewer"])
    return item


def test_selection_packet_template_stays_incomplete_and_closes_gates():
    report = evaluate_intake(TEMPLATE_PATH.read_bytes())
    assert report["intake_complete"] is False
    assert report["sink_adapter_implemented"] is False
    assert report["external_durability_verified"] is False
    assert report["production_access_granted"] is False
    assert "review:operator_review_required" in report["blockers"]


def test_complete_synthetic_packet_requires_distinct_reviewed_owners():
    report = evaluate_intake(json.dumps(_completed()).encode())
    assert report["intake_complete"] is True, report["blockers"]
    assert report["operator_review_claimed"] is True
    assert report["sink_transport_identity_verified"] is False
    assert report["external_durability_verified"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False


def test_sink_selection_rejects_inline_credential_url_and_owner_conflict():
    item = _completed()
    item["sink"]["service_endpoint"] = "https://user:secret@archive.example.net/write?token=x"
    item["owners"]["security_reviewer"] = item["owners"]["service_owner"]
    item["review"]["reviewer_ids"] = [item["owners"]["audit_custodian"], item["owners"]["service_owner"]]
    report = evaluate_intake(json.dumps(item).encode())
    assert "sink:service_endpoint_must_be_https_without_credentials_query_or_fragment" in report["blockers"]
    assert "owners:security_reviewer_must_be_distinct_from_service_owner" in report["blockers"]
    assert "review:service_owner_cannot_be_sole_approver" in report["blockers"]
    assert report["intake_complete"] is False


def test_sink_selection_rejects_no_deletion_lock_or_stale_recovery_drill():
    item = _completed()
    item["retention"]["deletion_protection"] = "none"
    item["recovery"]["last_drill_at"] = (datetime.now(timezone.utc) - timedelta(days=500)).isoformat()
    report = evaluate_intake(json.dumps(item).encode())
    assert "retention:deletion_protection_review_required" in report["blockers"]
    assert "recovery:drill_older_than_one_year" in report["blockers"]


def test_sink_selection_requires_idempotency_window_to_cover_recovery_objective():
    item = _completed()
    item["write_contract"]["idempotency_window_seconds"] = 3600
    item["recovery"]["rto_seconds"] = 7200
    report = evaluate_intake(json.dumps(item).encode())
    assert "write_contract:idempotency_window_must_cover_recovery_rto" in report["blockers"]


def test_sink_selection_uses_duplicate_rejecting_json():
    report = evaluate_intake(b'{"schema":"wrong","schema":"shadowed"}')
    assert report["intake_complete"] is False
    assert report["blockers"] == ["intake:strict_json_invalid"]
