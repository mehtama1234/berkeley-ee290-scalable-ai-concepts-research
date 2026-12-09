import hashlib, json, subprocess, sys
from pathlib import Path
from jsonschema import Draft202012Validator
import pytest

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from scripts.operator_key_custody_handoff import create_handoff, verify_handoff


def test_handoff_names_roles_and_keeps_readiness_closed_without_external_evidence(tmp_path):
    handoff=create_handoff("rotation-review-2026-12")
    assert len(handoff["controls"])==6
    assert {c["responsible_role"] for c in handoff["controls"]}=={
        "Organization Key Custodian","Trust Policy Approver","Independent Pin Witness","Audit Recovery Custodian"}
    path=tmp_path/"handoff.json"; path.write_text(json.dumps(handoff))
    result=verify_handoff(path,tmp_path)
    assert result["valid_handoff"] and not result["evidence_inventory_complete"]
    assert result["production_key_custody_ready"] is False
    assert result["production_access_granted"] is False
    assert result["evidence_claims_authenticated"] is False


def test_filled_digest_inventory_is_checked_but_never_authenticates_claims(tmp_path):
    evidence=tmp_path/"evidence"; evidence.mkdir()
    handoff=create_handoff("rotation-review-fixture")
    for i,control in enumerate(handoff["controls"]):
        name=f"evidence-{i}.json"; content=json.dumps({"synthetic_fixture":True,"control":control["control_id"]}).encode()
        (evidence/name).write_bytes(content)
        control.update({"evidence_status":"provided","evidence_reference":name,"evidence_sha256":hashlib.sha256(content).hexdigest()})
    path=tmp_path/"handoff.json"; path.write_text(json.dumps(handoff))
    report=verify_handoff(path,evidence)
    assert report["evidence_inventory_complete"] is True
    assert all(item["digest_matches"] for item in report["controls"])
    assert report["evidence_claims_authenticated"] is False
    assert report["production_key_custody_ready"] is False
    assert report["production_access_granted"] is False
    (evidence/"evidence-2.json").write_text("tampered")
    with pytest.raises(ValueError,match="handoff_evidence_digest_mismatch"):
        verify_handoff(path,evidence)


def test_handoff_rejects_unsafe_references_and_invalid_control_set(tmp_path):
    root=tmp_path/"evidence"; root.mkdir()
    handoff=create_handoff("unsafe-fixture")
    control=handoff["controls"][0]
    control.update({"evidence_status":"provided","evidence_reference":"../escape.json","evidence_sha256":"0"*64})
    path=tmp_path/"handoff.json"; path.write_text(json.dumps(handoff))
    with pytest.raises(ValueError,match="safe_relative"):
        verify_handoff(path,root)
    bad=create_handoff("duplicate-control"); bad["controls"][1]["control_id"]=bad["controls"][0]["control_id"]
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError,match="each_required_control_once"):
        verify_handoff(path,root)


def test_schema_is_valid_and_creator_cli_refuses_overwrite(tmp_path):
    schema=json.loads((ROOT/"vision/schemas/operator-key-custody-readiness-handoff-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    output=tmp_path/"handoff.json"
    command=[sys.executable,str(ROOT/"scripts/create_operator_key_custody_handoff.py"),"--handoff-id","operator-run-1","--output",str(output)]
    created=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
    assert created.returncode==0,created.stderr
    assert output.stat().st_mode&0o777==0o600
    rejected=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
    assert rejected.returncode==2
    evidence_root=tmp_path/"evidence"; evidence_root.mkdir()
    verified=subprocess.run([sys.executable,str(ROOT/"scripts/verify_operator_key_custody_handoff.py"),str(output),"--evidence-root",str(evidence_root)],cwd=ROOT,capture_output=True,text=True)
    assert verified.returncode==0,verified.stderr
    report=json.loads(verified.stdout)
    assert report["evidence_inventory_complete"] is False
    assert report["production_key_custody_ready"] is False
    altered=create_handoff("role-tamper")
    altered["controls"][0]["responsible_role"]="Independent Pin Witness"
    output.write_text(json.dumps(altered))
    invalid=subprocess.run([sys.executable,str(ROOT/"scripts/verify_operator_key_custody_handoff.py"),str(output),"--evidence-root",str(evidence_root)],cwd=ROOT,capture_output=True,text=True)
    assert invalid.returncode==2
