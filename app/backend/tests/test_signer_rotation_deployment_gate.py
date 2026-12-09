import hashlib
import json
import stat
import sys
from datetime import datetime, timedelta, timezone

import pytest

from app.backend.tests.test_signer_rotation_deployment_handoff import _inputs
from scripts.create_signer_rotation_deployment_handoff import create_handoff
from scripts.verify_signer_rotation_deployment_gate import main, verify_gate_record

NOW = datetime.now(timezone.utc)


def _gate_export(packet, tenant="tenant-a", status="satisfied"):
    occurred = NOW.replace(microsecond=0)
    return {
        "generated_at": NOW.isoformat().replace("+00:00", "Z"),
        "tenant_namespace": hashlib.sha256(tenant.encode()).hexdigest(),
        "production_access_granted": False,
        "gates": [{
            "id": "deployment", "required_role": "aetherstack:gate:deployment",
            "authorization_role": "aetherstack:gate:deployment", "status": status,
            "recorded_status": status,
            "review_scope": packet["evidence"]["environment_scope"],
            "expires_at": "2099-01-01T00:00:00Z", "occurred_at": occurred.isoformat().replace("+00:00", "Z"),
            "evidence_reference": "/approved/release/deployment-handoff.json",
            "evidence_sha256": packet["handoff_sha256"], "actor_sub": "security-owner-7",
            "rationale": "Reviewed exact deployment image, mount, and rollback plan.",
        }],
    }


def _packet_and_paths(tmp_path):
    compose, runtime, _ = _inputs(tmp_path)
    packet = create_handoff(compose, runtime, "tenant-a", "staging cluster=staging-east config=v17")
    handoff_path = tmp_path / "handoff.json"
    handoff_path.write_text(json.dumps(packet, sort_keys=True))
    gate_path = tmp_path / "gate-export.json"
    gate_path.write_text(json.dumps(_gate_export(packet), sort_keys=True))
    return packet, handoff_path, gate_path


def test_deployment_gate_verifier_binds_tenant_role_scope_expiry_and_packet_digest(tmp_path):
    packet, handoff_path, gate_path = _packet_and_paths(tmp_path)
    report = verify_gate_record(handoff_path, gate_path, "tenant-a", now=NOW)
    assert report["verified"] is True
    assert report["handoff_sha256"] == packet["handoff_sha256"]
    assert report["authorization_role"] == "aetherstack:gate:deployment"
    assert report["review_scope"] == packet["evidence"]["environment_scope"]
    assert report["external_release_controller_decision_required"] is True
    assert report["external_release_authorized"] is False
    assert report["workbench_gate_status_is_external_release_authorization"] is False
    assert report["deployment_triggered"] is False
    assert report["production_readiness"] is False


@pytest.mark.parametrize("change,error", [
    (lambda gate: gate.update(authorization_role="aetherstack:admin"), "role_mismatch"),
    (lambda gate: gate.update(evidence_sha256="0" * 64), "digest_mismatch"),
    (lambda gate: gate.update(review_scope="different environment"), "scope_mismatch"),
    (lambda gate: gate.update(expires_at=(NOW - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")), "expired"),
    (lambda gate: gate.update(status="expired", recorded_status="satisfied"), "not_currently_accepted"),
])
def test_gate_verifier_rejects_wrong_role_digest_scope_expiry_or_status(tmp_path, change, error):
    packet, handoff_path, gate_path = _packet_and_paths(tmp_path)
    export = _gate_export(packet)
    change(export["gates"][0])
    gate_path.write_text(json.dumps(export))
    with pytest.raises(ValueError, match=error):
        verify_gate_record(handoff_path, gate_path, "tenant-a", now=NOW)


def test_gate_verifier_rejects_wrong_tenant_and_tampered_handoff(tmp_path):
    _packet, handoff_path, gate_path = _packet_and_paths(tmp_path)
    with pytest.raises(ValueError, match="handoff_scope_invalid"):
        verify_gate_record(handoff_path, gate_path, "tenant-b", now=NOW)
    handoff = json.loads(handoff_path.read_text())
    handoff["evidence"]["environment_scope"] = "tampered"
    handoff_path.write_text(json.dumps(handoff))
    with pytest.raises(ValueError, match="handoff_digest_invalid"):
        verify_gate_record(handoff_path, gate_path, "tenant-a", now=NOW)


@pytest.mark.parametrize("mutate", [
    lambda packet: packet["human_acceptance"].update(status="accepted"),
    lambda packet: packet.update(release_eligible=True),
    lambda packet: packet.update(production_readiness=True),
])
def test_gate_verifier_rejects_rehashed_handoff_that_promotes_acceptance_or_readiness(tmp_path, mutate):
    _packet, handoff_path, gate_path = _packet_and_paths(tmp_path)
    packet = json.loads(handoff_path.read_text())
    mutate(packet)
    from scripts.decision_review_approval_registry import canonical_digest
    packet["handoff_sha256"] = canonical_digest({key: value for key, value in packet.items()
                                                 if key != "handoff_sha256"})
    handoff_path.write_text(json.dumps(packet, sort_keys=True))
    with pytest.raises(ValueError, match="deployment_handoff_authorization_invalid"):
        verify_gate_record(handoff_path, gate_path, "tenant-a", now=NOW)


def test_gate_verifier_rejects_stale_gate_export(tmp_path):
    packet, handoff_path, gate_path = _packet_and_paths(tmp_path)
    export = _gate_export(packet)
    export["generated_at"] = (NOW - timedelta(minutes=6)).isoformat().replace("+00:00", "Z")
    gate_path.write_text(json.dumps(export))
    with pytest.raises(ValueError, match="export_stale_or_from_future"):
        verify_gate_record(handoff_path, gate_path, "tenant-a", now=NOW)


def test_accepted_exception_is_reported_without_releasing(tmp_path):
    packet, handoff_path, gate_path = _packet_and_paths(tmp_path)
    export = _gate_export(packet, status="accepted_exception")
    gate_path.write_text(json.dumps(export))
    report = verify_gate_record(handoff_path, gate_path, "tenant-a", now=NOW)
    assert report["accepted_exception_present"] is True
    assert report["external_release_authorized"] is False


def test_gate_verifier_cli_writes_private_report_and_refuses_overwrite(tmp_path, monkeypatch):
    _packet, handoff_path, gate_path = _packet_and_paths(tmp_path)
    output = tmp_path / "gate-verification.json"
    monkeypatch.setattr(sys, "argv", ["verify_signer_rotation_deployment_gate.py",
        "--handoff", str(handoff_path), "--gate-export", str(gate_path),
        "--tenant-id", "tenant-a", "--output", str(output)])
    assert main() == 0
    assert json.loads(output.read_text())["external_release_authorized"] is False
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert main() == 2
