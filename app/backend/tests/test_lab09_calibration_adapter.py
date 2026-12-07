import hashlib
import base64
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from scripts import calibrate_lab09_scenario as calibration
from scripts.verify_lab09_calibration_estimate import verify_artifact
from scripts.check_lab09_calibration_review_packet import create_packet, check_packet
from scripts.lab09_calibration_review import create_attestation, sign_attestation, verify_attestation
from scripts.index_external_governance_receipt import append_governance_receipt
from scripts.propose_lab09_calibration import create_proposal, verify_proposal
from scripts.accept_lab09_configuration_proposal import create_acceptance, sign_acceptance, verify_acceptance
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.source_evidence_contract import build_receipt
from scripts.source_evidence_rights_decision import create_decision, sign_decision
from scripts.lab09_split_custody import create_attestation as create_split_custody_attestation, sign_attestation as sign_split_custody_attestation
from scripts.lab09_runtime_trust_pin import (create_runtime_pin, verify_runtime_pin,
    create_custody_approval, sign_custody_approval)
from scripts import lab09_runtime_pin_origin_review as pin_origin_review
from scripts import lab09_runtime_pin_origin_review_registry as pin_review_registry
from scripts import lab09_runtime_pin_review_deployment_policy as pin_deployment_policy
from scripts import lab09_runtime_pin_review_deployment_policy_registry as pin_policy_registry
from scripts import lab09_runtime_pin_review_deployment_policy_succession_anchor as succession_anchor
from app.backend.lab09_runtime_pin_review_status import load_status as load_lab09_pin_status
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import os
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[3]


def _write(root: Path, reference: str, value: object) -> str:
    path = root / reference
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value, bytes) else (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _fixture(tmp_path: Path) -> tuple[dict, Path, dict[str, str]]:
    root = tmp_path / "evidence"
    config_pins = {}
    for arm in ("incumbent", "servingPlanner", "aetherstack"):
        reference = f"data/evidence/configs/{arm}.json"
        digest = _write(root, reference, {"arm": arm, "version": "synthetic-v1"})
        config_pins[arm] = {"source_reference": reference, "source_sha256": digest}
    prereg = {
        "schema_version": 6,
        "workload": "synthetic calibration cohort",
        "acceptance_rule": "blinded rubric adjudication",
        "deadline_rule": "not used for this calibration estimate",
        "reversal_condition": "discard estimate if labels or sources drift",
        "eligible_task_count": 4,
        "minimum_reduction_pct": 0.0,
        "minimum_acceptance_rate_pct": 0.0,
        "minimum_deadline_rate_pct": 0.0,
        "acceptance_noninferiority_margin_pct": 0.0,
        "deadline_noninferiority_margin_pct": 0.0,
        "verifier_quality_thresholds": None,
        "bootstrap_seed": 290,
        "planned_matched_block_count": 2,
        "predicted_policy": "defer",
        "prediction_rationale": "synthetic fixture only",
        "initial_operator_choice": "defer",
        "lab09_scenario_configuration": {
            "interactive_batch_size": 64,
            "large_model_single_sample_success_pct": 62,
            "compact_model_single_sample_success_pct": 28,
            "compact_attempt_cost_ratio": 0.035,
            "test_time_samples": 8,
            "verifier_noise_penalty_pct": 35,
        },
        "policy_configurations": config_pins,
    }
    prereg_ref = "data/evidence/preregistration.json"
    prereg_sha = _write(root, prereg_ref, prereg)
    rubric_ref = "data/evidence/acceptance-rubric.json"
    rubric_sha = _write(root, rubric_ref, {"rubric": "synthetic blinded adjudication fixture"})
    rates_ref = "data/evidence/cost-rate-card.json"
    rates_sha = _write(root, rates_ref, {"rate_card": "synthetic metered attempt costs"})
    manifest_ref = "data/evidence/calibration-cohort.json"
    task_ids = ["task-0", "task-1", "task-2", "task-3"]
    block_ids = ["block-a", "block-a", "block-b", "block-b"]
    manifest = {
        "schema": "aetherstack.lab09-calibration-cohort/1",
        "calibration_cohort_id": "calibration-synthetic",
        "confirmatory_cohort_id": "confirmatory-heldout",
        "preregistration_sha256": prereg_sha,
        "calibration_task_ids": task_ids,
        "confirmatory_task_ids": ["heldout-1", "heldout-2"],
        "calibration_block_ids": ["block-a", "block-b"],
    }
    manifest_sha = _write(root, manifest_ref, manifest)
    tasks = []
    source_refs = {}
    large_successes = [True, True, True, False]
    compact_successes = [True, False, True, False]
    for index, (task_id, block_id) in enumerate(zip(task_ids, block_ids)):
        task_ref = f"data/evidence/tasks/{task_id}.json"
        task_sha = _write(root, task_ref, {"task_id": task_id, "content": f"synthetic-{task_id}"})
        outcome_ref = "data/evidence/adjudications.json"
        cost_ref = "data/evidence/attempt-costs.json"
        outcome_rows = json.loads((root / outcome_ref).read_text())["outcomes"] if (root / outcome_ref).exists() else []
        cost_rows = json.loads((root / cost_ref).read_text())["costs"] if (root / cost_ref).exists() else []
        outcome_rows.append({
            "task_id": task_id,
            "reviewer_blinded_to_policy": True,
            "rubric_sha256": rubric_sha,
            "large_model_first_sample_acceptable": large_successes[index],
            "compact_model_first_sample_acceptable": compact_successes[index],
        })
        cost_rows.append({
            "task_id": task_id, "rate_card_sha256": rates_sha,
            "cost_attribution_complete": True, "cost_basis": "metered",
            "large_model_first_attempt_cost_usd": 4.0,
            "compact_model_first_attempt_cost_usd": 2.0,
        })
        outcome_sha = _write(root, outcome_ref, {"outcomes": outcome_rows})
        cost_sha = _write(root, cost_ref, {"costs": cost_rows})
        tasks.append({
            "task_id": task_id, "block_id": block_id,
            "task_source_reference": task_ref, "task_source_sha256": task_sha,
            "outcome_source_reference": outcome_ref, "outcome_source_sha256": outcome_sha,
            "outcome_json_pointer": f"/outcomes/{index}",
            "cost_source_reference": cost_ref, "cost_source_sha256": cost_sha,
            "cost_json_pointer": f"/costs/{index}",
        })
        source_refs[task_id] = (outcome_ref, cost_ref)
    outcome_sha = hashlib.sha256((root / "data/evidence/adjudications.json").read_bytes()).hexdigest()
    cost_sha = hashlib.sha256((root / "data/evidence/attempt-costs.json").read_bytes()).hexdigest()
    for task in tasks:
        task["outcome_source_sha256"] = outcome_sha
        task["cost_source_sha256"] = cost_sha
    bundle = {
        "schema": "aetherstack.lab09-calibration-input/1",
        "calibration_cohort_id": "calibration-synthetic",
        "confirmatory_cohort_id": "confirmatory-heldout",
        "preregistration_sha256": prereg_sha,
        "bootstrap_seed": 290,
        "preregistration": {"source_reference": prereg_ref, "source_sha256": prereg_sha},
        "acceptance_rubric": {"source_reference": rubric_ref, "source_sha256": rubric_sha},
        "cost_rate_card": {"source_reference": rates_ref, "source_sha256": rates_sha},
        "large_model_arm": "incumbent",
        "large_model_configuration": config_pins["incumbent"],
        "compact_model_arm": "aetherstack",
        "compact_model_configuration": config_pins["aetherstack"],
        "cohort_manifest": {"source_reference": manifest_ref, "source_sha256": manifest_sha},
        "tasks": tasks,
    }
    return bundle, root, source_refs


def test_lab09_calibration_estimates_use_matched_blocks_and_stay_unpromoted(tmp_path):
    bundle, source_root, _ = _fixture(tmp_path)

    artifact = calibration.calibrate(bundle, source_root)

    assert artifact["estimates"]["large_model_single_sample_success_pct"]["estimate"] == 75
    assert artifact["estimates"]["compact_model_single_sample_success_pct"]["estimate"] == 50
    assert artifact["estimates"]["compact_attempt_cost_ratio"]["estimate"] == 0.5
    assert artifact["independent_block_count"] == 2
    assert artifact["policy_arm_bindings"]["large_model_arm"] == "incumbent"
    assert artifact["policy_arm_bindings"]["compact_model_arm"] == "aetherstack"
    assert artifact["limitations"]["promotion_eligible"] is False
    assert artifact["limitations"]["source_rights_verified"] is False
    assert artifact["limitations"]["held_out_execution_authorized"] is False
    schema = json.loads((ROOT / "vision/schemas/lab09-calibration-estimate-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(artifact)
    verification = verify_artifact(artifact, bundle, source_root)
    assert verification["valid"] is True
    tampered = json.loads(json.dumps(artifact))
    tampered["estimates"]["compact_attempt_cost_ratio"]["estimate"] = 0.7
    tampered["artifact_sha256"] = calibration._digest({key: value for key, value in tampered.items() if key != "artifact_sha256"})
    with pytest.raises(ValueError, match="does not match recomputed"):
        verify_artifact(tampered, bundle, source_root)


def test_lab09_calibration_accepts_v10_v11_and_v12_input_schema_versions():
    assert "aetherstack.lab09-calibration-input/10" in calibration.SUPPORTED_BUNDLE_SCHEMAS
    assert "aetherstack.lab09-calibration-input/11" in calibration.SUPPORTED_BUNDLE_SCHEMAS
    assert "aetherstack.lab09-calibration-input/12" in calibration.SUPPORTED_BUNDLE_SCHEMAS


def test_lab09_v2_requires_and_verifies_signed_rights_for_exact_cohort_manifest(tmp_path, monkeypatch):
    bundle, source_root, _ = _fixture(tmp_path)
    manifest_raw = (source_root / bundle["cohort_manifest"]["source_reference"]).read_bytes()
    now = datetime.now(timezone.utc)
    rights_key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "rights-private.pem"
    private_path.write_bytes(rights_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_der = rights_key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    public_pem = rights_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    trust = {"schema":"aetherstack.trial-readiness-trust-manifest/1", "manifest_id":"synthetic-rights",
        "issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":key_id,"owner":"synthetic steward","allowed_artifacts":["source_evidence_rights_decision"],
            "valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    receipt = build_receipt(metadata={"evidence_id":"cohort-manifest","source_reference":"synthetic://cohort/manifest",
        "source_class":"private","retrieved_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "retrieved_by":"synthetic fixture","retrieval_method":"manual_export","inspection_scope":"complete_source_read",
        "data_rights":{"status":"pending","authorized_uses":[],"basis_reference":None,"decision_owner":None,
            "decided_at":None,"authority_sha256":None}}, content=manifest_raw, now=now)
    receipt_ref="rights/cohort-receipt.json"; receipt_sha=_write(source_root,receipt_ref,receipt)
    decision=create_decision(decision_id="cohort-use",decision_owner="synthetic steward",basis_reference="synthetic://basis/1",
        source_evidence_receipt_sha256=receipt["receipt_sha256"],content_sha256=receipt["content_sha256"],
        requested_use="internal_evaluation",decision="permitted",valid_for_seconds=1800,now=now)
    decision_ref="rights/decision.json"; decision_sha=_write(source_root,decision_ref,decision)
    signature=sign_decision(decision_path=source_root/decision_ref,private_key_path=private_path)
    signature_ref="rights/signature.json"; signature_sha=_write(source_root,signature_ref,signature)
    public_ref="rights/public.pem"; public_sha=_write(source_root,public_ref,public_pem)
    trust_ref="rights/trust.json"; trust_sha=_write(source_root,trust_ref,trust)
    bundle.update({"schema":"aetherstack.lab09-calibration-input/2",
        "cohort_manifest_receipt":{"source_reference":receipt_ref,"source_sha256":receipt_sha},
        "rights_decision":{"source_reference":decision_ref,"source_sha256":decision_sha},
        "rights_decision_signature":{"source_reference":signature_ref,"source_sha256":signature_sha},
        "rights_decision_public_key":{"source_reference":public_ref,"source_sha256":public_sha},
        "rights_decision_trust_manifest":{"source_reference":trust_ref,"source_sha256":trust_sha},
        "rights_decision_trust_manifest_sha256":trust_sha})
    estimate=calibration.calibrate(bundle,source_root)
    assert estimate["source_rights_evidence"]["cohort_manifest_rights_decision_verified"] is True
    assert estimate["source_rights_evidence"]["internal_evaluation_use_permitted"] is True
    assert estimate["source_rights_evidence"]["production_data_rights_gate"] is False
    assert estimate["limitations"]["source_rights_verified"] is False
    assert estimate["limitations"]["held_out_execution_authorized"] is False
    custody_key=Ed25519PrivateKey.generate()
    custody_private=tmp_path/"custody-private.pem"
    custody_private.write_bytes(custody_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    custody_public_der=custody_key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    custody_public_pem=custody_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    custody_key_id=hashlib.sha256(custody_public_der).hexdigest()
    custody_trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"synthetic-custody",
        "issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":custody_key_id,"owner":"synthetic custodian","allowed_artifacts":["lab09_split_custody_attestation"],
            "valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    custody_trust_ref="custody/trust.json"; custody_trust_sha=_write(source_root,custody_trust_ref,custody_trust)
    custody_public_ref="custody/public.pem"; custody_public_sha=_write(source_root,custody_public_ref,custody_public_pem)
    custody=create_split_custody_attestation(source_root/bundle["cohort_manifest"]["source_reference"],
        attestation_id="synthetic-split-001",custodian_id="synthetic custodian",
        custody_controls_reference="synthetic://controls/1",access_policy_reference="synthetic://access/1",
        trust_manifest_sha256=custody_trust_sha,now=now)
    custody_ref="custody/attestation.json"; custody_sha=_write(source_root,custody_ref,custody)
    custody_signature=sign_split_custody_attestation(source_root/custody_ref,custody_private)
    custody_signature_ref="custody/signature.json"; custody_signature_sha=_write(source_root,custody_signature_ref,custody_signature)
    bundle["schema"]="aetherstack.lab09-calibration-input/3"
    bundle.update({"split_custody_attestation":{"source_reference":custody_ref,"source_sha256":custody_sha},
        "split_custody_signature":{"source_reference":custody_signature_ref,"source_sha256":custody_signature_sha},
        "split_custody_public_key":{"source_reference":custody_public_ref,"source_sha256":custody_public_sha},
        "split_custody_trust_manifest":{"source_reference":custody_trust_ref,"source_sha256":custody_trust_sha},
        "split_custody_trust_manifest_sha256":custody_trust_sha})
    estimate=calibration.calibrate(bundle,source_root)
    assert estimate["split_custody_evidence"]["attestation_signature_verified"] is True
    assert estimate["split_custody_evidence"]["commitments_match_manifest"] is True
    assert estimate["split_custody_evidence"]["split_custody_verified"] is False
    assert estimate["split_custody_evidence"]["held_out_execution_authorized"] is False
    assert verify_artifact(estimate,bundle,source_root)["valid"] is True
    approval_key=Ed25519PrivateKey.generate()
    approval_private=tmp_path/"pin-approval-private.pem"
    approval_private.write_bytes(approval_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    approval_public_der=approval_key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    approval_public_pem=approval_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    approval_key_id=hashlib.sha256(approval_public_der).hexdigest()
    approval_base={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"synthetic-approval-base",
        "issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":approval_key_id,"owner":"synthetic pin approver",
            "allowed_artifacts":["trust_manifest_pin_approval_receipt"],
            "valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    approval_base_ref="pin-approval/base.json"; approval_base_sha=_write(source_root,approval_base_ref,approval_base)
    approval_public_ref="pin-approval/public.pem"; approval_public_sha=_write(source_root,approval_public_ref,approval_public_pem)
    generated_approvals={}
    for label,candidate_ref,candidate_sha in (("source_rights",trust_ref,trust_sha),("split_custody",custody_trust_ref,custody_trust_sha)):
        candidate=json.loads((source_root/candidate_ref).read_text())
        rollover={"schema":"aetherstack.trust-manifest-rollover-packet/1",
            "current":{"manifest_id":approval_base["manifest_id"],"sha256":approval_base_sha},
            "proposed":{"manifest_id":candidate["manifest_id"],"sha256":candidate_sha},
            "transition_review":{"fixture":"synthetic-only"},"exact_bytes_match_supplied_digests":True,
            "current_pin_provenance_authenticated":False,"proposed_pin_independently_approved":False,
            "proposed_manifest_activated":False,"authorization_changed":False}
        rollover["rollover_packet_sha256"]=canonical_digest(rollover)
        rollover_ref=f"pin-approval/{label}-rollover.json"; rollover_sha=_write(source_root,rollover_ref,rollover)
        receipt={"schema":"aetherstack.trust-manifest-pin-approval-receipt/1","receipt_id":f"{label}-approval",
            "approver_id":"synthetic pin approver","approved_at":now.isoformat().replace("+00:00","Z"),
            "approval_reference":"synthetic://approval/fixture","rollover_packet_sha256":rollover["rollover_packet_sha256"],
            "manifest_id":candidate["manifest_id"],"manifest_sha256":candidate_sha,
            "previous_manifest_sha256":approval_base_sha,"decision":"approved"}
        receipt["receipt_sha256"]=canonical_digest(receipt)
        receipt_ref=f"pin-approval/{label}-receipt.json"; receipt_sha=_write(source_root,receipt_ref,receipt)
        signature_bytes=approval_key.sign(f"aetherstack-external-governance-receipt-v1\0trust_manifest_pin_approval_receipt\0{receipt['receipt_sha256']}".encode())
        signature={"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
            "artifact_kind":"trust_manifest_pin_approval_receipt","artifact_sha256":receipt["receipt_sha256"],
            "key_id":approval_key_id,"signature_base64":base64.b64encode(signature_bytes).decode()}
        signature_ref=f"pin-approval/{label}-signature.json"; signature_sha=_write(source_root,signature_ref,signature)
        generated_approvals[label]={"receipt":{"source_reference":receipt_ref,"source_sha256":receipt_sha},
            "signature":{"source_reference":signature_ref,"source_sha256":signature_sha},
            "rollover":{"source_reference":rollover_ref,"source_sha256":rollover_sha}}
    bundle["schema"]="aetherstack.lab09-calibration-input/4"
    bundle.update({"trust_pin_approval_trust_manifest":{"source_reference":approval_base_ref,"source_sha256":approval_base_sha},
        "trust_pin_approval_trust_manifest_sha256":approval_base_sha,
        "trust_pin_approval_public_key":{"source_reference":approval_public_ref,"source_sha256":approval_public_sha},
        "source_rights_pin_approval":generated_approvals["source_rights"]["receipt"],
        "source_rights_pin_approval_signature":generated_approvals["source_rights"]["signature"],
        "source_rights_pin_rollover_packet":generated_approvals["source_rights"]["rollover"],
        "split_custody_pin_approval":generated_approvals["split_custody"]["receipt"],
        "split_custody_pin_approval_signature":generated_approvals["split_custody"]["signature"],
        "split_custody_pin_rollover_packet":generated_approvals["split_custody"]["rollover"]})
    estimate=calibration.calibrate(bundle,source_root)
    assert estimate["trust_pin_provenance_evidence"]["source_rights_manifest_approval_verified"] is True
    assert estimate["trust_pin_provenance_evidence"]["split_custody_manifest_approval_verified"] is True
    assert estimate["trust_pin_provenance_evidence"]["approval_signer_trust_manifest_origin_independently_verified"] is False
    assert verify_artifact(estimate,bundle,source_root)["valid"] is True
    runtime_pin=create_runtime_pin(approval_policy_manifest_sha256=approval_base_sha,
        pinned_by="synthetic runtime operator",approval_reference="synthetic://runtime-pin/1",now=now)
    runtime_pin_path=tmp_path/"runtime-pins"/"lab09-approval-trust-pin.json"
    runtime_pin_path.parent.mkdir(parents=True)
    runtime_pin_raw=(json.dumps(runtime_pin,sort_keys=True,indent=2)+"\n").encode()
    runtime_pin_path.write_bytes(runtime_pin_raw)
    runtime_pin_sha=hashlib.sha256(runtime_pin_raw).hexdigest()
    with pytest.raises(ValueError,match="file_digest_mismatch"):
        verify_runtime_pin(runtime_pin_path,"0"*64,approval_base_sha,now=now)
    with pytest.raises(ValueError,match="does_not_match_approval_policy"):
        verify_runtime_pin(runtime_pin_path,runtime_pin_sha,"f"*64,now=now)
    bundle["schema"]="aetherstack.lab09-calibration-input/5"
    estimate=calibration.calibrate(bundle,source_root,approval_trust_runtime_pin=runtime_pin_path,
        approval_trust_runtime_pin_sha256=runtime_pin_sha)
    provenance=estimate["trust_pin_provenance_evidence"]
    assert provenance["approval_signer_trust_manifest_runtime_pin_matched"] is True
    assert provenance["approval_signer_trust_manifest_origin_independently_verified"] is False
    assert provenance["approval_trust_runtime_pin_read_only_mount_verified"] is False
    with pytest.raises(ValueError,match="requires an externally supplied"):
        calibration.calibrate(bundle,source_root)
    bundle_runtime_pin=source_root/"runtime-pin.json"; bundle_runtime_pin.write_bytes(runtime_pin_raw)
    with pytest.raises(ValueError,match="must be outside the source bundle"):
        calibration.calibrate(bundle,source_root,approval_trust_runtime_pin=bundle_runtime_pin,
            approval_trust_runtime_pin_sha256=runtime_pin_sha)
    bundle_runtime_pin.unlink()
    assert verify_artifact(estimate,bundle,source_root,approval_trust_runtime_pin=runtime_pin_path,
        approval_trust_runtime_pin_sha256=runtime_pin_sha)["valid"] is True
    bundle["schema"]="aetherstack.lab09-calibration-input/6"
    external=tmp_path/"runtime-custody"; external.mkdir()
    runtime_custody_key=Ed25519PrivateKey.generate()
    runtime_custody_private=external/"custodian-private.pem"
    runtime_custody_private.write_bytes(runtime_custody_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    runtime_custody_public=runtime_custody_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    runtime_custody_public_path=external/"custodian-public.pem"
    runtime_custody_public_path.write_bytes(runtime_custody_public)
    runtime_custody_key_id=hashlib.sha256(runtime_custody_key.public_key().public_bytes(
        serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    runtime_custody_trust={"schema":"aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id":"synthetic-runtime-pin-custody","issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":runtime_custody_key_id,"owner":"synthetic runtime custodian",
            "allowed_artifacts":["lab09_runtime_trust_pin_custody_approval"],
            "valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    runtime_custody_trust_path=external/"custodian-trust.json"
    runtime_custody_trust_raw=(json.dumps(runtime_custody_trust,sort_keys=True,separators=(",",":"))+"\n").encode()
    runtime_custody_trust_path.write_bytes(runtime_custody_trust_raw)
    runtime_custody_trust_sha=hashlib.sha256(runtime_custody_trust_raw).hexdigest()
    runtime_custody_receipt=create_custody_approval(runtime_pin_path,approver_id="synthetic runtime custodian",
        approval_reference="synthetic://runtime-pin-custody/1",trust_manifest_sha256=runtime_custody_trust_sha,now=now)
    runtime_custody_receipt_path=external/"custodian-approval.json"
    runtime_custody_receipt_path.write_text(json.dumps(runtime_custody_receipt,sort_keys=True,indent=2)+"\n")
    runtime_custody_signature=sign_custody_approval(runtime_custody_receipt_path,runtime_custody_private)
    runtime_custody_signature_path=external/"custodian-approval-signature.json"
    runtime_custody_signature_path.write_text(json.dumps(runtime_custody_signature,sort_keys=True)+"\n")
    mountinfo_path=external/"mountinfo"
    mountinfo_path.write_text(f"1 0 0:1 / {runtime_pin_path.parent} ro - tmpfs tmpfs ro\n")
    def readonly_statvfs(_path):
        return SimpleNamespace(f_flag=os.ST_RDONLY)
    v6_args={"approval_trust_runtime_pin":runtime_pin_path,
        "approval_trust_runtime_pin_sha256":runtime_pin_sha,
        "runtime_pin_custody_approval":runtime_custody_receipt_path,
        "runtime_pin_custody_signature":runtime_custody_signature_path,
        "runtime_pin_custody_public_key":runtime_custody_public_path,
        "runtime_pin_custody_trust_manifest":runtime_custody_trust_path,
        "runtime_pin_custody_trust_manifest_sha256":runtime_custody_trust_sha,
        "runtime_pin_custody_approval_sha256":runtime_custody_receipt["receipt_sha256"],
        "runtime_pin_mountinfo_path":mountinfo_path,"runtime_pin_statvfs_fn":readonly_statvfs}
    estimate=calibration.calibrate(bundle,source_root,**v6_args)
    provenance=estimate["trust_pin_provenance_evidence"]
    assert provenance["runtime_pin_custodian_approval_verified"] is True
    assert provenance["approval_trust_runtime_pin_read_only_mount_verified"] is True
    assert provenance["approval_signer_trust_manifest_origin_independently_verified"] is False
    assert provenance["runtime_pin_origin_independently_authenticated"] is False
    assert provenance["runtime_pin_custody_trust_manifest_origin_independently_verified"] is False
    assert estimate["limitations"]["held_out_execution_authorized"] is False
    assert estimate["limitations"]["production_authorization"] is False
    assert {pin["source_reference"] for pin in estimate["source_pins"]} >= {
        "runtime://lab09/runtime-pin-custody-approval",
        "runtime://lab09/runtime-pin-custody-signature",
        "runtime://lab09/runtime-pin-custody-public-key",
        "runtime://lab09/runtime-pin-custody-trust-manifest"}
    assert verify_artifact(estimate,bundle,source_root,**v6_args)["valid"] is True
    with pytest.raises(ValueError,match="scope_mismatch"):
        calibration.calibrate(bundle,source_root,**{**v6_args,"runtime_pin_custody_approval_sha256":"0"*64})
    with pytest.raises(ValueError,match="requires an externally supplied"):
        calibration.calibrate(bundle,source_root,approval_trust_runtime_pin=runtime_pin_path,
            approval_trust_runtime_pin_sha256=runtime_pin_sha)
    mountinfo_path.write_text(f"1 0 0:1 / {runtime_pin_path.parent} rw - tmpfs tmpfs rw\n")
    with pytest.raises(ValueError,match="governance_mount_is_writable"):
        calibration.calibrate(bundle,source_root,**v6_args)
    mountinfo_path.write_text(f"1 0 0:1 / {runtime_pin_path.parent} ro - tmpfs tmpfs ro\n")
    bundle["schema"]="aetherstack.lab09-calibration-input/7"
    reviewer_key=Ed25519PrivateKey.generate()
    reviewer_private=external/"reviewer-private.pem"
    reviewer_private.write_bytes(reviewer_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    reviewer_public=reviewer_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    reviewer_public_path=external/"reviewer-public.pem"; reviewer_public_path.write_bytes(reviewer_public)
    reviewer_key_id=hashlib.sha256(reviewer_key.public_key().public_bytes(
        serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    reviewer_trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"synthetic-lab09-pin-reviewer",
        "issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":reviewer_key_id,"owner":"synthetic independent reviewer",
            "allowed_artifacts":["lab09_runtime_pin_origin_review"],
            "valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    reviewer_trust_path=external/"reviewer-trust.json"
    reviewer_trust_raw=(json.dumps(reviewer_trust,sort_keys=True,separators=(",",":"))+"\n").encode()
    reviewer_trust_path.write_bytes(reviewer_trust_raw)
    reviewer_trust_sha=hashlib.sha256(reviewer_trust_raw).hexdigest()
    pins={"approval_policy_manifest":approval_base_sha,"runtime_pin_file":runtime_pin_sha,
        "custody_approval_receipt":runtime_custody_receipt["receipt_sha256"],
        "custody_trust_manifest":runtime_custody_trust_sha,
        "custodian_public_key":hashlib.sha256(runtime_custody_public).hexdigest()}
    reviewed_at=now.isoformat().replace("+00:00","Z")
    sources=[{"pin_name":name,"source_reference":f"synthetic://lab09/{name}",
        "source_owner":owner,"reviewed_at":reviewed_at} for name,owner in (
            ("approval_policy_manifest","approval policy owner"),("runtime_pin_file","runtime pin operator"),
            ("custody_approval_receipt","runtime custodian"),("custody_trust_manifest","custody policy owner"),
            ("custodian_public_key","runtime custodian"))]
    conflicted_sources=[dict(source) for source in sources]
    conflicted_sources[0]["source_owner"]="synthetic independent reviewer"
    with pytest.raises(ValueError,match="reviewer_must_be_independent"):
        pin_origin_review.create_review(review_id="bad-source-review",reviewer_id="synthetic independent reviewer",
            calibration_input_sha256=calibration._digest(bundle),pins=pins,sources=conflicted_sources,now=now)
    review=pin_origin_review.create_review(review_id="synthetic-lab09-pin-origin-review",
        reviewer_id="synthetic independent reviewer",calibration_input_sha256=calibration._digest(bundle),
        pins=pins,sources=sources,valid_for_seconds=1800,now=now)
    review_path=external/"runtime-pin-origin-review.json"
    review_path.write_text(json.dumps(review,sort_keys=True,indent=2)+"\n")
    review_signature=pin_origin_review.sign_review(review_path=review_path,private_key_path=reviewer_private)
    review_signature_path=external/"runtime-pin-origin-review-signature.json"
    review_signature_path.write_text(json.dumps(review_signature,sort_keys=True)+"\n")
    review_args={"runtime_pin_origin_review":review_path,
        "runtime_pin_origin_review_signature":review_signature_path,
        "runtime_pin_origin_review_public_key":reviewer_public_path,
        "runtime_pin_origin_review_trust_manifest":reviewer_trust_path,
        "runtime_pin_origin_review_trust_manifest_sha256":reviewer_trust_sha,
        "runtime_pin_origin_review_sha256":review["review_sha256"]}
    with pytest.raises(ValueError,match="requires an external independent"):
        calibration.calibrate(bundle,source_root,**v6_args)
    estimate=calibration.calibrate(bundle,source_root,**{**v6_args,**review_args})
    provenance=estimate["trust_pin_provenance_evidence"]
    assert provenance["runtime_pin_origin_review_receipt_verified"] is True
    assert provenance["runtime_pin_origin_independently_authenticated"] is False
    assert provenance["runtime_pin_origin_review_trust_manifest_origin_independently_verified"] is False
    assert provenance["runtime_pin_origin_review_trust_manifest_sha256"] == reviewer_trust_sha
    assert provenance["runtime_pin_origin_review_reviewer_id"] == "synthetic independent reviewer"
    assert provenance["runtime_pin_origin_review_reviewer_key_id"] == reviewer_key_id
    assert {pin["source_reference"] for pin in estimate["source_pins"]} >= {
        "runtime://lab09/runtime-pin-origin-review-review",
        "runtime://lab09/runtime-pin-origin-review-signature",
        "runtime://lab09/runtime-pin-origin-review-public_key",
        "runtime://lab09/runtime-pin-origin-review-trust_manifest"}
    assert estimate["limitations"]["held_out_execution_authorized"] is False
    assert verify_artifact(estimate,bundle,source_root,**{**v6_args,**review_args})["valid"] is True
    with pytest.raises(ValueError,match="external_digest_mismatch"):
        calibration.calibrate(bundle,source_root,**{**v6_args,**review_args,
            "runtime_pin_origin_review_sha256":"0"*64})
    bundle["schema"]="aetherstack.lab09-calibration-input/8"
    review_v8=pin_origin_review.create_review(review_id="synthetic-lab09-pin-origin-review-v8",
        reviewer_id="synthetic independent reviewer",calibration_input_sha256=calibration._digest(bundle),
        pins=pins,sources=sources,valid_for_seconds=1800,now=now)
    review_v8_path=external/"runtime-pin-origin-review-v8.json"
    review_v8_path.write_text(json.dumps(review_v8,sort_keys=True,indent=2)+"\n")
    review_v8_signature=pin_origin_review.sign_review(review_path=review_v8_path,private_key_path=reviewer_private)
    review_v8_signature_path=external/"runtime-pin-origin-review-v8.signature.json"
    review_v8_signature_path.write_text(json.dumps(review_v8_signature,sort_keys=True)+"\n")
    review_args_v8={**review_args,"runtime_pin_origin_review":review_v8_path,
        "runtime_pin_origin_review_signature":review_v8_signature_path,
        "runtime_pin_origin_review_sha256":review_v8["review_sha256"]}
    verified_review=pin_origin_review.verify_review(review_path=review_v8_path,
        signature_path=review_v8_signature_path,public_key_path=reviewer_public_path,
        trust_manifest_path=reviewer_trust_path,trust_manifest_sha256=reviewer_trust_sha,
        expected_calibration_input_sha256=calibration._digest(bundle),expected_pins=pins,now=now)
    review_registry_path=external/"runtime-pin-origin-review-v8.registry.jsonl"
    pin_review_registry.append_verified_review(review_registry_path,verified_review)
    review_v8_next=pin_origin_review.create_review(review_id="synthetic-lab09-pin-origin-review-v8-successor",
        reviewer_id="synthetic independent reviewer",calibration_input_sha256=calibration._digest(bundle),
        pins=pins,sources=sources,valid_for_seconds=1800,now=now)
    review_v8_next_path=external/"runtime-pin-origin-review-v8-successor.json"
    review_v8_next_path.write_text(json.dumps(review_v8_next,sort_keys=True,indent=2)+"\n")
    review_v8_next_signature=pin_origin_review.sign_review(review_path=review_v8_next_path,
        private_key_path=reviewer_private)
    review_v8_next_signature_path=external/"runtime-pin-origin-review-v8-successor.signature.json"
    review_v8_next_signature_path.write_text(json.dumps(review_v8_next_signature,sort_keys=True)+"\n")
    verified_review_next=pin_origin_review.verify_review(review_path=review_v8_next_path,
        signature_path=review_v8_next_signature_path,public_key_path=reviewer_public_path,
        trust_manifest_path=reviewer_trust_path,trust_manifest_sha256=reviewer_trust_sha,
        expected_calibration_input_sha256=calibration._digest(bundle),expected_pins=pins,now=now)
    pin_review_registry.append_verified_review(review_registry_path,verified_review_next)
    review_args_v8_first=dict(review_args_v8)
    review_args_v8={**review_args_v8,"runtime_pin_origin_review":review_v8_next_path,
        "runtime_pin_origin_review_signature":review_v8_next_signature_path,
        "runtime_pin_origin_review_sha256":review_v8_next["review_sha256"]}
    checkpoint_key=Ed25519PrivateKey.generate()
    checkpoint_private=external/"checkpoint-private.pem"
    checkpoint_private.write_bytes(checkpoint_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    checkpoint_public=checkpoint_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    checkpoint_public_path=external/"checkpoint-public.pem"; checkpoint_public_path.write_bytes(checkpoint_public)
    checkpoint_key_id=hashlib.sha256(checkpoint_key.public_key().public_bytes(
        serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    checkpoint_trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"synthetic-lab09-review-checkpoint",
        "issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":checkpoint_key_id,"owner":"synthetic review checkpoint custodian",
            "allowed_artifacts":["lab09_runtime_pin_origin_review_registry_checkpoint"],
            "valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    checkpoint_trust_path=external/"checkpoint-trust.json"
    checkpoint_trust_raw=(json.dumps(checkpoint_trust,sort_keys=True,separators=(",",":"))+"\n").encode()
    checkpoint_trust_path.write_bytes(checkpoint_trust_raw)
    checkpoint_trust_sha=hashlib.sha256(checkpoint_trust_raw).hexdigest()
    checkpoint=pin_review_registry.create_checkpoint(registry_path=review_registry_path,
        calibration_input_sha256=calibration._digest(bundle),
        checkpoint_owner_id="synthetic review checkpoint custodian",
        trust_manifest_path=checkpoint_trust_path,trust_manifest_sha256=checkpoint_trust_sha)
    checkpoint_path=external/"runtime-pin-origin-review.checkpoint.json"
    checkpoint_path.write_text(json.dumps(checkpoint,sort_keys=True,indent=2)+"\n")
    checkpoint_signature=pin_review_registry.sign_checkpoint(checkpoint_path=checkpoint_path,
        private_key_path=checkpoint_private)
    checkpoint_signature_path=external/"runtime-pin-origin-review.checkpoint.signature.json"
    checkpoint_signature_path.write_text(json.dumps(checkpoint_signature,sort_keys=True)+"\n")
    mountinfo_path.write_text(
        f"1 0 0:1 / {runtime_pin_path.parent} ro - tmpfs tmpfs ro\n"
        f"2 0 0:2 / {external} ro - tmpfs tmpfs ro\n")
    checkpoint_args={"runtime_pin_origin_review_registry":review_registry_path,
        "runtime_pin_origin_review_checkpoint":checkpoint_path,
        "runtime_pin_origin_review_checkpoint_signature":checkpoint_signature_path,
        "runtime_pin_origin_review_checkpoint_public_key":checkpoint_public_path,
        "runtime_pin_origin_review_checkpoint_trust_manifest":checkpoint_trust_path,
        "runtime_pin_origin_review_checkpoint_trust_manifest_sha256":checkpoint_trust_sha,
        "runtime_pin_origin_review_checkpoint_sha256":checkpoint["checkpoint_sha256"]}
    v8_args={**v6_args,**review_args_v8,**checkpoint_args}
    estimate=calibration.calibrate(bundle,source_root,**v8_args)
    provenance=estimate["trust_pin_provenance_evidence"]
    assert provenance["runtime_pin_origin_review_registry_current_head_matched"] is True
    assert provenance["runtime_pin_origin_review_registry_checkpoint_matched"] is True
    assert provenance["runtime_pin_origin_review_registry_entry_count"] == 2
    assert provenance["runtime_pin_origin_review_registry_head_sequence"] == 2
    assert provenance["runtime_pin_origin_review_registry_read_only_mount_verified"] is True
    assert provenance["runtime_pin_origin_review_registry_checkpoint_read_only_mount_verified"] is True
    assert provenance["runtime_pin_origin_review_registry_checkpoint_origin_independently_authenticated"] is False
    assert provenance["runtime_pin_origin_review_rollback_protection_independently_verified"] is False
    assert estimate["limitations"]["held_out_execution_authorized"] is False
    assert estimate["limitations"]["production_authorization"] is False
    assert estimate["limitations"]["promotion_eligible"] is False
    assert verify_artifact(estimate,bundle,source_root,**v8_args)["valid"] is True
    with pytest.raises(ValueError,match="does_not_match_current_registry_head"):
        calibration.calibrate(bundle,source_root,**{**v6_args,**review_args_v8_first,**checkpoint_args})
    with pytest.raises(ValueError,match="external_digest_mismatch"):
        calibration.calibrate(bundle,source_root,**{**v8_args,"runtime_pin_origin_review_checkpoint_sha256":"0"*64})
    bundle_v9={**bundle,"schema":"aetherstack.lab09-calibration-input/9"}
    input_v9_sha=calibration._digest(bundle_v9)
    review_v9=pin_origin_review.create_review(review_id="synthetic-lab09-pin-origin-review-v9",
        reviewer_id="synthetic independent reviewer",calibration_input_sha256=input_v9_sha,
        pins=pins,sources=sources,valid_for_seconds=1800,now=now)
    review_v9_path=external/"runtime-pin-origin-review-v9.json"
    review_v9_path.write_text(json.dumps(review_v9,sort_keys=True,indent=2)+"\n")
    review_v9_signature=pin_origin_review.sign_review(review_path=review_v9_path,private_key_path=reviewer_private)
    review_v9_signature_path=external/"runtime-pin-origin-review-v9.signature.json"
    review_v9_signature_path.write_text(json.dumps(review_v9_signature,sort_keys=True)+"\n")
    review_v9_verified=pin_origin_review.verify_review(review_path=review_v9_path,
        signature_path=review_v9_signature_path,public_key_path=reviewer_public_path,
        trust_manifest_path=reviewer_trust_path,trust_manifest_sha256=reviewer_trust_sha,
        expected_calibration_input_sha256=input_v9_sha,expected_pins=pins,now=now)
    registry_v9_path=external/"runtime-pin-origin-review-v9.registry.jsonl"
    pin_review_registry.append_verified_review(registry_v9_path,review_v9_verified)
    checkpoint_v9=pin_review_registry.create_checkpoint(registry_path=registry_v9_path,
        calibration_input_sha256=input_v9_sha,checkpoint_owner_id="synthetic review checkpoint custodian",
        trust_manifest_path=checkpoint_trust_path,trust_manifest_sha256=checkpoint_trust_sha)
    checkpoint_v9_path=external/"runtime-pin-origin-review-v9.checkpoint.json"
    checkpoint_v9_path.write_text(json.dumps(checkpoint_v9,sort_keys=True,indent=2)+"\n")
    checkpoint_v9_signature=pin_review_registry.sign_checkpoint(checkpoint_path=checkpoint_v9_path,
        private_key_path=checkpoint_private)
    checkpoint_v9_signature_path=external/"runtime-pin-origin-review-v9.checkpoint.signature.json"
    checkpoint_v9_signature_path.write_text(json.dumps(checkpoint_v9_signature,sort_keys=True)+"\n")
    checkpoint_report_v9=pin_review_registry.verify_checkpoint(
        checkpoint_path=checkpoint_v9_path,signature_path=checkpoint_v9_signature_path,
        public_key_path=checkpoint_public_path,trust_manifest_path=checkpoint_trust_path,
        trust_manifest_sha256=checkpoint_trust_sha,registry_path=registry_v9_path,
        calibration_input_sha256=input_v9_sha,expected_checkpoint_sha256=checkpoint_v9["checkpoint_sha256"],
        expected_review_sha256=review_v9["review_sha256"])
    deployment_key=Ed25519PrivateKey.generate()
    deployment_private=external/"deployment-policy-private.pem"
    deployment_private.write_bytes(deployment_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    deployment_public=deployment_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    deployment_public_path=external/"deployment-policy-public.pem"; deployment_public_path.write_bytes(deployment_public)
    deployment_key_id=hashlib.sha256(deployment_key.public_key().public_bytes(
        serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    deployment_trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"synthetic-lab09-deployment-policy",
        "issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":deployment_key_id,"owner":"synthetic deployment owner",
            "allowed_artifacts":["lab09_runtime_pin_review_deployment_policy"],
            "valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    deployment_trust_path=external/"deployment-policy-trust.json"
    deployment_trust_raw=(json.dumps(deployment_trust,sort_keys=True,separators=(",",":"))+"\n").encode()
    deployment_trust_path.write_bytes(deployment_trust_raw)
    deployment_trust_sha=hashlib.sha256(deployment_trust_raw).hexdigest()
    deployment_policy=pin_deployment_policy.create_policy(policy_id="synthetic-deployment-acceptance-v9",
        deployment_owner_id="synthetic deployment owner",calibration_input_sha256=input_v9_sha,
        checkpoint=checkpoint_v9,trust_manifest_sha256=deployment_trust_sha,valid_for_seconds=1800,now=now)
    deployment_policy_path=external/"runtime-pin-origin-deployment-policy-v9.json"
    deployment_policy_path.write_text(json.dumps(deployment_policy,sort_keys=True,indent=2)+"\n")
    deployment_signature=pin_deployment_policy.sign_policy(policy_path=deployment_policy_path,
        private_key_path=deployment_private)
    deployment_signature_path=external/"runtime-pin-origin-deployment-policy-v9.signature.json"
    deployment_signature_path.write_text(json.dumps(deployment_signature,sort_keys=True)+"\n")
    review_args_v9={**review_args_v8,"runtime_pin_origin_review":review_v9_path,
        "runtime_pin_origin_review_signature":review_v9_signature_path,
        "runtime_pin_origin_review_sha256":review_v9["review_sha256"]}
    checkpoint_args_v9={**checkpoint_args,"runtime_pin_origin_review_registry":registry_v9_path,
        "runtime_pin_origin_review_checkpoint":checkpoint_v9_path,
        "runtime_pin_origin_review_checkpoint_signature":checkpoint_v9_signature_path,
        "runtime_pin_origin_review_checkpoint_sha256":checkpoint_v9["checkpoint_sha256"]}
    deployment_args={"runtime_pin_origin_review_deployment_policy":deployment_policy_path,
        "runtime_pin_origin_review_deployment_policy_signature":deployment_signature_path,
        "runtime_pin_origin_review_deployment_policy_public_key":deployment_public_path,
        "runtime_pin_origin_review_deployment_policy_trust_manifest":deployment_trust_path,
        "runtime_pin_origin_review_deployment_policy_trust_manifest_sha256":deployment_trust_sha,
        "runtime_pin_origin_review_deployment_policy_sha256":deployment_policy["policy_sha256"]}
    v9_args={**v6_args,**review_args_v9,**checkpoint_args_v9,**deployment_args}
    estimate_v9=calibration.calibrate(bundle_v9,source_root,**v9_args)
    provenance_v9=estimate_v9["trust_pin_provenance_evidence"]
    assert provenance_v9["runtime_pin_origin_review_deployment_policy_verified"] is True
    assert provenance_v9["runtime_pin_origin_review_deployment_checkpoint_binding_matched"] is True
    assert provenance_v9["runtime_pin_origin_review_deployment_owner_id"] == "synthetic deployment owner"
    assert provenance_v9["runtime_pin_origin_review_deployment_trust_manifest_origin_independently_verified"] is False
    assert provenance_v9["runtime_pin_origin_review_deployment_rollback_protection_independently_verified"] is False
    assert estimate_v9["limitations"]["held_out_execution_authorized"] is False
    assert estimate_v9["limitations"]["production_authorization"] is False
    assert verify_artifact(estimate_v9,bundle_v9,source_root,**v9_args)["valid"] is True
    bundle_v11={**bundle,"schema":"aetherstack.lab09-calibration-input/11"}
    input_v11_sha=calibration._digest(bundle_v11)
    review_v11=pin_origin_review.create_review(review_id="synthetic-lab09-pin-origin-review-v11",
        reviewer_id="synthetic independent reviewer",calibration_input_sha256=input_v11_sha,
        pins=pins,sources=sources,valid_for_seconds=1800,now=now)
    review_v11_path=external/"runtime-pin-origin-review-v11.json"
    review_v11_path.write_text(json.dumps(review_v11,sort_keys=True,indent=2)+"\n")
    review_v11_signature=pin_origin_review.sign_review(review_path=review_v11_path,private_key_path=reviewer_private)
    review_v11_signature_path=external/"runtime-pin-origin-review-v11.signature.json"
    review_v11_signature_path.write_text(json.dumps(review_v11_signature,sort_keys=True)+"\n")
    review_v11_verified=pin_origin_review.verify_review(review_path=review_v11_path,
        signature_path=review_v11_signature_path,public_key_path=reviewer_public_path,
        trust_manifest_path=reviewer_trust_path,trust_manifest_sha256=reviewer_trust_sha,
        expected_calibration_input_sha256=input_v11_sha,expected_pins=pins,now=now)
    registry_v11_path=external/"runtime-pin-origin-review-v11.registry.jsonl"
    pin_review_registry.append_verified_review(registry_v11_path,review_v11_verified)
    checkpoint_v11=pin_review_registry.create_checkpoint(registry_path=registry_v11_path,
        calibration_input_sha256=input_v11_sha,checkpoint_owner_id="synthetic review checkpoint custodian",
        trust_manifest_path=checkpoint_trust_path,trust_manifest_sha256=checkpoint_trust_sha)
    checkpoint_v11_path=external/"runtime-pin-origin-review-v11.checkpoint.json"
    checkpoint_v11_path.write_text(json.dumps(checkpoint_v11,sort_keys=True,indent=2)+"\n")
    checkpoint_v11_signature=pin_review_registry.sign_checkpoint(
        checkpoint_path=checkpoint_v11_path,private_key_path=checkpoint_private)
    checkpoint_v11_signature_path=external/"runtime-pin-origin-review-v11.checkpoint.signature.json"
    checkpoint_v11_signature_path.write_text(json.dumps(checkpoint_v11_signature,sort_keys=True)+"\n")
    checkpoint_report_v11=pin_review_registry.verify_checkpoint(
        checkpoint_path=checkpoint_v11_path,signature_path=checkpoint_v11_signature_path,
        public_key_path=checkpoint_public_path,trust_manifest_path=checkpoint_trust_path,
        trust_manifest_sha256=checkpoint_trust_sha,registry_path=registry_v11_path,
        calibration_input_sha256=input_v11_sha,expected_checkpoint_sha256=checkpoint_v11["checkpoint_sha256"],
        expected_review_sha256=review_v11["review_sha256"])
    policy_v11=pin_deployment_policy.create_policy(policy_id="synthetic-deployment-policy-v11-sequence-1",
        deployment_owner_id="synthetic deployment owner",calibration_input_sha256=input_v11_sha,
        checkpoint=checkpoint_v11,trust_manifest_sha256=deployment_trust_sha,
        valid_for_seconds=1800,sequence=1,previous_policy_sha256=None,now=now)
    policy_v11_path=external/"runtime-pin-origin-deployment-policy-v11.json"
    policy_v11_path.write_text(json.dumps(policy_v11,sort_keys=True,indent=2)+"\n")
    policy_v11_signature=pin_deployment_policy.sign_policy(
        policy_path=policy_v11_path,private_key_path=deployment_private)
    policy_v11_signature_path=external/"runtime-pin-origin-deployment-policy-v11.signature.json"
    policy_v11_signature_path.write_text(json.dumps(policy_v11_signature,sort_keys=True)+"\n")
    policy_v11_report=pin_deployment_policy.verify_policy(
        policy_path=policy_v11_path,signature_path=policy_v11_signature_path,
        public_key_path=deployment_public_path,trust_manifest_path=deployment_trust_path,
        trust_manifest_sha256=deployment_trust_sha,expected_policy_sha256=policy_v11["policy_sha256"],
        expected_calibration_input_sha256=input_v11_sha,checkpoint=checkpoint_report_v11,
        expected_sequence=1,expected_previous_policy_sha256=None,now=now)
    policy_registry_v11=external/"runtime-pin-origin-deployment-policy-v11.registry.jsonl"
    pin_policy_registry.append_verified_policy(
        policy_registry_v11,policy_v11_report,calibration_input_sha256=input_v11_sha)
    review_args_v11={**review_args_v8,"runtime_pin_origin_review":review_v11_path,
        "runtime_pin_origin_review_signature":review_v11_signature_path,
        "runtime_pin_origin_review_sha256":review_v11["review_sha256"]}
    checkpoint_args_v11={**checkpoint_args,"runtime_pin_origin_review_registry":registry_v11_path,
        "runtime_pin_origin_review_checkpoint":checkpoint_v11_path,
        "runtime_pin_origin_review_checkpoint_signature":checkpoint_v11_signature_path,
        "runtime_pin_origin_review_checkpoint_sha256":checkpoint_v11["checkpoint_sha256"]}
    policy_args_v11={"runtime_pin_origin_review_deployment_policy":policy_v11_path,
        "runtime_pin_origin_review_deployment_policy_signature":policy_v11_signature_path,
        "runtime_pin_origin_review_deployment_policy_public_key":deployment_public_path,
        "runtime_pin_origin_review_deployment_policy_trust_manifest":deployment_trust_path,
        "runtime_pin_origin_review_deployment_policy_trust_manifest_sha256":deployment_trust_sha,
        "runtime_pin_origin_review_deployment_policy_sha256":policy_v11["policy_sha256"],
        "runtime_pin_origin_review_deployment_policy_sequence":1,
        "runtime_pin_origin_review_deployment_policy_previous_sha256":None,
        "runtime_pin_origin_review_deployment_policy_registry":policy_registry_v11,
        "runtime_pin_origin_review_deployment_policy_registry_sha256":hashlib.sha256(policy_registry_v11.read_bytes()).hexdigest()}
    v11_args={**v6_args,**review_args_v11,**checkpoint_args_v11,**policy_args_v11}
    estimate_v11=calibration.calibrate(bundle_v11,source_root,**v11_args)
    provenance_v11=estimate_v11["trust_pin_provenance_evidence"]
    assert provenance_v11["runtime_pin_origin_review_deployment_policy_registry_current_head_matched"] is True
    assert provenance_v11["runtime_pin_origin_review_deployment_policy_registry_rollback_protection_independently_verified"] is False
    assert verify_artifact(estimate_v11,bundle_v11,source_root,**v11_args)["valid"] is True
    estimate_v11_path=external/"estimate-v11-report.json"
    estimate_v11_raw=(json.dumps(estimate_v11,sort_keys=True,separators=(",",":"))+"\n").encode()
    estimate_v11_path.write_bytes(estimate_v11_raw)
    review_status_v11=load_lab09_pin_status(
        str(estimate_v11_path),hashlib.sha256(estimate_v11_raw).hexdigest())
    assert review_status_v11["deployment_policy_registry_current_head_matched"] is True
    assert review_status_v11["deployment_policy_registry_origin_independently_authenticated"] is False
    assert review_status_v11["rollback_protection_independently_verified"] is False
    bundle_v12={**bundle,"schema":"aetherstack.lab09-calibration-input/12"}
    input_v12_sha=calibration._digest(bundle_v12)
    review_v12=pin_origin_review.create_review(review_id="synthetic-lab09-pin-origin-review-v12",
        reviewer_id="synthetic independent reviewer",calibration_input_sha256=input_v12_sha,
        pins=pins,sources=sources,valid_for_seconds=1800,now=now)
    review_v12_path=external/"runtime-pin-origin-review-v12.json"
    review_v12_path.write_text(json.dumps(review_v12,sort_keys=True,indent=2)+"\n")
    review_v12_signature=pin_origin_review.sign_review(review_path=review_v12_path,private_key_path=reviewer_private)
    review_v12_signature_path=external/"runtime-pin-origin-review-v12.signature.json"
    review_v12_signature_path.write_text(json.dumps(review_v12_signature,sort_keys=True)+"\n")
    review_v12_verified=pin_origin_review.verify_review(review_path=review_v12_path,
        signature_path=review_v12_signature_path,public_key_path=reviewer_public_path,
        trust_manifest_path=reviewer_trust_path,trust_manifest_sha256=reviewer_trust_sha,
        expected_calibration_input_sha256=input_v12_sha,expected_pins=pins,now=now)
    registry_v12_path=external/"runtime-pin-origin-review-v12.registry.jsonl"
    pin_review_registry.append_verified_review(registry_v12_path,review_v12_verified)
    review_checkpoint_v12=pin_review_registry.create_checkpoint(registry_path=registry_v12_path,
        calibration_input_sha256=input_v12_sha,checkpoint_owner_id="synthetic review checkpoint custodian",
        trust_manifest_path=checkpoint_trust_path,trust_manifest_sha256=checkpoint_trust_sha)
    review_checkpoint_v12_path=external/"runtime-pin-origin-review-v12.checkpoint.json"
    review_checkpoint_v12_path.write_text(json.dumps(review_checkpoint_v12,sort_keys=True,indent=2)+"\n")
    review_checkpoint_v12_signature=pin_review_registry.sign_checkpoint(
        checkpoint_path=review_checkpoint_v12_path,private_key_path=checkpoint_private)
    review_checkpoint_v12_signature_path=external/"runtime-pin-origin-review-v12.checkpoint.signature.json"
    review_checkpoint_v12_signature_path.write_text(json.dumps(review_checkpoint_v12_signature,sort_keys=True)+"\n")
    review_checkpoint_v12_report=pin_review_registry.verify_checkpoint(
        checkpoint_path=review_checkpoint_v12_path,signature_path=review_checkpoint_v12_signature_path,
        public_key_path=checkpoint_public_path,trust_manifest_path=checkpoint_trust_path,
        trust_manifest_sha256=checkpoint_trust_sha,registry_path=registry_v12_path,
        calibration_input_sha256=input_v12_sha,expected_checkpoint_sha256=review_checkpoint_v12["checkpoint_sha256"],
        expected_review_sha256=review_v12["review_sha256"])
    policy_v12=pin_deployment_policy.create_policy(policy_id="synthetic-deployment-policy-v12-sequence-1",
        deployment_owner_id="synthetic deployment owner",calibration_input_sha256=input_v12_sha,
        checkpoint=review_checkpoint_v12,trust_manifest_sha256=deployment_trust_sha,
        valid_for_seconds=1800,sequence=1,previous_policy_sha256=None,now=now)
    policy_v12_path=external/"runtime-pin-origin-deployment-policy-v12.json"
    policy_v12_path.write_text(json.dumps(policy_v12,sort_keys=True,indent=2)+"\n")
    policy_v12_signature=pin_deployment_policy.sign_policy(policy_path=policy_v12_path,private_key_path=deployment_private)
    policy_v12_signature_path=external/"runtime-pin-origin-deployment-policy-v12.signature.json"
    policy_v12_signature_path.write_text(json.dumps(policy_v12_signature,sort_keys=True)+"\n")
    policy_v12_report=pin_deployment_policy.verify_policy(policy_path=policy_v12_path,
        signature_path=policy_v12_signature_path,public_key_path=deployment_public_path,
        trust_manifest_path=deployment_trust_path,trust_manifest_sha256=deployment_trust_sha,
        expected_policy_sha256=policy_v12["policy_sha256"],expected_calibration_input_sha256=input_v12_sha,
        checkpoint=review_checkpoint_v12_report,expected_sequence=1,expected_previous_policy_sha256=None,now=now)
    policy_registry_v12=external/"runtime-pin-origin-deployment-policy-v12.registry.jsonl"
    pin_policy_registry.append_verified_policy(policy_registry_v12,policy_v12_report,calibration_input_sha256=input_v12_sha)
    succession_key=Ed25519PrivateKey.generate()
    succession_private=external/"succession-checkpoint-private.pem"
    succession_private.write_bytes(succession_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    succession_public_path=external/"succession-checkpoint-public.pem"
    succession_public_path.write_bytes(succession_key.public_key().public_bytes(
        serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    succession_key_id=hashlib.sha256(succession_key.public_key().public_bytes(
        serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    succession_trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"synthetic-policy-succession",
        "issued_at":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
        "expires_at":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),
        "keys":[{"key_id":succession_key_id,"owner":"synthetic succession custodian",
            "allowed_artifacts":[succession_anchor.KIND],"valid_from":(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"),
            "valid_until":(now+timedelta(hours=1)).isoformat().replace("+00:00","Z"),"revoked":False}]}
    succession_trust_path=external/"succession-checkpoint-trust.json"
    succession_trust_raw=(json.dumps(succession_trust,sort_keys=True,separators=(",",":"))+"\n").encode()
    succession_trust_path.write_bytes(succession_trust_raw)
    succession_trust_sha=hashlib.sha256(succession_trust_raw).hexdigest()
    succession_checkpoint=succession_anchor.create_checkpoint(policy_registry_v12,
        owner_id="synthetic succession custodian",trust_manifest_sha256=succession_trust_sha,now=now)
    succession_checkpoint_path=external/"policy-succession-v12.checkpoint.json"
    succession_checkpoint_path.write_text(json.dumps(succession_checkpoint,sort_keys=True,indent=2)+"\n")
    succession_signature=succession_anchor.sign_checkpoint(succession_checkpoint_path,succession_private)
    succession_signature_path=external/"policy-succession-v12.checkpoint.signature.json"
    succession_signature_path.write_text(json.dumps(succession_signature,sort_keys=True)+"\n")
    succession_report=succession_anchor.verify_checkpoint(succession_checkpoint_path,succession_signature_path,
        succession_public_path,succession_trust_path,succession_trust_sha,policy_registry_v12,
        expected_checkpoint_sha256=succession_checkpoint["checkpoint_sha256"],now=now)
    head_pin=succession_anchor.create_head_pin(succession_report,pinned_by="synthetic operator",
        approval_reference="synthetic://approval/v12",now=now)
    head_pin_path=external/"policy-succession-v12.head-pin.json"
    head_pin_path.write_text(json.dumps(head_pin,sort_keys=True,indent=2)+"\n")
    monkeypatch.setattr(succession_anchor,"_read_only_mount",lambda *args,**kwargs:{"runtime_read_only":True})
    review_args_v12={**review_args_v11,"runtime_pin_origin_review":review_v12_path,
        "runtime_pin_origin_review_signature":review_v12_signature_path,
        "runtime_pin_origin_review_sha256":review_v12["review_sha256"]}
    checkpoint_args_v12={**checkpoint_args_v11,"runtime_pin_origin_review_registry":registry_v12_path,
        "runtime_pin_origin_review_checkpoint":review_checkpoint_v12_path,
        "runtime_pin_origin_review_checkpoint_signature":review_checkpoint_v12_signature_path,
        "runtime_pin_origin_review_checkpoint_sha256":review_checkpoint_v12["checkpoint_sha256"]}
    policy_args_v12={**policy_args_v11,"runtime_pin_origin_review_deployment_policy":policy_v12_path,
        "runtime_pin_origin_review_deployment_policy_signature":policy_v12_signature_path,
        "runtime_pin_origin_review_deployment_policy_sha256":policy_v12["policy_sha256"],
        "runtime_pin_origin_review_deployment_policy_registry":policy_registry_v12,
        "runtime_pin_origin_review_deployment_policy_registry_sha256":hashlib.sha256(policy_registry_v12.read_bytes()).hexdigest()}
    v12_args={**v6_args,**review_args_v12,**checkpoint_args_v12,**policy_args_v12,
        "runtime_pin_origin_review_deployment_policy_succession_checkpoint":succession_checkpoint_path,
        "runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature":succession_signature_path,
        "runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key":succession_public_path,
        "runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest":succession_trust_path,
        "runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256":succession_trust_sha,
        "runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256":succession_checkpoint["checkpoint_sha256"],
        "runtime_pin_origin_review_deployment_policy_succession_head_pin":head_pin_path,
        "runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256":hashlib.sha256(head_pin_path.read_bytes()).hexdigest()}
    estimate_v12=calibration.calibrate(bundle_v12,source_root,**v12_args)
    provenance_v12=estimate_v12["trust_pin_provenance_evidence"]
    assert provenance_v12["runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature_verified"] is True
    assert provenance_v12["runtime_pin_origin_review_deployment_policy_succession_head_pin_read_only_mount_verified"] is True
    assert provenance_v12["runtime_pin_origin_review_deployment_policy_succession_checkpoint_origin_independently_authenticated"] is False
    assert provenance_v12["runtime_pin_origin_review_deployment_policy_succession_rollback_protection_independently_verified"] is False
    assert verify_artifact(estimate_v12,bundle_v12,source_root,**v12_args)["valid"] is True
    estimate_v12_path=external/"estimate-v12-report.json"
    estimate_v12_raw=(json.dumps(estimate_v12,sort_keys=True,separators=(",",":"))+"\n").encode()
    estimate_v12_path.write_bytes(estimate_v12_raw)
    status_v12=load_lab09_pin_status(str(estimate_v12_path),hashlib.sha256(estimate_v12_raw).hexdigest())
    assert status_v12["deployment_policy_succession_checkpoint_current_head_matched"] is True
    assert status_v12["deployment_policy_succession_head_pin_read_only_mount_verified"] is True
    assert status_v12["deployment_policy_succession_head_pin_origin_independently_authenticated"] is False
    estimate_report_path=external/"estimate-v9-report.json"
    estimate_report_raw=(json.dumps(estimate_v9,sort_keys=True,separators=(",",":"))+"\n").encode()
    estimate_report_path.write_bytes(estimate_report_raw)
    review_status=load_lab09_pin_status(str(estimate_report_path),hashlib.sha256(estimate_report_raw).hexdigest())
    assert review_status["status"] == "externally_pinned_report"
    assert review_status["deployment_policy_signature_verified"] is True
    assert review_status["rollback_protection_independently_verified"] is False
    assert review_status["held_out_execution_authorized"] is False
    succession_policy=pin_deployment_policy.create_policy(
        policy_id="synthetic-deployment-acceptance-v2-sequence-1",
        deployment_owner_id="synthetic deployment owner",calibration_input_sha256=input_v9_sha,
        checkpoint=checkpoint_v9,trust_manifest_sha256=deployment_trust_sha,
        valid_for_seconds=1800,sequence=1,previous_policy_sha256=None,now=now)
    succession_path=external/"runtime-pin-origin-deployment-policy-v2.json"
    succession_path.write_text(json.dumps(succession_policy,sort_keys=True,indent=2)+"\n")
    succession_signature=pin_deployment_policy.sign_policy(
        policy_path=succession_path,private_key_path=deployment_private)
    succession_signature_path=external/"runtime-pin-origin-deployment-policy-v2.signature.json"
    succession_signature_path.write_text(json.dumps(succession_signature,sort_keys=True)+"\n")
    succession_verified=pin_deployment_policy.verify_policy(
        policy_path=succession_path,signature_path=succession_signature_path,
        public_key_path=deployment_public_path,trust_manifest_path=deployment_trust_path,
        trust_manifest_sha256=deployment_trust_sha,expected_policy_sha256=succession_policy["policy_sha256"],
        expected_calibration_input_sha256=input_v9_sha,checkpoint=checkpoint_report_v9,
        expected_sequence=1,expected_previous_policy_sha256=None,now=now)
    assert succession_verified["succession_pin_matched"] is True
    assert succession_verified["policy_sequence"] == 1
    succession_registry_path=external/"runtime-pin-origin-deployment-policy.registry.jsonl"
    with pytest.raises(ValueError,match="calibration_input_mismatch"):
        pin_policy_registry.append_verified_policy(
            succession_registry_path,succession_verified,calibration_input_sha256="0"*64)
    first_registry_entry=pin_policy_registry.append_verified_policy(
        succession_registry_path,succession_verified,calibration_input_sha256=input_v9_sha)
    assert first_registry_entry["policy_sequence"] == 1
    registry_raw=succession_registry_path.read_bytes()
    registry_report=pin_policy_registry.verify_current_head(
        succession_registry_path,expected_registry_sha256=hashlib.sha256(registry_raw).hexdigest(),
        expected_policy_sha256=succession_policy["policy_sha256"],expected_policy_sequence=1,
        expected_previous_policy_sha256=None)
    assert registry_report["registry_current_head_matched"] is True
    assert registry_report["rollback_protection_independently_verified"] is False
    successor_policy=pin_deployment_policy.create_policy(
        policy_id="synthetic-deployment-acceptance-v2-sequence-2",
        deployment_owner_id="synthetic deployment owner",calibration_input_sha256=input_v9_sha,
        checkpoint=checkpoint_v9,trust_manifest_sha256=deployment_trust_sha,
        valid_for_seconds=1800,sequence=2,
        previous_policy_sha256=succession_policy["policy_sha256"],now=now)
    successor_path=external/"runtime-pin-origin-deployment-policy-v2-sequence-2.json"
    successor_path.write_text(json.dumps(successor_policy,sort_keys=True,indent=2)+"\n")
    successor_signature=pin_deployment_policy.sign_policy(
        policy_path=successor_path,private_key_path=deployment_private)
    successor_signature_path=external/"runtime-pin-origin-deployment-policy-v2-sequence-2.signature.json"
    successor_signature_path.write_text(json.dumps(successor_signature,sort_keys=True)+"\n")
    successor_verified=pin_deployment_policy.verify_policy(
        policy_path=successor_path,signature_path=successor_signature_path,
        public_key_path=deployment_public_path,trust_manifest_path=deployment_trust_path,
        trust_manifest_sha256=deployment_trust_sha,expected_policy_sha256=successor_policy["policy_sha256"],
        expected_calibration_input_sha256=input_v9_sha,checkpoint=checkpoint_report_v9,
        expected_sequence=2,expected_previous_policy_sha256=succession_policy["policy_sha256"],now=now)
    pin_policy_registry.append_verified_policy(
        succession_registry_path,successor_verified,calibration_input_sha256=input_v9_sha)
    current_registry_sha=hashlib.sha256(succession_registry_path.read_bytes()).hexdigest()
    assert pin_policy_registry.verify_current_head(
        succession_registry_path,expected_registry_sha256=current_registry_sha,
        expected_policy_sha256=successor_policy["policy_sha256"],expected_policy_sequence=2,
        expected_previous_policy_sha256=succession_policy["policy_sha256"])["registry_head_policy_sequence"] == 2
    with pytest.raises(ValueError,match="does_not_succeed_current_head"):
        pin_policy_registry.append_verified_policy(
            succession_registry_path,succession_verified,calibration_input_sha256=input_v9_sha)
    with pytest.raises(ValueError,match="external_digest_mismatch"):
        pin_policy_registry.verify_current_head(
            succession_registry_path,expected_registry_sha256="0"*64,
            expected_policy_sha256=successor_policy["policy_sha256"],expected_policy_sequence=2,
            expected_previous_policy_sha256=succession_policy["policy_sha256"])
    with pytest.raises(ValueError,match="succession_pin_mismatch"):
        pin_deployment_policy.verify_policy(
            policy_path=succession_path,signature_path=succession_signature_path,
            public_key_path=deployment_public_path,trust_manifest_path=deployment_trust_path,
            trust_manifest_sha256=deployment_trust_sha,expected_policy_sha256=succession_policy["policy_sha256"],
            expected_calibration_input_sha256=input_v9_sha,checkpoint=checkpoint_report_v9,
            expected_sequence=2,expected_previous_policy_sha256="0"*64,now=now)
    with pytest.raises(ValueError,match="deployment_policy_external_digest_mismatch"):
        calibration.calibrate(bundle_v9,source_root,**{**v9_args,
            "runtime_pin_origin_review_deployment_policy_sha256":"0"*64})
    same_owner_policy=pin_deployment_policy.create_policy(policy_id="synthetic-same-owner-policy",
        deployment_owner_id="synthetic review checkpoint custodian",calibration_input_sha256=input_v9_sha,
        checkpoint=checkpoint_v9,trust_manifest_sha256=deployment_trust_sha,valid_for_seconds=1800,now=now)
    same_owner_path=external/"runtime-pin-origin-deployment-policy-same-owner.json"
    same_owner_path.write_text(json.dumps(same_owner_policy,sort_keys=True,indent=2)+"\n")
    same_owner_signature=pin_deployment_policy.sign_policy(policy_path=same_owner_path,
        private_key_path=deployment_private)
    same_owner_signature_path=external/"runtime-pin-origin-deployment-policy-same-owner.signature.json"
    same_owner_signature_path.write_text(json.dumps(same_owner_signature,sort_keys=True)+"\n")
    with pytest.raises(ValueError,match="deployment_policy_owner_not_independent"):
        pin_deployment_policy.verify_policy(policy_path=same_owner_path,
            signature_path=same_owner_signature_path,public_key_path=deployment_public_path,
            trust_manifest_path=deployment_trust_path,trust_manifest_sha256=deployment_trust_sha,
            expected_policy_sha256=same_owner_policy["policy_sha256"],
            expected_calibration_input_sha256=input_v9_sha,checkpoint=checkpoint_report_v9,now=now)
    reused_key_policy=pin_deployment_policy.create_policy(policy_id="synthetic-reused-checkpoint-key",
        deployment_owner_id="synthetic deployment owner",calibration_input_sha256=input_v9_sha,
        checkpoint=checkpoint_v9,trust_manifest_sha256=deployment_trust_sha,valid_for_seconds=1800,now=now)
    reused_key_path=external/"runtime-pin-origin-deployment-policy-reused-key.json"
    reused_key_path.write_text(json.dumps(reused_key_policy,sort_keys=True,indent=2)+"\n")
    reused_key_signature=pin_deployment_policy.sign_policy(policy_path=reused_key_path,
        private_key_path=checkpoint_private)
    reused_key_signature_path=external/"runtime-pin-origin-deployment-policy-reused-key.signature.json"
    reused_key_signature_path.write_text(json.dumps(reused_key_signature,sort_keys=True)+"\n")
    with pytest.raises(ValueError,match="deployment_policy_signer_not_independent"):
        pin_deployment_policy.verify_policy(policy_path=reused_key_path,
            signature_path=reused_key_signature_path,public_key_path=checkpoint_public_path,
            trust_manifest_path=deployment_trust_path,trust_manifest_sha256=deployment_trust_sha,
            expected_policy_sha256=reused_key_policy["policy_sha256"],
            expected_calibration_input_sha256=input_v9_sha,checkpoint=checkpoint_report_v9,now=now)
    bundle["schema"]="aetherstack.lab09-calibration-input/5"
    altered=bytearray(manifest_raw); altered[-2] ^= 1
    (source_root / bundle["cohort_manifest"]["source_reference"]).write_bytes(altered)
    with pytest.raises(ValueError, match="do not match the pinned digest"):
        calibration.calibrate(bundle,source_root)


def test_lab09_calibration_rejects_source_drift_overlap_and_wrong_policy_pin(tmp_path):
    bundle, source_root, refs = _fixture(tmp_path)
    outcome_ref, _ = refs["task-0"]
    (source_root / outcome_ref).write_text("changed bytes", encoding="utf-8")
    with pytest.raises(ValueError, match="do not match the pinned digest"):
        calibration.calibrate(bundle, source_root)

    bundle, source_root, _ = _fixture(tmp_path / "overlap")
    manifest_path = source_root / bundle["cohort_manifest"]["source_reference"]
    manifest = json.loads(manifest_path.read_text())
    manifest["confirmatory_task_ids"] = ["task-0", "heldout-2"]
    manifest_sha = _write(source_root, bundle["cohort_manifest"]["source_reference"], manifest)
    bundle["cohort_manifest"]["source_sha256"] = manifest_sha
    with pytest.raises(ValueError, match="disjoint"):
        calibration.calibrate(bundle, source_root)

    bundle, source_root, _ = _fixture(tmp_path / "policy")
    bundle["compact_model_arm"] = "incumbent"
    with pytest.raises(ValueError, match="distinct arms"):
        calibration.calibrate(bundle, source_root)


def test_lab09_calibration_review_is_source_bound_and_never_promotes(tmp_path):
    bundle, source_root, _ = _fixture(tmp_path)
    estimate = calibration.calibrate(bundle, source_root)
    estimate_path = tmp_path / "estimate.json"
    estimate_path.write_text(json.dumps(estimate, sort_keys=True) + "\n")
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps(bundle, sort_keys=True) + "\n")
    packet = create_packet(estimate_path, input_path, source_root, reviewer_id="reviewer-a", packet_id="packet-a")
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(packet, sort_keys=True) + "\n")
    assert check_packet(packet_path, estimate_path, input_path, source_root)["ready_for_operator_review"] is True

    key = Ed25519PrivateKey.generate()
    private = tmp_path / "reviewer-private.pem"
    public = tmp_path / "reviewer-public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private, 0o600); os.chmod(public, 0o600)
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    manifest = {"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"lab09-reviewer",
      "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
      "keys":[{"key_id":key_id,"owner":"reviewer-a","allowed_artifacts":["lab09_calibration_review_attestation"],
        "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    trust = tmp_path / "trust.json"
    trust.write_bytes(validate_and_canonicalize(json.dumps(manifest).encode()))
    trust_pin = hashlib.sha256(trust.read_bytes()).hexdigest()
    receipt = create_attestation(packet_path, estimate_path, input_path, source_root, reviewer_id="reviewer-a",
      disposition="accepted", rationale="Synthetic fixture review only.", trust_manifest_sha256=trust_pin, receipt_id="receipt-a")
    receipt_path = tmp_path / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True) + "\n")
    signature = sign_attestation(receipt_path, private)
    signature_path = tmp_path / "signature.json"
    signature_path.write_text(json.dumps(signature, sort_keys=True) + "\n")
    report = verify_attestation(receipt_path, signature_path, public, trust, trust_pin, packet_path, estimate_path, input_path, source_root)
    assert report["valid_receipt"] is True
    assert report["reviewer_identity_authenticated"] is True
    assert report["calibration_estimate_accepted"] is True
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["promotion_eligible"] is False
    assert report["production_access_granted"] is False
    index = tmp_path / "governance-receipts.jsonl"
    indexed = append_governance_receipt(index, report)
    assert indexed["event"] == "lab09_calibration_review_attestation_imported"
    assert indexed["authorization_changed"] is False
    assert indexed["data_rights_verified"] is False
    assert indexed["held_out_execution_authorized"] is False
    proposal = create_proposal(estimate_path, input_path, source_root, receipt_path, signature_path, public, trust,
        trust_pin, packet_path, proposal_id="proposal-a")
    proposal_path = tmp_path / "proposal.json"
    proposal_path.write_text(json.dumps(proposal,sort_keys=True)+"\n")
    assert proposal["proposed_configuration"]["large_model_single_sample_success_pct"] == 75
    assert proposal["proposed_configuration"]["compact_model_single_sample_success_pct"] == 50
    assert proposal["proposed_configuration"]["compact_attempt_cost_ratio"] == 0.5
    assert proposal["proposed_configuration"]["interactive_batch_size"] == 64
    assert proposal["uncertainty"]["large_model_single_sample_success_pct"]["block_bootstrap_95"]
    assert proposal["operator_status"] == "pending_explicit_operator_acceptance"
    assert proposal["limitations"]["may_affect_recommendation"] is False
    assert verify_proposal(proposal)["valid"] is True
    modified = json.loads(json.dumps(proposal))
    modified["proposed_configuration"]["interactive_batch_size"] = 65
    with pytest.raises(ValueError):
        verify_proposal(modified)

    operator_key = Ed25519PrivateKey.generate()
    operator_private = tmp_path / "operator-private.pem"
    operator_public = tmp_path / "operator-public.pem"
    operator_private.write_bytes(operator_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    operator_public.write_bytes(operator_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(operator_private, 0o600); os.chmod(operator_public, 0o600)
    operator_key_id = hashlib.sha256(operator_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    operator_manifest = {"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"lab09-operator",
      "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
      "keys":[{"key_id":operator_key_id,"owner":"operator-a","allowed_artifacts":["lab09_configuration_proposal_acceptance"],
        "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    operator_trust = tmp_path / "operator-trust.json"
    operator_trust.write_bytes(validate_and_canonicalize(json.dumps(operator_manifest).encode()))
    operator_trust_pin = hashlib.sha256(operator_trust.read_bytes()).hexdigest()
    authority_key = Ed25519PrivateKey.generate()
    authority_public = tmp_path / "identity-authority-public.pem"
    authority_public.write_bytes(authority_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    authority_id = hashlib.sha256(authority_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    authority_manifest = {"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"lab09-identity-authority",
      "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
      "keys":[{"key_id":authority_id,"owner":"directory-authority",
        "allowed_artifacts":["operator_key_identity_binding","operator_key_revocation_registry"],
        "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    authority_trust = tmp_path / "identity-authority-trust.json"
    authority_trust.write_bytes(validate_and_canonicalize(json.dumps(authority_manifest).encode()))
    authority_trust_pin = hashlib.sha256(authority_trust.read_bytes()).hexdigest()
    now = datetime.now(timezone.utc)
    tenant_namespace = hashlib.sha256(b"tenant-synthetic").hexdigest()
    operator_der = operator_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    operator_binding_key_id = hashlib.sha256(operator_der).hexdigest()
    registry = {"schema":"aetherstack.operator-key-revocation-registry/1","receipt_id":"lab09-revocations",
      "identity_authority_id":"directory-authority","identity_source_issuer":"https://directory.example.test",
      "identity_source_audience":"aetherstack-operator-governance","identity_source_policy_sha256":"a"*64,
      "registry_sequence":1,"previous_registry_sha256":None,"generated_at":now.isoformat().replace("+00:00","Z"),
      "valid_until":(now+timedelta(hours=12)).isoformat().replace("+00:00","Z"),
      "entries":[{"subject_id":"operator-a","tenant_namespace":tenant_namespace,"role":"decision_owner",
        "key_id":operator_binding_key_id,"status":"active"}],"trust_manifest_sha256":authority_trust_pin}
    registry["receipt_sha256"] = canonical_digest(registry)
    registry_message=f"aetherstack-external-governance-receipt-v1\0operator_key_revocation_registry\0{registry['receipt_sha256']}".encode()
    registry_sig={"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
      "artifact_kind":"operator_key_revocation_registry","artifact_sha256":registry["receipt_sha256"],
      "key_id":authority_id,"signature_base64":base64.b64encode(authority_key.sign(registry_message)).decode()}
    registry_path=tmp_path/"lab09-revocations.json"; registry_path.write_text(json.dumps(registry,sort_keys=True)+"\n")
    registry_signature_path=tmp_path/"lab09-revocations.sig.json"; registry_signature_path.write_text(json.dumps(registry_sig,sort_keys=True)+"\n")
    binding={"schema":"aetherstack.operator-key-identity-binding/1","receipt_id":"operator-a-binding",
      "identity_authority_id":"directory-authority","identity_source_issuer":"https://directory.example.test",
      "identity_source_audience":"aetherstack-operator-governance","identity_source_policy_sha256":"a"*64,
      "subject_id":"operator-a","tenant_namespace":tenant_namespace,"role":"decision_owner",
      "key_id":operator_binding_key_id,"key_algorithm":"Ed25519",
      "public_key_sha256":hashlib.sha256(operator_public.read_bytes()).hexdigest(),
      "revocation_registry_sha256":registry["receipt_sha256"],"revocation_checked_at":now.isoformat().replace("+00:00","Z"),
      "revocation_status":"active","issued_at":now.isoformat().replace("+00:00","Z"),
      "valid_until":(now+timedelta(days=30)).isoformat().replace("+00:00","Z"),"trust_manifest_sha256":authority_trust_pin}
    binding["receipt_sha256"] = canonical_digest(binding)
    binding_message=f"aetherstack-external-governance-receipt-v1\0operator_key_identity_binding\0{binding['receipt_sha256']}".encode()
    binding_sig={"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
      "artifact_kind":"operator_key_identity_binding","artifact_sha256":binding["receipt_sha256"],
      "key_id":authority_id,"signature_base64":base64.b64encode(authority_key.sign(binding_message)).decode()}
    binding_path=tmp_path/"operator-a-binding.json"; binding_path.write_text(json.dumps(binding,sort_keys=True)+"\n")
    binding_signature_path=tmp_path/"operator-a-binding.sig.json"; binding_signature_path.write_text(json.dumps(binding_sig,sort_keys=True)+"\n")
    acceptance = create_acceptance(proposal_path,estimate_path,input_path,source_root,receipt_path,signature_path,
      public,trust,trust_pin,packet_path,operator_public,binding_path,binding_signature_path,authority_public,
      authority_trust,authority_trust_pin,registry_path,registry_signature_path,
      tenant_id="tenant-synthetic",operator_id="operator-a",
      operator_role_claim="decision_owner",disposition="accepted",rationale="Synthetic proposal acceptance only.",
      trust_manifest_sha256=operator_trust_pin,receipt_id="acceptance-a")
    with pytest.raises(ValueError,match="lab09_operator_identity_binding_mismatch"):
        create_acceptance(proposal_path,estimate_path,input_path,source_root,receipt_path,signature_path,
          public,trust,trust_pin,packet_path,operator_public,binding_path,binding_signature_path,authority_public,
          authority_trust,authority_trust_pin,registry_path,registry_signature_path,
          tenant_id="tenant-other",operator_id="operator-a",operator_role_claim="decision_owner",
          disposition="accepted",rationale="Mismatched tenant fixture.",trust_manifest_sha256=operator_trust_pin,
          receipt_id="acceptance-wrong-tenant")
    acceptance_path = tmp_path / "acceptance.json"
    acceptance_path.write_text(json.dumps(acceptance,sort_keys=True)+"\n")
    acceptance_signature = tmp_path / "acceptance-signature.json"
    acceptance_signature.write_text(json.dumps(sign_acceptance(acceptance_path,operator_private),sort_keys=True)+"\n")
    acceptance_report = verify_acceptance(acceptance_path,acceptance_signature,operator_public,operator_trust,operator_trust_pin,
      proposal_path,estimate_path,input_path,source_root,receipt_path,signature_path,public,trust,trust_pin,packet_path,
      binding_path,binding_signature_path,authority_public,authority_trust,authority_trust_pin,registry_path,registry_signature_path)
    assert acceptance_report["valid_receipt"] is True
    assert acceptance_report["operator_identity_authenticated"] is True
    assert acceptance_report["operator_role_claim_authenticated"] is True
    assert acceptance_report["operator_role_independently_authenticated"] is False
    assert acceptance_report["tenant_scope_claim_authenticated"] is True
    assert acceptance_report["identity_source_independently_verified"] is False
    assert acceptance_report["recommendation_activation_eligible"] is False
    assert acceptance_report["held_out_execution_authorized"] is False
    indexed_acceptance = append_governance_receipt(index,acceptance_report)
    assert indexed_acceptance["event"] == "lab09_configuration_proposal_acceptance_imported"
    assert indexed_acceptance["authorization_changed"] is False

    estimate_path.write_text("{}\n")
    with pytest.raises(ValueError, match="packet_does_not_match|SHA-256 mismatch"):
        verify_attestation(receipt_path, signature_path, public, trust, trust_pin, packet_path, estimate_path, input_path, source_root)
