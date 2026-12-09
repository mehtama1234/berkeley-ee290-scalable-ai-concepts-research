"""Shared validation for frozen, tenant-scoped matched-trial registrations."""
from __future__ import annotations

import hashlib
import json
import re
import stat
from decimal import Decimal, InvalidOperation
from pathlib import Path
from app.backend.lab09_baseline import canonical_lab09_scenario_configuration
from services.common.private_files import (
    FileTooLargeError, NoFollowFileError, list_directory_no_follow,
    read_private_file_no_follow,
)
from services.common.strict_json import decode_unique_json


PREREGISTRATION_REQUIRED_KEYS = frozenset({
    "schema_version", "workload", "acceptance_rule", "deadline_rule", "reversal_condition",
    "eligible_task_count", "minimum_reduction_pct", "minimum_acceptance_rate_pct",
    "minimum_deadline_rate_pct", "acceptance_noninferiority_margin_pct",
    "deadline_noninferiority_margin_pct", "bootstrap_seed", "predicted_policy",
    "prediction_rationale", "initial_operator_choice",
})
PREREGISTRATION_OPTIONAL_KEYS = frozenset({
    "planned_matched_block_count", "policy_configurations", "verifier_quality_thresholds",
    "lab09_scenario_configuration",
})
MAX_PROTOCOL_BYTES = 8 * 1024 * 1024


def canonical_preregistration_bytes(value: object, *, allow_bound_protocol_hash: bool = False) -> bytes:
    """Normalize a browser-exported preregistration for immutable cross-checking."""
    if not isinstance(value, dict):
        raise ValueError("Workbench preregistration JSON must be an object")
    allowed = PREREGISTRATION_REQUIRED_KEYS | PREREGISTRATION_OPTIONAL_KEYS | {"frozen_trial_protocol_sha256"}
    missing = PREREGISTRATION_REQUIRED_KEYS - set(value)
    unknown = set(value) - allowed
    schema_version = value.get("schema_version")
    if missing or unknown or schema_version not in {1, 2, 3, 4, 5, 6}:
        raise ValueError("Workbench preregistration JSON has missing, unknown, or unsupported fields")
    if schema_version >= 2 and "planned_matched_block_count" not in value:
        raise ValueError(f"Workbench preregistration v{schema_version} requires planned_matched_block_count")
    if schema_version >= 3 and "policy_configurations" not in value:
        raise ValueError(f"Workbench preregistration v{schema_version} requires source-pinned policy_configurations")
    if schema_version >= 5 and "verifier_quality_thresholds" not in value:
        raise ValueError("Workbench preregistration v5 requires explicit verifier_quality_thresholds")
    if schema_version >= 6 and "lab09_scenario_configuration" not in value:
        raise ValueError("Workbench preregistration v6 requires explicit Lab 09 scenario values")
    thresholds = value.get("verifier_quality_thresholds")
    if schema_version >= 5:
        if thresholds is not None:
            threshold_fields = {
                "maximum_false_accept_upper_95_pct", "maximum_false_reject_upper_95_pct",
            }
            if not isinstance(thresholds, dict) or set(thresholds) != threshold_fields:
                raise ValueError("Workbench verifier quality thresholds must contain both registered 95% upper bounds")
            for key in threshold_fields:
                item = thresholds[key]
                if isinstance(item, bool) or not isinstance(item, (int, float)) or not 0 <= item <= 100:
                    raise ValueError(f"Workbench verifier quality threshold {key} must be a percentage")
                thresholds[key] = float(item)
    elif "verifier_quality_thresholds" in value:
        if value["verifier_quality_thresholds"] is not None:
            raise ValueError("verifier_quality_thresholds requires Workbench preregistration schema v5")
    if schema_version >= 6:
        scenario = value.get("lab09_scenario_configuration")
        if not isinstance(scenario, dict):
            raise ValueError("Workbench preregistration v6 Lab 09 scenario configuration must be an object")
        try:
            value["lab09_scenario_configuration"] = json.loads(
                canonical_lab09_scenario_configuration(scenario)
            )
        except ValueError as exc:
            raise ValueError(f"Workbench preregistration Lab 09 scenario configuration is invalid: {exc}") from None
    elif value.get("lab09_scenario_configuration") is not None:
        raise ValueError("lab09_scenario_configuration requires Workbench preregistration schema v6")
    digest = value.get("frozen_trial_protocol_sha256")
    if digest not in (None, "") and not allow_bound_protocol_hash:
        raise ValueError("export the Workbench preregistration before entering the frozen protocol hash")
    if digest not in (None, "") and (
        not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
    ):
        raise ValueError("Workbench preregistration contains an invalid protocol hash")
    normalized = dict(value)
    if schema_version < 5:
        normalized.pop("verifier_quality_thresholds", None)
    if schema_version < 6:
        normalized.pop("lab09_scenario_configuration", None)
    if schema_version < 3 and normalized.get("policy_configurations") is None:
        normalized.pop("policy_configurations", None)
    for key in (
        "minimum_reduction_pct", "minimum_acceptance_rate_pct", "minimum_deadline_rate_pct",
        "acceptance_noninferiority_margin_pct", "deadline_noninferiority_margin_pct",
    ):
        if isinstance(normalized[key], bool) or not isinstance(normalized[key], (int, float)):
            raise ValueError(f"Workbench preregistration field {key} must be numeric")
        normalized[key] = float(normalized[key])
    for key in ("schema_version", "eligible_task_count", "bootstrap_seed"):
        if isinstance(normalized[key], bool) or not isinstance(normalized[key], int):
            raise ValueError(f"Workbench preregistration field {key} must be an integer")
    if "planned_matched_block_count" in normalized:
        count = normalized["planned_matched_block_count"]
        if isinstance(count, bool) or not isinstance(count, int) or not 2 <= count <= 1000:
            raise ValueError("Workbench preregistration planned_matched_block_count must be an integer from 2 to 1000")
    if "policy_configurations" in normalized:
        configurations = normalized["policy_configurations"]
        expected_arms = {"incumbent", "servingPlanner", "aetherstack"}
        if not isinstance(configurations, dict) or set(configurations) != expected_arms:
            raise ValueError("Workbench preregistration policy_configurations must identify all three arms")
        metadata_states = set()
        for item in configurations.values():
            if not isinstance(item, dict):
                continue
            has_identity = item.get("policy_id") is not None or item.get("version") is not None
            if has_identity and not (
                isinstance(item.get("policy_id"), str) and item["policy_id"].strip()
                and isinstance(item.get("version"), str) and item["version"].strip()
            ):
                raise ValueError("Workbench preregistration policy identity must include both policy_id and version")
            metadata_states.add(has_identity)
        if schema_version >= 5 and len(metadata_states) > 1:
            raise ValueError(f"Workbench preregistration v{schema_version} policy metadata must be complete for every arm or absent")
        policy_metadata_present = schema_version == 4 or (
            schema_version >= 5 and metadata_states == {True}
        )
        normalized_configurations = {}
        for arm, configuration in configurations.items():
            expected_fields = {"source_reference", "source_sha256"}
            if policy_metadata_present:
                expected_fields |= {"policy_id", "version"}
            elif isinstance(configuration, dict) and set(configuration) == expected_fields | {"policy_id", "version"}:
                if configuration["policy_id"] is not None or configuration["version"] is not None:
                    raise ValueError(f"Workbench preregistration {arm} policy identity requires schema v4")
                configuration = {key: configuration[key] for key in expected_fields}
            if not isinstance(configuration, dict) or set(configuration) != expected_fields:
                raise ValueError(f"Workbench preregistration {arm} configuration fields are invalid")
            reference, digest = configuration["source_reference"], configuration["source_sha256"]
            if not isinstance(reference, str) or not reference or len(reference) > 2000 or "\x00" in reference:
                raise ValueError(f"Workbench preregistration {arm} configuration source_reference is invalid")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                raise ValueError(f"Workbench preregistration {arm} configuration source_sha256 is invalid")
            if policy_metadata_present:
                if any(char in reference for char in "\r\n|"):
                    raise ValueError(f"Workbench preregistration {arm} configuration source_reference contains unsafe table characters")
                for field in ("policy_id", "version"):
                    item = configuration[field]
                    if (
                        not isinstance(item, str) or not item.strip() or len(item) > 200
                        or any(char in item for char in "\r\n|\x00")
                    ):
                        raise ValueError(f"Workbench preregistration {arm} configuration {field} is invalid")
            normalized_configurations[arm] = configuration
        normalized["policy_configurations"] = normalized_configurations
    normalized["frozen_trial_protocol_sha256"] = None
    return (json.dumps(normalized, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def policy_configuration_manifest_sha256(configurations: object) -> str:
    """Hash the exact three-arm source-reference and metadata map in preregistration JSON."""
    if not isinstance(configurations, dict):
        raise ValueError("policy configuration manifest must be an object")
    return hashlib.sha256(
        (json.dumps(configurations, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    ).hexdigest()


def protocol_field_value(protocol_bytes: bytes, field_name: str) -> str:
    try:
        lines = protocol_bytes.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("trial protocol must be UTF-8") from exc
    header_index = next(
        (index for index, line in enumerate(lines)
         if line.strip().lower().startswith("| field | required value |")),
        None,
    )
    if header_index is None:
        raise ValueError("trial protocol is missing its required-value table")
    found: list[str] = []
    for line in lines[header_index + 1 :]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            if found:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) >= 2 and cells[0] == field_name:
            found.append(cells[1])
    if len(found) != 1:
        raise ValueError(f"trial protocol must contain exactly one '{field_name}' field")
    return found[0]


def validate_protocol_gate_consistency(protocol_bytes: bytes, preregistration: object) -> None:
    """Reject a human protocol whose decision gates contradict the frozen Workbench JSON."""
    if not isinstance(preregistration, dict):
        raise ValueError("Workbench preregistration must be an object")
    workload_value = protocol_field_value(protocol_bytes, "Workload and task population")
    if str(preregistration["workload"]) not in workload_value:
        raise ValueError("protocol workload must include the exact Workbench preregistration workload")
    exact_fields = {
        "Acceptance rule": "acceptance_rule",
        "Deadline rule": "deadline_rule",
        "Reversal condition": "reversal_condition",
    }
    for protocol_field, prereg_field in exact_fields.items():
        if protocol_field_value(protocol_bytes, protocol_field) != str(preregistration[prereg_field]):
            raise ValueError(f"protocol '{protocol_field}' does not match the Workbench preregistration")

    count_value = protocol_field_value(protocol_bytes, "Eligible task count")
    if count_value != str(preregistration["eligible_task_count"]):
        raise ValueError("protocol 'Eligible task count' does not match the Workbench preregistration")

    for protocol_field, prereg_field in (
        ("Minimum worthwhile cost improvement", "minimum_reduction_pct"),
        ("Acceptance non-inferiority margin", "acceptance_noninferiority_margin_pct"),
        ("Deadline non-inferiority margin", "deadline_noninferiority_margin_pct"),
    ):
        value = protocol_field_value(protocol_bytes, protocol_field).strip()
        if value.endswith("%"):
            value = value[:-1].strip()
        try:
            protocol_number = Decimal(value)
            prereg_number = Decimal(str(preregistration[prereg_field]))
        except (InvalidOperation, KeyError):
            raise ValueError(f"protocol '{protocol_field}' must be a numeric percentage matching the Workbench preregistration") from None
        if protocol_number != prereg_number:
            raise ValueError(f"protocol '{protocol_field}' does not match the Workbench preregistration")

    if preregistration.get("schema_version", 1) >= 5:
        limits = preregistration.get("verifier_quality_thresholds")
        threshold_fields = (
            ("Verifier maximum false-accept upper 95%", "maximum_false_accept_upper_95_pct"),
            ("Verifier maximum false-reject upper 95%", "maximum_false_reject_upper_95_pct"),
        )
        for protocol_field, key in threshold_fields:
            value = protocol_field_value(protocol_bytes, protocol_field).strip()
            expected = "[not registered]" if limits is None else str(limits[key])
            if value != expected:
                raise ValueError(f"protocol '{protocol_field}' does not match the Workbench preregistration")

    scenario_version = preregistration.get("schema_version", 1)
    if scenario_version >= 6:
        scenario_value = protocol_field_value(protocol_bytes, "Lab 09 scenario configuration")
        expected_scenario = canonical_lab09_scenario_configuration(
            preregistration["lab09_scenario_configuration"]
        )
        if scenario_value != expected_scenario:
            raise ValueError("protocol 'Lab 09 scenario configuration' does not match the Workbench preregistration")
    else:
        try:
            scenario_value = protocol_field_value(protocol_bytes, "Lab 09 scenario configuration")
        except ValueError:
            scenario_value = None  # Historical frozen protocol schemas predate this field.
        if scenario_value not in (None, "[not registered]"):
            raise ValueError("protocol 'Lab 09 scenario configuration' must remain [not registered] before preregistration v6")

    block_value = protocol_field_value(protocol_bytes, "Planned independent matched-block count")
    planned_blocks = preregistration.get("planned_matched_block_count")
    if planned_blocks is not None and block_value not in {
        str(planned_blocks), "[computed by freezer from exported JSON]", "[computed by freezer]"
    }:
        raise ValueError("protocol planned matched-block count does not match the Workbench preregistration")
    bootstrap_value = protocol_field_value(protocol_bytes, "Bootstrap method and seed")
    seed_match = re.search(r"\bseed\s*[=:]\s*(\d+)\b", bootstrap_value, re.IGNORECASE)
    if not seed_match or int(seed_match.group(1)) != preregistration.get("bootstrap_seed"):
        raise ValueError("protocol bootstrap seed does not match the Workbench preregistration")

    configurations = preregistration.get("policy_configurations")
    if configurations is not None:
        arm_value = protocol_field_value(protocol_bytes, "Three arm policy configurations")
        for arm in ("incumbent", "servingPlanner", "aetherstack"):
            source = configurations[arm]
            if source["source_reference"] not in arm_value or source["source_sha256"].lower() not in arm_value.lower():
                raise ValueError(f"protocol configuration for {arm} does not match the Workbench preregistration")
            if "policy_id" in source:
                identity = f'{source["policy_id"]} version={source["version"]}'
                if identity not in arm_value:
                    raise ValueError(f"protocol policy identity for {arm} does not match the Workbench preregistration")


def embed_workbench_preregistration_digest(protocol_bytes: bytes, digest: str) -> bytes:
    """Fill the designated digest field in a freezer copy of a protocol template."""
    text = protocol_bytes.decode("utf-8")
    lines = text.splitlines()
    matches = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and cells[0] == "Workbench preregistration SHA-256":
            matches.append((index, cells))
    if len(matches) != 1:
        raise ValueError("trial protocol must contain exactly one 'Workbench preregistration SHA-256' field")
    index, cells = matches[0]
    current = cells[1].strip().strip("`").strip() if len(cells) > 1 else ""
    normalized = current.strip().strip("`")
    if normalized.lower() != digest:
        if current and not (current.startswith("[") and current.endswith("]")):
            raise ValueError("protocol Workbench preregistration SHA-256 conflicts with the exported preregistration JSON")
        cells[1] = digest
        lines[index] = "| " + " | ".join(cells) + " |"
    return ("\n".join(lines) + ("\n" if text.endswith("\n") else "")).encode("utf-8")


def embed_workbench_planned_block_count(protocol_bytes: bytes, count: int) -> bytes:
    """Bind the human-readable protocol table to its frozen Workbench block plan."""
    text = protocol_bytes.decode("utf-8")
    lines = text.splitlines()
    matches = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and cells[0] == "Planned independent matched-block count":
            matches.append((index, cells))
    if len(matches) != 1:
        raise ValueError("trial protocol must contain exactly one 'Planned independent matched-block count' field")
    index, cells = matches[0]
    current = cells[1] if len(cells) > 1 else ""
    if current not in (str(count), "[computed by freezer from exported JSON]", "[computed by freezer]"):
        raise ValueError("protocol planned matched-block count conflicts with the exported preregistration JSON")
    cells[1] = str(count)
    lines[index] = "| " + " | ".join(cells) + " |"
    return ("\n".join(lines) + ("\n" if text.endswith("\n") else "")).encode("utf-8")


def embed_policy_configuration_manifest_digest(protocol_bytes: bytes, digest: str) -> bytes:
    """Bind the three-arm configuration references to a dedicated protocol field."""
    text = protocol_bytes.decode("utf-8")
    lines = text.splitlines()
    matches = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and cells[0] == "Three-arm configuration manifest SHA-256":
            matches.append((index, cells))
    if len(matches) != 1:
        raise ValueError("trial protocol must contain exactly one 'Three-arm configuration manifest SHA-256' field")
    index, cells = matches[0]
    current = cells[1] if len(cells) > 1 else ""
    if current.strip().strip("`").lower() != digest:
        if current and not (current.startswith("[") and current.endswith("]")):
            raise ValueError("protocol configuration manifest digest conflicts with the exported preregistration JSON")
        cells[1] = digest
        lines[index] = "| " + " | ".join(cells) + " |"
    return ("\n".join(lines) + ("\n" if text.endswith("\n") else "")).encode("utf-8")


def embed_lab09_scenario_configuration(protocol_bytes: bytes, preregistration: dict) -> bytes:
    """Insert explicit v6 Lab 09 choices into the frozen protocol table."""
    text = protocol_bytes.decode("utf-8")
    lines = text.splitlines()
    matches = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if cells and cells[0] == "Lab 09 scenario configuration":
                matches.append((index, cells))
    version = preregistration.get("schema_version", 1)
    if not matches and version < 6:
        return protocol_bytes
    if len(matches) != 1:
        raise ValueError("trial protocol must contain exactly one 'Lab 09 scenario configuration' field")
    index, cells = matches[0]
    current = cells[1].strip().strip("`").strip() if len(cells) > 1 else ""
    if version < 6:
        if len(cells) < 2:
            raise ValueError("trial protocol Lab 09 scenario row must have a value cell")
        cells[1] = "[not registered]"
        lines[index] = "| " + " | ".join(cells) + " |"
        return ("\n".join(lines) + ("\n" if text.endswith("\n") else "")).encode("utf-8")
    expected = (
        canonical_lab09_scenario_configuration(preregistration["lab09_scenario_configuration"])
    )
    if current not in {expected, "[inserted by freezer from explicit Workbench v6 values]"}:
        raise ValueError("protocol Lab 09 scenario configuration conflicts with Workbench preregistration")
    cells[1] = expected
    lines[index] = "| " + " | ".join(cells) + " |"
    return ("\n".join(lines) + ("\n" if text.endswith("\n") else "")).encode("utf-8")


def verify_frozen_trial_registration(
    root: Path,
    protocol_sha256: str,
    tenant_namespace: str,
    *,
    expected_preregistration: object | None = None,
) -> dict:
    """Verify protocol bytes, tenant binding, and the exact pinned Workbench gates."""
    if not re.fullmatch(r"[0-9a-f]{64}", protocol_sha256):
        raise ValueError("frozen trial protocol SHA-256 is invalid")
    if not re.fullmatch(r"tenant-[0-9a-f]{64}", tenant_namespace):
        raise ValueError("frozen trial protocol tenant namespace is invalid")
    root = Path(root)
    for path in (root, *root.parents):
        if path.is_symlink():
            raise ValueError("frozen trial protocol root contains a symbolic link")
    bundle = root / tenant_namespace / protocol_sha256
    protocol_path = bundle / "protocol.md"
    preregistration_path = bundle / "workbench-preregistration.json"
    manifest_path = bundle / "manifest.json"
    for path in (bundle, protocol_path, preregistration_path, manifest_path):
        if path.is_symlink():
            raise ValueError("frozen trial protocol contains an unsafe symbolic link")
    try:
        bundle_entries = list_directory_no_follow(bundle, max_entries=3)
        if {name for name, _ in bundle_entries} != {
            "protocol.md", "workbench-preregistration.json", "manifest.json"
        } or any(not stat.S_ISREG(entry.st_mode) for _, entry in bundle_entries):
            raise ValueError("frozen trial protocol bundle contains unexpected files")
        protocol_bytes = read_private_file_no_follow(protocol_path, max_bytes=MAX_PROTOCOL_BYTES)
        preregistration_bytes = read_private_file_no_follow(preregistration_path, max_bytes=64 * 1024)
        manifest_bytes = read_private_file_no_follow(manifest_path, max_bytes=1024 * 1024)
    except FileTooLargeError as exc:
        raise ValueError("frozen trial protocol bundle exceeds the allowed size") from exc
    except (NoFollowFileError, OSError) as exc:
        raise ValueError("frozen trial protocol bundle is unavailable or unsafe") from exc
    if hashlib.sha256(protocol_bytes).hexdigest() != protocol_sha256:
        raise ValueError("frozen trial protocol bytes do not match their content address")
    try:
        manifest = decode_unique_json(manifest_bytes.decode("utf-8"))
        preregistration = decode_unique_json(preregistration_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        raise ValueError("frozen trial protocol manifest or preregistration is invalid") from None
    canonical = canonical_preregistration_bytes(preregistration)
    validate_protocol_gate_consistency(protocol_bytes, preregistration)
    preregistration_sha256 = hashlib.sha256(canonical).hexdigest()
    if (
        preregistration_bytes != canonical
        or not isinstance(manifest, dict)
        or manifest.get("schema") != "aetherstack.frozen-trial-registration/1"
        or manifest.get("protocol_sha256") != protocol_sha256
        or not re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("source_protocol_sha256", "")))
        or manifest.get("tenant_namespace") != tenant_namespace
        or manifest.get("registration_fields_complete") is not True
        or manifest.get("data_rights_verified") is not False
        or manifest.get("execution_authorized") is not False
        or manifest.get("workbench_preregistration_sha256") != preregistration_sha256
    ):
        raise ValueError("frozen trial protocol hash, preregistration, or authorization manifest does not verify")
    embedded_digest = protocol_field_value(protocol_bytes, "Workbench preregistration SHA-256").strip().strip("`").lower()
    if embedded_digest != preregistration_sha256:
        raise ValueError("frozen protocol does not bind the pinned Workbench preregistration hash")
    embedded_count = protocol_field_value(protocol_bytes, "Planned independent matched-block count").strip().strip("`")
    if preregistration.get("planned_matched_block_count") is not None and embedded_count != str(preregistration["planned_matched_block_count"]):
        raise ValueError("frozen protocol planned matched-block count does not match the pinned Workbench preregistration")
    if preregistration.get("schema_version") >= 3:
        expected_config_digest = policy_configuration_manifest_sha256(preregistration["policy_configurations"])
        embedded_config_digest = protocol_field_value(
            protocol_bytes, "Three-arm configuration manifest SHA-256"
        ).strip().strip("`").lower()
        if embedded_config_digest != expected_config_digest:
            raise ValueError("frozen protocol configuration manifest does not match the pinned Workbench preregistration")
    if expected_preregistration is not None:
        expected = canonical_preregistration_bytes(expected_preregistration, allow_bound_protocol_hash=True)
        if expected != canonical:
            raise ValueError("frozen trial protocol preregistration does not match the Workbench submission")
    return {
        "frozen_trial_protocol_reference": f"{tenant_namespace}/{protocol_sha256}/protocol.md",
        "frozen_trial_protocol_sha256": protocol_sha256,
        "frozen_trial_workbench_preregistration_sha256": preregistration_sha256,
        "tenant_namespace": tenant_namespace,
    }
