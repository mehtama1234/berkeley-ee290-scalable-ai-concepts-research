import hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from scripts.signer_rotation_lifecycle_artifact import create_snapshot
from scripts.signer_rotation_review_acknowledgement import create_acknowledgement, sign_acknowledgement
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.index_external_governance_receipt import append_governance_receipt
from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile


def _lifecycle():
 return {"schema":"aetherstack.signer-rotation-lifecycle-review/1",
   "generations":[{"manifest_id":"policy-v1","sha256":"1"*64,"expires_at":"2098-01-01T00:00:00Z"},
                  {"manifest_id":"policy-v2","sha256":"2"*64,"expires_at":"2098-01-01T00:00:00Z"}],
   "keys":[],"lineage_findings":[],"all_generation_pin_provenance_authenticated":False,
   "rotation_approval_authenticated":False,"policy_activation_observed":False,"production_key_custody_ready":False,
   "production_access_granted":False,"authorization_changed":False}
def _ack(tmp_path,snapshot,private,private_path,trust,pin,public_path,receipt_id,disposition,sequence=1,supersedes=None,decision="accept",expires_at=None,now=None):
 receipt=create_acknowledgement(snapshot,receipt_id,"Rotation Reviewer",disposition,"Bound to exact snapshot.",pin,
   sequence=sequence,supersedes_receipt_sha256=supersedes,decision=decision,expires_at=expires_at,now=now)
 path=tmp_path/(receipt_id+".json"); path.write_text(json.dumps(receipt))
 signature_path=tmp_path/(receipt_id+".signature.json"); signature_path.write_text(json.dumps(sign_acknowledgement(path,private_path)))
 verified=verify_receipt(path,signature_path,public_path,trust,pin,lifecycle_snapshot_path=snapshot)
 return (path,signature_path,public_path,trust,pin,snapshot),verified

def _fixture(tmp_path,include_signer=False):
 lifecycle=_lifecycle()
 old=tmp_path/"lifecycle-v1.json"; old.write_text(json.dumps(create_snapshot(lifecycle,captured_at="2026-12-06T00:00:00Z")))
 current=tmp_path/"lifecycle-v2.json"; current.write_text(json.dumps(create_snapshot(lifecycle,captured_at="2026-12-06T00:00:01Z")))
 private=Ed25519PrivateKey.generate(); private_path=tmp_path/"reviewer-private.pem"
 private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
 public_path=tmp_path/"reviewer-public.pem"; public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
 der=private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
 policy={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"review-policy","issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":[{"key_id":hashlib.sha256(der).hexdigest(),"owner":"Rotation Reviewer","allowed_artifacts":["signer_rotation_review_acknowledgement"],"valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
 policy_bytes=validate_and_canonicalize(json.dumps(policy).encode()); trust=tmp_path/"review-policy.json"; trust.write_bytes(policy_bytes); pin=hashlib.sha256(policy_bytes).hexdigest()
 old_proof,old_report=_ack(tmp_path,old,private,private_path,trust,pin,public_path,"ack-old","changes_requested")
 new_proof,new_report=_ack(tmp_path,current,private,private_path,trust,pin,public_path,"ack-current","reviewed",
   sequence=2,supersedes=old_report["receipt_sha256"])
 index=tmp_path/"governance-events.jsonl"
 append_governance_receipt(index,old_report); append_governance_receipt(index,new_report)
 if include_signer: return current,old,index,old_proof,new_proof,private,private_path
 return current,old,index,old_proof,new_proof


def test_reconciliation_finds_current_ack_and_marks_older_snapshot_ack_stale(tmp_path):
 current,old,index,old_proof,new_proof=_fixture(tmp_path)
 report=reconcile(current,index,[old_proof,new_proof])
 assert report["current_snapshot_acknowledged"] is True
 assert report["current_acknowledgement_status"]=="accepted_current"
 assert report["current_acknowledgement"]["disposition"]=="reviewed"
 assert report["current_acknowledgement"]["review_sequence"]==2
 assert len(report["stale_acknowledgements"])==1
 assert report["stale_acknowledgements"][0]["snapshot_sha256"]!=report["latest_snapshot_sha256"]
 assert report["unverified_indexed_acknowledgements"]==[]
 assert report["all_indexed_acknowledgements_verified"] is True
 assert report["policy_activation_observed"] is False and report["production_access_granted"] is False


def test_missing_proofs_are_unverified_and_new_snapshot_makes_prior_ack_stale(tmp_path):
 current,old,index,old_proof,new_proof=_fixture(tmp_path)
 report=reconcile(current,index)
 assert report["current_snapshot_acknowledged"] is False
 assert report["current_acknowledgement_status"]=="latest_proof_unavailable"
 assert len(report["unverified_indexed_acknowledgements"])==2
 newer=tmp_path/"lifecycle-v3.json"
 newer.write_text(json.dumps(create_snapshot(_lifecycle(),captured_at="2026-12-06T00:00:02Z")))
 report=reconcile(newer,index,[old_proof,new_proof])
 assert report["current_snapshot_acknowledged"] is False
 assert len(report["stale_acknowledgements"])==2


def test_reconciliation_rejects_unindexed_proofs_and_tampered_index(tmp_path):
 current,old,index,old_proof,new_proof=_fixture(tmp_path)
 private=Ed25519PrivateKey.generate(); private_path=tmp_path/"new-private.pem"
 private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
 public_path=tmp_path/"new-public.pem"; public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
 der=private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
 policy={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"new-review-policy","issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":[{"key_id":hashlib.sha256(der).hexdigest(),"owner":"Rotation Reviewer","allowed_artifacts":["signer_rotation_review_acknowledgement"],"valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
 policy_raw=validate_and_canonicalize(json.dumps(policy).encode()); trust=tmp_path/"new-policy.json"; trust.write_bytes(policy_raw)
 receipt=create_acknowledgement(current,"not-indexed","Rotation Reviewer","reviewed","Not in the index.",hashlib.sha256(policy_raw).hexdigest())
 receipt_path=tmp_path/"not-indexed.json"; receipt_path.write_text(json.dumps(receipt))
 signature_path=tmp_path/"not-indexed.signature.json"; signature_path.write_text(json.dumps(sign_acknowledgement(receipt_path,private_path)))
 unindexed_proof=(receipt_path,signature_path,public_path,trust,hashlib.sha256(policy_raw).hexdigest(),current)
 with pytest.raises(ValueError,match="not_present_in_governance_index"):
  reconcile(current,index,[unindexed_proof])
 raw=index.read_bytes(); index.write_bytes(raw.replace(b"changes_requested",b"reviewed        "))
 with pytest.raises(ValueError,match="hash_chain_invalid"):
  reconcile(current,index,[old_proof,new_proof])


def test_revoke_supersedes_current_review_and_forks_are_rejected(tmp_path):
 current,old,index,old_proof,current_proof,private,private_path=_fixture(tmp_path,include_signer=True)
 current_receipt=json.loads(current_proof[0].read_text())
 # A stale predecessor cannot create a branch from the already-indexed current head.
 fork_proof,fork_report=_ack(tmp_path,current,private,private_path,
     current_proof[3],current_proof[4],current_proof[2],"ack-fork","reviewed",
     sequence=3,supersedes="f"*64)
 with pytest.raises(ValueError,match="must_supersede_current_indexed_head"):
  append_governance_receipt(index,fork_report)
 revoke_proof,revoke_report=_ack(tmp_path,current,private,private_path,
     current_proof[3],current_proof[4],current_proof[2],"ack-revoke","changes_requested",
     sequence=3,supersedes=current_receipt["receipt_sha256"],decision="revoke")
 append_governance_receipt(index,revoke_report)
 report=reconcile(current,index,[old_proof,current_proof,revoke_proof])
 assert report["current_snapshot_acknowledged"] is False
 assert report["current_acknowledgement_status"]=="revoked"
 assert report["current_acknowledgement"]["decision"]=="revoke"
 assert report["policy_activation_observed"] is False


def test_expired_acknowledgement_cannot_be_current_even_for_latest_snapshot(tmp_path):
 current,old,index,old_proof,current_proof,private,private_path=_fixture(tmp_path,include_signer=True)
 current_receipt=json.loads(current_proof[0].read_text())
 expired_proof,expired_report=_ack(tmp_path,current,private,private_path,current_proof[3],current_proof[4],
     current_proof[2],"ack-expired","reviewed",sequence=3,
     supersedes=current_receipt["receipt_sha256"],expires_at="2025-01-02T00:00:00Z",
     now=datetime(2025,1,1,tzinfo=timezone.utc))
 append_governance_receipt(index,expired_report)
 report=reconcile(current,index,[old_proof,current_proof,expired_proof])
 assert report["current_snapshot_acknowledged"] is False
 assert report["current_acknowledgement_status"]=="expired"
 assert report["current_acknowledgement"]["acknowledgement_current"] is False
