import base64
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.build_recommendation_feedback_package import build_package
from scripts.summarize_operator_trial_status import summarize
from scripts.verify_recommendation_feedback_package import verify_package
from scripts.preflight_decision_outcome import preflight as preflight_decision_outcome
from scripts.preflight_trial_inputs import verify_trial_input_manifest
from app.backend.tests.test_trial_input_preflight import write_manifest as write_synthetic_trial_manifest
from scripts.preflight_report_signatures import sign_report
from scripts.build_recommendation_feedback_package import PIN_APPROVAL_TRUST_SHA_ENV
from scripts.runtime_workload_identity import RuntimeWorkloadIdentity
from scripts.verify_preflight_pin_deployment_provenance import ARTIFACT_KIND as DEPLOYMENT_ARTIFACT_KIND, DOMAIN as DEPLOYMENT_DOMAIN
from app.backend import main as backend_main


def _digest(value, *, ascii_escape=False):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=ascii_escape).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _packet(record, events, *, tenant="tenant-synthetic", record_id="decision-synthetic"):
    cursor = events[-1]["audit_id"] if events else 0
    packet = {
        "schema_version": 1, "packet_type": "aetherstack.decision_review",
        "generated_at": "2026-12-06T12:00:00Z", "record_id": record_id, "tenant_id": tenant,
        "record": record, "feedback_events": events, "evidence_origin_mappings": [],
        "review_basis_feedback_cursor": cursor,
        "audit_integrity_at_export": {"verified": True, "global_event_count": len(events),
                                      "global_terminal_event_hash": events[-1]["event_hash"] if events else "0" * 64},
        "authorization": {"production_access_granted": False, "data_rights_verified": False,
                           "held_out_execution_authorized": False, "execution_eligible": False},
        "evidence_origin_verified": False, "evidence_origin_mappings_verified": False,
        "interpretation_limits": {
            "record_independence_verified": False, "causal_interpretation": False,
            "policy_authorization_granted": False, "feedback_changes_saved_recommendation": False,
        },
        "verification_limits": "synthetic mechanics only",
    }
    packet["review_basis_sha256"] = _digest({
        "record": record, "feedback_events": events, "evidence_origin_mappings": [],
        "review_basis_feedback_cursor": cursor,
    })
    packet["packet_sha256"] = _digest(packet)
    return packet


def _inputs(tmp_path):
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text('{"fixture":"synthetic"}', encoding="utf-8")
    manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    context_sha = "b" * 64
    predicted = {"predicted_policy": "incumbent", "status": "reversed",
                 "observed_lowest_cost_feasible_policy": "aetherstack"}
    uncertainty = {
        "method": "paired_block_bootstrap", "resamples": 2000, "seed": 42,
        "pairwise_cost_comparisons": {"aetherstack_vs_incumbent": {
            "paired_block_bootstrap_95_pct": [-18.0, -4.0], "valid_resamples": 2000,
        }},
        "quality_rate_comparisons_vs_incumbent": {"aetherstack": {"acceptance_delta_95_pct": [-2, 3]}},
    }
    record = {
        "evidence_status": "synthetic", "evidence_origin": "operator_supplied",
        "matched_blocks": [{"block_id": "block-1"}, {"block_id": "block-2"}],
        "planned_matched_block_count": 2, "task_record_count": 4, "task_records_sha256": "c" * 64,
        "comparison": {"uncertainty": uncertainty}, "prediction_assessment": predicted,
    }
    before = _packet(record, [])
    details = {
        "choice": "adopt_aetherstack", "rationale": "Synthetic mechanics result changed the fixture choice.",
        "reviewed_packet_basis_sha256": before["review_basis_sha256"],
        "review_basis_feedback_cursor": 0, "recommendation_effect": "changed_recommendation",
        "authorization_role": "aetherstack:trial:decision-owner",
    }
    event = {"audit_id": 7, "occurred_at": "2026-12-06T12:05:00Z", "actor_sub": "operator-subject",
             "tenant_id": "tenant-synthetic", "action": "decision_record.operator_decision",
             "record_id": "decision-synthetic", "previous_hash": "0" * 64, "details": details}
    event["event_hash"] = _digest(event, ascii_escape=True)
    after = _packet(record, [event])

    source_report = {
        "schema": "aetherstack.trial-input-preflight/1", "manifest_sha256": manifest_sha,
        "source_pins_verified": True, "verified_source_count": 14, "required_source_count": 14,
        "issues": [], "data_rights_verified": False, "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    }
    evidence = {"schema_version": 1, "evidence_status": "synthetic"}
    evidence_path = _write(tmp_path / "outcome.json", evidence)
    outcome_report = {
        "schema": "aetherstack.decision-outcome-preflight/1", "status": "mechanics_only",
        "preflight_only": True, "record_written": False, "evidence_status": "synthetic",
        "outcome_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
        "execution_context_verification": {"verified": False, "manifest_sha256": None,
                                           "execution_context_sha256": None},
        "execution_observation_verification": {"runner_authenticity_verified": False},
        "source_integrity": {"source_bytes_verified": True},
        "cost_rate_card_verification": {"verified": False},
        "matched_block_count": 2, "planned_matched_block_count": 2, "matched_block_plan_matches": True,
        "prediction_check_eligible": False, "prediction_assessment": predicted,
        "uncertainty": uncertainty, "data_rights_verified": False, "held_out_execution_authorized": False,
    }
    source_path = _write(tmp_path / "source-preflight.json", source_report)
    outcome_path = _write(tmp_path / "outcome-preflight.json", outcome_report)
    before_path = _write(tmp_path / "review-before.json", before)
    after_path = _write(tmp_path / "review-after.json", after)
    return manifest_path, source_path, outcome_path, evidence_path, before_path, after_path


def test_tenant_workbench_replays_package_without_opening_authorization_gates(tmp_path, monkeypatch):
    inputs = _inputs(tmp_path)
    package = build_package(
        trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
        outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
        review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
    )
    package_path = _write(tmp_path / "package.json", package)
    names = ["package", "trial_input_manifest", "source_preflight", "outcome_preflight",
             "outcome_evidence", "review_packet_before", "review_packet_after"]
    paths = [package_path, *inputs]
    request_body = backend_main.RecommendationFeedbackPackageReviewRequest(**{
        f"{name}_json": path.read_text(encoding="utf-8") for name, path in zip(names, paths)
    })

    class Store:
        def __init__(self, *args, **kwargs):
            pass

        def get(self, record_id, *, tenant_id, actor_sub):
            return {"id": record_id} if (record_id == "decision-synthetic"
                                          and tenant_id == "tenant-synthetic") else None

        def decision_review_packet(self, record_id, *, tenant_id, actor_sub):
            return json.loads(request_body.review_packet_after_json)

    monkeypatch.setattr(backend_main, "DecisionRecordStore", Store)
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(auth_config=SimpleNamespace(mode="local"))),
        state=SimpleNamespace(identity=SimpleNamespace(
            tenant_id="tenant-synthetic", subject="operator-subject", roles=frozenset(),
        )),
    )
    response = backend_main.review_recommendation_feedback_package(
        request, "decision-synthetic", request_body,
    )
    report = json.loads(response.body)
    assert report["status"] == "verified"
    assert report["tenant_scoped_review"] is True
    assert report["review_is_read_only"] is True
    assert report["source_linkages_replayed"] is True
    assert report["held_out_execution_authorized"] is False
    assert report["data_rights_verified"] is False
    assert report["production_access_granted"] is False
    assert report["after_packet_matches_current_audit_snapshot"] is True
    assert response.headers["cache-control"] == "no-store"

    with pytest.raises(HTTPException) as error:
        wrong_tenant = request_body.model_copy(update={
            "review_packet_before_json": request_body.review_packet_before_json.replace(
                "tenant-synthetic", "tenant-other", 1,
            ),
        })
        backend_main.review_recommendation_feedback_package(request, "decision-synthetic", wrong_tenant)
    assert error.value.status_code == 422
    assert "review_packets_do_not_match_authenticated_tenant_record" in error.value.detail

    with pytest.raises(HTTPException) as partial_proofs:
        partial_body = request_body.model_copy(update={"preflight_trust_manifest_json": "{}"})
        backend_main.review_recommendation_feedback_package(request, "decision-synthetic", partial_body)
    assert partial_proofs.value.status_code == 422
    assert "preflight_signature_inputs_must_be_supplied_together" in partial_proofs.value.detail

    with pytest.raises(HTTPException) as partial_deployment_provenance:
        partial_body = request_body.model_copy(update={"deployment_pin_provenance_receipt_json": "{}"})
        backend_main.review_recommendation_feedback_package(request, "decision-synthetic", partial_body)
    assert partial_deployment_provenance.value.status_code == 422
    assert "deployment_pin_provenance_inputs_must_be_supplied_together" in partial_deployment_provenance.value.detail

    with pytest.raises(HTTPException) as stale_error:
        stale_packet = json.loads(request_body.review_packet_after_json)
        stale_packet["record"]["evidence_status"] = "changed-after-export"
        stale_body = request_body.model_copy(update={
            "review_packet_after_json": json.dumps(stale_packet),
        })
        backend_main.review_recommendation_feedback_package(request, "decision-synthetic", stale_body)
    assert stale_error.value.status_code == 422
    assert "review_packet_after_not_current_tenant_audit_snapshot" in stale_error.value.detail

    signed_preflight_fields = (
        "preflight_trust_manifest_json", "preflight_pin_approval_receipt_json",
        "preflight_pin_approval_signature_json", "preflight_pin_approval_public_key_json",
        "preflight_pin_approval_trust_manifest_json", "preflight_trust_manifest_rollover_packet_json",
        "source_preflight_signature_json", "source_preflight_signer_public_key_json",
        "outcome_preflight_signature_json", "outcome_preflight_signer_public_key_json",
    )
    signed_body = request_body.model_copy(update={field: "{}" for field in signed_preflight_fields})
    from scripts import verify_recommendation_feedback_package as verifier_module
    with monkeypatch.context() as signed_patch:
        def verify_with_caller_supplied_proofs(**kwargs):
            proof_paths = [
                "preflight_trust_manifest_path", "preflight_pin_approval_receipt_path",
                "preflight_pin_approval_signature_path", "preflight_pin_approval_public_key_path",
                "preflight_pin_approval_trust_manifest_path", "preflight_trust_manifest_rollover_packet_path",
                "source_preflight_signature_path", "source_preflight_signer_public_key_path",
                "outcome_preflight_signature_path", "outcome_preflight_signer_public_key_path",
            ]
            assert all(kwargs[field].read_text(encoding="utf-8") == "{}" for field in proof_paths)
            return {
                "status": "verified", "package_sha256": "c" * 64, "source_linkages_replayed": True,
                "data_rights_verified": False, "held_out_execution_authorized": False,
                "production_access_granted": False, "preflight_report_signatures_verified": True,
                "preflight_trust_manifest_pin_approval_verified": True,
                "pin_approval_trust_root_origin_independently_verified": False,
            }
        signed_patch.setattr(verifier_module, "verify_package", verify_with_caller_supplied_proofs)
        signed_response = backend_main.review_recommendation_feedback_package(
            request, "decision-synthetic", signed_body,
        )
    assert json.loads(signed_response.body)["preflight_report_signatures_verified"] is True

    deployment_provenance_fields = (
        "deployment_pin_provenance_receipt_json", "deployment_pin_provenance_signature_json",
        "deployment_pin_provenance_public_key_json", "deployment_pin_provenance_trust_manifest_json",
    )
    deployment_body = request_body.model_copy(update={field: "{}" for field in deployment_provenance_fields})
    with monkeypatch.context() as deployment_patch:
        def verify_with_deployment_provenance(**kwargs):
            proof_paths = (
                "deployment_pin_provenance_receipt_path", "deployment_pin_provenance_signature_path",
                "deployment_pin_provenance_public_key_path", "deployment_pin_provenance_trust_manifest_path",
            )
            assert all(kwargs[field].read_text(encoding="utf-8") == "{}" for field in proof_paths)
            return {
                "status": "verified", "package_sha256": "d" * 64, "source_linkages_replayed": True,
                "data_rights_verified": False, "held_out_execution_authorized": False,
                "production_access_granted": False, "preflight_report_signatures_verified": False,
                "deployment_pin_provenance_verified": True,
                "deployment_trust_manifest_origin_independently_verified": False,
            }
        deployment_patch.setattr(verifier_module, "verify_package", verify_with_deployment_provenance)
        deployment_response = backend_main.review_recommendation_feedback_package(
            request, "decision-synthetic", deployment_body,
        )
    deployment_report = json.loads(deployment_response.body)
    assert deployment_report["deployment_pin_provenance_verified"] is True
    assert deployment_report["deployment_trust_manifest_origin_independently_verified"] is False

    request.app.state.auth_config.mode = "oidc_api"
    with pytest.raises(HTTPException) as denied:
        backend_main.review_recommendation_feedback_package(request, "decision-synthetic", request_body)
    assert denied.value.status_code == 403
    request.state.identity.roles = frozenset({"aetherstack:trial:decision-owner"})
    authorized = backend_main.review_recommendation_feedback_package(
        request, "decision-synthetic", request_body,
    )
    assert json.loads(authorized.body)["status"] == "verified"


def test_package_trust_status_exposes_runtime_pin_without_claiming_its_origin(monkeypatch):
    from scripts.build_recommendation_feedback_package import PIN_APPROVAL_TRUST_SHA_ENV
    from scripts.verify_operator_preflight_trust_root_pin import PIN_FILE_ENV
    from scripts import verify_operator_preflight_trust_root_pin as pin_module

    monkeypatch.delenv(PIN_APPROVAL_TRUST_SHA_ENV, raising=False)
    monkeypatch.delenv(PIN_FILE_ENV, raising=False)
    unconfigured = json.loads(backend_main.recommendation_feedback_package_trust_status().body)
    assert unconfigured["status"] == "not_configured"
    assert unconfigured["signed_preflight_reports_can_be_verified"] is False
    assert unconfigured["pin_origin_independently_authenticated"] is False
    assert unconfigured["data_rights_verified"] is False
    assert unconfigured["held_out_execution_authorized"] is False
    assert unconfigured["production_access_granted"] is False

    monkeypatch.setenv(PIN_APPROVAL_TRUST_SHA_ENV, "a" * 64)
    monkeypatch.setenv(PIN_FILE_ENV, "/run/aetherstack/preflight-trust-root-pin.json")
    monkeypatch.setattr(pin_module, "verify_pin_file", lambda path, digest: {
        "status": "verified_read_only_runtime_pin", "pin_file_sha256": "b" * 64,
        "trust_manifest_sha256": digest, "expires_at": "2099-01-01T00:00:00Z",
        "mount": {"runtime_read_only": True},
    })
    verified = json.loads(backend_main.recommendation_feedback_package_trust_status().body)
    assert verified["runtime_pin_content_verified"] is True
    assert verified["signed_preflight_reports_can_be_verified"] is True
    assert verified["trust_manifest_sha256"] == "a" * 64
    assert verified["runtime_pin_mount_read_only"] is True
    assert verified["pin_origin_independently_authenticated"] is False
    assert verified["data_rights_verified"] is False
    assert verified["held_out_execution_authorized"] is False
    assert verified["production_access_granted"] is False

    monkeypatch.setattr(pin_module, "verify_pin_file", lambda *_args: (_ for _ in ()).throw(
        ValueError("preflight_pin_expired"),
    ))
    blocked = json.loads(backend_main.recommendation_feedback_package_trust_status().body)
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "preflight_pin_expired"
    assert blocked["runtime_pin_content_verified"] is False


def test_package_labels_synthetic_uncertainty_and_changed_packet_review_mechanics_only(tmp_path):
    inputs = _inputs(tmp_path)
    package = build_package(
        trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1], outcome_preflight_path=inputs[2],
        outcome_evidence_path=inputs[3], review_packet_before_path=inputs[4],
        review_packet_after_path=inputs[5],
    )
    assert package["recommendation"]["predicted_policy"] == "incumbent"
    assert package["operator_feedback"]["choice"] == "adopt_aetherstack"
    assert package["operator_feedback"]["recommendation_effect"] == "changed_recommendation"
    assert package["review_packet_linkage"]["review_basis_link_verified"] is True
    assert package["evidence_limits"]["held_out_execution_authorized"] is False
    assert package["evidence_limits"]["data_rights_verified"] is False
    assert package["evidence_limits"]["causal_interpretation"] is False
    assert package["evidence_limits"]["record_independence_verified"] is False
    assert package["evidence_limits"]["policy_authorization_granted"] is False
    assert package["evidence_limits"]["recommendation_change_is_deployment_approval"] is False
    assert package["outcome"]["evidence_status"] == "synthetic"
    assert package["outcome"]["mechanics_only"] is True
    assert package["outcome"]["runner_authenticity_verified"] is False
    assert package["outcome"]["executor_key_rotation_status"] == "not_declared"
    assert package["outcome"]["pinned_rate_card_reconciled"] is False
    assert package["evidence_limits"]["preflight_report_signatures_verified"] is False
    assert package["evidence_limits"]["preflight_report_signer_independence_verified"] is False
    assert len(package["package_sha256"]) == 64
    digest_input = dict(package)
    claimed_digest = digest_input.pop("package_sha256")
    assert claimed_digest == _digest(digest_input)


def _make_measured_contract_fixture(inputs, monkeypatch):
    """Exercise measured-mode guards with temporary test claims, never real evidence."""
    context_sha = "b" * 64
    manifest_sha = hashlib.sha256(inputs[0].read_bytes()).hexdigest()
    evidence = json.loads(inputs[3].read_text())
    evidence.update({"evidence_status": "measured", "trial_input_manifest_sha256": manifest_sha,
                     "execution_context_sha256": context_sha})
    _write(inputs[3], evidence)

    outcome = json.loads(inputs[2].read_text())
    outcome.update({"status": "preflight_complete", "evidence_status": "measured",
                    "outcome_sha256": hashlib.sha256(inputs[3].read_bytes()).hexdigest(),
                    "prediction_check_eligible": True})
    outcome["execution_context_verification"] = {
        "verified": True, "manifest_sha256": manifest_sha,
        "execution_context_sha256": context_sha,
        "executor_key_rotation_status": outcome.get("executor_key_rotation_status", "not_declared"),
    }
    outcome["execution_observation_verification"]["runner_authenticity_verified"] = True
    outcome["cost_rate_card_verification"]["verified"] = True
    _write(inputs[2], outcome)

    before_packet = json.loads(inputs[4].read_text())
    record = before_packet["record"]
    record["evidence_status"] = "measured"
    before = _packet(record, [])
    _write(inputs[4], before)
    after_packet = json.loads(inputs[5].read_text())
    event = after_packet["feedback_events"][0]
    event["details"]["reviewed_packet_basis_sha256"] = before["review_basis_sha256"]
    proof = {key: event[key] for key in (
        "audit_id", "occurred_at", "actor_sub", "tenant_id", "action", "record_id", "previous_hash",
    )}
    proof["details"] = event["details"]
    event["event_hash"] = _digest(proof, ascii_escape=True)
    after = _packet(record, [event])
    _write(inputs[5], after)

    private_paths = {}
    trust_keys = []
    for name, kind in (("source", "trial_input_preflight_report"),
                       ("outcome", "decision_outcome_preflight_report")):
        private_key = Ed25519PrivateKey.generate()
        private_path = inputs[0].parent / f"{name}-signer-private.pem"
        public_path = inputs[0].parent / f"{name}-signer-public.pem"
        private_path.write_bytes(private_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        public_bytes = private_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        public_path.write_bytes(public_bytes)
        public_der = private_key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        trust_keys.append({
            "key_id": hashlib.sha256(public_der).hexdigest(), "owner": f"synthetic-{name}-reviewer",
            "allowed_artifacts": [kind], "valid_from": "2020-01-01T00:00:00Z",
            "valid_until": "2099-01-01T00:00:00Z", "revoked": False,
        })
        private_paths[name] = private_path
        private_paths[f"{name}_public"] = public_path
    trust_manifest_path = inputs[0].parent / "preflight-trust-manifest.json"
    trust_manifest_path.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-test-only",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": trust_keys,
    }, sort_keys=True), encoding="utf-8")
    signature_paths = {}
    for name, kind, report_index in (("source", "trial_input_preflight_report", 1),
                                     ("outcome", "decision_outcome_preflight_report", 2)):
        signature_path = inputs[0].parent / f"{name}-preflight-signature.json"
        envelope = sign_report(report_path=inputs[report_index], private_key_path=private_paths[name],
                               artifact_kind=kind)
        _write(signature_path, envelope)
        signature_paths[name] = signature_path

    approver_key = Ed25519PrivateKey.generate()
    approver_private = inputs[0].parent / "pin-approver-private.pem"
    approver_public = inputs[0].parent / "pin-approver-public.pem"
    approver_private.write_bytes(approver_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    approver_public.write_bytes(approver_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    approver_der = approver_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    current_manifest = inputs[0].parent / "current-operator-trust.json"
    current_manifest.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-current-test-only",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{
            "key_id": hashlib.sha256(approver_der).hexdigest(), "owner": "Synthetic Pin Approver",
            "allowed_artifacts": ["trust_manifest_pin_approval_receipt"],
            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
            "revoked": False,
        }],
    }, sort_keys=True), encoding="utf-8")
    current_sha = hashlib.sha256(current_manifest.read_bytes()).hexdigest()
    # Model the operator-provisioned read-only mount while keeping this fixture synthetic.
    from types import SimpleNamespace
    from scripts import verify_operator_preflight_trust_root_pin as pin_verifier
    pin_mount = inputs[0].parent / "operator-pin-mount"
    pin_mount.mkdir(mode=0o700)
    pin_path = pin_mount / "preflight-trust-root-pin.json"
    _write(pin_path, {
        "schema": "aetherstack.operator-preflight-trust-root-pin/1",
        "purpose": "preflight_report_signature_approval_trust_root",
        "trust_manifest_id": "synthetic-current-test-only", "trust_manifest_sha256": current_sha,
        "approved_by": "Synthetic Pin Approver", "approved_at": "2026-12-01T00:00:00Z",
        "expires_at": "2099-01-01T00:00:00Z", "approval_reference": "synthetic fixture only",
    })
    pin_path.chmod(0o400)
    mountinfo_path = inputs[0].parent / "mountinfo"
    mountinfo_path.write_text(f"36 25 0:32 / {pin_mount} ro,relatime - tmpfs tmpfs ro\n")
    original_mount_check = pin_verifier._read_only_mount
    monkeypatch.setattr(pin_verifier, "_read_only_mount", lambda path, *_a, **_kw: original_mount_check(
        path, mountinfo_path, lambda _path: SimpleNamespace(f_flag=getattr(os, "ST_RDONLY", 1)),
    ))
    monkeypatch.setenv(pin_verifier.PIN_FILE_ENV, str(pin_path))
    target_sha = hashlib.sha256(trust_manifest_path.read_bytes()).hexdigest()
    rollover_path = inputs[0].parent / "trust-rollover-packet.json"
    rollover = subprocess.run([
        sys.executable, "scripts/build_trust_manifest_rollover_packet.py",
        str(current_manifest), str(trust_manifest_path), "--current-manifest-sha256", current_sha,
        "--proposed-manifest-sha256", target_sha, "--output", str(rollover_path),
    ], cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True)
    assert rollover.returncode == 0, rollover.stderr + rollover.stdout
    rollover_value = json.loads(rollover_path.read_text(encoding="utf-8"))
    receipt = {
        "schema": "aetherstack.trust-manifest-pin-approval-receipt/1",
        "receipt_id": "synthetic-pin-approval-test-only", "approver_id": "Synthetic Pin Approver",
        "approved_at": "2026-12-06T12:00:00Z", "approval_reference": "synthetic test fixture",
        "rollover_packet_sha256": rollover_value["rollover_packet_sha256"],
        "manifest_id": "synthetic-test-only", "manifest_sha256": target_sha,
        "previous_manifest_sha256": current_sha, "decision": "approved",
    }
    receipt["receipt_sha256"] = _digest(receipt)
    kind = "trust_manifest_pin_approval_receipt"
    pin_signature = {
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": kind, "artifact_sha256": receipt["receipt_sha256"],
        "key_id": hashlib.sha256(approver_der).hexdigest(),
        "signature_base64": base64.b64encode(approver_key.sign(
            f"aetherstack-external-governance-receipt-v1\0{kind}\0{receipt['receipt_sha256']}".encode()
        )).decode(),
    }
    receipt_path = inputs[0].parent / "preflight-trust-pin-approval.json"
    pin_signature_path = inputs[0].parent / "preflight-trust-pin-approval.signature.json"
    _write(receipt_path, receipt)
    _write(pin_signature_path, pin_signature)
    build_kwargs = {
        "preflight_trust_manifest_path": trust_manifest_path,
        "preflight_pin_approval_receipt_path": receipt_path,
        "preflight_pin_approval_signature_path": pin_signature_path,
        "preflight_pin_approval_public_key_path": approver_public,
        "preflight_pin_approval_trust_manifest_path": current_manifest,
        "preflight_trust_manifest_rollover_packet_path": rollover_path,
        "source_preflight_signature_path": signature_paths["source"],
        "source_preflight_signer_public_key_path": private_paths["source_public"],
        "outcome_preflight_signature_path": signature_paths["outcome"],
        "outcome_preflight_signer_public_key_path": private_paths["outcome_public"],
    }
    return build_kwargs, private_paths, signature_paths, current_sha


def test_measured_mode_requires_every_bound_execution_claim_even_for_test_fixtures(tmp_path, monkeypatch):
    inputs = list(_inputs(tmp_path))
    source_report = json.loads(inputs[1].read_text())
    source_report["executor_key_rotation_status"] = "verified"
    _write(inputs[1], source_report)
    outcome_report = json.loads(inputs[2].read_text())
    outcome_report["executor_key_rotation_status"] = "verified"
    outcome_report["execution_context_verification"]["executor_key_rotation_status"] = "verified"
    _write(inputs[2], outcome_report)
    signature_kwargs, private_paths, _, current_sha = _make_measured_contract_fixture(inputs, monkeypatch)
    monkeypatch.setenv(PIN_APPROVAL_TRUST_SHA_ENV, current_sha)
    cli_signature_path = tmp_path / "source-preflight-cli-signature.json"
    signed = subprocess.run([
        sys.executable, "scripts/sign_preflight_report.py", str(inputs[1]),
        "--artifact-kind", "trial_input_preflight_report",
        "--private-key", str(private_paths["source"]), "--output", str(cli_signature_path),
    ], cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True)
    assert signed.returncode == 0, signed.stderr
    assert json.loads(signed.stdout)["trust_verified"] is False
    assert stat.S_IMODE(os.stat(cli_signature_path).st_mode) == 0o600
    refused = subprocess.run([
        sys.executable, "scripts/sign_preflight_report.py", str(inputs[1]),
        "--artifact-kind", "trial_input_preflight_report",
        "--private-key", str(private_paths["source"]), "--output", str(cli_signature_path),
    ], cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True)
    assert refused.returncode == 2
    package = build_package(
        trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
        outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
        review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
        **signature_kwargs,
    )
    assert package["outcome"]["evidence_status"] == "measured"
    assert package["outcome"]["mechanics_only"] is False
    assert package["outcome"]["trial_input_manifest_bound"] is True
    assert package["outcome"]["execution_context_sha256"] == "b" * 64
    assert package["outcome"]["executor_key_rotation_status"] == "verified"
    assert package["preflight_report_signatures"]["distinct_signers_verified"] is True
    assert package["evidence_limits"]["preflight_report_signatures_verified"] is True
    assert package["evidence_limits"]["preflight_trust_manifest_pin_approval_verified"] is True
    assert package["evidence_limits"]["pin_approval_trust_root_origin_independently_verified"] is False
    assert package["evidence_limits"]["pin_approval_trust_root_pin_from_runtime_configuration"] is True
    assert package["preflight_report_signatures"]["pin_approval_trust_root_pin_source"] == PIN_APPROVAL_TRUST_SHA_ENV
    package_path = _write(inputs[0].parent / "measured-contract-package.json", package)
    verified = verify_package(
        package_path=package_path, trial_input_manifest_path=inputs[0],
        source_preflight_path=inputs[1], outcome_preflight_path=inputs[2],
        outcome_evidence_path=inputs[3], review_packet_before_path=inputs[4],
        review_packet_after_path=inputs[5], **signature_kwargs,
    )
    assert verified["preflight_report_signatures_verified"] is True


def test_package_replays_platform_attested_deployment_trust_pin(tmp_path, monkeypatch):
    inputs = list(_inputs(tmp_path))
    signature_kwargs, _, _, current_sha = _make_measured_contract_fixture(inputs, monkeypatch)
    monkeypatch.setenv(PIN_APPROVAL_TRUST_SHA_ENV, current_sha)
    from scripts import runtime_workload_identity
    deployment_identity = RuntimeWorkloadIdentity(
        workload_identity="service://aetherstack/trial-api", deployment_revision="sha256:revision-42",
        issuer="https://platform.identity.test/", audience="aetherstack-deployment-provenance",
        token_sha256="c" * 64, deployment_trust_manifest_sha256="d" * 64,
    )
    monkeypatch.setattr(runtime_workload_identity, "load_runtime_workload_identity", lambda: deployment_identity)

    deployment_key = Ed25519PrivateKey.generate()
    public_der = deployment_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_id = hashlib.sha256(public_der).hexdigest()
    deployment_trust = inputs[0].parent / "deployment-trust.json"
    deployment_trust.write_text(json.dumps({
        "schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "synthetic-deploy-root",
        "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
        "keys": [{"key_id": key_id, "owner": "Synthetic Deployment Owner",
                  "allowed_artifacts": [DEPLOYMENT_ARTIFACT_KIND], "valid_from": "2020-01-01T00:00:00Z",
                  "valid_until": "2099-01-01T00:00:00Z", "revoked": False}],
    }, sort_keys=True))
    deployment_trust_sha = hashlib.sha256(deployment_trust.read_bytes()).hexdigest()
    deployment_identity = RuntimeWorkloadIdentity(
        workload_identity=deployment_identity.workload_identity,
        deployment_revision=deployment_identity.deployment_revision,
        issuer=deployment_identity.issuer, audience=deployment_identity.audience,
        token_sha256=deployment_identity.token_sha256,
        deployment_trust_manifest_sha256=deployment_trust_sha,
    )
    monkeypatch.setattr(runtime_workload_identity, "load_runtime_workload_identity", lambda: deployment_identity)
    pin_file = inputs[0].parent / "operator-pin-mount" / "preflight-trust-root-pin.json"
    receipt = {
        "schema": "aetherstack.preflight-pin-deployment-provenance/1",
        "attestation_id": "synthetic-package-deployment-pin", "pin_file_sha256": hashlib.sha256(pin_file.read_bytes()).hexdigest(),
        "mountpoint": str(pin_file.parent), "workload_identity": deployment_identity.workload_identity,
        "deployment_revision": deployment_identity.deployment_revision, "deployment_system": "synthetic",
        "issued_at": "2026-12-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z",
    }
    receipt_raw = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
    receipt_path = inputs[0].parent / "deployment-provenance.json"
    receipt_path.write_bytes(receipt_raw)
    receipt_sha = hashlib.sha256(receipt_raw).hexdigest()
    deployment_signature = {
        "schema": "aetherstack.preflight-pin-deployment-signature/1", "algorithm": "Ed25519",
        "artifact_kind": DEPLOYMENT_ARTIFACT_KIND, "receipt_sha256": receipt_sha, "key_id": key_id,
        "signature_base64": base64.b64encode(deployment_key.sign(
            DEPLOYMENT_DOMAIN + DEPLOYMENT_ARTIFACT_KIND.encode() + b"\0" + receipt_sha.encode(),
        )).decode(),
    }
    signature_path = inputs[0].parent / "deployment-provenance.signature.json"
    _write(signature_path, deployment_signature)
    public_path = inputs[0].parent / "deployment-owner-public.pem"
    public_path.write_bytes(deployment_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    signature_kwargs.update({
        "deployment_pin_provenance_receipt_path": receipt_path,
        "deployment_pin_provenance_signature_path": signature_path,
        "deployment_pin_provenance_public_key_path": public_path,
        "deployment_pin_provenance_trust_manifest_path": deployment_trust,
    })
    package = build_package(
        trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1], outcome_preflight_path=inputs[2],
        outcome_evidence_path=inputs[3], review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
        **signature_kwargs,
    )
    assert package["deployment_pin_provenance"]["deployment_trust_manifest_digest_attested_by_runtime_identity"] is True
    assert package["evidence_limits"]["deployment_pin_provenance_verified"] is True
    assert package["evidence_limits"]["deployment_trust_manifest_origin_independently_verified"] is False


@pytest.mark.parametrize(("gate", "message"), [
    ("manifest", "outcome_does_not_bind_trial_input_manifest"),
    ("context", "outcome_execution_context_binding_invalid"),
    ("runner", "runner_authenticity_not_verified"),
    ("rate_card", "pinned_rate_card_not_reconciled"),
])
def test_measured_mode_rejects_missing_source_or_execution_binding(tmp_path, gate, message, monkeypatch):
    inputs = list(_inputs(tmp_path))
    signature_kwargs, private_paths, signature_paths, current_sha = _make_measured_contract_fixture(inputs, monkeypatch)
    monkeypatch.setenv(PIN_APPROVAL_TRUST_SHA_ENV, current_sha)
    outcome = json.loads(inputs[2].read_text())
    evidence = json.loads(inputs[3].read_text())
    if gate == "manifest":
        evidence["trial_input_manifest_sha256"] = "f" * 64
        _write(inputs[3], evidence)
        outcome["outcome_sha256"] = hashlib.sha256(inputs[3].read_bytes()).hexdigest()
    elif gate == "context":
        outcome["execution_context_verification"]["verified"] = False
    elif gate == "runner":
        outcome["execution_observation_verification"]["runner_authenticity_verified"] = False
    elif gate == "rate_card":
        outcome["cost_rate_card_verification"]["verified"] = False
    _write(inputs[2], outcome)
    _write(signature_paths["outcome"], sign_report(
        report_path=inputs[2], private_key_path=private_paths["outcome"],
        artifact_kind="decision_outcome_preflight_report",
    ))
    with pytest.raises(ValueError, match=message):
        build_package(
            trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
            outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
            review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
            **signature_kwargs,
        )


def test_measured_mode_rejects_unsigned_preflight_report_edits(tmp_path, monkeypatch):
    inputs = list(_inputs(tmp_path))
    signature_kwargs, _, _, current_sha = _make_measured_contract_fixture(inputs, monkeypatch)
    monkeypatch.setenv(PIN_APPROVAL_TRUST_SHA_ENV, current_sha)
    outcome = json.loads(inputs[2].read_text())
    outcome["execution_observation_verification"]["runner_authenticity_verified"] = False
    _write(inputs[2], outcome)
    with pytest.raises(ValueError, match="preflight_report_signature_binding_mismatch"):
        build_package(
            trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
            outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
            review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
            **signature_kwargs,
        )


def test_measured_mode_rejects_wrong_pin_approval_trust_root_digest(tmp_path, monkeypatch):
    inputs = list(_inputs(tmp_path))
    signature_kwargs, _, _, current_sha = _make_measured_contract_fixture(inputs, monkeypatch)
    monkeypatch.setenv(PIN_APPROVAL_TRUST_SHA_ENV, "f" * 64)
    with pytest.raises(ValueError, match="runtime_preflight_trust_pin_value_mismatch"):
        build_package(
            trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
            outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
            review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
            **signature_kwargs,
        )


def test_measured_mode_requires_operator_configured_pin_digest(tmp_path, monkeypatch):
    inputs = list(_inputs(tmp_path))
    signature_kwargs, _, _, _ = _make_measured_contract_fixture(inputs, monkeypatch)
    monkeypatch.delenv(PIN_APPROVAL_TRUST_SHA_ENV, raising=False)
    with pytest.raises(ValueError, match="operator_preflight_pin_trust_digest_missing_or_invalid"):
        build_package(
            trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
            outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
            review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
            **signature_kwargs,
        )


def test_package_rejects_feedback_linked_to_another_review_packet(tmp_path):
    inputs = list(_inputs(tmp_path))
    after = json.loads(inputs[5].read_text())
    after["feedback_events"][0]["details"]["reviewed_packet_basis_sha256"] = "f" * 64
    event = after["feedback_events"][0]
    proof = {key: event[key] for key in (
        "audit_id", "occurred_at", "actor_sub", "tenant_id", "action", "record_id", "previous_hash",
    )}
    proof["details"] = event["details"]
    event["event_hash"] = _digest(proof, ascii_escape=True)
    after = _packet(after["record"], after["feedback_events"])
    inputs[5] = _write(tmp_path / "bad-after.json", after)
    with pytest.raises(ValueError, match="no_unique_operator_decision_linked"):
        build_package(trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1], outcome_preflight_path=inputs[2],
                      outcome_evidence_path=inputs[3], review_packet_before_path=inputs[4],
                      review_packet_after_path=inputs[5])


def test_package_rejects_open_rights_gate_even_with_matching_hashes(tmp_path):
    inputs = list(_inputs(tmp_path))
    source = json.loads(inputs[1].read_text())
    source["data_rights_verified"] = True
    inputs[1] = _write(tmp_path / "bad-source.json", source)
    with pytest.raises(ValueError, match="authorization_invalid"):
        build_package(trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1], outcome_preflight_path=inputs[2],
                      outcome_evidence_path=inputs[3], review_packet_before_path=inputs[4],
                      review_packet_after_path=inputs[5])


def test_verifier_rebuilds_all_links_and_rejects_package_tampering(tmp_path):
    inputs = _inputs(tmp_path)
    package = build_package(
        trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
        outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
        review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
    )
    package_path = _write(tmp_path / "package.json", package)
    verified = verify_package(
        package_path=package_path, trial_input_manifest_path=inputs[0],
        source_preflight_path=inputs[1], outcome_preflight_path=inputs[2],
        outcome_evidence_path=inputs[3], review_packet_before_path=inputs[4],
        review_packet_after_path=inputs[5],
    )
    assert verified["status"] == "verified"
    assert verified["source_linkages_replayed"] is True
    assert verified["operator_identity_independently_authenticated"] is False

    tampered = json.loads(package_path.read_text())
    tampered["operator_feedback"]["choice"] = "retain_incumbent"
    _write(package_path, tampered)
    with pytest.raises(ValueError, match="package_digest_mismatch"):
        verify_package(
            package_path=package_path, trial_input_manifest_path=inputs[0],
            source_preflight_path=inputs[1], outcome_preflight_path=inputs[2],
            outcome_evidence_path=inputs[3], review_packet_before_path=inputs[4],
            review_packet_after_path=inputs[5],
        )


def test_builder_and_verifier_cli_end_to_end_with_private_no_overwrite_output(tmp_path):
    inputs = _inputs(tmp_path)
    package_path = tmp_path / "cli-package.json"
    common = [
        "--trial-input-manifest", str(inputs[0]),
        "--trial-input-preflight", str(inputs[1]),
        "--decision-outcome-preflight", str(inputs[2]),
        "--outcome-evidence", str(inputs[3]),
        "--review-packet-before", str(inputs[4]),
        "--review-packet-after", str(inputs[5]),
    ]
    build_cmd = [sys.executable, "scripts/build_recommendation_feedback_package.py", *common,
                 "--output", str(package_path)]
    built = subprocess.run(build_cmd, cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    build_result = json.loads(built.stdout)
    assert build_result["status"] == "review_package_created"
    assert build_result["recommendation_change_is_deployment_approval"] is False
    assert build_result["policy_authorization_granted"] is False
    assert stat.S_IMODE(os.stat(package_path).st_mode) == 0o600
    package = json.loads(package_path.read_text(encoding="utf-8"))

    refused_overwrite = subprocess.run(build_cmd, cwd=Path(__file__).resolve().parents[3],
                                      capture_output=True, text=True)
    assert refused_overwrite.returncode == 2
    assert json.loads(refused_overwrite.stderr)["status"] == "blocked"

    verify_cmd = [sys.executable, "scripts/verify_recommendation_feedback_package.py",
                  "--package", str(package_path), *common]
    verified = subprocess.run(verify_cmd, cwd=Path(__file__).resolve().parents[3],
                              capture_output=True, text=True)
    assert verified.returncode == 0, verified.stderr
    assert json.loads(verified.stdout)["status"] == "verified"

    summary_path = tmp_path / "cli-status.json"
    summary_cmd = [
        sys.executable, "scripts/summarize_operator_trial_status.py", str(inputs[1]),
        "--decision-outcome-preflight", str(inputs[2]),
        "--recommendation-feedback-package", str(package_path),
        "--trial-input-manifest", str(inputs[0]),
        "--outcome-evidence", str(inputs[3]),
        "--review-packet-before", str(inputs[4]),
        "--review-packet-after", str(inputs[5]),
        "--output", str(summary_path),
    ]
    summarized = subprocess.run(summary_cmd, cwd=Path(__file__).resolve().parents[3],
                                 capture_output=True, text=True)
    assert summarized.returncode == 0, summarized.stderr
    status = json.loads(summary_path.read_text(encoding="utf-8"))
    assert status["recommendation_feedback"]["package_sha256"] == package["package_sha256"]
    assert status["recommendation_feedback"]["assessment"]["uncertainty_sha256"] == package["recommendation"]["uncertainty_sha256"]
    assert status["ready_for_held_out_execution"] is False
    assert stat.S_IMODE(os.stat(summary_path).st_mode) == 0o600


def test_operator_summary_surfaces_only_verified_feedback_without_opening_gates(tmp_path):
    inputs = _inputs(tmp_path)
    package = build_package(
        trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
        outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
        review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
    )
    package_path = _write(tmp_path / "package.json", package)
    report = summarize(
        inputs[1], inputs[2], recommendation_feedback_package_path=package_path,
        trial_input_manifest_path=inputs[0], outcome_evidence_path=inputs[3],
        review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
    )
    assert report["recommendation_feedback"] == {
        "status": "verified", "package_sha256": package["package_sha256"],
        "recommendation_effect": "changed_recommendation", "review_basis_link_verified": True,
        "executor_key_rotation_status": "not_declared",
        "assessment": package["recommendation"],
        "deployment_pin_provenance_status": "not_provided",
        "deployment_pin_provenance_verified": False,
        "deployment_trust_manifest_origin_independently_verified": False,
        "causal_interpretation": False,
        "record_independence_verified": False,
        "policy_authorization_granted": False,
        "recommendation_change_is_deployment_approval": False,
    }
    assert report["recommendation_feedback"]["assessment"]["predicted_policy"] == "incumbent"
    assert report["recommendation_feedback"]["assessment"]["prediction_status"] == "reversed"
    assert report["recommendation_feedback"]["assessment"]["uncertainty"]["pairwise_cost_comparisons"][
        "aetherstack_vs_incumbent"]["paired_block_bootstrap_95_pct"] == [-18.0, -4.0]
    assert report["governance_gates"]["data_rights_verified"] is False
    assert report["governance_gates"]["held_out_execution_authorized"] is False
    assert report["ready_for_held_out_execution"] is False

    with pytest.raises(ValueError, match="package_digest_mismatch"):
        package["operator_feedback"]["choice"] = "retain_incumbent"
        _write(package_path, package)
        summarize(
            inputs[1], inputs[2], recommendation_feedback_package_path=package_path,
            trial_input_manifest_path=inputs[0], outcome_evidence_path=inputs[3],
            review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
        )


def test_status_summary_cli_reports_verified_package_as_private_artifact(tmp_path):
    inputs = _inputs(tmp_path)
    package = build_package(
        trial_input_manifest_path=inputs[0], source_preflight_path=inputs[1],
        outcome_preflight_path=inputs[2], outcome_evidence_path=inputs[3],
        review_packet_before_path=inputs[4], review_packet_after_path=inputs[5],
    )
    package_path = _write(tmp_path / "package.json", package)
    output_path = tmp_path / "status.json"
    script = Path(__file__).resolve().parents[3] / "scripts/summarize_operator_trial_status.py"
    command = [
        sys.executable, str(script), str(inputs[1]),
        "--decision-outcome-preflight", str(inputs[2]),
        "--recommendation-feedback-package", str(package_path),
        "--trial-input-manifest", str(inputs[0]),
        "--outcome-evidence", str(inputs[3]),
        "--review-packet-before", str(inputs[4]),
        "--review-packet-after", str(inputs[5]),
        "--output", str(output_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert stat.S_IMODE(os.stat(output_path).st_mode) == 0o600
    status = json.loads(output_path.read_text())
    assert status["recommendation_feedback"]["recommendation_effect"] == "changed_recommendation"
    assert status["recommendation_feedback"]["assessment"]["uncertainty_sha256"] == package["recommendation"]["uncertainty_sha256"]
    assert status["ready_for_held_out_execution"] is False


def test_actual_synthetic_preflights_flow_through_review_package_and_status_clis(tmp_path):
    repo_root = Path(__file__).resolve().parents[3]
    source_root, manifest_path, _ = write_synthetic_trial_manifest(tmp_path)
    source_report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)
    source_report_path = _write(tmp_path / "trial-input-preflight.json", source_report)
    assert source_report["source_pins_verified"] is True
    assert source_report["data_rights_verified"] is False

    preregistration_path = repo_root / "app/backend/tests/fixtures/frozen-trial-workbench-preregistration.synthetic.json"
    outcome_evidence_path = repo_root / "app/backend/tests/fixtures/decision-outcome-evidence-matched.json"
    outcome_report = preflight_decision_outcome(preregistration_path, outcome_evidence_path, repo_root)
    outcome_report_path = _write(tmp_path / "decision-outcome-preflight.json", outcome_report)
    assert outcome_report["status"] == "mechanics_only"
    assert outcome_report["evidence_status"] == "synthetic"
    assert outcome_report["prediction_check_eligible"] is False
    assert outcome_report["execution_observation_verification"]["runner_authenticity_verified"] is False
    assert outcome_report["cost_rate_card_verification"]["verified"] is False

    registered_prediction = "aetherstack"
    assessment = dict(outcome_report["prediction_assessment"])
    assessment["predicted_policy"] = registered_prediction
    record = {
        "evidence_status": "synthetic", "evidence_origin": "synthetic_fixture",
        "matched_blocks": [{"block_id": f"synthetic-{i}"} for i in range(outcome_report["matched_block_count"])],
        "planned_matched_block_count": outcome_report["planned_matched_block_count"],
        "task_record_count": 4, "task_records_sha256": "c" * 64,
        "comparison": {"uncertainty": outcome_report["uncertainty"]},
        "prediction_assessment": assessment,
    }
    before = _packet(record, [])
    details = {
        "choice": "adopt_serving_planner", "rationale": "Synthetic mechanics fixture only.",
        "reviewed_packet_basis_sha256": before["review_basis_sha256"],
        "review_basis_feedback_cursor": 0, "recommendation_effect": "changed_recommendation",
        "authorization_role": "aetherstack:trial:decision-owner",
    }
    event = {"audit_id": 1, "occurred_at": "2026-12-06T12:05:00Z", "actor_sub": "synthetic-operator",
             "tenant_id": "tenant-synthetic", "action": "decision_record.operator_decision",
             "record_id": "decision-synthetic", "previous_hash": "0" * 64, "details": details}
    event["event_hash"] = _digest(event, ascii_escape=True)
    after = _packet(record, [event])
    before_path = _write(tmp_path / "review-before.json", before)
    after_path = _write(tmp_path / "review-after.json", after)
    package_path = tmp_path / "recommendation-feedback-package.json"
    output_summary_path = tmp_path / "operator-status.json"
    common = [
        "--trial-input-manifest", str(manifest_path), "--trial-input-preflight", str(source_report_path),
        "--decision-outcome-preflight", str(outcome_report_path), "--outcome-evidence", str(outcome_evidence_path),
        "--review-packet-before", str(before_path), "--review-packet-after", str(after_path),
    ]
    root = repo_root
    build = subprocess.run(
        [sys.executable, "scripts/build_recommendation_feedback_package.py", *common, "--output", str(package_path)],
        cwd=root, capture_output=True, text=True,
    )
    assert build.returncode == 0, build.stderr
    package = json.loads(package_path.read_text(encoding="utf-8"))
    assert package["outcome"]["evidence_status"] == "synthetic"
    assert package["outcome"]["mechanics_only"] is True
    assert package["outcome"]["trial_input_manifest_bound"] is False

    verified = subprocess.run(
        [sys.executable, "scripts/verify_recommendation_feedback_package.py", "--package", str(package_path), *common],
        cwd=root, capture_output=True, text=True,
    )
    assert verified.returncode == 0, verified.stderr
    status = subprocess.run(
        [sys.executable, "scripts/summarize_operator_trial_status.py", str(source_report_path),
         "--decision-outcome-preflight", str(outcome_report_path),
         "--recommendation-feedback-package", str(package_path),
         "--trial-input-manifest", str(manifest_path), "--outcome-evidence", str(outcome_evidence_path),
         "--review-packet-before", str(before_path), "--review-packet-after", str(after_path),
         "--output", str(output_summary_path)], cwd=root, capture_output=True, text=True,
    )
    assert status.returncode == 0, status.stderr
    summary = json.loads(output_summary_path.read_text(encoding="utf-8"))
    assert summary["decision_outcome"]["status"] == "mechanics_only"
    assert summary["recommendation_feedback"]["assessment"]["prediction_status"] == assessment["status"]
    assert summary["ready_for_held_out_execution"] is False
    assert summary["governance_gates"]["held_out_execution_authorized"] is False
