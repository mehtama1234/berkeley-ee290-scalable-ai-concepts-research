import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest

from app.backend.tests.test_signer_rotation_ack_reconciliation import _fixture
from scripts.create_signer_rotation_deployment_handoff import create_handoff, main
from scripts.publish_signer_rotation_workbench_bundle import publish_bundle
from scripts.verify_signer_rotation_workbench_mount import verify_mounted_bundle


def _inputs(tmp_path):
    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    root = tmp_path / "mounted"
    publish_bundle("tenant-a", current, index, [old_proof, current_proof], root)
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(f"36 25 0:32 / {root} ro,nosuid - tmpfs tmpfs ro\n")
    report = verify_mounted_bundle(root, "tenant-a", mountinfo_path=mountinfo,
                                   statvfs_fn=lambda _path: SimpleNamespace(f_flag=os.ST_RDONLY))
    report_path = tmp_path / "runtime-verification.json"
    report_path.write_text(json.dumps(report, sort_keys=True))
    config = {
        "services": {"workbench-api": {
            "image": "registry.example/aetherstack-api@sha256:" + "a" * 64,
            "volumes": [{"type": "bind", "source": "/srv/aetherstack/governance",
                         "target": str(root), "read_only": True}],
        }},
    }
    compose_path = tmp_path / "compose-config.json"
    compose_path.write_text(json.dumps(config, sort_keys=True))
    return compose_path, report_path, report


def test_deployment_handoff_binds_image_mount_bundle_and_pending_owner_review(tmp_path):
    compose, report_path, report = _inputs(tmp_path)
    packet = create_handoff(compose, report_path, "tenant-a", "production cluster=prod-west config=sha256:" + "b" * 64)
    assert packet["schema"] == "aetherstack.signer-rotation-deployment-handoff/1"
    assert packet["evidence"]["container_image"].endswith("sha256:" + "a" * 64)
    assert packet["evidence"]["governance_index_sha256"] == report["governance_index_sha256"]
    assert packet["evidence"]["runtime_verification_report"] == report
    assert packet["evidence"]["mount"]["read_only"] is True
    assert packet["evidence"]["environment_scope"].startswith("production ")
    assert packet["human_acceptance"]["required_role"] == "aetherstack:gate:deployment"
    assert packet["human_acceptance"]["status"] == "pending"
    assert packet["release_eligible"] is False
    digest = packet.pop("handoff_sha256")
    from scripts.decision_review_approval_registry import canonical_digest
    assert digest == canonical_digest(packet)


def test_cli_writes_private_handoff_once_and_keeps_release_blocked(tmp_path, monkeypatch):
    compose, report_path, _ = _inputs(tmp_path)
    output = tmp_path / "handoff.json"
    argv = ["create_signer_rotation_deployment_handoff.py", "--compose-config-json", str(compose),
            "--runtime-verification", str(report_path), "--tenant-id", "tenant-a",
            "--environment-scope", "synthetic production cluster", "--output", str(output)]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    packet = json.loads(output.read_text())
    assert packet["release_eligible"] is False
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert main() == 2


@pytest.mark.parametrize("mutation,error", [
    (lambda config, report: config["services"]["workbench-api"].update(image="aetherstack-workbench-api:local"), "immutable_sha256"),
    (lambda config, report: config["services"]["workbench-api"]["volumes"][0].update(read_only=False), "read_only_bind"),
    (lambda config, report: report.update(tenant_namespace=hashlib.sha256(b"tenant-b").hexdigest()), "tenant_mismatch"),
])
def test_deployment_handoff_fails_closed_on_mutable_image_writable_mount_or_wrong_tenant(tmp_path, mutation, error):
    compose, report_path, _ = _inputs(tmp_path)
    config = json.loads(compose.read_text())
    report = json.loads(report_path.read_text())
    mutation(config, report)
    compose.write_text(json.dumps(config))
    report_path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match=error):
        create_handoff(compose, report_path, "tenant-a", "synthetic production cluster")
