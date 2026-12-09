import json, subprocess, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]

def test_provider_audit_retention_command_smoke_is_end_to_end_and_fail_closed():
    result=subprocess.run([sys.executable,str(ROOT/"scripts/e2e_provider_audit_retention_smoke.py")],
      cwd=ROOT,capture_output=True,text=True,timeout=45)
    assert result.returncode==0
    report=json.loads(result.stdout)
    assert report["export_created"] is True and report["export_verified"] is True
    assert report["checkpoint_extracted"] is True and report["retention_attestation_verified"] is True
    assert report["incomplete_provider_evidence_rejected"] is True
    assert report["live_provider_used"] is False
    assert report["provider_retention_independently_verified"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False and report["deployment_triggered"] is False
