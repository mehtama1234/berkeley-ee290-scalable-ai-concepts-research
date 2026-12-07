from pathlib import Path
import hashlib
import base64
import json
import pytest
from datetime import datetime, timezone
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.preflight_decision_outcome import (
    _read_json, _verify_execution_observation, _verify_outcome_task_cohort, main, preflight,
)
from scripts.check_matched_trial_readiness import REQUIRED_FIELDS, freeze_protocol
from app.backend.decision_records import DecisionOutcomeEvidence
from pydantic import ValidationError
from scripts.sign_execution_observations import sign_manifest
from scripts.operator_key_custody_attestations import EXECUTOR_CUSTODY_SCOPE
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from app.backend.tests.test_trial_input_preflight import write_manifest, SYNTHETIC_EXECUTOR_PRIVATE_KEY
from app.backend.decision_records import _verify_saved_execution_evidence


ROOT = Path(__file__).resolve().parents[3]
PREREG = ROOT / "app/backend/tests/fixtures/frozen-trial-workbench-preregistration.synthetic.json"
OUTCOME = ROOT / "app/backend/tests/fixtures/decision-outcome-evidence-matched.json"


def test_preflight_reuses_ranked_record_and_never_claims_synthetic_outcome():
    report = preflight(PREREG, OUTCOME, ROOT)
    assert report["schema"] == "aetherstack.decision-outcome-preflight/1"
    assert report["status"] == "mechanics_only"
    assert report["preflight_only"] is True
    assert report["record_written"] is False
    assert report["source_integrity"]["source_bytes_verified"] is True
    assert report["outcome_evidence_verification"]["status"] == "verified"
    assert report["outcome_evidence_verification"]["metrics_reconciliation"] == "verified_matches_source"
    assert report["outcome_evidence_verification"]["matched_outcome_reconciliation"] == "verified"
    assert report["matched_block_plan_matches"] is True
    assert report["uncertainty"]["resamples"] == 10_000
    assert report["prediction_check_eligible"] is False
    assert report["execution_context_verification"]["verified"] is False
    assert report["execution_observation_verification"]["runner_authenticity_verified"] is False
    assert report["cost_rate_card_verification"]["verified"] is False
    assert report["prediction_eligibility"]["execution_context_verified"] is False
    assert report["prediction_eligibility"]["pinned_rate_card_reconciled"] is False
    assert report["prediction_assessment"]["status"] == "inconclusive"
    assert report["prediction_assessment"]["diagnostic_status"] == "reversed"
    assert report["next_measurement"]["action"] == "collect_measured_outcomes"
    assert [item["role"] for item in report["operator_handoff"]] == [
        "Decision owner", "Data steward and held-out custodian", "Policy owner", "Identity and platform operator",
    ]
    platform = report["operator_handoff"][-1]
    assert "AETHERSTACK_OIDC_ISSUER" in platform["required_configuration"]
    assert "aetherstack:gate:audit" in platform["production_gate_roles"]


def test_outcome_context_binding_requires_manifest_and_uniform_task_rows():
    value = json.loads(OUTCOME.read_text(encoding="utf-8"))
    value["execution_context_sha256"] = "a" * 64
    with pytest.raises(ValidationError, match="required together"):
        DecisionOutcomeEvidence.model_validate(value)

    value["trial_input_manifest_reference"] = "data/evidence/trial-inputs.json"
    value["trial_input_manifest_sha256"] = "b" * 64
    with pytest.raises(ValidationError, match="every outcome task"):
        DecisionOutcomeEvidence.model_validate(value)

    for task in value["task_records"]:
        task["execution_context_sha256"] = "a" * 64
    evidence = DecisionOutcomeEvidence.model_validate(value)
    assert evidence.execution_context_sha256 == "a" * 64


def test_outcome_task_rows_must_match_source_pinned_eligible_cohort(tmp_path):
    value = json.loads(OUTCOME.read_text(encoding="utf-8"))
    evidence = DecisionOutcomeEvidence.model_validate(value)
    artifacts = []
    for role, payload, reference in (
        ("workload_definition", {
            "schema": "aetherstack.workload-definition/1", "workload": "synthetic",
            "tasks": [{"task_id": row["task_id"], "task_sha256": row["task_sha256"]}
                      for row in value["task_records"]],
        }, "workload.json"),
        ("eligible_task_manifest", {
            "schema": "aetherstack.eligible-task-manifest/1", "workload_definition_sha256": "0" * 64,
            "eligible_task_ids": [row["task_id"] for row in value["task_records"]],
        }, "eligible.json"),
    ):
        raw = (json.dumps(payload, sort_keys=True) + "\n").encode()
        (tmp_path / reference).write_bytes(raw)
        artifacts.append({"role": role, "reference": reference,
                          "sha256": hashlib.sha256(raw).hexdigest()})
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"artifacts": artifacts}), encoding="utf-8")
    assert _verify_outcome_task_cohort(evidence, manifest_path, tmp_path)["verified"] is True

    value["task_records"][0]["task_id"] = "same-count-substituted-task"
    substituted = DecisionOutcomeEvidence.model_validate(value)
    report = _verify_outcome_task_cohort(substituted, manifest_path, tmp_path)
    assert report["status"] == "task_id_set_mismatch"
    assert report["verified"] is False


def test_saved_record_requires_verified_full_v2_execution_chain(tmp_path):
    from scripts.sign_execution_observations import sign_manifest as sign_observation_manifest

    evidence_root = tmp_path / "sources"
    evidence_root.mkdir()
    task_specs = []
    for index in (1, 2):
        task_bytes = f"synthetic task {index}\n".encode()
        task_hash = hashlib.sha256(task_bytes).hexdigest()
        task_specs.append({"task_id": f"synthetic-task-{index}", "task_sha256": task_hash})
    executor_pem = SYNTHETIC_EXECUTOR_PRIVATE_KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    executor_hash = hashlib.sha256(executor_pem).hexdigest()

    custody_signer = Ed25519PrivateKey.generate()
    custody_signer_pem = custody_signer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    custody_key_id = hashlib.sha256(custody_signer.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    trust_value = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-saved-record-custody-policy",
        "issued_at": "2026-01-01T00:00:00Z", "expires_at": "2098-01-01T00:00:00Z",
        "keys": [{"key_id": custody_key_id, "owner": "Synthetic Custody Reviewer",
                  "allowed_artifacts": ["operator_key_custody_attestation"],
                  "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
                  "revoked": False}],
    }
    trust_bytes = validate_and_canonicalize(json.dumps(trust_value).encode())
    trust_hash = hashlib.sha256(trust_bytes).hexdigest()

    trial_inputs_root = evidence_root / "trial-inputs"
    trial_inputs_root.mkdir()
    source_root, source_manifest_path, _ = write_manifest(
        trial_inputs_root, custody_trust_sha256=trust_hash, task_specs=task_specs,
    )
    report = __import__("scripts.preflight_trial_inputs", fromlist=["verify_trial_input_manifest"]).verify_trial_input_manifest(
        manifest_path=source_manifest_path, source_root=source_root,
    )
    assert report["source_pins_verified"] is True
    trial_evidence_root = source_root / "data/evidence"
    trial_evidence_root.mkdir(parents=True)
    manifest_path = trial_evidence_root / "trial-inputs.json"
    manifest_path.write_bytes(source_manifest_path.read_bytes())
    for spec in task_specs:
        (trial_evidence_root / f"{spec['task_id']}.txt").write_text(
            f"synthetic task {spec['task_id'].rsplit('-', 1)[1]}\n", encoding="utf-8",
        )
    public_key_path = trial_evidence_root / "executor-public.pem"
    public_key_path.write_bytes(executor_pem)
    custody_signer_path = trial_evidence_root / "custody-signer-public.pem"
    custody_signer_path.write_bytes(custody_signer_pem)
    trust_path = trial_evidence_root / "custody-trust.json"
    trust_path.write_bytes(trust_bytes)

    context_sha = report["execution_context_sha256"]
    environment_sha = next(item["sha256"] for item in report["verified_sources"] if item["role"] == "environment_snapshot")
    toolchain_sha = next(item["sha256"] for item in report["verified_sources"] if item["role"] == "model_toolchain_manifest")
    runtime_observations = []
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    for spec in task_specs:
        runtime_value = {
            "schema": "aetherstack.task-runtime-evidence/2", "run_id": "synthetic-saved-record-run",
            "task_id": spec["task_id"], "task_sha256": spec["task_sha256"],
            "environment_snapshot_sha256": environment_sha,
            "model_toolchain_manifest_sha256": toolchain_sha,
        }
        runtime_path = trial_evidence_root / f"runtime-{spec['task_id']}.json"
        runtime_path.write_text(json.dumps(runtime_value, sort_keys=True) + "\n", encoding="utf-8")
        runtime_observations.append({
            "task_id": spec["task_id"], "task_sha256": spec["task_sha256"],
            "environment_snapshot_sha256": environment_sha,
            "model_toolchain_manifest_sha256": toolchain_sha,
            "runtime_evidence_reference": f"data/evidence/{runtime_path.name}",
            "runtime_evidence_sha256": hashlib.sha256(runtime_path.read_bytes()).hexdigest(),
        })
    observation_value = {
        "schema": "aetherstack.execution-observations/2", "run_id": "synthetic-saved-record-run",
        "trial_input_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "execution_context_sha256": context_sha, "observations": runtime_observations,
    }
    observation_path = trial_evidence_root / "run-observations.json"
    signed_observation, executor_key_id, executor_hash = sign_observation_manifest(
        (json.dumps(observation_value, sort_keys=True) + "\n").encode(),
        SYNTHETIC_EXECUTOR_PRIVATE_KEY.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ),
    )
    observation_path.write_bytes(signed_observation)

    custody_receipt = {
        "schema": "aetherstack.operator-key-custody-attestation/1",
        "receipt_id": "synthetic-saved-record-custody", "attestor_id": "Synthetic Custody Reviewer",
        "attestor_role": "Independent Pin Witness", "attested_at": now,
        "key_owner_id": "Synthetic Executor", "key_id": executor_key_id, "key_algorithm": "Ed25519",
        "public_key_sha256": executor_hash, "provenance_method": "organization_hsm",
        "custody_scope": EXECUTOR_CUSTODY_SCOPE, "access_review_reference": "synthetic-review",
        "valid_until": "2098-01-01T00:00:00Z", "trust_manifest_sha256": trust_hash,
    }
    custody_receipt["receipt_sha256"] = canonical_digest(custody_receipt)
    receipt_path = trial_evidence_root / "custody-receipt.json"
    receipt_path.write_text(json.dumps(custody_receipt), encoding="utf-8")
    signature = {
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": "operator_key_custody_attestation",
        "artifact_sha256": custody_receipt["receipt_sha256"], "key_id": custody_key_id,
        "signature_base64": base64.b64encode(custody_signer.sign(
            f"aetherstack-external-governance-receipt-v1\0operator_key_custody_attestation\0{custody_receipt['receipt_sha256']}".encode()
        )).decode("ascii"),
    }
    signature_path = trial_evidence_root / "custody-signature.json"
    signature_path.write_text(json.dumps(signature), encoding="utf-8")
    proof = {
        "schema": "aetherstack.executor-key-custody-proof/1",
        "custody_receipt_reference": f"data/evidence/{receipt_path.name}",
        "custody_receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
        "custody_signature_reference": f"data/evidence/{signature_path.name}",
        "custody_signature_sha256": hashlib.sha256(signature_path.read_bytes()).hexdigest(),
        "custody_signer_public_key_reference": f"data/evidence/{custody_signer_path.name}",
        "custody_signer_public_key_sha256": hashlib.sha256(custody_signer_path.read_bytes()).hexdigest(),
        "executor_public_key_reference": f"data/evidence/{public_key_path.name}",
        "executor_public_key_sha256": executor_hash,
        "trust_manifest_reference": f"data/evidence/{trust_path.name}",
        "trust_manifest_sha256": trust_hash,
    }
    proof_path = trial_evidence_root / "custody-proof.json"
    proof_path.write_text(json.dumps(proof, sort_keys=True) + "\n", encoding="utf-8")

    task_policies = {name: {
        "submitted": False, "accepted": False, "on_time": False,
        "review_required": False, "human_interventions": 0, "attempts": [],
    } for name in ("incumbent", "servingPlanner", "aetherstack")}
    task_rows = [{
        "task_id": spec["task_id"], "block_id": "block-1",
        "task_reference": f"data/evidence/{spec['task_id']}.txt", "task_sha256": spec["task_sha256"],
        "execution_context_sha256": context_sha, "policies": task_policies,
    } for spec in task_specs]
    empty_metrics = {name: {"total_spend_usd": 0, "submitted": 0, "accepted": 0,
                            "on_time": 0, "accepted_on_time": 0, "human_interventions": 0}
                     for name in task_policies}
    record = {
        "schema_version": 1, "eligible_task_count": 2, "evidence_status": "measured",
        "policies": empty_metrics, "matched_blocks": [{
            "block_id": "block-1", "eligible_tasks": 2,
            "source_reference": f"data/evidence/{task_specs[0]['task_id']}.txt",
            "source_sha256": task_specs[0]["task_sha256"], "policies": empty_metrics,
        }], "task_records": task_rows,
        "trial_input_manifest_reference": "data/evidence/trial-inputs.json",
        "trial_input_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "execution_context_sha256": context_sha,
        "execution_observation_reference": f"data/evidence/{observation_path.name}",
        "execution_observation_sha256": hashlib.sha256(observation_path.read_bytes()).hexdigest(),
        "executor_custody_proof_reference": f"data/evidence/{proof_path.name}",
        "executor_custody_proof_sha256": hashlib.sha256(proof_path.read_bytes()).hexdigest(),
    }
    result = _verify_saved_execution_evidence(record, source_root, tenant_id="synthetic")
    assert result["status"] == "verified", result
    assert result["verified"] is True
    assert result["runner_authenticity_verified"] is True
    assert result["custody_verification"] == "verified"
    runtime_observation_path = source_root / runtime_observations[0]["runtime_evidence_reference"]
    runtime_observation_path.write_text('{"tampered":true}\n', encoding="utf-8")
    refreshed = _verify_saved_execution_evidence(record, source_root, tenant_id="synthetic")
    assert refreshed["verified"] is False
    assert refreshed["status"] != "verified"


def test_execution_observations_reconcile_and_verify_pinned_runner_signature(tmp_path):
    value = json.loads(OUTCOME.read_text(encoding="utf-8"))
    input_digest, context_digest = "d" * 64, "c" * 64
    environment_digest, toolchain_digest = "e" * 64, "f" * 64
    value.update({
        "trial_input_manifest_reference": "data/evidence/trial-inputs.json",
        "trial_input_manifest_sha256": input_digest,
        "execution_context_sha256": context_digest,
        "execution_observation_reference": "data/evidence/run-observations.json",
        "execution_observation_sha256": "0" * 64,
    })
    evidence_root = tmp_path / "data/evidence"
    evidence_root.mkdir(parents=True)
    observations = []
    for index, task in enumerate(value["task_records"]):
        task["execution_context_sha256"] = context_digest
        runtime_value = {
            "schema": "aetherstack.task-runtime-evidence/2",
            "run_id": "synthetic-run-1",
            "task_id": task["task_id"],
            "task_sha256": task["task_sha256"],
            "environment_snapshot_sha256": environment_digest,
            "model_toolchain_manifest_sha256": toolchain_digest,
        }
        runtime_reference = f"data/evidence/runtime-{index}.json"
        runtime_path = tmp_path / runtime_reference
        runtime_path.write_text(json.dumps(runtime_value, sort_keys=True) + "\n", encoding="utf-8")
        observations.append({
            "task_id": task["task_id"],
            "task_sha256": task["task_sha256"],
            "environment_snapshot_sha256": environment_digest,
            "model_toolchain_manifest_sha256": toolchain_digest,
            "runtime_evidence_reference": runtime_reference,
            "runtime_evidence_sha256": hashlib.sha256(runtime_path.read_bytes()).hexdigest(),
        })
    observation_value = {
        "schema": "aetherstack.execution-observations/2",
        "run_id": "synthetic-run-1",
        "trial_input_manifest_sha256": input_digest,
        "execution_context_sha256": context_digest,
        "observations": observations,
    }
    observation_path = evidence_root / "run-observations.json"
    observation_bytes = (json.dumps(observation_value, sort_keys=True) + "\n").encode()
    observation_path.write_bytes(observation_bytes)
    value["execution_observation_sha256"] = hashlib.sha256(observation_bytes).hexdigest()
    evidence = DecisionOutcomeEvidence.model_validate(value)

    report = _verify_execution_observation(
        evidence,
        observation_path=observation_path,
        source_root=tmp_path,
        tenant_id="synthetic",
        context_verification={
            "verified": True,
            "environment_snapshot_sha256": environment_digest,
            "model_toolchain_manifest_sha256": toolchain_digest,
        },
    )
    assert report["status"] == "source_pins_verified_unattested"
    assert report["source_pins_verified"] is True
    assert report["runner_authenticity_verified"] is False
    assert report["task_count"] == len(evidence.task_records)

    # Even a freshly re-pinned observation must fail if its runtime receipt
    # claims a different task payload from the frozen outcome row.
    runtime_path = tmp_path / observations[0]["runtime_evidence_reference"]
    runtime_value = json.loads(runtime_path.read_text(encoding="utf-8"))
    runtime_value["task_sha256"] = "9" * 64
    runtime_path.write_text(json.dumps(runtime_value, sort_keys=True) + "\n", encoding="utf-8")
    observations[0]["runtime_evidence_sha256"] = hashlib.sha256(runtime_path.read_bytes()).hexdigest()
    observation_path.write_text(json.dumps(observation_value, sort_keys=True) + "\n", encoding="utf-8")
    value["execution_observation_sha256"] = hashlib.sha256(observation_path.read_bytes()).hexdigest()
    mismatched_evidence = DecisionOutcomeEvidence.model_validate(value)
    mismatch_report = _verify_execution_observation(
        mismatched_evidence, observation_path=observation_path, source_root=tmp_path,
        tenant_id="synthetic",
        context_verification={
            "verified": True,
            "environment_snapshot_sha256": environment_digest,
            "model_toolchain_manifest_sha256": toolchain_digest,
        },
    )
    assert mismatch_report["status"] == "runtime_evidence_mismatch"
    assert mismatch_report["source_pins_verified"] is False
    runtime_value = json.loads(runtime_path.read_text(encoding="utf-8"))
    runtime_value["task_sha256"] = evidence.task_records[0].task_sha256.lower()
    runtime_path.write_text(json.dumps(runtime_value, sort_keys=True) + "\n", encoding="utf-8")
    observations[0]["runtime_evidence_sha256"] = hashlib.sha256(runtime_path.read_bytes()).hexdigest()
    observation_path.write_text(json.dumps(observation_value, sort_keys=True) + "\n", encoding="utf-8")
    value["execution_observation_sha256"] = hashlib.sha256(observation_path.read_bytes()).hexdigest()
    evidence = DecisionOutcomeEvidence.model_validate(value)

    private_key = Ed25519PrivateKey.from_private_bytes(
        hashlib.sha256(b"aetherstack-synthetic-observation-signing-key").digest()
    )
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_key_path = evidence_root / "executor-public.pem"
    public_key_path.write_bytes(public_pem)
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    signed_bytes, key_id, public_key_pin = sign_manifest(
        (json.dumps(observation_value, sort_keys=True) + "\n").encode(), private_pem,
    )
    observation_path.write_bytes(signed_bytes)
    value["execution_observation_sha256"] = hashlib.sha256(signed_bytes).hexdigest()
    signed_evidence = DecisionOutcomeEvidence.model_validate(value)
    custody_signer = Ed25519PrivateKey.generate()
    custody_signer_pem = custody_signer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    custody_signer_path = evidence_root / "custody-signer-public.pem"
    custody_signer_path.write_bytes(custody_signer_pem)
    custody_key_id = hashlib.sha256(custody_signer.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    trust_value = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-executor-custody-policy",
        "issued_at": "2026-01-01T00:00:00Z",
        "expires_at": "2098-01-01T00:00:00Z",
        "keys": [{
            "key_id": custody_key_id,
            "owner": "Independent Key Reviewer",
            "allowed_artifacts": ["operator_key_custody_attestation"],
            "valid_from": "2020-01-01T00:00:00Z",
            "valid_until": "2099-01-01T00:00:00Z",
            "revoked": False,
        }],
    }
    trust_bytes = validate_and_canonicalize(json.dumps(trust_value).encode())
    trust_path = evidence_root / "executor-custody-trust.json"
    trust_path.write_bytes(trust_bytes)
    trust_digest = hashlib.sha256(trust_bytes).hexdigest()
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    custody_value = {
        "schema": "aetherstack.operator-key-custody-attestation/1",
        "receipt_id": "synthetic-executor-custody-1",
        "attestor_id": "Independent Key Reviewer",
        "attestor_role": "Independent Pin Witness",
        "attested_at": now,
        "key_owner_id": "Synthetic Executor Operator",
        "key_id": key_id,
        "key_algorithm": "Ed25519",
        "public_key_sha256": public_key_pin,
        "provenance_method": "organization_hsm",
        "custody_scope": EXECUTOR_CUSTODY_SCOPE,
        "access_review_reference": "synthetic-access-review-1",
        "valid_until": "2098-01-01T00:00:00Z",
        "trust_manifest_sha256": trust_digest,
    }
    custody_value["receipt_sha256"] = canonical_digest(custody_value)
    custody_receipt_path = evidence_root / "executor-custody-receipt.json"
    custody_receipt_path.write_text(json.dumps(custody_value), encoding="utf-8")
    custody_signature_value = {
        "schema": "aetherstack.external-governance-receipt-signature/1",
        "algorithm": "Ed25519",
        "artifact_kind": "operator_key_custody_attestation",
        "artifact_sha256": custody_value["receipt_sha256"],
        "key_id": custody_key_id,
        "signature_base64": base64.b64encode(custody_signer.sign(
            f"aetherstack-external-governance-receipt-v1\0operator_key_custody_attestation\0{custody_value['receipt_sha256']}".encode()
        )).decode("ascii"),
    }
    custody_signature_path = evidence_root / "executor-custody-signature.json"
    custody_signature_path.write_text(json.dumps(custody_signature_value), encoding="utf-8")
    proof_value = {
        "schema": "aetherstack.executor-key-custody-proof/1",
        "custody_receipt_reference": "data/evidence/executor-custody-receipt.json",
        "custody_receipt_sha256": hashlib.sha256(custody_receipt_path.read_bytes()).hexdigest(),
        "custody_signature_reference": "data/evidence/executor-custody-signature.json",
        "custody_signature_sha256": hashlib.sha256(custody_signature_path.read_bytes()).hexdigest(),
        "custody_signer_public_key_reference": "data/evidence/custody-signer-public.pem",
        "custody_signer_public_key_sha256": hashlib.sha256(custody_signer_path.read_bytes()).hexdigest(),
        "executor_public_key_reference": "data/evidence/executor-public.pem",
        "executor_public_key_sha256": public_key_pin,
        "trust_manifest_reference": "data/evidence/executor-custody-trust.json",
        "trust_manifest_sha256": trust_digest,
    }
    proof_path = evidence_root / "executor-custody-proof.json"
    proof_bytes = (json.dumps(proof_value, sort_keys=True) + "\n").encode()
    proof_path.write_bytes(proof_bytes)
    value["executor_custody_proof_reference"] = "data/evidence/executor-custody-proof.json"
    value["executor_custody_proof_sha256"] = hashlib.sha256(proof_bytes).hexdigest()
    signed_evidence = DecisionOutcomeEvidence.model_validate(value)
    signed_report = _verify_execution_observation(
        signed_evidence,
        observation_path=observation_path,
        source_root=tmp_path,
        tenant_id="synthetic",
        context_verification={
            "verified": True,
            "environment_snapshot_sha256": environment_digest,
            "model_toolchain_manifest_sha256": toolchain_digest,
            "executor_signing_key_sha256": public_key_pin,
            "executor_custody_trust_manifest_sha256": trust_digest,
        },
        executor_public_key_path=public_key_path,
        executor_custody_proof_path=proof_path,
    )
    assert signed_report["status"] == "signature_verified", signed_report["custody_verification"]
    assert signed_report["runner_authenticity_verified"] is True
    assert signed_report["executor_key_id"] == key_id
    assert signed_report["custody_verification"]["custody_authenticated"] is True
    wrong_trust_report = _verify_execution_observation(
        signed_evidence,
        observation_path=observation_path,
        source_root=tmp_path,
        tenant_id="synthetic",
        context_verification={
            "verified": True,
            "environment_snapshot_sha256": environment_digest,
            "model_toolchain_manifest_sha256": toolchain_digest,
            "executor_signing_key_sha256": public_key_pin,
            "executor_custody_trust_manifest_sha256": "0" * 64,
        },
        executor_public_key_path=public_key_path,
        executor_custody_proof_path=proof_path,
    )
    assert wrong_trust_report["runner_authenticity_verified"] is False
    assert wrong_trust_report["custody_verification"]["custody_authenticated"] is False


def test_preflight_rejects_duplicate_properties(tmp_path):
    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text('{"schema_version":2,"schema_version":2}', encoding="utf-8")
    try:
        preflight(duplicate, OUTCOME, ROOT)
    except ValueError as exc:
        assert "duplicate JSON property" in str(exc)
    else:
        raise AssertionError("duplicate JSON property unexpectedly passed")


def test_json_intake_rejects_symlinked_paths_and_oversized_documents(tmp_path):
    linked_file = tmp_path / "linked.json"
    linked_file.symlink_to(PREREG)
    with pytest.raises(OSError):
        _read_json(linked_file)

    real_parent = tmp_path / "real-parent"
    real_parent.mkdir()
    (real_parent / "input.json").write_bytes(PREREG.read_bytes())
    linked_parent = tmp_path / "linked-parent"
    linked_parent.symlink_to(real_parent, target_is_directory=True)
    with pytest.raises(OSError):
        _read_json(linked_parent / "input.json")

    oversized = tmp_path / "oversized.json"
    oversized.write_bytes(b" " * 5)
    with pytest.raises(ValueError, match="exceeds"):
        _read_json(oversized, limit=4)


def test_preflight_blocks_outcome_file_that_api_cannot_reference(tmp_path):
    external_outcome = tmp_path / "outcome.json"
    external_outcome.write_bytes(OUTCOME.read_bytes())
    report = preflight(PREREG, external_outcome, ROOT)
    assert report["outcome_evidence_reference"] is None
    assert report["outcome_evidence_verification"]["source_bytes_verified"] is False
    assert report["status"] == "blocked"


def test_cli_exit_codes_distinguish_mechanics_from_blocked_registration(tmp_path, capsys):
    common = [
        "--preregistration", str(PREREG), "--outcome", str(OUTCOME),
        "--source-root", str(ROOT),
    ]
    assert main(common) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "mechanics_only"
    assert report["prediction_assessment"]["status"] == "inconclusive"

    prereg_value = json.loads(PREREG.read_text(encoding="utf-8"))
    prereg_value["frozen_trial_protocol_sha256"] = "a" * 64
    linked = tmp_path / "linked.json"
    linked.write_text(json.dumps(prereg_value), encoding="utf-8")
    assert main([
        "--preregistration", str(linked), "--outcome", str(OUTCOME),
        "--source-root", str(ROOT),
    ]) == 2
    blocked = json.loads(capsys.readouterr().out)
    assert blocked["status"] == "blocked"


def test_linked_freeze_requires_tenant_context(tmp_path):
    value = json.loads(PREREG.read_text(encoding="utf-8"))
    value["frozen_trial_protocol_sha256"] = "a" * 64
    linked = tmp_path / "linked-preregistration.json"
    linked.write_text(json.dumps(value), encoding="utf-8")
    report = preflight(linked, OUTCOME, ROOT)
    assert report["frozen_protocol_integrity"] == "unverified_tenant_required"
    assert report["status"] == "blocked"


def test_preflight_rejects_freeze_bundle_bound_to_different_protocol(tmp_path):
    value = json.loads(PREREG.read_text(encoding="utf-8"))
    value["frozen_trial_protocol_sha256"] = "8e7bcdb90dcce02cc319b524186e204765d3d76b104173846f6e644779113614"
    linked = tmp_path / "linked-preregistration.json"
    linked.write_text(json.dumps(value), encoding="utf-8")
    report = preflight(
        linked, OUTCOME, ROOT, "local",
        ROOT / "app/backend/tests/fixtures/frozen-trial-registrations",
    )
    assert report["frozen_protocol_integrity"] == "invalid"
    assert report["status"] == "blocked"


def test_protocol_hash_argument_cannot_override_a_conflicting_preregistration(tmp_path):
    value = json.loads(PREREG.read_text(encoding="utf-8"))
    value["frozen_trial_protocol_sha256"] = "a" * 64
    linked = tmp_path / "linked-preregistration.json"
    linked.write_text(json.dumps(value), encoding="utf-8")
    report = preflight(linked, OUTCOME, ROOT, protocol_sha256="b" * 64)
    assert report["frozen_protocol_integrity"] == "hash_argument_mismatch"
    assert report["status"] == "blocked"


def test_unbound_export_can_be_verified_against_valid_tenant_freeze(tmp_path):
    prereg_value = {
        "schema_version": 2, "workload": "synthetic fixed cohort",
        "acceptance_rule": "synthetic acceptance rule", "deadline_rule": "synthetic deadline rule",
        "reversal_condition": "retain incumbent if inconclusive", "eligible_task_count": 2,
        "minimum_reduction_pct": 10, "minimum_acceptance_rate_pct": 50,
        "minimum_deadline_rate_pct": 50, "acceptance_noninferiority_margin_pct": 0,
        "deadline_noninferiority_margin_pct": 0, "bootstrap_seed": 290,
        "planned_matched_block_count": 2, "predicted_policy": "defer",
        "prediction_rationale": "synthetic fixture", "initial_operator_choice": "defer",
    }
    mirrored = {
        "Eligible task count": "2", "Workload and task population": prereg_value["workload"],
        "Acceptance rule": prereg_value["acceptance_rule"], "Deadline rule": prereg_value["deadline_rule"],
        "Reversal condition": prereg_value["reversal_condition"],
        "Minimum worthwhile cost improvement": "10%",
        "Acceptance non-inferiority margin": "0%", "Deadline non-inferiority margin": "0%",
        "Bootstrap method and seed": "paired block bootstrap, 10000 resamples, seed=290",
    }
    protocol = tmp_path / "protocol.md"
    protocol.write_text(
        "| Field | Required value |\n|---|---|\n" + "".join(
            f"| {field} | {mirrored.get(field, '[computed by freezer]' if field in {'Workbench preregistration SHA-256', 'Planned independent matched-block count'} else f'synthetic protocol value {index}')} |\n"
            for index, field in enumerate(REQUIRED_FIELDS)
        ),
        encoding="utf-8",
    )
    preregistration = tmp_path / "export.json"
    preregistration.write_text(json.dumps(prereg_value), encoding="utf-8")
    registration_root = tmp_path / "registrations"
    frozen = freeze_protocol(
        protocol, registration_root, tenant_id="team-alpha",
        workbench_preregistration_json=preregistration,
    )
    report = preflight(
        preregistration, OUTCOME, ROOT, "team-alpha", registration_root,
        frozen["protocol_sha256"],
    )
    assert report["frozen_protocol_integrity"] == "verified"
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["status"] == "mechanics_only"
