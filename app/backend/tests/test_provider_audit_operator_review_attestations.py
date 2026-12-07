import base64, hashlib, json, os, subprocess, sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.provider_audit_operator_review import create_attestation, sign_attestation, verify_attestation, ROLES
from scripts.index_external_governance_receipt import append_governance_receipt
from scripts.reconcile_provider_audit_operator_reviews import reconcile
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from scripts.provider_audit_roster_provenance import create_provenance, create_custody_package
from scripts.provider_audit_roster_recovery_drill import create_drill, prepare_drill_claims, sign_drill
from test_provider_audit_operator_review_packet import _complete_packet, _write


def _reviewer_material(root, reviewer):
    key = Ed25519PrivateKey.generate()
    private = root / f"{reviewer}-private.pem"
    public = root / f"{reviewer}-public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private, 0o600); os.chmod(public, 0o600)
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    manifest = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": f"review-{reviewer}",
        "issued_at": "2026-01-01T00:00:00Z", "expires_at": "2098-01-01T00:00:00Z",
        "keys": [{"key_id": key_id, "owner": reviewer, "allowed_artifacts": ["provider_audit_operator_review_attestation"],
            "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2099-01-01T00:00:00Z", "revoked": False}]}
    trust = root / f"{reviewer}-trust.json"
    trust.write_bytes(validate_and_canonicalize(json.dumps(manifest).encode())); os.chmod(trust, 0o600)
    return private, public, trust, hashlib.sha256(trust.read_bytes()).hexdigest()


def test_distinct_signed_reviewers_reconcile_only_after_append_only_indexing(tmp_path):
    packet, _ = _complete_packet(tmp_path)
    packet_path = tmp_path / "operator-review-packet.json"
    packet_path.write_text(json.dumps(packet, sort_keys=True)); os.chmod(packet_path, 0o600)
    evidence_root = tmp_path
    proofs = []
    material = {}
    index = tmp_path / "governance.jsonl"
    for role in ROLES:
        reviewer = packet["review_assignments"][role]
        private, public, trust, pin = _reviewer_material(tmp_path, reviewer)
        material[role] = (private, public, trust, pin)
        disposition = "changes_requested" if role == "security_reviewer" else "reviewed"
        receipt = create_attestation(packet_path, evidence_root, reviewer_role=role, reviewer_id=reviewer,
            disposition=disposition, rationale=f"Reviewed {role} evidence in synthetic fixture.",
            trust_manifest_sha256=pin, receipt_id=f"review-{role}")
        receipt_path = _write(tmp_path, f"reviews/{role}.json", receipt)
        signature = sign_attestation(tmp_path / receipt_path["reference"], private)
        signature_path = _write(tmp_path, f"reviews/{role}.sig.json", signature)
        report = verify_attestation(tmp_path / receipt_path["reference"], tmp_path / signature_path["reference"],
            public, trust, pin, packet_path, evidence_root)
        assert report["valid_receipt"] is True and report["reviewer_identity_authenticated"] is True
        append_governance_receipt(index, report)
        proofs.append((tmp_path / receipt_path["reference"], tmp_path / signature_path["reference"], public, trust, pin))

    partial = reconcile(packet_path, evidence_root, index, proofs[:-1])
    assert partial["operator_review_completed"] is False
    assert partial["missing_reviewer_roles"] == ["data_steward"]
    full = reconcile(packet_path, evidence_root, index, proofs)
    assert full["operator_review_completed"] is False
    assert full["changes_requested"] is True
    security_pos = ROLES.index("security_reviewer")
    old_security_proof = proofs[security_pos]
    old_receipt_path, _, _, _, _ = old_security_proof
    old_receipt = json.loads(old_receipt_path.read_text())
    private, public, trust, pin = material["security_reviewer"]
    replacement = create_attestation(packet_path, evidence_root, reviewer_role="security_reviewer",
        reviewer_id=packet["review_assignments"]["security_reviewer"], disposition="reviewed",
        rationale="Re-reviewed the corrected evidence; preserving the earlier request.", trust_manifest_sha256=pin,
        receipt_id="review-security-revised", supersedes_receipt_sha256=old_receipt["receipt_sha256"])
    replacement_path = _write(tmp_path, "reviews/security-revised.json", replacement)
    replacement_signature = sign_attestation(tmp_path / replacement_path["reference"], private)
    replacement_signature_path = _write(tmp_path, "reviews/security-revised.sig.json", replacement_signature)
    revised_report = verify_attestation(tmp_path / replacement_path["reference"], tmp_path / replacement_signature_path["reference"],
        public, trust, pin, packet_path, evidence_root)
    append_governance_receipt(index, revised_report)
    proofs[security_pos] = (tmp_path / replacement_path["reference"], tmp_path / replacement_signature_path["reference"], public, trust, pin)
    with pytest.raises(ValueError, match="current_operator_review_attestation_stale"):
        reconcile(packet_path, evidence_root, index, [old_security_proof if i == security_pos else proof for i, proof in enumerate(proofs)])
    fork = create_attestation(packet_path, evidence_root, reviewer_role="security_reviewer",
        reviewer_id=packet["review_assignments"]["security_reviewer"], disposition="reviewed",
        rationale="Attempted competing correction.", trust_manifest_sha256=pin,
        receipt_id="review-security-fork", supersedes_receipt_sha256=old_receipt["receipt_sha256"])
    fork_path = _write(tmp_path, "reviews/security-fork.json", fork)
    fork_signature_path = _write(tmp_path, "reviews/security-fork.sig.json", sign_attestation(tmp_path / fork_path["reference"], private))
    fork_report = verify_attestation(tmp_path / fork_path["reference"], tmp_path / fork_signature_path["reference"],
        public, trust, pin, packet_path, evidence_root)
    with pytest.raises(ValueError, match="review_receipt_already_superseded"):
        append_governance_receipt(index, fork_report)
    history = [json.loads(line) for line in index.read_text().splitlines()]
    assert len(history) == 6 and history[1]["receipt_sha256"] == old_receipt["receipt_sha256"]
    assert history[-1]["subject"]["supersedes_receipt_sha256"] == old_receipt["receipt_sha256"]
    full = reconcile(packet_path, evidence_root, index, proofs)
    assert full["operator_review_completed"] is True
    assert full["changes_requested"] is False
    assert full["verified_reviewer_count"] == 5
    assert full["authorization_changed"] is False
    assert full["data_rights_verified"] is False
    assert full["audit_retention_gate_satisfied"] is False
    assert full["production_access_granted"] is False
    assert full["deployment_triggered"] is False
    roster={"schema":"aetherstack.provider-audit-oidc-review-roster/1","roster_id":"synthetic-roster",
        "issuer":"https://issuer.example","audience":"aetherstack-workbench",
        "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
        "bindings":[{"reviewer_role":role,"reviewer_id":packet["review_assignments"][role],
            "tenant_id":"tenant-synthetic","subject":"sub-"+role,"role_claim":"reviewer:"+role} for role in ROLES]}
    roster_path=tmp_path/"roster.json"; roster_path.write_text(json.dumps(roster)); os.chmod(roster_path,0o600)
    roster_sha=hashlib.sha256(roster_path.read_bytes()).hexdigest()
    identity_report = {"schema":"aetherstack.provider-audit-review-identity-bindings/1",
        "packet_sha256":full["packet_sha256"],"current_roster_sha256":roster_sha,
        "current_roster_issuer":"https://issuer.example","roster_digest_pin_matched":True,
        "roster_independently_controlled":False,"tenant_id":"tenant-synthetic",
        "identity_bindings":[{"packet_id":full["packet_id"],"packet_sha256":full["packet_sha256"],
            "receipt_id":item["receipt_id"],"receipt_sha256":item["receipt_sha256"],
            "reviewer_role":item["reviewer_role"],"reviewer_id":item["reviewer_id"],
            "tenant_id":"tenant-synthetic","actor_sub":"sub-"+item["reviewer_role"],
            "oidc_subject":"sub-"+item["reviewer_role"],"oidc_issuer":"https://issuer.example",
            "role_claim":"reviewer:"+item["reviewer_role"],"review_roster_sha256":roster_sha,
            "identity_authenticated":True,"current_roster_binding":True,
            "offline_receipt_bytes_verified":False,"authorization_changed":False,
            "production_access_granted":False,"audit_id":n+1}
            for n,item in enumerate(full["reviewer_attestations"])]}
    identity_path=tmp_path/"identity-bindings.json"
    identity_path.write_text(json.dumps(identity_report)); os.chmod(identity_path,0o600)
    custody_key=Ed25519PrivateKey.generate(); custody_private=tmp_path/"roster-custody-private.pem"; custody_public=tmp_path/"roster-custody-public.pem"
    custody_private.write_bytes(custody_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    custody_public.write_bytes(custody_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(custody_private,0o600); os.chmod(custody_public,0o600)
    custody_key_id=hashlib.sha256(custody_key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    custody_chain_path=tmp_path/"roster-provenance.json"
    custody_chain_path.write_text(json.dumps(create_provenance(roster_path,custody_private,"Synthetic Custodian")))
    custody_package,custody_package_sha=create_custody_package(custody_chain_path,custody_public,roster_path)
    custody_package_path=tmp_path/"roster-custody-package.json"
    custody_package_path.write_text(json.dumps(custody_package,sort_keys=True,separators=(",",":"))+"\n")
    linked=reconcile(packet_path,evidence_root,index,proofs,identity_path,roster_sha,
        roster_path=roster_path,roster_custody_package_path=custody_package_path,
        roster_custody_package_sha256=custody_package_sha)
    assert linked["oidc_identity_reconciled"] is True
    assert len(linked["oidc_identity_bindings"])==5
    assert linked["roster_pin_origin_independently_verified"] is False
    assert linked["roster_provenance_verified"] is True
    assert linked["roster_custody_chain_length"]==1
    assert linked["roster_custody_package_sha256"]==custody_package_sha
    drill_claims={"drill_id":"synthetic-restore-1","primary_custodian_id":"Custodian A",
        "witness_custodian_id":"Custodian B","source_backup_id":"synthetic-backup",
        "source_failure_domain":"synthetic-secondary","custody_package_sha256":custody_package_sha,
        "restored_package_sha256":custody_package_sha,"expected_roster_sha256":roster_sha,
        "restored_roster_sha256":roster_sha,"package_verification_passed":True,
        "offline_reconciliation_passed":True,"evidence":[{"evidence_id":"restore-log","sha256":"c"*64},
            {"evidence_id":"reconcile-output","sha256":"d"*64}],"discrepancies":[]}
    reconciliation_path=tmp_path/"reconciliation-for-drill.json"
    reconciliation_path.write_text(json.dumps(linked)); os.chmod(reconciliation_path,0o600)
    prepared_claims=prepare_drill_claims(drill_claims,custody_package_path,custody_package_sha,roster_path,reconciliation_path)
    assert prepared_claims["package_verification_passed"] is True and prepared_claims["offline_reconciliation_passed"] is True
    drill_path=tmp_path/"recovery-drill.json"; drill_path.write_text(json.dumps(create_drill(prepared_claims))); os.chmod(drill_path,0o600)
    custodian_keys=[]
    for label,signer_id,role in (("primary","Custodian A","primary_custodian"),("witness","Custodian B","witness_custodian")):
        key=Ed25519PrivateKey.generate(); private_path=tmp_path/f"{label}-drill-private.pem"; public_path=tmp_path/f"{label}-drill-public.pem"
        private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        public_der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        os.chmod(private_path,0o600); os.chmod(public_path,0o600)
        signature_path=tmp_path/f"{label}-drill-signature.json"
        signature_path.write_text(json.dumps(sign_drill(drill_path,private_path,signer_id=signer_id,signer_role=role)))
        custodian_keys.append((signature_path,public_path,hashlib.sha256(public_der).hexdigest()))
    linked_drill=reconcile(packet_path,evidence_root,index,proofs,identity_path,roster_sha,
        roster_path=roster_path,roster_custody_package_path=custody_package_path,
        roster_custody_package_sha256=custody_package_sha,recovery_drill_record_path=drill_path,
        recovery_primary_signature_path=custodian_keys[0][0],recovery_primary_public_key_path=custodian_keys[0][1],
        recovery_primary_key_sha256=custodian_keys[0][2],recovery_witness_signature_path=custodian_keys[1][0],
        recovery_witness_public_key_path=custodian_keys[1][1],recovery_witness_key_sha256=custodian_keys[1][2])
    assert linked_drill["recovery_drill_reconciled"] is True
    assert linked_drill["recovery_drill_passed"] is True
    assert linked_drill["recovery_drill_operator_observation_independently_verified"] is False
    drill_claims["custody_package_sha256"]="f"*64
    drill_path.write_text(json.dumps(create_drill(drill_claims)))
    for index_key,(signature_path,private_path,_) in enumerate(custodian_keys):
        label,signer_id,role=(("primary","Custodian A","primary_custodian"),("witness","Custodian B","witness_custodian"))[index_key]
        signature_path.write_text(json.dumps(sign_drill(drill_path,tmp_path/f"{label}-drill-private.pem",signer_id=signer_id,signer_role=role)))
    with pytest.raises(ValueError,match="recovery_drill_does_not_match_reconciled_custody_artifacts"):
        reconcile(packet_path,evidence_root,index,proofs,identity_path,roster_sha,
            roster_path=roster_path,roster_custody_package_path=custody_package_path,
            roster_custody_package_sha256=custody_package_sha,recovery_drill_record_path=drill_path,
            recovery_primary_signature_path=custodian_keys[0][0],recovery_primary_public_key_path=custodian_keys[0][1],
            recovery_primary_key_sha256=custodian_keys[0][2],recovery_witness_signature_path=custodian_keys[1][0],
            recovery_witness_public_key_path=custodian_keys[1][1],recovery_witness_key_sha256=custodian_keys[1][2])
    bad_report={**identity_report,"identity_bindings":identity_report["identity_bindings"][:-1]}
    identity_path.write_text(json.dumps(bad_report))
    assert reconcile(packet_path,evidence_root,index,proofs,identity_path,roster_sha)["oidc_identity_reconciled"] is False
    bad_report={**identity_report,"identity_bindings":[{**identity_report["identity_bindings"][0],"receipt_sha256":"0"*64},*identity_report["identity_bindings"][1:]]}
    identity_path.write_text(json.dumps(bad_report))
    with pytest.raises(ValueError,match="oidc_identity_binding_receipt_not_in_packet_history"):
        reconcile(packet_path,evidence_root,index,proofs,identity_path,roster_sha)
    root = Path(__file__).resolve().parents[3]
    command = [sys.executable, str(root / "scripts/reconcile_provider_audit_operator_reviews.py"),
        str(packet_path), "--evidence-root", str(evidence_root), "--index", str(index)]
    for receipt, signature, public, trust, pin in proofs:
        command.extend(["--attestation", str(receipt), str(signature), str(public), str(trust), pin])
    result = subprocess.run(command, cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["operator_review_completed"] is True


def test_reviewer_attestation_must_match_packet_and_pinned_identity(tmp_path):
    packet, _ = _complete_packet(tmp_path)
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(packet)); os.chmod(packet_path, 0o600)
    reviewer = packet["review_assignments"]["security_reviewer"]
    private, public, trust, pin = _reviewer_material(tmp_path, reviewer)
    with pytest.raises(ValueError, match="reviewer_identity_does_not_match_packet_assignment"):
        create_attestation(packet_path, tmp_path, reviewer_role="security_reviewer", reviewer_id="Impersonated Reviewer",
            disposition="reviewed", rationale="No.", trust_manifest_sha256=pin, receipt_id="bad-review")
    receipt = create_attestation(packet_path, tmp_path, reviewer_role="security_reviewer", reviewer_id=reviewer,
        disposition="reviewed", rationale="Reviewed synthetic evidence.", trust_manifest_sha256=pin, receipt_id="valid-review")
    receipt_path = _write(tmp_path, "review.json", receipt)
    signature_path = _write(tmp_path, "review.sig.json", sign_attestation(tmp_path / "review.json", private))
    packet_path.write_text(json.dumps({**packet, "packet_id": "substituted"})); os.chmod(packet_path, 0o600)
    with pytest.raises(ValueError, match="packet_digest_mismatch"):
        verify_attestation(tmp_path / "review.json", tmp_path / "review.sig.json", public, trust, pin, packet_path, tmp_path)


def test_review_attestation_cli_create_sign_verify_and_append(tmp_path):
    import subprocess, sys
    root = Path(__file__).resolve().parents[3]
    packet, _ = _complete_packet(tmp_path)
    packet_path = tmp_path / "cli-packet.json"
    packet_path.write_text(json.dumps(packet)); os.chmod(packet_path, 0o600)
    role = "security_reviewer"
    reviewer = packet["review_assignments"][role]
    private, public, trust, pin = _reviewer_material(tmp_path, reviewer)
    receipt_path = tmp_path / "cli-review.json"
    signature_path = tmp_path / "cli-review.signature.json"
    index = tmp_path / "cli-governance.jsonl"
    create = subprocess.run([sys.executable, str(root / "scripts/provider_audit_operator_review.py"), "create",
        str(packet_path), "--evidence-root", str(tmp_path), "--reviewer-role", role, "--reviewer-id", reviewer,
        "--disposition", "reviewed", "--rationale", "Reviewed the synthetic packet.",
        "--trust-manifest-sha256", pin, "--receipt-id", "cli-security-review", "--output", str(receipt_path)],
        cwd=root, capture_output=True, text=True)
    assert create.returncode == 0, create.stdout + create.stderr
    sign = subprocess.run([sys.executable, str(root / "scripts/provider_audit_operator_review.py"), "sign",
        str(receipt_path), "--private-key", str(private), "--output", str(signature_path)],
        cwd=root, capture_output=True, text=True)
    assert sign.returncode == 0, sign.stdout + sign.stderr
    common = ["--signature", str(signature_path), "--public-key", str(public), "--trust-manifest", str(trust),
        "--trust-manifest-sha256", pin, "--operator-review-packet", str(packet_path),
        "--operator-review-evidence-root", str(tmp_path)]
    verify = subprocess.run([sys.executable, str(root / "scripts/verify_external_governance_receipt.py"),
        str(receipt_path), *common], cwd=root, capture_output=True, text=True)
    assert verify.returncode == 0, verify.stdout + verify.stderr
    indexed = subprocess.run([sys.executable, str(root / "scripts/index_external_governance_receipt.py"),
        str(receipt_path), str(index), *common], cwd=root, capture_output=True, text=True)
    assert indexed.returncode == 0, indexed.stdout + indexed.stderr
    assert json.loads(indexed.stdout)["authorization_changed"] is False
