import hashlib
import json
from pathlib import Path
import pytest
from pydantic import ValidationError

from app.backend.decision_records import (
    DecisionRecordCreate,
    DecisionRecordStore,
    DecisionPreregistrationCreate,
    VerifierQualityThresholds,
    MatchedBlock,
    PolicyConfiguration,
    PolicyOutcomes,
    TaskAttempt,
    TaskPolicyRecord,
    TaskRecord,
    _verifier_audit_uncertainty,
    verify_source_references,
)
from scripts.verify_decision_review_packet import verify_packet
from app.backend.trial_registration import canonical_preregistration_bytes


POLICIES = ("incumbent", "servingPlanner", "aetherstack")


def _write_source(root: Path, name: str, value: bytes) -> tuple[str, str]:
    path = Path("data/evidence/verifier-audit-fixture") / name
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(value)
    return path.as_posix(), hashlib.sha256(value).hexdigest()


def _fixture(root: Path, *, weighted: bool = True, one_unblinded: bool = False,
             within_block_srs: bool = False, invalid_plan: bool = False):
    block_sources = []
    for i in range(2):
        source_ref, source_hash = _write_source(root, f"block-{i}.json", json.dumps({"block": i}).encode())
        block_sources.append((f"block-{i}", source_ref, source_hash))
    policy_configs = {}
    policy_config_hashes = {}
    for policy_name in POLICIES:
        source_ref, source_hash = _write_source(root, f"policy-{policy_name}.json", json.dumps({"policy": policy_name}).encode())
        policy_configs[policy_name] = PolicyConfiguration(source_reference=source_ref, source_sha256=source_hash)
        policy_config_hashes[policy_name] = source_hash
    design = "within_block_stratified_srs" if within_block_srs else "weighted_block_cluster"
    selection = (
        "simple_random_without_replacement_within_policy_block_stratum"
        if within_block_srs else "known_inclusion_probability_sample"
    )
    interval_method = (
        "block_then_within_block_stratum_resampling_percentile_95"
        if within_block_srs else "independent_block_percentile_bootstrap_95"
    )
    plan = {
        "schema_version": 1, "sampling_design": design, "sampling_unit": "attempt",
        "sampling_strata": ["verifier_pass", "verifier_fail"],
        "selection_method": selection, "interval_method": interval_method,
    }
    if invalid_plan:
        plan["interval_method"] = "unspecified"
    plan_ref, plan_hash = _write_source(root, "verifier-sampling-plan.json", json.dumps(plan).encode())
    tasks = []
    rubric_ref, rubric_hash = _write_source(root, "acceptance-rubric.json", b'{"rubric":"synthetic"}')
    for block_index, (block_id, _block_source, _block_digest) in enumerate(block_sources):
        task_reference, task_sha = _write_source(
            root, f"task-{block_index}.json", json.dumps({"task": block_index}).encode()
        )
        policies = {}
        for policy_name in POLICIES:
            attempts = []
            cases = [
                ("passed", "acceptable"),
                ("passed", "unacceptable"),
                ("failed", "acceptable"),
                ("failed", "unacceptable"),
            ]
            for attempt_index, (check, truth) in enumerate(cases, start=1):
                patch_ref, patch_hash = _write_source(
                    root, f"{block_index}-{policy_name}-patch-{attempt_index}.txt", b"candidate patch"
                )
                verifier_ref, verifier_hash = _write_source(
                    root, f"{block_index}-{policy_name}-verifier-{attempt_index}.json",
                    json.dumps({"result": check}).encode(),
                )
                adjudication_ref, adjudication_hash = _write_source(
                    root, f"{block_index}-{policy_name}-review-{attempt_index}.json",
                    json.dumps({"truth": truth}).encode(),
                )
                p = .25 if weighted and truth == "unacceptable" and check == "passed" else .5
                p = .25 if weighted and truth == "acceptable" and check == "failed" else p
                blinded = not (one_unblinded and block_index == 0 and policy_name == "aetherstack" and attempt_index == 1)
                attempts.append(TaskAttempt(
                    attempt_number=attempt_index,
                    spend_usd=1.0,
                    automated_checks=check,
                    human_review="not_reviewed",
                    patch_reference=patch_ref,
                    patch_sha256=patch_hash,
                    verifier_audit={
                        "sampling_stratum": "verifier_pass" if check == "passed" else "verifier_fail",
                        "sampling_design": "within_block_stratified_srs" if within_block_srs else "weighted_block_cluster",
                        "sampling_plan_reference": plan_ref,
                        "sampling_plan_sha256": plan_hash,
                        "stratum_frame_size": 4 if within_block_srs else None,
                        "stratum_sample_size": 2 if within_block_srs else None,
                        "inclusion_probability": p,
                        "adjudicated_truth": truth,
                        "reviewer_blinded": blinded,
                        "policy_configuration_sha256": policy_config_hashes[policy_name],
                        "acceptance_rubric_reference": rubric_ref,
                        "acceptance_rubric_sha256": rubric_hash,
                        "verifier_output_reference": verifier_ref,
                        "verifier_output_sha256": verifier_hash,
                        "adjudication_reference": adjudication_ref,
                        "adjudication_sha256": adjudication_hash,
                    },
                ))
            policies[policy_name] = TaskPolicyRecord(
                submitted=True,
                accepted=False,
                on_time=True,
                review_required=False,
                human_interventions=0,
                attempts=attempts,
            )
        tasks.append(TaskRecord(
            task_id=f"task-{block_index}",
            block_id=block_id,
            task_reference=task_reference,
            task_sha256=task_sha,
            policies=policies,
        ))
    block_metrics = {
        policy_name: PolicyOutcomes(
            total_spend_usd=4.0, submitted=1, accepted=0, on_time=1,
            accepted_on_time=0, human_interventions=0,
        ) for policy_name in POLICIES
    }
    block_payloads = [
        {
            "block_id": block_id,
            "eligible_tasks": 1,
            "policies": {name: value.model_dump(mode="json") for name, value in block_metrics.items()},
        }
        for block_id, _source_ref, _source_hash in block_sources
    ]
    matched_reference, matched_digest = _write_source(
        root, "matched-blocks.json", json.dumps({"blocks": block_payloads}).encode(),
    )
    matched_blocks = [MatchedBlock(
        block_id=block_id, eligible_tasks=1, source_reference=matched_reference,
        source_sha256=matched_digest, source_json_pointer=f"/blocks/{index}", policies=block_metrics,
    ) for index, (block_id, _source_ref, _source_hash) in enumerate(block_sources)]
    aggregate_policies = {
        policy_name: PolicyOutcomes(
            total_spend_usd=8.0, submitted=2, accepted=0, on_time=2,
            accepted_on_time=0, human_interventions=0,
        ) for policy_name in POLICIES
    }
    return DecisionRecordCreate(
        evidence_status="modeled", evidence_origin="synthetic",
        workload="synthetic verifier audit mechanics fixture",
        acceptance_rule="synthetic human adjudication",
        deadline_rule="fixed fixture deadline",
        reversal_condition="inconclusive until independently reviewed",
        eligible_task_count=2, planned_matched_block_count=2, bootstrap_seed=290,
        policy_configurations=policy_configs, policies=aggregate_policies,
        matched_blocks=matched_blocks, task_records=tasks,
    )


def _verified_attempt_sources(body, root):
    return verify_source_references(body, root)


def test_weighted_verifier_error_rates_are_source_verified_and_block_bootstrapped(tmp_path):
    body = _fixture(tmp_path)
    integrity = _verified_attempt_sources(body, tmp_path)
    assert integrity["source_bytes_verified"] is True

    report = _verifier_audit_uncertainty(body, integrity)

    assert report["status"] == "estimated_source_verified_descriptive"
    assert report["quality_threshold_assessment"]["status"] == "not_registered"
    assert report["decision_eligibility_effect"] == "informational_only_no_verifier_gate_preregistered"
    for policy in POLICIES:
        data = report["policies"][policy]
        assert data["audit_count"] == 8
        assert data["blinded_audit_count"] == 8
        assert data["false_accept_rate_among_verifier_pass_pct"]["estimate_pct"] == pytest.approx(100 * 4 / 6)
        assert data["false_reject_rate_among_verifier_fail_pct"]["estimate_pct"] == pytest.approx(100 * 4 / 6)
        assert data["false_accept_rate_among_verifier_pass_pct"]["interval_95_pct"] is not None
        assert data["false_reject_rate_among_verifier_fail_pct"]["interval_95_pct"] is not None


def test_unblinded_verifier_audit_is_excluded_from_estimators(tmp_path):
    body = _fixture(tmp_path, weighted=False, one_unblinded=True)
    integrity = _verified_attempt_sources(body, tmp_path)

    report = _verifier_audit_uncertainty(body, integrity)

    aetherstack = report["policies"]["aetherstack"]
    assert aetherstack["audit_count"] == 8
    assert aetherstack["unblinded_audits_excluded"] == 1
    assert aetherstack["blinded_audit_count"] == 7


def test_within_block_srs_contract_resamples_blocks_then_stratum_samples(tmp_path):
    body = _fixture(tmp_path, weighted=False, within_block_srs=True)
    integrity = _verified_attempt_sources(body, tmp_path)

    report = _verifier_audit_uncertainty(body, integrity)

    assert report["sampling_design"] == "within_block_stratified_srs"
    assert report["sampling_plan_sha256"]
    assert report["uncertainty_method"] == "block_then_within_block_stratum_resampling_percentile_95"
    assert report["policies"]["aetherstack"]["false_accept_rate_among_verifier_pass_pct"]["interval_95_pct"] is not None


def test_within_block_srs_requires_consistent_sample_counts_and_probabilities(tmp_path):
    body = _fixture(tmp_path, weighted=False, within_block_srs=True)
    attempt = body.task_records[0].policies["aetherstack"].attempts[0]
    attempt.verifier_audit.inclusion_probability = .25
    with pytest.raises(ValidationError, match="inclusion probability"):
        DecisionRecordCreate.model_validate(body.model_dump())


def test_sampling_plan_contract_must_match_design_even_when_its_digest_matches(tmp_path):
    body = _fixture(tmp_path, weighted=False, within_block_srs=True, invalid_plan=True)
    integrity = _verified_attempt_sources(body, tmp_path)

    assert integrity["source_bytes_verified"] is False
    assert integrity["status"] == "verifier_sampling_plan_unverified"
    assert integrity["verifier_sampling_plan_checks"][0]["status"] == "invalid_or_unverified_sampling_plan"


def test_review_packet_carries_and_verifies_sampling_plan_contract(tmp_path):
    body = _fixture(tmp_path, weighted=False, within_block_srs=True)
    store = DecisionRecordStore(tmp_path / "decision-records.sqlite3", tmp_path)
    saved = store.create(body, tenant_id="tenant-a", actor_sub="synthetic-reviewer")

    packet = store.decision_review_packet(saved["id"], tenant_id="tenant-a", actor_sub="synthetic-reviewer")

    summary = packet["record"]["verifier_sampling_plan_verification"]
    assert summary["status"] == "verified_contract"
    assert summary["expected_sampling_design"] == "within_block_stratified_srs"
    assert summary["checks"] == packet["record"]["comparison"]["source_integrity"]["verifier_sampling_plan_checks"]
    assert verify_packet(packet)["valid"] is True

    tampered = json.loads(json.dumps(packet))
    tampered["record"]["verifier_sampling_plan_verification"]["expected_sampling_plan_sha256"] = "f" * 64
    tampered["packet_sha256"] = hashlib.sha256(json.dumps(
        {key: value for key, value in tampered.items() if key != "packet_sha256"},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    with pytest.raises(ValueError, match="sampling plan summary"):
        verify_packet(tampered)


def test_v5_preregistration_thresholds_are_pinned_and_remain_advisory(tmp_path):
    body = _fixture(tmp_path, weighted=False, within_block_srs=True)
    thresholds = {
        "maximum_false_accept_upper_95_pct": 100.0,
        "maximum_false_reject_upper_95_pct": 100.0,
    }
    registration = DecisionPreregistrationCreate(
        schema_version=5,
        workload=body.workload,
        acceptance_rule=body.acceptance_rule,
        deadline_rule=body.deadline_rule,
        reversal_condition=body.reversal_condition,
        eligible_task_count=body.eligible_task_count,
        minimum_reduction_pct=0,
        minimum_acceptance_rate_pct=0,
        minimum_deadline_rate_pct=0,
        acceptance_noninferiority_margin_pct=100,
        deadline_noninferiority_margin_pct=100,
        bootstrap_seed=body.bootstrap_seed,
        planned_matched_block_count=body.planned_matched_block_count,
        policy_configurations=body.policy_configurations,
        verifier_quality_thresholds=thresholds,
        predicted_policy="defer",
        prediction_rationale="Synthetic contract validation only.",
        initial_operator_choice="defer",
    )
    payload = registration.model_dump(mode="json")
    normalized = json.loads(canonical_preregistration_bytes(payload))
    assert normalized["verifier_quality_thresholds"] == thresholds

    store = DecisionRecordStore(tmp_path / "threshold-records.sqlite3", tmp_path)
    registered = store.create_preregistration(registration, tenant_id="tenant-a", actor_sub="synthetic-reviewer")
    linked_body = body.model_copy(update={
        "preregistration_id": registered["id"],
        "minimum_reduction_pct": 0,
        "minimum_acceptance_rate_pct": 0,
        "minimum_deadline_rate_pct": 0,
        "acceptance_noninferiority_margin_pct": 100,
        "deadline_noninferiority_margin_pct": 100,
        "planned_matched_block_count": 2,
        "verifier_quality_thresholds": VerifierQualityThresholds(**thresholds),
    })
    mismatched_body = linked_body.model_copy(update={
        "verifier_quality_thresholds": VerifierQualityThresholds(
            maximum_false_accept_upper_95_pct=99,
            maximum_false_reject_upper_95_pct=99,
        ),
    })
    with pytest.raises(ValueError, match="verifier_quality_thresholds must match the preregistration"):
        store.create(mismatched_body, tenant_id="tenant-a", actor_sub="synthetic-reviewer")
    saved = store.create(linked_body, tenant_id="tenant-a", actor_sub="synthetic-reviewer")
    assessment = saved["comparison"]["uncertainty"]["verifier_audit"]["quality_threshold_assessment"]
    assert assessment["status"] == "pending_independent_operator_approval"
    assert assessment["approval_status"] == "not_approved"
    assert assessment["decision_gate_effect"] == "none_informational_only"
    assert assessment["production_claims_allowed"] is False
    assert assessment["policies"]["aetherstack"]["false_accept_rate_among_verifier_pass_pct"]["status"] == "advisory_interval_below_bound"


def test_tampered_verifier_artifact_blocks_estimation(tmp_path):
    body = _fixture(tmp_path)
    audited = body.task_records[0].policies["aetherstack"].attempts[0].verifier_audit
    (tmp_path / audited.verifier_output_reference).write_text('{"result":"failed"}')
    integrity = _verified_attempt_sources(body, tmp_path)

    report = _verifier_audit_uncertainty(body, integrity)

    assert report["status"] == "not_estimated_source_bytes_unverified"
    assert report["policies"] == {}
    assert report["production_claims_allowed"] is False


def test_verifier_audit_stratum_must_match_the_recorded_verifier_result(tmp_path):
    with pytest.raises(ValidationError, match="verifier audit stratum"):
        TaskAttempt(
            attempt_number=1,
            spend_usd=0.1,
            automated_checks="passed",
            human_review="not_reviewed",
            patch_reference="data/evidence/patch.txt",
            patch_sha256="a" * 64,
            verifier_audit={
                "sampling_stratum": "verifier_fail",
                "sampling_design": "weighted_block_cluster",
                "sampling_plan_reference": "data/evidence/sampling-plan.json",
                "sampling_plan_sha256": "f" * 64,
                "inclusion_probability": 1,
                "adjudicated_truth": "acceptable",
                "reviewer_blinded": True,
                "policy_configuration_sha256": "d" * 64,
                "acceptance_rubric_reference": "data/evidence/rubric.json",
                "acceptance_rubric_sha256": "e" * 64,
                "verifier_output_reference": "data/evidence/verifier.json",
                "verifier_output_sha256": "b" * 64,
                "adjudication_reference": "data/evidence/review.json",
                "adjudication_sha256": "c" * 64,
            },
        )
