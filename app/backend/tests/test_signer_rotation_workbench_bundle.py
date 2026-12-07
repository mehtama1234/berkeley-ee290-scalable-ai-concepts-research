import hashlib
import json
import os
import stat
from types import SimpleNamespace

import pytest

from app.backend.tests.test_signer_rotation_ack_reconciliation import _fixture
from app.backend.tests.test_decision_feedback_audit_anchor import _keys, _proof
from scripts.decision_feedback_audit_anchor import create_anchor
from scripts.feedback_anchor_key_transition import create_transition
from scripts.publish_signer_rotation_workbench_bundle import publish_bundle
from scripts.verify_signer_rotation_workbench_mount import verify_mounted_bundle
from app.backend import main


def test_publisher_verifies_complete_indexed_proofs_and_writes_private_bundle(tmp_path):
    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    output = tmp_path / "published"
    result = publish_bundle("tenant-a", current, index, [old_proof, current_proof], output)
    tenant_dir = output / hashlib.sha256(b"tenant-a").hexdigest()
    assert result["published"] is True
    assert result["indexed_acknowledgement_count"] == 2
    assert result["production_readiness"] is False
    view = json.loads((tenant_dir / "view-index.json").read_text())
    checklist = json.loads((tenant_dir / "operator-checklist.json").read_text())
    assert view["schema"] == "aetherstack.signer-rotation-workbench-bundle/1"
    assert len(view["acknowledgements"]) == 2
    assert checklist["production_access_granted"] is False
    assert all(item["status"] == "operator_confirmation_required" for item in checklist["responsible_reviews"])
    assert stat.S_IMODE(tenant_dir.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in tenant_dir.rglob("*") if path.is_file())
    with pytest.raises(FileExistsError, match="already_exists"):
        publish_bundle("tenant-a", current, index, [old_proof, current_proof], output)


def test_publisher_refuses_to_omit_indexed_acknowledgement_proofs(tmp_path):
    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    output = tmp_path / "published"
    namespace = output / hashlib.sha256(b"tenant-a").hexdigest()
    with pytest.raises(ValueError, match="every_indexed_acknowledgement"):
        publish_bundle("tenant-a", current, index, [current_proof], output)
    assert not namespace.exists()
    assert not list(output.glob(".*"))


def test_publisher_rejects_symlinked_input_and_insecure_output_root(tmp_path):
    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    link = tmp_path / "snapshot-link.json"
    link.symlink_to(current)
    with pytest.raises(OSError):
        publish_bundle("tenant-a", link, index, [old_proof, current_proof], tmp_path / "safe-output")
    insecure = tmp_path / "insecure-output"
    insecure.mkdir(mode=0o755)
    os.chmod(insecure, 0o755)
    with pytest.raises(ValueError, match="private_directory"):
        publish_bundle("tenant-a", current, index, [old_proof, current_proof], insecure)


def test_publisher_runtime_and_tenant_governance_reverify_feedback_anchor_transition_history(tmp_path, monkeypatch):
    previous_private, previous_public, previous_pin = _keys(tmp_path / "feedback-old")
    successor_private, successor_public, successor_pin = _keys(tmp_path / "feedback-successor")
    reviewer_private, reviewer_public, reviewer_pin = _keys(tmp_path / "feedback-reviewer")
    previous_anchor = create_anchor(_proof(), "feedback-custodian-one", previous_private, sequence=1)
    transition = create_transition(previous_anchor, "feedback-custodian-two", previous_private, successor_private,
        "synthetic-reviewer", reviewer_private, "synthetic bundle test", effective_at="2026-01-01T00:00:00Z")
    anchor_path = tmp_path / "feedback-anchor.json"
    transition_path = tmp_path / "feedback-transition.json"
    anchor_path.write_text(json.dumps(previous_anchor, sort_keys=True))
    transition_path.write_text(json.dumps(transition, sort_keys=True))
    transition_args = [(transition_path, anchor_path, previous_public, previous_pin, successor_public,
                        successor_pin, reviewer_public, reviewer_pin, transition["transition_sha256"])]

    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    output = tmp_path / "published"
    result = publish_bundle("tenant-a", current, index, [old_proof, current_proof], output,
                            feedback_transition_args=transition_args)
    assert result["feedback_anchor_transition_count"] == 1
    assert result["feedback_anchor_transition_review_verified"] is True
    tenant_dir = output / hashlib.sha256(b"tenant-a").hexdigest()
    view = json.loads((tenant_dir / "view-index.json").read_text())
    checklist = json.loads((tenant_dir / "operator-checklist.json").read_text())
    assert len(view["feedback_anchor_transitions"]) == 1
    assert any(item["role"] == "Feedback Anchor Transition Reviewer"
               and item["status"] == "operator_confirmation_required"
               for item in checklist["responsible_reviews"])
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(f"36 25 0:32 / {output} ro,nosuid - tmpfs tmpfs ro\n")
    report = verify_mounted_bundle(output, "tenant-a", mountinfo_path=mountinfo,
                                   statvfs_fn=lambda _path: type("Stat", (), {"f_flag": os.ST_RDONLY})())
    transition_review = report["feedback_anchor_transition_review"]
    assert transition_review["transition_count"] == 1
    assert transition_review["all_signatures_verified"] is True
    assert transition_review["reviewer_identity_independently_verified"] is False
    assert transition_review["anchor_key_activated"] is False
    assert transition_review["production_access_granted"] is False

    monkeypatch.setattr(main, "OPERATOR_GOVERNANCE_ROOT", output)
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(auth_config=SimpleNamespace(mode="oidc_api"))),
        state=SimpleNamespace(identity=SimpleNamespace(tenant_id="tenant-a", roles={"aetherstack:governance:reviewer"})),
    )
    governance_view = main.signer_rotation_lifecycle_governance(request)
    assert governance_view["feedback_anchor_transition_review"]["transition_count"] == 1
    assert governance_view["feedback_anchor_transition_review"]["chain_continuity_verified"] is True
    assert governance_view["authorization_changed"] is False
    checklist["feedback_anchor_transition_count"] = 2
    (tenant_dir / "operator-checklist.json").write_text(json.dumps(checklist))
    with pytest.raises(ValueError, match="checklist_feedback_transition_status_mismatch"):
        verify_mounted_bundle(output, "tenant-a", mountinfo_path=mountinfo,
                              statvfs_fn=lambda _path: type("Stat", (), {"f_flag": os.ST_RDONLY})())
