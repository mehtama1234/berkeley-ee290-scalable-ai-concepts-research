#!/usr/bin/env python3
"""Verify source pins for a proposed matched trial without granting execution authority."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.common.private_files import hash_file_no_follow, open_private_directory  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402
from app.backend.trial_registration import (  # noqa: E402
    canonical_preregistration_bytes,
    policy_configuration_manifest_sha256,
    protocol_field_value,
    validate_protocol_gate_consistency,
    verify_frozen_trial_registration,
)
from scripts.verify_executor_key_rotation_approval import verify_rotation_approval  # noqa: E402
from scripts.source_evidence_contract import verify_receipt as verify_source_evidence_receipt  # noqa: E402
from scripts.decision_review_registry_checkpoint import read_file  # noqa: E402

MANIFEST_SCHEMA = "aetherstack.trial-input-manifest/1"
EXECUTION_CONTEXT_SCHEMA = "aetherstack.execution-context/1"
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_TOTAL_SOURCE_BYTES = 256 * 1024 * 1024
REQUIRED_ROLES = (
    "frozen_trial_protocol",
    "frozen_workbench_preregistration",
    "workload_definition",
    "eligible_task_manifest",
    "held_out_split_manifest",
    "incumbent_policy",
    "serving_planner_policy",
    "aetherstack_policy",
    "acceptance_rubric",
    "deadline_policy",
    "safety_resource_policy",
    "cost_rate_card",
    "environment_snapshot",
    "model_toolchain_manifest",
)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COHORT_ROLES = ("workload_definition", "eligible_task_manifest", "held_out_split_manifest")
_POLICY_ROLE_TO_ARM = {
    "incumbent_policy": "incumbent",
    "serving_planner_policy": "servingPlanner",
    "aetherstack_policy": "aetherstack",
}
_POLICY_ROLES = tuple(_POLICY_ROLE_TO_ARM)
_SOURCE_PROTOCOL_FIELDS = {
    "workload_definition": "Workload definition SHA-256",
    "eligible_task_manifest": "Eligible task manifest SHA-256",
    "held_out_split_manifest": "Held-out split manifest SHA-256",
    "acceptance_rubric": "Acceptance rubric SHA-256",
    "deadline_policy": "Deadline policy SHA-256",
    "safety_resource_policy": "Safety/resource policy SHA-256",
    "cost_rate_card": "Cost rate card SHA-256",
    "environment_snapshot": "Environment snapshot SHA-256",
    "model_toolchain_manifest": "Model/toolchain manifest SHA-256",
}
_GATE_ROLES = tuple(role for role in _SOURCE_PROTOCOL_FIELDS if role not in _COHORT_ROLES)


def _strict_role_object(raw: bytes, *, schema: str, fields: set[str]) -> dict:
    value = _cohort_object(raw, required=fields, schema=schema)
    return value


def _bounded_text(value: object, *, field: str, limit: int = 500) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must be non-empty bounded text")
    return value


def _validate_gate_sources(preregistration: dict, protocol_bytes: bytes,
                           payloads: dict[str, bytes], role_hashes: dict[str, str]) -> None:
    acceptance = _strict_role_object(
        payloads["acceptance_rubric"],
        schema="aetherstack.acceptance-rubric/1",
        fields={"schema", "acceptance_rule", "review_criteria", "adjudication_rule"},
    )
    if acceptance["acceptance_rule"] != preregistration["acceptance_rule"]:
        raise ValueError("acceptance rubric differs from the registered acceptance rule")
    _bounded_text(acceptance["acceptance_rule"], field="acceptance_rule")
    _bounded_text(acceptance["adjudication_rule"], field="adjudication_rule")
    criteria = acceptance["review_criteria"]
    if not isinstance(criteria, list) or not criteria or len(criteria) > 100:
        raise ValueError("review_criteria must be a non-empty bounded array")
    for criterion in criteria:
        _bounded_text(criterion, field="review criterion")

    deadline = _strict_role_object(
        payloads["deadline_policy"],
        schema="aetherstack.deadline-policy/1",
        fields={"schema", "deadline_rule", "clock_start", "late_task_treatment", "per_task_deadline_seconds"},
    )
    if deadline["deadline_rule"] != preregistration["deadline_rule"]:
        raise ValueError("deadline policy differs from the registered deadline rule")
    for field in ("deadline_rule", "clock_start", "late_task_treatment"):
        _bounded_text(deadline[field], field=field)
    seconds = deadline["per_task_deadline_seconds"]
    if isinstance(seconds, bool) or not isinstance(seconds, int) or not 1 <= seconds <= 7 * 24 * 60 * 60:
        raise ValueError("per_task_deadline_seconds is outside the supported range")

    safety = _strict_role_object(
        payloads["safety_resource_policy"],
        schema="aetherstack.safety-resource-policy/1",
        fields={"schema", "constraints"},
    )
    constraints = safety["constraints"]
    if not isinstance(constraints, list) or not constraints or len(constraints) > 1000:
        raise ValueError("safety constraints must be a non-empty bounded array")
    constraint_ids: list[str] = []
    for constraint in constraints:
        if not isinstance(constraint, dict) or set(constraint) != {"constraint_id", "description", "enforcement"}:
            raise ValueError("safety constraint fields are unsupported")
        constraint_ids.append(_bounded_text(constraint["constraint_id"], field="constraint_id", limit=120))
        _bounded_text(constraint["description"], field="constraint description")
        if constraint["enforcement"] not in {"hard_limit", "stop_condition"}:
            raise ValueError("safety constraint enforcement is unsupported")
    if len(set(constraint_ids)) != len(constraint_ids):
        raise ValueError("safety constraint IDs must be unique")

    rate_card = _strict_role_object(
        payloads["cost_rate_card"],
        schema="aetherstack.cost-rate-card/1",
        fields={"schema", "currency", "rates"},
    )
    if rate_card["currency"] != "USD":
        raise ValueError("cost rate card currency must be USD")
    rates = rate_card["rates"]
    if not isinstance(rates, list) or not rates or len(rates) > 1000:
        raise ValueError("cost rates must be a non-empty bounded array")
    rate_keys: list[tuple[str, str]] = []
    for rate in rates:
        if not isinstance(rate, dict) or set(rate) != {"resource", "unit", "unit_cost_usd"}:
            raise ValueError("cost rate fields are unsupported")
        resource = _bounded_text(rate["resource"], field="cost resource", limit=120)
        unit = _bounded_text(rate["unit"], field="cost unit", limit=80)
        amount = rate["unit_cost_usd"]
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount < 0:
            raise ValueError("unit_cost_usd must be a finite non-negative number")
        rate_keys.append((resource, unit))
    if len(set(rate_keys)) != len(rate_keys):
        raise ValueError("cost rate resource/unit pairs must be unique")

    environment = _strict_role_object(
        payloads["environment_snapshot"],
        schema="aetherstack.environment-snapshot/1",
        fields={"schema", "components"},
    )
    components = environment["components"]
    if not isinstance(components, list) or not components or len(components) > 1000:
        raise ValueError("environment components must be a non-empty bounded array")
    names: list[str] = []
    for component in components:
        if not isinstance(component, dict) or set(component) != {"component", "revision_sha256"}:
            raise ValueError("environment component fields are unsupported")
        names.append(_bounded_text(component["component"], field="environment component", limit=120))
        if not isinstance(component["revision_sha256"], str) or not _SHA256.fullmatch(component["revision_sha256"]):
            raise ValueError("environment revision digest is invalid")
    if len(set(names)) != len(names):
        raise ValueError("environment component names must be unique")

    toolchain = _strict_role_object(
        payloads["model_toolchain_manifest"],
        schema="aetherstack.model-toolchain-manifest/1",
        fields={"schema", "components"},
    )
    tools = toolchain["components"]
    if not isinstance(tools, list) or not tools or len(tools) > 1000:
        raise ValueError("model/toolchain components must be a non-empty bounded array")
    roles: list[str] = []
    for component in tools:
        if not isinstance(component, dict) or set(component) != {"role", "version", "artifact_sha256"}:
            raise ValueError("model/toolchain component fields are unsupported")
        roles.append(_bounded_text(component["role"], field="toolchain role", limit=120))
        _bounded_text(component["version"], field="toolchain version", limit=200)
        if not isinstance(component["artifact_sha256"], str) or not _SHA256.fullmatch(component["artifact_sha256"]):
            raise ValueError("toolchain artifact digest is invalid")
    if len(set(roles)) != len(roles):
        raise ValueError("model/toolchain roles must be unique")
    if not {"model", "harness", "tool"}.issubset(roles):
        raise ValueError("model/toolchain manifest must pin a model, harness, and tool")

    for role in _GATE_ROLES:
        field_name = _SOURCE_PROTOCOL_FIELDS[role]
        declared = protocol_field_value(protocol_bytes, field_name).strip().strip("`").lower()
        if declared != role_hashes[role]:
            raise ValueError("protocol gate digest does not match its source-pinned role")


def _cohort_object(raw: bytes, *, required: set[str], schema: str) -> dict:
    try:
        value = decode_unique_json(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("cohort source is not strict UTF-8 JSON") from None
    if not isinstance(value, dict) or set(value) != required or value.get("schema") != schema:
        raise ValueError("cohort source fields or schema are unsupported")
    return value


def _validate_policy_sources(preregistration: dict, payloads: dict[str, bytes],
                             role_references: dict[str, str]) -> None:
    configurations = preregistration["policy_configurations"]
    for input_role, arm in _POLICY_ROLE_TO_ARM.items():
        source = _strict_role_object(
            payloads[input_role], schema="aetherstack.policy-config-source/1",
            fields={"schema", "arm", "source_reference", "policy_id", "version", "configuration", "configuration_sha256"},
        )
        if source["arm"] != arm:
            raise ValueError("policy source arm does not match the frozen Workbench arm")
        if source["source_reference"] != configurations[arm]["source_reference"]:
            raise ValueError("policy source reference does not match the frozen Workbench arm")
        if role_references[input_role] != configurations[arm]["source_reference"]:
            raise ValueError("pinned policy file reference does not match the frozen Workbench arm")
        if "policy_id" in configurations[arm] and (
            source["policy_id"] != configurations[arm]["policy_id"]
            or source["version"] != configurations[arm]["version"]
        ):
            raise ValueError("policy source identity/version does not match the frozen Workbench arm")
        _bounded_text(source["policy_id"], field="policy_id", limit=200)
        _bounded_text(source["version"], field="policy version", limit=200)
        config = source["configuration"]
        if not isinstance(config, dict):
            raise ValueError("policy configuration must be a JSON object")
        canonical_config = (json.dumps(config, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        config_digest = source["configuration_sha256"]
        if not isinstance(config_digest, str) or not _SHA256.fullmatch(config_digest):
            raise ValueError("policy configuration digest is invalid")
        if hashlib.sha256(canonical_config).hexdigest() != config_digest:
            raise ValueError("policy configuration digest does not match its canonical value")


def _task_ids(value: object, *, field: str) -> list[str]:
    if not isinstance(value, list) or not value or len(value) > 100_000:
        raise ValueError(f"{field} must be a non-empty bounded array")
    if any(not isinstance(task_id, str) or not task_id or len(task_id) > 200 for task_id in value):
        raise ValueError(f"{field} contains an invalid task identifier")
    if len(set(value)) != len(value):
        raise ValueError(f"{field} contains duplicate task identifiers")
    return value


def _validate_cohort_sources(preregistration: dict, protocol_bytes: bytes,
                             payloads: dict[str, bytes], role_hashes: dict[str, str]) -> None:
    workload = _cohort_object(
        payloads["workload_definition"],
        required={"schema", "workload", "tasks"},
        schema="aetherstack.trial-workload-definition/1",
    )
    if workload["workload"] != preregistration["workload"]:
        raise ValueError("workload definition does not match the registered workload")
    tasks = workload["tasks"]
    if not isinstance(tasks, list) or not tasks or len(tasks) > 100_000:
        raise ValueError("workload tasks must be a non-empty bounded array")
    workload_ids: list[str] = []
    for task in tasks:
        if not isinstance(task, dict) or set(task) != {"task_id", "task_sha256"}:
            raise ValueError("workload task entry fields are unsupported")
        task_id = task["task_id"]
        if not isinstance(task_id, str) or not task_id or len(task_id) > 200:
            raise ValueError("workload task identifier is invalid")
        if not isinstance(task["task_sha256"], str) or not _SHA256.fullmatch(task["task_sha256"]):
            raise ValueError("workload task content digest is invalid")
        workload_ids.append(task_id)
    if len(set(workload_ids)) != len(workload_ids):
        raise ValueError("workload definition contains duplicate task identifiers")

    eligible = _cohort_object(
        payloads["eligible_task_manifest"],
        required={"schema", "workload_definition_sha256", "eligible_task_ids"},
        schema="aetherstack.eligible-task-manifest/1",
    )
    if eligible["workload_definition_sha256"] != role_hashes["workload_definition"]:
        raise ValueError("eligible tasks do not pin this workload definition")
    eligible_ids = _task_ids(eligible["eligible_task_ids"], field="eligible_task_ids")
    if not set(eligible_ids).issubset(workload_ids):
        raise ValueError("eligible tasks are not a subset of the workload definition")
    if len(eligible_ids) != preregistration["eligible_task_count"]:
        raise ValueError("eligible task count differs from the frozen preregistration")

    split = _cohort_object(
        payloads["held_out_split_manifest"],
        required={"schema", "eligible_task_manifest_sha256", "held_out_task_ids"},
        schema="aetherstack.held-out-split-manifest/1",
    )
    if split["eligible_task_manifest_sha256"] != role_hashes["eligible_task_manifest"]:
        raise ValueError("held-out split does not pin this eligible-task manifest")
    held_out_ids = _task_ids(split["held_out_task_ids"], field="held_out_task_ids")
    if not set(held_out_ids).issubset(eligible_ids):
        raise ValueError("held-out split contains tasks outside the eligible population")

    for role in _COHORT_ROLES:
        field_name = _SOURCE_PROTOCOL_FIELDS[role]
        declared = protocol_field_value(protocol_bytes, field_name).strip().strip("`").lower()
        if declared != role_hashes[role]:
            raise ValueError("protocol cohort digest does not match its source-pinned role")


def _safe_source_reference(value: object) -> Path | None:
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        return None
    relative = PurePosixPath(value)
    if relative.is_absolute() or value != relative.as_posix() or any(part in {"", ".", ".."} for part in relative.parts):
        return None
    return Path(*relative.parts)


def _hash_source_at(root_fd: int, relative: Path, *, collect_bytes: bool = False) -> tuple[str, int, bytes | None]:
    """Hash a relative regular file through a held no-follow source-root descriptor."""
    directory_fd = os.dup(root_fd)
    file_fd = None
    try:
        for component in relative.parts[:-1]:
            next_fd = os.open(
                component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=directory_fd,
            )
            os.close(directory_fd)
            directory_fd = next_fd
        file_fd = os.open(
            relative.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
            dir_fd=directory_fd,
        )
        before = os.fstat(file_fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("source is not a regular file")
        if before.st_size > MAX_SOURCE_BYTES:
            raise ValueError("source exceeds the per-file limit")
        digest = hashlib.sha256()
        payload = bytearray() if collect_bytes else None
        total = 0
        while True:
            chunk = os.read(file_fd, min(1024 * 1024, MAX_SOURCE_BYTES + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_SOURCE_BYTES:
                raise ValueError("source exceeds the per-file limit")
            digest.update(chunk)
            if payload is not None:
                payload.extend(chunk)
        after = os.fstat(file_fd)
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns
        ) or total != after.st_size:
            raise ValueError("source changed while being hashed")
        return digest.hexdigest(), total, bytes(payload) if payload is not None else None
    finally:
        if file_fd is not None:
            os.close(file_fd)
        os.close(directory_fd)


def verify_trial_input_manifest(
    *, manifest_path: Path, source_root: Path,
    frozen_registration_root: Path | None = None, tenant_id: str | None = None,
) -> dict:
    """Verify an allowlisted manifest and every referenced local source digest."""
    if (frozen_registration_root is None) != (tenant_id is None):
        raise ValueError("frozen registration verification requires both its root and tenant ID")
    try:
        manifest_digest, _, raw = hash_file_no_follow(
            manifest_path, max_bytes=MAX_MANIFEST_BYTES, collect_bytes=True,
        )
    except (OSError, ValueError) as exc:
        raise ValueError(f"trial input manifest cannot be read safely: {exc}") from None
    if raw is None:
        raise ValueError("trial input manifest could not be read")
    try:
        manifest = decode_unique_json(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"trial input manifest JSON is invalid: {exc}") from None
    if not isinstance(manifest, dict):
        raise ValueError("trial input manifest must be a JSON object")
    allowed_fields = {
        "schema", "trial_id", "protocol_sha256", "workbench_preregistration_sha256", "artifacts",
    }
    if set(manifest) != allowed_fields or manifest.get("schema") != MANIFEST_SCHEMA:
        raise ValueError("trial input manifest fields or schema are unsupported")
    trial_id = manifest.get("trial_id")
    if not isinstance(trial_id, str) or not trial_id.strip() or len(trial_id) > 120:
        raise ValueError("trial ID is missing or invalid")
    for field in ("protocol_sha256", "workbench_preregistration_sha256"):
        if not isinstance(manifest.get(field), str) or not _SHA256.fullmatch(manifest[field]):
            raise ValueError(f"{field} must be a lowercase SHA-256 digest")
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) < len(REQUIRED_ROLES) or len(artifacts) > 100:
        raise ValueError("trial input manifest artifact list has an invalid size")

    root_fd = open_private_directory(Path(source_root))

    issues: list[dict[str, str]] = []
    seen_roles: set[str] = set()
    verified: list[dict[str, str]] = []
    verified_payloads: dict[str, bytes] = {}
    verified_references: dict[str, str] = {}
    role_hashes: dict[str, str] = {}
    total_bytes = 0
    try:
        for artifact in artifacts:
            if not isinstance(artifact, dict) or set(artifact) != {"role", "reference", "sha256"}:
                issues.append({"role": "unknown", "code": "malformed_artifact_entry"})
                continue
            role = artifact.get("role")
            if not isinstance(role, str) or not role or len(role) > 100:
                issues.append({"role": "unknown", "code": "invalid_role"})
                continue
            if role in seen_roles:
                issues.append({"role": role, "code": "duplicate_role"})
                continue
            seen_roles.add(role)
            reference = _safe_source_reference(artifact.get("reference"))
            expected = artifact.get("sha256")
            if reference is None or not isinstance(expected, str) or not _SHA256.fullmatch(expected):
                issues.append({"role": role, "code": "invalid_source_pin"})
                continue
            try:
                capture = role in {
                    "frozen_trial_protocol", "frozen_workbench_preregistration",
                    *_SOURCE_PROTOCOL_FIELDS.keys(), *_POLICY_ROLES,
                    "executor_key_rotation_approval",
                }
                actual, size, payload = _hash_source_at(root_fd, reference, collect_bytes=capture)
            except (OSError, ValueError):
                issues.append({"role": role, "code": "source_unreadable"})
                continue
            total_bytes += size
            if total_bytes > MAX_TOTAL_SOURCE_BYTES:
                raise ValueError("trial input sources exceed the aggregate read limit")
            if actual != expected:
                issues.append({"role": role, "code": "source_hash_mismatch"})
                continue
            verified.append({"role": role, "sha256": actual})
            role_hashes[role] = actual
            verified_references[role] = artifact["reference"]
            if payload is not None:
                verified_payloads[role] = payload
    finally:
        os.close(root_fd)

    for role in REQUIRED_ROLES:
        if role not in seen_roles:
            issues.append({"role": role, "code": "required_role_missing"})
    role_hashes = {item["role"]: item["sha256"] for item in verified}
    if role_hashes.get("frozen_trial_protocol") != manifest["protocol_sha256"]:
        issues.append({"role": "frozen_trial_protocol", "code": "protocol_digest_mismatch"})
    if role_hashes.get("frozen_workbench_preregistration") != manifest["workbench_preregistration_sha256"]:
        issues.append({"role": "frozen_workbench_preregistration", "code": "preregistration_digest_mismatch"})

    protocol_bytes = verified_payloads.get("frozen_trial_protocol")
    preregistration_bytes = verified_payloads.get("frozen_workbench_preregistration")
    preregistration = None
    if protocol_bytes is not None and preregistration_bytes is not None:
        try:
            preregistration = decode_unique_json(preregistration_bytes.decode("utf-8"))
            canonical_bytes = canonical_preregistration_bytes(preregistration, allow_bound_protocol_hash=True)
            if not isinstance(preregistration, dict) or preregistration.get("frozen_trial_protocol_sha256") != manifest["protocol_sha256"]:
                raise ValueError("frozen Workbench registration does not bind this exact protocol digest")
            if preregistration.get("schema_version") not in {3, 4, 5, 6}:
                raise ValueError("source-pinned trial preflight requires supported Workbench preregistration schema v3 through v6")
            validate_protocol_gate_consistency(protocol_bytes, preregistration)
            declared_preregistration_digest = protocol_field_value(
                protocol_bytes, "Workbench preregistration SHA-256",
            ).strip().strip("`")
            expected_preregistration_digest = hashlib.sha256(canonical_bytes).hexdigest()
            if declared_preregistration_digest.lower() != expected_preregistration_digest:
                raise ValueError("protocol preregistration digest does not match the canonical Workbench gates")
            configs = preregistration.get("policy_configurations")
            expected_config_manifest = policy_configuration_manifest_sha256(configs)
            declared_config_manifest = protocol_field_value(
                protocol_bytes, "Three-arm configuration manifest SHA-256",
            ).strip().strip("`")
            if declared_config_manifest.lower() != expected_config_manifest:
                raise ValueError("protocol three-arm manifest digest does not match its pinned Workbench configurations")
            for prereg_role, input_role in (
                ("incumbent", "incumbent_policy"),
                ("servingPlanner", "serving_planner_policy"),
                ("aetherstack", "aetherstack_policy"),
            ):
                config = configs[prereg_role]
                if config["source_sha256"].lower() != role_hashes.get(input_role):
                    issues.append({"role": input_role, "code": "policy_source_digest_differs_from_preregistration"})
            if all(role in verified_payloads and role in role_hashes for role in _COHORT_ROLES):
                _validate_cohort_sources(
                    preregistration, protocol_bytes, verified_payloads, role_hashes,
                )
            if all(role in verified_payloads and role in role_hashes for role in _GATE_ROLES):
                _validate_gate_sources(preregistration, protocol_bytes, verified_payloads, role_hashes)
            if all(role in verified_payloads and role in role_hashes for role in _POLICY_ROLES):
                _validate_policy_sources(preregistration, verified_payloads, verified_references)
        except (KeyError, TypeError, UnicodeDecodeError, ValueError) as exc:
            issues.append({"role": "frozen_trial_protocol", "code": "protocol_preregistration_semantics_mismatch"})

    frozen_registration_verified = False if frozen_registration_root is not None else None
    if frozen_registration_root is not None and tenant_id is not None:
        if not tenant_id or tenant_id != tenant_id.strip() or "\x00" in tenant_id:
            raise ValueError("tenant ID is invalid")
        if not issues and isinstance(preregistration, dict):
            namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
            try:
                verify_frozen_trial_registration(
                    frozen_registration_root, manifest["protocol_sha256"], namespace,
                    expected_preregistration=preregistration,
                )
                frozen_registration_verified = True
            except (OSError, TypeError, ValueError):
                issues.append({"role": "frozen_trial_protocol", "code": "frozen_registration_bundle_mismatch"})
                frozen_registration_verified = False

    issues.sort(key=lambda item: (item["role"], item["code"]))
    execution_context_sha256 = None
    executor_signing_key_sha256 = None
    executor_custody_trust_manifest_sha256 = None
    executor_key_rotation_status = "not_declared"
    execution_context_roles = (
        "cost_rate_card", "environment_snapshot", "model_toolchain_manifest",
    )
    toolchain_value = None
    if "model_toolchain_manifest" in verified_payloads:
        try:
            toolchain_value = _strict_role_object(
                verified_payloads["model_toolchain_manifest"],
                schema="aetherstack.model-toolchain-manifest/1", fields={"schema", "components"},
            )
        except (KeyError, TypeError, ValueError):
            # Earlier gate-source validation has already recorded the malformed
            # toolchain. Keep this reporting path fail-closed without throwing.
            toolchain_value = None
    if toolchain_value is not None:
        executor_component = next(
            (item for item in toolchain_value["components"] if item.get("role") == "executor_signing_key"),
            None,
        )
        if executor_component is not None:
            executor_signing_key_sha256 = executor_component["artifact_sha256"]
        custody_policy_component = next(
            (item for item in toolchain_value["components"]
             if item.get("role") == "executor_custody_trust_manifest"),
            None,
        )
        if custody_policy_component is not None:
            executor_custody_trust_manifest_sha256 = custody_policy_component["artifact_sha256"]
        previous_executor_component = next(
            (item for item in toolchain_value["components"]
             if item.get("role") == "executor_previous_signing_key"),
            None,
        )
        if previous_executor_component is not None:
            previous_digest = previous_executor_component["artifact_sha256"]
            if previous_digest == executor_signing_key_sha256:
                executor_key_rotation_status = "same_key_no_rotation"
            else:
                approval_ref = verified_references.get("executor_key_rotation_approval")
                approval_digest = role_hashes.get("executor_key_rotation_approval")
                if approval_ref is None or approval_digest is None:
                    executor_key_rotation_status = "blocked_approval_missing"
                    issues.append({"role": "model_toolchain_manifest", "code": "executor_key_rotation_approval_missing"})
                elif executor_custody_trust_manifest_sha256 is None:
                    executor_key_rotation_status = "blocked_trust_manifest_not_preregistered"
                    issues.append({"role": "model_toolchain_manifest", "code": "executor_rotation_trust_manifest_missing"})
                else:
                    approval_path = Path(source_root).joinpath(*PurePosixPath(approval_ref).parts)
                    try:
                        verified_rotation = verify_rotation_approval(
                            approval_path, Path(source_root), manifest,
                            expected_previous_key_sha256=previous_digest,
                            expected_successor_key_sha256=executor_signing_key_sha256,
                            expected_trust_manifest_sha256=executor_custody_trust_manifest_sha256,
                            expected_approval_sha256=approval_digest,
                        )
                        if verified_rotation.get("status") != "verified":
                            raise ValueError("rotation_approval_status_not_verified")
                        executor_key_rotation_status = "verified"
                    except (OSError, TypeError, ValueError) as exc:
                        executor_key_rotation_status = "blocked_approval_invalid"
                        code = str(exc).replace(" ", "_")[:160]
                        issues.append({"role": "executor_key_rotation_approval", "code": code})
    if not issues and all(role in role_hashes for role in execution_context_roles):
        # Bind the three preregistered execution inputs as one stable value for
        # downstream task ledgers. The digest proves source identity only; it
        # does not prove that a run used these inputs or that their use was
        # authorized.
        context = {
            "schema": EXECUTION_CONTEXT_SCHEMA,
            "cost_rate_card_sha256": role_hashes["cost_rate_card"],
            "environment_snapshot_sha256": role_hashes["environment_snapshot"],
            "model_toolchain_manifest_sha256": role_hashes["model_toolchain_manifest"],
        }
        canonical_context = (json.dumps(context, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        execution_context_sha256 = hashlib.sha256(canonical_context).hexdigest()
        # Toolchain component digests were decoded above even when another
        # source issue blocks the combined execution context.
    issues.sort(key=lambda item: (item["role"], item["code"]))
    return {
        "schema": "aetherstack.trial-input-preflight/1",
        "manifest_sha256": manifest_digest,
        "required_source_count": len(REQUIRED_ROLES),
        "verified_source_count": len(verified),
        "verified_sources": sorted(verified, key=lambda item: item["role"]),
        "issues": issues,
        "source_pins_verified": not issues,
        "execution_context_sha256": execution_context_sha256,
        "executor_signing_key_sha256": executor_signing_key_sha256,
        "executor_key_rotation_status": executor_key_rotation_status,
        "executor_custody_trust_manifest_sha256": executor_custody_trust_manifest_sha256,
        "frozen_registration_verified": frozen_registration_verified,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="trial-input-manifest-v1 JSON")
    parser.add_argument("--source-root", type=Path, required=True, help="directory containing the pinned inputs")
    parser.add_argument("--frozen-registration-root", type=Path,
                        help="optional root containing the content-addressed frozen registration")
    parser.add_argument("--tenant-id", help="tenant ID used to verify the frozen registration namespace")
    parser.add_argument("--source-evidence-receipt", type=Path,
                        help="optional source-evidence contract receipt to bind to this preflight")
    parser.add_argument("--source-evidence-content", type=Path,
                        help="exact local source bytes referenced by the optional receipt")
    parser.add_argument("--source-evidence-use",
                        choices=("synthetic_validation", "public_evaluation", "internal_evaluation",
                                 "private_workload", "held_out_workload"),
                        help="use scope to verify for the optional source receipt")
    parser.add_argument("--rights-decision", type=Path,
                        help="optional signed source rights decision (requires all trust inputs)")
    parser.add_argument("--rights-decision-signature", type=Path)
    parser.add_argument("--rights-decision-public-key", type=Path)
    parser.add_argument("--rights-decision-trust-manifest", type=Path)
    parser.add_argument("--rights-decision-trust-manifest-sha256")
    args = parser.parse_args()
    if (args.frozen_registration_root is None) != (args.tenant_id is None):
        parser.error("--frozen-registration-root and --tenant-id must be supplied together")
    source_args = (args.source_evidence_receipt, args.source_evidence_content, args.source_evidence_use)
    rights_args = (args.rights_decision, args.rights_decision_signature,
                   args.rights_decision_public_key, args.rights_decision_trust_manifest,
                   args.rights_decision_trust_manifest_sha256)
    if any(value is not None for value in source_args) and not all(value is not None for value in source_args):
        parser.error("source evidence requires --source-evidence-receipt, --source-evidence-content, and --source-evidence-use")
    if any(value is not None for value in rights_args) and not all(value is not None for value in rights_args):
        parser.error("rights decision verification requires all five rights-decision options")
    if any(value is not None for value in rights_args) and args.source_evidence_receipt is None:
        parser.error("rights-decision options require source evidence options")
    try:
        result = verify_trial_input_manifest(
            manifest_path=args.manifest, source_root=args.source_root,
            frozen_registration_root=args.frozen_registration_root, tenant_id=args.tenant_id,
        )
        if args.source_evidence_receipt is not None:
            receipt = json.loads(read_file(args.source_evidence_receipt, 1024 * 1024).decode("utf-8"))
            content = read_file(args.source_evidence_content, 32 * 1024 * 1024)
            result["source_evidence"] = verify_source_evidence_receipt(
                receipt=receipt, content=content, required_use=args.source_evidence_use,
                rights_decision_path=args.rights_decision,
                rights_decision_signature_path=args.rights_decision_signature,
                rights_decision_public_key_path=args.rights_decision_public_key,
                rights_decision_trust_manifest_path=args.rights_decision_trust_manifest,
                rights_decision_trust_manifest_sha256=args.rights_decision_trust_manifest_sha256,
            )
        else:
            result["source_evidence"] = None
    except (OSError, ValueError) as exc:
        print(f"trial input preflight failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["source_pins_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
