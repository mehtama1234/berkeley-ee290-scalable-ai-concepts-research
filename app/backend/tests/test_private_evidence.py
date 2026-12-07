import hashlib
import base64
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest
from jsonschema import Draft202012Validator
from fastapi.testclient import TestClient

from app.backend import main
from app.backend.auth import AuthConfig, Identity
from app.backend.decision_feedback_export import verify_export as verify_decision_feedback_export
from app.backend.decision_records import DecisionRecordStore
from app.backend.private_evidence import (
    MAX_PRIVATE_EVIDENCE_BYTES, MAX_PRIVATE_RECEIPT_BYTES, PrivateEvidenceError,
    PrivateEvidenceStore, _read_bounded, _write_once,
)


ROOT = Path(__file__).resolve().parents[3]
RECORD = ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json"


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as live:
        yield live


@pytest.fixture
def tenant_client(monkeypatch):
    class MockVerifier:
        def verify(self, token):
            tenant = {"alpha-token": "tenant-alpha", "beta-token": "tenant-beta",
                "viewer-token": "tenant-viewer"}.get(token)
            if tenant is None:
                from app.backend.auth import InvalidBearerToken
                raise InvalidBearerToken("bad test token")
            roles = {"aetherstack:read", "aetherstack:write", "aetherstack:trial:outcome-reviewer"}
            if tenant in {"tenant-alpha", "tenant-beta"}:
                roles.add("aetherstack:trial:provider-review-package-reviewer")
            if tenant == "tenant-alpha":
                roles.add("aetherstack:trial:provider-review-package-policy-owner")
                roles.add("aetherstack:trial:decision-owner")
            return Identity(
                subject=f"user-{tenant}",
                tenant_id=tenant,
                roles=frozenset(roles),
            )

    with TestClient(main.app) as live:
        monkeypatch.setattr(live.app.state, "auth_config", AuthConfig(mode="oidc_api"))
        monkeypatch.setattr(live.app.state, "token_verifier", MockVerifier())
        yield live


def test_private_evidence_store_is_idempotent_tenant_isolated_and_owner_only(tmp_path):
    raw = RECORD.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    first = store.import_record("team-alpha", raw, digest)
    second = store.import_record("team-alpha", raw, digest)

    assert second["created_at"] == first["created_at"]
    assert store.get_record("team-alpha", digest) == raw
    assert store.get_record("team-beta", digest) is None
    assert store.list_records("team-beta") == []
    assert store.list_records("team-alpha")[0]["record_sha256"] == digest

    files = list((tmp_path / "vault").rglob("*"))
    assert all(not path.is_symlink() for path in files)
    assert (tmp_path / "vault").stat().st_mode & 0o777 == 0o700
    for path in files:
        if path.is_dir():
            assert path.stat().st_mode & 0o777 == 0o700
        else:
            assert path.stat().st_mode & 0o777 == 0o600
    assert store.delete_record("team-alpha", digest)
    assert store.get_record("team-alpha", digest) is None
    assert store.list_records("team-alpha") == []
    tombstones = list((tmp_path / "vault").rglob("*.deleted.json"))
    assert len(tombstones) == 1
    assert tombstones[0].stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="permanently tombstoned"):
        store.import_record("team-alpha", raw, digest)


def test_private_evidence_store_rejects_bad_digest_and_tampering(tmp_path):
    raw = RECORD.read_bytes()
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    with pytest.raises(ValueError, match="do not match"):
        store.import_record("team-alpha", raw, "0" * 64)

    digest = hashlib.sha256(raw).hexdigest()
    store.import_record("team-alpha", raw, digest)
    path = next((tmp_path / "vault").rglob(f"sha256-{digest}.json"))
    path.chmod(0o600)
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        store.get_record("team-alpha", digest)


def _bundle_upload(*artifacts):
    entries = [{"name": name, "content_base64": base64.b64encode(content).decode(),
                "sha256": hashlib.sha256(content).hexdigest()} for name, content in artifacts]
    return json.dumps({"schema": "aetherstack.private-evidence-bundle-upload/1",
                       "artifacts": entries}, sort_keys=True, separators=(",", ":")).encode()


def _synthetic_provider_review_package(root):
    from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import (
        CLAIMS, create_manifest,
    )
    from scripts.source_evidence_contract import build_receipt

    root.mkdir()
    files, receipts = {}, {}
    review = {"receipt_sha256": "a" * 64}
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    for claim, (ref_key, digest_key, receipt_key, _capture_key) in CLAIMS.items():
        reference = f"synthetic://{claim}"
        content = f"synthetic {claim} source bytes".encode()
        evidence_path = root / f"{claim}.json"
        evidence_path.write_bytes(content)
        files[claim] = evidence_path
        review[ref_key] = reference
        review[digest_key] = hashlib.sha256(content).hexdigest()
        receipt = build_receipt(metadata={
            "evidence_id": claim, "source_reference": reference, "source_class": "synthetic",
            "retrieved_at": now, "retrieved_by": "synthetic adapter fixture",
            "retrieval_method": "synthetic_fixture", "inspection_scope": "complete_source_read",
            "data_rights": {"status": "not_applicable_synthetic", "authorized_uses": ["synthetic_validation"],
                "basis_reference": None, "decision_owner": None, "decided_at": None, "authority_sha256": None},
        }, content=content)
        review[receipt_key] = receipt["receipt_sha256"]
        receipt_path = root / f"{claim}-receipt.json"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        receipts[claim] = receipt_path
    review_path = root / "provider-review.json"
    review_path.write_text(json.dumps(review), encoding="utf-8")
    manifest = create_manifest(review_path, root, files, receipts)
    (root / "provider-review-evidence-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return review


def test_provider_review_package_reconciliation_enforces_optional_pin_policy(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import (
        CLAIMS, create_manifest,
    )
    from scripts.provider_review_evidence_manifest_pin import create_pin, sign_pin
    from scripts.reconcile_provider_review_package import reconcile_package

    package = tmp_path / "reconcile-package"
    review = _synthetic_provider_review_package(package)
    review_path = package / "provider-review.json"
    manifest_path = package / "provider-review-evidence-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    legacy = reconcile_package(package_root=package, review_path=review_path,
        expected_tenant_id="tenant-reconcile")
    assert legacy["status"] == "verified_legacy_unpinned"
    assert legacy["manifest_pin"]["status"] == "not_provided"
    assert legacy["production_authorized"] is False
    with pytest.raises(ValueError, match="provider_review_manifest_pin_required"):
        reconcile_package(package_root=package, review_path=review_path,
            expected_tenant_id="tenant-reconcile", require_manifest_pin=True)

    now = datetime.now(timezone.utc)
    start = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    end = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    private = Ed25519PrivateKey.generate()
    private_path = tmp_path / "reconcile-pin-private.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "reconcile-pin-public.pem"
    public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "fixture-reconcile-pin", "issued_at": start, "expires_at": end,
        "keys": [{"key_id": key_id, "owner": "Synthetic reconcile custodian",
            "allowed_artifacts": ["provider_review_evidence_manifest_pin"],
            "valid_from": start, "valid_until": end, "revoked": False}]}
    trust_path = tmp_path / "reconcile-pin-trust.json"
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    pin = create_pin(review_receipt_sha256=review["receipt_sha256"],
        evidence_manifest_sha256=manifest["manifest_sha256"], tenant_id="tenant-reconcile",
        pinned_by="Synthetic reconcile custodian", trust_manifest_sha256=trust_sha,
        pin_id="fixture-reconcile-pin", now=now)
    pin_path = tmp_path / "reconcile-pin.json"
    pin_path.write_text(json.dumps(pin), encoding="utf-8")
    signature_path = tmp_path / "reconcile-pin-signature.json"
    signature_path.write_text(json.dumps(sign_pin(pin_path=pin_path,
        private_key_path=private_path)), encoding="utf-8")
    kwargs = {"require_manifest_pin": True, "pin_path": pin_path,
        "pin_signature_path": signature_path, "pin_public_key_path": public_path,
        "pin_trust_manifest_path": trust_path, "pin_trust_manifest_sha256": trust_sha}
    verified = reconcile_package(package_root=package, review_path=review_path,
        expected_tenant_id="tenant-reconcile", **kwargs)
    assert verified["status"] == "verified_with_signed_manifest_pin"
    assert verified["manifest_pin"]["status"] == "verified_signed_provider_review_manifest_pin"
    assert verified["production_authorized"] is False

    entries = {entry["claim"]: entry for entry in manifest["entries"]}
    evidence_files = {claim: package / entries[claim]["relative_path"] for claim in CLAIMS}
    receipt_files = {claim: package / entries[claim]["source_receipt_relative_path"] for claim in CLAIMS}
    replacement = package / "provider-identity-copy.json"
    replacement.write_bytes(evidence_files["provider_identity"].read_bytes())
    evidence_files["provider_identity"] = replacement
    rebuilt = create_manifest(review_path, package, evidence_files, receipt_files)
    assert rebuilt["manifest_sha256"] != manifest["manifest_sha256"]
    manifest_path.write_text(json.dumps(rebuilt), encoding="utf-8")
    with pytest.raises(ValueError, match="provider_review_manifest_pin_binding_mismatch"):
        reconcile_package(package_root=package, review_path=review_path,
            expected_tenant_id="tenant-reconcile", **kwargs)


def test_private_evidence_bundle_is_bounded_content_addressed_and_tenant_scoped(tmp_path):
    raw = _bundle_upload(("review.json", b"signed review bytes"),
                         ("capture.sig", b"signature bytes"))
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    receipt = store.import_bundle("tenant-a", raw, hashlib.sha256(raw).hexdigest())
    downloaded = store.get_bundle("tenant-a", receipt["bundle_sha256"])

    assert receipt["status"] == "stored_unverified_bundle"
    assert receipt["evidence_use_authorized"] is False
    assert [artifact["name"] for artifact in receipt["artifacts"]] == ["capture.sig", "review.json"]
    assert downloaded["production_access_granted"] is False
    assert store.get_bundle("tenant-b", receipt["bundle_sha256"]) is None
    assert store.import_bundle("tenant-a", raw, hashlib.sha256(raw).hexdigest())["bundle_sha256"] == receipt["bundle_sha256"]


def test_private_evidence_bundle_rejects_bad_names_digests_and_duplicate_names(tmp_path):
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    traversal = _bundle_upload(("../secret", b"x"))
    with pytest.raises(PrivateEvidenceError, match="name is invalid"):
        store.import_bundle("tenant-a", traversal, hashlib.sha256(traversal).hexdigest())
    duplicate = _bundle_upload(("item", b"first"), ("item", b"second"))
    with pytest.raises(PrivateEvidenceError, match="duplicated"):
        store.import_bundle("tenant-a", duplicate, hashlib.sha256(duplicate).hexdigest())
    valid = _bundle_upload(("item", b"content"))
    with pytest.raises(PrivateEvidenceError, match="supplied SHA-256"):
        store.import_bundle("tenant-a", valid, "0" * 64)


def test_private_evidence_bundle_export_detects_index_and_object_tampering(tmp_path):
    raw = _bundle_upload(("artifact.bin", b"captured bytes"))
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    result = store.import_bundle("tenant-a", raw, hashlib.sha256(raw).hexdigest())
    digest = result["bundle_sha256"]
    tenant_root = next((tmp_path / "vault").glob("*"))
    index_path = tenant_root / f"sha256-{digest}.bundle.json"
    original_index = index_path.read_bytes()
    index = json.loads(original_index)
    index["artifacts"][0]["name"] = "rewritten.bin"
    index_path.write_text(json.dumps(index))
    assert store.get_bundle("tenant-a", digest) is None
    index_path.write_bytes(original_index)

    object_path = tenant_root / f"sha256-{result['artifacts'][0]['sha256']}.blob"
    object_path.write_bytes(b"tampered bytes")
    assert store.get_bundle("tenant-a", digest) is None


def test_downloaded_private_bundle_restores_only_after_digest_verification(tmp_path):
    from scripts.restore_private_evidence_bundle import restore_bundle

    raw = _bundle_upload(("review.json", b"review bytes"), ("receipt.json", b"receipt bytes"))
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    stored = store.import_bundle("tenant-a", raw, hashlib.sha256(raw).hexdigest())
    downloaded = store.get_bundle("tenant-a", stored["bundle_sha256"])
    output = tmp_path / "restored"
    result = restore_bundle(downloaded, output)
    assert result["status"] == "bundle_bytes_verified_and_restored"
    assert (output / "review.json").read_bytes() == b"review bytes"
    assert output.stat().st_mode & 0o777 == 0o700

    altered = dict(downloaded)
    altered["artifacts"] = [dict(item) for item in downloaded["artifacts"]]
    altered["artifacts"][0]["content_base64"] = base64.b64encode(b"changed").decode()
    untouched = tmp_path / "untouched"
    with pytest.raises(ValueError, match="artifact digest mismatch"):
        restore_bundle(altered, untouched)
    assert not untouched.exists()
    with pytest.raises(ValueError, match="must be empty"):
        restore_bundle(downloaded, output)


def test_private_evidence_bundle_api_is_tenant_scoped_and_audited(tenant_client, tmp_path, monkeypatch):
    raw = _bundle_upload(("manifest.json", b"manifest bytes"), ("evidence.json", b"evidence bytes"))
    digest = hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
    alpha = {"Authorization": "Bearer alpha-token", "X-Tenant-ID": "tenant-beta"}
    beta = {"Authorization": "Bearer beta-token"}
    uploaded = tenant_client.post("/api/v1/private-evidence/bundles", content=raw,
        headers={**alpha, "Content-Type": "application/json", "X-AetherStack-Content-SHA256": digest})
    assert uploaded.status_code == 201, uploaded.text
    bundle_digest = uploaded.json()["bundle_sha256"]
    assert tenant_client.get(f"/api/v1/private-evidence/bundles/{bundle_digest}", headers=alpha).status_code == 200
    assert tenant_client.get(f"/api/v1/private-evidence/bundles/{bundle_digest}", headers=beta).status_code == 404
    audit = DecisionRecordStore(tmp_path / "audit.sqlite3", ROOT)
    assert audit.verify_audit_chain()["valid"]
    with sqlite3.connect(tmp_path / "audit.sqlite3") as db:
        events = db.execute("SELECT action, tenant_id FROM decision_record_audit ORDER BY audit_id").fetchall()
    assert events == [("private_evidence.bundle_import", "tenant-alpha"),
                      ("private_evidence.bundle_export", "tenant-alpha")]


def test_provider_review_package_pin_policy_is_oidc_owner_scoped_and_audited(
    tenant_client, tmp_path, monkeypatch,
):
    from scripts.reconcile_provider_review_package import reconcile_package
    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
    alpha = {"Authorization": "Bearer alpha-token"}
    beta = {"Authorization": "Bearer beta-token"}
    viewer = {"Authorization": "Bearer viewer-token"}
    url = "/api/v1/provider-review/package-pin-policy"
    before = tenant_client.get(url, headers=alpha)
    assert before.status_code == 200
    assert before.json()["status"] == "not_configured"
    assert before.json()["require_manifest_pin"] is False
    assert before.json()["production_access_granted"] is False
    assert tenant_client.post(url, headers=beta, json={
        "require_manifest_pin": True, "justification": "Tenant beta lacks the policy-owner role",
    }).status_code == 403
    blank_reason = tenant_client.post(url, headers=alpha, json={
        "require_manifest_pin": True, "justification": "   ",
    })
    assert blank_reason.status_code == 422

    enabled = tenant_client.post(url, headers=alpha, json={
        "require_manifest_pin": True, "justification": "Require signed provider-review manifest pins",
    })
    assert enabled.status_code == 201, enabled.text
    first = enabled.json()
    assert first["status"] == "configured"
    assert first["sequence"] == 1
    assert first["require_manifest_pin"] is True
    assert first["audit_chain_integrity"] == "verified"
    assert first["authorization_changed"] is False
    assert first["production_access_granted"] is False
    assert first["held_out_execution_authorized"] is False
    assert first["data_rights_verified"] is False
    forged = dict(first)
    forged["require_manifest_pin"] = False
    with pytest.raises(ValueError, match="provider_review_manifest_pin_policy_digest_invalid"):
        reconcile_package(package_root=tmp_path / "missing-package", review_path=tmp_path / "missing-review.json",
            package_policy=forged, expected_tenant_id="tenant-alpha")
    package = tmp_path / "policy-reconcile-package"
    review = _synthetic_provider_review_package(package)
    with pytest.raises(ValueError, match="provider_review_manifest_pin_required"):
        reconcile_package(package_root=package, review_path=package / "provider-review.json",
            package_policy=first, expected_tenant_id="tenant-alpha")

    stale = tenant_client.post(url, headers=alpha, json={
        "require_manifest_pin": False, "supersedes_policy_sha256": "0" * 64,
        "justification": "Stale predecessor must be rejected",
    })
    assert stale.status_code == 422
    disabled = tenant_client.post(url, headers=alpha, json={
        "require_manifest_pin": False, "supersedes_policy_sha256": first["policy_sha256"],
        "justification": "A later policy owner reviewed the package requirement",
    })
    assert disabled.status_code == 201, disabled.text
    assert disabled.json()["sequence"] == 2
    assert disabled.json()["require_manifest_pin"] is False
    legacy = reconcile_package(package_root=package, review_path=package / "provider-review.json",
        package_policy=disabled.json(), expected_tenant_id="tenant-alpha")
    assert legacy["status"] == "verified_legacy_unpinned"
    assert legacy["package_policy"]["policy_sha256"] == disabled.json()["policy_sha256"]
    assert tenant_client.get(url, headers=beta).json()["status"] == "not_configured"
    audit = DecisionRecordStore(tmp_path / "audit.sqlite3", ROOT)
    assert audit.verify_audit_chain()["valid"] is True


def test_server_bundle_reconciliation_uses_tenant_policy_and_audits_reject_then_retry(
    tenant_client, tmp_path, monkeypatch,
):
    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    alpha = {"Authorization": "Bearer alpha-token"}
    beta = {"Authorization": "Bearer beta-token"}
    viewer = {"Authorization": "Bearer viewer-token"}
    policy_url = "/api/v1/provider-review/package-pin-policy"
    policy = tenant_client.post(policy_url, headers=alpha, json={
        "require_manifest_pin": True,
        "justification": "Package intake requires a custodian signed manifest pin",
    })
    assert policy.status_code == 201, policy.text
    preregistration = tenant_client.post("/api/v1/decision-preregistrations", headers=alpha, json={
        "schema_version": 2,
        "workload": "Synthetic provider review package acceptance workload",
        "acceptance_rule": "Compare all three arms on every planned block",
        "deadline_rule": "Each submitted task is evaluated against the fixed deadline",
        "reversal_condition": "Retain incumbent if quality or deadline gates fail",
        "minimum_reduction_pct": 5.0,
        "eligible_task_count": 4,
        "minimum_acceptance_rate_pct": 90.0,
        "minimum_deadline_rate_pct": 90.0,
        "acceptance_noninferiority_margin_pct": 2.0,
        "deadline_noninferiority_margin_pct": 2.0,
        "bootstrap_seed": 290,
        "planned_matched_block_count": 2,
        "predicted_policy": "defer",
        "prediction_rationale": "Synthetic mechanics do not support a real recommendation",
        "initial_operator_choice": "retain_incumbent",
    })
    assert preregistration.status_code == 201, preregistration.text
    preregistration_id = preregistration.json()["id"]
    reconcile_body = {"preregistration_id": preregistration_id}

    package = tmp_path / "server-reconcile-package"
    _synthetic_provider_review_package(package)
    upload = _bundle_upload(*[(path.name, path.read_bytes()) for path in sorted(package.iterdir())])
    import_result = tenant_client.post("/api/v1/private-evidence/bundles", content=upload,
        headers={**alpha, "Content-Type": "application/json",
            "X-AetherStack-Content-SHA256": hashlib.sha256(upload).hexdigest()})
    assert import_result.status_code == 201, import_result.text
    bundle_sha = import_result.json()["bundle_sha256"]
    reconcile_url = f"/api/v1/private-evidence/bundles/{bundle_sha}/reconcile"
    beta_preregistration = tenant_client.post("/api/v1/decision-preregistrations", headers=beta, json={
        "schema_version": 2, "workload": "Other tenant matched workload",
        "acceptance_rule": "Require all preregistered arms", "deadline_rule": "Use fixed deadlines",
        "reversal_condition": "Retain incumbent if gates fail", "eligible_task_count": 4,
        "minimum_reduction_pct": 5.0, "minimum_acceptance_rate_pct": 90.0,
        "minimum_deadline_rate_pct": 90.0, "acceptance_noninferiority_margin_pct": 2.0,
        "deadline_noninferiority_margin_pct": 2.0, "bootstrap_seed": 290,
        "planned_matched_block_count": 2, "predicted_policy": "defer",
        "prediction_rationale": "Synthetic only",
    })
    assert beta_preregistration.status_code == 201, beta_preregistration.text
    cross_tenant_prereg = tenant_client.post(reconcile_url, headers=alpha,
        json={"preregistration_id": beta_preregistration.json()["id"]})
    assert cross_tenant_prereg.status_code == 422
    assert cross_tenant_prereg.json()["detail"] == "preregistration is unavailable in this tenant"
    rejected = tenant_client.post(reconcile_url, headers=alpha, json=reconcile_body)
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["outcome"] == "rejected"
    assert rejected.json()["reason_code"] == "provider_review_manifest_pin_required"
    assert rejected.json()["evidence_use_authorized"] is False
    assert tenant_client.post(reconcile_url, headers=viewer, json=reconcile_body).status_code == 403
    assert tenant_client.post(reconcile_url, headers=beta, json=reconcile_body).status_code == 404

    relaxed_policy = tenant_client.post(policy_url, headers=alpha, json={
        "require_manifest_pin": False,
        "supersedes_policy_sha256": policy.json()["policy_sha256"],
        "justification": "Owner approved integrity only for the synthetic mechanics retry",
    })
    assert relaxed_policy.status_code == 201, relaxed_policy.text
    accepted = tenant_client.post(reconcile_url, headers=alpha, json=reconcile_body)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["outcome"] == "accepted"
    assert accepted.json()["review_report"]["status"] == "verified_legacy_unpinned"
    assert accepted.json()["production_access_granted"] is False

    strict_policy = tenant_client.post(policy_url, headers=alpha, json={
        "require_manifest_pin": True,
        "supersedes_policy_sha256": relaxed_policy.json()["policy_sha256"],
        "justification": "Restore the required-pin rule for a pinned synthetic package",
    })
    assert strict_policy.status_code == 201, strict_policy.text
    pinned_package = tmp_path / "server-pinned-package"
    review = _synthetic_provider_review_package(pinned_package)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from scripts.provider_review_evidence_manifest_pin import create_pin, sign_pin
    pin_now = datetime.now(timezone.utc)
    pin_start = (pin_now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    pin_end = (pin_now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    pin_key = Ed25519PrivateKey.generate()
    pin_private = tmp_path / "server-pin-private.pem"
    pin_private.write_bytes(pin_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    pin_public = pinned_package / "provider-review-manifest-pin-public-key.pem"
    pin_public.write_bytes(pin_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    pin_key_id = hashlib.sha256(pin_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    pin_trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "server-reconcile-pin", "issued_at": pin_start, "expires_at": pin_end,
        "keys": [{"key_id": pin_key_id, "owner": "Synthetic server review custodian",
            "allowed_artifacts": ["provider_review_evidence_manifest_pin"],
            "valid_from": pin_start, "valid_until": pin_end, "revoked": False}]}
    pin_trust_path = pinned_package / "provider-review-manifest-pin-trust.json"
    pin_trust_path.write_text(json.dumps(pin_trust), encoding="utf-8")
    pin_trust_sha = hashlib.sha256(pin_trust_path.read_bytes()).hexdigest()
    manifest = json.loads((pinned_package / "provider-review-evidence-manifest.json").read_text())
    pin = create_pin(review_receipt_sha256=review["receipt_sha256"],
        evidence_manifest_sha256=manifest["manifest_sha256"], tenant_id="tenant-alpha",
        pinned_by="Synthetic server review custodian", trust_manifest_sha256=pin_trust_sha,
        pin_id="server-reconcile-pin", now=pin_now)
    pin_path = pinned_package / "provider-review-manifest-pin.json"
    pin_path.write_text(json.dumps(pin), encoding="utf-8")
    (pinned_package / "provider-review-manifest-pin-signature.json").write_text(
        json.dumps(sign_pin(pin_path=pin_path, private_key_path=pin_private)), encoding="utf-8")
    pinned_upload = _bundle_upload(*[(path.name, path.read_bytes()) for path in sorted(pinned_package.iterdir())])
    pinned_import = tenant_client.post("/api/v1/private-evidence/bundles", content=pinned_upload,
        headers={**alpha, "Content-Type": "application/json",
            "X-AetherStack-Content-SHA256": hashlib.sha256(pinned_upload).hexdigest()})
    assert pinned_import.status_code == 201, pinned_import.text
    pinned_bundle_sha = pinned_import.json()["bundle_sha256"]
    pinned_acceptance = tenant_client.post(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconcile", headers=alpha,
        json=reconcile_body)
    assert pinned_acceptance.status_code == 200, pinned_acceptance.text
    assert pinned_acceptance.json()["outcome"] == "accepted"
    assert pinned_acceptance.json()["review_report"]["status"] == "verified_with_signed_manifest_pin"
    assert pinned_acceptance.json()["review_report"]["manifest_pin"]["status"] == "verified_signed_provider_review_manifest_pin"
    assert pinned_acceptance.json()["review_report"]["evaluation_binding"]["preregistration_id"] == preregistration_id
    assert pinned_acceptance.json()["review_report"]["evaluation_binding"]["planned_matched_block_count"] == 2

    audit = DecisionRecordStore(tmp_path / "audit.sqlite3", ROOT)
    assert audit.verify_audit_chain()["valid"] is True
    with sqlite3.connect(tmp_path / "audit.sqlite3") as db:
        events = db.execute(
            "SELECT record_id, details_json FROM decision_record_audit "
            "WHERE action = 'provider_review.bundle_reconciliation' ORDER BY audit_id",
        ).fetchall()
    details = [json.loads(event[1]) for event in events]
    assert [event[0] for event in events] == [bundle_sha, bundle_sha, pinned_bundle_sha]
    assert [item["outcome"] for item in details] == ["rejected", "accepted", "accepted"]
    assert [item["attempt_sequence"] for item in details] == [1, 2, 1]
    assert all(item["preregistration_id"] == preregistration_id for item in details)
    preregistration_binding = audit.trial_preregistration_binding(
        preregistration_id, tenant_id="tenant-alpha")
    assert all(item["preregistration_sha256"] == preregistration_binding["preregistration_sha256"]
        for item in details)
    assert details[1]["supersedes_attempt_sha256"] == details[0]["attempt_sha256"]

    decision = tenant_client.post("/api/v1/decision-records", headers=alpha, json={
        "schema_version": 1, "preregistration_id": preregistration_id, "evidence_status": "measured",
        "workload": "Synthetic provider review package acceptance workload",
        "acceptance_rule": "Compare all three arms on every planned block",
        "deadline_rule": "Each submitted task is evaluated against the fixed deadline",
        "reversal_condition": "Retain incumbent if quality or deadline gates fail",
        "minimum_reduction_pct": 5.0,
        "eligible_task_count": 4,
        "minimum_acceptance_rate_pct": 90.0,
        "minimum_deadline_rate_pct": 90.0,
        "acceptance_noninferiority_margin_pct": 2.0,
        "deadline_noninferiority_margin_pct": 2.0,
        "bootstrap_seed": 290,
        "planned_matched_block_count": 2,
        "policies": {
            name: {"total_spend_usd": 4.0, "submitted": 4, "accepted": 3, "on_time": 3,
                   "accepted_on_time": 2, "human_interventions": 1}
            for name in ("incumbent", "servingPlanner", "aetherstack")
        },
    })
    assert decision.status_code == 201, decision.text
    outcome = tenant_client.post(
        f"/api/v1/decision-records/{decision.json()['id']}/outcomes", headers=alpha,
        json={"status": "implemented", "result": "inconclusive",
              "summary": "Synthetic package-to-outcome link mechanics only.",
              "provider_review_bundle_sha256": pinned_bundle_sha},
    )
    assert outcome.status_code == 201, outcome.text
    assert outcome.json()["details"]["provider_review_bundle_verification"]["status"] == "accepted_for_record_preregistration"
    packet_response = tenant_client.get(
        f"/api/v1/decision-records/{decision.json()['id']}/review-packet", headers=alpha,
    )
    assert packet_response.status_code == 200, packet_response.text
    packet = packet_response.json()
    outcome_event = next(item for item in packet["feedback_events"] if item["action"] == "decision_record.outcome")
    current_binding = outcome_event["current_provider_review_bundle_verification"]
    assert current_binding["status"] == "accepted_for_record_preregistration"
    assert current_binding["acceptance_audit_event"]["record_id"] == pinned_bundle_sha
    from scripts.verify_decision_review_packet import verify_packet
    assert verify_packet(packet)["valid"] is True
    reviewed_decision = tenant_client.post(
        f"/api/v1/decision-records/{decision.json()['id']}/operator-decision", headers=alpha,
        json={"choice": "adopt_aetherstack", "rationale": "Synthetic package review link mechanics only.",
              "reviewed_packet_basis_sha256": packet["review_basis_sha256"],
              "review_basis_feedback_cursor": packet["review_basis_feedback_cursor"],
              "recommendation_effect": "changed_recommendation"},
    )
    assert reviewed_decision.status_code == 201, reviewed_decision.text
    assert reviewed_decision.json()["details"]["reviewed_provider_review_bundle_sha256s"] == [pinned_bundle_sha]
    measurement = reviewed_decision.json()["details"]["review_choice_measurement"]
    assert measurement["baseline_choice"] == "retain_incumbent"
    assert measurement["followup_choice"] == "adopt_aetherstack"
    assert measurement["choice_changed"] is True
    assert measurement["causal_interpretation"] is False
    updated_packet = tenant_client.get(
        f"/api/v1/decision-records/{decision.json()['id']}/review-packet", headers=alpha,
    ).json()
    assert verify_packet(updated_packet)["valid"] is True
    repeated_decision = tenant_client.post(
        f"/api/v1/decision-records/{decision.json()['id']}/operator-decision", headers=alpha,
        json={"choice": "defer", "rationale": "Synthetic repeat-follow-up and deferral mechanics only.",
              "reviewed_packet_basis_sha256": updated_packet["review_basis_sha256"],
              "review_basis_feedback_cursor": updated_packet["review_basis_feedback_cursor"],
              "recommendation_effect": "deferred"},
    )
    assert repeated_decision.status_code == 201, repeated_decision.text
    assert repeated_decision.json()["details"]["review_choice_measurement"]["status"] == "repeated_follow_up"
    assert repeated_decision.json()["details"]["review_choice_measurement"]["followup_deferred"] is True
    superseded = tenant_client.post(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconcile", headers=alpha,
        json={"preregistration_id": preregistration_id, "review_artifact": "missing-review.json"},
    )
    assert superseded.status_code == 422
    assert superseded.json()["outcome"] == "rejected"
    superseded_packet = tenant_client.get(
        f"/api/v1/decision-records/{decision.json()['id']}/review-packet", headers=alpha,
    ).json()
    assert verify_packet(superseded_packet)["valid"] is True
    latest_outcome = next(
        item for item in superseded_packet["feedback_events"] if item["action"] == "decision_record.outcome"
    )
    assert latest_outcome["current_provider_review_bundle_verification"]["status"] == "not_accepted_for_record_preregistration"

    no_baseline_preregistration = tenant_client.post("/api/v1/decision-preregistrations", headers=alpha, json={
        "schema_version": 2,
        "workload": "Synthetic no-baseline package-review workload",
        "acceptance_rule": "Compare all three arms on every planned block",
        "deadline_rule": "Each submitted task is evaluated against the fixed deadline",
        "reversal_condition": "Retain incumbent if quality or deadline gates fail",
        "minimum_reduction_pct": 5.0, "eligible_task_count": 4,
        "minimum_acceptance_rate_pct": 90.0, "minimum_deadline_rate_pct": 90.0,
        "acceptance_noninferiority_margin_pct": 2.0, "deadline_noninferiority_margin_pct": 2.0,
        "bootstrap_seed": 291, "planned_matched_block_count": 2,
        "predicted_policy": "defer", "prediction_rationale": "Synthetic no-baseline mechanics only",
    })
    assert no_baseline_preregistration.status_code == 201, no_baseline_preregistration.text
    no_baseline_preregistration_id = no_baseline_preregistration.json()["id"]
    second_package = tmp_path / "server-pinned-package-with-extra-note"
    import shutil
    shutil.copytree(pinned_package, second_package)
    (second_package / "synthetic-review-note.txt").write_text("mechanics only\n", encoding="utf-8")
    second_upload = _bundle_upload(*[(path.name, path.read_bytes()) for path in sorted(second_package.iterdir())])
    second_import = tenant_client.post("/api/v1/private-evidence/bundles", content=second_upload,
        headers={**alpha, "Content-Type": "application/json",
            "X-AetherStack-Content-SHA256": hashlib.sha256(second_upload).hexdigest()})
    assert second_import.status_code == 201, second_import.text
    second_bundle_sha = second_import.json()["bundle_sha256"]
    second_acceptance = tenant_client.post(
        f"/api/v1/private-evidence/bundles/{second_bundle_sha}/reconcile", headers=alpha,
        json={"preregistration_id": no_baseline_preregistration_id},
    )
    assert second_acceptance.status_code == 200, second_acceptance.text
    no_baseline_decision = tenant_client.post("/api/v1/decision-records", headers=alpha, json={
        "schema_version": 1, "preregistration_id": no_baseline_preregistration_id, "evidence_status": "measured",
        "workload": "Synthetic no-baseline package-review workload",
        "acceptance_rule": "Compare all three arms on every planned block",
        "deadline_rule": "Each submitted task is evaluated against the fixed deadline",
        "reversal_condition": "Retain incumbent if quality or deadline gates fail",
        "minimum_reduction_pct": 5.0, "eligible_task_count": 4,
        "minimum_acceptance_rate_pct": 90.0, "minimum_deadline_rate_pct": 90.0,
        "acceptance_noninferiority_margin_pct": 2.0, "deadline_noninferiority_margin_pct": 2.0,
        "bootstrap_seed": 291, "planned_matched_block_count": 2,
        "policies": {
            name: {"total_spend_usd": 4.0, "submitted": 4, "accepted": 3, "on_time": 3,
                   "accepted_on_time": 2, "human_interventions": 1}
            for name in ("incumbent", "servingPlanner", "aetherstack")
        },
    })
    assert no_baseline_decision.status_code == 201, no_baseline_decision.text
    no_baseline_outcome = tenant_client.post(
        f"/api/v1/decision-records/{no_baseline_decision.json()['id']}/outcomes", headers=alpha,
        json={"status": "implemented", "result": "inconclusive",
              "summary": "Synthetic no-baseline package link mechanics only.",
              "provider_review_bundle_sha256": second_bundle_sha},
    )
    assert no_baseline_outcome.status_code == 201, no_baseline_outcome.text
    no_baseline_packet = tenant_client.get(
        f"/api/v1/decision-records/{no_baseline_decision.json()['id']}/review-packet", headers=alpha,
    ).json()
    no_baseline_followup = tenant_client.post(
        f"/api/v1/decision-records/{no_baseline_decision.json()['id']}/operator-decision", headers=alpha,
        json={"choice": "adopt_aetherstack", "rationale": "Synthetic missing-baseline mechanics only.",
              "reviewed_packet_basis_sha256": no_baseline_packet["review_basis_sha256"],
              "review_basis_feedback_cursor": no_baseline_packet["review_basis_feedback_cursor"],
              "recommendation_effect": "changed_recommendation"},
    )
    assert no_baseline_followup.status_code == 201, no_baseline_followup.text
    assert no_baseline_followup.json()["details"]["review_choice_measurement"]["status"] == "baseline_not_preregistered"
    assert verify_packet(tenant_client.get(
        f"/api/v1/decision-records/{no_baseline_decision.json()['id']}/review-packet", headers=alpha,
    ).json())["valid"] is True
    tampered_review = json.loads(json.dumps(superseded_packet))
    decision_event = tampered_review["feedback_events"][-1]
    decision_event["details"]["reviewed_provider_review_bundle_sha256s"] = []
    proof = {key: decision_event[key] for key in (
        "audit_id", "occurred_at", "actor_sub", "tenant_id", "action", "record_id", "previous_hash",
    )}
    proof["details"] = decision_event["details"]
    decision_event["event_hash"] = hashlib.sha256(
        json.dumps(proof, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    tampered_review["review_basis_sha256"] = hashlib.sha256(json.dumps({
        "record": tampered_review["record"], "feedback_events": tampered_review["feedback_events"],
        "evidence_origin_mappings": tampered_review["evidence_origin_mappings"],
        "review_basis_feedback_cursor": tampered_review["review_basis_feedback_cursor"],
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    tampered_review["packet_sha256"] = hashlib.sha256(json.dumps(
        {key: value for key, value in tampered_review.items() if key != "packet_sha256"},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    with pytest.raises(ValueError, match="reviewed provider-review bundle proofs do not match"):
        verify_packet(tampered_review)
    feedback_report = tenant_client.get("/api/v1/decision-records/feedback-report", headers=alpha).json()
    feedback_schema = json.loads((ROOT / "vision/schemas/decision-feedback-report-v1.schema.json").read_text())
    Draft202012Validator.check_schema(feedback_schema)
    Draft202012Validator(feedback_schema).validate(feedback_report)
    feedback_export = tenant_client.get(
        "/api/v1/decision-records/feedback-report/export", headers=alpha,
    )
    assert feedback_export.status_code == 200, feedback_export.text
    export_body = feedback_export.json()
    verified_export = verify_decision_feedback_export(
        export_body, expected_tenant_id="tenant-alpha", current_report=export_body,
    )
    assert verified_export["freshness"] == "current"
    assert verified_export["audit_event_digest_matches"] is True
    proof_path = (
        f"/api/v1/decision-records/feedback-report/audit-proofs/"
        f"{export_body['audit_event']['audit_id']}"
    )
    alpha_proof = tenant_client.get(proof_path, params={"report_sha256": export_body["report_sha256"]}, headers=alpha)
    assert alpha_proof.status_code == 200, alpha_proof.text
    assert verify_decision_feedback_export(
        export_body, expected_tenant_id="tenant-alpha", audit_proof=alpha_proof.json(),
    )["audit_proof"]["proof_consistent"] is True
    beta_proof = tenant_client.get(proof_path, params={"report_sha256": export_body["report_sha256"]}, headers=beta)
    assert beta_proof.status_code == 404
    with pytest.raises(ValueError, match="tenant"):
        verify_decision_feedback_export(export_body, expected_tenant_id="tenant-beta")
    assert feedback_report["scope"] == "authenticated_tenant"
    assert feedback_report["operator_review_effects_are_causal"] is False
    assert feedback_report["data_rights_verified"] is False
    assert feedback_report["held_out_execution_authorized"] is False
    changed_group = next(group for group in feedback_report["groups"]
                         if group["workload"] == "Synthetic provider review package acceptance workload")
    missing_baseline_group = next(group for group in feedback_report["groups"]
                                  if group["workload"] == "Synthetic no-baseline package-review workload")
    assert len(feedback_report["groups"]) == 2
    assert changed_group["decision_record_count"] == missing_baseline_group["decision_record_count"] == 1
    assert changed_group["reviewed_provider_review_bundle_counts"] == {pinned_bundle_sha: 2}
    assert changed_group["package_review_choice_measurements"] == {
        "first_follow_up": 1, "changed": 1, "retained": 0,
        "deferred_follow_up": 1, "missing_baseline": 0, "repeated_follow_up": 1,
    }
    assert changed_group["reviewed_provider_review_bundle_current_status_counts"] == {
        "not_accepted_for_record_preregistration": 2,
    }
    assert missing_baseline_group["reviewed_provider_review_bundle_counts"] == {second_bundle_sha: 1}
    assert missing_baseline_group["package_review_choice_measurements"] == {
        "first_follow_up": 0, "changed": 0, "retained": 0,
        "deferred_follow_up": 0, "missing_baseline": 1, "repeated_follow_up": 0,
    }
    assert missing_baseline_group["reviewed_provider_review_bundle_current_status_counts"] == {
        "accepted_for_record_preregistration": 1,
    }
    assert feedback_report["package_review_choice_measurements"] == {
        "first_follow_up": 1, "changed": 1, "retained": 0,
        "deferred_follow_up": 1, "missing_baseline": 1, "repeated_follow_up": 1,
    }
    assert feedback_report["reviewed_provider_review_bundle_current_status_counts"] == {
        "not_accepted_for_record_preregistration": 2,
        "accepted_for_record_preregistration": 1,
    }
    assert all(group["data_rights_verified"] is False and group["held_out_execution_authorized"] is False
               for group in feedback_report["groups"])
    assert feedback_report["package_review_choice_measurements_are_causal"] is False
    history_response = tenant_client.get(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconciliations", headers=alpha,
    )
    assert history_response.status_code == 200, history_response.text
    history = history_response.json()
    assert history["audit_chain_integrity"] == "verified"
    assert history["tenant_id"] == "tenant-alpha"
    assert history["attempt_count_total"] == 2
    assert history["attempt_count_returned"] == 2
    assert history["history_truncated"] is False
    assert history["attempts"][0]["is_latest_attempt"] is True
    assert history["attempts"][0]["status"] == "current"
    assert history["attempts"][0]["outcome"] == "rejected"
    assert history["attempts"][0]["audit_event"]["action"] == "provider_review.bundle_reconciliation"
    assert history["attempts"][0]["audit_event"]["event_hash"] == history["attempts"][0]["audit_event_sha256"]
    assert all(item["status"] == "stale" for item in history["attempts"][1:])
    assert history["evidence_use_authorized"] is False
    assert history["held_out_execution_authorized"] is False
    assert history["production_access_granted"] is False
    assert tenant_client.get(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconciliations", headers=beta,
    ).status_code == 404
    limited_history = tenant_client.get(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconciliations?limit=1", headers=alpha,
    ).json()
    assert limited_history["attempt_count_total"] == 2
    assert limited_history["attempt_count_returned"] == 1
    assert limited_history["history_truncated"] is True
    assert limited_history["has_older_attempts"] is True
    assert limited_history["attempts"][0]["is_latest_attempt"] is True
    older_history = tenant_client.get(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconciliations",
        params={"limit": 1, "before_audit_id": limited_history["next_before_audit_id"]}, headers=alpha,
    ).json()
    assert older_history["attempt_count_returned"] == 1
    assert older_history["has_older_attempts"] is False
    assert older_history["attempts"][0]["is_latest_attempt"] is False
    assert older_history["attempts"][0]["status"] == "stale"
    from scripts.provider_review_history_export import canonical_json, verify_export, verify_page_chain
    page_chain = verify_page_chain(
        [limited_history, older_history], expected_tenant_id="tenant-alpha",
        expected_bundle_sha256=pinned_bundle_sha,
    )
    assert page_chain["page_chain_complete"] is True
    assert page_chain["attempt_count"] == history["attempt_count_total"]
    export_core = {
        "schema": "aetherstack.provider-review-history-export/2",
        "schema_version": 2,
        "tenant_id": "tenant-alpha",
        "pages": [limited_history, older_history],
    }
    export_artifact = {**export_core, "artifact_sha256": hashlib.sha256(
        canonical_json(export_core).encode("utf-8")).hexdigest()}
    assert verify_export(export_artifact, expected_tenant_id="tenant-alpha",
        expected_bundle_sha256=pinned_bundle_sha)["event_hashes_consistent"] is True
    assert tenant_client.get(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconciliations?limit=0", headers=alpha,
    ).status_code == 422
    current_policy = tenant_client.get("/api/v1/provider-review/package-pin-policy", headers=alpha).json()
    changed_policy = tenant_client.post("/api/v1/provider-review/package-pin-policy", headers=alpha, json={
        "require_manifest_pin": False,
        "supersedes_policy_sha256": current_policy["policy_sha256"],
        "justification": "Synthetic test confirms old bundle reviews become stale after policy change",
    })
    assert changed_policy.status_code == 201, changed_policy.text
    stale_history = tenant_client.get(
        f"/api/v1/private-evidence/bundles/{pinned_bundle_sha}/reconciliations", headers=alpha,
    ).json()
    assert all(item["status"] == "stale" and item["policy_current"] is False
               for item in stale_history["attempts"])
    tampered = json.loads(json.dumps(packet))
    tampered_event = next(item for item in tampered["feedback_events"] if item["action"] == "decision_record.outcome")
    tampered_event["current_provider_review_bundle_verification"]["preregistration_id"] = "other-registration"
    tampered["review_basis_sha256"] = hashlib.sha256(json.dumps({
        "record": tampered["record"], "feedback_events": tampered["feedback_events"],
        "evidence_origin_mappings": tampered["evidence_origin_mappings"],
        "review_basis_feedback_cursor": tampered["review_basis_feedback_cursor"],
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    tampered["packet_sha256"] = hashlib.sha256(json.dumps(
        {key: value for key, value in tampered.items() if key != "packet_sha256"},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    with pytest.raises(ValueError, match="provider review bundle binding is inconsistent"):
        verify_packet(tampered)


def test_synthetic_provider_review_flows_through_api_restore_and_verifier(tenant_client, tmp_path, monkeypatch):
    from scripts.restore_private_evidence_bundle import restore_bundle
    from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import verify_manifest
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from scripts.provider_review_evidence_manifest_pin import create_pin, sign_pin, verify_pin

    package_root = tmp_path / "source-package"
    review = _synthetic_provider_review_package(package_root)
    pin_now = datetime.now(timezone.utc)
    pin_start = (pin_now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    pin_end = (pin_now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    pin_private_key = Ed25519PrivateKey.generate()
    pin_private_path = tmp_path / "provider-review-pin-private.pem"
    pin_private_path.write_bytes(pin_private_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    pin_public_path = package_root / "provider-review-manifest-pin-public-key.pem"
    pin_public_path.write_bytes(pin_private_key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    pin_key_id = hashlib.sha256(pin_private_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    pin_trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-provider-review-manifest-pin", "issued_at": pin_start,
        "expires_at": pin_end, "keys": [{"key_id": pin_key_id,
            "owner": "Synthetic manifest pin custodian",
            "allowed_artifacts": ["provider_review_evidence_manifest_pin"],
            "valid_from": pin_start, "valid_until": pin_end, "revoked": False}]}
    pin_trust_path = package_root / "provider-review-manifest-pin-trust.json"
    pin_trust_path.write_text(json.dumps(pin_trust), encoding="utf-8")
    pin_trust_sha = hashlib.sha256(pin_trust_path.read_bytes()).hexdigest()
    manifest_path = package_root / "provider-review-evidence-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pin = create_pin(review_receipt_sha256=review["receipt_sha256"],
        evidence_manifest_sha256=manifest["manifest_sha256"], tenant_id="tenant-alpha",
        pinned_by="Synthetic manifest pin custodian", trust_manifest_sha256=pin_trust_sha,
        pin_id="synthetic-provider-review-pin", valid_for_seconds=600, now=pin_now)
    pin_path = package_root / "provider-review-manifest-pin.json"
    pin_path.write_text(json.dumps(pin), encoding="utf-8")
    pin_signature_path = package_root / "provider-review-manifest-pin-signature.json"
    pin_signature_path.write_text(json.dumps(sign_pin(pin_path=pin_path,
        private_key_path=pin_private_path)), encoding="utf-8")
    raw = _bundle_upload(*[(path.name, path.read_bytes()) for path in sorted(package_root.iterdir())])
    digest = hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
    headers = {"Authorization": "Bearer alpha-token", "Content-Type": "application/json",
               "X-AetherStack-Content-SHA256": digest}

    uploaded = tenant_client.post("/api/v1/private-evidence/bundles", content=raw, headers=headers)
    assert uploaded.status_code == 201, uploaded.text
    bundle_sha = uploaded.json()["bundle_sha256"]
    download = tenant_client.get(f"/api/v1/private-evidence/bundles/{bundle_sha}", headers=headers)
    assert download.status_code == 200, download.text
    restored = tmp_path / "restored-provider-review"
    restore_result = restore_bundle(download.json(), restored)
    assert restore_result["bundle_sha256"] == bundle_sha

    report = verify_manifest(restored / "provider-review-evidence-manifest.json", restored, review)
    assert report["status"] == "verified_content_addressed_provider_review_evidence"
    assert report["verified_evidence_count"] == 4
    assert report["source_authenticity_independently_verified"] is False
    assert report["data_rights_cryptographically_verified"] is False
    assert report["evidence_semantics_independently_verified"] is False
    pin_report = verify_pin(pin_path=restored / pin_path.name,
        signature_path=restored / pin_signature_path.name,
        public_key_path=restored / pin_public_path.name,
        trust_manifest_path=restored / pin_trust_path.name, trust_manifest_sha256=pin_trust_sha,
        expected_review_receipt_sha256=review["receipt_sha256"],
        expected_evidence_manifest_sha256=manifest["manifest_sha256"],
        expected_tenant_id="tenant-alpha", now=pin_now)
    assert pin_report["status"] == "verified_signed_provider_review_manifest_pin"
    assert pin_report["production_access_granted"] is False
    from scripts.reconcile_provider_review_package import reconcile_package
    reconciled = reconcile_package(package_root=restored,
        review_path=restored / "provider-review.json", require_manifest_pin=True,
        expected_tenant_id="tenant-alpha")
    assert reconciled["status"] == "verified_with_signed_manifest_pin"
    assert reconciled["manifest_pin"]["pin_sha256"] == pin_report["pin_sha256"]
    assert reconciled["production_authorized"] is False
    with pytest.raises(ValueError, match="provider_review_manifest_pin_binding_mismatch"):
        verify_pin(pin_path=restored / pin_path.name,
            signature_path=restored / pin_signature_path.name,
            public_key_path=restored / pin_public_path.name,
            trust_manifest_path=restored / pin_trust_path.name, trust_manifest_sha256=pin_trust_sha,
            expected_review_receipt_sha256=review["receipt_sha256"],
            expected_evidence_manifest_sha256=manifest["manifest_sha256"],
            expected_tenant_id="tenant-beta", now=pin_now)
    with pytest.raises(ValueError, match="provider_review_manifest_pin_validity_window_invalid"):
        verify_pin(pin_path=restored / pin_path.name,
            signature_path=restored / pin_signature_path.name,
            public_key_path=restored / pin_public_path.name,
            trust_manifest_path=restored / pin_trust_path.name, trust_manifest_sha256=pin_trust_sha,
            expected_review_receipt_sha256=review["receipt_sha256"],
            expected_evidence_manifest_sha256=manifest["manifest_sha256"],
            expected_tenant_id="tenant-alpha", now=pin_now + timedelta(minutes=11))

    persistence = restored / "persistence.json"
    persistence.write_bytes(b"changed after restoration")
    with pytest.raises(ValueError, match="content_digest_mismatch"):
        verify_manifest(restored / "provider-review-evidence-manifest.json", restored, review)


def test_public_provider_review_bundle_roundtrip_verifies_rights_and_capture_gates(
    tenant_client, tmp_path, monkeypatch
):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import (
        CLAIMS, create_manifest, verify_manifest,
    )
    from scripts.source_evidence_capture_attestation import create_attestation, sign_attestation
    from scripts.source_evidence_contract import build_receipt
    from scripts.source_evidence_rights_decision import create_decision, sign_decision
    from scripts.decision_review_registry_checkpoint import canonical_digest

    package = tmp_path / "public-package"
    package.mkdir()
    key_root = tmp_path / "synthetic-private-keys"
    key_root.mkdir(mode=0o700)
    capture_key = Ed25519PrivateKey.generate()
    rights_key = Ed25519PrivateKey.generate()
    capture_private = key_root / "capture.pem"
    rights_private = key_root / "rights.pem"
    for path, key in ((capture_private, capture_key), (rights_private, rights_key)):
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    def key_id(key):
        return hashlib.sha256(key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )).hexdigest()

    def public_key_file(name, key):
        path = package / name
        path.write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
        ))
        return path

    capture_public = public_key_file("capture-public.pem", capture_key)
    rights_public = public_key_file("rights-public.pem", rights_key)
    now = datetime.now(timezone.utc)
    start = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    end = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")

    def write_trust(name, key, owner, artifact_kind):
        value = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": name,
            "issued_at": start, "expires_at": end, "keys": [{"key_id": key_id(key), "owner": owner,
                "allowed_artifacts": [artifact_kind], "valid_from": start, "valid_until": end,
                "revoked": False}]}
        path = package / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    capture_trust_path, capture_trust_sha = write_trust(
        "capture-trust.json", capture_key, "fixture retriever", "source_evidence_capture_attestation")
    rights_trust_path, rights_trust_sha = write_trust(
        "rights-trust.json", rights_key, "fixture rights authority", "source_evidence_rights_decision")

    identity_authority = Ed25519PrivateKey.generate()
    identity_authority_private = key_root / "identity-authority.pem"
    identity_authority_private.write_bytes(identity_authority.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    identity_authority_public = public_key_file("identity-authority-public.pem", identity_authority)
    identity_authority_id = "fixture identity authority"
    identity_trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "identity-trust.json", "issued_at": start, "expires_at": end,
        "keys": [{"key_id": key_id(identity_authority), "owner": identity_authority_id,
            "allowed_artifacts": ["operator_key_identity_binding", "operator_key_revocation_registry"],
            "valid_from": start, "valid_until": end, "revoked": False}]}
    identity_trust_path = package / "identity-trust.json"
    identity_trust_path.write_text(json.dumps(identity_trust), encoding="utf-8")
    identity_trust_sha = hashlib.sha256(identity_trust_path.read_bytes()).hexdigest()
    capture_key_id = key_id(capture_key)
    retrieved_at = now.isoformat().replace("+00:00", "Z")

    def write_identity_state(destination, tenant_namespace, registry_status):
        registry = {"schema": "aetherstack.operator-key-revocation-registry/1",
            "receipt_id": f"fixture-registry-{tenant_namespace}-{registry_status}",
            "identity_authority_id": identity_authority_id,
            "identity_source_issuer": "https://identity.example.test",
            "identity_source_audience": "aetherstack-operator",
            "identity_source_policy_sha256": "c" * 64, "registry_sequence": 1,
            "previous_registry_sha256": None, "generated_at": retrieved_at,
            "valid_until": end, "trust_manifest_sha256": identity_trust_sha,
            "entries": [{"subject_id": "fixture retriever", "tenant_namespace": tenant_namespace,
                "role": "source_evidence_retriever", "key_id": capture_key_id,
                "status": registry_status}]}
        registry["receipt_sha256"] = canonical_digest(registry)
        registry_path = destination / "identity-revocation-registry.json"
        registry_path.write_text(json.dumps(registry), encoding="utf-8")
        registry_signature = {"schema": "aetherstack.external-governance-receipt-signature/1",
            "algorithm": "Ed25519", "artifact_kind": "operator_key_revocation_registry",
            "artifact_sha256": registry["receipt_sha256"], "key_id": key_id(identity_authority),
            "signature_base64": base64.b64encode(identity_authority.sign(
                f"aetherstack-external-governance-receipt-v1\0operator_key_revocation_registry\0{registry['receipt_sha256']}".encode()
            )).decode()}
        registry_signature_path = destination / "identity-revocation-registry-signature.json"
        registry_signature_path.write_text(json.dumps(registry_signature), encoding="utf-8")

        public_bytes = capture_public.read_bytes()
        binding = {"schema": "aetherstack.operator-key-identity-binding/1",
            "receipt_id": f"fixture-binding-{tenant_namespace}-{registry_status}",
            "identity_authority_id": identity_authority_id,
            "identity_source_issuer": "https://identity.example.test",
            "identity_source_audience": "aetherstack-operator",
            "identity_source_policy_sha256": "c" * 64, "subject_id": "fixture retriever",
            "tenant_namespace": tenant_namespace, "role": "source_evidence_retriever",
            "key_id": capture_key_id, "key_algorithm": "Ed25519",
            "public_key_sha256": hashlib.sha256(public_bytes).hexdigest(),
            "revocation_registry_sha256": registry["receipt_sha256"],
            "revocation_checked_at": retrieved_at, "revocation_status": "active",
            "issued_at": retrieved_at, "valid_until": end, "trust_manifest_sha256": identity_trust_sha}
        binding["receipt_sha256"] = canonical_digest(binding)
        binding_path = destination / "retriever-identity-binding.json"
        binding_path.write_text(json.dumps(binding), encoding="utf-8")
        binding_signature = {"schema": "aetherstack.external-governance-receipt-signature/1",
            "algorithm": "Ed25519", "artifact_kind": "operator_key_identity_binding",
            "artifact_sha256": binding["receipt_sha256"], "key_id": key_id(identity_authority),
            "signature_base64": base64.b64encode(identity_authority.sign(
                f"aetherstack-external-governance-receipt-v1\0operator_key_identity_binding\0{binding['receipt_sha256']}".encode()
            )).decode()}
        binding_signature_path = destination / "retriever-identity-binding-signature.json"
        binding_signature_path.write_text(json.dumps(binding_signature), encoding="utf-8")
        return {"registry": registry_path, "registry_signature": registry_signature_path,
                "binding": binding_path, "binding_signature": binding_signature_path}

    identity_state = write_identity_state(package, "tenant-alpha", "active")

    evidence_files, receipt_files, capture_files, rights_files = {}, {}, {}, {}
    review = {"receipt_sha256": "b" * 64}
    for claim, (reference_key, digest_key, receipt_key, capture_digest_key) in CLAIMS.items():
        reference = f"https://evidence.example.test/{claim}.json"
        content = f"public evaluation evidence for {claim}".encode()
        content_path = package / f"{claim}.json"
        content_path.write_bytes(content)
        evidence_files[claim] = content_path
        review[reference_key] = reference
        review[digest_key] = hashlib.sha256(content).hexdigest()
        receipt = build_receipt(metadata={
            "evidence_id": claim, "source_reference": reference, "source_class": "public",
            "retrieved_at": retrieved_at, "retrieved_by": "fixture retriever",
            "retrieval_method": "manual_export", "inspection_scope": "complete_source_read",
            "data_rights": {"status": "pending", "authorized_uses": [], "basis_reference": None,
                "decision_owner": None, "decided_at": None, "authority_sha256": None},
        }, content=content, now=now)
        receipt_path = package / f"{claim}-receipt.json"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        receipt_files[claim] = receipt_path
        review[receipt_key] = receipt["receipt_sha256"]

        attestation = create_attestation(source_receipt=receipt, attestation_id=f"capture-{claim}",
            retrieved_by="fixture retriever", capture_system_id="synthetic-test-adapter",
            signer_trust_manifest_sha256=capture_trust_sha, now=now)
        attestation_path = package / f"{claim}-capture.json"
        attestation_path.write_text(json.dumps(attestation), encoding="utf-8")
        signature_path = package / f"{claim}-capture-signature.json"
        signature_path.write_text(json.dumps(sign_attestation(
            attestation_path=attestation_path, private_key_path=capture_private)), encoding="utf-8")
        capture_files[claim] = {"attestation": attestation_path, "signature": signature_path,
                                "public_key": capture_public,
                                "identity_binding_receipt": identity_state["binding"],
                                "identity_binding_signature": identity_state["binding_signature"]}
        review[capture_digest_key] = attestation["attestation_sha256"]

        decision = create_decision(decision_id=f"rights-{claim}", decision_owner="fixture rights authority",
            basis_reference="policy://synthetic-public-evaluation",
            source_evidence_receipt_sha256=receipt["receipt_sha256"], content_sha256=receipt["content_sha256"],
            requested_use="public_evaluation", decision="permitted", valid_for_seconds=1800, now=now)
        decision_path = package / f"{claim}-rights.json"
        decision_path.write_text(json.dumps(decision), encoding="utf-8")
        decision_signature_path = package / f"{claim}-rights-signature.json"
        decision_signature_path.write_text(json.dumps(sign_decision(
            decision_path=decision_path, private_key_path=rights_private)), encoding="utf-8")
        rights_files[claim] = {"decision": decision_path, "signature": decision_signature_path,
                               "public_key": rights_public}

    review_path = package / "provider-review.json"
    review_path.write_text(json.dumps(review), encoding="utf-8")
    manifest = create_manifest(review_path, package, evidence_files, receipt_files, rights_files, capture_files)
    manifest_path = package / "provider-review-evidence-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    upload = _bundle_upload(*[(path.name, path.read_bytes()) for path in sorted(package.iterdir())])
    upload_sha = hashlib.sha256(upload).hexdigest()
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
    headers = {"Authorization": "Bearer alpha-token", "Content-Type": "application/json",
               "X-AetherStack-Content-SHA256": upload_sha}
    stored = tenant_client.post("/api/v1/private-evidence/bundles", content=upload, headers=headers)
    assert stored.status_code == 201, stored.text
    bundle_sha = stored.json()["bundle_sha256"]
    downloaded = tenant_client.get(f"/api/v1/private-evidence/bundles/{bundle_sha}", headers=headers)
    assert downloaded.status_code == 200
    restored = tmp_path / "restored-public-package"
    from scripts.restore_private_evidence_bundle import restore_bundle
    restore_bundle(downloaded.json(), restored)

    identity_kwargs = {
        "identity_authority_public_key_path": restored / identity_authority_public.name,
        "identity_trust_manifest_path": restored / identity_trust_path.name,
        "identity_trust_manifest_sha256": identity_trust_sha,
        "revocation_registry_receipt_path": restored / identity_state["registry"].name,
        "revocation_registry_signature_path": restored / identity_state["registry_signature"].name,
        "expected_tenant_id": "tenant-alpha",
    }

    with pytest.raises(ValueError, match="provider_review_capture_attestation_inputs_incomplete"):
        verify_manifest(restored / manifest_path.name, restored, review,
                        rights_trust_manifest_path=restored / rights_trust_path.name,
                        rights_trust_manifest_sha256=rights_trust_sha, **identity_kwargs)
    with pytest.raises(ValueError, match="provider_review_source_rights_inputs_incomplete"):
        verify_manifest(restored / manifest_path.name, restored, review,
                        capture_trust_manifest_path=restored / capture_trust_path.name,
                        capture_trust_manifest_sha256=capture_trust_sha, **identity_kwargs)
    report = verify_manifest(restored / manifest_path.name, restored, review,
        rights_trust_manifest_path=restored / rights_trust_path.name,
        rights_trust_manifest_sha256=rights_trust_sha,
        capture_trust_manifest_path=restored / capture_trust_path.name,
        capture_trust_manifest_sha256=capture_trust_sha, **identity_kwargs)
    assert report["source_capture_attestations_verified_count"] == 4
    assert report["retriever_identity_bindings_verified_count"] == 4
    assert report["rights_decisions_verified_count"] == 4
    assert report["rights_permitted_decisions_count"] == 4
    assert report["source_authenticity_independently_verified"] is False
    assert report["retriever_identity_policy_independently_verified"] is False
    assert report["evidence_semantics_independently_verified"] is False

    identity_receipt_path = restored / identity_state["binding"].name
    identity_signature_path = restored / identity_state["binding_signature"].name
    saved_identity_receipt = identity_receipt_path.read_bytes()
    saved_identity_signature = identity_signature_path.read_bytes()
    identity_receipt_path.write_bytes(saved_identity_receipt + b" ")
    with pytest.raises(ValueError, match="provider_review_manifest_artifact_digest_mismatch"):
        verify_manifest(restored / manifest_path.name, restored, review,
            rights_trust_manifest_path=restored / rights_trust_path.name,
            rights_trust_manifest_sha256=rights_trust_sha,
            capture_trust_manifest_path=restored / capture_trust_path.name,
            capture_trust_manifest_sha256=capture_trust_sha, **identity_kwargs)
    identity_receipt_path.write_bytes(saved_identity_receipt)
    identity_signature_path.write_bytes(saved_identity_signature + b" ")
    with pytest.raises(ValueError, match="provider_review_manifest_artifact_digest_mismatch"):
        verify_manifest(restored / manifest_path.name, restored, review,
            rights_trust_manifest_path=restored / rights_trust_path.name,
            rights_trust_manifest_sha256=rights_trust_sha,
            capture_trust_manifest_path=restored / capture_trust_path.name,
            capture_trust_manifest_sha256=capture_trust_sha, **identity_kwargs)
    identity_signature_path.write_bytes(saved_identity_signature)

    def refresh_binding_artifact_pins():
        manifest_value = json.loads((restored / manifest_path.name).read_text(encoding="utf-8"))
        for entry in manifest_value["entries"]:
            for path_key, digest_key in (
                ("retriever_identity_binding_relative_path", "retriever_identity_binding_sha256"),
                ("retriever_identity_binding_signature_relative_path", "retriever_identity_binding_signature_sha256"),
            ):
                entry[digest_key] = hashlib.sha256((restored / entry[path_key]).read_bytes()).hexdigest()
        manifest_value["manifest_sha256"] = canonical_digest(
            {key: value for key, value in manifest_value.items() if key != "manifest_sha256"})
        (restored / manifest_path.name).write_text(json.dumps(manifest_value), encoding="utf-8")

    write_identity_state(restored, "another-tenant", "active")
    refresh_binding_artifact_pins()
    with pytest.raises(ValueError, match="provider_review_retriever_identity_binding_mismatch"):
        verify_manifest(restored / manifest_path.name, restored, review,
            rights_trust_manifest_path=restored / rights_trust_path.name,
            rights_trust_manifest_sha256=rights_trust_sha,
            capture_trust_manifest_path=restored / capture_trust_path.name,
            capture_trust_manifest_sha256=capture_trust_sha, **identity_kwargs)
    write_identity_state(restored, "tenant-alpha", "revoked")
    refresh_binding_artifact_pins()
    with pytest.raises(ValueError, match="identity_binding_revoked"):
        verify_manifest(restored / manifest_path.name, restored, review,
            rights_trust_manifest_path=restored / rights_trust_path.name,
            rights_trust_manifest_sha256=rights_trust_sha,
            capture_trust_manifest_path=restored / capture_trust_path.name,
            capture_trust_manifest_sha256=capture_trust_sha, **identity_kwargs)


def test_private_evidence_receipts_reject_duplicate_properties(tmp_path):
    raw = RECORD.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    store.import_record("team-alpha", raw, digest)
    receipt = next((tmp_path / "vault").rglob(f"sha256-{digest}.receipt.json"))
    content = receipt.read_text(encoding="utf-8")
    receipt.write_text(content.replace(
        '"status": "validated"\n}',
        '"status": "invalid",\n  "status": "validated"\n}',
    ), encoding="utf-8")

    assert store.has_validated_record("team-alpha", digest) is False
    with pytest.raises(ValueError, match="receipt is unreadable"):
        store.import_record("team-alpha", raw, digest)
    with pytest.raises(ValueError, match="receipt is unreadable"):
        store.list_records("team-alpha")


def test_private_evidence_storage_reads_are_bounded_and_receipts_require_objects(tmp_path):
    raw = RECORD.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    store.import_record("team-alpha", raw, digest)
    receipt = next((tmp_path / "vault").rglob(f"sha256-{digest}.receipt.json"))
    receipt.write_bytes(b" " * (MAX_PRIVATE_RECEIPT_BYTES + 1))

    assert store.has_validated_record("team-alpha", digest) is False
    with pytest.raises(ValueError, match="receipt is unreadable"):
        store.import_record("team-alpha", raw, digest)
    with pytest.raises(ValueError, match="receipt is unreadable"):
        store.list_records("team-alpha")

    receipt.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="receipt is unreadable"):
        store.import_record("team-alpha", raw, digest)

    object_path = next((tmp_path / "vault").rglob(f"sha256-{digest}.json"))
    object_path.write_bytes(b" " * (MAX_PRIVATE_EVIDENCE_BYTES + 1))
    with pytest.raises(ValueError, match="private evidence object exceeds"):
        store.get_record("team-alpha", digest)


def test_private_evidence_reads_repair_permissions_on_open_descriptor(tmp_path):
    raw = RECORD.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    store = PrivateEvidenceStore(tmp_path / "vault", ROOT)
    store.import_record("team-alpha", raw, digest)
    object_path = next((tmp_path / "vault").rglob(f"sha256-{digest}.json"))
    object_path.chmod(0o644)

    assert store.get_record("team-alpha", digest) == raw
    assert object_path.stat().st_mode & 0o777 == 0o600


def test_private_evidence_reader_rejects_symlinked_parent(tmp_path):
    real_directory = tmp_path / "tenant-private"
    real_directory.mkdir()
    (real_directory / "receipt.json").write_text("{}", encoding="utf-8")
    path_alias = tmp_path / "private-alias"
    path_alias.symlink_to(real_directory, target_is_directory=True)

    with pytest.raises(PrivateEvidenceError, match="receipt is unreadable"):
        _read_bounded(path_alias / "receipt.json", 1024, "private evidence receipt")


def test_private_evidence_creation_rejects_symlinked_parent(tmp_path):
    real_directory = tmp_path / "private"
    real_directory.mkdir()
    path_alias = tmp_path / "private-alias"
    path_alias.symlink_to(real_directory, target_is_directory=True)

    with pytest.raises(PrivateEvidenceError, match="could not be written safely"):
        _write_once(path_alias / "object.json", b"private")
    assert not (real_directory / "object.json").exists()


def test_private_evidence_api_uses_only_verified_tenant_claims_and_audits_lifecycle(
    tenant_client, tmp_path, monkeypatch
):
    raw = RECORD.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
    alpha = {"Authorization": "Bearer alpha-token", "X-Tenant-ID": "tenant-beta"}
    beta = {"Authorization": "Bearer beta-token"}

    uploaded = tenant_client.post(
        "/api/v1/private-evidence",
        content=raw,
        headers={**alpha, "Content-Type": "application/json", "X-AetherStack-Content-SHA256": digest},
    )
    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.headers["cache-control"] == "private, no-store"
    assert uploaded.json()["record_sha256"] == digest

    assert tenant_client.get("/api/v1/private-evidence", headers=alpha).json()["records"]
    assert tenant_client.get("/api/v1/private-evidence", headers=beta).json() == {"records": []}
    assert tenant_client.get(f"/api/v1/private-evidence/{digest}", headers=alpha).content == raw
    assert tenant_client.get(f"/api/v1/private-evidence/{digest}", headers=beta).status_code == 404
    assert tenant_client.get("/api/v1/private-evidence").status_code == 401
    assert tenant_client.delete(f"/api/v1/private-evidence/{digest}", headers=beta).status_code == 404
    assert tenant_client.delete(f"/api/v1/private-evidence/{digest}", headers=alpha).status_code == 204
    assert tenant_client.get(f"/api/v1/private-evidence/{digest}", headers=alpha).status_code == 404
    assert tenant_client.get("/api/v1/private-evidence", headers=alpha).json() == {"records": []}
    resurrection = tenant_client.post(
        "/api/v1/private-evidence",
        content=raw,
        headers={**alpha, "Content-Type": "application/json", "X-AetherStack-Content-SHA256": digest},
    )
    assert resurrection.status_code == 422

    audit = DecisionRecordStore(tmp_path / "audit.sqlite3", ROOT)
    assert audit.verify_audit_chain()["valid"]
    with sqlite3.connect(tmp_path / "audit.sqlite3") as db:
        events = db.execute(
            "SELECT actor_sub, tenant_id, action, record_id FROM decision_record_audit ORDER BY audit_id"
        ).fetchall()
        serialized = (tmp_path / "audit.sqlite3").read_bytes()
    assert [(row[1], row[2]) for row in events] == [
        ("tenant-alpha", "private_evidence.import"),
        ("tenant-alpha", "private_evidence.list"),
        ("tenant-beta", "private_evidence.list"),
        ("tenant-alpha", "private_evidence.export"),
        ("tenant-alpha", "private_evidence.delete"),
        ("tenant-alpha", "private_evidence.list"),
    ]
    assert all(row[0] in {"user-tenant-alpha", "user-tenant-beta"} for row in events)
    assert events[0][3] == events[3][3] == events[4][3] == digest
    assert b'"statement"' not in serialized
    assert (tmp_path / "audit.sqlite3").stat().st_mode & 0o777 == 0o600


def test_private_evidence_comparison_is_audited_and_tenant_scoped(tenant_client, tmp_path, monkeypatch):
    first_record = json.loads(RECORD.read_bytes())
    first_record["record_id"] = "tenant-private-comparison-first"
    first_record["classification"]["evidence_class"] = "modeled"
    first_record["claim"]["metrics"] = [{
        "name": "cost per qualified patch", "unit": "seconds/patch",
        "reference": "incumbent", "candidate": "compact",
    }]
    first_record["evaluation"] = {
        "workload": "same private cohort", "population": {"submitted": 8, "qualified": 6},
        "acceptance_rule": "same acceptance rule", "deadline": {"value": 60, "unit": "seconds"},
        "cost_attribution": "same modeled cost components",
    }
    first_raw = json.dumps(first_record, sort_keys=True, separators=(",", ":")).encode()
    second_record = {**first_record, "record_id": "tenant-private-comparison-copy"}
    second_raw = json.dumps(second_record, sort_keys=True, separators=(",", ":")).encode()
    first_digest = hashlib.sha256(first_raw).hexdigest()
    second_digest = hashlib.sha256(second_raw).hexdigest()
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    audit_path = tmp_path / "audit.sqlite3"
    monkeypatch.setattr(main, "DECISION_DB_PATH", audit_path)
    alpha = {"Authorization": "Bearer alpha-token", "Content-Type": "application/json"}
    for raw, digest in ((first_raw, first_digest), (second_raw, second_digest)):
        response = tenant_client.post(
            "/api/v1/private-evidence",
            content=raw,
            headers={**alpha, "X-AetherStack-Content-SHA256": digest},
        )
        assert response.status_code == 201, response.text

    path = "/api/v1/private-evidence/compare"
    payload = {"left": first_digest, "right": second_digest}
    compared = tenant_client.post(path, json=payload, headers=alpha)
    assert compared.status_code == 200, compared.text
    body = compared.json()
    assert body["left_record_id"] == json.loads(first_raw)["record_id"]
    assert body["right_record_id"] == "tenant-private-comparison-copy"
    assert body["dimensions_compatible"] is True
    assert body["eligible_for_decision_review"] is False
    assert "both records must be human accepted" in " ".join(body["eligibility_blockers"])
    assert any("permission to use or share" in limit for limit in body["limitations"])
    assert tenant_client.get(path, params=payload, headers=alpha).status_code == 404
    assert tenant_client.post(path, json=payload).status_code == 401
    assert tenant_client.post(
        path, json=payload,
        headers={"Authorization": "Bearer beta-token"},
    ).status_code == 404
    assert tenant_client.post(path, json={"left": "bad", "right": second_digest}, headers=alpha).status_code == 422

    audit = DecisionRecordStore(audit_path, ROOT)
    assert audit.verify_audit_chain()["valid"]
    with sqlite3.connect(audit_path) as db:
        actions = db.execute(
            "SELECT action, tenant_id FROM decision_record_audit ORDER BY audit_id"
        ).fetchall()
    assert actions == [
        ("private_evidence.import", "tenant-alpha"),
        ("private_evidence.import", "tenant-alpha"),
        ("private_evidence.compare", "tenant-alpha"),
    ]


def test_private_evidence_bytes_flow_into_only_the_callers_matched_decision_record(
    tenant_client, tmp_path, monkeypatch
):
    raw = RECORD.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    source_root = tmp_path / "repository"
    source_root.mkdir()
    vault = tmp_path / "external-private-evidence"
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", vault)
    monkeypatch.setattr(main, "DECISION_SOURCE_ROOT", source_root)
    monkeypatch.setattr(main, "DECISION_DB_PATH", source_root / "records.sqlite3")
    alpha = {"Authorization": "Bearer alpha-token"}
    beta = {"Authorization": "Bearer beta-token"}
    uploaded = tenant_client.post(
        "/api/v1/private-evidence",
        content=raw,
        headers={**alpha, "Content-Type": "application/json", "X-AetherStack-Content-SHA256": digest},
    )
    assert uploaded.status_code == 201, uploaded.text
    listed = tenant_client.get("/api/v1/private-evidence", headers=alpha).json()["records"]
    source_reference = listed[0]["decision_source_reference"]
    assert source_reference == f"aetherstack-private://sha256/{digest}"
    assert tenant_client.get("/api/v1/private-evidence", headers=beta).json() == {"records": []}

    totals = {
        "total_spend_usd": 12.0,
        "submitted": 2,
        "accepted": 1,
        "on_time": 1,
        "accepted_on_time": 1,
        "human_interventions": 0,
    }
    policies = {name: totals for name in ("incumbent", "servingPlanner", "aetherstack")}
    body = {
        "schema_version": 1,
        "evidence_status": "measured",
        "workload": "two-task synthetic tenant fixture",
        "acceptance_rule": "recorded review and checks",
        "deadline_rule": "fixed per-task deadline",
        "reversal_condition": "retain incumbent when the paired interval includes zero",
        "eligible_task_count": 2,
        "policies": policies,
        "matched_blocks": [{
            "block_id": "synthetic-block-1",
            "eligible_tasks": 2,
            "source_reference": source_reference,
            "source_sha256": digest,
            "policies": policies,
        }],
    }
    alpha_record = tenant_client.post("/api/v1/decision-records", json=body, headers=alpha)
    assert alpha_record.status_code == 201, alpha_record.text
    assert alpha_record.json()["comparison"]["source_integrity"]["source_bytes_verified"] is True
    assert alpha_record.json()["comparison"]["source_integrity"]["verified_count"] == 1
    outcome = tenant_client.post(
        f"/api/v1/decision-records/{alpha_record.json()['id']}/outcomes",
        json={
            "status": "implemented", "result": "confirmed",
            "summary": "Synthetic external-mount outcome source check.",
            "evidence_reference": source_reference, "evidence_sha256": digest,
        },
        headers=alpha,
    )
    assert outcome.status_code == 201, outcome.text
    reopened = tenant_client.get(
        f"/api/v1/decision-records/{alpha_record.json()['id']}", headers=alpha,
    ).json()
    assert reopened["operator_feedback"][0]["current_evidence_verification"]["status"] == "verified"
    assert reopened["operator_feedback"][0]["current_evidence_verification"]["source_bytes_verified"] is True
    feedback_report = tenant_client.get("/api/v1/decision-records/feedback-report", headers=alpha).json()
    assert feedback_report["groups"][0]["source_verification"] == {"verified": 1}

    beta_record = tenant_client.post("/api/v1/decision-records", json=body, headers=beta)
    assert beta_record.status_code == 201, beta_record.text
    beta_integrity = beta_record.json()["comparison"]["source_integrity"]
    assert beta_integrity["source_bytes_verified"] is False
    assert beta_integrity["unverified_count"] == 1
    assert tenant_client.get(
        "/api/v1/decision-records/" + alpha_record.json()["id"], headers=beta
    ).status_code == 404

    fabricated = b"not an imported evidence envelope"
    fabricated_digest = hashlib.sha256(fabricated).hexdigest()
    private_namespace = hashlib.sha256(b"tenant-alpha").hexdigest()
    fabricated_path = vault / private_namespace / f"sha256-{fabricated_digest}.json"
    fabricated_path.write_bytes(fabricated)
    fabricated_body = {
        **body,
        "matched_blocks": [{
            **body["matched_blocks"][0],
            "source_reference": f"aetherstack-private://sha256/{fabricated_digest}",
            "source_sha256": fabricated_digest,
        }],
    }
    unreceipted = tenant_client.post("/api/v1/decision-records", json=fabricated_body, headers=alpha)
    assert unreceipted.status_code == 201, unreceipted.text
    integrity = unreceipted.json()["comparison"]["source_integrity"]
    assert integrity["source_bytes_verified"] is False
    assert integrity["reference_checks"][0]["status"] == "invalid_private_evidence_receipt"


def test_private_evidence_api_fails_closed_when_audit_chain_is_tampered(tenant_client, tmp_path, monkeypatch):
    raw = RECORD.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    audit_path = tmp_path / "audit.sqlite3"
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    monkeypatch.setattr(main, "DECISION_DB_PATH", audit_path)
    headers = {"Authorization": "Bearer alpha-token", "Content-Type": "application/json",
               "X-AetherStack-Content-SHA256": digest}
    assert tenant_client.post("/api/v1/private-evidence", content=raw, headers=headers).status_code == 201
    with sqlite3.connect(audit_path) as db:
        db.execute("UPDATE decision_record_audit SET event_hash = ? WHERE audit_id = 1", ("0" * 64,))
    assert tenant_client.get("/api/v1/private-evidence", headers=headers).status_code == 503
    assert tenant_client.get(f"/api/v1/private-evidence/{digest}", headers=headers).status_code == 503
    assert tenant_client.delete(f"/api/v1/private-evidence/{digest}", headers=headers).status_code == 503
    assert PrivateEvidenceStore(tmp_path / "vault", ROOT).get_record("tenant-alpha", digest) == raw


def test_private_evidence_api_rejects_oversize_and_digest_mismatch(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "PRIVATE_EVIDENCE_ROOT", tmp_path / "vault")
    with TestClient(main.app) as client:
        headers = {"Authorization": "Bearer local-test"}
        monkeypatch.setattr(client.app.state, "auth_config", AuthConfig(mode="local"))
        monkeypatch.setattr(main, "DECISION_DB_PATH", tmp_path / "audit.sqlite3")
        oversize = client.post(
            "/api/v1/private-evidence",
            content=b"{" + b" " * (4 * 1024 * 1024),
            headers={**headers, "Content-Type": "application/json", "Content-Length": str(4 * 1024 * 1024 + 1)},
        )
        assert oversize.status_code == 413
        mismatch = client.post(
            "/api/v1/private-evidence",
            content=RECORD.read_bytes(),
            headers={**headers, "Content-Type": "application/json", "X-AetherStack-Content-SHA256": "0" * 64},
        )
        assert mismatch.status_code == 422
        assert not (tmp_path / "vault").exists()


def test_private_evidence_upload_header_is_allowed_by_local_cors(client):
    response = client.options(
        "/api/v1/private-evidence",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,x-aetherstack-content-sha256",
        },
    )
    assert response.status_code == 200
    assert "x-aetherstack-content-sha256" in response.headers["access-control-allow-headers"].lower()
    delete_preflight = client.options(
        "/api/v1/private-evidence/" + "a" * 64,
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert delete_preflight.status_code == 200
    assert "DELETE" in delete_preflight.headers["access-control-allow-methods"]
