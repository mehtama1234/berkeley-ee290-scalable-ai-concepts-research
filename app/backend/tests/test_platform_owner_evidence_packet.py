import json
import sys

import pytest

from scripts.build_platform_owner_evidence_packet import CATEGORIES, build_packet, verify_packet
from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile


def _lifecycle_inputs(tmp_path, *, stale=False, omit_latest_proof=False):
    from test_signer_rotation_ack_reconciliation import _fixture
    current, _old, index, old_proof, current_proof = _fixture(tmp_path)
    if stale:
        from scripts.signer_rotation_lifecycle_artifact import create_snapshot
        latest = tmp_path / "newer-lifecycle.json"
        latest.write_text(json.dumps(create_snapshot({
            "schema": "aetherstack.signer-rotation-lifecycle-review/1",
            "generations": [{"manifest_id":"policy-v1","sha256":"1"*64,"expires_at":"2098-01-01T00:00:00Z"},
                            {"manifest_id":"policy-v2","sha256":"2"*64,"expires_at":"2098-01-01T00:00:00Z"}],
            "keys": [], "lineage_findings": [], "all_generation_pin_provenance_authenticated": False,
            "rotation_approval_authenticated": False, "policy_activation_observed": False,
            "production_key_custody_ready": False, "production_access_granted": False,
            "authorization_changed": False}, captured_at="2026-12-06T00:00:02Z")))
    else:
        latest = current
    proofs = [old_proof] if omit_latest_proof else [old_proof, current_proof]
    return {"latest_snapshot_path": latest, "governance_index_path": index,
            "acknowledgement_proofs": proofs}


def _write_evidence(path, category, lifecycle_inputs=None):
    value = (reconcile(lifecycle_inputs["latest_snapshot_path"], lifecycle_inputs["governance_index_path"],
                       lifecycle_inputs["acknowledgement_proofs"])
             if category == "signer_lifecycle_review" else {"synthetic": True, "category": category})
    path.write_text(json.dumps(value))
    return path


def test_packet_lists_missing_evidence_and_keeps_acceptance_closed(tmp_path):
    first = tmp_path / "identity-control.txt"
    first.write_text("synthetic test evidence")
    packet = build_packet(packet_id="synthetic-packet", environment_id="synthetic-env",
                          prepared_by="test fixture", evidence=[(CATEGORIES[0], first)])
    path = tmp_path / "packet.json"
    path.write_text(json.dumps(packet))

    report = verify_packet(path)

    assert packet["status"] == "awaiting_evidence"
    assert report["evidence_count"] == 1
    assert report["missing_categories"] == list(CATEGORIES[1:])
    assert report["operator_acceptance"] == "pending"
    assert all(value is False for value in report["production_gates"].values())
    assert report["source_origin_independently_authenticated"] is False


def test_complete_packet_still_requires_operator_review_and_detects_source_change(tmp_path):
    inputs = []
    lifecycle_inputs = _lifecycle_inputs(tmp_path)
    for category in CATEGORIES:
        source = tmp_path / f"{category}.txt"
        _write_evidence(source, category, lifecycle_inputs)
        inputs.append((category, source))
    packet = build_packet(packet_id="synthetic-packet", environment_id="synthetic-env",
                          prepared_by="test fixture", evidence=inputs,
                          lifecycle_reconciliation_inputs=lifecycle_inputs)
    path = tmp_path / "packet.json"
    path.write_text(json.dumps(packet))

    report = verify_packet(path)

    assert report["status"] == "verified_packet"
    assert report["evidence_count"] == len(CATEGORIES)
    assert report["missing_categories"] == []
    assert report["operator_acceptance"] == "pending"
    assert all(value is False for value in report["production_gates"].values())
    inputs[-1][1].write_text("changed after packet creation")
    with pytest.raises(ValueError, match="platform_owner_evidence_source_changed"):
        verify_packet(path)


@pytest.mark.parametrize("stale,omit_latest_proof", [(True, False), (False, True)])
def test_packet_rejects_stale_or_incomplete_lifecycle_review(tmp_path, stale, omit_latest_proof):
    lifecycle_inputs = _lifecycle_inputs(tmp_path, stale=stale, omit_latest_proof=omit_latest_proof)
    inputs = []
    for category in CATEGORIES:
        source = tmp_path / f"{category}.json"
        _write_evidence(source, category, lifecycle_inputs)
        inputs.append((category, source))
    with pytest.raises(ValueError, match="lifecycle_review_not_current_and_fully_verified"):
        build_packet(packet_id="synthetic-packet", environment_id="synthetic-env",
                     prepared_by="test fixture", evidence=inputs,
                     lifecycle_reconciliation_inputs=lifecycle_inputs)


def test_packet_verification_reconciles_persisted_lifecycle_inputs(tmp_path):
    inputs = []
    lifecycle_inputs = _lifecycle_inputs(tmp_path)
    for category in CATEGORIES:
        source = tmp_path / f"{category}.json"
        _write_evidence(source, category, lifecycle_inputs)
        inputs.append((category, source))
    packet = build_packet(packet_id="synthetic-packet", environment_id="synthetic-env",
                          prepared_by="test fixture", evidence=inputs,
                          lifecycle_reconciliation_inputs=lifecycle_inputs)
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(packet))
    lifecycle_inputs["governance_index_path"].write_text("tampered\n")
    with pytest.raises(ValueError, match="lifecycle_review_report_invalid|lifecycle_review_not_current"):
        verify_packet(packet_path)


def test_packet_cli_requires_and_persists_lifecycle_verification_inputs(tmp_path, monkeypatch):
    from scripts import build_platform_owner_evidence_packet as cli
    lifecycle_inputs = _lifecycle_inputs(tmp_path)
    evidence_args = []
    for category in CATEGORIES:
        source = tmp_path / f"cli-{category}.json"
        _write_evidence(source, category, lifecycle_inputs)
        evidence_args.extend(["--evidence", f"{category}={source}"])
    command = ["build_platform_owner_evidence_packet.py", "build", "--packet-id", "cli-packet",
        "--environment-id", "synthetic-env", "--prepared-by", "test fixture", *evidence_args,
        "--signer-lifecycle-snapshot", str(lifecycle_inputs["latest_snapshot_path"]),
        "--signer-lifecycle-governance-index", str(lifecycle_inputs["governance_index_path"])]
    for proof in lifecycle_inputs["acknowledgement_proofs"]:
        command.extend(["--signer-lifecycle-acknowledgement", *map(str, proof[:4]), proof[4], str(proof[5])])
    output = tmp_path / "cli-packet.json"
    command.extend(["--output", str(output)])
    monkeypatch.setattr(sys, "argv", command)
    assert cli.main() == 0
    assert verify_packet(output)["status"] == "verified_packet"


def test_packet_digest_prevents_content_edit(tmp_path):
    path = tmp_path / "packet.json"
    packet = build_packet(packet_id="synthetic-packet", environment_id="synthetic-env",
                          prepared_by="test fixture", evidence=[])
    packet["packet_id"] = "different-packet"
    path.write_text(json.dumps(packet))

    with pytest.raises(ValueError, match="platform_owner_evidence_packet_digest_mismatch"):
        verify_packet(path)
