import hashlib, json, os
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.provider_audit_roster_recovery_drill import create_drill, sign_drill, verify_drill, main
import scripts.provider_audit_roster_recovery_drill as drill_module

def _key(root,name):
    key=Ed25519PrivateKey.generate(); private=root/f"{name}-private.pem"; public=root/f"{name}-public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private,0o600); os.chmod(public,0o600)
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return private,public,hashlib.sha256(der).hexdigest()

def _claims():
    a="a"*64; b="b"*64
    return {"drill_id":"restore-check-001","primary_custodian_id":"custodian-primary",
      "witness_custodian_id":"custodian-witness","source_backup_id":"backup-set-14",
      "source_failure_domain":"secondary-region-vault","custody_package_sha256":a,
      "restored_package_sha256":a,"expected_roster_sha256":b,"restored_roster_sha256":b,
      "package_verification_passed":True,"offline_reconciliation_passed":True,
      "evidence":[{"evidence_id":"restore-log","sha256":"c"*64},
        {"evidence_id":"reconcile-output","sha256":"d"*64}],"discrepancies":[]}

def test_two_distinct_custodians_sign_recovery_drill(tmp_path):
    record=create_drill(_claims()); record_path=tmp_path/"drill.json"; record_path.write_text(json.dumps(record))
    primary_private,primary_public,primary_pin=_key(tmp_path,"primary")
    witness_private,witness_public,witness_pin=_key(tmp_path,"witness")
    primary_sig=sign_drill(record_path,primary_private,signer_id="custodian-primary",signer_role="primary_custodian")
    witness_sig=sign_drill(record_path,witness_private,signer_id="custodian-witness",signer_role="witness_custodian")
    primary_sig_path=tmp_path/"primary.sig.json"; witness_sig_path=tmp_path/"witness.sig.json"
    primary_sig_path.write_text(json.dumps(primary_sig)); witness_sig_path.write_text(json.dumps(witness_sig))
    report=verify_drill(record_path,[(primary_sig_path,primary_public,primary_pin),
      (witness_sig_path,witness_public,witness_pin)],expected_roles=("primary_custodian","witness_custodian"))
    assert report["signature_claims_verified"] is True
    assert report["result"]=="passed"
    assert report["operator_observation_independently_verified"] is False
    assert report["production_access_granted"] is False
    with pytest.raises(ValueError,match="distinct"):
        verify_drill(record_path,[(primary_sig_path,primary_public,primary_pin),
          (primary_sig_path,primary_public,primary_pin)],expected_roles=("primary_custodian","witness_custodian"))

def test_failed_restore_is_recorded_as_failed_and_same_person_cannot_witness():
    claims=_claims(); claims["restored_package_sha256"]="e"*64
    assert create_drill(claims)["result"]=="failed"
    claims=_claims(); claims["witness_custodian_id"]=claims["primary_custodian_id"]
    with pytest.raises(ValueError,match="custodians_must_be_distinct"):
        create_drill(claims)

def test_create_cli_requires_artifacts_and_writes_verified_record(tmp_path,monkeypatch,capsys):
    claims=tmp_path/"claims.json"; claims.write_text(json.dumps({"drill_id":"cli-drill"}))
    output=tmp_path/"drill.json"
    monkeypatch.setattr(drill_module,"prepare_drill_claims",lambda supplied,*args:_claims())
    result=main(["create",str(claims),"--custody-package",str(tmp_path/"package.json"),
        "--custody-package-sha256","a"*64,"--roster",str(tmp_path/"roster.json"),
        "--reconciliation-report",str(tmp_path/"reconciliation.json"),"--output",str(output)])
    assert result==0
    assert json.loads(capsys.readouterr().out)["result"]=="passed"
    assert json.loads(output.read_text())["production_access_granted"] is False
