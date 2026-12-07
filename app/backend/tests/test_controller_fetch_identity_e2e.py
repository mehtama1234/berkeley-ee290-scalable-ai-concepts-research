"""Local-only integration of signed identity acceptance, status, and controller intent."""
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.backend.tests.test_controller_fetch_identity_acceptance import _bundle
from app.backend.tests.test_signer_rotation_controller import (
    _custody_receipt_files, _policy, _put, _signed_candidate)
from app.backend.tests.test_external_audit_provider_intake import _completed_template
from scripts.signer_rotation_controller import (
    consume_intent,
    create_ledger_checkpoint,
    create_decision,
    sign_decision,
    verify_intent_ledger,
    verify_candidate_against_live_workbench,
    canonical_digest,
)
from scripts.external_audit_retention import create_retention_attestation
from scripts.external_audit_pin_origin_review import create_review, sign_review, verify_review
from scripts.external_audit_pin_review_registry import append_verified_review
from scripts.external_audit_pin_policy_rotation import create_authorization, sign_authorization
from scripts.external_audit_pin_review_registry_checkpoint import create_checkpoint as create_pin_registry_checkpoint, sign_checkpoint as sign_pin_registry_checkpoint
from scripts.external_audit_pin_rotation_evidence_bundle import create_bundle as create_rotation_bundle
from scripts.verify_external_audit_pin_rotation_bundle import verify_registered_bundle
from scripts.export_external_audit_pin_rotation_bundle import export_registered_bundle
from scripts.summarize_operator_trial_status import summarize
from scripts.verify_controller_fetch_identity_acceptance import verify
from scripts.verify_controller_intent_retention import verify_controller_intent_retention
from scripts.external_audit_evidence_inventory import build_inventory
from scripts.verify_external_audit_evidence_package import verify_external_audit_evidence_package


def _external_audit_pin_review(tmp_path, *, inventory_sha256, checkpoint_pin,
        provider_pin, attestor_pin, custody_trust_pin, source_paths, now):
    review_dir = tmp_path.parent / (tmp_path.name + "-pin-origin-review")
    review_dir.mkdir()
    reviewer = Ed25519PrivateKey.generate()
    reviewer_id = "Independent Synthetic Reviewer"
    pins = {
        "checkpoint_public_key": checkpoint_pin,
        "provider_public_key": provider_pin,
        "attestor_public_key": attestor_pin,
        "custody_trust_manifest": custody_trust_pin,
    }
    sources = [{"pin_name": name, "source_reference": f"synthetic-source://{name}",
        "source_owner": f"synthetic owner for {name}",
        "reviewed_at": now.isoformat().replace("+00:00", "Z")} for name in pins]
    capture_input = _put(review_dir / "capture-input.json", {
        "schema": "aetherstack.external-audit-pin-source-capture-input/1",
        "capture_id": "synthetic-capture-1", "inventory_sha256": inventory_sha256,
        "sources": [{"pin_name": name, "expected_sha256": pins[name],
            "source_reference": f"synthetic-source://{name}",
            "source_owner": f"synthetic owner for {name}",
            "path": source_paths[name].relative_to(tmp_path).as_posix()} for name in pins],
    })
    repo_root = Path(__file__).resolve().parents[3]
    capture_process = subprocess.run([
        sys.executable, str(repo_root / "scripts/external_audit_pin_source_capture.py"),
        "--input", str(capture_input), "--source-root", str(tmp_path),
        "--output-root", str(review_dir / "captures"), "--retrieved-by", "synthetic-operator",
    ], cwd=repo_root, capture_output=True, text=True)
    assert capture_process.returncode == 0, capture_process.stdout + capture_process.stderr
    capture_report = json.loads(capture_process.stdout)
    capture_manifest = review_dir / "captures" / "synthetic-capture-1" / "capture-manifest.json"
    inspection_sha256 = capture_report["manifest_file_sha256"]
    now = datetime.now(timezone.utc)
    sources = [{"pin_name": name, "source_reference": f"synthetic-source://{name}",
        "source_owner": f"synthetic owner for {name}",
        "reviewed_at": now.isoformat().replace("+00:00", "Z")} for name in pins]
    receipt = create_review(review_id="synthetic-pin-review", reviewer_id=reviewer_id,
        inventory_sha256=inventory_sha256, inspection_manifest_sha256=inspection_sha256,
        pins=pins, sources=sources,
        valid_for_seconds=3600, now=now)
    receipt_path = _put(review_dir / "review.json", receipt)
    private_path = review_dir / "reviewer-private.pem"
    private_path.write_bytes(reviewer.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = review_dir / "reviewer-public.pem"
    public_path.write_bytes(reviewer.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    signature_path = _put(review_dir / "signature.json", sign_review(
        review_path=receipt_path, private_key_path=private_path))
    key_id = hashlib.sha256(reviewer.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    issued_at = now - timedelta(minutes=1)
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-external-audit-reviewer-policy",
        "issued_at": issued_at.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{"key_id": key_id, "owner": reviewer_id,
            "allowed_artifacts": ["external_audit_pin_origin_review", "external_audit_pin_policy_rotation"],
            "valid_from": issued_at.isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False}]}
    trust_path = _put(review_dir / "trust-manifest.json", trust)
    trust_pin = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    registry_path = review_dir / "review-registry.jsonl"
    repo_root = Path(__file__).resolve().parents[3]
    register = subprocess.run([
        sys.executable, str(repo_root / "scripts/external_audit_pin_origin_review.py"), "register",
        "--review", str(receipt_path), "--signature", str(signature_path),
        "--public-key", str(public_path), "--trust-manifest", str(trust_path),
        "--trust-manifest-sha256", trust_pin,
        "--inventory-sha256", inventory_sha256,
        "--inspection-manifest-sha256", inspection_sha256,
        "--checkpoint-public-key-sha256", checkpoint_pin,
        "--provider-public-key-sha256", provider_pin,
        "--attestor-public-key-sha256", attestor_pin,
        "--custody-trust-manifest-sha256", custody_trust_pin,
        "--registry", str(registry_path),
    ], cwd=repo_root, capture_output=True, text=True)
    assert register.returncode == 0, register.stdout + register.stderr
    registry_report = json.loads(register.stdout)
    review_inputs = {
        "pin_origin_review_path": receipt_path,
        "pin_origin_review_signature_path": signature_path,
        "pin_origin_review_public_key_path": public_path,
        "pin_origin_review_trust_manifest_path": trust_path,
        "pin_origin_review_trust_manifest_sha256": trust_pin,
        "pin_origin_review_registry_path": registry_path,
        "pin_origin_review_registry_sha256": registry_report["registry_sha256"],
        "pin_origin_inspection_manifest_path": capture_manifest,
        "pin_origin_inspection_manifest_sha256": inspection_sha256,
    }
    review_material = {
        "reviewer_private_key_path": private_path,
        "reviewer_id": reviewer_id,
        "pins": pins,
        "sources": sources,
        "review_id": receipt["review_id"],
        "review_sha256": receipt["review_sha256"],
        "issued_at": receipt["issued_at"],
        "inspection_manifest_sha256": inspection_sha256,
    }
    return review_inputs, review_material


def test_signed_identity_flows_through_status_and_controller_create_consume(tmp_path, monkeypatch):
    identity_dir = tmp_path / "identity"
    identity_dir.mkdir()
    identity_inputs = _bundle(identity_dir)
    identity = verify(**identity_inputs)
    assert identity["controller_fetch_identity_accepted"] is True

    source = _put(tmp_path / "source.json", {
        "schema": "aetherstack.trial-input-preflight/1",
        "source_pins_verified": True,
        "verified_source_count": 14,
        "required_source_count": 14,
        "issues": [],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    })
    status = summarize(source,
        controller_fetch_identity_receipt_path=identity_inputs["receipt_path"],
        controller_fetch_identity_signature_path=identity_inputs["signature_path"],
        controller_fetch_identity_public_key_path=identity_inputs["public_key_path"],
        controller_fetch_identity_trust_manifest_path=identity_inputs["trust_manifest_path"],
        controller_fetch_identity_trust_manifest_sha256=identity_inputs["trust_manifest_sha256"],
        controller_fetch_identity_revocation_runbook_path=identity_inputs["revocation_runbook_path"],
        controller_fetch_identity_revocation_runbook_version=identity_inputs["revocation_runbook_version"],
        controller_fetch_identity_environment_id=identity_inputs["environment_id"],
        controller_fetch_identity_issuer=identity_inputs["issuer"],
        controller_fetch_identity_jwks_url=identity_inputs["jwks_url"],
        controller_fetch_identity_audience=identity_inputs["audience"],
        controller_fetch_identity_service_subject=identity_inputs["service_subject"],
        controller_fetch_identity_tenant_id=identity_inputs["tenant_id"])
    gate = status["governance_gates"]["controller_fetch_identity_acceptance"]
    assert gate["receipt_sha256"] == identity["receipt_sha256"]
    assert gate["controller_fetch_identity_accepted"] is True
    assert gate["production_access_granted"] is False
    assert gate["deployment_triggered"] is False
    assert status["governance_gates"]["data_rights_verified"] is False
    assert status["governance_gates"]["held_out_execution_authorized"] is False
    assert status["ready_for_held_out_execution"] is False

    now = datetime.now(timezone.utc)
    observed_identity = {
        "subject": identity["service_subject"],
        "tenant_namespace": identity["tenant_namespace"],
        "issuer": identity["issuer"],
        "audience": identity["audience"],
        "roles": ["aetherstack:read"],
        "token_lifetime_seconds": 299,
    }
    candidate, evaluator_public = _signed_candidate(
        tmp_path, now, suffix="-e2e", tenant_namespace=identity["tenant_namespace"],
        controller_fetch_identity=observed_identity)
    candidate_path = _put(tmp_path / "candidate.json", candidate)
    policy_path = _put(tmp_path / "policy.json", _policy(now, evaluator_public))
    policy_pin = hashlib.sha256(policy_path.read_bytes()).hexdigest()

    # Simulate the API's tenant-scoped response and the evaluator's deterministic
    # recomputation. No issuer, Workbench, or production service is contacted.
    import scripts.evaluate_signer_rotation_release_candidate as evaluator
    raw_export = b'{"synthetic":"gate-export"}'
    monkeypatch.setattr(evaluator, "fetch_gate_export", lambda *_args, **_kwargs: (
        raw_export,
        "https://workbench.example/api/v1/production-gates",
        "https://workbench.example",
    ))
    live_report = {key: value for key, value in candidate.items() if key != "evaluation_signature"}
    monkeypatch.setattr(evaluator, "evaluate_candidate", lambda *_args, **_kwargs: live_report)

    verification_calls = []
    def verify_identity_again():
        report = verify(**identity_inputs)
        verification_calls.append(report["receipt_sha256"])
        return report

    def verify_live(report, accepted_identity):
        return verify_candidate_against_live_workbench(
            report,
            handoff_path=tmp_path / "synthetic-handoff.json",
            api_url="https://workbench.example",
            tenant_id=identity_inputs["tenant_id"],
            bearer_token="synthetic-token-never-sent",
            identity_acceptance=accepted_identity,
        )

    handoff = tmp_path / "synthetic-handoff.json"
    handoff.write_text("{}", encoding="utf-8")
    decision = create_decision(candidate_path, policy_path, policy_pin,
        "synthetic-controller", "exercise local identity flow",
        evaluator_public_key_path=evaluator_public,
        controller_identity_verifier=verify_identity_again,
        live_candidate_verifier=verify_live,
        now=now)
    assert decision["decision"] == "allow"
    assert decision["controller_identity_acceptance_sha256"] == identity["receipt_sha256"]
    decision_path = _put(tmp_path / "decision.json", decision)

    controller_key = Ed25519PrivateKey.generate()
    controller_private = tmp_path / "controller-private.pem"
    controller_public = tmp_path / "controller-public.pem"
    controller_private.write_bytes(controller_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    controller_public.write_bytes(controller_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    signature_path = _put(tmp_path / "decision-signature.json", sign_decision(decision_path, controller_private))
    ledger = tmp_path / "intent-ledger.jsonl"

    def assert_consume_blocked(label, expected_error=None):
        blocked_ledger = tmp_path / f"blocked-{label}.jsonl"
        with pytest.raises(ValueError, match=expected_error):
            consume_intent(decision_path, signature_path, controller_public,
                hashlib.sha256(controller_public.read_bytes()).hexdigest(), policy_path,
                policy_pin, candidate_path, blocked_ledger,
                evaluator_public_key_path=evaluator_public,
                controller_identity_verifier=verify_identity_again,
                live_candidate_verifier=verify_live,
                now=now)
        assert not blocked_ledger.exists()

    # Changes after intent creation must invalidate it before any ledger append.
    receipt_original = identity_inputs["receipt_path"].read_bytes()
    identity_inputs["receipt_path"].write_bytes(receipt_original.replace(
        b"Reviewed read-only controller identity", b"Changed read-only controller identity"))
    assert_consume_blocked("receipt-drift")
    identity_inputs["receipt_path"].write_bytes(receipt_original)

    runbook = identity_inputs["revocation_runbook_path"]
    runbook_original = runbook.read_bytes()
    runbook.write_bytes(runbook_original + b"Changed after intent creation.\n")
    assert_consume_blocked("runbook-drift", "configuration_mismatch")
    runbook.write_bytes(runbook_original)

    trust_path = identity_inputs["trust_manifest_path"]
    trust_original = trust_path.read_bytes()
    trust = json.loads(trust_original)
    trust["keys"][0]["revoked"] = True
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    assert_consume_blocked("trust-revocation")
    trust_path.write_bytes(trust_original)

    for label, changed_claim in (("tenant-drift", {"tenant_namespace": "f" * 64}),
                                 ("role-drift", {"roles": ["aetherstack:read", "aetherstack:write"]})):
        changed_identity = {**observed_identity, **changed_claim}
        changed_live_report = {**live_report, "controller_fetch_identity": changed_identity}
        monkeypatch.setattr(evaluator, "evaluate_candidate", lambda *_args, report=changed_live_report, **_kwargs: report)
        assert_consume_blocked(label, "controller_fetch_token_identity_does_not_match_acceptance")
    monkeypatch.setattr(evaluator, "evaluate_candidate", lambda *_args, **_kwargs: live_report)

    result = consume_intent(decision_path, signature_path, controller_public,
        hashlib.sha256(controller_public.read_bytes()).hexdigest(), policy_path,
        policy_pin, candidate_path, ledger,
        evaluator_public_key_path=evaluator_public,
        controller_identity_verifier=verify_identity_again,
        live_candidate_verifier=verify_live,
        now=now)

    assert result["intent_consumed"] is True
    assert verify_intent_ledger(ledger)["entry_count"] == 1
    assert verification_calls == [identity["receipt_sha256"]] * 4
    assert result["external_release_authorized"] is False
    assert result["deployment_triggered"] is False
    assert result["production_access_granted"] is False

    # Bind the consumed controller ledger to a signed checkpoint, then verify
    # provider-signed retention and a retrieved checkpoint copy. All parties are
    # synthetic; this exercises the reporting boundary without claiming custody.
    checkpoint_key, provider_key, custodian_key = (Ed25519PrivateKey.generate() for _ in range(3))
    checkpoint_private = tmp_path / "checkpoint-private.pem"
    checkpoint_public = tmp_path / "checkpoint-public.pem"
    provider_public = tmp_path / "provider-public.pem"
    custodian_private = tmp_path / "custodian-private.pem"
    custodian_public = tmp_path / "custodian-public.pem"
    for key, private_path, public_path in (
        (checkpoint_key, checkpoint_private, checkpoint_public),
        (custodian_key, custodian_private, custodian_public),
    ):
        private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo))
    provider_public.write_bytes(provider_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    checkpoint = create_ledger_checkpoint(ledger, "synthetic-auditor", checkpoint_private)
    checkpoint_path = _put(tmp_path / "controller-checkpoint.json", checkpoint)
    retrieved_checkpoint = tmp_path / "retrieved-checkpoint.json"
    retrieved_checkpoint.write_bytes(checkpoint_path.read_bytes())
    retrieved_checkpoint.chmod(0o600)
    provider_evidence = tmp_path / "provider-receipt.json"
    provider_evidence.write_text('{"receipt":"synthetic"}', encoding="utf-8")
    now_for_retention = datetime.now(timezone.utc)
    retrieval_reference = "object://synthetic-audit/controller-checkpoint-1"
    retention_until = (now_for_retention + timedelta(days=30)).replace(microsecond=0).isoformat()
    from services.audit_retention.provider_adapter import RECEIPT_DOMAIN
    provider_observation = {
        "schema": "aetherstack.external-audit-provider-readback-observation/1",
        "provider_id": "synthetic-store",
        "external_receipt_id": "synthetic-receipt-1",
        "object_identity": retrieval_reference,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "stored_artifact_sha256": hashlib.sha256(checkpoint_path.read_bytes()).hexdigest(),
        "retention_until": retention_until,
        "observed_at": (now_for_retention.replace(microsecond=0)).isoformat(),
        "retrieval_reference": retrieval_reference,
    }
    provider_observation["receipt_sha256"] = canonical_digest(provider_observation)
    provider_der = provider_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    import base64
    provider_observation["signature"] = {
        "schema": "aetherstack.external-audit-provider-retention-signature/1",
        "algorithm": "Ed25519",
        "key_id": hashlib.sha256(provider_der).hexdigest(),
        "signature_base64": base64.b64encode(provider_key.sign(
            RECEIPT_DOMAIN + provider_observation["receipt_sha256"].encode())).decode(),
    }
    provider_observation_path = _put(tmp_path / "provider-observation.json", provider_observation)
    checkpoint_pin = hashlib.sha256(checkpoint_public.read_bytes()).hexdigest()
    provider_pin = hashlib.sha256(provider_public.read_bytes()).hexdigest()
    retention_attestation = create_retention_attestation(
        checkpoint_path, retrieved_checkpoint, provider_evidence, provider_observation_path,
        checkpoint_public, checkpoint_pin, provider_public, provider_pin,
        "synthetic-store", "synthetic-receipt-1", "synthetic-custodian", retrieval_reference,
        provider_observation["observed_at"], retention_until, custodian_private,
        now=now_for_retention)
    retention_path = _put(tmp_path / "retention-attestation.json", retention_attestation)
    retention_inputs = dict(
        ledger_path=ledger, checkpoint_path=checkpoint_path,
        retrieved_checkpoint_path=retrieved_checkpoint,
        checkpoint_public_key_path=checkpoint_public,
        checkpoint_public_key_sha256=checkpoint_pin,
        attestation_path=retention_path,
        provider_receipt_evidence_path=provider_evidence,
        provider_observation_path=provider_observation_path,
        provider_public_key_path=provider_public, provider_public_key_sha256=provider_pin,
        attestor_public_key_path=custodian_public,
        attestor_public_key_sha256=hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
        now=now_for_retention)
    retention_report = verify_controller_intent_retention(**retention_inputs)
    assert retention_report["controller_ledger_integrity_verified"] is True
    assert retention_report["checkpoint_matches_current_ledger"] is True
    assert retention_report["retention_attestation_verified"] is True
    assert retention_report["provider_receipt_signature_verified"] is True
    assert retention_report["provider_retention_independently_verified"] is False
    assert retention_report["external_anchor_independently_observed"] is False
    assert retention_report["custodian_key_owner_independently_pinned"] is False
    assert retention_report["production_access_granted"] is False
    assert retention_report["deployment_triggered"] is False

    custody = _custody_receipt_files(tmp_path / "custody", custodian_key,
        owner="synthetic-custodian")
    custody_inputs = {
        **retention_inputs,
        "custody_receipt_path": custody[0],
        "custody_signature_path": custody[1],
        "custody_signer_public_key_path": custody[2],
        "custody_trust_manifest_path": custody[3],
        "custody_trust_manifest_sha256": custody[4],
    }
    custody_report = verify_controller_intent_retention(**custody_inputs)
    assert custody_report["custodian_key_owner_independently_pinned"] is True

    provider_intake = _completed_template()
    provider_intake["provider"]["provider_id"] = "synthetic-store"
    provider_intake["receipt_contract"]["signer_key_sha256"] = provider_pin
    provider_intake["retrieval"]["object_identity_reference"] = retrieval_reference
    provider_intake["retention"]["external_receipt_id"] = "synthetic-receipt-1"
    provider_intake["retention"]["minimum_days"] = 1
    provider_intake_path = _put(tmp_path / "provider-intake.json", provider_intake)
    role_paths = {
        "provider_intake": provider_intake_path,
        "controller_checkpoint": checkpoint_path,
        "retrieved_checkpoint": retrieved_checkpoint,
        "provider_receipt": provider_evidence,
        "provider_observation": provider_observation_path,
        "checkpoint_public_key": checkpoint_public,
        "provider_public_key": provider_public,
        "retention_attestation": retention_path,
        "attestor_public_key": custodian_public,
        "custody_receipt": custody[0],
        "custody_signature": custody[1],
        "custody_signer_public_key": custody[2],
        "custody_trust_manifest": custody[3],
    }
    package_index_path = tmp_path / "complete-evidence-index.json"
    package_index_path.write_text(json.dumps({
        "schema": "aetherstack.external-audit-evidence-index/1",
        "package_id": "synthetic-controller-retention-package",
        "artifacts": {role: path.relative_to(tmp_path).as_posix() for role, path in role_paths.items()},
        "unknowns": [],
    }, sort_keys=True), encoding="utf-8")
    inventory = build_inventory(tmp_path, package_index_path)
    inventory_path = _put(tmp_path / "complete-evidence-inventory.json", inventory)
    package_inputs = dict(
        package_root=tmp_path,
        inventory_path=inventory_path,
        expected_inventory_sha256=inventory["inventory_sha256"],
        ledger_path=ledger,
        checkpoint_public_key_sha256=checkpoint_pin,
        provider_public_key_sha256=provider_pin,
        attestor_public_key_sha256=hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
        custody_trust_manifest_sha256=custody[4],
        now=now_for_retention)
    review_inputs, review_material = _external_audit_pin_review(tmp_path,
        inventory_sha256=inventory["inventory_sha256"], checkpoint_pin=checkpoint_pin,
        provider_pin=provider_pin,
        attestor_pin=hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
        custody_trust_pin=custody[4],
        source_paths={"checkpoint_public_key": checkpoint_public,
            "provider_public_key": provider_public,
            "attestor_public_key": custodian_public,
            "custody_trust_manifest": custody[3]},
        now=now_for_retention)
    package_inputs["now"] = datetime.fromisoformat(review_material["issued_at"].replace("Z", "+00:00"))
    package_report = verify_external_audit_evidence_package(**package_inputs, **review_inputs)
    assert package_report["inventory_integrity_verified"] is True
    assert package_report["provider_intake_preflight_passed"] is True
    assert package_report["provider_intake_bindings_match_retention_evidence"] is True
    assert package_report["external_retention_verified"] is False
    assert package_report["pin_origin_reviewer_receipt"]["status"] == "verified_reviewer_receipt"
    assert package_report["pin_origin_reviewer_receipt"]["reviewer_receipt_verified"] is True
    assert package_report["pin_origin_reviewer_receipt"]["pin_origin_independently_verified"] is False
    assert package_report["pin_origin_reviewer_receipt"]["registry_entry_count"] == 1
    mismatched_sources = [dict(item) for item in review_material["sources"]]
    mismatched_sources[0]["source_reference"] = "synthetic-source://different-record"
    mismatched_receipt = create_review(review_id="synthetic-wrong-source-binding",
        reviewer_id=review_material["reviewer_id"], inventory_sha256=inventory["inventory_sha256"],
        inspection_manifest_sha256=review_material["inspection_manifest_sha256"],
        pins=review_material["pins"], sources=mismatched_sources, valid_for_seconds=3600,
        now=datetime.fromisoformat(review_material["issued_at"].replace("Z", "+00:00")))
    mismatched_path = _put(review_inputs["pin_origin_review_path"].parent / "mismatched-source-review.json",
        mismatched_receipt)
    mismatched_signature_path = _put(
        review_inputs["pin_origin_review_path"].parent / "mismatched-source-signature.json",
        sign_review(review_path=mismatched_path,
            private_key_path=review_material["reviewer_private_key_path"]))
    with pytest.raises(ValueError, match="external_audit_pin_review_does_not_match_captured_source"):
        verify_external_audit_evidence_package(**package_inputs, **{
            **review_inputs, "pin_origin_review_path": mismatched_path,
            "pin_origin_review_signature_path": mismatched_signature_path,
        })
    captured_key = (review_inputs["pin_origin_inspection_manifest_path"].parent
        / "checkpoint_public_key.bin")
    captured_key_bytes = captured_key.read_bytes()
    captured_key.write_bytes(captured_key_bytes + b"changed")
    with pytest.raises(ValueError, match="pin_source_capture_artifact_digest_mismatch"):
        verify_external_audit_evidence_package(**package_inputs, **review_inputs)
    captured_key.write_bytes(captured_key_bytes)
    no_review_report = verify_external_audit_evidence_package(**package_inputs)
    assert no_review_report["pin_origin_reviewer_receipt"]["status"] == "not_provided"
    with pytest.raises(ValueError, match="external_audit_pin_origin_review_inputs_must_be_complete"):
        verify_external_audit_evidence_package(**package_inputs,
            pin_origin_review_path=review_inputs["pin_origin_review_path"])
    with pytest.raises(ValueError, match="external_audit_pin_review_validity_window_invalid"):
        verify_external_audit_evidence_package(**{
            **package_inputs, **review_inputs,
            "now": now_for_retention + timedelta(hours=2),
        })
    reviewer_trust = json.loads(review_inputs["pin_origin_review_trust_manifest_path"].read_text())
    reviewer_trust["keys"][0]["owner"] = "Different reviewer"
    _put(review_inputs["pin_origin_review_trust_manifest_path"], reviewer_trust)
    with pytest.raises(ValueError, match="external_audit_pin_review_trust_owner_mismatch"):
        verify_external_audit_evidence_package(**package_inputs, **{
            **review_inputs,
            "pin_origin_review_trust_manifest_sha256": hashlib.sha256(
                review_inputs["pin_origin_review_trust_manifest_path"].read_bytes()).hexdigest(),
        })
    _put(review_inputs["pin_origin_review_trust_manifest_path"], {
        **reviewer_trust,
        "keys": [{**reviewer_trust["keys"][0], "owner": "Independent Synthetic Reviewer"}],
    })
    review_inputs["pin_origin_review_trust_manifest_sha256"] = hashlib.sha256(
        review_inputs["pin_origin_review_trust_manifest_path"].read_bytes()).hexdigest()
    operator_status = summarize(source,
        external_audit_evidence_package_root_path=tmp_path,
        external_audit_evidence_inventory_path=inventory_path,
        external_audit_evidence_inventory_sha256=inventory["inventory_sha256"],
        external_audit_controller_ledger_path=ledger,
        external_audit_checkpoint_public_key_sha256=checkpoint_pin,
        external_audit_provider_public_key_sha256=provider_pin,
        external_audit_attestor_public_key_sha256=hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
        external_audit_custody_trust_manifest_sha256=custody[4],
        external_audit_pin_origin_review_path=review_inputs["pin_origin_review_path"],
        external_audit_pin_origin_review_signature_path=review_inputs["pin_origin_review_signature_path"],
        external_audit_pin_origin_review_public_key_path=review_inputs["pin_origin_review_public_key_path"],
        external_audit_pin_origin_review_trust_manifest_path=review_inputs["pin_origin_review_trust_manifest_path"],
        external_audit_pin_origin_review_trust_manifest_sha256=review_inputs["pin_origin_review_trust_manifest_sha256"],
        external_audit_pin_origin_review_registry_path=review_inputs["pin_origin_review_registry_path"],
        external_audit_pin_origin_review_registry_sha256=review_inputs["pin_origin_review_registry_sha256"],
        external_audit_pin_origin_inspection_manifest_path=review_inputs["pin_origin_inspection_manifest_path"],
        external_audit_pin_origin_inspection_manifest_sha256=review_inputs["pin_origin_inspection_manifest_sha256"])
    audit_gate = operator_status["governance_gates"]["external_audit_evidence_package"]
    assert audit_gate["status"] == "verified_package"
    assert audit_gate["inventory_sha256"] == inventory["inventory_sha256"]
    assert audit_gate["retention_attestation_verified"] is True
    assert audit_gate["custodian_key_owner_independently_pinned"] is True
    assert audit_gate["pin_origin_independently_verified"] is False
    assert audit_gate["pin_origin_review_status"] == "verified_reviewer_receipt"
    assert audit_gate["pin_origin_review_sha256"] is not None
    assert audit_gate["pin_origin_review_reviewer_id"] == "Independent Synthetic Reviewer"
    assert audit_gate["pin_origin_reviewed_pin_count"] == 4
    assert audit_gate["pin_origin_reviewer_receipt_verified"] is True
    assert audit_gate["pin_origin_review_registry_entry_count"] == 1
    assert audit_gate["pin_origin_review_registry_head_sequence"] == 1
    assert audit_gate["pin_origin_reviewer_key_rotation_count"] == 0
    assert audit_gate["pin_origin_policy_rotation_authorization_sha256"] is None
    assert audit_gate["pin_origin_policy_rotation_authorizer_id"] is None
    assert audit_gate["pin_origin_inspection_source_count"] == 4
    assert audit_gate["pin_origin_inspection_all_pin_digests_match"] is True
    assert audit_gate["pin_origin_inspection_retrieved_by"] == "synthetic-operator"
    assert audit_gate["external_retention_verified"] is False
    assert any("key-pin origins" in action for action in operator_status["next_actions"])

    repo_root = Path(__file__).resolve().parents[3]
    status_output = tmp_path / "operator-status-cli.json"
    cli = subprocess.run([
        sys.executable, str(repo_root / "scripts/summarize_operator_trial_status.py"),
        str(source), "--output", str(status_output),
        "--external-audit-evidence-package-root", str(tmp_path),
        "--external-audit-evidence-inventory", str(inventory_path),
        "--external-audit-evidence-inventory-sha256", inventory["inventory_sha256"],
        "--external-audit-controller-ledger", str(ledger),
        "--external-audit-checkpoint-public-key-sha256", checkpoint_pin,
        "--external-audit-provider-public-key-sha256", provider_pin,
        "--external-audit-attestor-public-key-sha256", hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
        "--external-audit-custody-trust-manifest-sha256", custody[4],
        "--external-audit-pin-origin-review", str(review_inputs["pin_origin_review_path"]),
        "--external-audit-pin-origin-review-signature", str(review_inputs["pin_origin_review_signature_path"]),
        "--external-audit-pin-origin-review-public-key", str(review_inputs["pin_origin_review_public_key_path"]),
        "--external-audit-pin-origin-review-trust-manifest", str(review_inputs["pin_origin_review_trust_manifest_path"]),
        "--external-audit-pin-origin-review-trust-manifest-sha256", review_inputs["pin_origin_review_trust_manifest_sha256"],
        "--external-audit-pin-origin-review-registry", str(review_inputs["pin_origin_review_registry_path"]),
        "--external-audit-pin-origin-review-registry-sha256", review_inputs["pin_origin_review_registry_sha256"],
        "--external-audit-pin-origin-inspection-manifest", str(review_inputs["pin_origin_inspection_manifest_path"]),
        "--external-audit-pin-origin-inspection-manifest-sha256", review_inputs["pin_origin_inspection_manifest_sha256"],
    ], cwd=repo_root, capture_output=True, text=True)
    assert cli.returncode == 0, cli.stderr
    cli_gate = json.loads(status_output.read_text(encoding="utf-8"))["governance_gates"]["external_audit_evidence_package"]
    assert cli_gate["status"] == "verified_package"
    assert cli_gate["external_retention_verified"] is False
    assert cli_gate["pin_origin_independently_verified"] is False
    assert cli_gate["pin_origin_reviewer_receipt_verified"] is True

    rotation_now = datetime.now(timezone.utc)
    rotated_reviewer = Ed25519PrivateKey.generate()
    rotated_reviewer_id = "Rotated Synthetic Reviewer"
    rotated_private_path = review_inputs["pin_origin_review_path"].parent / "rotated-reviewer-private.pem"
    rotated_private_path.write_bytes(rotated_reviewer.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    rotated_public_path = review_inputs["pin_origin_review_path"].parent / "rotated-reviewer-public.pem"
    rotated_public_path.write_bytes(rotated_reviewer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    rotated_key_id = hashlib.sha256(rotated_reviewer.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    policy_issued = rotation_now - timedelta(minutes=1)
    rotated_trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "rotated-synthetic-reviewer-policy",
        "issued_at": policy_issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (rotation_now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{"key_id": rotated_key_id, "owner": rotated_reviewer_id,
            "allowed_artifacts": ["external_audit_pin_origin_review"],
            "valid_from": policy_issued.isoformat().replace("+00:00", "Z"),
            "valid_until": (rotation_now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False}],
    }
    rotated_trust_path = _put(review_inputs["pin_origin_review_path"].parent / "rotated-trust-manifest.json",
        rotated_trust)
    rotated_trust_pin = hashlib.sha256(rotated_trust_path.read_bytes()).hexdigest()
    rotated_sources = [{"pin_name": name, "source_reference": f"synthetic-source://{name}",
        "source_owner": f"synthetic owner for {name}",
        "reviewed_at": rotation_now.isoformat().replace("+00:00", "Z")}
        for name in review_material["pins"]]
    rotated_receipt = create_review(review_id="synthetic-pin-review-rotated-policy",
        reviewer_id=rotated_reviewer_id, inventory_sha256=inventory["inventory_sha256"],
        inspection_manifest_sha256=review_material["inspection_manifest_sha256"],
        pins=review_material["pins"], sources=rotated_sources, valid_for_seconds=3600,
        sequence=2, supersedes_review_sha256=review_material["review_sha256"], now=rotation_now)
    rotated_path = _put(review_inputs["pin_origin_review_path"].parent / "rotated-review.json", rotated_receipt)
    rotated_signature_path = _put(review_inputs["pin_origin_review_path"].parent / "rotated-signature.json",
        sign_review(review_path=rotated_path, private_key_path=rotated_private_path))
    rotation_bindings = {
        "previous_policy_sha256": review_inputs["pin_origin_review_trust_manifest_sha256"],
        "next_policy_sha256": rotated_trust_pin,
        "previous_reviewer_key_id": hashlib.sha256(review_inputs["pin_origin_review_public_key_path"].read_bytes()).hexdigest(),
        "next_reviewer_key_id": rotated_key_id,
        "previous_review_sha256": review_material["review_sha256"],
        "next_review_sha256": rotated_receipt["review_sha256"],
        "inventory_sha256": inventory["inventory_sha256"],
        "inspection_manifest_sha256": review_material["inspection_manifest_sha256"],
    }
    # Key IDs hash DER SubjectPublicKeyInfo, not PEM bytes.
    old_public = serialization.load_pem_public_key(review_inputs["pin_origin_review_public_key_path"].read_bytes())
    rotation_bindings["previous_reviewer_key_id"] = hashlib.sha256(old_public.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    rotation_authorization = create_authorization(authorization_id="synthetic-policy-rotation",
        authorizer_id=review_material["reviewer_id"], bindings=rotation_bindings,
        review_sequence=2, valid_for_seconds=1800, now=rotation_now)
    rotation_auth_path = _put(review_inputs["pin_origin_review_path"].parent / "policy-rotation.json",
        rotation_authorization)
    rotation_auth_sig_path = _put(review_inputs["pin_origin_review_path"].parent / "policy-rotation-signature.json",
        sign_authorization(authorization_path=rotation_auth_path,
            private_key_path=review_material["reviewer_private_key_path"]))
    prior_registry_sha256 = hashlib.sha256(
        review_inputs["pin_origin_review_registry_path"].read_bytes()).hexdigest()
    rotation_bundle_dir = review_inputs["pin_origin_review_path"].parent / "rotation-evidence-bundle"
    rotation_bundle = create_rotation_bundle(output_dir=rotation_bundle_dir,
        previous_registry_sha256=prior_registry_sha256,
        source_references=["synthetic-source://reviewer-policy-transition"],
        artifacts={"authorization": rotation_auth_path,
            "authorization_signature": rotation_auth_sig_path,
            "proposed_review": rotated_path,
            "proposed_review_signature": rotated_signature_path,
            "previous_reviewer_public_key": review_inputs["pin_origin_review_public_key_path"],
            "previous_policy": review_inputs["pin_origin_review_trust_manifest_path"],
            "next_reviewer_public_key": rotated_public_path,
            "next_policy": rotated_trust_path,
            "inventory": inventory_path,
            "inspection_manifest": review_inputs["pin_origin_inspection_manifest_path"]})
    rotation_bundle_reference = "synthetic://rotation-bundles/policy-rotation-2"
    rotate = subprocess.run([
        sys.executable, str(repo_root / "scripts/external_audit_pin_origin_review.py"), "register",
        "--review", str(rotated_path), "--signature", str(rotated_signature_path),
        "--public-key", str(rotated_public_path), "--trust-manifest", str(rotated_trust_path),
        "--trust-manifest-sha256", rotated_trust_pin,
        "--inventory-sha256", inventory["inventory_sha256"],
        "--inspection-manifest-sha256", review_material["inspection_manifest_sha256"],
        "--checkpoint-public-key-sha256", checkpoint_pin,
        "--provider-public-key-sha256", provider_pin,
        "--attestor-public-key-sha256", hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
        "--custody-trust-manifest-sha256", custody[4],
        "--registry", str(review_inputs["pin_origin_review_registry_path"]),
        "--policy-rotation-authorization", str(rotation_auth_path),
        "--policy-rotation-signature", str(rotation_auth_sig_path),
        "--policy-rotation-public-key", str(review_inputs["pin_origin_review_public_key_path"]),
        "--policy-rotation-old-trust-manifest", str(review_inputs["pin_origin_review_trust_manifest_path"]),
        "--rotation-evidence-bundle", str(rotation_bundle_dir),
        "--rotation-evidence-bundle-sha256", rotation_bundle["bundle_sha256"],
        "--rotation-evidence-bundle-reference", rotation_bundle_reference,
        "--inventory", str(inventory_path),
        "--inspection-manifest", str(review_inputs["pin_origin_inspection_manifest_path"]),
    ], cwd=repo_root, capture_output=True, text=True)
    assert rotate.returncode == 0, rotate.stdout + rotate.stderr
    rotated_registry_sha256 = json.loads(rotate.stdout)["registry_sha256"]
    bundle_reconciliation = verify_registered_bundle(
        registry_path=review_inputs["pin_origin_review_registry_path"],
        expected_registry_sha256=rotated_registry_sha256,
        bundle_dir=rotation_bundle_dir, expected_bundle_sha256=rotation_bundle["bundle_sha256"],
        bundle_reference=rotation_bundle_reference)
    assert bundle_reconciliation["verified"] is True
    assert bundle_reconciliation["historical_entry"] is False
    bundle_cli = subprocess.run([
        sys.executable, str(repo_root / "scripts/verify_external_audit_pin_rotation_bundle.py"),
        "--registry", str(review_inputs["pin_origin_review_registry_path"]),
        "--registry-sha256", rotated_registry_sha256,
        "--bundle-dir", str(rotation_bundle_dir),
        "--bundle-sha256", rotation_bundle["bundle_sha256"],
        "--bundle-reference", rotation_bundle_reference,
    ], cwd=repo_root, capture_output=True, text=True)
    assert bundle_cli.returncode == 0, bundle_cli.stdout + bundle_cli.stderr
    assert json.loads(bundle_cli.stdout)["verified"] is True
    bundle_reference_mapping = _put(review_inputs["pin_origin_review_path"].parent / "bundle-reference-map.json",
        {rotation_bundle_reference: rotation_bundle_dir.name})
    source_bundle_bytes = {path.name: path.read_bytes() for path in rotation_bundle_dir.iterdir()}
    exported_bundle_dir = review_inputs["pin_origin_review_path"].parent / "rotation-bundle-export"
    exported = export_registered_bundle(
        registry_path=review_inputs["pin_origin_review_registry_path"],
        registry_sha256=rotated_registry_sha256,
        bundle_reference=rotation_bundle_reference,
        bundle_sha256=rotation_bundle["bundle_sha256"],
        bundle_root=rotation_bundle_dir.parent,
        reference_mapping_path=bundle_reference_mapping,
        output_dir=exported_bundle_dir)
    assert exported["exported"] is True
    assert exported["source_modified"] is False
    assert {path.name: path.read_bytes() for path in rotation_bundle_dir.iterdir()} == source_bundle_bytes
    with pytest.raises(FileExistsError):
        export_registered_bundle(
            registry_path=review_inputs["pin_origin_review_registry_path"],
            registry_sha256=rotated_registry_sha256,
            bundle_reference=rotation_bundle_reference,
            bundle_sha256=rotation_bundle["bundle_sha256"],
            bundle_root=rotation_bundle_dir.parent,
            reference_mapping_path=bundle_reference_mapping,
            output_dir=exported_bundle_dir)
    assert {path.name: path.read_bytes() for path in rotation_bundle_dir.iterdir()} == source_bundle_bytes
    cli_export_dir = review_inputs["pin_origin_review_path"].parent / "rotation-bundle-export-cli"
    export_cli = subprocess.run([
        sys.executable, str(repo_root / "scripts/export_external_audit_pin_rotation_bundle.py"),
        "--registry", str(review_inputs["pin_origin_review_registry_path"]),
        "--registry-sha256", rotated_registry_sha256,
        "--bundle-reference", rotation_bundle_reference,
        "--bundle-sha256", rotation_bundle["bundle_sha256"],
        "--bundle-root", str(rotation_bundle_dir.parent),
        "--reference-mapping", str(bundle_reference_mapping),
        "--output-dir", str(cli_export_dir),
    ], cwd=repo_root, capture_output=True, text=True)
    assert export_cli.returncode == 0, export_cli.stdout + export_cli.stderr
    assert json.loads(export_cli.stdout)["exported"] is True
    rotated_inputs = {
        **review_inputs,
        "pin_origin_review_path": rotated_path,
        "pin_origin_review_signature_path": rotated_signature_path,
        "pin_origin_review_public_key_path": rotated_public_path,
        "pin_origin_review_trust_manifest_path": rotated_trust_path,
        "pin_origin_review_trust_manifest_sha256": rotated_trust_pin,
        "pin_origin_review_registry_sha256": rotated_registry_sha256,
    }
    checkpoint_key = Ed25519PrivateKey.generate()
    checkpoint_private_path = _put(review_inputs["pin_origin_review_path"].parent / "checkpoint-private.pem", "")
    checkpoint_private_path.write_bytes(checkpoint_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    checkpoint_public_path = _put(review_inputs["pin_origin_review_path"].parent / "checkpoint-public.pem", "")
    checkpoint_public_path.write_bytes(checkpoint_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    checkpoint_key_id = hashlib.sha256(checkpoint_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    checkpoint_issued = rotation_now - timedelta(minutes=1)
    checkpoint_trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-independent-checkpoint-policy",
        "issued_at": checkpoint_issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (rotation_now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{"key_id": checkpoint_key_id, "owner": "Synthetic Registry Custodian",
            "allowed_artifacts": ["external_audit_pin_review_registry_checkpoint"],
            "valid_from": checkpoint_issued.isoformat().replace("+00:00", "Z"),
            "valid_until": (rotation_now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False}]}
    checkpoint_trust_path = _put(review_inputs["pin_origin_review_path"].parent / "checkpoint-trust.json", checkpoint_trust)
    checkpoint_trust_pin = hashlib.sha256(checkpoint_trust_path.read_bytes()).hexdigest()
    registry_checkpoint = create_pin_registry_checkpoint(
        registry_path=review_inputs["pin_origin_review_registry_path"],
        owner_id="Synthetic Registry Custodian", trust_manifest_path=checkpoint_trust_path,
        trust_manifest_sha256=checkpoint_trust_pin)
    registry_checkpoint_path = _put(review_inputs["pin_origin_review_path"].parent / "registry-checkpoint.json", registry_checkpoint)
    registry_checkpoint_signature_path = _put(review_inputs["pin_origin_review_path"].parent / "registry-checkpoint-signature.json",
        sign_pin_registry_checkpoint(checkpoint_path=registry_checkpoint_path,
            private_key_path=checkpoint_private_path))
    checkpoint_inputs = {
        "pin_origin_registry_checkpoint_path": registry_checkpoint_path,
        "pin_origin_registry_checkpoint_signature_path": registry_checkpoint_signature_path,
        "pin_origin_registry_checkpoint_public_key_path": checkpoint_public_path,
        "pin_origin_registry_checkpoint_trust_manifest_path": checkpoint_trust_path,
        "pin_origin_registry_checkpoint_trust_manifest_sha256": checkpoint_trust_pin,
        "pin_origin_registry_checkpoint_sha256": registry_checkpoint["checkpoint_sha256"],
    }
    rotated_package = verify_external_audit_evidence_package(**{
        **package_inputs, **rotated_inputs, **checkpoint_inputs, "now": rotation_now,
    })
    rotated_gate = summarize(source,
        external_audit_evidence_package_root_path=tmp_path,
        external_audit_evidence_inventory_path=inventory_path,
        external_audit_evidence_inventory_sha256=inventory["inventory_sha256"],
        external_audit_controller_ledger_path=ledger,
        external_audit_checkpoint_public_key_sha256=checkpoint_pin,
        external_audit_provider_public_key_sha256=provider_pin,
        external_audit_attestor_public_key_sha256=hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
        external_audit_custody_trust_manifest_sha256=custody[4],
        external_audit_pin_origin_review_path=rotated_path,
        external_audit_pin_origin_review_signature_path=rotated_signature_path,
        external_audit_pin_origin_review_public_key_path=rotated_public_path,
        external_audit_pin_origin_review_trust_manifest_path=rotated_trust_path,
        external_audit_pin_origin_review_trust_manifest_sha256=rotated_trust_pin,
        external_audit_pin_origin_review_registry_path=review_inputs["pin_origin_review_registry_path"],
        external_audit_pin_origin_review_registry_sha256=rotated_registry_sha256,
        external_audit_pin_origin_inspection_manifest_path=review_inputs["pin_origin_inspection_manifest_path"],
        external_audit_pin_origin_inspection_manifest_sha256=review_inputs["pin_origin_inspection_manifest_sha256"],
        external_audit_pin_origin_registry_checkpoint_path=registry_checkpoint_path,
        external_audit_pin_origin_registry_checkpoint_signature_path=registry_checkpoint_signature_path,
        external_audit_pin_origin_registry_checkpoint_public_key_path=checkpoint_public_path,
        external_audit_pin_origin_registry_checkpoint_trust_manifest_path=checkpoint_trust_path,
        external_audit_pin_origin_registry_checkpoint_trust_manifest_sha256=checkpoint_trust_pin,
        external_audit_pin_origin_registry_checkpoint_sha256=registry_checkpoint["checkpoint_sha256"],
    )["governance_gates"]["external_audit_evidence_package"]
    assert rotated_package["pin_origin_reviewer_receipt"]["reviewer_id"] == rotated_reviewer_id
    assert rotated_gate["pin_origin_review_status"] == "verified_reviewer_receipt"
    assert rotated_gate["pin_origin_review_registry_head_sequence"] == 2
    assert rotated_gate["pin_origin_reviewer_key_rotation_count"] == 1
    assert rotated_gate["pin_origin_reviewer_policy_rotation_count"] == 1
    assert rotated_gate["pin_origin_policy_rotation_authorization_sha256"] == rotation_authorization["authorization_sha256"]
    assert rotated_gate["pin_origin_policy_rotation_authorizer_id"] == review_material["reviewer_id"]
    assert rotated_gate["pin_origin_policy_rotation_authorizer_key_id"] == rotation_bindings["previous_reviewer_key_id"]
    assert rotated_gate["pin_origin_policy_rotation_bundle_sha256"] == rotation_bundle["bundle_sha256"]
    assert rotated_gate["pin_origin_policy_rotation_bundle_reference"] == rotation_bundle_reference
    assert rotated_gate["pin_origin_independently_verified"] is False
    assert rotated_gate["pin_origin_registry_checkpoint_status"] == "valid_checkpoint"
    assert rotated_gate["pin_origin_registry_checkpoint_sha256"] == registry_checkpoint["checkpoint_sha256"]
    assert rotated_gate["pin_origin_registry_checkpoint_owner_id"] == "Synthetic Registry Custodian"
    assert rotated_gate["pin_origin_registry_checkpoint_registry_sha256"] == rotated_registry_sha256
    with pytest.raises(ValueError, match="external_audit_pin_review_is_not_current_registry_head"):
        verify_external_audit_evidence_package(**{
            **package_inputs, **review_inputs,
            "pin_origin_review_registry_sha256": rotated_registry_sha256,
            "now": rotation_now,
        })

    revocation_now = rotation_now + timedelta(minutes=1)
    revoked_receipt = create_review(review_id="synthetic-pin-review-revocation",
        reviewer_id=rotated_reviewer_id, inventory_sha256=inventory["inventory_sha256"],
        inspection_manifest_sha256=review_material["inspection_manifest_sha256"],
        pins=review_material["pins"], sources=rotated_sources, valid_for_seconds=3600,
        sequence=3, supersedes_review_sha256=rotated_receipt["review_sha256"],
        review_action="revoke", now=revocation_now)
    revoked_path = _put(review_inputs["pin_origin_review_path"].parent / "revoked-review.json", revoked_receipt)
    revoked_signature_path = _put(review_inputs["pin_origin_review_path"].parent / "revoked-signature.json",
        sign_review(review_path=revoked_path, private_key_path=rotated_private_path))
    revoked_report = verify_review(review_path=revoked_path,
        signature_path=revoked_signature_path,
        public_key_path=rotated_public_path,
        trust_manifest_path=rotated_trust_path,
        trust_manifest_sha256=rotated_trust_pin,
        expected_inventory_sha256=inventory["inventory_sha256"],
        expected_inspection_manifest_sha256=review_material["inspection_manifest_sha256"],
        expected_pins=review_material["pins"], now=revocation_now)
    append_verified_review(review_inputs["pin_origin_review_registry_path"], revoked_report)
    current_registry_sha256 = hashlib.sha256(
        review_inputs["pin_origin_review_registry_path"].read_bytes()).hexdigest()
    historical_bundle = verify_registered_bundle(
        registry_path=review_inputs["pin_origin_review_registry_path"],
        expected_registry_sha256=current_registry_sha256,
        bundle_dir=rotation_bundle_dir, expected_bundle_sha256=rotation_bundle["bundle_sha256"],
        bundle_reference=rotation_bundle_reference)
    assert historical_bundle["historical_entry"] is True
    with pytest.raises(ValueError, match="external_audit_pin_review_is_not_current_registry_head"):
        verify_external_audit_evidence_package(**{
            **package_inputs, **rotated_inputs,
            "pin_origin_review_registry_sha256": current_registry_sha256,
            "now": revocation_now,
        })
    revoked_package = verify_external_audit_evidence_package(**{
        **package_inputs, **rotated_inputs,
        "pin_origin_review_path": revoked_path,
          "pin_origin_review_signature_path": revoked_signature_path,
          "pin_origin_review_registry_sha256": current_registry_sha256,
          "now": revocation_now,
    })
    assert revoked_package["pin_origin_reviewer_receipt"]["status"] == "revoked"
    assert revoked_package["pin_origin_reviewer_receipt"]["reviewer_receipt_verified"] is True
    assert revoked_package["pin_origin_reviewer_receipt"]["pin_origin_independently_verified"] is False

    provider_intake["retention"]["minimum_days"] = 31
    _put(provider_intake_path, provider_intake)
    short_window_inventory = build_inventory(tmp_path, package_index_path)
    _put(inventory_path, short_window_inventory)
    with pytest.raises(ValueError, match="provider_intake_minimum_retention_not_met"):
        verify_external_audit_evidence_package(**{
            **package_inputs,
            "expected_inventory_sha256": short_window_inventory["inventory_sha256"],
        })
    provider_intake["retention"]["minimum_days"] = 1
    _put(provider_intake_path, provider_intake)
    inventory = build_inventory(tmp_path, package_index_path)
    _put(inventory_path, inventory)
    package_inputs["expected_inventory_sha256"] = inventory["inventory_sha256"]

    with pytest.raises(ValueError, match="provider_receipt_public_key_pin_mismatch"):
        verify_external_audit_evidence_package(**{
            **package_inputs,
            "provider_public_key_sha256": "0" * 64,
        })
    with pytest.raises(ValueError, match="trust-manifest SHA-256 does not match"):
        verify_external_audit_evidence_package(**{
            **package_inputs,
            "custody_trust_manifest_sha256": "0" * 64,
        })

    provider_evidence_original_for_package = provider_evidence.read_bytes()
    provider_evidence.write_bytes(b'{"receipt":"changed-after-index"}')
    with pytest.raises(ValueError, match="external_audit_evidence_digest_mismatch:provider_receipt"):
        verify_external_audit_evidence_package(**package_inputs)
    provider_evidence.write_bytes(provider_evidence_original_for_package)

    provider_intake["provider"]["provider_id"] = "different-store"
    _put(provider_intake_path, provider_intake)
    substituted_inventory = build_inventory(tmp_path, package_index_path)
    _put(inventory_path, substituted_inventory)
    with pytest.raises(ValueError, match="provider_intake_provider_id_mismatch"):
        verify_external_audit_evidence_package(**{
            **package_inputs,
            "expected_inventory_sha256": substituted_inventory["inventory_sha256"],
        })

    mismatched_custody = _custody_receipt_files(tmp_path / "wrong-custody", custodian_key,
        owner="different-custodian")
    with pytest.raises(ValueError, match="custody_receipt_owner_does_not_match_retention_custodian"):
        verify_controller_intent_retention(**{
            **retention_inputs,
            "custody_receipt_path": mismatched_custody[0],
            "custody_signature_path": mismatched_custody[1],
            "custody_signer_public_key_path": mismatched_custody[2],
            "custody_trust_manifest_path": mismatched_custody[3],
            "custody_trust_manifest_sha256": mismatched_custody[4],
        })

    retrieved_original = retrieved_checkpoint.read_bytes()
    retrieved_checkpoint.write_bytes(retrieved_original + b"substituted")
    with pytest.raises(ValueError, match="retrieved_checkpoint_bytes_mismatch"):
        verify_controller_intent_retention(**retention_inputs)
    retrieved_checkpoint.write_bytes(retrieved_original)

    provider_evidence_original = provider_evidence.read_bytes()
    provider_evidence.write_bytes(b'{"receipt":"substituted"}')
    with pytest.raises(ValueError, match="retention_attestation_source_binding_mismatch"):
        verify_controller_intent_retention(**retention_inputs)
    provider_evidence.write_bytes(provider_evidence_original)

    with pytest.raises(ValueError, match="external_audit_retention_window_expired"):
        verify_controller_intent_retention(**{**retention_inputs,
            "now": now_for_retention + timedelta(days=31)})

    with pytest.raises(ValueError, match="retention_attestor_public_key_pin_mismatch"):
        verify_controller_intent_retention(**{**retention_inputs,
            "attestor_public_key_sha256": "0" * 64})

    current = verify_intent_ledger(ledger)
    appended = {
        "sequence": 2,
        "intent_id": "synthetic-later-intent",
        "decision_sha256": "a" * 64,
        "consumed_at": datetime.now(timezone.utc).isoformat(),
        "previous_entry_sha256": current["last_entry_sha256"],
    }
    appended["entry_sha256"] = canonical_digest(appended)
    with ledger.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(appended, sort_keys=True, separators=(",", ":")) + "\n")
    with pytest.raises(ValueError, match="checkpoint_does_not_cover_current_controller_ledger"):
        verify_controller_intent_retention(
            ledger_path=ledger, checkpoint_path=checkpoint_path,
            retrieved_checkpoint_path=retrieved_checkpoint,
            checkpoint_public_key_path=checkpoint_public,
            checkpoint_public_key_sha256=checkpoint_pin,
            attestation_path=retention_path,
            provider_receipt_evidence_path=provider_evidence,
            provider_observation_path=provider_observation_path,
            provider_public_key_path=provider_public, provider_public_key_sha256=provider_pin,
            attestor_public_key_path=custodian_public,
            attestor_public_key_sha256=hashlib.sha256(custodian_public.read_bytes()).hexdigest(),
            now=now_for_retention)
