import hashlib, json
from datetime import datetime, timedelta, timezone
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.operator_key_revocation_head_anchor_provider_review_evidence_manifest import create_manifest, verify_manifest
from scripts.source_evidence_contract import build_receipt
from scripts.source_evidence_rights_decision import create_decision, sign_decision
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.source_evidence_capture_attestation import create_attestation, sign_attestation

CLAIMS={"provider_identity":("provider_identity_reference","provider_identity_evidence_sha256","provider_identity_source_receipt_sha256","provider_identity_capture_attestation_sha256"),"persistence":("persistence_evidence_reference","persistence_evidence_sha256","persistence_source_receipt_sha256","persistence_capture_attestation_sha256"),"anti_rollback":("anti_rollback_evidence_reference","anti_rollback_evidence_sha256","anti_rollback_source_receipt_sha256","anti_rollback_capture_attestation_sha256"),"recovery_drill":("recovery_drill_reference","recovery_drill_evidence_sha256","recovery_drill_source_receipt_sha256","recovery_drill_capture_attestation_sha256")}

def _source_receipt(claim, reference, content):
    metadata={"evidence_id":claim,"source_reference":reference,"source_class":"synthetic","retrieved_at":"2026-12-06T00:00:00Z","retrieved_by":"synthetic fixture","retrieval_method":"synthetic_fixture","inspection_scope":"complete_source_read","data_rights":{"status":"not_applicable_synthetic","authorized_uses":["synthetic_validation"],"basis_reference":None,"decision_owner":None,"decided_at":None,"authority_sha256":None}}
    return build_receipt(metadata=metadata,content=content)

def test_provider_review_evidence_manifest_pins_files_and_source_receipts(tmp_path):
    root=tmp_path/"package"; root.mkdir(); files={}; receipts={}; review={"receipt_sha256":"a"*64}
    for claim,(ref_key,digest_key,receipt_key,capture_key) in CLAIMS.items():
        reference=f"synthetic://{claim}"; content=(claim+" evidence fixture").encode()
        path=root/f"{claim}.json"; path.write_bytes(content); files[claim]=path
        review[ref_key]=reference; review[digest_key]=hashlib.sha256(content).hexdigest()
        receipt=_source_receipt(claim,reference,content); review[receipt_key]=receipt["receipt_sha256"]
        receipt_path=root/f"{claim}-source-receipt.json"; receipt_path.write_text(json.dumps(receipt)); receipts[claim]=receipt_path
    review_path=tmp_path/"review.json"; review_path.write_text(json.dumps(review))
    manifest=create_manifest(review_path,root,files,receipts); manifest_path=tmp_path/"manifest.json"; manifest_path.write_text(json.dumps(manifest))
    result=verify_manifest(manifest_path,root,review)
    assert result["verified_evidence_count"]==4 and result["all_content_digests_match"] is True
    assert result["source_receipts_verified"] is True and result["source_authenticity_independently_verified"] is False
    assert result["data_rights_cryptographically_verified"] is False and result["evidence_semantics_independently_verified"] is False
    saved_receipt=receipts["persistence"].read_bytes()
    replacement=json.loads(saved_receipt); replacement["retrieved_by"]="different capture identity"
    replacement["receipt_sha256"]=canonical_digest({k:v for k,v in replacement.items() if k!="receipt_sha256"})
    receipts["persistence"].write_text(json.dumps(replacement))
    with pytest.raises(ValueError,match="provider_review_source_receipt_digest_mismatch"): verify_manifest(manifest_path,root,review)
    receipts["persistence"].write_bytes(saved_receipt)
    (root/"persistence.json").write_text("changed after review")
    with pytest.raises(ValueError,match="content_digest_mismatch"):
        verify_manifest(manifest_path,root,review)

def test_provider_review_evidence_manifest_rejects_symlink_and_escape(tmp_path):
    root=tmp_path/"package"; root.mkdir(); outside=tmp_path/"outside.json"; outside.write_text("data")
    review={"receipt_sha256":"b"*64}; files={}; receipts={}
    for claim,(ref,digest,receipt_key,capture_key) in CLAIMS.items():
        reference=f"synthetic://{claim}"; content=outside.read_bytes()
        review[ref]=reference; review[digest]=hashlib.sha256(content).hexdigest()
        f=root/f"{claim}.json"; f.write_bytes(content); files[claim]=f
        receipt=_source_receipt(claim,reference,content); review[receipt_key]=receipt["receipt_sha256"]
        rp=root/f"{claim}-receipt.json"; rp.write_text(json.dumps(receipt)); receipts[claim]=rp
    review_path=tmp_path/"review.json"; review_path.write_text(json.dumps(review))
    files["persistence"].unlink(); files["persistence"].symlink_to(outside)
    with pytest.raises(ValueError,match="symlink_rejected"): create_manifest(review_path,root,files,receipts)
    files["persistence"]=outside
    with pytest.raises(ValueError,match="outside_package_root"): create_manifest(review_path,root,files,receipts)

def test_non_synthetic_provider_evidence_requires_signed_rights_bundle(tmp_path):
    root=tmp_path/"package"; root.mkdir(); files={}; receipts={}; review={"receipt_sha256":"c"*64}
    for claim,(ref_key,digest_key,receipt_key,capture_key) in CLAIMS.items():
        reference=f"https://evidence.example/{claim}"; content=(claim+" evidence").encode()
        path=root/f"{claim}.json"; path.write_bytes(content); files[claim]=path
        review[ref_key]=reference; review[digest_key]=hashlib.sha256(content).hexdigest()
        synthetic=claim!="persistence"
        metadata={"evidence_id":claim,"source_reference":reference,
            "source_class":"synthetic" if synthetic else "public",
            "retrieved_at":"2026-12-06T00:00:00Z","retrieved_by":"fixture",
            "retrieval_method":"synthetic_fixture" if synthetic else "manual_export",
            "inspection_scope":"complete_source_read",
            "data_rights":{"status":"not_applicable_synthetic","authorized_uses":["synthetic_validation"],"basis_reference":None,"decision_owner":None,"decided_at":None,"authority_sha256":None} if synthetic else {"status":"pending","authorized_uses":[],"basis_reference":None,"decision_owner":None,"decided_at":None,"authority_sha256":None}}
        receipt=build_receipt(metadata=metadata,content=content); review[receipt_key]=receipt["receipt_sha256"]
        receipt_path=root/f"{claim}-source-receipt.json"; receipt_path.write_text(json.dumps(receipt)); receipts[claim]=receipt_path
    review_path=tmp_path/"review.json"; review_path.write_text(json.dumps(review))
    manifest=create_manifest(review_path,root,files,receipts); manifest_path=tmp_path/"manifest.json"; manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match="source_capture_attestation_required"):
        verify_manifest(manifest_path,root,review)

def test_source_rights_bundle_verifies_exact_scoped_decisions(tmp_path):
    now=datetime.now(timezone.utc); root=tmp_path/"package"; root.mkdir()
    key=Ed25519PrivateKey.generate(); private=root/"rights-private.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public=root/"rights-public.pem"; public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id=hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    start=(now-timedelta(minutes=1)).isoformat().replace("+00:00","Z"); end=(now+timedelta(hours=1)).isoformat().replace("+00:00","Z")
    trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"test-source-rights-policy","issued_at":start,"expires_at":end,"keys":[{"key_id":key_id,"owner":"evidence rights authority","allowed_artifacts":["source_evidence_rights_decision"],"valid_from":start,"valid_until":end,"revoked":False}]}
    trust_path=root/"rights-trust.json"; trust_path.write_text(json.dumps(trust)); trust_sha=hashlib.sha256(trust_path.read_bytes()).hexdigest()
    capture_key=Ed25519PrivateKey.generate(); capture_private=root/"capture-private.pem"
    capture_private.write_bytes(capture_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    capture_public=root/"capture-public.pem"; capture_public.write_bytes(capture_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    capture_key_id=hashlib.sha256(capture_key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    capture_trust={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"test-capture-policy","issued_at":start,"expires_at":end,"keys":[{"key_id":capture_key_id,"owner":"synthetic test capture","allowed_artifacts":["source_evidence_capture_attestation"],"valid_from":start,"valid_until":end,"revoked":False}]}
    capture_trust_path=root/"capture-trust.json"; capture_trust_path.write_text(json.dumps(capture_trust)); capture_trust_sha=hashlib.sha256(capture_trust_path.read_bytes()).hexdigest()
    files={}; receipts={}; rights={}; captures={}; review={"receipt_sha256":"d"*64}
    for claim,(ref_key,digest_key,receipt_key,capture_key) in CLAIMS.items():
        reference=f"https://evidence.example/{claim}"; content=(claim+" evidence").encode(); path=root/f"{claim}.json"; path.write_bytes(content); files[claim]=path
        review[ref_key]=reference; review[digest_key]=hashlib.sha256(content).hexdigest()
        metadata={"evidence_id":claim,"source_reference":reference,"source_class":"public","retrieved_at":now.isoformat().replace("+00:00","Z"),"retrieved_by":"synthetic test capture","retrieval_method":"manual_export","inspection_scope":"complete_source_read","data_rights":{"status":"pending","authorized_uses":[],"basis_reference":None,"decision_owner":None,"decided_at":None,"authority_sha256":None}}
        receipt=build_receipt(metadata=metadata,content=content,now=now); review[receipt_key]=receipt["receipt_sha256"]; receipt_path=root/f"{claim}-receipt.json"; receipt_path.write_text(json.dumps(receipt)); receipts[claim]=receipt_path
        attestation=create_attestation(source_receipt=receipt,attestation_id=f"capture-{claim}",retrieved_by="synthetic test capture",capture_system_id="fixture-adapter",signer_trust_manifest_sha256=capture_trust_sha,now=now)
        review[capture_key]=attestation["attestation_sha256"]
        attestation_path=root/f"{claim}-capture.json"; attestation_path.write_text(json.dumps(attestation)); capture_signature_path=root/f"{claim}-capture-signature.json"; capture_signature_path.write_text(json.dumps(sign_attestation(attestation_path=attestation_path,private_key_path=capture_private)))
        captures[claim]={"attestation":attestation_path,"signature":capture_signature_path,"public_key":capture_public}
        decision=create_decision(decision_id=f"rights-{claim}",decision_owner="evidence rights authority",basis_reference="policy://evaluation",source_evidence_receipt_sha256=receipt["receipt_sha256"],content_sha256=receipt["content_sha256"],requested_use="public_evaluation",decision="denied" if claim=="recovery_drill" else "permitted",valid_for_seconds=1800,now=now)
        decision_path=root/f"{claim}-rights.json"; decision_path.write_text(json.dumps(decision)); signature_path=root/f"{claim}-rights-signature.json"; signature_path.write_text(json.dumps(sign_decision(decision_path=decision_path,private_key_path=private)))
        rights[claim]={"decision":decision_path,"signature":signature_path,"public_key":public}
    review_path=tmp_path/"review.json"; review_path.write_text(json.dumps(review)); manifest=create_manifest(review_path,root,files,receipts,rights,captures); manifest_path=tmp_path/"manifest.json"; manifest_path.write_text(json.dumps(manifest))
    # A private captured source must not verify when tenant identity inputs and
    # the signed active revocation registry are absent.
    persistence_receipt_path=receipts["persistence"]
    saved_persistence_receipt=persistence_receipt_path.read_bytes()
    saved_capture_attestation=captures["persistence"]["attestation"].read_bytes()
    saved_capture_signature=captures["persistence"]["signature"].read_bytes()
    decision_path=rights["persistence"]["decision"]
    saved_decision=decision_path.read_bytes(); saved_decision_signature=rights["persistence"]["signature"].read_bytes()
    persistence_content=files["persistence"].read_bytes()
    private_receipt=build_receipt(metadata={"evidence_id":"persistence-private",
        "source_reference":review["persistence_evidence_reference"],"source_class":"private",
        "retrieved_at":now.isoformat().replace("+00:00","Z"),"retrieved_by":"synthetic test capture",
        "retrieval_method":"authenticated_adapter","inspection_scope":"complete_source_read",
        "data_rights":{"status":"pending","authorized_uses":[],"basis_reference":None,
            "decision_owner":None,"decided_at":None,"authority_sha256":None}},content=persistence_content,now=now)
    persistence_receipt_path.write_text(json.dumps(private_receipt))
    review["persistence_source_receipt_sha256"]=private_receipt["receipt_sha256"]
    private_capture=create_attestation(source_receipt=private_receipt,attestation_id="private-capture",
        retrieved_by="synthetic test capture",capture_system_id="fixture-adapter",
        signer_trust_manifest_sha256=capture_trust_sha,now=now)
    capture_path=captures["persistence"]["attestation"]; capture_path.write_text(json.dumps(private_capture))
    captures["persistence"]["signature"].write_text(json.dumps(sign_attestation(
        attestation_path=capture_path,private_key_path=capture_private)))
    review["persistence_capture_attestation_sha256"]=private_capture["attestation_sha256"]
    private_decision=create_decision(decision_id="rights-persistence-private",decision_owner="evidence rights authority",
        basis_reference="policy://private-evaluation",source_evidence_receipt_sha256=private_receipt["receipt_sha256"],
        content_sha256=private_receipt["content_sha256"],requested_use="private_workload",decision="permitted",
        valid_for_seconds=1800,now=now)
    decision_path.write_text(json.dumps(private_decision))
    rights["persistence"]["signature"].write_text(json.dumps(sign_decision(
        decision_path=decision_path,private_key_path=private)))
    review_path.write_text(json.dumps(review))
    private_manifest=create_manifest(review_path,root,files,receipts,rights,captures)
    manifest_path.write_text(json.dumps(private_manifest))
    with pytest.raises(ValueError,match="provider_review_private_capture_requires_tenant_identity_binding"):
        verify_manifest(manifest_path,root,review,trust_path,trust_sha,capture_trust_path,capture_trust_sha)
    persistence_receipt_path.write_bytes(saved_persistence_receipt)
    captures["persistence"]["attestation"].write_bytes(saved_capture_attestation)
    captures["persistence"]["signature"].write_bytes(saved_capture_signature)
    decision_path.write_bytes(saved_decision); rights["persistence"]["signature"].write_bytes(saved_decision_signature)
    review["persistence_source_receipt_sha256"]=json.loads(saved_persistence_receipt)["receipt_sha256"]
    review["persistence_capture_attestation_sha256"]=json.loads(saved_capture_attestation)["attestation_sha256"]
    review_path.write_text(json.dumps(review))
    manifest=create_manifest(review_path,root,files,receipts,rights,captures); manifest_path.write_text(json.dumps(manifest))
    result=verify_manifest(manifest_path,root,review,trust_path,trust_sha,capture_trust_path,capture_trust_sha)
    assert result["rights_decisions_verified_count"]==4 and result["data_rights_cryptographically_verified"] is True
    assert result["rights_permitted_decisions_count"]==3 and result["rights_denied_decisions_count"]==1
    assert result["source_capture_attestations_verified_count"]==4
    saved=rights["persistence"]["signature"].read_bytes(); rights["persistence"]["signature"].write_text("{}")
    with pytest.raises(ValueError): verify_manifest(manifest_path,root,review,trust_path,trust_sha)
    rights["persistence"]["signature"].write_bytes(saved)
