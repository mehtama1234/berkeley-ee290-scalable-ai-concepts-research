import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator
from app.backend.trial_registration import (
    canonical_preregistration_bytes, canonical_lab09_scenario_configuration,
    policy_configuration_manifest_sha256, validate_protocol_gate_consistency,
    verify_frozen_trial_registration,
)

from scripts.preflight_trial_inputs import (
    MANIFEST_SCHEMA,
    REQUIRED_ROLES,
    verify_trial_input_manifest,
)
import scripts.preflight_trial_inputs as trial_input_preflight_module
from scripts.check_matched_trial_readiness import freeze_protocol, inspect_protocol
from scripts.build_trial_input_manifest import build_trial_input_manifest
import scripts.build_trial_input_manifest as manifest_builder_module
import scripts.e2e_trial_input_preflight_smoke as trial_smoke_module

ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC_EXECUTOR_PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(
    hashlib.sha256(b"aetherstack-synthetic-executor-test-key").digest()
)
SYNTHETIC_EXECUTOR_PUBLIC_PEM = SYNTHETIC_EXECUTOR_PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
)
SYNTHETIC_EXECUTOR_PUBLIC_SHA256 = hashlib.sha256(SYNTHETIC_EXECUTOR_PUBLIC_PEM).hexdigest()
SYNTHETIC_EXECUTOR_CUSTODY_TRUST_SHA256 = hashlib.sha256(
    b"synthetic executor custody trust manifest pin"
).hexdigest()
SCHEMA = ROOT / "vision/schemas/trial-input-manifest-v1.schema.json"
PREREGISTRATION_V6_SCHEMA = ROOT / "vision/schemas/decision-preregistration-v6.schema.json"
ROLE_MAP_SCHEMA = ROOT / "vision/schemas/trial-input-role-map-v1.schema.json"
ROLE_MAP_TEMPLATE = ROOT / "vision/templates/trial-input-role-map.template.json"
SOURCE_SCHEMAS = {
    "workload_definition": ROOT / "vision/schemas/trial-workload-definition-v1.schema.json",
    "eligible_task_manifest": ROOT / "vision/schemas/eligible-task-manifest-v1.schema.json",
    "held_out_split_manifest": ROOT / "vision/schemas/held-out-split-manifest-v1.schema.json",
    "acceptance_rubric": ROOT / "vision/schemas/acceptance-rubric-v1.schema.json",
    "deadline_policy": ROOT / "vision/schemas/deadline-policy-v1.schema.json",
    "safety_resource_policy": ROOT / "vision/schemas/safety-resource-policy-v1.schema.json",
    "cost_rate_card": ROOT / "vision/schemas/cost-rate-card-v1.schema.json",
    "environment_snapshot": ROOT / "vision/schemas/environment-snapshot-v1.schema.json",
    "model_toolchain_manifest": ROOT / "vision/schemas/model-toolchain-manifest-v1.schema.json",
    "incumbent_policy": ROOT / "vision/schemas/policy-config-source-v1.schema.json",
    "serving_planner_policy": ROOT / "vision/schemas/policy-config-source-v1.schema.json",
    "aetherstack_policy": ROOT / "vision/schemas/policy-config-source-v1.schema.json",
}


def write_manifest(tmp_path, *, preregistration_schema_version=3,
                   additional_toolchain_components=(), custody_trust_sha256=None,
                   task_specs=None):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    artifacts = []
    payloads = {}
    for index, role in enumerate(REQUIRED_ROLES):
        relative = Path("pins") / f"source-{index}.json"
        path = source_root / relative
        path.parent.mkdir(exist_ok=True)
        content = json.dumps({"role": role, "synthetic": True}).encode()
        path.write_bytes(content)
        payloads[role] = (relative.as_posix(), content)
        artifacts.append({
            "role": role,
            "reference": relative.as_posix(),
            "sha256": hashlib.sha256(content).hexdigest(),
        })

    role_artifacts = {item["role"]: item for item in artifacts}
    task_specs = task_specs or [
        {"task_id": "synthetic-task-1", "task_sha256": "1" * 64},
        {"task_id": "synthetic-task-2", "task_sha256": "2" * 64},
    ]
    workload_content = json.dumps({
        "schema": "aetherstack.trial-workload-definition/1",
        "workload": "Synthetic matched operator workload",
        "tasks": task_specs,
    }, sort_keys=True).encode()
    workload_hash = hashlib.sha256(workload_content).hexdigest()
    eligible_content = json.dumps({
        "schema": "aetherstack.eligible-task-manifest/1",
        "workload_definition_sha256": workload_hash,
        "eligible_task_ids": [item["task_id"] for item in task_specs],
    }, sort_keys=True).encode()
    eligible_hash = hashlib.sha256(eligible_content).hexdigest()
    split_content = json.dumps({
        "schema": "aetherstack.held-out-split-manifest/1",
        "eligible_task_manifest_sha256": eligible_hash,
        "held_out_task_ids": [task_specs[-1]["task_id"]],
    }, sort_keys=True).encode()
    for role, content in (
        ("workload_definition", workload_content),
        ("eligible_task_manifest", eligible_content),
        ("held_out_split_manifest", split_content),
    ):
        artifact = role_artifacts[role]
        (source_root / artifact["reference"]).write_bytes(content)
        artifact["sha256"] = hashlib.sha256(content).hexdigest()

    role_hashes = {item["role"]: item["sha256"] for item in artifacts}
    role_references = {item["role"]: item["reference"] for item in artifacts}
    arm_roles = {
        "incumbent": "incumbent_policy",
        "servingPlanner": "serving_planner_policy",
        "aetherstack": "aetherstack_policy",
    }
    policy_configurations = {
        arm: {
            "source_reference": role_references[role],
            "source_sha256": role_hashes[role],
            **({"policy_id": f"synthetic-{arm}", "version": "synthetic-v1"}
               if preregistration_schema_version >= 4 else {}),
        }
        for arm, role in arm_roles.items()
    }
    preregistration = {
        "schema_version": preregistration_schema_version,
        "workload": "Synthetic matched operator workload",
        "acceptance_rule": "accept only successful synthetic checks",
        "deadline_rule": "fixed per-task deadline",
        "reversal_condition": "retain incumbent if the interval includes zero",
        "eligible_task_count": len(task_specs),
        "minimum_reduction_pct": 10,
        "minimum_acceptance_rate_pct": 90,
        "minimum_deadline_rate_pct": 90,
        "acceptance_noninferiority_margin_pct": 5,
        "deadline_noninferiority_margin_pct": 5,
        **({"verifier_quality_thresholds": None} if preregistration_schema_version >= 5 else {}),
        **({"lab09_scenario_configuration": {
            "interactive_batch_size": 64,
            "large_model_single_sample_success_pct": 62,
            "compact_model_single_sample_success_pct": 28,
            "compact_attempt_cost_ratio": 0.035,
            "test_time_samples": 8,
            "verifier_noise_penalty_pct": 35,
        }} if preregistration_schema_version >= 6 else {}),
        "bootstrap_seed": 42,
        "predicted_policy": "aetherstack",
        "prediction_rationale": "Synthetic fixture only.",
        "initial_operator_choice": "retain_incumbent",
        "planned_matched_block_count": 2,
        "policy_configurations": policy_configurations,
        "frozen_trial_protocol_sha256": None,
    }
    for arm, role in arm_roles.items():
        config = {"synthetic_mode": arm, "temperature": 0}
        canonical_config = (json.dumps(config, sort_keys=True, separators=(",", ":")) + "\n").encode()
        source = {
            "schema": "aetherstack.policy-config-source/1",
            "arm": arm,
            "source_reference": policy_configurations[arm]["source_reference"],
            "policy_id": policy_configurations[arm].get("policy_id", f"synthetic-{arm}"),
            "version": policy_configurations[arm].get("version", "synthetic-v1"),
            "configuration": config,
            "configuration_sha256": hashlib.sha256(canonical_config).hexdigest(),
        }
        content = json.dumps(source, sort_keys=True).encode()
        artifact = role_artifacts[role]
        (source_root / artifact["reference"]).write_bytes(content)
        artifact["sha256"] = hashlib.sha256(content).hexdigest()
        policy_configurations[arm]["source_sha256"] = artifact["sha256"]
    role_hashes = {item["role"]: item["sha256"] for item in artifacts}
    gate_sources = {
        "acceptance_rubric": {
            "schema": "aetherstack.acceptance-rubric/1",
            "acceptance_rule": preregistration["acceptance_rule"],
            "review_criteria": ["synthetic checks pass"],
            "adjudication_rule": "synthetic reviewer resolves disagreement",
        },
        "deadline_policy": {
            "schema": "aetherstack.deadline-policy/1",
            "deadline_rule": preregistration["deadline_rule"],
            "clock_start": "synthetic task start",
            "late_task_treatment": "count as not on time",
            "per_task_deadline_seconds": 60,
        },
        "safety_resource_policy": {
            "schema": "aetherstack.safety-resource-policy/1",
            "constraints": [{
                "constraint_id": "synthetic-stop", "description": "stop on synthetic failure",
                "enforcement": "stop_condition",
            }],
        },
        "cost_rate_card": {
            "schema": "aetherstack.cost-rate-card/1", "currency": "USD",
            "rates": [{"resource": "synthetic-runtime", "unit": "second", "unit_cost_usd": 0.01}],
        },
        "environment_snapshot": {
            "schema": "aetherstack.environment-snapshot/1",
            "components": [{"component": "synthetic-image", "revision_sha256": "3" * 64}],
        },
        "model_toolchain_manifest": {
            "schema": "aetherstack.model-toolchain-manifest/1",
            "components": [
                {"role": "model", "version": "test-v1", "artifact_sha256": "4" * 64},
                {"role": "harness", "version": "test-v1", "artifact_sha256": "5" * 64},
                {"role": "tool", "version": "test-v1", "artifact_sha256": "6" * 64},
                {"role": "executor_signing_key", "version": "synthetic-test-key-v1",
                 "artifact_sha256": SYNTHETIC_EXECUTOR_PUBLIC_SHA256},
                {"role": "executor_custody_trust_manifest", "version": "synthetic-test-policy-v1",
                 "artifact_sha256": custody_trust_sha256 or SYNTHETIC_EXECUTOR_CUSTODY_TRUST_SHA256},
                *additional_toolchain_components,
            ],
        },
    }
    for role, source in gate_sources.items():
        content = json.dumps(source, sort_keys=True).encode()
        artifact = role_artifacts[role]
        (source_root / artifact["reference"]).write_bytes(content)
        artifact["sha256"] = hashlib.sha256(content).hexdigest()
    role_hashes = {item["role"]: item["sha256"] for item in artifacts}
    preregistration_digest = hashlib.sha256(canonical_preregistration_bytes(preregistration)).hexdigest()
    config_digest = policy_configuration_manifest_sha256(policy_configurations)
    config_text = "; ".join(
        f"{arm}: "
        + (f"{value['policy_id']} version={value['version']} " if preregistration_schema_version >= 4 else "")
        + f"{value['source_reference']} SHA-256 {value['source_sha256']}"
        for arm, value in policy_configurations.items()
    )
    protocol = "\n".join([
        "# Synthetic protocol",
        "| Field | Required value |",
        "|---|---|",
        f"| Workload and task population | {preregistration['workload']} |",
        f"| Workload definition SHA-256 | {role_hashes['workload_definition']} |",
        f"| Eligible task manifest SHA-256 | {role_hashes['eligible_task_manifest']} |",
        f"| Held-out split manifest SHA-256 | {role_hashes['held_out_split_manifest']} |",
        f"| Eligible task count | {preregistration['eligible_task_count']} |",
        f"| Acceptance rule | {preregistration['acceptance_rule']} |",
        f"| Acceptance rubric SHA-256 | {role_hashes['acceptance_rubric']} |",
        f"| Deadline rule | {preregistration['deadline_rule']} |",
        f"| Deadline policy SHA-256 | {role_hashes['deadline_policy']} |",
        f"| Reversal condition | {preregistration['reversal_condition']} |",
        f"| Safety/resource policy SHA-256 | {role_hashes['safety_resource_policy']} |",
        f"| Cost rate card SHA-256 | {role_hashes['cost_rate_card']} |",
        f"| Environment snapshot SHA-256 | {role_hashes['environment_snapshot']} |",
        f"| Model/toolchain manifest SHA-256 | {role_hashes['model_toolchain_manifest']} |",
        f"| Minimum worthwhile cost improvement | {preregistration['minimum_reduction_pct']}% |",
        f"| Acceptance non-inferiority margin | {preregistration['acceptance_noninferiority_margin_pct']}% |",
        f"| Deadline non-inferiority margin | {preregistration['deadline_noninferiority_margin_pct']}% |",
        "| Verifier maximum false-accept upper 95% | [not registered] |",
        "| Verifier maximum false-reject upper 95% | [not registered] |",
        "| Lab 09 scenario configuration | " + (
            canonical_lab09_scenario_configuration(preregistration["lab09_scenario_configuration"])
            if preregistration_schema_version >= 6 else "[not registered]"
        ) + " |",
        f"| Planned independent matched-block count | {preregistration['planned_matched_block_count']} |",
        "| Bootstrap method and seed | paired block bootstrap; seed=42 |",
        f"| Three arm policy configurations | {config_text} |",
        f"| Three-arm configuration manifest SHA-256 | {config_digest} |",
        f"| Workbench preregistration SHA-256 | {preregistration_digest} |",
        "",
    ]).encode()
    protocol_hash = hashlib.sha256(protocol).hexdigest()
    preregistration["frozen_trial_protocol_sha256"] = protocol_hash
    preregistration_bytes = json.dumps(preregistration, sort_keys=True).encode()
    payloads["frozen_trial_protocol"] = (role_references["frozen_trial_protocol"], protocol)
    payloads["frozen_workbench_preregistration"] = (
        role_references["frozen_workbench_preregistration"], preregistration_bytes,
    )
    for role in ("frozen_trial_protocol", "frozen_workbench_preregistration"):
        reference, content = payloads[role]
        (source_root / reference).write_bytes(content)
        for item in artifacts:
            if item["role"] == role:
                item["sha256"] = hashlib.sha256(content).hexdigest()
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "trial_id": "synthetic-trial-01",
        "protocol_sha256": protocol_hash,
        "workbench_preregistration_sha256": next(item["sha256"] for item in artifacts if item["role"] == "frozen_workbench_preregistration"),
        "artifacts": artifacts,
    }
    manifest_path = tmp_path / "trial-input-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return source_root, manifest_path, manifest


def test_source_pinned_trial_manifest_verifies_without_authorizing_execution(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(manifest)

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert report["issues"] == []
    assert report["source_pins_verified"] is True
    assert report["executor_signing_key_sha256"] == SYNTHETIC_EXECUTOR_PUBLIC_SHA256
    assert report["executor_custody_trust_manifest_sha256"] == SYNTHETIC_EXECUTOR_CUSTODY_TRUST_SHA256
    verified_by_role = {item["role"]: item["sha256"] for item in report["verified_sources"]}
    context = {
        "schema": "aetherstack.execution-context/1",
        "cost_rate_card_sha256": verified_by_role["cost_rate_card"],
        "environment_snapshot_sha256": verified_by_role["environment_snapshot"],
        "model_toolchain_manifest_sha256": verified_by_role["model_toolchain_manifest"],
    }
    expected_context_digest = hashlib.sha256(
        (json.dumps(context, sort_keys=True, separators=(",", ":")) + "\n").encode()
    ).hexdigest()
    assert report["execution_context_sha256"] == expected_context_digest
    assert report["required_source_count"] == len(REQUIRED_ROLES)
    assert report["verified_source_count"] == len(REQUIRED_ROLES)
    assert report["issues"] == []
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["eligible_for_held_out_execution"] is False


def test_cli_binds_optional_synthetic_source_evidence_without_opening_gates(tmp_path, monkeypatch, capsys):
    from scripts.source_evidence_contract import build_receipt

    source_root, manifest_path, _ = write_manifest(tmp_path)
    content = b"synthetic source evidence for mechanics only\n"
    receipt = build_receipt(metadata={
        "evidence_id": "synthetic-intake-1",
        "source_reference": "fixture://synthetic/intake-1",
        "source_class": "synthetic",
        "retrieved_at": "2026-12-05T00:00:00+00:00",
        "retrieved_by": "test-fixture",
        "retrieval_method": "synthetic_fixture",
        "inspection_scope": "complete_source_read",
        "data_rights": {
            "status": "not_applicable_synthetic",
            "authorized_uses": ["synthetic_validation"],
            "basis_reference": None, "decision_owner": None,
            "decided_at": None, "authority_sha256": None,
        },
    }, content=content)
    receipt_path = tmp_path / "source-receipt.json"
    content_path = tmp_path / "source-content.txt"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    content_path.write_bytes(content)
    monkeypatch.setattr(sys, "argv", ["preflight_trial_inputs.py", str(manifest_path),
        "--source-root", str(source_root), "--source-evidence-receipt", str(receipt_path),
        "--source-evidence-content", str(content_path), "--source-evidence-use", "synthetic_validation"])

    assert trial_input_preflight_module.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["source_evidence"]["status"] == "content_digest_matched"
    assert report["source_evidence"]["source_class"] == "synthetic"
    assert report["source_evidence"]["data_rights_cryptographically_verified"] is False
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["eligible_for_held_out_execution"] is False


def test_executor_key_replacement_fails_closed_when_rotation_approval_is_missing(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    toolchain_artifact = next(item for item in manifest["artifacts"]
                              if item["role"] == "model_toolchain_manifest")
    toolchain_path = source_root / toolchain_artifact["reference"]
    toolchain = json.loads(toolchain_path.read_text(encoding="utf-8"))
    toolchain["components"].append({
        "role": "executor_previous_signing_key",
        "version": "synthetic-previous-key-v0",
        "artifact_sha256": "a" * 64,
    })
    toolchain_bytes = json.dumps(toolchain, sort_keys=True).encode()
    toolchain_path.write_bytes(toolchain_bytes)
    toolchain_artifact["sha256"] = hashlib.sha256(toolchain_bytes).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert report["source_pins_verified"] is False
    assert report["executor_key_rotation_status"] == "blocked_approval_missing"
    assert {issue["code"] for issue in report["issues"]} >= {
        "executor_key_rotation_approval_missing",
    }
    assert report["eligible_for_held_out_execution"] is False
    assert report["frozen_registration_verified"] is None
    assert "reference" not in json.dumps(report)
    assert "synthetic-trial-01" not in json.dumps(report)


def test_v4_preregistration_policy_ids_and_versions_verify_end_to_end(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path, preregistration_schema_version=4)

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert report["source_pins_verified"] is True
    assert report["issues"] == []
    assert report["held_out_execution_authorized"] is False
    assert report["eligible_for_held_out_execution"] is False
    assert report["frozen_registration_verified"] is None
    preregistration_reference = next(
        item["reference"] for item in manifest["artifacts"]
        if item["role"] == "frozen_workbench_preregistration"
    )
    preregistration = json.loads((source_root / preregistration_reference).read_text(encoding="utf-8"))
    assert all("policy_id" in config and "version" in config
               for config in preregistration["policy_configurations"].values())


@pytest.mark.parametrize("schema_version", [3, 4, 5, 6])
def test_frozen_registration_bundle_passes_role_map_builder_and_preflight(tmp_path, schema_version):
    source_root, manifest_path, manifest = write_manifest(
        tmp_path, preregistration_schema_version=schema_version,
    )
    artifacts = {item["role"]: item for item in manifest["artifacts"]}
    protocol_path = source_root / artifacts["frozen_trial_protocol"]["reference"]
    preregistration_path = source_root / artifacts["frozen_workbench_preregistration"]["reference"]
    readiness = inspect_protocol(protocol_path)
    with protocol_path.open("ab") as protocol_file:
        for field in readiness["missing_required_fields"]:
            value = (
                "[not registered]"
                if field in {
                    "Verifier maximum false-accept upper 95%",
                    "Verifier maximum false-reject upper 95%",
                }
                else "Synthetic fixture only; no production or authorization claim."
            )
            protocol_file.write(
                f"| {field} | {value} |\n".encode()
            )
    preregistration = json.loads(preregistration_path.read_text(encoding="utf-8"))
    preregistration["frozen_trial_protocol_sha256"] = None
    preregistration_path.write_text(json.dumps(preregistration), encoding="utf-8")
    frozen = freeze_protocol(
        protocol_path, tmp_path / "frozen-registrations", tenant_id="synthetic-team",
        workbench_preregistration_json=preregistration_path,
    )
    frozen_dir = Path(frozen["registration_dir"])
    protocol_target = source_root / artifacts["frozen_trial_protocol"]["reference"]
    protocol_target.write_bytes((frozen_dir / "protocol.md").read_bytes())
    artifacts["frozen_trial_protocol"]["sha256"] = hashlib.sha256(protocol_target.read_bytes()).hexdigest()
    linked_preregistration = json.loads(
        (frozen_dir / "workbench-preregistration.json").read_text(encoding="utf-8")
    )
    linked_preregistration["frozen_trial_protocol_sha256"] = frozen["protocol_sha256"]
    preregistration_target = source_root / artifacts["frozen_workbench_preregistration"]["reference"]
    preregistration_target.write_text(
        json.dumps(linked_preregistration, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    artifacts["frozen_workbench_preregistration"]["sha256"] = hashlib.sha256(
        preregistration_target.read_bytes()
    ).hexdigest()
    frozen_manifest = json.loads((frozen_dir / "manifest.json").read_text(encoding="utf-8"))
    assert frozen_manifest["data_rights_verified"] is False
    assert frozen_manifest["execution_authorized"] is False
    role_map_path = tmp_path / "frozen-role-map.json"
    role_map_path.write_text(json.dumps({
        "schema": "aetherstack.trial-input-role-map/1",
        "trial_id": manifest["trial_id"],
        "artifacts": [
            {"role": role, "reference": artifacts[role]["reference"]}
            for role in REQUIRED_ROLES
        ],
    }), encoding="utf-8")
    manifest_path.write_bytes(
        build_trial_input_manifest(role_map_path=role_map_path, source_root=source_root)
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    report = verify_trial_input_manifest(
        manifest_path=manifest_path, source_root=source_root,
        frozen_registration_root=tmp_path / "frozen-registrations", tenant_id="synthetic-team",
    )

    assert report["issues"] == []
    assert report["source_pins_verified"] is True
    assert report["required_source_count"] == report["verified_source_count"] == len(REQUIRED_ROLES)
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["eligible_for_held_out_execution"] is False
    assert report["frozen_registration_verified"] is True
    assert "synthetic-incumbent" not in json.dumps(report)
    frozen_preregistration = json.loads(
        (source_root / artifacts["frozen_workbench_preregistration"]["reference"])
        .read_text(encoding="utf-8")
    )
    assert frozen_preregistration["schema_version"] == schema_version
    frozen_protocol = (frozen_dir / "protocol.md").read_text(encoding="utf-8")
    if schema_version == 4:
        assert frozen_preregistration["policy_configurations"]["incumbent"]["policy_id"] == "synthetic-incumbent"
    if schema_version == 6:
        Draft202012Validator(json.loads(PREREGISTRATION_V6_SCHEMA.read_text(encoding="utf-8"))).validate(
            frozen_preregistration
        )
        assert frozen_preregistration["lab09_scenario_configuration"]["interactive_batch_size"] == 64
        assert '| Lab 09 scenario configuration | {"compact_attempt_cost_ratio":0.035,"compact_model_single_sample_success_pct":28.0,"interactive_batch_size":64,"large_model_single_sample_success_pct":62.0,"test_time_samples":8,"verifier_noise_penalty_pct":35.0} |' in frozen_protocol
        with pytest.raises(ValueError, match="Lab 09 scenario configuration.*does not match"):
            validate_protocol_gate_consistency(
                frozen_protocol.replace('"interactive_batch_size":64', '"interactive_batch_size":63').encode(),
                frozen_preregistration,
            )
    if schema_version == 5:
        validate_protocol_gate_consistency(
            frozen_protocol.replace(next(line for line in frozen_protocol.splitlines()
                                          if line.startswith("| Lab 09 scenario configuration |")) + "\n", "").encode(),
            frozen_preregistration,
        )
    assert frozen_preregistration["frozen_trial_protocol_sha256"] == frozen["protocol_sha256"]
    verified_frozen = verify_frozen_trial_registration(
        tmp_path / "frozen-registrations", frozen["protocol_sha256"],
        frozen_manifest["tenant_namespace"], expected_preregistration=frozen_preregistration,
    )
    assert verified_frozen["frozen_trial_protocol_sha256"] == frozen["protocol_sha256"]
    assert verified_frozen["tenant_namespace"] == frozen_manifest["tenant_namespace"]
    partial_options = subprocess.run(
        [
            sys.executable, str(ROOT / "scripts/preflight_trial_inputs.py"), str(manifest_path),
            "--source-root", str(source_root), "--frozen-registration-root",
            str(tmp_path / "frozen-registrations"),
        ], capture_output=True, text=True, check=False,
    )
    assert partial_options.returncode == 2
    assert "must be supplied together" in partial_options.stderr
    cli = subprocess.run(
        [
            sys.executable, str(ROOT / "scripts/preflight_trial_inputs.py"), str(manifest_path),
            "--source-root", str(source_root),
            "--frozen-registration-root", str(tmp_path / "frozen-registrations"),
            "--tenant-id", "synthetic-team",
        ], capture_output=True, text=True, check=False,
    )
    assert cli.returncode == 0, cli.stderr
    cli_report = json.loads(cli.stdout)
    assert cli_report["frozen_registration_verified"] is True
    assert cli_report["eligible_for_held_out_execution"] is False
    assert "synthetic-incumbent" not in cli.stdout

    (frozen_dir / "protocol.md").write_text("tampered synthetic protocol", encoding="utf-8")
    tampered = verify_trial_input_manifest(
        manifest_path=manifest_path, source_root=source_root,
        frozen_registration_root=tmp_path / "frozen-registrations", tenant_id="synthetic-team",
    )
    assert tampered["frozen_registration_verified"] is False
    assert tampered["source_pins_verified"] is False
    assert {issue["code"] for issue in tampered["issues"]} == {"frozen_registration_bundle_mismatch"}
    assert tampered["eligible_for_held_out_execution"] is False


def test_source_pin_mismatch_fails_closed_without_disclosing_path(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    target = source_root / manifest["artifacts"][4]["reference"]
    target.write_text("changed synthetic bytes", encoding="utf-8")

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert report["source_pins_verified"] is False
    assert report["execution_context_sha256"] is None
    assert {item["code"] for item in report["issues"]} >= {"source_hash_mismatch"}
    assert str(target) not in json.dumps(report)
    assert report["held_out_execution_authorized"] is False


def test_role_map_builds_exact_manifest_and_rejects_duplicates(tmp_path):
    template = json.loads(ROLE_MAP_TEMPLATE.read_text(encoding="utf-8"))
    role_map_schema = json.loads(ROLE_MAP_SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator(role_map_schema).validate(template)
    assert {entry["role"] for entry in template["artifacts"]} == set(REQUIRED_ROLES)

    source_root, manifest_path, manifest = write_manifest(tmp_path)
    role_map = {
        "schema": "aetherstack.trial-input-role-map/1",
        "trial_id": manifest["trial_id"],
        "artifacts": [
            {"role": item["role"], "reference": item["reference"]}
            for item in manifest["artifacts"]
        ],
    }
    role_map_path = tmp_path / "role-map.json"
    role_map_path.write_text(json.dumps(role_map), encoding="utf-8")
    Draft202012Validator(role_map_schema).validate(role_map)

    built = json.loads(build_trial_input_manifest(role_map_path=role_map_path, source_root=source_root))
    assert built == manifest
    built_bytes = build_trial_input_manifest(role_map_path=role_map_path, source_root=source_root)
    reversed_role_map_path = tmp_path / "reversed-role-map.json"
    role_map["artifacts"] = list(reversed(role_map["artifacts"]))
    reversed_role_map_path.write_text(json.dumps(role_map), encoding="utf-8")
    assert build_trial_input_manifest(
        role_map_path=reversed_role_map_path, source_root=source_root,
    ) == built_bytes
    role_map["artifacts"] = list(reversed(role_map["artifacts"]))
    role_map_path.write_text(json.dumps(role_map), encoding="utf-8")
    generated_path = tmp_path / "generated-manifest.json"
    cli = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trial_input_manifest.py"), str(role_map_path),
         "--source-root", str(source_root), "--output", str(generated_path)],
        capture_output=True, text=True, check=False,
    )
    assert cli.returncode == 0, cli.stderr
    assert json.loads(generated_path.read_text(encoding="utf-8")) == manifest
    assert generated_path.stat().st_mode & 0o777 == 0o600
    assert verify_trial_input_manifest(
        manifest_path=generated_path, source_root=source_root,
    )["verified_source_count"] == len(REQUIRED_ROLES)
    original_generated_bytes = generated_path.read_bytes()
    dry_run = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trial_input_manifest.py"), str(role_map_path),
         "--source-root", str(source_root), "--dry-run"],
        capture_output=True, check=False,
    )
    assert dry_run.returncode == 0, dry_run.stderr.decode()
    assert json.loads(dry_run.stdout) == manifest
    assert generated_path.read_bytes() == original_generated_bytes


    changed_role_map = {**role_map, "trial_id": "synthetic-trial-revised"}
    role_map_path.write_text(json.dumps(changed_role_map), encoding="utf-8")
    diff = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trial_input_manifest.py"), str(role_map_path),
         "--source-root", str(source_root), "--diff-to", str(generated_path)],
        capture_output=True, text=True, check=False,
    )
    assert diff.returncode == 0, diff.stderr
    assert '"trial_id": "synthetic-trial-revised"' in diff.stdout
    assert generated_path.read_bytes() == original_generated_bytes

    role_map_path.write_text(json.dumps(role_map), encoding="utf-8")
    rerun = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trial_input_manifest.py"), str(role_map_path),
         "--source-root", str(source_root), "--output", str(generated_path)],
        capture_output=True, text=True, check=False,
    )
    assert rerun.returncode == 2
    assert generated_path.read_bytes() == original_generated_bytes

    duplicate_map = {**role_map, "artifacts": role_map["artifacts"][:-1] + [role_map["artifacts"][0]]}
    role_map_path.write_text(json.dumps(duplicate_map), encoding="utf-8")
    with pytest.raises(ValueError, match="role_map_must_contain_each_required_role_once|invalid_or_duplicate_role_reference"):
        build_trial_input_manifest(role_map_path=role_map_path, source_root=source_root)

    unsafe_map = {**role_map, "artifacts": [dict(item) for item in role_map["artifacts"]]}
    unsafe_map["artifacts"][0]["reference"] = "pins/symlinked-protocol.json"
    (source_root / "pins/symlinked-protocol.json").symlink_to(
        source_root / role_map["artifacts"][0]["reference"],
    )
    role_map_path.write_text(json.dumps(unsafe_map), encoding="utf-8")
    with pytest.raises(ValueError, match="source_unreadable:frozen_trial_protocol"):
        build_trial_input_manifest(role_map_path=role_map_path, source_root=source_root)
    unreadable_output = tmp_path / "unreadable-output.json"
    unreadable_cli = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trial_input_manifest.py"), str(role_map_path),
         "--source-root", str(source_root), "--output", str(unreadable_output)],
        capture_output=True, text=True, check=False,
    )
    assert unreadable_cli.returncode == 2
    assert not unreadable_output.exists()

    role_map_path.write_bytes(b" " * (1024 * 1024 + 1))
    oversized_output = tmp_path / "oversized-output.json"
    oversized_cli = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_trial_input_manifest.py"), str(role_map_path),
         "--source-root", str(source_root), "--output", str(oversized_output)],
        capture_output=True, text=True, check=False,
    )
    assert oversized_cli.returncode == 2
    assert not oversized_output.exists()


def test_role_map_accepts_optional_executor_rotation_approval_source(tmp_path):
    source_root, _, manifest = write_manifest(tmp_path)
    proof_path = source_root / "pins/rotation-approval.json"
    proof_path.write_text("synthetic placeholder; replaced by the detached-signature assembly flow")
    role_map = {
        "schema": "aetherstack.trial-input-role-map/1",
        "trial_id": manifest["trial_id"],
        "artifacts": [
            {"role": item["role"], "reference": item["reference"]}
            for item in manifest["artifacts"]
        ] + [{"role": "executor_key_rotation_approval", "reference": "pins/rotation-approval.json"}],
    }
    role_map_path = tmp_path / "rotation-role-map.json"
    role_map_path.write_text(json.dumps(role_map))
    Draft202012Validator(json.loads(ROLE_MAP_SCHEMA.read_text())).validate(role_map)
    built = json.loads(build_trial_input_manifest(role_map_path=role_map_path, source_root=source_root))
    proof = next(item for item in built["artifacts"] if item["role"] == "executor_key_rotation_approval")
    assert proof["sha256"] == hashlib.sha256(proof_path.read_bytes()).hexdigest()
    assert len(built["artifacts"]) == len(REQUIRED_ROLES) + 1


def test_manifest_builder_rejects_invalid_output_schema_before_publication(tmp_path, monkeypatch):
    source_root, _, manifest = write_manifest(tmp_path)
    role_map_path = tmp_path / "role-map.json"
    role_map_path.write_text(json.dumps({
        "schema": "aetherstack.trial-input-role-map/1",
        "trial_id": manifest["trial_id"],
        "artifacts": [
            {"role": item["role"], "reference": item["reference"]}
            for item in manifest["artifacts"]
        ],
    }), encoding="utf-8")
    invalid_schema_path = tmp_path / "invalid-schema.json"
    invalid_schema_path.write_text('{"type": "unsupported"}', encoding="utf-8")
    monkeypatch.setattr(manifest_builder_module, "MANIFEST_SCHEMA_PATH", invalid_schema_path)

    with pytest.raises(ValueError, match="generated_manifest_schema_invalid"):
        build_trial_input_manifest(role_map_path=role_map_path, source_root=source_root)


@pytest.mark.parametrize("corruption", ["invalid_schema", "duplicate_template_key", "missing_role"])
def test_smoke_runner_rejects_corrupted_role_map_contract_before_tests(
    tmp_path, monkeypatch, capsys, corruption,
):
    schema_path = tmp_path / "role-map-schema.json"
    template_path = tmp_path / "role-map-template.json"
    schema_path.write_bytes(ROLE_MAP_SCHEMA.read_bytes())
    template_path.write_bytes(ROLE_MAP_TEMPLATE.read_bytes())
    if corruption == "invalid_schema":
        schema_path.write_text('{"type": "not-a-valid-schema"}', encoding="utf-8")
    elif corruption == "duplicate_template_key":
        template_path.write_text(
            ROLE_MAP_TEMPLATE.read_text(encoding="utf-8").replace(
                '"schema": "aetherstack.trial-input-role-map/1",',
                '"schema": "aetherstack.trial-input-role-map/1",\n  "schema": "duplicate",',
                1,
            ),
            encoding="utf-8",
        )
    else:
        template = json.loads(template_path.read_text(encoding="utf-8"))
        template["artifacts"].pop()
        template_path.write_text(json.dumps(template), encoding="utf-8")
    monkeypatch.setattr(trial_smoke_module, "ROLE_MAP_SCHEMA", schema_path)
    monkeypatch.setattr(trial_smoke_module, "ROLE_MAP_TEMPLATE", template_path)
    monkeypatch.setattr(
        trial_smoke_module.subprocess, "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("pytest must not run")),
    )

    result = trial_smoke_module.main()

    captured = capsys.readouterr()
    assert result == 2
    assert captured.out == ""
    assert "trial input" in captured.err


@pytest.mark.parametrize("missing_dependency", ["pytest", "jsonschema"])
def test_smoke_runner_reports_missing_dependencies_without_summary(
    monkeypatch, capsys, missing_dependency,
):
    monkeypatch.setattr(
        trial_smoke_module.importlib.util, "find_spec",
        lambda name: None if name == missing_dependency else object(),
    )
    monkeypatch.setattr(
        trial_smoke_module.subprocess, "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("tests must not run")),
    )

    result = trial_smoke_module.main()

    captured = capsys.readouterr()
    assert result == 2
    assert captured.out == ""
    assert captured.err.strip() == "trial input smoke requires pytest and jsonschema"


def test_trial_manifest_rejects_duplicate_roles_and_path_traversal(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    duplicate = dict(manifest["artifacts"][0])
    duplicate["reference"] = "../../outside.json"
    manifest["artifacts"].append(duplicate)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(item["code"] == "duplicate_role" for item in report["issues"])
    assert report["source_pins_verified"] is False
    assert report["eligible_for_held_out_execution"] is False


def test_trial_manifest_source_reads_reject_symlinked_inputs(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    artifact = manifest["artifacts"][0]
    source = source_root / artifact["reference"]
    outside = tmp_path / "outside.json"
    outside.write_text("synthetic", encoding="utf-8")
    source.unlink()
    source.symlink_to(outside)

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(item == {"role": artifact["role"], "code": "source_unreadable"} for item in report["issues"])
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False


def test_trial_manifest_rejects_duplicate_properties_and_authorization_claims(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    manifest_path.write_text('{"schema":"aetherstack.trial-input-manifest/1","schema":"duplicate"}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON property"):
        verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    manifest["authorization"] = {"data_rights_verified": True, "held_out_execution_authorized": True}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported"):
        verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)


def test_trial_input_preflight_cli_emits_only_hashes_and_closed_gates(tmp_path, monkeypatch, capsys):
    source_root, manifest_path, _ = write_manifest(tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "preflight_trial_inputs.py", str(manifest_path), "--source-root", str(source_root),
    ])

    assert trial_input_preflight_module.main() == 0
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["source_pins_verified"] is True
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False
    assert report["eligible_for_held_out_execution"] is False
    assert str(source_root) not in output
    assert "synthetic-trial-01" not in output


def _replace_source(source_root, manifest_path, manifest, role, content):
    artifact = next(item for item in manifest["artifacts"] if item["role"] == role)
    (source_root / artifact["reference"]).write_bytes(content)
    artifact["sha256"] = hashlib.sha256(content).hexdigest()
    if role == "frozen_workbench_preregistration":
        manifest["workbench_preregistration_sha256"] = artifact["sha256"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def test_trial_manifest_rejects_preregistration_gate_drift(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    preregistration_artifact = next(
        item for item in manifest["artifacts"]
        if item["role"] == "frozen_workbench_preregistration"
    )
    preregistration_path = source_root / preregistration_artifact["reference"]
    preregistration = json.loads(preregistration_path.read_text(encoding="utf-8"))
    preregistration["deadline_rule"] = "silently relaxed synthetic deadline"
    _replace_source(
        source_root, manifest_path, manifest,
        "frozen_workbench_preregistration",
        json.dumps(preregistration, sort_keys=True).encode(),
    )

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(
        item["code"] == "protocol_preregistration_semantics_mismatch"
        for item in report["issues"]
    )
    assert report["source_pins_verified"] is False
    assert report["held_out_execution_authorized"] is False


def test_trial_manifest_rejects_policy_source_disagreement(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    policy_artifact = next(
        item for item in manifest["artifacts"] if item["role"] == "incumbent_policy"
    )
    policy_path = source_root / policy_artifact["reference"]
    policy_path.write_bytes(b'{"synthetic":"changed policy"}')
    policy_artifact["sha256"] = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(
        item["role"] == "incumbent_policy"
        and item["code"] == "policy_source_digest_differs_from_preregistration"
        for item in report["issues"]
    )
    assert report["source_pins_verified"] is False
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False


def test_trial_sources_match_public_schemas_without_disclosing_task_ids(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert report["source_pins_verified"] is True
    encoded_report = json.dumps(report)
    assert "synthetic-task-1" not in encoded_report
    assert "synthetic-task-2" not in encoded_report
    for role, schema_path in SOURCE_SCHEMAS.items():
        artifact = next(item for item in manifest["artifacts"] if item["role"] == role)
        source = json.loads((source_root / artifact["reference"]).read_text(encoding="utf-8"))
        Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8"))).validate(source)


def test_trial_manifest_rejects_eligible_denominator_drift(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    artifact = next(item for item in manifest["artifacts"] if item["role"] == "eligible_task_manifest")
    path = source_root / artifact["reference"]
    eligible = json.loads(path.read_text(encoding="utf-8"))
    eligible["eligible_task_ids"] = ["synthetic-task-1"]
    _replace_source(source_root, manifest_path, manifest, "eligible_task_manifest", json.dumps(eligible).encode())

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(item["code"] == "protocol_preregistration_semantics_mismatch" for item in report["issues"])
    assert "synthetic-task-1" not in json.dumps(report)
    assert report["eligible_for_held_out_execution"] is False


def test_trial_manifest_rejects_held_out_task_outside_eligible_population(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    artifact = next(item for item in manifest["artifacts"] if item["role"] == "held_out_split_manifest")
    path = source_root / artifact["reference"]
    split = json.loads(path.read_text(encoding="utf-8"))
    split["held_out_task_ids"] = ["unknown-private-task"]
    _replace_source(source_root, manifest_path, manifest, "held_out_split_manifest", json.dumps(split).encode())

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(item["code"] == "protocol_preregistration_semantics_mismatch" for item in report["issues"])
    assert "unknown-private-task" not in json.dumps(report)
    assert report["data_rights_verified"] is False
    assert report["held_out_execution_authorized"] is False


def test_trial_manifest_rejects_acceptance_rubric_gate_drift(tmp_path):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    artifact = next(item for item in manifest["artifacts"] if item["role"] == "acceptance_rubric")
    rubric = json.loads((source_root / artifact["reference"]).read_text(encoding="utf-8"))
    rubric["acceptance_rule"] = "changed synthetic acceptance rule"
    _replace_source(source_root, manifest_path, manifest, "acceptance_rubric", json.dumps(rubric).encode())

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(item["code"] == "protocol_preregistration_semantics_mismatch" for item in report["issues"])
    assert "changed synthetic acceptance rule" not in json.dumps(report)
    assert report["data_rights_verified"] is False
    assert report["eligible_for_held_out_execution"] is False


@pytest.mark.parametrize(
    ("field", "replacement"),
    (("arm", "aetherstack"), ("source_reference", "pins/other-policy.json")),
)
def test_trial_manifest_rejects_policy_arm_or_reference_mismatch_without_exposing_configuration(
    tmp_path, field, replacement,
):
    source_root, manifest_path, manifest = write_manifest(tmp_path)
    artifact = next(item for item in manifest["artifacts"] if item["role"] == "serving_planner_policy")
    path = source_root / artifact["reference"]
    policy = json.loads(path.read_text(encoding="utf-8"))
    policy[field] = replacement
    _replace_source(source_root, manifest_path, manifest, "serving_planner_policy", json.dumps(policy).encode())

    report = verify_trial_input_manifest(manifest_path=manifest_path, source_root=source_root)

    assert any(item["code"] == "protocol_preregistration_semantics_mismatch" for item in report["issues"])
    assert any(item["code"] == "policy_source_digest_differs_from_preregistration" for item in report["issues"])
    assert "synthetic-servingPlanner" not in json.dumps(report)
    assert "synthetic_mode" not in json.dumps(report)
    assert report["held_out_execution_authorized"] is False
