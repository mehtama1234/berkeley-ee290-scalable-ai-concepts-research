import base64
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.verify_executor_key_rotation_approval import (
    DOMAIN, canonical_digest, trial_binding_digest, verify_rotation_approval,
)
from scripts.preflight_trial_inputs import verify_trial_input_manifest
from app.backend.tests.test_trial_input_preflight import (
    SYNTHETIC_EXECUTOR_PRIVATE_KEY, SYNTHETIC_EXECUTOR_PUBLIC_PEM,
    SYNTHETIC_EXECUTOR_PUBLIC_SHA256, write_manifest,
)


def _pem_public(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def _make_fixture(tmp_path):
    source = tmp_path / "evidence"
    source.mkdir(parents=True)
    executor_old = Ed25519PrivateKey.generate()
    executor_new = Ed25519PrivateKey.generate()
    approver_keys = [Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()]
    owners = ["Key Owner", "Security Approver"]
    roles = ["executor_key_owner", "independent_security_approver"]
    key_records = []
    approver_records = []
    for index, (key, owner, role) in enumerate(zip(approver_keys, owners, roles)):
        public = _pem_public(key)
        path = source / f"approver-{index}.pem"
        path.write_bytes(public)
        der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        key_id = hashlib.sha256(der).hexdigest()
        key_records.append({"key_id": key_id, "owner": owner,
                            "allowed_artifacts": ["executor_key_rotation_approval"],
                            "authorized_roles": [role],
                            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
                            "revoked": False})
        approver_records.append({"approver_id": owner, "role": role,
                                 "signer_public_key_reference": path.name,
                                 "signer_public_key_sha256": hashlib.sha256(public).hexdigest()})
    old_pem, new_pem = _pem_public(executor_old), _pem_public(executor_new)
    (source / "old-executor.pem").write_bytes(old_pem)
    (source / "new-executor.pem").write_bytes(new_pem)

    old_der = executor_old.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    new_der = executor_new.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    old_id, new_id = hashlib.sha256(old_der).hexdigest(), hashlib.sha256(new_der).hexdigest()
    key_records.append({"key_id": old_id, "owner": "retired executor", "allowed_artifacts": ["operator_key_custody_attestation"],
                        "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": True})
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "rotation-review-v1",
             "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2098-01-01T00:00:00Z", "keys": key_records}
    trust_bytes = json.dumps(trust, sort_keys=True).encode()
    (source / "trust.json").write_bytes(trust_bytes)
    trust_digest = hashlib.sha256(trust_bytes).hexdigest()
    approval = {
        "schema": "aetherstack.executor-key-rotation-approval/1", "rotation_id": "rotate-01",
        "trial_binding_sha256": "0" * 64, "trust_manifest_sha256": trust_digest,
        "trust_manifest_reference": "trust.json",
        "previous_key": {"key_id": old_id, "public_key_reference": "old-executor.pem",
                         "public_key_pem_sha256": hashlib.sha256(old_pem).hexdigest()},
        "successor_key": {"key_id": new_id, "public_key_reference": "new-executor.pem",
                          "public_key_pem_sha256": hashlib.sha256(new_pem).hexdigest()},
        "effective_at": "2026-12-01T00:00:00Z", "old_key_disposition": "revoked",
        "approvals": [], "rotation_payload_sha256": "0" * 64,
        "production_access_granted": False, "authorization_changed": False,
    }
    manifest = {"schema": "aetherstack.trial-input-manifest/1", "trial_id": "trial-x",
                "protocol_sha256": "1" * 64, "workbench_preregistration_sha256": "2" * 64,
                "artifacts": [{"role": "model_toolchain_manifest", "reference": "toolchain.json", "sha256": "3" * 64},
                              {"role": "executor_key_rotation_approval", "reference": "approval.json", "sha256": "4" * 64}]}
    approval["trial_binding_sha256"] = trial_binding_digest(manifest)
    payload = {k: v for k, v in approval.items() if k not in {
        "approvals", "rotation_payload_sha256", "production_access_granted", "authorization_changed",
    }}
    payload_digest = canonical_digest(payload)
    approval["rotation_payload_sha256"] = payload_digest
    for key, record in zip(approver_keys, approver_records):
        record["signature_base64"] = base64.b64encode(key.sign(DOMAIN + payload_digest.encode())).decode()
        approval["approvals"].append(record)
    approval_path = source / "approval.json"
    approval_path.write_text(json.dumps(approval), encoding="utf-8")
    manifest["artifacts"][1]["sha256"] = hashlib.sha256(approval_path.read_bytes()).hexdigest()
    return source, approval_path, manifest, old_pem, new_pem, trust_digest, approver_keys, executor_old, executor_new


def test_rotation_requires_two_trusted_distinct_approvers_and_revocation(tmp_path):
    source, approval, manifest, old_pem, new_pem, trust_digest, *_ = _make_fixture(tmp_path)
    result = verify_rotation_approval(
        approval, source, manifest,
        expected_previous_key_sha256=hashlib.sha256(old_pem).hexdigest(),
        expected_successor_key_sha256=hashlib.sha256(new_pem).hexdigest(),
        expected_trust_manifest_sha256=trust_digest,
        expected_approval_sha256=hashlib.sha256(approval.read_bytes()).hexdigest(),
    )
    assert result["status"] == "verified"
    assert result["approval_count"] == 2
    assert result["physical_key_custody_independently_observed"] is False
    assert result["production_access_granted"] is False


def test_rotation_rejects_wrong_trial_binding_and_unrevoked_old_key(tmp_path):
    source, approval, manifest, old_pem, new_pem, trust_digest, *_ = _make_fixture(tmp_path)
    value = json.loads(approval.read_text())
    value["trial_binding_sha256"] = "f" * 64
    approval.write_text(json.dumps(value))
    manifest["artifacts"][1]["sha256"] = hashlib.sha256(approval.read_bytes()).hexdigest()
    kwargs = dict(expected_previous_key_sha256=hashlib.sha256(old_pem).hexdigest(),
                  expected_successor_key_sha256=hashlib.sha256(new_pem).hexdigest(),
                  expected_trust_manifest_sha256=trust_digest,
                  expected_approval_sha256=hashlib.sha256(approval.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="trial_binding"):
        verify_rotation_approval(approval, source, manifest, **kwargs)

    source, approval, manifest, old_pem, new_pem, trust_digest, *_ = _make_fixture(tmp_path / "second")
    value = json.loads(approval.read_text())
    trust_path = source / "trust.json"
    trust = json.loads(trust_path.read_text())
    next(item for item in trust["keys"] if item["key_id"] == value["previous_key"]["key_id"])["revoked"] = False
    trust_bytes = json.dumps(trust, sort_keys=True).encode()
    trust_path.write_bytes(trust_bytes)
    value["trust_manifest_sha256"] = hashlib.sha256(trust_bytes).hexdigest()
    # Signatures cannot be carried across a changed trust-manifest pin.
    approval.write_text(json.dumps(value))
    manifest["artifacts"][1]["sha256"] = hashlib.sha256(approval.read_bytes()).hexdigest()
    kwargs = dict(expected_previous_key_sha256=hashlib.sha256(old_pem).hexdigest(),
                  expected_successor_key_sha256=hashlib.sha256(new_pem).hexdigest(),
                  expected_trust_manifest_sha256=hashlib.sha256(trust_bytes).hexdigest(),
                  expected_approval_sha256=hashlib.sha256(approval.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="not_revoked"):
        verify_rotation_approval(approval, source, manifest, **kwargs)


def test_rotation_proposal_assembles_then_passes_trial_preflight_rotation_check(tmp_path):
    old_executor = Ed25519PrivateKey.generate()
    approver_keys = [Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()]
    approver_ids = ["Synthetic Key Owner", "Synthetic Security Approver"]
    approver_roles = ["executor_key_owner", "independent_security_approver"]
    old_pem = _pem_public(old_executor)
    old_der = old_executor.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    old_id = hashlib.sha256(old_der).hexdigest()
    trust_keys = []
    signer_items = []
    for index, (key, owner, role) in enumerate(zip(approver_keys, approver_ids, approver_roles)):
        public = _pem_public(key)
        der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        key_id = hashlib.sha256(der).hexdigest()
        trust_keys.append({"key_id": key_id, "owner": owner,
                           "allowed_artifacts": ["executor_key_rotation_approval"],
                           "authorized_roles": [role], "valid_from": "2020-01-01T00:00:00Z",
                           "valid_until": "2099-01-01T00:00:00Z", "revoked": False})
        signer_items.append({"approver_id": owner, "role": role,
                             "signer_public_key_reference": f"pins/rotation-approver-{index}.pem",
                             "signer_public_key_sha256": hashlib.sha256(public).hexdigest()})
    trust_keys.append({"key_id": old_id, "owner": "retired executor",
                       "allowed_artifacts": ["operator_key_custody_attestation"],
                       "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z",
                       "revoked": True})
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "rotation-policy-test",
             "issued_at": "2020-01-01T00:00:00Z", "expires_at": "2098-01-01T00:00:00Z", "keys": trust_keys}
    trust_bytes = json.dumps(trust, sort_keys=True).encode()
    trust_digest = hashlib.sha256(trust_bytes).hexdigest()
    source, manifest_path, manifest = write_manifest(
        tmp_path,
        additional_toolchain_components=[{"role": "executor_previous_signing_key", "version": "previous-v1",
                                         "artifact_sha256": hashlib.sha256(old_pem).hexdigest()}],
        custody_trust_sha256=trust_digest,
    )
    (source / "pins/rotation-trust.json").write_bytes(trust_bytes)
    (source / "pins/previous-executor.pem").write_bytes(old_pem)
    (source / "pins/successor-executor.pem").write_bytes(SYNTHETIC_EXECUTOR_PUBLIC_PEM)
    for index, key in enumerate(approver_keys):
        (source / f"pins/rotation-approver-{index}.pem").write_bytes(_pem_public(key))
    draft = {
        "schema": "aetherstack.executor-key-rotation-draft/1", "rotation_id": "full-preflight-rotation",
        "trust_manifest_sha256": trust_digest, "trust_manifest_reference": "pins/rotation-trust.json",
        "previous_key": {"key_id": old_id, "public_key_reference": "pins/previous-executor.pem",
                         "public_key_pem_sha256": hashlib.sha256(old_pem).hexdigest()},
        "successor_key": {"key_id": hashlib.sha256(SYNTHETIC_EXECUTOR_PRIVATE_KEY.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest(),
                          "public_key_reference": "pins/successor-executor.pem",
                          "public_key_pem_sha256": SYNTHETIC_EXECUTOR_PUBLIC_SHA256},
        "effective_at": "2026-12-01T00:00:00Z", "old_key_disposition": "revoked",
        "approvers": signer_items,
    }
    provisional_manifest = tmp_path / "trial-input-provisional.json"
    provisional_manifest.write_bytes(manifest_path.read_bytes())
    draft_path = tmp_path / "rotation-draft.json"
    draft_path.write_text(json.dumps(draft))
    prepared_path = tmp_path / "prepared.json"
    builder = Path(__file__).resolve().parents[3] / "scripts/build_executor_key_rotation_approval.py"
    prepared_result = subprocess.run(
        [sys.executable, str(builder), "prepare", str(draft_path), str(provisional_manifest),
         "--output", str(prepared_path)], capture_output=True, text=True, check=False,
    )
    assert prepared_result.returncode == 0, prepared_result.stderr
    prepared = json.loads(prepared_path.read_text())
    message = base64.b64decode(prepared["signing_message_base64"])
    signatures = {"signatures": [{"approver_id": owner, "signature_base64": base64.b64encode(key.sign(message)).decode()}
                                  for key, owner in zip(approver_keys, approver_ids)]}
    signatures_path = tmp_path / "signatures.json"
    signatures_path.write_text(json.dumps(signatures))
    final_manifest_path = tmp_path / "trial-input-final.json"
    assembled = subprocess.run(
        [sys.executable, str(builder), "assemble", str(prepared_path), str(signatures_path),
         str(provisional_manifest), "--source-root", str(source),
         "--approval-output", str(source / "pins/rotation-approval.json"),
         "--manifest-output", str(final_manifest_path)], capture_output=True, text=True, check=False,
    )
    assert assembled.returncode == 0, assembled.stderr

    report = verify_trial_input_manifest(manifest_path=final_manifest_path, source_root=source)
    assert report["executor_key_rotation_status"] == "verified"
    assert report["issues"] == []
    assert report["source_pins_verified"] is True
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["eligible_for_held_out_execution"] is False

    from scripts.review_signer_rotation_lifecycle import lifecycle_report, _verify_executor_rotation_trial
    prior_policy = json.loads(trust_bytes)
    prior_policy["manifest_id"] = "rotation-policy-prior"
    next(item for item in prior_policy["keys"] if item["key_id"] == old_id)["revoked"] = False
    prior_policy_path = source / "pins/rotation-trust-prior.json"
    prior_policy_bytes = __import__("scripts.publish_trial_readiness_trust_manifest", fromlist=["validate_and_canonicalize"]).validate_and_canonicalize(
        json.dumps(prior_policy).encode()
    )
    prior_policy_path.write_bytes(prior_policy_bytes)
    generations = [
        (prior_policy_path, hashlib.sha256(prior_policy_bytes).hexdigest()),
        (source / "pins/rotation-trust.json", trust_digest),
    ]
    linked_rotation = _verify_executor_rotation_trial(final_manifest_path, source, generations)
    lifecycle = lifecycle_report(generations, executor_rotation_reports=[linked_rotation])
    assert lifecycle["executor_key_rotation_approvals"][0]["previous_key_id"] == old_id
    assert lifecycle["executor_key_rotation_approvals"][0]["successor_key_id"] == hashlib.sha256(
        SYNTHETIC_EXECUTOR_PRIVATE_KEY.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    ).hexdigest()
    assert lifecycle["rotation_approval_authenticated"] is False
    assert lifecycle["production_access_granted"] is False

    tampered = json.loads((source / "pins/rotation-approval.json").read_text())
    signature = tampered["approvals"][0]["signature_base64"]
    tampered["approvals"][0]["signature_base64"] = ("A" if signature[0] != "A" else "B") + signature[1:]
    tampered_bytes = json.dumps(tampered, sort_keys=True, indent=2).encode() + b"\n"
    (source / "pins/rotation-approval.json").write_bytes(tampered_bytes)
    final_manifest = json.loads(final_manifest_path.read_text())
    proof_role = next(item for item in final_manifest["artifacts"]
                      if item["role"] == "executor_key_rotation_approval")
    proof_role["sha256"] = hashlib.sha256(tampered_bytes).hexdigest()
    final_manifest_path.write_text(json.dumps(final_manifest))
    blocked = verify_trial_input_manifest(manifest_path=final_manifest_path, source_root=source)
    assert blocked["executor_key_rotation_status"] == "blocked_approval_invalid"
    assert any(issue["code"] == "rotation_approval_signature_invalid" for issue in blocked["issues"])
    assert blocked["eligible_for_held_out_execution"] is False
