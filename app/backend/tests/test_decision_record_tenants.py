import json
import hashlib
import os
import stat
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from pydantic import ValidationError

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator
import decision_records as decision_records_module

from scripts.check_matched_trial_readiness import REQUIRED_FIELDS, freeze_protocol
from scripts.verify_calibration_artifact import verify_artifact as verify_calibration_artifact
from decision_records import (
    AttemptCostEvidenceManifest, AuditChainIntegrityError, DecisionPreregistrationCreate, DecisionRecordCreate, DecisionRecordStore, MatchedBlock,
    SOURCE_RIGHTS_TRUST_PIN_ROLE, SourceEvidenceBinding, SourceEvidenceRightsTrustPinUpdate,
    TaskAttempt, _next_measurement_guidance, _wilson_interval_95,
    assess_preregistered_prediction, ranked_record, verify_source_references,
    _paired_block_bootstrap, verify_operator_evidence_reference,
)
from app.backend.lab09_baseline import (
    canonical_lab09_scenario_configuration,
    lab09_scenario_evidence_basis,
)


def test_lab09_scenario_evidence_basis_pins_assumptions_and_source_bytes():
    configuration = {
        "interactive_batch_size": 64,
        "large_model_single_sample_success_pct": 62,
        "compact_model_single_sample_success_pct": 28,
        "compact_attempt_cost_ratio": 0.035,
        "test_time_samples": 8,
        "verifier_noise_penalty_pct": 35,
    }
    basis = lab09_scenario_evidence_basis(configuration)
    assert len(basis["entries"]) == 6
    assert basis["configuration_sha256"] == hashlib.sha256(
        canonical_lab09_scenario_configuration(configuration).encode()
    ).hexdigest()
    assumptions = [entry for entry in basis["entries"] if entry["source_reference"] is None]
    assert len(assumptions) == 5
    assert all(entry["evidence_status"] == "illustrative_assumption_no_numeric_source" for entry in assumptions)
    cited = next(entry for entry in basis["entries"] if entry["source_reference"] is not None)
    assert cited["field_name"] == "test_time_samples"
    assert cited["source_sha256"] == hashlib.sha256((ROOT / cited["source_reference"]).read_bytes()).hexdigest()


ROOT = Path(__file__).resolve().parents[3]


def test_matched_block_metrics_schema_matches_fixture_and_rejects_missing_arm():
    schema = json.loads((ROOT / "vision/schemas/matched-block-metrics-v1.schema.json").read_text())
    fixture = json.loads((ROOT / "app/backend/tests/fixtures/decision-record-matched-block-metrics.synthetic.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    assert validator.is_valid(fixture)
    invalid = json.loads(json.dumps(fixture))
    del invalid["blocks"][0]["policies"]["aetherstack"]
    assert not validator.is_valid(invalid)


def _pin_cost_component_claims(root: Path, entries: list[dict], reference: str) -> str:
    claims = []
    for entry in entries:
        for component_source in entry["component_evidence"]:
            index = len(claims)
            claims.append(component_source["amount_usd"])
            component_source["source_reference"] = reference
            component_source["source_json_pointer"] = f"/claims/{index}"
    path = root / reference
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"claims": claims}) + "\n", encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    for entry in entries:
        for component_source in entry["component_evidence"]:
            component_source["source_sha256"] = digest
    return digest


def _pin_matched_block_metrics(root: Path, blocks: list[dict], reference: str) -> str:
    payloads = []
    for index, block in enumerate(blocks):
        payloads.append({
            "block_id": block["block_id"],
            "eligible_tasks": block.get("eligible_tasks"),
            "policies": block["policies"],
        })
        block["source_reference"] = reference
        block["source_json_pointer"] = f"/blocks/{index}"
    path = root / reference
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"blocks": payloads}) + "\n", encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    for block in blocks:
        block["source_sha256"] = digest
    return digest


def test_attempt_cost_breakdown_must_reconcile_to_a_hashed_source():
    breakdown = {
        "model_inference_usd": 0.70, "tool_execution_usd": 0.10,
        "evaluation_usd": 0.05, "human_review_usd": 0.10,
        "infrastructure_usd": 0.05, "other_usd": 0.0,
    }
    common = {
        "attempt_number": 1, "spend_usd": 1.0, "automated_checks": "passed",
        "human_review": "not_required", "cost_breakdown": breakdown,
        "cost_source_reference": "data/evidence/cost.json", "cost_source_sha256": "a" * 64,
    }
    attempt = TaskAttempt.model_validate(common)
    assert attempt.cost_breakdown.total_usd == pytest.approx(attempt.spend_usd)
    with pytest.raises(ValidationError, match="sum to spend_usd"):
        TaskAttempt.model_validate({**common, "spend_usd": 2.0})
    draft_without_source = TaskAttempt.model_validate({**common, "cost_source_reference": None, "cost_source_sha256": None})
    assert draft_without_source.cost_breakdown.total_usd == pytest.approx(1.0)
    with pytest.raises(ValidationError, match="reconciled cost breakdown"):
        TaskAttempt.model_validate({**common, "cost_breakdown": None})


def test_cost_evidence_source_must_match_the_attempt_and_reject_ambiguous_json(tmp_path):
    root = tmp_path / "repo"
    source = root / "data/evidence/cost-manifest.json"
    source.parent.mkdir(parents=True)
    component_source = root / "data/evidence/component-source.json"
    entry = {
        "task_id": "task-1", "policy": "incumbent", "attempt_number": 1,
        "spend_usd": 1.0,
        "cost_breakdown": {
            "model_inference_usd": 0.70, "tool_execution_usd": 0.10,
            "evaluation_usd": 0.05, "human_review_usd": 0.10,
            "infrastructure_usd": 0.05, "other_usd": 0.0,
        },
    }
    component_amounts = entry["cost_breakdown"]
    component_source.write_text(json.dumps({"claims_usd": component_amounts}) + "\n", encoding="utf-8")
    component_digest = hashlib.sha256(component_source.read_bytes()).hexdigest()
    entry["component_evidence"] = [
        {"component": component, "amount_usd": amount,
         "source_reference": "data/evidence/component-source.json", "source_sha256": component_digest,
         "source_json_pointer": f"/claims_usd/{component}",
         "allocation_basis": "synthetic fixture allocation"}
        for component, amount in component_amounts.items()
    ]
    expected_entry = {key: value for key, value in entry.items() if key != "component_evidence"}
    source.write_text(json.dumps({"schema_version": 3, "entries": [entry]}), encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    verified = verify_operator_evidence_reference(
        "data/evidence/cost-manifest.json", digest, root, tenant_id="tenant-a",
        expected_cost_entry=expected_entry,
    )
    assert verified["cost_evidence_checks"][0]["status"] == "verified_matches_source"
    assert verified["source_bytes_verified"] is True
    missing_pointer = json.loads(json.dumps({"schema_version": 3, "entries": [entry]}))
    del missing_pointer["entries"][0]["component_evidence"][0]["source_json_pointer"]
    with pytest.raises(ValidationError, match="source_json_pointer"):
        AttemptCostEvidenceManifest.model_validate(missing_pointer)
    duplicate_pointer = json.loads(json.dumps({"schema_version": 3, "entries": [entry]}))
    duplicate_pointer["entries"][0]["component_evidence"][1]["source_json_pointer"] = duplicate_pointer["entries"][0]["component_evidence"][0]["source_json_pointer"]
    with pytest.raises(ValidationError, match="pointers must be unique"):
        AttemptCostEvidenceManifest.model_validate(duplicate_pointer)
    source.write_text(json.dumps({"schema_version": 2, "entries": [entry]}), encoding="utf-8")
    v2 = verify_operator_evidence_reference(
        "data/evidence/cost-manifest.json", hashlib.sha256(source.read_bytes()).hexdigest(), root,
        tenant_id="tenant-a", expected_cost_entry=expected_entry,
    )
    assert v2["cost_evidence_checks"][0]["status"] == "component_values_unverified"
    assert v2["source_bytes_verified"] is False
    source.write_text(json.dumps({"schema_version": 3, "entries": [entry]}), encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    claim_mismatch = verify_operator_evidence_reference(
        "data/evidence/component-source.json", component_digest, root, tenant_id="tenant-a",
        expected_numeric_claim=("/claims_usd/model_inference_usd", 0.71),
    )
    assert claim_mismatch["status"] == "source_claim_mismatch"
    assert claim_mismatch["source_bytes_verified"] is False
    component_source.write_text('{"claims_usd":{"model_inference_usd":0.7}}\n', encoding="utf-8")
    tampered = verify_operator_evidence_reference(
        "data/evidence/cost-manifest.json", digest, root, tenant_id="tenant-a",
        expected_cost_entry=expected_entry,
    )
    assert tampered["cost_evidence_checks"][0]["status"] == "component_source_unverified"
    assert tampered["source_bytes_verified"] is False
    component_source.write_text(json.dumps({"claims_usd": component_amounts}) + "\n", encoding="utf-8")
    historical_entry = {key: value for key, value in expected_entry.items()}
    source.write_text(json.dumps({"schema_version": 1, "entries": [historical_entry]}), encoding="utf-8")
    historical = verify_operator_evidence_reference(
        "data/evidence/cost-manifest.json", hashlib.sha256(source.read_bytes()).hexdigest(), root,
        tenant_id="tenant-a", expected_cost_entry=expected_entry,
    )
    assert historical["cost_evidence_checks"][0]["status"] == "component_sources_missing"
    assert historical["source_bytes_verified"] is False

    source.write_text(json.dumps({"schema_version": 3, "entries": [entry]}), encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    mismatch = verify_operator_evidence_reference(
        "data/evidence/cost-manifest.json", digest, root, tenant_id="tenant-a",
        expected_cost_entry={**expected_entry, "cost_breakdown": {**entry["cost_breakdown"], "model_inference_usd": 0.80, "human_review_usd": 0.0}},
    )
    assert mismatch["source_bytes_verified"] is False
    assert mismatch["cost_evidence_checks"][0]["status"] == "metrics_mismatch"

    source.write_text('{"schema_version":2,"schema_version":2,"entries":[]}', encoding="utf-8")
    duplicate = verify_operator_evidence_reference(
        "data/evidence/cost-manifest.json", hashlib.sha256(source.read_bytes()).hexdigest(), root,
        tenant_id="tenant-a", expected_cost_entry=expected_entry,
    )
    assert duplicate["cost_evidence_checks"][0]["status"] == "schema_invalid"


def test_outcome_evidence_rejects_duplicate_json_properties(tmp_path):
    root = tmp_path / "repo"
    evidence = root / "data/evidence/outcome.json"
    evidence.parent.mkdir(parents=True)
    metrics = {
        name: {
            "total_spend_usd": 10.0, "submitted": 1, "accepted": 1,
            "on_time": 1, "accepted_on_time": 1, "human_interventions": 0,
        }
        for name in ("incumbent", "servingPlanner", "aetherstack")
    }
    without_outer = json.dumps({
        "eligible_task_count": 1, "policies": metrics, "evidence_status": "measured",
    })[1:]
    evidence.write_text('{"schema_version":1,"schema_version":1,' + without_outer, encoding="utf-8")
    verified = verify_operator_evidence_reference(
        "data/evidence/outcome.json", hashlib.sha256(evidence.read_bytes()).hexdigest(), root,
        tenant_id="tenant-a", observed_policy_metrics=metrics, observed_eligible_task_count=1,
    )
    assert verified["source_bytes_verified"] is True
    assert verified["metrics_reconciliation"] == "schema_invalid"


def test_private_evidence_source_reference_rejects_noncanonical_tokens(tmp_path):
    root = tmp_path / "repo"
    digest = "a" * 64
    references = (
        f"aetherstack-private://other/{digest}",
        f"aetherstack-private://sha256/{digest}?tenant=other",
        f"aetherstack-private://sha256/../{digest}",
        f"aetherstack-private://[invalid/{digest}",
    )
    for reference in references:
        result = verify_operator_evidence_reference(
            reference, digest, root, tenant_id="tenant-a",
            private_evidence_root=tmp_path / "separate-private-mount",
        )
        assert result["status"] == "unsafe_local_reference"
        assert result["source_bytes_verified"] is False

    mismatched = verify_operator_evidence_reference(
        f"aetherstack-private://sha256/{digest}", "b" * 64, root,
        tenant_id="tenant-a", private_evidence_root=tmp_path / "separate-private-mount",
    )
    assert mismatched["status"] == "hash_mismatch"
    assert mismatched["source_bytes_verified"] is False


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        ("missing", "missing_or_not_a_file"),
        ("oversized", "source_too_large"),
        ("unreadable", "unreadable_source"),
    ],
)
def test_current_outcome_reverification_fails_closed_for_unavailable_sources(
    tmp_path, monkeypatch, failure, expected_status,
):
    root = tmp_path / "repo"
    evidence = root / "data/evidence/outcome.json"
    evidence.parent.mkdir(parents=True)
    source_bytes = b'{"fixture":"pinned"}\n'
    evidence.write_bytes(source_bytes)
    digest = hashlib.sha256(source_bytes).hexdigest()
    details = {
        "status": "implemented", "result": "confirmed", "summary": "synthetic read test",
        "evidence_reference": "data/evidence/outcome.json", "evidence_sha256": digest,
    }

    if failure == "missing":
        evidence.unlink()
    elif failure == "oversized":
        monkeypatch.setattr(decision_records_module, "MAX_SOURCE_BYTES", len(source_bytes) - 1)
    else:
        real_hash = decision_records_module.hash_file_no_follow

        def reject_outcome(path, *args, **kwargs):
            if Path(path) == evidence:
                raise OSError("synthetic read denial")
            return real_hash(path, *args, **kwargs)

        monkeypatch.setattr(decision_records_module, "hash_file_no_follow", reject_outcome)

    store = DecisionRecordStore(tmp_path / "records.sqlite3", root)
    current = store._current_outcome_event_details(details, {}, None, "tenant-a")
    assert current["evidence_verification"]["status"] == expected_status
    assert current["evidence_verification"]["source_bytes_verified"] is False


def test_matched_block_source_claim_rejects_boolean_counts(tmp_path):
    root = tmp_path / "repo"
    source = root / "data/evidence/block-metrics.json"
    source.parent.mkdir(parents=True)
    source.write_text('{"block":{"submitted":true}}\n', encoding="utf-8")
    result = verify_operator_evidence_reference(
        "data/evidence/block-metrics.json", hashlib.sha256(source.read_bytes()).hexdigest(), root,
        tenant_id="tenant-a", expected_json_claim=("/block", {"submitted": 1}),
    )
    assert result["status"] == "source_claim_mismatch"
    assert result["source_bytes_verified"] is False


def test_unverified_source_bytes_block_every_decision_gate(tmp_path):
    source_root = tmp_path / "repo"
    evidence_root = source_root / "data/evidence"
    evidence_root.mkdir(parents=True)
    task_source = evidence_root / "task-source.json"
    task_bytes = b'{"fixture":"source-pinned synthetic task"}\n'
    task_source.write_bytes(task_bytes)
    task_digest = hashlib.sha256(task_bytes).hexdigest()
    cost_reference = "data/evidence/cost-manifest.json"
    spend_per_task = {"incumbent": 5.0, "servingPlanner": 8.0, "aetherstack": 10.0}
    cost_breakdown = lambda amount: {
        "model_inference_usd": amount, "tool_execution_usd": 0.0,
        "evaluation_usd": 0.0, "human_review_usd": 0.0,
        "infrastructure_usd": 0.0, "other_usd": 0.0,
    }
    task_records = []
    cost_entries = []
    matched_blocks = []
    for block_index in range(2):
        block_id = f"verified-block-{block_index}"
        block_policies = {}
        for policy_name, spend in spend_per_task.items():
            block_policies[policy_name] = {
                "total_spend_usd": spend * 2, "submitted": 2, "accepted": 2,
                "on_time": 2, "accepted_on_time": 2, "human_interventions": 0,
            }
        matched_blocks.append({
            "block_id": block_id, "eligible_tasks": 2,
            "source_reference": "data/evidence/task-source.json", "source_sha256": task_digest,
            "policies": block_policies,
        })
        for task_index in range(2):
            task_id = f"source-gate-task-{block_index}-{task_index}"
            task_policies = {}
            for policy_name, spend in spend_per_task.items():
                breakdown = cost_breakdown(spend)
                cost_entries.append({
                    "task_id": task_id, "policy": policy_name, "attempt_number": 1,
                    "spend_usd": spend, "cost_breakdown": breakdown,
                    "component_evidence": [
                        {"component": component, "amount_usd": amount,
                         "source_reference": "data/evidence/task-source.json", "source_sha256": task_digest,
                         "allocation_basis": "synthetic fixture per-task allocation"}
                        for component, amount in breakdown.items()
                    ],
                })
                task_policies[policy_name] = {
                    "submitted": True, "accepted": True, "on_time": True,
                    "review_required": True, "human_interventions": 0,
                    "attempts": [{
                        "attempt_number": 1, "spend_usd": spend,
                        "cost_breakdown": breakdown,
                        "cost_source_reference": cost_reference,
                        "automated_checks": "passed", "human_review": "accepted",
                        "patch_reference": "data/evidence/task-source.json", "patch_sha256": task_digest,
                        "review_reference": "data/evidence/task-source.json", "review_sha256": task_digest,
                    }],
                }
            task_records.append({
                "task_id": task_id, "block_id": block_id,
                "task_reference": "data/evidence/task-source.json", "task_sha256": task_digest,
                "policies": task_policies,
            })
    _pin_matched_block_metrics(source_root, matched_blocks, "data/evidence/matched-block-metrics.json")
    _pin_cost_component_claims(source_root, cost_entries, "data/evidence/cost-component-claims.json")
    cost_manifest = evidence_root / "cost-manifest.json"
    cost_manifest.write_text(json.dumps({"schema_version": 3, "entries": cost_entries}), encoding="utf-8")
    cost_digest = hashlib.sha256(cost_manifest.read_bytes()).hexdigest()
    for task in task_records:
        for policy in task["policies"].values():
            for attempt in policy["attempts"]:
                attempt["cost_source_sha256"] = cost_digest

    body = DecisionRecordCreate(
        evidence_status="measured", workload="source gate synthetic cohort",
        acceptance_rule="all patches pass automated checks and review",
        deadline_rule="fixed per-task deadline",
        reversal_condition="retain incumbent if any source or decision gate fails",
        eligible_task_count=4, minimum_reduction_pct=15,
        minimum_acceptance_rate_pct=100, minimum_deadline_rate_pct=100,
        acceptance_noninferiority_margin_pct=0, deadline_noninferiority_margin_pct=0,
        bootstrap_seed=290, planned_matched_block_count=2,
        policies={name: {
            "total_spend_usd": spend * 4, "submitted": 4, "accepted": 4,
            "on_time": 4, "accepted_on_time": 4, "human_interventions": 0,
        } for name, spend in spend_per_task.items()},
        matched_blocks=matched_blocks, task_records=task_records,
    )

    valid = ranked_record(body, source_root)
    assert valid["comparison"]["source_integrity"]["source_bytes_verified"] is True
    assert valid["comparison"]["source_integrity"]["matched_block_metrics_verified"] is True
    assert valid["comparison"]["registered_decision_gates"]["incumbent"]["clear"] is True

    block_metrics_path = source_root / "data/evidence/matched-block-metrics.json"
    changed_metrics = json.loads(block_metrics_path.read_text(encoding="utf-8"))
    changed_metrics["blocks"][0]["policies"]["incumbent"]["total_spend_usd"] += 0.25
    block_metrics_path.write_text(json.dumps(changed_metrics), encoding="utf-8")
    changed_block_digest = hashlib.sha256(block_metrics_path.read_bytes()).hexdigest()
    changed_body = body.model_copy(update={
        "matched_blocks": [block.model_copy(update={"source_sha256": changed_block_digest})
                           for block in body.matched_blocks],
    })
    block_mismatch = ranked_record(changed_body, source_root)
    assert block_mismatch["comparison"]["source_integrity"]["matched_block_metrics_verified"] is False
    assert block_mismatch["comparison"]["source_integrity"]["matched_block_checks"][0]["status"] == "source_claim_mismatch"
    assert block_mismatch["comparison"]["source_integrity"]["source_bytes_verified"] is False

    task_source.write_bytes(task_bytes + b"tampered\n")
    invalid = ranked_record(body, source_root)
    assert invalid["comparison"]["source_integrity"]["source_bytes_verified"] is False
    assert invalid["comparison"]["absolute_quality_feasibility"]["incumbent"]["status"] == "unverified"
    assert invalid["comparison"]["lowest_cost_absolute_feasible_policy"] is None
    for gate in invalid["comparison"]["registered_decision_gates"].values():
        assert gate["source_integrity_clear"] is False
        assert gate["clear"] is False
        assert any("source bytes must verify" in blocker for blocker in gate["blockers"])

    store = DecisionRecordStore(tmp_path / "decisions.sqlite3", source_root)
    registration = DecisionPreregistrationCreate(
        schema_version=2, workload=body.workload, acceptance_rule=body.acceptance_rule,
        deadline_rule=body.deadline_rule, reversal_condition=body.reversal_condition,
        eligible_task_count=body.eligible_task_count,
        minimum_reduction_pct=body.minimum_reduction_pct,
        minimum_acceptance_rate_pct=body.minimum_acceptance_rate_pct,
        minimum_deadline_rate_pct=body.minimum_deadline_rate_pct,
        acceptance_noninferiority_margin_pct=body.acceptance_noninferiority_margin_pct,
        deadline_noninferiority_margin_pct=body.deadline_noninferiority_margin_pct,
        bootstrap_seed=body.bootstrap_seed, planned_matched_block_count=body.planned_matched_block_count,
        predicted_policy="defer", prediction_rationale="Defer until verified evidence clears the gates.",
        initial_operator_choice="retain_incumbent",
    )
    registered = store.create_preregistration(registration, tenant_id="tenant-a", actor_sub="operator-a")
    saved = store.create(
        body.model_copy(update={"preregistration_id": registered["id"]}),
        tenant_id="tenant-a", actor_sub="operator-a",
    )
    assert saved["prediction_assessment"]["prediction_check_eligible"] is False
    assert saved["prediction_assessment"]["status"] == "inconclusive"
    assert saved["prediction_assessment"]["diagnostic_status"] == "aligned"
    store.append_operator_event(
        saved["id"], tenant_id="tenant-a", actor_sub="operator-a",
        action="decision_record.operator_decision",
        details={"choice": "defer", "rationale": "Wait for source-verified evidence."},
    )
    report = store.feedback_report(tenant_id="tenant-a", actor_sub="operator-a")
    feedback = report["groups"][0]
    assert feedback["operator_choice_vs_prediction"] == {
        "followed_prediction": 0, "chose_other": 0,
        "prediction_ineligible": 1, "no_preregistration": 0,
    }
    assert feedback["operator_choice_vs_initial_plan"]["changed_to_prediction"] == 0
    assert feedback["operator_choice_vs_initial_plan"]["changed_elsewhere"] == 1


def decision_body() -> DecisionRecordCreate:
    outcomes = {
        "total_spend_usd": 12.0,
        "submitted": 2,
        "accepted": 1,
        "on_time": 1,
        "accepted_on_time": 1,
        "human_interventions": 0,
    }
    return DecisionRecordCreate(
        evidence_status="measured",
        workload="two fixed repair tasks",
        acceptance_rule="tests and human review",
        deadline_rule="60 seconds",
        reversal_condition="retain incumbent if cost interval crosses zero",
        eligible_task_count=2, minimum_reduction_pct=15.0,
        minimum_acceptance_rate_pct=50.0, minimum_deadline_rate_pct=50.0,
        acceptance_noninferiority_margin_pct=5.0, deadline_noninferiority_margin_pct=5.0,
        policies={
            "incumbent": outcomes,
            "servingPlanner": outcomes,
            "aetherstack": outcomes,
        },
    )


def test_synthetic_decision_status_requires_synthetic_origin():
    payload = decision_body().model_dump(mode="json")
    payload["evidence_status"] = "synthetic"
    with pytest.raises(ValidationError, match="synthetic evidence status requires a synthetic evidence origin"):
        DecisionRecordCreate.model_validate(payload)
    payload["evidence_origin"] = "synthetic"
    assert DecisionRecordCreate.model_validate(payload).evidence_status == "synthetic"


def _public_source_binding_with_signed_rights(tmp_path, *, decision="permitted"):
    from scripts.source_evidence_contract import build_receipt
    from scripts.source_evidence_rights_decision import create_decision, sign_decision

    evidence_root = tmp_path / "data/evidence"
    evidence_root.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    content = b"public source with a separately signed evaluation-use decision\n"
    receipt = build_receipt(metadata={
        "evidence_id": "public-rights-fixture",
        "source_reference": "https://example.invalid/source-fixture",
        "source_class": "public",
        "retrieved_at": now.isoformat(),
        "retrieved_by": "synthetic-test",
        "retrieval_method": "manual_export",
        "inspection_scope": "complete_source_read",
        "data_rights": {
            "status": "pending", "authorized_uses": [],
            "basis_reference": None, "decision_owner": None,
            "decided_at": None, "authority_sha256": None,
        },
    }, content=content, now=now)
    receipt_bytes = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode()
    (evidence_root / "rights-source-receipt.json").write_bytes(receipt_bytes)
    content_path = evidence_root / "rights-source-content.bin"
    content_path.write_bytes(content)

    key = Ed25519PrivateKey.generate()
    private_key_path = tmp_path / "test-rights-private.pem"
    private_key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    public_key_path = evidence_root / "rights-public-key.pem"
    public_key_path.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    key_id = hashlib.sha256(key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    issued = now.replace(microsecond=0)
    trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-public-rights-policy",
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{
            "key_id": key_id, "owner": "synthetic rights approver",
            "allowed_artifacts": ["source_evidence_rights_decision"],
            "valid_from": issued.isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False,
        }],
    }
    trust_path = evidence_root / "rights-trust-manifests" / "rights-trust-manifest.json"
    trust_path.parent.mkdir(parents=True, exist_ok=True)
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    trust_digest = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    rights = create_decision(
        decision_id="public-use-fixture", decision_owner="synthetic rights approver",
        basis_reference="synthetic://rights-basis/public-fixture",
        source_evidence_receipt_sha256=receipt["receipt_sha256"],
        content_sha256=receipt["content_sha256"], requested_use="public_evaluation",
        decision=decision, valid_for_seconds=1800, now=now,
    )
    decision_path = evidence_root / "rights-decision.json"
    decision_path.write_text(json.dumps(rights), encoding="utf-8")
    signature = sign_decision(decision_path=decision_path, private_key_path=private_key_path)
    signature_path = evidence_root / "rights-signature.json"
    signature_path.write_text(json.dumps(signature), encoding="utf-8")

    def pin(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    binding = SourceEvidenceBinding(
        receipt_reference="data/evidence/rights-source-receipt.json",
        receipt_file_sha256=pin(evidence_root / "rights-source-receipt.json"),
        content_reference="data/evidence/rights-source-content.bin",
        content_sha256=pin(content_path), required_use="public_evaluation",
        rights_proof={
            "decision_reference": "data/evidence/rights-decision.json",
            "decision_file_sha256": pin(decision_path),
            "signature_reference": "data/evidence/rights-signature.json",
            "signature_file_sha256": pin(signature_path),
            "public_key_reference": "data/evidence/rights-public-key.pem",
            "public_key_file_sha256": pin(public_key_path),
            "trust_manifest_reference": trust_path.relative_to(tmp_path).as_posix(),
            "trust_manifest_sha256": trust_digest,
        },
    )
    return binding


def test_saved_decision_source_evidence_binding_revalidates_receipt_and_content(tmp_path):
    from scripts.source_evidence_contract import build_receipt

    evidence_root = tmp_path / "data/evidence"
    evidence_root.mkdir(parents=True)
    content = b"synthetic decision provenance fixture\n"
    receipt = build_receipt(metadata={
        "evidence_id": "synthetic-decision-source",
        "source_reference": "synthetic://decision/source-1",
        "source_class": "synthetic",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "retrieved_by": "synthetic-test",
        "retrieval_method": "synthetic_fixture",
        "inspection_scope": "complete_source_read",
        "data_rights": {
            "status": "not_applicable_synthetic",
            "authorized_uses": ["synthetic_validation"],
            "basis_reference": None, "decision_owner": None,
            "decided_at": None, "authority_sha256": None,
        },
    }, content=content)
    receipt_path = evidence_root / "source-evidence-receipt.json"
    receipt_bytes = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode()
    receipt_path.write_bytes(receipt_bytes)
    content_path = evidence_root / "source-evidence-content.bin"
    content_path.write_bytes(content)
    binding = SourceEvidenceBinding(
        receipt_reference="data/evidence/source-evidence-receipt.json",
        receipt_file_sha256=hashlib.sha256(receipt_bytes).hexdigest(),
        content_reference="data/evidence/source-evidence-content.bin",
        content_sha256=hashlib.sha256(content).hexdigest(),
        required_use="synthetic_validation",
    )
    body = decision_body().model_copy(update={"source_evidence_bindings": [binding]})

    verified = verify_source_references(body, tmp_path, tenant_id="tenant-a")
    assert verified["source_bytes_verified"] is True
    assert verified["source_evidence_checks"][0]["status"] == "verified"
    assert verified["source_evidence_checks"][0]["receipt_sha256"] == receipt["receipt_sha256"]
    assert verified["source_evidence_checks"][0]["data_rights_cryptographically_verified"] is False
    assert verified["source_evidence_checks"][0]["held_out_execution_authorized"] is False

    store = DecisionRecordStore(tmp_path / "records.sqlite3", tmp_path)
    saved = store.create(body, tenant_id="tenant-a", actor_sub="operator-a")
    refreshed_record = store.get(saved["id"], tenant_id="tenant-a", actor_sub="operator-a")
    assert refreshed_record["comparison"]["source_integrity"]["source_evidence_checks"][0]["status"] == "verified"
    packet = store.decision_review_packet(saved["id"], tenant_id="tenant-a", actor_sub="operator-a")
    assert packet["record"]["source_evidence_bindings"][0]["receipt_reference"] == binding.receipt_reference
    content_path.write_bytes(content + b"tampered")
    refreshed = verify_source_references(body, tmp_path, tenant_id="tenant-a")
    assert refreshed["source_bytes_verified"] is False
    assert refreshed["source_evidence_checks"][0]["status"] == "source_evidence_unverified"
    after_drift = store.get(saved["id"], tenant_id="tenant-a", actor_sub="operator-a")
    assert after_drift["comparison"]["source_integrity"]["source_bytes_verified"] is False


def test_saved_source_binding_revalidates_signed_rights_and_rejects_denial(tmp_path):
    binding = _public_source_binding_with_signed_rights(tmp_path)
    body = decision_body().model_copy(update={"source_evidence_bindings": [binding]})
    source_check = verify_source_references(body, tmp_path, tenant_id="tenant-a")
    assert source_check["source_bytes_verified"] is True
    report = source_check["source_evidence_checks"][0]
    assert report["rights_decision_signature_verified"] is True
    assert report["use_permitted_by_verified_decision"] is True
    assert report["data_rights_cryptographically_verified"] is True
    assert report["private_workload_eligible"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["production_access_granted"] is False

    store = DecisionRecordStore(tmp_path / "records.sqlite3", tmp_path)
    with pytest.raises(ValueError, match="source_evidence_rights_trust_pin_requires_policy_owner_role"):
        store.record_source_evidence_rights_trust_manifest_pin(
            SourceEvidenceRightsTrustPinUpdate(
                action="approve", manifest_reference=binding.rights_proof.trust_manifest_reference,
                manifest_sha256=binding.rights_proof.trust_manifest_sha256,
                justification="Synthetic fixture only.",
            ), tenant_id="tenant-a", actor_sub="operator-a", authorization_role="local_synthetic",
        )
    pin = store.record_source_evidence_rights_trust_manifest_pin(
        SourceEvidenceRightsTrustPinUpdate(
            action="approve", manifest_reference=binding.rights_proof.trust_manifest_reference,
            manifest_sha256=binding.rights_proof.trust_manifest_sha256,
            justification="Synthetic integration-test policy owner approval.",
        ), tenant_id="tenant-a", actor_sub="rights-owner-a",
        authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
    )
    assert pin["status"] == "active"
    assert pin["manifest_sha256"] == binding.rights_proof.trust_manifest_sha256
    current_pin = store.source_evidence_rights_trust_manifest_pin(tenant_id="tenant-a")
    assert current_pin["audit_chain_integrity"] == "verified"
    assert current_pin["audit_chain_head_sequence"] >= current_pin["audit_id"]
    assert current_pin["external_rollback_protection"] == "not_verified"
    other_tenant_pin = store.source_evidence_rights_trust_manifest_pin(tenant_id="tenant-b")
    assert other_tenant_pin["status"] == "not_configured"
    assert other_tenant_pin["audit_chain_integrity"] == "verified"
    assert other_tenant_pin["external_rollback_protection"] == "not_verified"
    saved = store.create(body, tenant_id="tenant-a", actor_sub="operator-a")
    review = store.decision_review_packet(saved["id"], tenant_id="tenant-a", actor_sub="operator-a")
    assert review["record"]["comparison"]["source_integrity"]["source_evidence_checks"][0][
        "rights_decision_signature_verified"
    ] is True
    with pytest.raises(ValueError, match="source_evidence_rights_trust_pin_stale_predecessor"):
        store.record_source_evidence_rights_trust_manifest_pin(
            SourceEvidenceRightsTrustPinUpdate(
                action="approve", manifest_reference=binding.rights_proof.trust_manifest_reference,
                manifest_sha256=binding.rights_proof.trust_manifest_sha256,
                justification="Stale replay must fail.",
            ), tenant_id="tenant-a", actor_sub="rights-owner-a",
            authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
        )
    revoked = store.record_source_evidence_rights_trust_manifest_pin(
        SourceEvidenceRightsTrustPinUpdate(
            action="revoke", manifest_reference=binding.rights_proof.trust_manifest_reference,
            manifest_sha256=binding.rights_proof.trust_manifest_sha256,
            supersedes_manifest_sha256=binding.rights_proof.trust_manifest_sha256,
            justification="Revoke the synthetic pin during the regression test.",
        ), tenant_id="tenant-a", actor_sub="rights-owner-a",
        authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
    )
    assert revoked["status"] == "revoked"
    assert store.get(saved["id"], tenant_id="tenant-a", actor_sub="operator-a")[
        "comparison"]["source_integrity"]["source_bytes_verified"
    ] is False
    reapproved = store.record_source_evidence_rights_trust_manifest_pin(
        SourceEvidenceRightsTrustPinUpdate(
            action="approve", manifest_reference=binding.rights_proof.trust_manifest_reference,
            manifest_sha256=binding.rights_proof.trust_manifest_sha256,
            supersedes_manifest_sha256=binding.rights_proof.trust_manifest_sha256,
            justification="Reapprove after the explicit test revocation.",
        ), tenant_id="tenant-a", actor_sub="rights-owner-a",
        authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
    )
    assert reapproved["status"] == "active"
    (tmp_path / binding.rights_proof.trust_manifest_reference).write_text("{}", encoding="utf-8")
    refreshed = store.get(saved["id"], tenant_id="tenant-a", actor_sub="operator-a")
    assert refreshed["comparison"]["source_integrity"]["source_bytes_verified"] is False

    denied_root = tmp_path / "denied"
    denied_binding = _public_source_binding_with_signed_rights(denied_root, decision="denied")
    denied = verify_source_references(
        decision_body().model_copy(update={"source_evidence_bindings": [denied_binding]}),
        denied_root, tenant_id="tenant-a",
    )
    assert denied["source_bytes_verified"] is False
    assert denied["source_evidence_checks"][0]["status"] == "rights_decision_denied"
    assert denied["source_evidence_checks"][0]["data_rights_cryptographically_verified"] is True
    assert denied["source_evidence_checks"][0]["held_out_execution_authorized"] is False


def test_operator_checkpoint_must_cover_current_tenant_rights_pin(tmp_path):
    from scripts.audit_checkpoint import create_checkpoint
    from scripts.verify_source_evidence_rights_pin_checkpoint import (
        verify_source_evidence_rights_pin_checkpoint,
    )

    binding = _public_source_binding_with_signed_rights(tmp_path)
    database = tmp_path / "records.sqlite3"
    store = DecisionRecordStore(database, tmp_path)
    approve = SourceEvidenceRightsTrustPinUpdate(
        action="approve", manifest_reference=binding.rights_proof.trust_manifest_reference,
        manifest_sha256=binding.rights_proof.trust_manifest_sha256,
        justification="Synthetic rights-pin checkpoint fixture.",
    )
    store.record_source_evidence_rights_trust_manifest_pin(
        approve, tenant_id="tenant-a", actor_sub="rights-owner-a",
        authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
    )
    key = tmp_path / "operator-audit.key"
    key.write_bytes(b"synthetic operator-held HMAC key for test only")
    key.chmod(0o600)
    checkpoint = tmp_path / "operator-checkpoints" / "rights-pin-1.json"
    checkpoint.parent.mkdir()
    create_checkpoint(database, checkpoint, key)

    anchored = verify_source_evidence_rights_pin_checkpoint(database, checkpoint, key, "tenant-a")
    assert anchored["tenant_pin_status"] == "active"
    assert anchored["tenant_pin_checkpoint_status"] == "verified_current"
    assert anchored["checkpoint_covers_current_tenant_pin"] is True
    assert anchored["external_rollback_protection"] == "not_independently_verified"
    assert anchored["checkpoint_key_custody_independently_verified"] is False
    assert anchored["current_signer_validity_checked"] is False
    assert anchored["production_access_granted"] is False

    store.record_source_evidence_rights_trust_manifest_pin(
        SourceEvidenceRightsTrustPinUpdate(
            action="revoke", manifest_reference=binding.rights_proof.trust_manifest_reference,
            manifest_sha256=binding.rights_proof.trust_manifest_sha256,
            supersedes_manifest_sha256=binding.rights_proof.trust_manifest_sha256,
            justification="Advance pin history to prove old checkpoints go stale.",
        ), tenant_id="tenant-a", actor_sub="rights-owner-a",
        authorization_role=SOURCE_RIGHTS_TRUST_PIN_ROLE,
    )
    stale = verify_source_evidence_rights_pin_checkpoint(database, checkpoint, key, "tenant-a")
    assert stale["tenant_pin_status"] == "revoked"
    assert stale["tenant_pin_checkpoint_status"] == "checkpoint_behind_current_pin"
    assert stale["external_rollback_protection"] == "not_verified"


def test_single_matched_block_does_not_claim_bootstrap_uncertainty(tmp_path):
    source_root = tmp_path / "repository"
    source = source_root / "data/evidence/block.json"
    source.parent.mkdir(parents=True)
    source.write_text('{"block":"one independent block"}', encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    outcomes = {
        "total_spend_usd": 12.0, "submitted": 2, "accepted": 1,
        "on_time": 1, "accepted_on_time": 1, "human_interventions": 0,
    }
    one_block = [{
        "block_id": "only-block", "eligible_tasks": 2,
        "source_reference": "data/evidence/block.json", "source_sha256": digest,
        "policies": {name: outcomes for name in ("incumbent", "servingPlanner", "aetherstack")},
    }]
    _pin_matched_block_metrics(source_root, one_block, "data/evidence/matched-block-metrics.json")
    body = DecisionRecordCreate(
        evidence_status="measured", workload="single block fixture",
        acceptance_rule="automated checks and review", deadline_rule="60 seconds",
        reversal_condition="retain incumbent if the interval includes zero",
        eligible_task_count=2, minimum_reduction_pct=15.0,
        minimum_acceptance_rate_pct=50.0, minimum_deadline_rate_pct=50.0,
        acceptance_noninferiority_margin_pct=5.0, deadline_noninferiority_margin_pct=5.0,
        policies={name: outcomes for name in ("incumbent", "servingPlanner", "aetherstack")},
        matched_blocks=one_block,
    )

    result = ranked_record(body, source_root)
    uncertainty = result["comparison"]["uncertainty"]

    assert uncertainty["block_count"] == 1
    assert uncertainty["interval_status"] == "not_estimated_requires_multiple_independent_blocks"
    assert uncertainty["comparisons"]["aetherstack"]["paired_block_bootstrap_95_pct"] is None
    assert result["comparison"]["absolute_quality_feasibility"]["aetherstack"]["status"] == "inconclusive"
    assert result["comparison"]["next_measurement"]["status"] == "blocked"
    assert result["comparison"]["next_measurement"]["action"] == "complete_task_ledger"
    guidance = _next_measurement_guidance(
        body,
        source_integrity={"status": "verified", "source_bytes_verified": True},
        uncertainty=uncertainty,
        absolute_feasibility=result["comparison"]["absolute_quality_feasibility"],
        decision_gates=result["comparison"]["registered_decision_gates"],
        task_ledger_clear=True,
        cost_ledger_clear=True,
    )
    assert guidance["status"] == "insufficient_independent_blocks"
    assert guidance["action"] == "follow_frozen_stopping_rule"


def test_bootstrap_random_stream_uses_preregistered_seed_not_observed_metrics(monkeypatch):
    outcomes = {"total_spend_usd": 6.0, "submitted": 1, "accepted": 1,
                "on_time": 1, "accepted_on_time": 1, "human_interventions": 0}
    blocks = [MatchedBlock(block_id=f"seed-block-{index}", eligible_tasks=1,
        source_reference=f"data/evidence/block-{index}.json", source_sha256="a" * 64,
        policies={arm: outcomes for arm in ("incumbent", "servingPlanner", "aetherstack")})
        for index in range(2)]
    body = decision_body().model_copy(update={"bootstrap_seed": 431, "matched_blocks": blocks})
    observed_seeds = []
    real_random = decision_records_module.random.Random

    def capture_seed(seed):
        observed_seeds.append(seed)
        return real_random(seed)

    monkeypatch.setattr(decision_records_module.random, "Random", capture_seed)
    integrity = {"source_bytes_verified": False}
    costs = {arm: 12.0 for arm in ("incumbent", "servingPlanner", "aetherstack")}
    _paired_block_bootstrap(body, costs, integrity)

    changed = blocks[1].model_dump(mode="python")
    changed["policies"]["aetherstack"]["total_spend_usd"] = 9.0
    changed_blocks = [blocks[0], MatchedBlock.model_validate(changed)]
    changed_body = body.model_copy(update={"matched_blocks": changed_blocks})
    _paired_block_bootstrap(changed_body, costs, integrity)
    assert observed_seeds == [431, 431]


def test_registered_block_count_holds_decision_gates_until_complete(tmp_path):
    source_root = tmp_path / "repository"
    source = source_root / "data/evidence/block.json"
    source.parent.mkdir(parents=True)
    source.write_text('{"block":"one of two planned blocks"}', encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    outcomes = {
        "total_spend_usd": 12.0, "submitted": 2, "accepted": 1,
        "on_time": 1, "accepted_on_time": 1, "human_interventions": 0,
    }
    registration = DecisionPreregistrationCreate(
        workload="two fixed repair tasks", acceptance_rule="tests and human review",
        deadline_rule="60 seconds", reversal_condition="retain incumbent if cost interval crosses zero",
        eligible_task_count=2, minimum_reduction_pct=15,
        minimum_acceptance_rate_pct=50, minimum_deadline_rate_pct=50,
        acceptance_noninferiority_margin_pct=5, deadline_noninferiority_margin_pct=5,
        bootstrap_seed=290, planned_matched_block_count=2, predicted_policy="defer",
        prediction_rationale="synthetic gate validation",
    )
    store = DecisionRecordStore(tmp_path / "records.sqlite3", source_root)
    registered = store.create_preregistration(registration, tenant_id="tenant-a", actor_sub="operator-a")
    incomplete_blocks = [{
        "block_id": "block-1", "eligible_tasks": 2,
        "source_reference": "data/evidence/block.json", "source_sha256": digest,
        "policies": {name: outcomes for name in ("incumbent", "servingPlanner", "aetherstack")},
    }]
    _pin_matched_block_metrics(source_root, incomplete_blocks, "data/evidence/matched-block-metrics.json")
    body = DecisionRecordCreate(**{
        **decision_body().model_dump(), "preregistration_id": registered["id"],
        "planned_matched_block_count": 2,
        "matched_blocks": incomplete_blocks,
    })
    result = store.create(body, tenant_id="tenant-a", actor_sub="operator-a")
    gates = result["comparison"]["registered_decision_gates"]
    assert all(gate["clear"] is False for gate in gates.values())
    assert all(gate["matched_block_count_matches_plan"] is False for gate in gates.values())
    assert result["prediction_assessment"]["planned_matched_blocks_complete"] is False
    assert result["prediction_assessment"]["prediction_check_eligible"] is False
    assert result["comparison"]["next_measurement"]["action"] == "complete_registered_sample"

    with pytest.raises(ValueError, match="planned_matched_block_count must match"):
        store.create(body.model_copy(update={"planned_matched_block_count": 3}),
                     tenant_id="tenant-a", actor_sub="operator-a")


def test_v3_preregistration_pins_all_three_policy_configuration_sources(tmp_path):
    configurations = {}
    for arm, filename in (("incumbent", "incumbent.json"), ("servingPlanner", "serving-planner.json"),
                          ("aetherstack", "aetherstack.json")):
        path = ROOT / "app/backend/tests/fixtures/arm-configs" / filename
        configurations[arm] = {
            "source_reference": f"app/backend/tests/fixtures/arm-configs/{filename}",
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    registration = DecisionPreregistrationCreate(
        schema_version=3, workload="two fixed repair tasks", acceptance_rule="tests and human review",
        deadline_rule="60 seconds", reversal_condition="retain incumbent if cost interval crosses zero",
        eligible_task_count=2, minimum_reduction_pct=15,
        minimum_acceptance_rate_pct=50, minimum_deadline_rate_pct=50,
        acceptance_noninferiority_margin_pct=5, deadline_noninferiority_margin_pct=5,
        bootstrap_seed=290, planned_matched_block_count=2, policy_configurations=configurations,
        predicted_policy="defer", prediction_rationale="synthetic source pin",
        initial_operator_choice="defer",
    )
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)
    registered = store.create_preregistration(registration, tenant_id="tenant-a", actor_sub="operator-a")
    body = DecisionRecordCreate.model_validate({**decision_body().model_dump(mode="json"),
        "preregistration_id": registered["id"], "planned_matched_block_count": 2,
        "policy_configurations": configurations,
    })
    saved = store.create(body, tenant_id="tenant-a", actor_sub="operator-a")
    assert saved["prediction_assessment"]["policy_configurations_match_preregistration"] is True
    assert saved["comparison"]["source_integrity"]["source_bytes_verified"] is False
    assert saved["comparison"]["source_integrity"]["matched_block_metrics_verified"] is False

    changed = {**configurations, "aetherstack": configurations["incumbent"]}
    with pytest.raises(ValueError, match="policy_configurations must match"):
        store.create(DecisionRecordCreate.model_validate({**body.model_dump(mode="json"), "policy_configurations": changed}),
                     tenant_id="tenant-a", actor_sub="operator-a")


def test_v4_preregistration_pins_policy_ids_and_versions_without_changing_v3(tmp_path):
    configurations = {}
    for index, (arm, filename) in enumerate((
        ("incumbent", "incumbent.json"),
        ("servingPlanner", "serving-planner.json"),
        ("aetherstack", "aetherstack.json"),
    ), 1):
        path = ROOT / "app/backend/tests/fixtures/arm-configs" / filename
        configurations[arm] = {
            "source_reference": f"app/backend/tests/fixtures/arm-configs/{filename}",
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "policy_id": f"registered-{arm}",
            "version": f"v{index}",
        }
    registration = DecisionPreregistrationCreate(
        schema_version=4, workload="two fixed repair tasks", acceptance_rule="tests and human review",
        deadline_rule="60 seconds", reversal_condition="retain incumbent if cost interval crosses zero",
        eligible_task_count=2, minimum_reduction_pct=15,
        minimum_acceptance_rate_pct=50, minimum_deadline_rate_pct=50,
        acceptance_noninferiority_margin_pct=5, deadline_noninferiority_margin_pct=5,
        bootstrap_seed=290, planned_matched_block_count=2, policy_configurations=configurations,
        predicted_policy="defer", prediction_rationale="synthetic v4 source pin",
        initial_operator_choice="defer",
    )
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)

    saved = store.create_preregistration(registration, tenant_id="tenant-v4", actor_sub="operator-v4")

    assert saved["schema_version"] == 4
    assert saved["policy_configurations"] == configurations
    assert all(config["policy_id"].startswith("registered-") and config["version"].startswith("v")
               for config in saved["policy_configurations"].values())


def test_v3_preregistration_rejects_unverified_policy_configuration(tmp_path):
    configurations = {name: {"source_reference": "app/backend/tests/fixtures/arm-configs/missing.json",
                             "source_sha256": "0" * 64}
                      for name in ("incumbent", "servingPlanner", "aetherstack")}
    registration = DecisionPreregistrationCreate(
        schema_version=3, workload="fixture", acceptance_rule="tests", deadline_rule="fixed",
        reversal_condition="retain incumbent", eligible_task_count=2, minimum_reduction_pct=10,
        minimum_acceptance_rate_pct=50, minimum_deadline_rate_pct=50,
        acceptance_noninferiority_margin_pct=5, deadline_noninferiority_margin_pct=5,
        bootstrap_seed=290, planned_matched_block_count=2, policy_configurations=configurations,
        predicted_policy="defer", prediction_rationale="fixture",
    )
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)
    with pytest.raises(ValueError, match="incumbent policy configuration source bytes could not be verified"):
        store.create_preregistration(registration, tenant_id="tenant-a", actor_sub="operator-a")


def test_v3_freeze_and_registration_bind_configuration_manifest_end_to_end(tmp_path):
    configurations = {}
    for arm, filename in (("incumbent", "incumbent.json"), ("servingPlanner", "serving-planner.json"),
                          ("aetherstack", "aetherstack.json")):
        path = ROOT / "app/backend/tests/fixtures/arm-configs" / filename
        configurations[arm] = {
            "source_reference": f"app/backend/tests/fixtures/arm-configs/{filename}",
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    payload = {
        "schema_version": 3, "workload": "two fixed repair tasks",
        "acceptance_rule": "tests and human review", "deadline_rule": "60 seconds",
        "reversal_condition": "retain incumbent if cost interval crosses zero", "eligible_task_count": 2,
        "minimum_reduction_pct": 15.0, "minimum_acceptance_rate_pct": 50.0,
        "minimum_deadline_rate_pct": 50.0, "acceptance_noninferiority_margin_pct": 5.0,
        "deadline_noninferiority_margin_pct": 5.0, "bootstrap_seed": 290,
        "planned_matched_block_count": 2, "policy_configurations": configurations,
        "predicted_policy": "defer", "prediction_rationale": "synthetic source pin",
        "initial_operator_choice": "defer",
    }
    registration_root = tmp_path / "registrations"
    frozen = freeze_test_protocol(tmp_path, registration_root, "tenant-v3", payload)
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT,
                                trial_registrations_root=registration_root)
    registration = DecisionPreregistrationCreate(
        **payload, frozen_trial_protocol_sha256=frozen["protocol_sha256"]
    )
    saved = store.create_preregistration(registration, tenant_id="tenant-v3", actor_sub="operator-v3")
    assert saved["frozen_trial_protocol_sha256"] == frozen["protocol_sha256"]
    assert saved["frozen_trial_workbench_preregistration_sha256"]

    changed = {**configurations, "aetherstack": configurations["incumbent"]}
    mismatched = DecisionPreregistrationCreate(
        **{**payload, "policy_configurations": changed},
        frozen_trial_protocol_sha256=frozen["protocol_sha256"],
    )
    with pytest.raises(ValueError, match="does not match the Workbench submission"):
        store.create_preregistration(mismatched, tenant_id="tenant-v3", actor_sub="operator-v3")


def test_v4_freeze_and_registration_bind_policy_identity_and_version_end_to_end(tmp_path):
    configurations = {}
    for index, (arm, filename) in enumerate((
        ("incumbent", "incumbent.json"),
        ("servingPlanner", "serving-planner.json"),
        ("aetherstack", "aetherstack.json"),
    ), 1):
        path = ROOT / "app/backend/tests/fixtures/arm-configs" / filename
        configurations[arm] = {
            "source_reference": f"app/backend/tests/fixtures/arm-configs/{filename}",
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "policy_id": f"registered-{arm}",
            "version": f"v{index}",
        }
    payload = {
        "schema_version": 4, "workload": "two fixed repair tasks",
        "acceptance_rule": "tests and human review", "deadline_rule": "60 seconds",
        "reversal_condition": "retain incumbent if cost interval crosses zero", "eligible_task_count": 2,
        "minimum_reduction_pct": 15.0, "minimum_acceptance_rate_pct": 50.0,
        "minimum_deadline_rate_pct": 50.0, "acceptance_noninferiority_margin_pct": 5.0,
        "deadline_noninferiority_margin_pct": 5.0, "bootstrap_seed": 290,
        "planned_matched_block_count": 2, "policy_configurations": configurations,
        "predicted_policy": "defer", "prediction_rationale": "synthetic v4 source pin",
        "initial_operator_choice": "defer",
    }
    registration_root = tmp_path / "registrations"
    frozen = freeze_test_protocol(tmp_path, registration_root, "tenant-v4-e2e", payload)
    store = DecisionRecordStore(
        tmp_path / "records.sqlite3", ROOT, trial_registrations_root=registration_root,
    )
    registration = DecisionPreregistrationCreate(
        **payload, frozen_trial_protocol_sha256=frozen["protocol_sha256"]
    )
    saved = store.create_preregistration(registration, tenant_id="tenant-v4-e2e", actor_sub="operator-v4")
    body = DecisionRecordCreate.model_validate({
        **decision_body().model_dump(mode="json"),
        "preregistration_id": saved["id"],
        "planned_matched_block_count": 2,
        "policy_configurations": configurations,
    })
    record = store.create(body, tenant_id="tenant-v4-e2e", actor_sub="operator-v4")

    assert saved["policy_configurations"] == configurations
    assert saved["frozen_trial_protocol_sha256"] == frozen["protocol_sha256"]
    assert record["prediction_assessment"]["policy_configurations_match_preregistration"] is True


def freeze_test_protocol(tmp_path: Path, registration_root: Path, tenant_id: str, preregistration_payload: dict) -> dict:
    payload = {"schema_version": preregistration_payload.get("schema_version", 2), **preregistration_payload}
    preregistration_path = tmp_path / f"{tenant_id}-workbench-preregistration.json"
    preregistration_path.write_text(json.dumps(payload), encoding="utf-8")
    protocol_source = tmp_path / f"{tenant_id}-completed-trial-protocol.md"
    mirrored = {
        "Eligible task count": str(payload["eligible_task_count"]),
        "Workload and task population": payload["workload"],
        "Acceptance rule": payload["acceptance_rule"],
        "Deadline rule": payload["deadline_rule"],
        "Reversal condition": payload["reversal_condition"],
        "Minimum worthwhile cost improvement": f'{payload["minimum_reduction_pct"]}%',
        "Acceptance non-inferiority margin": f'{payload["acceptance_noninferiority_margin_pct"]}%',
        "Deadline non-inferiority margin": f'{payload["deadline_noninferiority_margin_pct"]}%',
        "Bootstrap method and seed": f'paired block bootstrap, 10000 resamples, seed={payload["bootstrap_seed"]}',
        "Verifier maximum false-accept upper 95%": "[not registered]",
        "Verifier maximum false-reject upper 95%": "[not registered]",
        "Lab 09 scenario configuration": (
            canonical_lab09_scenario_configuration(payload["lab09_scenario_configuration"])
            if payload.get("schema_version", 1) >= 6 else "[not registered]"
        ),
    }
    if payload.get("policy_configurations"):
        mirrored["Three arm policy configurations"] = "; ".join(
            f'{arm}: '
            + (f'{payload["policy_configurations"][arm]["policy_id"]} version={payload["policy_configurations"][arm]["version"]} '
               if payload.get("schema_version", 1) >= 4 else "")
            + f'{payload["policy_configurations"][arm]["source_reference"]} '
            f'SHA-256 {payload["policy_configurations"][arm]["source_sha256"]}'
            for arm in ("incumbent", "servingPlanner", "aetherstack")
        )
    protocol_fields = REQUIRED_FIELDS
    protocol_source.write_text(
        "| Field | Required value |\n|---|---|\n"
        + "".join(
            f"| {name} | {'[computed by freezer]' if name in {'Workbench preregistration SHA-256', 'Planned independent matched-block count', 'Three-arm configuration manifest SHA-256'} else mirrored.get(name, f'synthetic value {index}')} |\n"
            for index, name in enumerate(protocol_fields)
        ),
        encoding="utf-8",
    )
    return freeze_protocol(
        protocol_source, registration_root, tenant_id=tenant_id,
        workbench_preregistration_json=preregistration_path,
    )


def test_store_scopes_list_and_get_by_tenant(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)
    first = store.create(decision_body(), tenant_id="tenant-a", actor_sub="operator-a")
    second = store.create(decision_body(), tenant_id="tenant-b", actor_sub="operator-b")

    assert [record["id"] for record in store.list(tenant_id="tenant-a", actor_sub="operator-a")] == [first["id"]]
    assert [record["id"] for record in store.list(tenant_id="tenant-b", actor_sub="operator-b")] == [second["id"]]
    assert store.get(first["id"], tenant_id="tenant-b", actor_sub="operator-b") is None
    assert store.get(second["id"], tenant_id="tenant-a", actor_sub="operator-a") is None
    assert store.get(first["id"], tenant_id="tenant-a", actor_sub="operator-a")["id"] == first["id"]


def test_decision_database_permissions_are_owner_only_under_permissive_umask(tmp_path):
    path = tmp_path / "private" / "records.sqlite3"
    previous_umask = os.umask(0)
    try:
        store = DecisionRecordStore(path, ROOT)
        store.list(tenant_id="tenant-a", actor_sub="operator-a")
    finally:
        os.umask(previous_umask)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    os.chmod(path, 0o644)
    DecisionRecordStore(path, ROOT).list(tenant_id="tenant-a", actor_sub="operator-a")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_source_verified_matched_outcome_can_reverse_forecast_with_uncertainty(tmp_path):
    source_root = tmp_path / "repo"
    evidence_root = source_root / "data/evidence"
    evidence_root.mkdir(parents=True)
    block_source = evidence_root / "block-source.txt"
    block_source.write_text("pinned held-out block and task evidence\n", encoding="utf-8")
    block_digest = hashlib.sha256(block_source.read_bytes()).hexdigest()
    configurations = {}
    for arm in ("incumbent", "servingPlanner", "aetherstack"):
        config_path = evidence_root / f"{arm}.json"
        config_path.write_text(json.dumps({"arm": arm, "version": "synthetic-1"}), encoding="utf-8")
        configurations[arm] = {
            "source_reference": f"data/evidence/{config_path.name}",
            "source_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        }
    registration_root = tmp_path / "registrations"
    store = DecisionRecordStore(
        tmp_path / "records.sqlite3", source_root, trial_registrations_root=registration_root
    )

    protocol = DecisionPreregistrationCreate(
        schema_version=3,
        workload="eight matched outcome tasks",
        acceptance_rule="all patches pass checks and human review",
        deadline_rule="60 seconds per task",
        reversal_condition="choose serving planner if it is credibly cheaper",
        eligible_task_count=8,
        minimum_reduction_pct=15.0,
        minimum_acceptance_rate_pct=100.0,
        minimum_deadline_rate_pct=100.0,
        acceptance_noninferiority_margin_pct=0.0,
        deadline_noninferiority_margin_pct=0.0,
        bootstrap_seed=290,
        planned_matched_block_count=4,
        predicted_policy="aetherstack",
        prediction_rationale="AetherStack is expected to meet quality at the lowest cost.",
        initial_operator_choice="retain_incumbent",
        policy_configurations=configurations,
    )
    frozen = freeze_test_protocol(tmp_path, registration_root, "tenant-a", protocol.model_dump(mode="json"))
    protocol = protocol.model_copy(update={"frozen_trial_protocol_sha256": frozen["protocol_sha256"]})
    preregistration = store.create_preregistration(
        protocol, tenant_id="tenant-a", actor_sub="operator-a"
    )
    baseline = {
        "incumbent": {"total_spend_usd": 100.0, "submitted": 8, "accepted": 8, "on_time": 8, "accepted_on_time": 8, "human_interventions": 0},
        "servingPlanner": {"total_spend_usd": 90.0, "submitted": 8, "accepted": 8, "on_time": 8, "accepted_on_time": 8, "human_interventions": 0},
        "aetherstack": {"total_spend_usd": 60.0, "submitted": 8, "accepted": 8, "on_time": 8, "accepted_on_time": 8, "human_interventions": 0},
    }
    record = store.create(DecisionRecordCreate(
        preregistration_id=preregistration["id"],
        evidence_status="measured",
        workload=protocol.workload,
        acceptance_rule=protocol.acceptance_rule,
        deadline_rule=protocol.deadline_rule,
        reversal_condition=protocol.reversal_condition,
        minimum_reduction_pct=protocol.minimum_reduction_pct,
        eligible_task_count=protocol.eligible_task_count,
        minimum_acceptance_rate_pct=protocol.minimum_acceptance_rate_pct,
        minimum_deadline_rate_pct=protocol.minimum_deadline_rate_pct,
        acceptance_noninferiority_margin_pct=protocol.acceptance_noninferiority_margin_pct,
        deadline_noninferiority_margin_pct=protocol.deadline_noninferiority_margin_pct,
        bootstrap_seed=protocol.bootstrap_seed,
        planned_matched_block_count=protocol.planned_matched_block_count,
        policy_configurations=configurations,
        policies=baseline,
    ), tenant_id="tenant-a", actor_sub="operator-a")

    block_spend = {
        "incumbent": [20.0, 20.0, 20.0, 20.0],
        "servingPlanner": [16.0, 16.0, 16.0, 16.0],
        "aetherstack": [24.0, 24.0, 24.0, 24.0],
    }
    block_rows = []
    task_rows = []
    for block_index in range(4):
        block_id = f"outcome-block-{block_index}"
        block_policies = {
            policy: {
                "total_spend_usd": amounts[block_index], "submitted": 2,
                "accepted": 2, "on_time": 2, "accepted_on_time": 2,
                "human_interventions": 0,
            }
            for policy, amounts in block_spend.items()
        }
        block_rows.append({
            "block_id": block_id, "eligible_tasks": 2,
            "source_reference": "data/evidence/block-source.txt",
            "source_sha256": block_digest, "policies": block_policies,
        })
        for task_index in range(2):
            policies = {}
            for policy in block_spend:
                policies[policy] = {
                    "submitted": True, "accepted": True, "on_time": True,
                    "review_required": True, "human_interventions": 0,
                    "attempts": [{
                        "attempt_number": 1,
                        "spend_usd": block_spend[policy][block_index] / 2,
                        "cost_breakdown": {
                            "model_inference_usd": block_spend[policy][block_index] / 2,
                            "tool_execution_usd": 0.0, "evaluation_usd": 0.0,
                            "human_review_usd": 0.0, "infrastructure_usd": 0.0, "other_usd": 0.0,
                        },
                        "cost_source_reference": "data/evidence/block-source.txt",
                        "cost_source_sha256": block_digest,
                        "automated_checks": "passed", "human_review": "accepted",
                        "patch_reference": "data/evidence/block-source.txt",
                        "patch_sha256": block_digest,
                        "review_reference": "data/evidence/block-source.txt",
                        "review_sha256": block_digest,
                    }],
                }
            task_rows.append({
                "task_id": f"outcome-task-{block_index}-{task_index}",
                "block_id": block_id,
                "task_reference": "data/evidence/block-source.txt",
                "task_sha256": block_digest,
                "policies": policies,
            })

    _pin_matched_block_metrics(source_root, block_rows, "data/evidence/matched-outcome-blocks.json")

    cost_reference = "data/evidence/attempt-cost-manifest.json"
    cost_manifest = {"schema_version": 3, "entries": []}
    for task in task_rows:
        for policy_name, policy in task["policies"].items():
            for attempt in policy["attempts"]:
                cost_manifest["entries"].append({
                    "task_id": task["task_id"], "policy": policy_name,
                    "attempt_number": attempt["attempt_number"],
                    "spend_usd": attempt["spend_usd"], "cost_breakdown": attempt["cost_breakdown"],
                    "component_evidence": [
                        {"component": component, "amount_usd": amount,
                         "source_reference": "data/evidence/block-source.txt", "source_sha256": block_digest,
                         "allocation_basis": "synthetic matched-block source allocation"}
                        for component, amount in attempt["cost_breakdown"].items()
                    ],
                })
    _pin_cost_component_claims(source_root, cost_manifest["entries"], "data/evidence/outcome-cost-component-claims.json")
    cost_file = evidence_root / "attempt-cost-manifest.json"
    cost_file.write_text(json.dumps(cost_manifest), encoding="utf-8")
    cost_digest = hashlib.sha256(cost_file.read_bytes()).hexdigest()
    for task in task_rows:
        for policy in task["policies"].values():
            for attempt in policy["attempts"]:
                attempt["cost_source_reference"] = cost_reference
                attempt["cost_source_sha256"] = cost_digest

    observed = {
        "incumbent": {"total_spend_usd": 80.0, "submitted": 8, "accepted": 8, "on_time": 8, "accepted_on_time": 8, "human_interventions": 0},
        "servingPlanner": {"total_spend_usd": 64.0, "submitted": 8, "accepted": 8, "on_time": 8, "accepted_on_time": 8, "human_interventions": 0},
        "aetherstack": {"total_spend_usd": 96.0, "submitted": 8, "accepted": 8, "on_time": 8, "accepted_on_time": 8, "human_interventions": 0},
    }
    outcome_evidence = {
        "schema_version": 1, "eligible_task_count": 8, "evidence_status": "measured",
        "policies": observed, "matched_blocks": block_rows, "task_records": task_rows,
    }
    outcome_path = evidence_root / "matched-outcome.json"
    outcome_path.write_text(json.dumps(outcome_evidence), encoding="utf-8")
    outcome_digest = hashlib.sha256(outcome_path.read_bytes()).hexdigest()
    event = store.append_operator_event(
        record["id"], tenant_id="tenant-a", actor_sub="operator-a",
        action="decision_record.outcome", details={
            "status": "implemented", "result": "reversed",
            "summary": "Matched follow-up supports the serving planner.",
            "evidence_reference": "data/evidence/matched-outcome.json",
            "evidence_sha256": outcome_digest,
            "observed_policy_metrics": observed,
            "observed_eligible_task_count": 8,
        },
    )

    details = event["details"]
    assert details["evidence_verification"]["metrics_reconciliation"] == "verified_matches_source"
    assessment = details["reported_metric_comparison"]["matched_outcome_assessment"]
    assert assessment["source_bytes_verified"] is True
    assert assessment["complete_task_ledger"] is True
    assert assessment["complete_attributable_cost_ledger"] is True
    assert assessment["prediction_check_eligible"] is True
    assert assessment["lowest_cost_absolute_feasible_policy"] == "servingPlanner"
    assert assessment["uncertainty"]["block_count"] == 4
    assert assessment["uncertainty"]["pairwise_cost_comparisons"]["aetherstack_vs_servingPlanner"]["paired_block_bootstrap_95_pct"][0] > 0
    assert assessment["prediction_assessment"]["status"] == "reversed"
    assert assessment["next_measurement"]["action"] == "operator_review"
    assert assessment["next_measurement"]["status"] == "decision_ready"

    original_outcome_bytes = outcome_path.read_bytes()
    outcome_path.write_bytes(original_outcome_bytes + b"\nchanged after the append-only audit event\n")
    refreshed_record = store.get(record["id"], tenant_id="tenant-a", actor_sub="operator-a")
    refreshed_outcome = next(
        event for event in reversed(refreshed_record["operator_feedback"])
        if event["action"] == "decision_record.outcome"
    )
    assert refreshed_outcome["details"]["evidence_verification"]["status"] == "verified"
    assert refreshed_outcome["current_evidence_verification"]["status"] == "hash_mismatch"
    assert refreshed_outcome["current_evidence_verification"]["source_bytes_verified"] is False
    report = store.feedback_report(tenant_id="tenant-a", actor_sub="operator-a")
    assert report["groups"][0]["source_verification"] == {"hash_mismatch": 1}
    assert report["groups"][0]["operator_choice_after_reported_metrics"]["metrics_not_reconciled"] == 1
    outcome_path.write_bytes(original_outcome_bytes)

    Path(frozen["registration_dir"], "protocol.md").write_text("tampered after decision", encoding="utf-8")
    tampered_event = store.append_operator_event(
        record["id"], tenant_id="tenant-a", actor_sub="operator-a",
        action="decision_record.outcome", details={
            "status": "implemented", "result": "reversed",
            "summary": "A follow-up remains reviewable, but the frozen protocol bytes changed.",
            "evidence_reference": "data/evidence/matched-outcome.json",
            "evidence_sha256": outcome_digest,
            "observed_policy_metrics": observed,
            "observed_eligible_task_count": 8,
        },
    )
    tampered_assessment = tampered_event["details"]["reported_metric_comparison"]["matched_outcome_assessment"]
    assert tampered_assessment["frozen_trial_protocol_integrity"] == "invalid"
    assert tampered_assessment["prediction_check_eligible"] is False
    assert tampered_assessment["prediction_assessment"]["status"] == "inconclusive"

    modeled_evidence = {**outcome_evidence, "evidence_status": "modeled", "task_records": []}
    modeled_path = evidence_root / "modeled-outcome.json"
    modeled_path.write_text(json.dumps(modeled_evidence), encoding="utf-8")
    modeled_digest = hashlib.sha256(modeled_path.read_bytes()).hexdigest()
    modeled_event = store.append_operator_event(
        record["id"], tenant_id="tenant-a", actor_sub="operator-a",
        action="decision_record.outcome", details={
            "status": "implemented", "result": "inconclusive",
            "summary": "Modeled totals are useful context but cannot update the forecast.",
            "evidence_reference": "data/evidence/modeled-outcome.json",
            "evidence_sha256": modeled_digest,
            "observed_policy_metrics": observed,
            "observed_eligible_task_count": 8,
        },
    )
    modeled_assessment = modeled_event["details"]["reported_metric_comparison"]["matched_outcome_assessment"]
    assert modeled_assessment["prediction_check_eligible"] is False
    assert modeled_assessment["complete_task_ledger"] is False
    assert modeled_assessment["prediction_assessment"]["status"] == "inconclusive"
    assert modeled_assessment["prediction_assessment"]["diagnostic_status"] == "reversed"


def test_active_sqlite_wal_sidecars_are_owner_only_under_permissive_umask(tmp_path):
    path = tmp_path / "records.sqlite3"
    old_umask = os.umask(0)
    try:
        store = DecisionRecordStore(path, ROOT)
        with store._connect() as db:
            db.execute(
                "INSERT INTO decision_records(id, tenant_id, created_at, payload_json) "
                "VALUES('permission-probe', 'tenant-a', 'now', '{}')"
            )
            for suffix in ("", "-wal", "-shm"):
                artifact = Path(str(path) + suffix)
                assert artifact.exists()
                assert stat.S_IMODE(artifact.stat().st_mode) == 0o600
    finally:
        os.umask(old_umask)


def test_old_single_user_database_migrates_records_into_local_namespace(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    legacy_payload = {"matched_blocks": [], "task_records": [], "workload": "legacy"}
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE decision_records (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload_json TEXT NOT NULL)"
        )
        db.execute(
            "INSERT INTO decision_records VALUES (?, ?, ?)",
            ("legacy-record", "2026-01-01T00:00:00+00:00", json.dumps(legacy_payload)),
        )

    store = DecisionRecordStore(path, ROOT)
    assert store.get("legacy-record", tenant_id="local", actor_sub="local")["workload"] == "legacy"
    assert store.get("legacy-record", tenant_id="tenant-a", actor_sub="operator-a") is None
    assert [row[1] for row in sqlite3.connect(path).execute("PRAGMA table_info(decision_records)")] == [
        "id",
        "created_at",
        "payload_json",
        "tenant_id",
    ]


@pytest.mark.parametrize("tenant_id", ["", " tenant-a", "tenant-a ", "x\x00y", "a" * 201, None])
def test_store_rejects_unstable_tenant_identifiers(tmp_path, tenant_id):
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)
    with pytest.raises(ValueError, match="tenant_id must be a stable"):
        store.list(tenant_id=tenant_id, actor_sub="operator")


def test_store_operations_require_explicit_tenant_scope(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)

    with pytest.raises(TypeError):
        store.create(decision_body())
    with pytest.raises(TypeError):
        store.list()
    with pytest.raises(TypeError):
        store.get("record-id", tenant_id="local")


def test_audit_chain_records_metadata_and_detects_tampering(tmp_path):
    path = tmp_path / "records.sqlite3"
    store = DecisionRecordStore(path, ROOT)
    record = store.create(decision_body(), tenant_id="tenant-a", actor_sub="operator-a")
    store.list(tenant_id="tenant-a", actor_sub="operator-a")
    store.get(record["id"], tenant_id="tenant-a", actor_sub="operator-a")
    assert store.verify_audit_chain() == {"valid": True, "event_count": 3, "invalid_event_id": None}
    with sqlite3.connect(path) as db:
        events = db.execute("SELECT actor_sub, tenant_id, action, record_id FROM decision_record_audit ORDER BY audit_id").fetchall()
        assert events == [
            ("operator-a", "tenant-a", "decision_record.create", record["id"]),
            ("operator-a", "tenant-a", "decision_record.list", None),
            ("operator-a", "tenant-a", "decision_record.read", record["id"]),
        ]
        db.execute("UPDATE decision_record_audit SET actor_sub='tampered' WHERE audit_id=2")
    assert store.verify_audit_chain()["valid"] is False
    with pytest.raises(AuditChainIntegrityError, match="audit chain is invalid"):
        store.list(tenant_id="tenant-a", actor_sub="operator-a")


def test_audit_chain_binds_saved_decision_record_payload(tmp_path):
    path = tmp_path / "records.sqlite3"
    store = DecisionRecordStore(path, ROOT)
    record = store.create(decision_body(), tenant_id="tenant-a", actor_sub="operator-a")
    assert store.verify_audit_chain()["valid"] is True
    with sqlite3.connect(path) as db:
        payload = json.loads(db.execute(
            "SELECT payload_json FROM decision_records WHERE id = ?", (record["id"],)
        ).fetchone()[0])
        payload["workload"] = "tampered workload"
        db.execute(
            "UPDATE decision_records SET payload_json = ? WHERE id = ?",
            (json.dumps(payload, sort_keys=True), record["id"]),
        )

    assert store.verify_audit_chain() == {"valid": False, "event_count": 1, "invalid_event_id": 1}
    with pytest.raises(AuditChainIntegrityError, match="audit chain is invalid"):
        store.get(record["id"], tenant_id="tenant-a", actor_sub="operator-a")


def test_audit_chain_binds_decision_record_timestamp(tmp_path):
    path = tmp_path / "records.sqlite3"
    store = DecisionRecordStore(path, ROOT)
    record = store.create(decision_body(), tenant_id="tenant-a", actor_sub="operator-a")
    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE decision_records SET created_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (record["id"],),
        )

    assert store.verify_audit_chain()["valid"] is False


def test_audit_chain_binds_saved_preregistration_payload(tmp_path):
    path = tmp_path / "records.sqlite3"
    store = DecisionRecordStore(path, ROOT)
    protocol = DecisionPreregistrationCreate(
        workload="fixed repair cohort", acceptance_rule="tests and blind human review",
        deadline_rule="60 seconds", reversal_condition="retain incumbent if inconclusive",
        eligible_task_count=2, minimum_reduction_pct=10.0,
        minimum_acceptance_rate_pct=50.0, minimum_deadline_rate_pct=50.0,
        acceptance_noninferiority_margin_pct=0.0, deadline_noninferiority_margin_pct=0.0,
        bootstrap_seed=290, planned_matched_block_count=2,
        predicted_policy="defer", prediction_rationale="wait for measured evidence",
        initial_operator_choice="retain_incumbent",
    )
    registered = store.create_preregistration(protocol, tenant_id="tenant-a", actor_sub="operator-a")
    assert store.verify_audit_chain()["valid"] is True
    with sqlite3.connect(path) as db:
        payload = json.loads(db.execute(
            "SELECT payload_json FROM decision_preregistrations WHERE id = ?", (registered["id"],)
        ).fetchone()[0])
        payload["workload"] = "tampered cohort"
        db.execute(
            "UPDATE decision_preregistrations SET payload_json = ? WHERE id = ?",
            (json.dumps(payload, sort_keys=True), registered["id"]),
        )

    assert store.verify_audit_chain() == {"valid": False, "event_count": 1, "invalid_event_id": 1}
    with pytest.raises(AuditChainIntegrityError, match="audit chain is invalid"):
        store.list(tenant_id="tenant-a", actor_sub="operator-a")


def test_audit_chain_binds_preregistration_timestamp(tmp_path):
    path = tmp_path / "records.sqlite3"
    store = DecisionRecordStore(path, ROOT)
    protocol = DecisionPreregistrationCreate(
        workload="fixed repair cohort", acceptance_rule="tests and blind human review",
        deadline_rule="60 seconds", reversal_condition="retain incumbent if inconclusive",
        eligible_task_count=2, minimum_reduction_pct=10.0,
        minimum_acceptance_rate_pct=50.0, minimum_deadline_rate_pct=50.0,
        acceptance_noninferiority_margin_pct=0.0, deadline_noninferiority_margin_pct=0.0,
        bootstrap_seed=290, planned_matched_block_count=2,
        predicted_policy="defer", prediction_rationale="wait for measured evidence",
        initial_operator_choice="retain_incumbent",
    )
    registered = store.create_preregistration(protocol, tenant_id="tenant-a", actor_sub="operator-a")
    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE decision_preregistrations SET created_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (registered["id"],),
        )

    assert store.verify_audit_chain()["valid"] is False


def test_operator_decision_and_outcome_are_tenant_scoped_and_hash_bound(tmp_path):
    path = tmp_path / "records.sqlite3"
    store = DecisionRecordStore(path, ROOT)
    record = store.create(decision_body(), tenant_id="tenant-a", actor_sub="operator-a")
    decision = {"choice": "retain_incumbent", "rationale": "Held-out evidence is inconclusive."}
    outcome = {"status": "implemented", "result": "reversed", "summary": "The measured cost exceeded the reversal threshold."}
    assert store.append_operator_event(record["id"], tenant_id="tenant-b", actor_sub="operator-b",
                                       action="decision_record.operator_decision", details=decision) is None
    store.append_operator_event(record["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.operator_decision", details=decision)
    store.append_operator_event(record["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.outcome", details=outcome)
    assert store.get(record["id"], tenant_id="tenant-b", actor_sub="operator-b") is None
    saved = store.get(record["id"], tenant_id="tenant-a", actor_sub="operator-a")
    assert saved["operator_feedback"][0]["details"] == decision
    assert {key: value for key, value in saved["operator_feedback"][1]["details"].items()
            if key != "evidence_verification"} == outcome
    assert saved["operator_feedback"][1]["details"]["evidence_verification"]["status"] == "not_provided"
    assert store.verify_audit_chain()["valid"]
    with sqlite3.connect(path) as db:
        db.execute("UPDATE decision_record_audit SET details_json = '{}' WHERE action='decision_record.outcome'")
    assert store.verify_audit_chain()["valid"] is False


def test_operator_outcome_evidence_is_rehashed_and_outcome_kept_honest(tmp_path):
    from hashlib import sha256

    source_root = tmp_path
    evidence = source_root / "data/exports/outcome.json"
    evidence.parent.mkdir(parents=True)
    metrics = {
        name: {"total_spend_usd": 12.0, "submitted": 2, "accepted": 1,
               "on_time": 1, "accepted_on_time": 1, "human_interventions": 0}
        for name in ("incumbent", "servingPlanner", "aetherstack")
    }
    evidence.write_text(json.dumps({
        "schema_version": 1, "eligible_task_count": 2, "policies": metrics,
    }))
    digest = sha256(evidence.read_bytes()).hexdigest()
    store = DecisionRecordStore(tmp_path / "records.sqlite3", source_root)
    record = store.create(decision_body(), tenant_id="tenant-a", actor_sub="operator-a")
    store.append_operator_event(record["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.outcome", details={
                                    "status": "implemented", "result": "confirmed",
                                    "summary": "The measured outcome matched the prediction.",
                                    "evidence_reference": "data/exports/outcome.json",
                                    "evidence_sha256": digest,
                                    "observed_eligible_task_count": 2,
                                    "observed_policy_metrics": metrics,
                                })
    feedback = store.get(record["id"], tenant_id="tenant-a", actor_sub="operator-a")["operator_feedback"]
    assert feedback[0]["details"]["evidence_verification"] == {
        "status": "verified", "source_bytes_verified": True, "sha256": digest,
        "metrics_reconciliation": "verified_matches_source",
        "outcome_evidence_class": "unclassified",
    }
    initial_report = store.feedback_report(tenant_id="tenant-a", actor_sub="operator-a")
    initial_calibration = initial_report["groups"][0]["cohort_calibration_by_source_class"]["unclassified"]
    assert initial_calibration["latest_record_count"] == 1
    assert initial_calibration["eligible_binary_outcome_count"] == 0
    assert initial_calibration["excluded_unverified_source_count"] == 1
    assert initial_calibration["confirmed_rate"] is None
    assert initial_calibration["wilson_95"] is None
    mismatched_metrics = {**metrics, "aetherstack": {**metrics["aetherstack"], "total_spend_usd": 13.0}}
    store.append_operator_event(record["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.outcome", details={
                                    "status": "implemented", "result": "inconclusive",
                                    "summary": "Reported totals differ from the pinned outcome evidence.",
                                    "evidence_reference": "data/exports/outcome.json",
                                    "evidence_sha256": digest,
                                    "observed_eligible_task_count": 2,
                                    "observed_policy_metrics": mismatched_metrics,
                                })
    feedback = store.get(record["id"], tenant_id="tenant-a", actor_sub="operator-a")["operator_feedback"]
    assert feedback[1]["details"]["evidence_verification"]["metrics_reconciliation"] == "metrics_mismatch"
    store.append_operator_event(record["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.outcome", details={
                                    "status": "implemented", "result": "confirmed",
                                    "summary": "The source hash does not match the file.",
                                    "evidence_reference": "data/exports/outcome.json",
                                    "evidence_sha256": "0" * 64,
                                    "observed_eligible_task_count": 2,
                                    "observed_policy_metrics": metrics,
                                })
    feedback = store.get(record["id"], tenant_id="tenant-a", actor_sub="operator-a")["operator_feedback"]
    assert feedback[2]["details"]["evidence_verification"]["status"] == "hash_mismatch"
    changed_source_report = store.feedback_report(tenant_id="tenant-a", actor_sub="operator-a")
    changed_calibration = changed_source_report["groups"][0]["cohort_calibration_by_source_class"]["unreconciled_source"]
    assert changed_calibration["latest_record_count"] == 1
    assert changed_calibration["eligible_binary_outcome_count"] == 0
    assert changed_calibration["excluded_unverified_source_count"] == 1
    artifact = store.calibration_artifact(tenant_id="tenant-a", actor_sub="operator-a")
    assert artifact["artifact_type"] == "aetherstack.cohort_calibration"
    assert artifact["authorization"]["held_out_execution_authorized"] is False
    assert artifact["limitations"]["policy_authorization"] is False
    assert artifact["cohort_definition"]["execution_chain_must_be_currently_verified"] is True
    assert artifact["cohort_definition"]["evidence_origin_must_be_operator_supplied"] is True
    artifact_group = artifact["groups"][0]
    assert artifact_group["frozen_eligible_record_count"] == 0
    assert artifact_group["excluded_frozen_ineligible_count"] == 1
    assert artifact_group["eligible_binary_outcome_count"] == 0
    assert verify_calibration_artifact(artifact)["valid"] is True
    assert store.verify_audit_chain()["valid"]


def test_legacy_audit_chain_migrates_without_changing_existing_hashes(tmp_path):
    path = tmp_path / "legacy-audit.sqlite3"
    event = {"audit_id": 1, "occurred_at": "2026-01-01T00:00:00+00:00",
             "actor_sub": "operator", "tenant_id": "local", "action": "decision_record.read",
             "record_id": "old-record", "previous_hash": "0" * 64}
    digest = hashlib.sha256(json.dumps(event, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE decision_record_audit (audit_id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, "
                   "actor_sub TEXT NOT NULL, tenant_id TEXT NOT NULL, action TEXT NOT NULL, record_id TEXT, "
                   "previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL)")
        db.execute("INSERT INTO decision_record_audit VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (1, event["occurred_at"], "operator", "local", "decision_record.read", "old-record",
                    event["previous_hash"], digest))
    store = DecisionRecordStore(path, ROOT)
    assert store.verify_audit_chain()["valid"]
    with store._connect() as db:
        row = db.execute("SELECT event_hash, details_json FROM decision_record_audit WHERE audit_id = 1").fetchone()
    assert row == (digest, None)


def test_simultaneous_first_requests_tolerate_audit_schema_migration_race(tmp_path):
    store = DecisionRecordStore(tmp_path / "parallel.sqlite3", ROOT)
    with ThreadPoolExecutor(max_workers=8) as pool:
        reports = list(pool.map(lambda _: store.verify_audit_chain(), range(16)))
    assert all(report["valid"] for report in reports)


def test_feedback_report_groups_tenant_counts_without_free_text(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)
    measured = store.create(decision_body(), tenant_id="tenant-a", actor_sub="operator-a")
    modeled = store.create(decision_body().model_copy(update={"evidence_status": "modeled"}),
                           tenant_id="tenant-a", actor_sub="operator-a")
    synthetic = store.create(decision_body().model_copy(update={"evidence_origin": "synthetic"}),
                             tenant_id="tenant-a", actor_sub="operator-a")
    other = store.create(decision_body(), tenant_id="tenant-b", actor_sub="operator-b")
    store.append_operator_event(measured["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.operator_decision", details={
                                    "choice": "retain_incumbent", "rationale": "private decision notes"
                                })
    store.append_operator_event(measured["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.outcome", details={
                                    "status": "implemented", "result": "reversed", "summary": "private outcome text"
                                })
    store.append_operator_event(modeled["id"], tenant_id="tenant-a", actor_sub="operator-a",
                                action="decision_record.outcome", details={
                                    "status": "not_run", "result": "not_measured", "summary": "pending"
                                })
    store.record_production_gate_attestation(
        "identity", {"status": "open", "rationale": "tenant-a private gate note"},
        tenant_id="tenant-a", actor_sub="operator-a",
    )
    store.record_production_gate_attestation(
        "identity", {"status": "open", "rationale": "tenant-b private gate note"},
        tenant_id="tenant-b", actor_sub="operator-b",
    )
    report = store.feedback_report(tenant_id="tenant-a", actor_sub="operator-a")
    assert report["decision_record_count"] == 3
    assert report["operator_decision_count"] == 1
    assert report["reported_outcome_count"] == 2
    assert report["operator_review_effects_are_causal"] is False
    assert report["operator_review_effects_authorize_policy"] is False
    assert report["feedback_changes_saved_recommendations"] is False
    measured_groups = {group["evidence_origin"]: group for group in report["groups"]
                       if group["evidence_status"] == "measured"}
    measured_group = measured_groups["unclassified"]
    synthetic_group = measured_groups["synthetic"]
    modeled_group = next(group for group in report["groups"] if group["evidence_status"] == "modeled")
    assert measured_group["evidence_status"] == "measured"
    assert measured_group["evidence_origin"] == "unclassified"
    assert measured_group["operator_decisions"] == {"retain_incumbent": 1}
    assert measured_group["reported_outcomes"] == {"reversed": 1}
    assert measured_group["source_verification"] == {"not_provided": 1}
    assert synthetic_group["evidence_status"] == "measured"
    assert synthetic_group["evidence_origin"] == "synthetic"
    assert synthetic_group["evidence_origin_verified"] is False
    assert synthetic_group["held_out_execution_authorized"] is False
    assert modeled_group["evidence_origin"] == "unclassified"
    assert modeled_group["evidence_status"] == "modeled"
    assert modeled_group["reported_outcomes"] == {"not_measured": 1}
    modeled_calibration = modeled_group["cohort_calibration_by_source_class"]["unreconciled_source"]
    assert modeled_calibration == {
        "latest_record_count": 1, "eligible_binary_outcome_count": 0,
        "confirmed_count": 0, "reversed_count": 0,
        "excluded_unverified_source_count": 1, "excluded_nonbinary_result_count": 0,
        "confirmed_rate": None, "wilson_95": None,
    }
    assert report["cohort_calibration_method"]["unit"] == "one latest outcome per decision record"
    assert report["cohort_calibration_method"]["provenance_verified"] is False
    assert report["cohort_calibration_method"]["policy_authorization"] is False
    assert "attested source-origin mapping" in report["cohort_calibration_method"]["eligibility"]
    assert _wilson_interval_95(0, 0) is None
    assert _wilson_interval_95(1, 1) == pytest.approx({"lower": 0.20654931437723745, "upper": 1.0})
    assert "private decision notes" not in json.dumps(report)
    assert "tenant-a private gate note" not in json.dumps(report)
    assert "tenant-b private gate note" not in json.dumps(report)
    assert other["id"] not in json.dumps(report)


def test_data_steward_origin_mapping_is_digest_bound_expiring_and_revocable(tmp_path, monkeypatch):
    tenant_id = "tenant-origin-steward"
    preregistration_payload = {
        "schema_version": 2, "workload": "two fixed repair tasks",
        "acceptance_rule": "tests and review", "deadline_rule": "60 seconds",
        "reversal_condition": "retain incumbent if the interval includes zero",
        "eligible_task_count": 2, "minimum_reduction_pct": 15.0,
        "minimum_acceptance_rate_pct": 50.0, "minimum_deadline_rate_pct": 50.0,
        "acceptance_noninferiority_margin_pct": 5.0, "deadline_noninferiority_margin_pct": 5.0,
        "bootstrap_seed": 290, "planned_matched_block_count": 2,
        "predicted_policy": "defer", "prediction_rationale": "local mechanics fixture",
        "initial_operator_choice": "defer",
    }
    registration_root = tmp_path / "registrations"
    frozen = freeze_test_protocol(tmp_path, registration_root, tenant_id, preregistration_payload)
    source_root = tmp_path / "repo"
    evidence_dir = source_root / "data/evidence"
    evidence_dir.mkdir(parents=True)
    source = evidence_dir / "origin-source.txt"
    approval = evidence_dir / "rights-approval.txt"
    source.write_text("synthetic source bytes\n", encoding="utf-8")
    approval.write_text("synthetic approval fixture bytes\n", encoding="utf-8")
    from hashlib import sha256
    protocol_registration = DecisionPreregistrationCreate(
        **preregistration_payload, frozen_trial_protocol_sha256=frozen["protocol_sha256"],
    )
    store = DecisionRecordStore(
        tmp_path / "records.sqlite3", source_root, trial_registrations_root=registration_root,
    )
    saved_registration = store.create_preregistration(
        protocol_registration, tenant_id=tenant_id, actor_sub="steward",
    )
    record_body = decision_body().model_copy(update={
        "workload": preregistration_payload["workload"],
        "acceptance_rule": preregistration_payload["acceptance_rule"],
        "deadline_rule": preregistration_payload["deadline_rule"],
        "reversal_condition": preregistration_payload["reversal_condition"],
        "preregistration_id": saved_registration["id"],
        "planned_matched_block_count": preregistration_payload["planned_matched_block_count"],
    })
    record = store.create(record_body, tenant_id=tenant_id, actor_sub="steward")
    body = {
        "status": "attested", "source_reference": "data/evidence/origin-source.txt",
        "source_sha256": sha256(source.read_bytes()).hexdigest(), "evidence_origin": "synthetic",
        "rights_scope": "restricted", "review_scope": "synthetic mechanics only",
        "protocol_sha256": frozen["protocol_sha256"], "rationale": "fixture illustrates scoped mapping",
        "expires_at": "2035-01-01T00:00:00+00:00",
        "approval_reference": "data/evidence/rights-approval.txt",
        "approval_sha256": sha256(approval.read_bytes()).hexdigest(),
    }
    store.append_operator_event(record["id"], tenant_id=tenant_id, actor_sub="operator",
                                action="decision_record.outcome", details={
                                    "status": "implemented", "result": "confirmed",
                                    "summary": "synthetic source-link mechanics fixture",
                                    "evidence_reference": body["source_reference"],
                                    "evidence_sha256": body["source_sha256"],
                                })
    from app.backend.production_gates import EvidenceOriginAttestation
    mapping_schema = json.loads((ROOT / "vision/schemas/evidence-origin-attestation-v1.schema.json").read_text())
    Draft202012Validator.check_schema(mapping_schema)
    assert Draft202012Validator(mapping_schema).is_valid(
        EvidenceOriginAttestation.model_validate(body).model_dump(mode="json", exclude_none=True)
    )
    with pytest.raises(ValueError, match="Data Steward role"):
        store.record_evidence_origin_attestation(
            body, tenant_id=tenant_id, actor_sub="wrong-role", authorization_role="aetherstack:trial:decision-owner",
        )
    mapping = store.record_evidence_origin_attestation(
        body, tenant_id=tenant_id, actor_sub="steward", authorization_role="aetherstack:trial:data-steward",
    )
    assert mapping["status"] == "attested"
    assert mapping["source_bytes_verified"] is True
    assert mapping["data_rights_verified"] is False
    from scripts.verify_decision_review_packet import verify_packet
    attested_packet = store.decision_review_packet(record["id"], tenant_id=tenant_id, actor_sub="operator")
    assert verify_packet(attested_packet)["valid"] is True
    scenario_packet = json.loads(json.dumps(attested_packet))
    scenario_configuration = {
        "interactive_batch_size": 64,
        "large_model_single_sample_success_pct": 62,
        "compact_model_single_sample_success_pct": 28,
        "compact_attempt_cost_ratio": 0.035,
        "test_time_samples": 8,
        "verifier_noise_penalty_pct": 35,
    }
    scenario_packet["record"]["lab09_scenario_configuration"] = scenario_configuration
    scenario_packet["record"]["lab09_scenario_evidence_basis"] = lab09_scenario_evidence_basis(scenario_configuration)
    packet_basis = {
        "record": scenario_packet["record"],
        "feedback_events": scenario_packet["feedback_events"],
        "evidence_origin_mappings": scenario_packet["evidence_origin_mappings"],
        "review_basis_feedback_cursor": scenario_packet["review_basis_feedback_cursor"],
    }
    scenario_packet["review_basis_sha256"] = hashlib.sha256(json.dumps(
        packet_basis, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    scenario_packet.pop("packet_sha256")
    scenario_packet["packet_sha256"] = hashlib.sha256(json.dumps(
        scenario_packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    assert verify_packet(scenario_packet)["lab09_scenario_evidence_verified"] is True
    packet_schema = json.loads((ROOT / "vision/schemas/decision-review-packet-v1.schema.json").read_text())
    Draft202012Validator(packet_schema).validate(scenario_packet)
    scenario_packet["record"]["lab09_scenario_evidence_basis"]["entries"][0]["selected_value"] = 65
    scenario_packet.pop("packet_sha256")
    scenario_packet["packet_sha256"] = hashlib.sha256(json.dumps(
        scenario_packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    with pytest.raises(ValueError, match="evidence basis does not match"):
        verify_packet(scenario_packet)
    assert next(item for item in attested_packet["evidence_origin_mappings"]
                if item["source_sha256"] == body["source_sha256"])["status"] == "attested"
    def eligible_review_view(payload, preregistration, _tenant):
        assessment = dict(payload.get("prediction_assessment") or {})
        assessment.update({
            "prediction_check_eligible": True,
            "frozen_trial_protocol_integrity": "verified",
            "frozen_trial_protocol_sha256": preregistration["frozen_trial_protocol_sha256"],
            "preregistration_id": saved_registration["id"],
        })
        payload["prediction_assessment"] = assessment
        return payload
    monkeypatch.setattr(store, "_apply_current_prediction_eligibility", eligible_review_view)
    calibration = store.calibration_artifact(tenant_id=tenant_id, actor_sub="steward")
    assert verify_calibration_artifact(calibration)["valid"] is True
    assert calibration["groups"][0]["frozen_eligible_record_count"] == 0
    assert calibration["groups"][0]["eligible_binary_outcome_count"] == 0
    assert calibration["groups"][0]["contributing_records"] == []
    assert next(item for item in attested_packet["evidence_origin_mappings"]
                if item["source_sha256"] == body["source_sha256"])["evidence_origin"] == "synthetic"
    assert store.evidence_origin_attestations(tenant_id="other-tenant")["mappings"] == []
    source.write_text("changed bytes invalidate the mapping\n", encoding="utf-8")
    changed = store.evidence_origin_attestations(tenant_id=tenant_id)["mappings"][0]
    assert changed["status"] == "source_changed_or_unavailable"
    revocation = {**body, "status": "revoked", "rationale": "source digest changed; revoke prior scope"}
    revoked = store.record_evidence_origin_attestation(
        revocation, tenant_id=tenant_id, actor_sub="steward", authorization_role="aetherstack:trial:data-steward",
    )
    assert revoked["status"] == "revoked"
    assert revoked["recorded_status"] == "revoked"
    assert revoked["data_rights_verified"] is False
    revoked_packet = store.decision_review_packet(record["id"], tenant_id=tenant_id, actor_sub="operator")
    assert verify_packet(revoked_packet)["valid"] is True
    assert revoked_packet["review_basis_sha256"] != attested_packet["review_basis_sha256"]
    assert next(item for item in revoked_packet["evidence_origin_mappings"]
                if item["source_sha256"] == body["source_sha256"])["status"] == "revoked"
    assert store.verify_audit_chain()["valid"]


def test_preregistration_is_tenant_scoped_and_frozen_before_result(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)
    protocol = DecisionPreregistrationCreate(
        workload="two fixed repair tasks", acceptance_rule="tests and human review",
        deadline_rule="60 seconds", reversal_condition="retain incumbent if cost interval crosses zero",
        eligible_task_count=2, minimum_reduction_pct=15.0,
        minimum_acceptance_rate_pct=50.0, minimum_deadline_rate_pct=50.0,
        acceptance_noninferiority_margin_pct=5.0, deadline_noninferiority_margin_pct=5.0,
        bootstrap_seed=290,
        planned_matched_block_count=2,
        predicted_policy="aetherstack", prediction_rationale="expect lower cost at equal quality",
        initial_operator_choice="retain_incumbent",
    )
    registered = store.create_preregistration(protocol, tenant_id="tenant-a", actor_sub="operator-a")
    with pytest.raises(ValueError, match="unavailable in this tenant"):
        store.create(decision_body().model_copy(update={"preregistration_id": registered["id"], "planned_matched_block_count": 2}),
                     tenant_id="tenant-b", actor_sub="operator-b")
    with pytest.raises(ValueError, match="workload must match"):
        store.create(decision_body().model_copy(update={"workload": "changed workload",
                                                        "preregistration_id": registered["id"], "planned_matched_block_count": 2}),
                     tenant_id="tenant-a", actor_sub="operator-a")
    result = store.create(decision_body().model_copy(update={"preregistration_id": registered["id"], "planned_matched_block_count": 2}),
                          tenant_id="tenant-a", actor_sub="operator-a")
    assessment = result["prediction_assessment"]
    assert assessment["registered_at"] == registered["registered_at"]
    assert assessment["predicted_policy"] == "aetherstack"
    assert assessment["initial_operator_choice"] == "retain_incumbent"
    assert assessment["status"] == "inconclusive"
    assert assessment["prediction_check_eligible"] is False
    assert assessment["policy_configurations_match_preregistration"] is False
    report = store.feedback_report(tenant_id="tenant-a", actor_sub="operator-a")
    assert report["groups"][0]["prediction_assessments"] == {"inconclusive": 1}
    assert report["groups"][0]["prediction_check_eligible_record_count"] == 0
    assert store.verify_audit_chain()["valid"]


def test_historical_unpinned_prediction_is_requalified_without_mutating_source_payload(tmp_path):
    source_root = tmp_path / "repo"
    store = DecisionRecordStore(tmp_path / "records.sqlite3", source_root)
    historical = {
        "preregistration_id": "legacy-registration",
        "prediction_assessment": {
            "preregistration_id": "legacy-registration", "status": "aligned",
            "prediction_check_eligible": True,
        },
    }
    legacy_registration = {"schema_version": 2, "policy_configurations": None}

    current_view = store._apply_current_prediction_eligibility(
        json.loads(json.dumps(historical)), legacy_registration, "tenant-a"
    )

    assert historical["prediction_assessment"]["prediction_check_eligible"] is True
    assert current_view["prediction_assessment"]["recorded_prediction_check_eligible"] is True
    assert current_view["prediction_assessment"]["prediction_check_eligible"] is False
    assert current_view["prediction_assessment"]["status"] == "inconclusive"
    assert current_view["prediction_assessment"]["diagnostic_status"] == "aligned"
    assert current_view["prediction_assessment"]["current_eligibility_blockers"] == [
        "source_pinned_policy_configurations_required",
        "current_cost_and_task_source_evidence_unavailable_or_unverified",
    ]

    configurations = {}
    for arm in ("incumbent", "servingPlanner", "aetherstack"):
        path = source_root / "data/evidence/configs" / f"{arm}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        source_bytes = json.dumps({"policy": arm}).encode()
        path.write_bytes(source_bytes)
        configurations[arm] = {
            "source_reference": f"data/evidence/configs/{arm}.json",
            "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        }
    pinned_record = {
            "preregistration_id": "pinned-registration", "policy_configurations": configurations,
            "prediction_assessment": {
                "preregistration_id": "pinned-registration", "status": "aligned",
                "prediction_check_eligible": True,
            },
        }
    pinned = store._apply_current_prediction_eligibility(
        json.loads(json.dumps(pinned_record)),
        {"schema_version": 3, "policy_configurations": configurations},
        "tenant-a",
    )
    assert pinned["prediction_assessment"]["prediction_check_eligible"] is False
    assert pinned["prediction_assessment"]["policy_configuration_bytes_verified"] is True
    assert pinned["prediction_assessment"]["current_cost_and_task_sources_verified"] is False
    assert pinned["prediction_assessment"]["frozen_trial_protocol_integrity"] == "not_linked"

    (source_root / "data/evidence/configs/aetherstack.json").write_text('{"policy":"changed"}')
    changed = store._apply_current_prediction_eligibility(
        json.loads(json.dumps(pinned_record)),
        {"schema_version": 3, "policy_configurations": configurations},
        "tenant-a",
    )
    assert changed["prediction_assessment"]["prediction_check_eligible"] is False
    assert changed["prediction_assessment"]["current_eligibility_blockers"] == [
        "source_pinned_policy_configuration_bytes_unavailable_or_changed",
        "current_cost_and_task_source_evidence_unavailable_or_unverified",
    ]


def test_preregistration_binds_verified_frozen_trial_protocol_to_decision(tmp_path):
    registration_root = tmp_path / "registrations"
    tenant_namespace = "tenant-" + hashlib.sha256(b"tenant-a").hexdigest()
    payload = {
        "schema_version": 2, "workload": "two fixed repair tasks",
        "acceptance_rule": "tests and human review", "deadline_rule": "60 seconds",
        "reversal_condition": "retain incumbent if cost interval crosses zero", "eligible_task_count": 2,
        "minimum_reduction_pct": 15.0, "minimum_acceptance_rate_pct": 50.0,
        "minimum_deadline_rate_pct": 50.0, "acceptance_noninferiority_margin_pct": 5.0,
        "deadline_noninferiority_margin_pct": 5.0, "bootstrap_seed": 290,
        "planned_matched_block_count": 2,
        "predicted_policy": "aetherstack", "prediction_rationale": "expect lower cost at equal quality",
        "initial_operator_choice": "retain_incumbent",
    }
    frozen = freeze_test_protocol(tmp_path, registration_root, "tenant-a", payload)
    store = DecisionRecordStore(
        tmp_path / "records.sqlite3", ROOT, trial_registrations_root=registration_root
    )
    protocol = DecisionPreregistrationCreate(**payload, frozen_trial_protocol_sha256=frozen["protocol_sha256"])

    registered = store.create_preregistration(protocol, tenant_id="tenant-a", actor_sub="operator-a")
    with pytest.raises(ValueError, match="unavailable"):
        store.create_preregistration(protocol, tenant_id="tenant-b", actor_sub="operator-b")
    record = store.create(
        decision_body().model_copy(update={"preregistration_id": registered["id"], "planned_matched_block_count": 2}),
        tenant_id="tenant-a", actor_sub="operator-a",
    )

    assert registered["frozen_trial_protocol_reference"] == f"{tenant_namespace}/{frozen['protocol_sha256']}/protocol.md"
    assert record["prediction_assessment"]["frozen_trial_protocol_sha256"] == frozen["protocol_sha256"]
    assert record["prediction_assessment"]["frozen_trial_protocol_reference"] == registered["frozen_trial_protocol_reference"]
    assert record["prediction_assessment"]["frozen_trial_workbench_preregistration_sha256"] == registered[
        "frozen_trial_workbench_preregistration_sha256"
    ]
    assert record["prediction_assessment"]["frozen_trial_protocol_integrity"] == "verified"
    mismatch = protocol.model_copy(update={"prediction_rationale": "different frozen rationale"})
    with pytest.raises(ValueError, match="does not match the Workbench submission"):
        store.create_preregistration(mismatch, tenant_id="tenant-a", actor_sub="operator-a")
    Path(frozen["registration_dir"], "protocol.md").write_text("modified after registration", encoding="utf-8")
    with pytest.raises(ValueError, match="frozen trial protocol bundle no longer verifies"):
        store.create(
            decision_body().model_copy(update={
                "preregistration_id": registered["id"], "planned_matched_block_count": 2,
            }),
            tenant_id="tenant-a", actor_sub="operator-a",
        )
    assert store.verify_audit_chain()["valid"]


def test_v6_registration_pins_lab09_basis_into_review_packet_and_detects_source_drift(tmp_path, monkeypatch):
    scenario = {
        "interactive_batch_size": 64,
        "large_model_single_sample_success_pct": 62,
        "compact_model_single_sample_success_pct": 28,
        "compact_attempt_cost_ratio": 0.035,
        "test_time_samples": 8,
        "verifier_noise_penalty_pct": 35,
    }
    configurations = {}
    for arm, filename in (
        ("incumbent", "incumbent.json"),
        ("servingPlanner", "serving-planner.json"),
        ("aetherstack", "aetherstack.json"),
    ):
        source = ROOT / "app/backend/tests/fixtures/arm-configs" / filename
        configurations[arm] = {
            "source_reference": f"app/backend/tests/fixtures/arm-configs/{filename}",
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "policy_id": f"synthetic-{arm}",
            "version": "fixture-v1",
        }
    payload = {
        "schema_version": 6,
        "workload": "two fixed repair tasks",
        "acceptance_rule": "tests and human review",
        "deadline_rule": "60 seconds",
        "reversal_condition": "retain incumbent if cost interval crosses zero",
        "eligible_task_count": 2,
        "minimum_reduction_pct": 15.0,
        "minimum_acceptance_rate_pct": 50.0,
        "minimum_deadline_rate_pct": 50.0,
        "acceptance_noninferiority_margin_pct": 5.0,
        "deadline_noninferiority_margin_pct": 5.0,
        "verifier_quality_thresholds": None,
        "lab09_scenario_configuration": scenario,
        "bootstrap_seed": 290,
        "planned_matched_block_count": 2,
        "policy_configurations": configurations,
        "predicted_policy": "defer",
        "prediction_rationale": "synthetic mechanics integration test",
        "initial_operator_choice": "defer",
    }
    registrations = tmp_path / "registrations"
    frozen = freeze_test_protocol(tmp_path, registrations, "tenant-v6", payload)
    store = DecisionRecordStore(
        tmp_path / "records.sqlite3", ROOT, trial_registrations_root=registrations,
    )
    registration = store.create_preregistration(
        DecisionPreregistrationCreate(
            **payload, frozen_trial_protocol_sha256=frozen["protocol_sha256"],
        ),
        tenant_id="tenant-v6", actor_sub="operator-v6",
    )
    body = DecisionRecordCreate.model_validate({
        **decision_body().model_dump(mode="json"),
        "preregistration_id": registration["id"],
        "planned_matched_block_count": 2,
        "policy_configurations": configurations,
        "lab09_scenario_configuration": scenario,
    })
    record = store.create(body, tenant_id="tenant-v6", actor_sub="operator-v6")
    packet = store.decision_review_packet(record["id"], tenant_id="tenant-v6", actor_sub="operator-v6")
    assert packet["record"]["lab09_scenario_configuration"] == scenario
    assert packet["record"]["lab09_scenario_evidence_basis"] == lab09_scenario_evidence_basis(scenario)

    import scripts.verify_decision_review_packet as packet_verifier
    from scripts.verify_decision_review_packet import verify_packet
    basis_entry = next(
        item for item in packet["record"]["lab09_scenario_evidence_basis"]["entries"]
        if item["source_reference"] is not None
    )
    source_root = tmp_path / "verification-root"
    cited_source = source_root / basis_entry["source_reference"]
    cited_source.parent.mkdir(parents=True, exist_ok=True)
    original_source_bytes = (ROOT / basis_entry["source_reference"]).read_bytes()
    cited_source.write_bytes(original_source_bytes)
    monkeypatch.setattr(packet_verifier, "ROOT", source_root)
    assert verify_packet(packet)["lab09_scenario_evidence_verified"] is True
    cited_source.write_bytes(original_source_bytes + b" drift")
    with pytest.raises(ValueError, match="evidence source digest changed"):
        verify_packet(packet)

    mismatched_body = DecisionRecordCreate.model_validate({
        **body.model_dump(mode="json"),
        "lab09_scenario_configuration": {**scenario, "interactive_batch_size": 65},
    })
    with pytest.raises(ValueError, match="lab09_scenario_configuration must match"):
        store.create(mismatched_body, tenant_id="tenant-v6", actor_sub="operator-v6")


def test_preregistration_rejects_unavailable_or_tampered_frozen_protocol(tmp_path):
    registration_root = tmp_path / "registrations"
    store = DecisionRecordStore(
        tmp_path / "records.sqlite3", ROOT, trial_registrations_root=registration_root
    )
    payload = dict(
        workload="two fixed repair tasks", acceptance_rule="tests and human review",
        deadline_rule="60 seconds", reversal_condition="retain incumbent if cost interval crosses zero",
        eligible_task_count=2, minimum_reduction_pct=15.0,
        minimum_acceptance_rate_pct=50.0, minimum_deadline_rate_pct=50.0,
        acceptance_noninferiority_margin_pct=5.0, deadline_noninferiority_margin_pct=5.0,
        bootstrap_seed=290, planned_matched_block_count=2, predicted_policy="aetherstack",
        prediction_rationale="expect lower cost at equal quality",
        initial_operator_choice="retain_incumbent",
        frozen_trial_protocol_sha256="a" * 64,
    )
    with pytest.raises(ValueError, match="unavailable"):
        store.create_preregistration(
            DecisionPreregistrationCreate(**payload), tenant_id="tenant-a", actor_sub="operator-a"
        )

    export_payload = {**payload, "frozen_trial_protocol_sha256": None}
    frozen = freeze_test_protocol(tmp_path, registration_root, "tenant-a", export_payload)
    Path(frozen["registration_dir"], "protocol.md").write_text("changed after freeze", encoding="utf-8")
    payload["frozen_trial_protocol_sha256"] = frozen["protocol_sha256"]
    with pytest.raises(ValueError, match="does not verify|do not match their content address"):
        store.create_preregistration(
            DecisionPreregistrationCreate(**payload), tenant_id="tenant-a", actor_sub="operator-a"
        )


@pytest.mark.parametrize(
    ("intervals", "expected"),
    [
        ({"incumbent": [3.0, 9.0], "servingPlanner": [1.0, 5.0]}, "aligned"),
        ({"incumbent": [3.0, 9.0], "servingPlanner": [-8.0, -1.0]}, "reversed"),
        ({"incumbent": [-2.0, 4.0], "servingPlanner": [1.0, 5.0]}, "inconclusive"),
    ],
)
def test_preregistered_prediction_uses_uncertainty_not_point_rank(intervals, expected):
    comparison = {
        "lowest_cost_absolute_feasible_policy": "aetherstack",
        "absolute_quality_feasibility": {
            name: {"status": "feasible"}
            for name in ("incumbent", "servingPlanner", "aetherstack")
        },
        "registered_decision_gates": {},
        "uncertainty": {
            "pairwise_cost_comparisons": {
                f"{name}_vs_aetherstack": {"paired_block_bootstrap_95_pct": interval, "valid_resamples": 10000}
                for name, interval in intervals.items()
            },
        },
    }
    assessment = assess_preregistered_prediction("aetherstack", comparison)
    assert assessment["status"] == expected


def test_preregistered_defer_is_checked_against_complete_decision_gates():
    gates = {name: {"clear": False, "task_ledger_clear": True}
             for name in ("incumbent", "servingPlanner", "aetherstack")}
    assert assess_preregistered_prediction("defer", {
        "registered_decision_gates": gates,
        "uncertainty": {},
    })["status"] == "aligned"
    gates["aetherstack"]["clear"] = True
    assert assess_preregistered_prediction("defer", {
        "registered_decision_gates": gates,
        "uncertainty": {},
    })["status"] == "reversed"


def test_store_connection_context_closes_sqlite_handle(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)

    with store._connect() as db:
        db.execute("SELECT 1")

    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        db.execute("SELECT 1")
