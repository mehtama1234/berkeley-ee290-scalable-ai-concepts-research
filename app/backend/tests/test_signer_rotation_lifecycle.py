import hashlib, json, sys
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from scripts.review_signer_rotation_lifecycle import lifecycle_report
from scripts.signer_rotation_lifecycle_artifact import create_snapshot, verify_snapshot
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize


def _kid(private):
    der=private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()
def _entry(key_id,owner,revoked=False,until="2099-01-01T00:00:00Z"):
    return {"key_id":key_id,"owner":owner,"allowed_artifacts":["decision_review_registry_checkpoint"],
        "valid_from":"2020-01-01T00:00:00Z","valid_until":until,"revoked":revoked}
def _manifest(path,name,issue,keys):
    value={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":name,
        "issued_at":issue,"expires_at":"2098-01-01T00:00:00Z","keys":keys}
    raw=validate_and_canonicalize(json.dumps(value).encode()); path.write_bytes(raw)
    return path,hashlib.sha256(raw).hexdigest()


def test_lifecycle_review_classifies_generations_and_authenticated_recovery_coverage(tmp_path):
    old=Ed25519PrivateKey.generate(); successor=Ed25519PrivateKey.generate(); expired=Ed25519PrivateKey.generate()
    old_id,successor_id,expired_id=map(_kid,(old,successor,expired))
    p1=_manifest(tmp_path/"g1.json","policy-v1","2020-01-01T00:00:00Z",[_entry(old_id,"Old Signer")])
    p2=_manifest(tmp_path/"g2.json","policy-v2","2021-01-01T00:00:00Z",[_entry(old_id,"Old Signer",True),_entry(successor_id,"Successor")])
    p3=_manifest(tmp_path/"g3.json","policy-v3","2022-01-01T00:00:00Z",[
        _entry(old_id,"Old Signer",True),_entry(successor_id,"Successor"),_entry(expired_id,"Expired Signer",until="2022-01-01T00:00:00Z")])
    recipient=X25519PrivateKey.generate(); recipient_id=_kid(recipient)
    custody=[{"valid_receipt":True,"receipt_type":"operator_key_custody_attestation","receipt_id":"custody-successor",
        "key_id":successor_id,"key_owner_id":"Successor","key_algorithm":"Ed25519"},
        {"valid_receipt":True,"receipt_type":"operator_key_custody_attestation","receipt_id":"custody-recipient",
        "key_id":recipient_id,"key_owner_id":"Recovery Owner","key_algorithm":"X25519"}]
    drills=[{"valid_receipt":True,"receipt_type":"recovery_recipient_restore_drill","receipt_id":"drill-successor","recipient_key_id":successor_id},
        {"valid_receipt":True,"receipt_type":"recovery_recipient_restore_drill","receipt_id":"drill-recipient","recipient_key_id":recipient_id}]
    report=lifecycle_report([p1,p2,p3],custody,drills,now=datetime(2026,12,6,tzinfo=timezone.utc))
    rows={row["key_id"]:row for row in report["keys"]}
    assert rows[old_id]["rotation_state"]=="revoked"
    assert rows[successor_id]["rotation_state"]=="current"
    assert rows[successor_id]["generation_states"]==["removed","active","active"]
    assert rows[successor_id]["generation_rotation_states"]==["removed","successor","current"]
    assert rows[successor_id]["custody_attestation_authenticated"] is True
    assert rows[successor_id]["recovery_covered"] is True
    assert rows[expired_id]["rotation_state"]=="expired"
    assert rows[recipient_id]["rotation_state"]=="external_recovery_recipient"
    assert rows[recipient_id]["recovery_covered"] is True
    assert report["all_generation_pin_provenance_authenticated"] is False
    assert report["rotation_approval_authenticated"] is False
    assert report["policy_activation_observed"] is False
    assert report["production_access_granted"] is False


def test_lifecycle_review_rejects_wrong_pins_and_unverified_claim_inputs(tmp_path):
    key=Ed25519PrivateKey.generate(); key_id=_kid(key)
    first=_manifest(tmp_path/"first.json","policy-a","2020-01-01T00:00:00Z",[_entry(key_id,"Owner")])
    second=_manifest(tmp_path/"second.json","policy-b","2021-01-01T00:00:00Z",[_entry(key_id,"Owner")])
    with pytest.raises(ValueError,match="manifest_pin_mismatch"):
        lifecycle_report([first,(second[0],"0"*64)])
    with pytest.raises(ValueError,match="must_be_verified_receipt"):
        lifecycle_report([first,second],[{"receipt_type":"operator_key_custody_attestation","key_id":key_id}])


def test_lifecycle_cli_emits_read_only_json_for_pinned_generations(tmp_path):
    key=Ed25519PrivateKey.generate(); key_id=_kid(key)
    first=_manifest(tmp_path/"cli-first.json","cli-v1","2020-01-01T00:00:00Z",[_entry(key_id,"CLI Owner")])
    second=_manifest(tmp_path/"cli-second.json","cli-v2","2021-01-01T00:00:00Z",[_entry(key_id,"CLI Owner")])
    result=subprocess.run([sys.executable,str(ROOT/"scripts/review_signer_rotation_lifecycle.py"),
        "--generation",str(first[0]),first[1],"--generation",str(second[0]),second[1]],
        cwd=ROOT,capture_output=True,text=True,check=False)
    assert result.returncode==0,result.stderr+result.stdout
    report=json.loads(result.stdout)
    assert report["keys"][0]["rotation_state"]=="current"
    assert report["rotation_approval_authenticated"] is False
    assert report["policy_activation_observed"] is False
    assert report["production_access_granted"] is False
    first_snapshot=tmp_path/"lifecycle-review-v1.json"
    published=subprocess.run([sys.executable,str(ROOT/"scripts/review_signer_rotation_lifecycle.py"),
        "--generation",str(first[0]),first[1],"--generation",str(second[0]),second[1],"--output",str(first_snapshot)],
        cwd=ROOT,capture_output=True,text=True,check=False)
    assert published.returncode==0,published.stderr+published.stdout
    first_summary=json.loads(published.stdout)
    assert first_snapshot.stat().st_mode&0o777==0o600
    assert first_summary["previous_snapshot_sha256"] is None
    current_snapshot=tmp_path/"lifecycle-review-v2.json"
    compared=subprocess.run([sys.executable,str(ROOT/"scripts/review_signer_rotation_lifecycle.py"),
        "--generation",str(first[0]),first[1],"--generation",str(second[0]),second[1],"--output",str(current_snapshot),
        "--previous-review",str(first_snapshot)],cwd=ROOT,capture_output=True,text=True,check=False)
    assert compared.returncode==0,compared.stderr+compared.stdout
    second_summary=json.loads(compared.stdout)
    assert second_summary["previous_snapshot_sha256"]==first_summary["snapshot_sha256"]
    assert second_summary["comparison"]["human_review_required"] is True
    assert second_summary["comparison"]["policy_activation_changed"] is False
    verified=subprocess.run([sys.executable,str(ROOT/"scripts/verify_signer_rotation_lifecycle_snapshot.py"),str(current_snapshot)],
        cwd=ROOT,capture_output=True,text=True,check=False)
    assert verified.returncode==0,verified.stderr+verified.stdout
    assert json.loads(verified.stdout)["valid_snapshot"] is True
    altered=json.loads(current_snapshot.read_text()); altered["lifecycle_review"]["keys"][0]["owner"]="tampered"
    current_snapshot.write_text(json.dumps(altered))
    with pytest.raises(ValueError,match="digest_mismatch"):
        verify_snapshot(current_snapshot)


def test_executor_rotation_approvals_are_append_only_across_lifecycle_snapshots(tmp_path):
    key=Ed25519PrivateKey.generate(); key_id=_kid(key)
    first=_manifest(tmp_path/"append-v1.json","append-v1","2020-01-01T00:00:00Z",[_entry(key_id,"Owner")])
    second=_manifest(tmp_path/"append-v2.json","append-v2","2021-01-01T00:00:00Z",[_entry(key_id,"Owner")])
    base=lifecycle_report([first,second])
    previous=create_snapshot(base,captured_at="2026-12-06T00:00:00Z")
    approval={
        "rotation_id":"rotation-append-1", "trial_input_manifest_sha256":"1"*64,
        "approval_sha256":"2"*64, "trust_manifest_sha256":second[1],
        "trust_generation_index":1, "previous_key_id":"3"*64,
        "previous_key_pem_sha256":"4"*64, "successor_key_id":"5"*64,
        "successor_key_pem_sha256":"6"*64, "effective_at":"2026-12-01T00:00:00Z",
        "old_key_disposition":"revoked", "approval_signature_verified":True,
        "old_key_policy_state_verified":True, "production_access_granted":False,
        "authorization_changed":False,
    }
    current_report={**base,"executor_key_rotation_approvals":[approval]}
    previous_path=tmp_path/"lifecycle-v1.json"
    previous_path.write_text(json.dumps(previous),encoding="utf-8")
    current=create_snapshot(current_report,previous_path,captured_at="2026-12-06T00:00:01Z")
    assert current["comparison"]["added_executor_rotation_approvals"]==["rotation-append-1"]
    current_path=tmp_path/"lifecycle-v2.json"
    current_path.write_text(json.dumps(current),encoding="utf-8")
    with pytest.raises(ValueError,match="cannot_remove_prior_approvals"):
        create_snapshot(base,current_path,captured_at="2026-12-06T00:00:02Z")
    rewritten={**approval,"approval_sha256":"7"*64}
    with pytest.raises(ValueError,match="cannot_rewrite_prior_approvals"):
        create_snapshot({**base,"executor_key_rotation_approvals":[rewritten]},current_path,
                        captured_at="2026-12-06T00:00:03Z")
