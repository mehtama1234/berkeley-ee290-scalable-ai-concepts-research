from pathlib import Path

import hashlib
import json
import os
import pytest
from jsonschema import Draft202012Validator

from scripts.check_matched_trial_readiness import (
    FIELD_GUIDANCE, MAX_PREREGISTRATION_BYTES, REQUIRED_FIELDS, freeze_protocol, inspect_protocol,
)
from app.backend import trial_registration as registration_module
from app.backend.trial_registration import (
    canonical_preregistration_bytes, embed_workbench_planned_block_count,
    decode_unique_json, embed_policy_configuration_manifest_digest,
    MAX_PROTOCOL_BYTES, policy_configuration_manifest_sha256, verify_frozen_trial_registration,
)
from app.backend.decision_records import DecisionRecordStore
from app.backend.lab09_baseline import canonical_lab09_scenario_configuration
from app.backend.production_gates import (
    TRIAL_READINESS_OWNER_ROLES, TrialReadinessEvidenceReference,
    TrialReadinessHandoffAcknowledgement,
)


ROOT = Path(__file__).resolve().parents[3]


def _freezable_trial(tmp_path: Path, *, schema_version: int = 2):
    payload = {
        "schema_version": schema_version, "workload": "synthetic fixed cohort",
        "acceptance_rule": "synthetic acceptance rule", "deadline_rule": "synthetic deadline rule",
        "reversal_condition": "retain incumbent if inconclusive", "eligible_task_count": 2,
        "minimum_reduction_pct": 10, "minimum_acceptance_rate_pct": 50,
        "minimum_deadline_rate_pct": 50, "acceptance_noninferiority_margin_pct": 0,
        "deadline_noninferiority_margin_pct": 0, "bootstrap_seed": 290,
        "planned_matched_block_count": 2,
        "predicted_policy": "defer", "prediction_rationale": "synthetic fixture",
        "initial_operator_choice": "defer",
    }
    if schema_version >= 4:
        payload["policy_configurations"] = {
            arm: {
                "source_reference": f"configs/{arm}.json",
                "source_sha256": str(index) * 64,
                "policy_id": f"policy-{arm}",
                "version": f"v{index}",
            }
            for index, arm in enumerate(("incumbent", "servingPlanner", "aetherstack"), 1)
        }
    if schema_version >= 5:
        payload["verifier_quality_thresholds"] = None
    if schema_version >= 6:
        payload["lab09_scenario_configuration"] = {
            "interactive_batch_size": 64,
            "large_model_single_sample_success_pct": 62,
            "compact_model_single_sample_success_pct": 28,
            "compact_attempt_cost_ratio": 0.035,
            "test_time_samples": 8,
            "verifier_noise_penalty_pct": 35,
        }
    preregistration = tmp_path / "preregistration.json"
    preregistration.write_text(json.dumps(payload), encoding="utf-8")
    preregistration_digest = hashlib.sha256(canonical_preregistration_bytes(payload)).hexdigest()
    protocol = tmp_path / "protocol.md"
    mirrored = {
        "Eligible task count": str(payload["eligible_task_count"]),
        "Workload and task population": payload["workload"],
        "Acceptance rule": payload["acceptance_rule"],
        "Deadline rule": payload["deadline_rule"],
        "Reversal condition": payload["reversal_condition"],
        "Minimum worthwhile cost improvement": f'{payload["minimum_reduction_pct"]}%',
        "Acceptance non-inferiority margin": f'{payload["acceptance_noninferiority_margin_pct"]}%',
        "Deadline non-inferiority margin": f'{payload["deadline_noninferiority_margin_pct"]}%',
        "Bootstrap method and seed": f'paired block bootstrap, 10000 resamples, seed={payload["bootstrap_seed"]}',
        "Verifier maximum false-accept upper 95%": "[not registered]",
        "Verifier maximum false-reject upper 95%": "[not registered]",
        "Lab 09 scenario configuration": (
            canonical_lab09_scenario_configuration(payload["lab09_scenario_configuration"])
            if schema_version >= 6 else "[not registered]"
        ),
    }
    if schema_version >= 4:
        mirrored["Three arm policy configurations"] = "; ".join(
            f"{arm}: {config['policy_id']} version={config['version']} "
            f"{config['source_reference']} SHA-256 {config['source_sha256']}"
            for arm, config in payload["policy_configurations"].items()
        )
    protocol.write_text(
        "| Field | Required value |\n|---|---|\n" + "".join(
            f"| {name} | {'[computed by freezer]' if name in {'Workbench preregistration SHA-256', 'Planned independent matched-block count', 'Three-arm configuration manifest SHA-256'} else mirrored.get(name, f'synthetic protocol value {index}')} |\n"
            for index, name in enumerate(REQUIRED_FIELDS)
        ),
        encoding="utf-8",
    )
    return protocol, preregistration


def test_current_trial_template_reports_external_prerequisites_as_incomplete():
    report = inspect_protocol(ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md")

    assert report["status"] == "incomplete"
    assert report["registration_fields_complete"] is False
    assert "Data rights and access authorization" in report["missing_or_placeholder_fields"]
    assert "Three arm policy configurations" in report["missing_or_placeholder_fields"]
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert len(report["protocol_sha256"]) == 64
    assert [item["field"] for item in report["next_actions"]] == report["missing_or_placeholder_fields"]
    assert set(report["actions_by_owner"]) >= {"Decision Owner", "Data Steward", "Policy Owner"}
    assert sum(len(actions) for actions in report["actions_by_owner"].values()) >= len(report["next_actions"])
    for action in report["next_actions"]:
        for owner in action["owners"]:
            assert action["field"] in {item["field"] for item in report["actions_by_owner"][owner]}
    rights_action = next(item for item in report["next_actions"] if item["field"] == "Data rights and access authorization")
    assert rights_action["owner"] == "Decision owner + data steward"
    assert rights_action["owners"] == ["Decision Owner", "Data Steward"]
    assert "Do not infer rights" in rights_action["guidance"]


def test_every_required_trial_field_has_source_aware_handoff_guidance():
    assert set(FIELD_GUIDANCE) == set(REQUIRED_FIELDS)
    assert all(owner and guidance for owner, guidance in FIELD_GUIDANCE.values())
    assigned_owners = {
        owner.strip().title()
        for owner_string, _ in FIELD_GUIDANCE.values()
        for owner in owner_string.split("+")
    }
    assert assigned_owners == set(TRIAL_READINESS_OWNER_ROLES)


def test_readiness_evidence_references_are_owner_scoped_tenant_scoped_and_non_authorizing(tmp_path):
    protocol = ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md"
    report = inspect_protocol(protocol)
    source_root = tmp_path / "sources"
    evidence_path = source_root / "data/evidence/readiness-approval.txt"
    evidence_path.parent.mkdir(parents=True)
    evidence_path.write_bytes(b"synthetic readiness evidence\n")
    store = DecisionRecordStore(tmp_path / "records.sqlite3", source_root)
    body = TrialReadinessEvidenceReference(
        protocol_sha256=report["protocol_sha256"],
        field_name="Data rights and access authorization",
        owner="Data Steward",
        evidence_reference="data/evidence/readiness-approval.txt",
        evidence_sha256=hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
        rationale="Synthetic reference fixture for mechanics verification.",
    )
    required_role = TRIAL_READINESS_OWNER_ROLES["Data Steward"]
    appended = store.record_trial_readiness_evidence_reference(
        body, tenant_id="team-alpha", actor_sub="steward-1", authorization_role=required_role,
    )
    assert appended["field_name"] == body.field_name
    assert appended["owner"] == "Data Steward"
    assert appended["authorization_role"] == required_role
    assert appended["source_check_status"] == "verified"
    assert appended["source_bytes_verified"] is True
    assert appended["data_rights_verified"] is False
    assert appended["held_out_execution_authorized"] is False
    current = store.trial_readiness_evidence_references(
        tenant_id="team-alpha", protocol_sha256=body.protocol_sha256,
    )["references"]
    assert current == [appended]
    evidence_path.write_bytes(b"changed evidence bytes\n")
    refreshed = store.trial_readiness_evidence_references(
        tenant_id="team-alpha", protocol_sha256=body.protocol_sha256,
    )["references"][0]
    assert refreshed["source_check_status"] == "hash_mismatch"
    assert refreshed["source_bytes_verified"] is False
    assert refreshed["data_rights_verified"] is False
    assert store.trial_readiness_evidence_references(
        tenant_id="team-beta", protocol_sha256=body.protocol_sha256,
    )["references"] == []
    with pytest.raises(ValueError, match="not assigned"):
        store.record_trial_readiness_evidence_reference(
            body.model_copy(update={"owner": "Policy Owner"}), tenant_id="team-alpha",
            actor_sub="steward-1", authorization_role=required_role,
        )
    with pytest.raises(ValueError, match="authorization role"):
        store.record_trial_readiness_evidence_reference(
            body, tenant_id="team-alpha", actor_sub="steward-1",
            authorization_role="aetherstack:admin",
        )
    assert store.verify_audit_chain()["valid"] is True


def test_readiness_evidence_reference_schema_matches_request_model():
    schema = json.loads((ROOT / "vision/schemas/trial-readiness-evidence-reference-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    reference = TrialReadinessEvidenceReference(
        protocol_sha256="a" * 64, field_name="Data rights and access authorization",
        owner="Data Steward", evidence_reference="synthetic/approval.json",
        evidence_sha256="b" * 64, rationale="Synthetic schema fixture.",
    ).model_dump()
    assert validator.is_valid(reference)
    assert not validator.is_valid({**reference, "unreviewed": True})
    assert not validator.is_valid({**reference, "evidence_sha256": "not-a-digest"})


def test_coordinator_handoff_acknowledgement_is_append_only_tenant_scoped_and_digest_bound(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.sqlite3", ROOT)
    role = TRIAL_READINESS_OWNER_ROLES["Trial Coordinator"]
    acknowledgement = TrialReadinessHandoffAcknowledgement(
        protocol_sha256="a" * 64,
        handoff_sha256="b" * 64,
        disposition="reviewed",
        rationale="Synthetic fixture: reviewed exact local handoff digest.",
    )
    reviewed_snapshot = {
        "protocol_sha256": acknowledgement.protocol_sha256,
        "handoff_sha256": acknowledgement.handoff_sha256,
        "owner_actions": [{"field_name": "Workload and task population", "owner": "Trial Coordinator"}],
    }
    recorded = store.record_trial_readiness_handoff_acknowledgement(
        acknowledgement, tenant_id="tenant-one", actor_sub="coordinator-1",
        authorization_role=role, reviewed_snapshot=reviewed_snapshot,
    )
    assert "reviewed_snapshot" not in recorded
    current = store.trial_readiness_handoff_acknowledgements(
        tenant_id="tenant-one", protocol_sha256="a" * 64, current_handoff_sha256="b" * 64,
    )
    assert current["acknowledgements"][0]["is_current"] is True
    assert current["acknowledgements"][0]["actor_sub"] == "coordinator-1"
    stale = store.trial_readiness_handoff_acknowledgements(
        tenant_id="tenant-one", protocol_sha256="a" * 64, current_handoff_sha256="c" * 64,
    )
    assert stale["acknowledgements"][0]["is_current"] is False
    stale_protocol = store.trial_readiness_handoff_acknowledgements(
        tenant_id="tenant-one", protocol_sha256="d" * 64, current_handoff_sha256="b" * 64,
    )
    assert stale_protocol["acknowledgements"][0]["is_current"] is False
    assert store.trial_readiness_handoff_acknowledgements(
        tenant_id="tenant-two", protocol_sha256="a" * 64, current_handoff_sha256="b" * 64,
    )["acknowledgements"] == []
    with pytest.raises(ValueError, match="Trial Coordinator"):
        store.record_trial_readiness_handoff_acknowledgement(
            acknowledgement, tenant_id="tenant-one", actor_sub="reader-1",
            authorization_role="aetherstack:read", reviewed_snapshot=reviewed_snapshot,
        )
    assert store.verify_audit_chain()["valid"] is True


def test_handoff_acknowledgement_schema_matches_request_model():
    schema = json.loads((ROOT / "vision/schemas/trial-readiness-handoff-acknowledgement-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    acknowledgement = TrialReadinessHandoffAcknowledgement(
        protocol_sha256="a" * 64, handoff_sha256="b" * 64,
        disposition="reviewed", rationale="Synthetic reviewed fixture.",
    ).model_dump()
    assert Draft202012Validator(schema).is_valid(acknowledgement)
    assert not Draft202012Validator(schema).is_valid({**acknowledgement, "disposition": "approved"})


def test_readiness_intake_rejects_oversized_protocol_and_preregistration(tmp_path):
    protocol = tmp_path / "oversized-protocol.md"
    protocol.write_bytes(b"x" * (MAX_PROTOCOL_BYTES + 1))
    with pytest.raises(ValueError, match="protocol exceeds"):
        inspect_protocol(protocol)

    protocol, preregistration = _freezable_trial(tmp_path)
    preregistration.write_bytes(b" " * (MAX_PREREGISTRATION_BYTES + 1))
    with pytest.raises(ValueError, match="preregistration JSON.*oversized"):
        freeze_protocol(
            protocol, tmp_path / "registrations", tenant_id="team-alpha",
            workbench_preregistration_json=preregistration,
        )
    assert not (tmp_path / "registrations").exists()


def test_readiness_protocol_and_preregistration_reads_reject_symlinks(tmp_path):
    protocol, preregistration = _freezable_trial(tmp_path)
    outside_protocol = tmp_path / "outside-protocol.md"
    outside_protocol.write_bytes(protocol.read_bytes())
    protocol.unlink()
    protocol.symlink_to(outside_protocol)
    with pytest.raises(ValueError, match="protocol cannot be read safely"):
        inspect_protocol(protocol)

    protocol.unlink()
    protocol.write_bytes(outside_protocol.read_bytes())
    outside_preregistration = tmp_path / "outside-preregistration.json"
    outside_preregistration.write_bytes(preregistration.read_bytes())
    preregistration.unlink()
    preregistration.symlink_to(outside_preregistration)
    with pytest.raises(ValueError, match="preregistration JSON is missing, invalid, or oversized"):
        freeze_protocol(
            protocol, tmp_path / "registrations", tenant_id="team-alpha",
            workbench_preregistration_json=preregistration,
        )
    assert not (tmp_path / "registrations").exists()


def test_filled_fields_are_only_ready_for_review_not_execution(tmp_path):
    protocol = tmp_path / "protocol.md"
    protocol.write_text(
        "| Field | Required value |\n"
        "|---|---|\n"
        + "".join(f"| {name} | Completed value {index} |\n" for index, name in enumerate(REQUIRED_FIELDS)),
        encoding="utf-8",
    )

    report = inspect_protocol(protocol)

    assert report["status"] == "fields_complete_review_required"
    assert report["registration_fields_complete"] is True
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["next_actions"] == []


def test_missing_table_and_duplicate_field_are_rejected_or_reported(tmp_path):
    protocol = tmp_path / "protocol.md"
    protocol.write_text("No registration table here.\n", encoding="utf-8")
    try:
        inspect_protocol(protocol)
    except ValueError as exc:
        assert "missing" in str(exc)
    else:
        raise AssertionError("missing required-value table must be rejected")

    protocol.write_text(
        "| Field | Required value |\n"
        "|---|---|\n"
        "| Trial ID | one |\n"
        "| Trial ID | two |\n",
        encoding="utf-8",
    )
    report = inspect_protocol(protocol)
    assert report["duplicate_fields"] == ["Trial ID"]
    assert report["registration_fields_complete"] is False


def test_required_field_definition_cannot_be_removed_from_protocol(tmp_path):
    protocol = tmp_path / "protocol.md"
    protocol.write_text(
        "| Field | Required value |\n"
        "|---|---|\n"
        "| Trial ID and registration timestamp | trial-001 |\n",
        encoding="utf-8",
    )

    report = inspect_protocol(protocol)

    assert "Data rights and access authorization" in report["missing_required_fields"]
    assert "Decision owner and approver" in report["missing_required_fields"]
    assert report["registration_fields_complete"] is False
    assert any(
        item["field"] == "Decision owner and approver" and item["status"] == "definition_missing"
        for item in report["next_actions"]
    )


def test_protocol_block_count_must_match_frozen_workbench_plan():
    protocol = (
        b"| Field | Required value |\n|---|---|\n"
        b"| Planned independent matched-block count | 3 |\n"
    )
    with pytest.raises(ValueError, match="conflicts with the exported preregistration JSON"):
        embed_workbench_planned_block_count(protocol, 2)
    embedded = embed_workbench_planned_block_count(
        protocol.replace(b"| 3 |", b"| [computed by freezer from exported JSON] |"), 2
    )
    assert b"| Planned independent matched-block count | 2 |" in embedded


def test_policy_configuration_manifest_is_frozen_into_protocol():
    configurations = {
        arm: {"source_reference": f"configs/{arm}.json", "source_sha256": str(index) * 64}
        for index, arm in enumerate(("incumbent", "servingPlanner", "aetherstack"), 1)
    }
    digest = policy_configuration_manifest_sha256(configurations)
    template = b"| Field | Required value |\n|---|---|\n| Three-arm configuration manifest SHA-256 | [computed by freezer] |\n"
    assert digest in embed_policy_configuration_manifest_digest(template, digest).decode()
    with pytest.raises(ValueError, match="conflicts"):
        embed_policy_configuration_manifest_digest(template.replace(b"[computed by freezer]", b"deadbeef"), digest)


def test_freeze_requires_complete_fields_and_keeps_authorization_false(tmp_path):
    protocol, preregistration = _freezable_trial(tmp_path)
    output = tmp_path / "registrations"

    first = freeze_protocol(protocol, output, tenant_id="team-alpha", workbench_preregistration_json=preregistration)
    second = freeze_protocol(protocol, output, tenant_id="team-alpha", workbench_preregistration_json=preregistration)
    frozen = Path(first["registration_dir"])
    raw = (frozen / "protocol.md").read_bytes()
    manifest = json.loads((frozen / "manifest.json").read_text(encoding="utf-8"))

    assert first["created"] is True
    assert second["created"] is False
    assert first["protocol_sha256"] == hashlib.sha256(raw).hexdigest()
    assert (frozen / "protocol.md").read_bytes() == raw
    assert manifest["data_rights_verified"] is False
    assert manifest["execution_authorized"] is False
    assert manifest["workbench_preregistration_sha256"] == hashlib.sha256(
        canonical_preregistration_bytes(json.loads(preregistration.read_text()))
    ).hexdigest()
    assert os.stat(frozen).st_mode & 0o777 == 0o700
    assert os.stat(frozen / "protocol.md").st_mode & 0o777 == 0o600


def test_v4_freeze_binds_policy_ids_and_versions_while_v3_remains_supported(tmp_path):
    protocol, preregistration = _freezable_trial(tmp_path, schema_version=4)
    result = freeze_protocol(
        protocol, tmp_path / "registrations", tenant_id="team-v4",
        workbench_preregistration_json=preregistration,
    )
    frozen_dir = Path(result["registration_dir"])
    frozen_protocol = (frozen_dir / "protocol.md").read_text(encoding="utf-8")
    frozen_preregistration = json.loads(
        (frozen_dir / "workbench-preregistration.json").read_text(encoding="utf-8")
    )
    frozen_manifest = json.loads((frozen_dir / "manifest.json").read_text(encoding="utf-8"))

    assert frozen_preregistration["schema_version"] == 4
    assert "policy-incumbent version=v1" in frozen_protocol
    assert frozen_manifest["data_rights_verified"] is False
    assert frozen_manifest["execution_authorized"] is False
    assert verify_frozen_trial_registration(
        tmp_path / "registrations", result["protocol_sha256"], frozen_manifest["tenant_namespace"],
        expected_preregistration=frozen_preregistration,
    )["frozen_trial_protocol_sha256"] == result["protocol_sha256"]


def test_freeze_rejects_symlinked_registration_namespace(tmp_path):
    protocol, preregistration = _freezable_trial(tmp_path)
    output = tmp_path / "registrations"
    outside = tmp_path / "outside"
    outside.mkdir()
    namespace = "tenant-" + hashlib.sha256(b"team-alpha").hexdigest()
    output.mkdir()
    (output / namespace).symlink_to(outside, target_is_directory=True)

    with pytest.raises(OSError):
        freeze_protocol(
            protocol, output, tenant_id="team-alpha",
            workbench_preregistration_json=preregistration,
        )
    assert list(outside.iterdir()) == []


def test_freeze_rejects_human_protocol_gates_that_conflict_with_workbench(tmp_path):
    protocol, preregistration = _freezable_trial(tmp_path)
    protocol.write_text(
        protocol.read_text(encoding="utf-8").replace(
            "| Acceptance rule | synthetic acceptance rule |",
            "| Acceptance rule | a different acceptance rule |",
        ),
        encoding="utf-8",
    )
    output = tmp_path / "registrations"
    with pytest.raises(ValueError, match="Acceptance rule.*does not match"):
        freeze_protocol(
            protocol, output, tenant_id="team-alpha",
            workbench_preregistration_json=preregistration,
        )
    assert not output.exists()


def test_tenant_aware_freeze_derives_namespace_and_records_only_opaque_id(tmp_path):
    protocol, preregistration = _freezable_trial(tmp_path)
    result = freeze_protocol(
        protocol, tmp_path / "registrations", tenant_id="team-alpha",
        workbench_preregistration_json=preregistration,
    )
    namespace = "tenant-" + hashlib.sha256(b"team-alpha").hexdigest()
    target = Path(result["registration_dir"])
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))

    assert target.parent.name == namespace
    assert manifest["tenant_namespace"] == namespace
    assert "team-alpha" not in json.dumps(manifest)


def test_frozen_registration_read_rejects_bundle_replacement_after_listing(tmp_path, monkeypatch):
    protocol, preregistration = _freezable_trial(tmp_path)
    registration_root = tmp_path / "registrations"
    frozen = Path(freeze_protocol(
        protocol, registration_root, tenant_id="team-alpha",
        workbench_preregistration_json=preregistration,
    )["registration_dir"])
    digest = hashlib.sha256((frozen / "protocol.md").read_bytes()).hexdigest()
    namespace = "tenant-" + hashlib.sha256(b"team-alpha").hexdigest()
    moved = frozen.with_name(frozen.name + "-saved")
    replacement = tmp_path / "replacement-bundle"
    replacement.mkdir()
    real_read = registration_module.read_private_file_no_follow
    swapped = False

    def swap_then_read(path, *, max_bytes):
        nonlocal swapped
        if not swapped:
            frozen.rename(moved)
            frozen.symlink_to(replacement, target_is_directory=True)
            swapped = True
        return real_read(path, max_bytes=max_bytes)

    monkeypatch.setattr(registration_module, "read_private_file_no_follow", swap_then_read)
    with pytest.raises(ValueError, match="unavailable or unsafe"):
        verify_frozen_trial_registration(registration_root, digest, namespace)

    assert swapped
    assert not (replacement / "protocol.md").exists()


def test_freeze_refuses_incomplete_or_tampered_content_addressed_artifact(tmp_path):
    incomplete = tmp_path / "incomplete.md"
    incomplete.write_text("| Field | Required value |\n|---|---|\n| Trial ID and registration timestamp | [TODO] |\n", encoding="utf-8")
    try:
        freeze_protocol(
            incomplete, tmp_path / "registrations", tenant_id="team-alpha",
            workbench_preregistration_json=tmp_path / "preregistration.json",
        )
    except ValueError as exc:
        assert "incomplete" in str(exc)
    else:
        raise AssertionError("incomplete preregistration must not freeze")

    protocol, preregistration = _freezable_trial(tmp_path)
    frozen = Path(freeze_protocol(
        protocol, tmp_path / "registrations", tenant_id="team-alpha",
        workbench_preregistration_json=preregistration,
    )["registration_dir"])
    (frozen / "protocol.md").write_text("changed", encoding="utf-8")
    try:
        freeze_protocol(
            protocol, tmp_path / "registrations", tenant_id="team-alpha",
            workbench_preregistration_json=preregistration,
        )
    except ValueError as exc:
        assert "content address" in str(exc) or "unsafe" in str(exc)
    else:
        raise AssertionError("existing hash directory with changed bytes must be rejected")


def test_trial_evidence_json_rejects_duplicate_keys_at_intake_and_review(tmp_path):
    with pytest.raises(ValueError, match="duplicate JSON property"):
        decode_unique_json('{"schema_version":1,"schema_version":2}')
    protocol, preregistration = _freezable_trial(tmp_path)
    payload = json.loads(preregistration.read_text(encoding="utf-8"))
    preregistration.write_text(
        '{"schema_version":1,' + json.dumps(payload)[1:], encoding="utf-8"
    )
    with pytest.raises(ValueError, match="preregistration JSON is missing, invalid, or oversized"):
        freeze_protocol(
            protocol, tmp_path / "registrations", tenant_id="team-alpha",
            workbench_preregistration_json=preregistration,
        )

    preregistration.write_text(json.dumps(payload), encoding="utf-8")
    frozen = Path(freeze_protocol(
        protocol, tmp_path / "registrations", tenant_id="team-alpha",
        workbench_preregistration_json=preregistration,
    )["registration_dir"])
    manifest_path = frozen / "manifest.json"
    manifest_path.write_text(
        manifest_path.read_text(encoding="utf-8").replace(
            '"schema": "aetherstack.frozen-trial-registration/1",',
            '"schema": "aetherstack.frozen-trial-registration/1",\n  "schema": "ambiguous",',
        ), encoding="utf-8",
    )
    tenant_namespace = "tenant-" + hashlib.sha256(b"team-alpha").hexdigest()
    protocol_digest = hashlib.sha256((frozen / "protocol.md").read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="manifest or preregistration is invalid"):
        verify_frozen_trial_registration(
            tmp_path / "registrations", protocol_digest, tenant_namespace,
        )
