from fastapi.testclient import TestClient
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import os
import sqlite3
import pytest
from jsonschema import Draft202012Validator
from pathlib import Path
import shutil
import subprocess
import sys
import threading

from app.backend.main import app
from app.backend import main as main_module
from app.backend.loaders import ROOT, Repository
from scripts.verify_decision_review_packet import verify_packet as verify_decision_review_packet
from scripts.verify_calibration_artifact import verify_artifact as verify_calibration_artifact
from scripts.verify_trial_readiness_export import verify_export as verify_trial_readiness_export
from app.backend.decision_feedback_export import (
    canonical_digest as canonical_decision_feedback_digest,
    create_export as create_decision_feedback_export,
    verify_export as verify_decision_feedback_export,
)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as live:
        yield live


def test_backend_package_imports_without_pythonpath_backend():
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["AETHERSTACK_AUTH_MODE"] = "local"
    result = subprocess.run(
        [sys.executable, "-c", "import app.backend.main"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_health(client):
    health = client.get("/api/v1/health").json()
    assert health["sha256_integrity_ok"], health["integrity_errors"]
    assert [health[k] for k in ("papers_count","labs_count","mml_count")] == [13,13,12]


def test_lab09_runtime_pin_review_status_is_unconfigured_by_default(client, monkeypatch, tmp_path):
    monkeypatch.delenv("AETHERSTACK_LAB09_ESTIMATE_PATH", raising=False)
    monkeypatch.delenv("AETHERSTACK_LAB09_ESTIMATE_SHA256", raising=False)
    response = client.get("/api/v1/lab09/runtime-pin-review-status")
    assert response.status_code == 200
    status = response.json()
    assert status["status"] == "unconfigured"
    assert status["deployment_policy_signature_verified"] is False
    assert status["checkpoint_current_registry_head_matched"] is False
    assert status["deployment_policy_succession_pin_matched"] is False
    assert status["rollback_protection_independently_verified"] is False
    assert status["held_out_execution_authorized"] is False
    assert status["production_authorization"] is False

    estimate = tmp_path / "estimate.json"
    estimate.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("AETHERSTACK_LAB09_ESTIMATE_PATH", str(estimate))
    monkeypatch.setenv("AETHERSTACK_LAB09_ESTIMATE_SHA256", hashlib.sha256(b"{}").hexdigest())
    invalid = client.get("/api/v1/lab09/runtime-pin-review-status").json()
    assert invalid["status"] == "invalid_estimate"
    assert str(tmp_path) not in json.dumps(invalid)


def test_local_auth_session_enables_synthetic_trial_feedback_actions(client):
    response = client.get("/api/v1/auth/session")
    assert response.status_code == 200
    assert response.json()["trial_action_permissions"] == {
        "can_record_operator_decision": True,
        "can_report_outcomes": True,
        "can_review_provider_packages": False,
    }


def test_local_trial_review_register_never_grants_rights_or_held_out_execution(client):
    response = client.get("/api/v1/trial/reviews")
    assert response.status_code == 200
    body = response.json()
    assert {gate["id"] for gate in body["reviews"]} == {"data_rights", "held_out_custody"}
    assert body["data_rights_verified"] is False
    assert body["held_out_execution_authorized"] is False
    assert all(gate["can_record"] is False for gate in body["reviews"])
    rejected = client.post(
        "/api/v1/trial/reviews/data_rights",
        json={"status": "open", "rationale": "local synthetic review"},
    )
    assert rejected.status_code == 403


def test_local_synthetic_session_cannot_advance_rights_trust_manifest_pin(client):
    response = client.post("/api/v1/source-evidence/rights-trust-manifest-pin", json={
        "action": "approve",
        "manifest_reference": "data/evidence/rights-trust-manifests/test.json",
        "manifest_sha256": "a" * 64,
        "justification": "A local synthetic session is not the accountable policy owner.",
    })
    assert response.status_code == 403


def test_local_trial_session_cannot_create_data_steward_origin_mapping(client):
    status = client.get("/api/v1/trial/evidence-origin-mappings")
    assert status.status_code == 200
    assert status.json()["can_record"] is False
    assert status.json()["data_rights_verified"] is False
    assert status.json()["held_out_execution_authorized"] is False
    rejected = client.post("/api/v1/trial/evidence-origin-mappings", json={
        "status": "attested", "source_reference": "data/evidence/source.txt", "source_sha256": "a" * 64,
        "evidence_origin": "operator_supplied", "rights_scope": "restricted", "review_scope": "local fixture",
        "protocol_sha256": "b" * 64, "rationale": "not a Data Steward",
        "expires_at": "2035-01-01T00:00:00+00:00", "approval_reference": "data/evidence/approval.txt",
        "approval_sha256": "c" * 64,
    })
    assert rejected.status_code == 403


@pytest.mark.parametrize("body", [
    b'{"params":{"kv_link_gbps":5,"kv_link_gbps":0}}',
    b'{"params":{"kv_link_gbps":NaN}}',
])
def test_api_rejects_ambiguous_or_nonstandard_json_before_schema_parsing(client, body):
    response = client.post(
        "/api/v1/labs/lab06/simulate", content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "JSON body is invalid or ambiguous"}


def test_federated_evidence_report_api_is_local_and_read_only(client):
    report = client.get("/api/v1/evidence/federated-report")
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["schema"] == "aetherstack.federated-validation-report/1"
    assert len(body["content_sha256"]) == 64
    assert body["input_manifest"]["schema"]["sha256"]
    assert body["summary"] == {
        "record_count": 4,
        "validated_count": 4,
        "invalid_count": 0,
        "source_verified_count": 4,
        "imported_count": 4,
        "draft_count": 4,
        "claims_allowed_true_count": 0,
        "comparison_count": 6,
        "non_comparable_count": 6,
        "decision_review_eligible_count": 0,
        "imported_github_artifact_count": 5,
        "imported_github_directly_referenced_count": 2,
        "imported_github_adapter_linked_count": 3,
        "imported_github_unreferenced_count": 0,
        "imported_github_invalid_count": 0,
        "imported_github_unsafe_entry_count": 0,
        "adapter_lineage_verified_count": 4,
        "adapter_lineage_invalid_count": 0,
    }
    assert all(row["source_check"]["status"] == "verified" for row in body["records"])
    assert all("source_uri" not in item for item in body["imported_github_reconciliation"]["artifacts"])


def test_federated_evidence_report_api_returns_bounded_error(client, monkeypatch):
    from app.backend import main
    from app.backend.evidence_record_store import EvidenceRecordError

    def fail_report(**_kwargs):
        raise EvidenceRecordError("internal validation detail")

    monkeypatch.setattr(main, "build_federated_report", fail_report)
    response = client.get("/api/v1/evidence/federated-report")
    assert response.status_code == 503
    assert response.json() == {"detail": "Federated evidence report unavailable"}


def test_federated_export_status_api_exposes_only_compact_diagnostic_counts(client, monkeypatch):
    from app.backend import main

    monkeypatch.setattr(main, "diagnose_federated_exports", lambda **_kwargs: {
        "diagnostic_count": 2,
        "error_count": 1,
        "warning_count": 1,
        "alert_triggered": True,
        "aggregate_status_sha256": "a" * 64,
        "record_count": 4,
        "claims_allowed_true_count": 0,
        "decision_review_eligible_count": 0,
        "diagnostics": [
            {"file": "private-record-name.json", "status": "invalid_record"},
            {"file": "secret-input.adapter-provenance.json", "status": "orphan_adapter_sidecar"},
        ],
    })
    response = client.get("/api/v1/evidence/federated-export-status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "schema": "aetherstack.federated-export-status/1",
        "status": "attention",
        "record_count": 4,
        "diagnostic_count": 2,
        "error_count": 1,
        "warning_count": 1,
        "alert_triggered": True,
        "aggregate_status_sha256": "a" * 64,
        "read_only": True,
        "claims_allowed_true_count": 0,
        "decision_review_eligible_count": 0,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
    }
    assert "private-record-name" not in response.text
    assert "secret-input" not in response.text


def test_matched_trial_readiness_api_reports_missing_fields_without_authorizing_execution(client):
    response = client.get("/api/v1/trial/readiness")
    assert response.status_code == 200
    report = response.json()
    assert report["schema"] == "aetherstack.matched-trial-readiness/1"
    assert report["protocol"] == "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md"
    assert report["registration_fields_complete"] is False
    assert report["required_field_count"] == report["expected_required_field_count"] == 39
    assert len(report["missing_or_placeholder_fields"]) == (
        report["required_field_count"] - report["completed_field_count"]
    )
    assert report["missing_required_fields"] == []
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert "/workspace" not in report["protocol"]


def test_local_readiness_evidence_reference_register_is_read_only_for_synthetic_mode(client):
    report = client.get("/api/v1/trial/readiness/evidence-references")
    assert report.status_code == 200
    body = report.json()
    assert body["references"] == []
    assert body["can_record_owners"] == []
    assert body["coverage_summary"]["open_owner_actions"] == sum(
        len(action["owners"]) for action in client.get("/api/v1/trial/readiness").json()["next_actions"]
    )
    assert body["coverage_summary"]["actions_with_references"] == 0
    assert body["coverage_summary"]["actions_without_references"] == body["coverage_summary"]["open_owner_actions"]
    assert all(item["latest_source_check_status"] == "no_reference" for item in body["coverage"])
    handoff_response = client.get("/api/v1/trial/readiness/handoff")
    assert handoff_response.status_code == 200
    assert "attachment; filename=\"aetherstack-trial-readiness-handoff-v1.json\"" in handoff_response.headers["content-disposition"]
    handoff = handoff_response.json()
    handoff_schema = json.loads((ROOT / "vision/schemas/trial-readiness-coordinator-handoff-v1.schema.json").read_text())
    Draft202012Validator.check_schema(handoff_schema)
    Draft202012Validator(handoff_schema).validate(handoff)
    assert verify_trial_readiness_export(handoff)["valid"] is True
    handoff_digest = handoff.pop("handoff_sha256")
    assert handoff_digest == hashlib.sha256(
        json.dumps(handoff, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    assert handoff["schema"] == "aetherstack.trial-readiness-coordinator-handoff/1"
    assert handoff["protocol_sha256"] == body["protocol_sha256"]
    assert handoff["coverage_summary"] == body["coverage_summary"]
    assert handoff["authorization"] == {
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    assert all(owner["required_oidc_role"] for action in handoff["open_actions"] for owner in action["owners"])
    assert "evidence_bytes" not in handoff
    assert len(handoff["open_actions"]) == len(client.get("/api/v1/trial/readiness").json()["next_actions"])
    change_summary = client.get("/api/v1/trial/readiness/handoff/change-summary").json()
    assert change_summary["status"] == "no_acknowledgement"
    assert change_summary["acknowledgement"] is None
    assert change_summary["changes"] == []
    assert change_summary["data_rights_verified"] is False
    assert change_summary["held_out_execution_authorized"] is False
    assert client.get("/api/v1/trial/readiness/handoff/change-packet").status_code == 409
    assert body["data_rights_verified"] is False
    assert body["held_out_execution_authorized"] is False
    readiness = client.get("/api/v1/trial/readiness").json()
    action = next(item for item in readiness["next_actions"] if item["field"] == "Data rights and access authorization")
    forbidden = client.post("/api/v1/trial/readiness/evidence-references", json={
        "protocol_sha256": readiness["protocol_sha256"],
        "field_name": action["field"], "owner": "Data Steward",
        "evidence_reference": "synthetic/reference.json", "evidence_sha256": "a" * 64,
        "rationale": "Synthetic API fixture; no real evidence is cited.",
    })
    assert forbidden.status_code == 403


def test_trial_readiness_cli_and_api_match_on_incomplete_and_complete_fixtures(client, tmp_path, monkeypatch):
    from scripts.check_matched_trial_readiness import REQUIRED_FIELDS

    checker = ROOT / "scripts/check_matched_trial_readiness.py"
    default_protocol = ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md"
    monkeypatch.setattr(main_module, "DEFAULT_PROTOCOL", default_protocol)

    cli_incomplete = subprocess.run(
        [sys.executable, str(checker), "--json"], cwd=ROOT,
        capture_output=True, text=True, timeout=10,
    )
    assert cli_incomplete.returncode == 2
    api_incomplete = client.get("/api/v1/trial/readiness")
    assert api_incomplete.status_code == 200
    assert json.loads(cli_incomplete.stdout) == api_incomplete.json()

    completed_protocol = tmp_path / "completed-protocol.md"
    completed_protocol.write_text(
        "| Field | Required value |\n|---|---|\n"
        + "".join(f"| {field} | synthetic mechanics fixture {index} |\n" for index, field in enumerate(REQUIRED_FIELDS)),
        encoding="utf-8",
    )
    monkeypatch.setattr(main_module, "DEFAULT_PROTOCOL", completed_protocol)
    cli_complete = subprocess.run(
        [sys.executable, str(checker), str(completed_protocol), "--json"], cwd=ROOT,
        capture_output=True, text=True, timeout=10,
    )
    assert cli_complete.returncode == 0
    api_complete = client.get("/api/v1/trial/readiness")
    assert api_complete.status_code == 200
    assert json.loads(cli_complete.stdout) == api_complete.json()
    assert api_complete.json()["registration_fields_complete"] is True
    assert api_complete.json()["actions_by_owner"] == {}
    assert api_complete.json()["data_rights_verified"] is False
    assert api_complete.json()["held_out_execution_authorized"] is False


def test_damage_detected(tmp_path):
    repo = Repository.__new__(Repository)
    repo.root, repo.errors = tmp_path, []
    (tmp_path / "changed").write_bytes(b"modified")
    for name in ("changed", "missing"):
        repo.verify(name, "0"*64)
    assert repo.errors == ["changed", "missing"]


def test_atlas(client):
    url = "/api/v1/papers"
    first = client.get(url).json()["papers"][0]
    filters = dict(theme=first["theme_slug"], lens=first["lens"], limit=first["fundamental_limit"],
                   plane=first["product_plane"], q=first["title"].swapcase())
    result = client.get(url, params=filters).json()
    assert result == dict(total=1, filters_applied=filters, papers=[first])
    assert not client.get(url, params={"q":"no-such-citation"}).json()["papers"]


def test_boards(client):
    planes = client.get("/api/v1/vision/planes").json()
    assert [len(planes[k]) for k in ("planes","flywheels","horizons")] == [5,3,3]
    findings = client.get("/api/v1/findings/summary").json()
    assert len(findings["by_limit"]) == len(findings["contradictions"]) == 6


def test_studio(client):
    packets = client.get("/api/v1/mml").json()["packets"]
    kits = set()
    for p in packets:
        assert p["claims_allowed"] is False and p["review_status"] == "draft_awaiting_meaning_review"
        assert client.get("/api/v1/mml",params={"theme":p["slug"],"limit":p["fundamental_limit"]}).json()["packets"] == [p]
        detail = client.get("/api/v1/mml/"+p["slug"]).json()
        assert detail["revision_data"]["claims_allowed"] is False
        for name in [detail["deep_survey"], *detail["notebooklm"]]:
            assert client.get("/static-data/documents/"+name).is_success
        kits.update(detail["notebooklm"])
    assert len(kits)==36
    assert client.get("/api/v1/mml/missing").status_code==404


def test_simulation_contract(client):
    for lab in client.get("/api/v1/labs").json():
        url = f"/api/v1/labs/{lab}/simulate"
        assert client.post(url,json={"params":{}}).json()["series"]
        assert client.post(url,json={"params":{"unknown":1}}).status_code == 422
    assert client.post("/api/v1/labs/lab06/simulate",json={"params":{"kv_link_gbps":0}}).status_code == 422
    assert client.post("/api/v1/labs/missing/simulate",json={}).status_code==404


def test_cross_plane(client):
    url = "/api/v1/vision/flywheel-calc"
    base = client.post(url,json={}).json()
    assert base["lifecycle_cost_index"] == pytest.approx(1)
    for toggle,field in [("use_mla","kv_transfer_ms"),("use_disagg","p99_itl_ms"),
                         ("use_async","lifecycle_cost_index"),("use_harness","tokens_per_success")]:
        assert client.post(url,json={toggle:True}).json()[field] < base[field]
    assert client.post(url,json={"daily_requests":0}).status_code == 422


def test_flywheel_status_proxy_and_unavailable_state(client, monkeypatch):
    from app.backend import main

    class Handler(BaseHTTPRequestHandler):
        response_body = json.dumps({"status": "running", "cycle_status": "ok"}).encode()

        def do_GET(self):
            body = self.response_body
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setattr(
            main,
            "ORCHESTRATOR_STATUS_URL",
            f"http://127.0.0.1:{server.server_address[1]}/v1/flywheel/status",
        )
        response = client.get("/api/v1/flywheel/status")
        assert response.status_code == 200
        assert response.json() == {"status": "running", "cycle_status": "ok"}

        Handler.response_body = b'{"status":"running","status":"unavailable"}'
        response = client.get("/api/v1/flywheel/status")
        assert response.status_code == 503
        assert response.json()["status"] == "unavailable"

        monkeypatch.setattr(main, "ORCHESTRATOR_STATUS_URL", "http://127.0.0.1:1/status")
        response = client.get("/api/v1/flywheel/status")
        assert response.status_code == 503
        assert response.json()["status"] == "unavailable"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_durable_matched_decision_record_api(client, monkeypatch, tmp_path):
    from app.backend import main
    from app.backend.decision_records import DecisionRecordStore

    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "records.sqlite3")
    body = {
        "schema_version": 1,
        "evidence_status": "measured",
        "workload": "same 12 repair tasks, pinned repository snapshot",
        "acceptance_rule": "all tests plus human review",
        "deadline_rule": "accepted patch within 60 seconds",
        "reversal_condition": "switch back if held-out CI includes zero savings",
        "eligible_task_count": 6,
        "policies": {
            "incumbent": {"total_spend_usd": 24.0, "submitted": 6, "accepted": 4, "on_time": 4, "accepted_on_time": 3, "human_interventions": 1},
            "servingPlanner": {"total_spend_usd": 30.0, "submitted": 6, "accepted": 4, "on_time": 4, "accepted_on_time": 3, "human_interventions": 1},
            "aetherstack": {"total_spend_usd": 18.0, "submitted": 6, "accepted": 4, "on_time": 4, "accepted_on_time": 3, "human_interventions": 1},
        },
    }
    created = client.post("/api/v1/decision-records", json=body)
    assert created.status_code == 201, created.text
    record = created.json()
    assert record["comparison"]["lowest_observed_cost_policy"] == "aetherstack"
    assert record["comparison"]["cost_per_accepted_on_time_usd"]["aetherstack"] == 6.0
    assert record["comparison"]["lowest_cost_absolute_feasible_policy"] is None
    assert record["comparison"]["absolute_quality_feasibility"]["aetherstack"]["status"] == "not_registered"
    assert record["comparison"]["uncertainty"]["comparisons"] == "not_estimated_from_aggregate_totals"
    assert record["comparison"]["production_authorized"] is False
    fetched = client.get("/api/v1/decision-records/" + record["id"]).json()
    fetched_without_feedback = {key: value for key, value in fetched.items() if key != "operator_feedback"}
    created_without_feedback = {key: value for key, value in record.items() if key != "operator_feedback"}
    # Source integrity is intentionally recomputed on read so a review sees current drift.
    fetched_comparison = fetched_without_feedback.pop("comparison")
    created_without_feedback.pop("comparison")
    assert fetched_without_feedback == created_without_feedback
    assert fetched_comparison["source_integrity"]["source_bytes_verified"] is False
    assert fetched_comparison["uncertainty"]["verifier_audit"]["current_source_bytes_verified"] is False
    assert fetched["operator_feedback"] == []
    store = DecisionRecordStore(main.DECISION_DB_PATH, main.DECISION_SOURCE_ROOT)
    before_preflight = store.verify_audit_chain()["event_count"]
    outcome_payload = {
        "status": "implemented", "result": "confirmed", "summary": "Operator reported a café follow-up measurement.",
        "observed_eligible_task_count": 6,
        "observed_policy_metrics": {
            "incumbent": {"total_spend_usd": 24.0, "submitted": 6, "accepted": 4, "on_time": 4, "accepted_on_time": 3, "human_interventions": 1},
            "servingPlanner": {"total_spend_usd": 30.0, "submitted": 6, "accepted": 4, "on_time": 4, "accepted_on_time": 3, "human_interventions": 1},
            "aetherstack": {"total_spend_usd": 18.0, "submitted": 6, "accepted": 4, "on_time": 4, "accepted_on_time": 3, "human_interventions": 1},
        },
    }
    preflight = client.post(
        "/api/v1/decision-records/" + record["id"] + "/outcomes/preflight",
        json=outcome_payload,
    )
    assert preflight.status_code == 200, preflight.text
    assert preflight.json()["preflight_only"] is True
    assert preflight.json()["record_written"] is False
    assert preflight.json()["details"]["reported_metric_comparison"]["lowest_reported_cost_policy"] == "aetherstack"
    assert store.verify_audit_chain()["event_count"] == before_preflight
    assert store.preflight_operator_outcome(
        record["id"], tenant_id="other-tenant", details=outcome_payload,
    ) is None
    assert store.verify_audit_chain()["event_count"] == before_preflight
    decision = client.post("/api/v1/decision-records/" + record["id"] + "/operator-decision", json={
        "choice": "retain_incumbent", "rationale": "The registered evidence gate did not clear."
    })
    assert decision.status_code == 201, decision.text
    outcome = client.post("/api/v1/decision-records/" + record["id"] + "/outcomes", json=outcome_payload)
    assert outcome.status_code == 201, outcome.text
    assert outcome.json()["details"]["reported_metric_comparison"] == preflight.json()["details"]["reported_metric_comparison"]
    mismatched_outcome = client.post("/api/v1/decision-records/" + record["id"] + "/outcomes", json={
        "status": "implemented", "result": "confirmed", "summary": "Wrong cohort must be rejected.",
        "observed_eligible_task_count": 5,
        "observed_policy_metrics": outcome.json()["details"]["observed_policy_metrics"],
    })
    assert mismatched_outcome.status_code == 422, mismatched_outcome.text
    tied_outcome = client.post("/api/v1/decision-records/" + record["id"] + "/outcomes", json={
        "status": "implemented", "result": "inconclusive", "summary": "Equal point costs do not identify a unique policy.",
        "observed_eligible_task_count": 6,
        "observed_policy_metrics": {
            name: {"total_spend_usd": 12.0, "submitted": 6, "accepted": 4, "on_time": 4, "accepted_on_time": 3, "human_interventions": 1}
            for name in ("incumbent", "servingPlanner", "aetherstack")
        },
    })
    assert tied_outcome.status_code == 201, tied_outcome.text
    tie_comparison = tied_outcome.json()["details"]["reported_metric_comparison"]
    assert tie_comparison["status"] == "not_preregistered"
    assert tie_comparison["lowest_reported_cost_policy"] is None
    assert set(tie_comparison["lowest_reported_cost_policies"]) == {"incumbent", "servingPlanner", "aetherstack"}
    feedback = client.get("/api/v1/decision-records/" + record["id"]).json()["operator_feedback"]
    assert [event["action"] for event in feedback] == [
        "decision_record.operator_decision", "decision_record.outcome", "decision_record.outcome"
    ]
    report = client.get("/api/v1/decision-records/feedback-report")
    assert report.status_code == 200, report.text
    feedback_schema = json.loads((ROOT / "vision/schemas/decision-feedback-report-v1.schema.json").read_text())
    Draft202012Validator.check_schema(feedback_schema)
    Draft202012Validator(feedback_schema).validate(report.json())
    assert report.json()["schema"] == "aetherstack.decision-feedback-report/1"
    assert report.json()["operator_review_effects_are_causal"] is False
    assert report.json()["data_rights_verified"] is False
    assert report.json()["held_out_execution_authorized"] is False
    assert report.json()["operator_decision_count"] == 1
    assert report.json()["reported_outcome_count"] == 2
    assert report.json()["groups"][0]["reported_outcomes"] == {"confirmed": 1, "inconclusive": 1}
    assert report.json()["groups"][0]["reported_metric_comparisons"] == {"not_preregistered": 2}
    export_response = client.get("/api/v1/decision-records/feedback-report/export")
    assert export_response.status_code == 200, export_response.text
    assert export_response.headers["content-disposition"].endswith('aetherstack-decision-feedback-v1.json"')
    feedback_export = export_response.json()
    assert create_decision_feedback_export(
        "local", report.json(), audit_event=feedback_export["audit_event"],
    )["artifact_sha256"] == feedback_export["artifact_sha256"]
    assert feedback_export["audit_event"]["details"] == {
        "report_sha256": feedback_export["report_sha256"], "report_schema_version": 1,
    }
    assert store.verify_audit_chain()["valid"] is True
    with sqlite3.connect(main.DECISION_DB_PATH) as audit_db:
        audit_row = audit_db.execute(
            "SELECT tenant_id, action, event_hash, details_json FROM decision_record_audit WHERE audit_id = ?",
            (feedback_export["audit_event"]["audit_id"],),
        ).fetchone()
    assert audit_row[0] == "local"
    assert audit_row[1] == "decision_record.feedback_report.export"
    assert audit_row[2] == feedback_export["audit_event"]["event_hash"]
    assert json.loads(audit_row[3]) == feedback_export["audit_event"]["details"]
    assert verify_decision_feedback_export(
        feedback_export, expected_tenant_id="local", current_report=feedback_export,
    )["audit_event_digest_matches"] is True
    assert verify_decision_feedback_export(
        feedback_export, expected_tenant_id="local", current_report=feedback_export,
    )["freshness"] == "current"
    proof_response = client.get(
        f"/api/v1/decision-records/feedback-report/audit-proofs/{feedback_export['audit_event']['audit_id']}",
        params={"report_sha256": feedback_export["report_sha256"]},
    )
    assert proof_response.status_code == 200, proof_response.text
    audit_proof = proof_response.json()
    proof_verification = verify_decision_feedback_export(
        feedback_export, expected_tenant_id="local", audit_proof=audit_proof,
    )["audit_proof"]
    assert proof_verification["proof_consistent"] is True
    assert proof_verification["local_chain_verified_at_proof_creation"] is True
    assert proof_verification["independently_anchored"] is False
    assert proof_verification["anti_rollback_protection"] is False
    tampered_proof = {
        **audit_proof,
        "predecessor": {**audit_proof["predecessor"], "event_hash": "f" * 64},
    }
    tampered_proof["proof_sha256"] = canonical_decision_feedback_digest(
        {key: value for key, value in tampered_proof.items() if key != "proof_sha256"},
    )
    with pytest.raises(ValueError, match="predecessor"):
        verify_decision_feedback_export(
            feedback_export, expected_tenant_id="local", audit_proof=tampered_proof,
        )
    client.get("/api/v1/decision-records/feedback-report")
    later_proof = client.get(
        f"/api/v1/decision-records/feedback-report/audit-proofs/{feedback_export['audit_event']['audit_id']}",
        params={"report_sha256": feedback_export["report_sha256"]},
    )
    assert later_proof.status_code == 200, later_proof.text
    assert later_proof.json()["current_chain_head"]["audit_id"] > feedback_export["audit_event"]["audit_id"]
    assert verify_decision_feedback_export(
        feedback_export, expected_tenant_id="local", audit_proof=later_proof.json(),
    )["audit_proof"]["proof_consistent"] is True
    wrong_digest_proof = client.get(
        f"/api/v1/decision-records/feedback-report/audit-proofs/{feedback_export['audit_event']['audit_id']}",
        params={"report_sha256": "0" * 64},
    )
    assert wrong_digest_proof.status_code == 404
    stale_report = {**report.json(), "operator_decision_count": 99}
    stale_export = create_decision_feedback_export("local", stale_report)
    assert verify_decision_feedback_export(
        feedback_export, expected_tenant_id="local", current_report=stale_export,
    )["freshness"] == "stale"
    with pytest.raises(ValueError, match="tenant"):
        verify_decision_feedback_export(feedback_export, expected_tenant_id="another-tenant")
    tampered_export = {**feedback_export, "tenant_id": "another-tenant"}
    with pytest.raises(ValueError, match="tenant"):
        verify_decision_feedback_export(tampered_export, expected_tenant_id="local")
    with pytest.raises(ValueError, match="canonical JSON"):
        verify_decision_feedback_export(
            {**feedback_export, "report": stale_report}, expected_tenant_id="local",
        )
    tampered_audit = {**feedback_export,
                      "audit_event": {**feedback_export["audit_event"],
                                      "details": {"report_sha256": "f" * 64,
                                                  "report_schema_version": 1}}}
    tampered_audit["artifact_sha256"] = canonical_decision_feedback_digest(
        {key: tampered_audit[key] for key in (
            "schema", "schema_version", "tenant_id", "report_sha256",
            "report_canonical_json", "audit_event",
        )},
    )
    with pytest.raises(ValueError, match="not bound"):
        verify_decision_feedback_export(tampered_audit, expected_tenant_id="local")
    review_response = client.get("/api/v1/decision-records/" + record["id"] + "/review-packet")
    assert review_response.status_code == 200, review_response.text
    assert review_response.headers["content-disposition"].endswith(f"decision-review-{record['id']}.json\"")
    review_packet = review_response.json()
    review_packet_schema = json.loads((ROOT / "vision/schemas/decision-review-packet-v1.schema.json").read_text())
    Draft202012Validator.check_schema(review_packet_schema)
    Draft202012Validator(review_packet_schema).validate(review_packet)
    assert review_packet["record"]["verifier_sampling_plan_verification"]["status"] == "no_verifier_audits"
    assert review_packet["record"]["verifier_sampling_plan_verification"]["checks"] == []
    verified_packet = verify_decision_review_packet(review_packet)
    assert verified_packet["valid"] is True
    assert verified_packet["feedback_event_count"] == 3
    assert [event["action"] for event in review_packet["feedback_events"]] == [
        "decision_record.operator_decision", "decision_record.outcome", "decision_record.outcome",
    ]
    assert "source_integrity" in review_packet["record"]["comparison"]
    assert "uncertainty" in review_packet["record"]["comparison"]
    assert review_packet["record"]["evidence_origin"] == "unclassified"
    assert review_packet["evidence_origin_verified"] is False
    assert review_packet["evidence_origin_mappings_verified"] is False
    assert review_packet["interpretation_limits"] == {
        "record_independence_verified": False,
        "causal_interpretation": False,
        "policy_authorization_granted": False,
        "feedback_changes_saved_recommendation": False,
    }
    assert all(mapping["data_rights_verified"] is False
               for mapping in review_packet["evidence_origin_mappings"])
    assert "task_records" not in review_packet["record"]
    assert review_packet["authorization"] == {
        "production_access_granted": False, "data_rights_verified": False,
        "held_out_execution_authorized": False, "execution_eligible": False,
    }
    modified_packet = json.loads(json.dumps(review_packet))
    modified_packet["feedback_events"][0]["details"]["choice"] = "adopt_aetherstack"
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_decision_review_packet(modified_packet)
    misleading_packet = json.loads(json.dumps(review_packet))
    misleading_packet["interpretation_limits"]["policy_authorization_granted"] = True
    misleading_packet["packet_sha256"] = hashlib.sha256(json.dumps(
        {key: value for key, value in misleading_packet.items() if key != "packet_sha256"},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    with pytest.raises(ValueError, match="noncausal, nonauthorizing"):
        verify_decision_review_packet(misleading_packet)
    reviewed_decision = {
        "choice": "adopt_aetherstack", "rationale": "Changed the choice after reviewing the source-pinned packet.",
        "reviewed_packet_basis_sha256": review_packet["review_basis_sha256"],
        "review_basis_feedback_cursor": review_packet["review_basis_feedback_cursor"],
        "recommendation_effect": "no_registered_recommendation",
    }
    appended_review = client.post(
        "/api/v1/decision-records/" + record["id"] + "/operator-decision", json=reviewed_decision,
    )
    assert appended_review.status_code == 201, appended_review.text
    assert appended_review.json()["details"]["reviewed_packet_basis_sha256"] == review_packet["review_basis_sha256"]
    stale_review = client.post(
        "/api/v1/decision-records/" + record["id"] + "/operator-decision", json=reviewed_decision,
    )
    assert stale_review.status_code == 409
    updated_packet = client.get("/api/v1/decision-records/" + record["id"] + "/review-packet").json()
    assert verify_decision_review_packet(updated_packet)["valid"] is True
    assert updated_packet["feedback_events"][-1]["details"]["recommendation_effect"] == "no_registered_recommendation"
    saved_outcome = feedback[-2]["details"]["reported_metric_comparison"]
    assert saved_outcome["cost_per_accepted_on_time_usd"]["aetherstack"] == 6.0
    assert saved_outcome["lowest_reported_cost_policy"] == "aetherstack"
    listing = client.get("/api/v1/decision-records").json()["records"]
    assert len(listing) == 1
    assert listing[0]["id"] == record["id"]
    assert listing[0]["task_record_count"] == 0
    assert "task_records" not in listing[0]
    invalid = {**body, "policies": {**body["policies"], "incumbent": {**body["policies"]["incumbent"], "accepted_on_time": 8}}}
    assert client.post("/api/v1/decision-records", json=invalid).status_code == 422
    assert client.post("/api/v1/decision-records", json={**body, "eligible_task_count": 2}).status_code == 422
    assert client.get("/api/v1/decision-records/not-a-record").status_code == 404
    no_attempts = {
        name: {"total_spend_usd": 0.0, "submitted": 0, "accepted": 0, "on_time": 0, "accepted_on_time": 0, "human_interventions": 0}
        for name in ("incumbent", "servingPlanner", "aetherstack")
    }
    empty_record = client.post(
        "/api/v1/decision-records",
        json={**body, "eligible_task_count": 6, "policies": no_attempts},
    )
    assert empty_record.status_code == 201, empty_record.text
    assert empty_record.json()["comparison"]["cost_per_accepted_on_time_usd"] == {
        "incumbent": None, "servingPlanner": None, "aetherstack": None,
    }


def test_source_linked_paired_block_bootstrap_is_reproducible(client, monkeypatch, tmp_path):
    from app.backend import main

    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "paired.sqlite3")
    source_root = tmp_path / "source-root"
    fixture_reference = "app/backend/tests/fixtures/decision-record-evidence.txt"
    fixture_source = source_root / fixture_reference
    fixture_source.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / fixture_reference, fixture_source)
    monkeypatch.setattr(main, "DECISION_SOURCE_ROOT", source_root)
    fixture_hash = hashlib.sha256(fixture_source.read_bytes()).hexdigest()
    execution_context_sha256 = "c" * 64
    blocks = []
    for index in range(8):
        blocks.append({
            "block_id": f"time-block-{index}",
            "eligible_tasks": 2,
            "policies": {
                "incumbent": {"total_spend_usd": 20.0, "submitted": 2, "accepted": 2, "on_time": 2, "accepted_on_time": 2, "human_interventions": 0},
                "servingPlanner": {"total_spend_usd": 18.0 + index % 2, "submitted": 2, "accepted": 2, "on_time": 2, "accepted_on_time": 2, "human_interventions": 0},
                "aetherstack": {"total_spend_usd": 10.0 + 4 * (index % 2), "submitted": 2, "accepted": 2, "on_time": 2, "accepted_on_time": 2, "human_interventions": 0},
            },
        })
    block_reference = "data/evidence/matched-block-metrics.json"
    block_payloads = []
    for index, block in enumerate(blocks):
        block["source_reference"] = block_reference
        block["source_json_pointer"] = f"/blocks/{index}"
        block_payloads.append({key: block[key] for key in ("block_id", "eligible_tasks", "policies")})
    block_source = source_root / block_reference
    block_source.parent.mkdir(parents=True, exist_ok=True)
    block_source.write_text(json.dumps({"blocks": block_payloads}), encoding="utf-8")
    block_digest = hashlib.sha256(block_source.read_bytes()).hexdigest()
    for block in blocks:
        block["source_sha256"] = block_digest
    task_records = []
    for block_index in range(8):
        for task_index in range(2):
            policy_rows = {}
            for policy_name in ("incumbent", "servingPlanner", "aetherstack"):
                block_outcome = blocks[block_index]["policies"][policy_name]
                policy_rows[policy_name] = {
                    "submitted": True,
                    "accepted": True,
                    "on_time": True,
                    "review_required": True,
                    "human_interventions": 0,
                    "attempts": [{
                        "attempt_number": 1,
                        "spend_usd": block_outcome["total_spend_usd"] / 2,
                        "cost_breakdown": {
                            "model_inference_usd": block_outcome["total_spend_usd"] / 2,
                            "tool_execution_usd": 0.0, "evaluation_usd": 0.0,
                            "human_review_usd": 0.0, "infrastructure_usd": 0.0, "other_usd": 0.0,
                        },
                        "cost_source_reference": fixture_reference,
                        "cost_source_sha256": fixture_hash,
                        "automated_checks": "passed",
                        "human_review": "accepted",
                        "patch_reference": fixture_reference,
                        "patch_sha256": fixture_hash,
                        "review_reference": fixture_reference,
                        "review_sha256": fixture_hash,
                    }],
                }
            task_records.append({
                "task_id": f"task-{block_index}-{task_index}",
                "block_id": f"time-block-{block_index}",
                "task_reference": fixture_reference,
                "task_sha256": fixture_hash,
                "execution_context_sha256": execution_context_sha256,
                "policies": policy_rows,
            })
    cost_manifest = {"schema_version": 3, "entries": []}
    cost_claims = []
    for task in task_records:
        for policy_name, policy in task["policies"].items():
            for attempt in policy["attempts"]:
                cost_manifest["entries"].append({
                    "task_id": task["task_id"], "policy": policy_name,
                    "attempt_number": attempt["attempt_number"],
                    "spend_usd": attempt["spend_usd"], "cost_breakdown": attempt["cost_breakdown"],
                    "component_evidence": [
                        {"component": component, "amount_usd": amount,
                         "source_reference": "data/evidence/cost-component-claims.json", "source_sha256": "0" * 64,
                         "source_json_pointer": f"/claims/{len(cost_claims) + offset}",
                         "allocation_basis": "synthetic test fixture allocation"}
                        for offset, (component, amount) in enumerate(attempt["cost_breakdown"].items())
                    ],
                })
                cost_claims.extend(attempt["cost_breakdown"].values())
    cost_claim_path = source_root / "data/evidence/cost-component-claims.json"
    cost_claim_path.parent.mkdir(parents=True, exist_ok=True)
    cost_claim_path.write_text(json.dumps({"claims": cost_claims}), encoding="utf-8")
    cost_claim_hash = hashlib.sha256(cost_claim_path.read_bytes()).hexdigest()
    for entry in cost_manifest["entries"]:
        for source in entry["component_evidence"]:
            source["source_sha256"] = cost_claim_hash
    cost_file = source_root / "data/evidence/attempt-cost-manifest.json"
    cost_file.parent.mkdir(parents=True, exist_ok=True)
    cost_file.write_text(json.dumps(cost_manifest), encoding="utf-8")
    cost_hash = hashlib.sha256(cost_file.read_bytes()).hexdigest()
    policy_configurations = {}
    for arm in ("incumbent", "servingPlanner", "aetherstack"):
        config_file = source_root / "data/evidence/arm-configs" / f"{arm}.json"
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text(json.dumps({"arm": arm, "version": "fixture-1"}), encoding="utf-8")
        policy_configurations[arm] = {
            "source_reference": f"data/evidence/arm-configs/{arm}.json",
            "source_sha256": hashlib.sha256(config_file.read_bytes()).hexdigest(),
        }
    for task in task_records:
        for policy in task["policies"].values():
            for attempt in policy["attempts"]:
                attempt["cost_source_reference"] = "data/evidence/attempt-cost-manifest.json"
                attempt["cost_source_sha256"] = cost_hash
    input_manifest_path = source_root / "data/evidence/trial-inputs.json"
    observation_path = source_root / "data/evidence/run-observations.json"
    input_manifest_path.write_text('{"synthetic":true}\n', encoding="utf-8")
    observation_path.write_text('{"schema":"aetherstack.execution-observations/2","synthetic":true}\n', encoding="utf-8")
    body = {
        "schema_version": 1, "evidence_status": "measured",
        "workload": "eight paired held-out time blocks",
        "acceptance_rule": "all task checks pass and human review accepts",
        "deadline_rule": "60 seconds per task",
        "reversal_condition": "reverse if paired interval includes zero savings",
        "minimum_reduction_pct": 15.0, "bootstrap_seed": 290,
        "planned_matched_block_count": 8,
        "eligible_task_count": 16,
        "minimum_acceptance_rate_pct": 50.0,
        "minimum_deadline_rate_pct": 50.0,
        "acceptance_noninferiority_margin_pct": 0.0,
        "deadline_noninferiority_margin_pct": 0.0,
        "policies": {
            "incumbent": {"total_spend_usd": 160.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "servingPlanner": {"total_spend_usd": 148.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "aetherstack": {"total_spend_usd": 96.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
        },
        "matched_blocks": blocks,
        "task_records": task_records,
        "policy_configurations": policy_configurations,
        "trial_input_manifest_reference": "data/evidence/trial-inputs.json",
        "trial_input_manifest_sha256": hashlib.sha256(input_manifest_path.read_bytes()).hexdigest(),
        "execution_context_sha256": execution_context_sha256,
        "execution_observation_reference": "data/evidence/run-observations.json",
        "execution_observation_sha256": hashlib.sha256(observation_path.read_bytes()).hexdigest(),
    }
    preregistration = client.post("/api/v1/decision-preregistrations", json={
        "schema_version": 3,
        "workload": body["workload"],
        "acceptance_rule": body["acceptance_rule"],
        "deadline_rule": body["deadline_rule"],
        "reversal_condition": body["reversal_condition"],
        "eligible_task_count": body["eligible_task_count"],
        "minimum_reduction_pct": body["minimum_reduction_pct"],
        "minimum_acceptance_rate_pct": body["minimum_acceptance_rate_pct"],
        "minimum_deadline_rate_pct": body["minimum_deadline_rate_pct"],
        "acceptance_noninferiority_margin_pct": body["acceptance_noninferiority_margin_pct"],
        "deadline_noninferiority_margin_pct": body["deadline_noninferiority_margin_pct"],
        "bootstrap_seed": body["bootstrap_seed"],
        "planned_matched_block_count": 8,
        "policy_configurations": policy_configurations,
        "predicted_policy": "aetherstack",
        "prediction_rationale": "Predict lower attributable cost while meeting the fixed rate floors.",
        "initial_operator_choice": "retain_incumbent",
    })
    assert preregistration.status_code == 201, preregistration.text
    body["preregistration_id"] = preregistration.json()["id"]
    first = client.post("/api/v1/decision-records", json=body)
    assert first.status_code == 201, first.text
    result = first.json()["comparison"]["uncertainty"]
    assert result["block_count"] == 8
    assert result["resamples"] == 10_000
    assert result["seed"] == 290
    aetherstack = result["comparisons"]["aetherstack"]
    assert aetherstack["relative_cost_change_pct_vs_incumbent"] == pytest.approx(-40.0)
    assert aetherstack["paired_block_bootstrap_95_pct"] is not None
    assert aetherstack["paired_block_bootstrap_95_pct"][1] < 0
    assert aetherstack["registered_reduction_gate_clear"] is True
    assert result["comparisons"]["aetherstack_vs_servingPlanner"]["relative_cost_change_pct"] == pytest.approx(-35.1351351351)
    assert result["comparisons"]["aetherstack_vs_servingPlanner"]["registered_reduction_gate_clear"] is True
    pairwise_aether_planner = result["pairwise_cost_comparisons"]["servingPlanner_vs_aetherstack"]
    assert pairwise_aether_planner["paired_block_bootstrap_95_pct"] is not None
    assert pairwise_aether_planner["paired_block_bootstrap_95_pct"][0] > 0
    created_record = first.json()
    assert created_record["comparison"]["absolute_quality_feasibility"]["aetherstack"]["status"] == "feasible"
    assert created_record["comparison"]["lowest_cost_absolute_feasible_policy"] == "aetherstack"
    assert created_record["comparison"]["uncertainty"]["quality_rate_comparisons_vs_incumbent"]["aetherstack"]["acceptance_noninferiority_gate_clear"] is True
    assert created_record["comparison"]["registered_decision_gates"]["aetherstack"]["clear"] is True
    assert created_record["prediction_assessment"]["status"] == "inconclusive"
    assert created_record["prediction_assessment"]["diagnostic_status"] == "aligned"
    assert created_record["prediction_assessment"]["prediction_check_eligible"] is False
    assert created_record["prediction_assessment"]["execution_evidence_required"] is True
    assert created_record["prediction_assessment"]["execution_evidence_verification"]["verified"] is False
    assert created_record["prediction_assessment"]["complete_attributable_cost_ledger"] is True
    assert created_record["comparison"]["registered_decision_gates"]["aetherstack"]["cost_ledger_clear"] is True
    assert created_record["prediction_assessment"]["predicted_policy"] == "aetherstack"
    assert created_record["trial_input_manifest_sha256"] == body["trial_input_manifest_sha256"]
    assert created_record["execution_observation_sha256"] == body["execution_observation_sha256"]
    replay_packet = client.get(
        "/api/v1/decision-records/" + created_record["id"] + "/review-packet"
    ).json()
    assert replay_packet["record"]["trial_input_manifest_sha256"] == body["trial_input_manifest_sha256"]
    assert replay_packet["record"]["execution_context_sha256"] == execution_context_sha256
    assert replay_packet["record"]["execution_observation_sha256"] == body["execution_observation_sha256"]
    assert verify_decision_review_packet(replay_packet)["valid"] is True
    incomplete_packet = json.loads(json.dumps(replay_packet))
    incomplete_packet["record"].pop("execution_observation_sha256")
    basis = {
        "record": incomplete_packet["record"],
        "feedback_events": incomplete_packet["feedback_events"],
        "evidence_origin_mappings": incomplete_packet["evidence_origin_mappings"],
        "review_basis_feedback_cursor": incomplete_packet["review_basis_feedback_cursor"],
    }
    incomplete_packet["review_basis_sha256"] = hashlib.sha256(json.dumps(
        basis, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    incomplete_packet.pop("packet_sha256")
    incomplete_packet["packet_sha256"] = hashlib.sha256(json.dumps(
        incomplete_packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    with pytest.raises(ValueError, match="execution-observation binding is incomplete"):
        verify_decision_review_packet(incomplete_packet)
    replay_path = tmp_path / "decision-review.json"
    replay_path.write_text(json.dumps(replay_packet), encoding="utf-8")
    replay_command = [sys.executable, str(ROOT / "scripts/replay_decision_review_uncertainty.py"), str(replay_path)]
    replay = subprocess.run(replay_command, cwd=ROOT, capture_output=True, text=True, check=False)
    assert replay.returncode == 0, replay.stdout + replay.stderr
    replay_report = json.loads(replay.stdout)
    implementation = replay_report["calculation_implementation"]
    assert implementation["version"] == "aetherstack.decision-evaluation-calculation/3"
    assert implementation["bootstrap_method"] == "paired_block_bootstrap_percentile_95"
    assert len(implementation["source_sha256"]["decision_records.py"]) == 64
    assert len(implementation["source_sha256"]["replay_decision_review_uncertainty.py"]) == 64
    assert implementation["python_version"]
    assert implementation["pydantic_version"]
    assert replay_report["replay_matches_recorded_uncertainty"] is True
    assert replay_report["replay_matches_recorded_point_projections"] is True
    assert replay_report["replay_matches_recorded_feasibility"] is True
    assert replay_report["replay_matches_recorded_gate_components"] is True
    assert replay_report["cost_reduction_threshold_components"]["aetherstack"][
        "point_and_interval_threshold_clear"
    ] is True
    assert replay_report["quality_noninferiority_threshold_components"]["aetherstack"][
        "acceptance_noninferiority_threshold_clear"
    ] is True
    assert replay_report["eligible_task_denominator_source"] == "registered_eligible_task_count"
    assert replay_report["source_bytes_rehashed"] is False
    assert replay_report["operator_decision_gates_replayed"] is False
    assert replay_report["full_recommendation_replayed"] is False

    manifest_path = tmp_path / "decision-repeatability.json"
    published = subprocess.run(
        replay_command + ["--write-repeatability-manifest", str(manifest_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert published.returncode == 0, published.stderr + published.stdout
    publish_report = json.loads(published.stdout)
    assert publish_report["repeatability_manifest_publication"]["created"] is True
    assert manifest_path.stat().st_mode & 0o777 == 0o600
    manifest_text = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(manifest_text)
    assert manifest["replay_inputs"]["bootstrap_rng_seed"] == manifest["replay_inputs"]["bootstrap_seed"]
    assert fixture_reference not in manifest_text
    assert "time-block-0" not in manifest_text
    assert '"source_reference"' not in manifest_text
    assert "task_records" not in manifest_text
    assert manifest["task_rows_included"] is False
    assert manifest["source_references_included"] is False
    assert all("block_id" not in block for block in manifest["replay_inputs"]["matched_blocks"])

    manifest_replay = subprocess.run(
        [sys.executable, str(ROOT / "scripts/replay_decision_review_uncertainty.py"), str(manifest_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert manifest_replay.returncode == 0, manifest_replay.stderr
    manifest_report = json.loads(manifest_replay.stdout)
    assert manifest_report["repeatability_match"] is True
    assert manifest_report["calculation_implementation_matches_manifest"] is True
    assert manifest_report["replayed_projection_sha256"] == manifest["expected_projection_sha256"]
    assert set(manifest["expected_projection_values"]) == {"uncertainty", "point", "feasibility", "gate_components"}

    tampered_manifest = json.loads(manifest_text)
    tampered_manifest["replay_inputs"]["bootstrap_rng_seed"] += 1
    tampered_path = tmp_path / "tampered-repeatability.json"
    tampered_path.write_text(json.dumps(tampered_manifest), encoding="utf-8")
    rejected_manifest = subprocess.run(
        [sys.executable, str(ROOT / "scripts/replay_decision_review_uncertainty.py"), str(tampered_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rejected_manifest.returncode == 2
    assert "SHA-256 mismatch" in json.loads(rejected_manifest.stdout)["error"]

    older_version_manifest = json.loads(manifest_text)
    older_version_manifest["calculation_implementation"]["version"] = "aetherstack.decision-evaluation-calculation/1"
    older_version_manifest["calculation_implementation"]["source_sha256"]["decision_records.py"] = "0" * 64
    older_version_manifest.pop("manifest_sha256")
    older_version_manifest["manifest_sha256"] = hashlib.sha256(json.dumps(
        older_version_manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    older_path = tmp_path / "older-implementation-repeatability.json"
    older_path.write_text(json.dumps(older_version_manifest), encoding="utf-8")
    older_replay = subprocess.run(
        [sys.executable, str(ROOT / "scripts/replay_decision_review_uncertainty.py"), str(older_path)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert older_replay.returncode == 1
    older_report = json.loads(older_replay.stdout)
    assert older_report["replay_matches_manifest_expected"] is True
    assert older_report["calculation_implementation_matches_manifest"] is False
    assert older_report["repeatability_match"] is False

    compare_command = [
        sys.executable, str(ROOT / "scripts/compare_decision_review_repeatability.py"),
        str(manifest_path), str(older_path), "--compatibility-disposition", "comparable",
        "--reviewer-id", "synthetic-reviewer-fixture", "--rationale", "Synthetic fixture for CLI mechanics only.",
    ]
    comparison_path = tmp_path / "repeatability-comparison.json"
    compared = subprocess.run(compare_command + ["--output", str(comparison_path)], cwd=ROOT, capture_output=True, text=True, check=False)
    assert compared.returncode == 0, compared.stderr
    comparison_report = json.loads(compared.stdout)
    assert comparison_report["same_implementation"] is False
    assert comparison_report["comparison_interpretable"] is False
    assert comparison_report["second_person_approval_required"] is True
    assert comparison_report["reviewer_disposition"]["cross_version_compatibility_asserted_by_reviewer"] is True
    assert comparison_report["reviewer_disposition"]["authenticated"] is False
    assert comparison_report["projection_comparison"]["uncertainty"]["hashes_equal"] is True
    assert comparison_report["authorization_changed"] is False
    assert comparison_path.stat().st_mode & 0o777 == 0o600
    assert json.loads(comparison_path.read_text())["comparison_sha256"] == comparison_report["comparison_sha256"]

    not_comparable = subprocess.run(
        compare_command[:compare_command.index("comparable")] + ["not_comparable"] + compare_command[compare_command.index("comparable") + 1:],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert not_comparable.returncode == 0
    assert json.loads(not_comparable.stdout)["comparison_interpretable"] is False
    assert json.loads(not_comparable.stdout)["second_person_approval_required"] is False

    altered_replay_packet = json.loads(json.dumps(replay_packet))
    altered_replay_packet["record"]["comparison"]["uncertainty"]["comparisons"]["aetherstack"][
        "relative_cost_change_pct_vs_incumbent"
    ] = -39.0
    def redigest_review_packet(candidate):
        replay_basis = {
            "record": candidate["record"],
            "feedback_events": candidate["feedback_events"],
            "evidence_origin_mappings": candidate["evidence_origin_mappings"],
            "review_basis_feedback_cursor": candidate["review_basis_feedback_cursor"],
        }
        candidate["review_basis_sha256"] = hashlib.sha256(json.dumps(
            replay_basis, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        candidate["packet_sha256"] = hashlib.sha256(json.dumps(
            {key: value for key, value in candidate.items() if key != "packet_sha256"},
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()

    redigest_review_packet(altered_replay_packet)
    replay_path.write_text(json.dumps(altered_replay_packet), encoding="utf-8")
    mismatch = subprocess.run(replay_command, cwd=ROOT, capture_output=True, text=True, check=False)
    assert mismatch.returncode == 1
    assert json.loads(mismatch.stdout)["replay_matches_recorded_uncertainty"] is False
    assert json.loads(mismatch.stdout)["replay_matches_recorded_point_projections"] is True

    altered_point_packet = json.loads(json.dumps(replay_packet))
    altered_point_packet["record"]["comparison"]["cost_per_accepted_on_time_usd"]["aetherstack"] = 99.0
    redigest_review_packet(altered_point_packet)
    replay_path.write_text(json.dumps(altered_point_packet), encoding="utf-8")
    point_mismatch = subprocess.run(replay_command, cwd=ROOT, capture_output=True, text=True, check=False)
    assert point_mismatch.returncode == 1
    point_report = json.loads(point_mismatch.stdout)
    assert point_report["replay_matches_recorded_uncertainty"] is True
    assert point_report["replay_matches_recorded_point_projections"] is False

    altered_feasibility_packet = json.loads(json.dumps(replay_packet))
    altered_feasibility_packet["record"]["comparison"]["absolute_quality_feasibility"][
        "aetherstack"
    ]["status"] = "infeasible"
    redigest_review_packet(altered_feasibility_packet)
    replay_path.write_text(json.dumps(altered_feasibility_packet), encoding="utf-8")
    feasibility_mismatch = subprocess.run(replay_command, cwd=ROOT, capture_output=True, text=True, check=False)
    assert feasibility_mismatch.returncode == 1
    feasibility_report = json.loads(feasibility_mismatch.stdout)
    assert feasibility_report["replay_matches_recorded_uncertainty"] is True
    assert feasibility_report["replay_matches_recorded_point_projections"] is True
    assert feasibility_report["replay_matches_recorded_feasibility"] is False

    choice = client.post("/api/v1/decision-records/" + created_record["id"] + "/operator-decision", json={
        "choice": "adopt_aetherstack", "rationale": "The preregistered recommendation was adopted."
    })
    assert choice.status_code == 201, choice.text
    outcome = client.post("/api/v1/decision-records/" + created_record["id"] + "/outcomes", json={
        "status": "implemented", "result": "reversed", "summary": "Synthetic reported follow-up: serving planner had lower point cost.",
        "observed_eligible_task_count": 16,
        "observed_policy_metrics": {
            "incumbent": {"total_spend_usd": 160.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "servingPlanner": {"total_spend_usd": 80.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "aetherstack": {"total_spend_usd": 96.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
        }
    })
    assert outcome.status_code == 201, outcome.text
    saved_outcome = client.get("/api/v1/decision-records/" + created_record["id"]).json()["operator_feedback"][-1]
    reported = saved_outcome["details"]["reported_metric_comparison"]
    assert reported["lowest_reported_cost_policy"] == "servingPlanner"
    assert reported["status"] == "point_reversed"
    assert reported["cost_per_accepted_on_time_usd"]["servingPlanner"] == 5.0
    tied_followup = client.post("/api/v1/decision-records/" + created_record["id"] + "/outcomes", json={
        "status": "implemented", "result": "inconclusive", "summary": "Equal reported costs do not distinguish the policies.",
        "observed_eligible_task_count": 16,
        "observed_policy_metrics": {
            name: {"total_spend_usd": 80.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0}
            for name in ("incumbent", "servingPlanner", "aetherstack")
        },
    })
    assert tied_followup.status_code == 201, tied_followup.text
    tied_comparison = tied_followup.json()["details"]["reported_metric_comparison"]
    assert tied_comparison["status"] == "point_tie_inconclusive"
    assert tied_comparison["lowest_reported_cost_policy"] is None
    assert len(tied_comparison["lowest_reported_cost_policies"]) == 3
    quality_failed = client.post("/api/v1/decision-records/" + created_record["id"] + "/outcomes", json={
        "status": "implemented", "result": "reversed", "summary": "Cheapest reported arm missed the acceptance floor.",
        "observed_eligible_task_count": 16,
        "observed_policy_metrics": {
            "incumbent": {"total_spend_usd": 160.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "servingPlanner": {"total_spend_usd": 80.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "aetherstack": {"total_spend_usd": 20.0, "submitted": 16, "accepted": 7, "on_time": 16, "accepted_on_time": 7, "human_interventions": 0},
        },
    })
    assert quality_failed.status_code == 201, quality_failed.text
    quality_comparison = quality_failed.json()["details"]["reported_metric_comparison"]
    assert quality_comparison["lowest_reported_cost_policy"] == "servingPlanner"
    assert quality_comparison["point_gates"]["aetherstack"]["absolute_quality_floors_clear"] is False
    assert quality_comparison["status"] == "point_reversed"
    feedback_report = client.get("/api/v1/decision-records/feedback-report").json()
    measured_feedback = next(group for group in feedback_report["groups"]
                             if group["workload"] == body["workload"] and group["evidence_status"] == "measured")
    assert measured_feedback["prediction_assessments"]["inconclusive"] == 1
    assert measured_feedback["prediction_check_eligible_record_count"] == 0
    assert measured_feedback["execution_evidence_required_record_count"] == 1
    assert measured_feedback["execution_evidence_verified_record_count"] == 0
    assert measured_feedback["execution_evidence_statuses"] == {"invalid_or_unavailable": 1}
    assert measured_feedback["operator_choice_vs_prediction"]["prediction_ineligible"] == 1
    assert measured_feedback["operator_choice_vs_initial_plan"]["changed_elsewhere"] == 1
    assert measured_feedback["outcomes_by_prediction_assessment"]["inconclusive"] == {"reversed": 2, "inconclusive": 1}
    assert measured_feedback["reported_metric_comparisons"] == {"point_reversed": 2, "point_tie_inconclusive": 1}
    calibration_response = client.get("/api/v1/decision-records/calibration-artifact")
    assert calibration_response.status_code == 200, calibration_response.text
    assert calibration_response.headers["content-disposition"].endswith('aetherstack-cohort-calibration-v1.json"')
    calibration_artifact = calibration_response.json()
    assert verify_calibration_artifact(calibration_artifact)["valid"] is True
    assert calibration_artifact["authorization"]["data_rights_verified"] is False
    assert all(group["eligible_binary_outcome_count"] == 0 for group in calibration_artifact["groups"])
    defer_prereg = client.post("/api/v1/decision-preregistrations", json={
        "schema_version": 2, "workload": body["workload"],
        "acceptance_rule": body["acceptance_rule"], "deadline_rule": body["deadline_rule"],
        "reversal_condition": body["reversal_condition"],
        "eligible_task_count": body["eligible_task_count"],
        "minimum_reduction_pct": body["minimum_reduction_pct"],
        "minimum_acceptance_rate_pct": body["minimum_acceptance_rate_pct"],
        "minimum_deadline_rate_pct": body["minimum_deadline_rate_pct"],
        "acceptance_noninferiority_margin_pct": body["acceptance_noninferiority_margin_pct"],
        "deadline_noninferiority_margin_pct": body["deadline_noninferiority_margin_pct"],
        "bootstrap_seed": body["bootstrap_seed"],
        "planned_matched_block_count": 8,
        "predicted_policy": "defer", "prediction_rationale": "Uncertainty may cross the decision gates.",
        "initial_operator_choice": "defer",
    })
    assert defer_prereg.status_code == 201, defer_prereg.text
    body["preregistration_id"] = defer_prereg.json()["id"]
    defer_record = client.post("/api/v1/decision-records", json=body)
    assert defer_record.status_code == 201, defer_record.text
    defer_outcome = client.post("/api/v1/decision-records/" + defer_record.json()["id"] + "/outcomes", json={
        "status": "implemented", "result": "inconclusive", "summary": "Synthetic point metrics cannot resolve a defer gate.",
        "observed_eligible_task_count": 16,
        "observed_policy_metrics": {
            "incumbent": {"total_spend_usd": 160.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "servingPlanner": {"total_spend_usd": 80.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
            "aetherstack": {"total_spend_usd": 96.0, "submitted": 16, "accepted": 16, "on_time": 16, "accepted_on_time": 16, "human_interventions": 0},
        },
    })
    assert defer_outcome.status_code == 201, defer_outcome.text
    defer_comparison = client.get("/api/v1/decision-records/" + defer_record.json()["id"]).json()["operator_feedback"][-1]["details"]["reported_metric_comparison"]
    assert defer_comparison["status"] == "not_comparable_defer_requires_gate_review"
    # The remaining cases intentionally alter preregistered gates or test aggregate-only records.
    body["preregistration_id"] = None
    aggregate_only = client.post(
        "/api/v1/decision-records",
        json={
            **body,
            "matched_blocks": [{**block, "eligible_tasks": 2} for block in blocks],
            "task_records": [],
        },
    ).json()
    aggregate_gate = aggregate_only["comparison"]["registered_decision_gates"]["aetherstack"]
    assert aggregate_only["comparison"]["absolute_quality_feasibility"]["aetherstack"]["status"] == "feasible"
    assert aggregate_gate["task_ledger_clear"] is False
    assert aggregate_gate["clear"] is False
    assert "complete per-task patch and review ledger is required" in aggregate_gate["blockers"]
    poor_quality_outcomes = {
        name: {
            "total_spend_usd": 10.0,
            "submitted": 2,
            "accepted": 1,
            "on_time": 2,
            "accepted_on_time": 1,
            "human_interventions": 0,
        }
        for name in ("incumbent", "servingPlanner", "aetherstack")
    }
    poor_quality_block = {
        "block_id": "poor-quality",
        "eligible_tasks": 3,
        "source_reference": fixture_reference,
        "source_sha256": fixture_hash,
        "policies": poor_quality_outcomes,
    }
    too_high_floor = client.post(
        "/api/v1/decision-records",
        json={
            **body,
            "eligible_task_count": 3,
            "minimum_acceptance_rate_pct": 40.0,
            "policies": poor_quality_outcomes,
            "matched_blocks": [poor_quality_block],
            "task_records": [],
        },
    ).json()
    assert too_high_floor["comparison"]["absolute_quality_feasibility"]["aetherstack"]["status"] == "inconclusive"
    assert too_high_floor["comparison"]["uncertainty"]["interval_status"] == "not_estimated_requires_multiple_independent_blocks"
    assert too_high_floor["comparison"]["absolute_quality_feasibility"]["aetherstack"]["acceptance_rate_pct"] == pytest.approx(100 / 3)
    assert too_high_floor["comparison"]["registered_decision_gates"]["aetherstack"]["clear"] is False
    quality_tradeoff = {
        "incumbent": {"total_spend_usd": 20.0, "submitted": 2, "accepted": 2, "on_time": 2, "accepted_on_time": 2, "human_interventions": 0},
        "servingPlanner": {"total_spend_usd": 18.0, "submitted": 2, "accepted": 2, "on_time": 2, "accepted_on_time": 2, "human_interventions": 0},
        "aetherstack": {"total_spend_usd": 5.0, "submitted": 2, "accepted": 1, "on_time": 2, "accepted_on_time": 1, "human_interventions": 0},
    }
    tradeoff = client.post(
        "/api/v1/decision-records",
        json={
            **body,
            "minimum_reduction_pct": 0.0,
            "minimum_acceptance_rate_pct": 0.0,
            "minimum_deadline_rate_pct": 0.0,
            "acceptance_noninferiority_margin_pct": 0.0,
            "deadline_noninferiority_margin_pct": 0.0,
            "eligible_task_count": 2,
            "policies": quality_tradeoff,
            "matched_blocks": [{
                "block_id": "quality-tradeoff",
                "eligible_tasks": 2,
                "source_reference": fixture_reference,
                "source_sha256": fixture_hash,
                "policies": quality_tradeoff,
            }],
            "task_records": [],
        },
    ).json()
    assert tradeoff["comparison"]["lowest_cost_absolute_feasible_policy"] is None
    assert tradeoff["comparison"]["registered_decision_gates"]["aetherstack"]["clear"] is False
    assert tradeoff["comparison"]["uncertainty"]["interval_status"] == "not_estimated_requires_multiple_independent_blocks"
    assert tradeoff["comparison"]["uncertainty"]["quality_rate_comparisons_vs_incumbent"]["aetherstack"]["acceptance_noninferiority_gate_clear"] is None
    modeled = client.post("/api/v1/decision-records", json={**body, "evidence_status": "modeled"}).json()
    modeled_gate = modeled["comparison"]["uncertainty"]["comparisons"]["aetherstack"]
    assert modeled_gate["point_and_interval_gate_clear_from_submitted_values"] is True
    assert modeled_gate["registered_reduction_gate_clear"] is False
    assert modeled_gate["gate_blocked_by_evidence_status"] is True
    task_audit = first.json()["comparison"]["task_audit"]
    assert task_audit["task_count"] == 16
    assert task_audit["status"] == "source_references_and_hashes_supplied"
    assert first.json()["comparison"]["source_integrity"]["status"] == "verified"
    assert first.json()["comparison"]["source_integrity"]["source_bytes_verified"] is True
    assert first.json()["comparison"]["source_integrity"]["verified_count"] == 8
    assert task_audit["by_policy"]["aetherstack"]["attempts"] == 16
    assert task_audit["by_policy"]["aetherstack"]["retries"] == 0
    again = client.post("/api/v1/decision-records", json=body).json()
    assert again["comparison"]["uncertainty"] == result
    broken = {**body, "matched_blocks": [{**blocks[0], "source_sha256": "bad"}, *blocks[1:]]}
    assert client.post("/api/v1/decision-records", json=broken).status_code == 422
    drifted = {**body, "matched_blocks": [{**blocks[0], "source_sha256": "e" * 64}, *blocks[1:]]}
    mismatch = client.post("/api/v1/decision-records", json=drifted).json()
    assert mismatch["comparison"]["source_integrity"]["status"] == "hash_mismatch"
    assert mismatch["comparison"]["source_integrity"]["mismatch_count"] == 1
    mismatch_gate = mismatch["comparison"]["uncertainty"]["comparisons"]["aetherstack"]
    assert mismatch_gate["point_and_interval_gate_clear_from_submitted_values"] is True
    assert mismatch_gate["registered_reduction_gate_clear"] is False
    assert mismatch_gate["gate_blocked_by_source_integrity"] is True
    unsafe = {**body, "matched_blocks": [{**blocks[0], "source_reference": "../README.md"}, *blocks[1:]]}
    unsafe_result = client.post("/api/v1/decision-records", json=unsafe).json()
    assert unsafe_result["comparison"]["source_integrity"]["status"] == "unsafe_or_disallowed_reference"
    remote = {**body, "matched_blocks": [{**blocks[0], "source_reference": "https://example.invalid/evidence.json"}, *blocks[1:]]}
    remote_result = client.post("/api/v1/decision-records", json=remote).json()
    assert remote_result["comparison"]["source_integrity"]["status"] == "partially_unverified"
    nonsumming = {**body, "matched_blocks": [{**blocks[0], "policies": {**blocks[0]["policies"], "incumbent": {**blocks[0]["policies"]["incumbent"], "total_spend_usd": 19.0}}}, *blocks[1:]]}
    assert client.post("/api/v1/decision-records", json=nonsumming).status_code == 422
    observation_path.write_text('{"tampered":true}\n', encoding="utf-8")
    refreshed_packet = client.get(
        "/api/v1/decision-records/" + created_record["id"] + "/review-packet"
    ).json()
    current_integrity = refreshed_packet["record"]["prediction_assessment"]["current_source_integrity"]
    assert current_integrity["source_bytes_verified"] is False
    assert refreshed_packet["record"]["prediction_assessment"]["prediction_check_eligible"] is False
    assert refreshed_packet["record"]["prediction_assessment"][
        "execution_evidence_verification"
    ]["verified"] is False
