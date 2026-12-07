#!/usr/bin/env python3
"""Run the isolated synthetic role-map, freeze, and preflight journeys."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TEST = ROOT / "app/backend/tests/test_trial_input_preflight.py"
ROLE_MAP_TEMPLATE = ROOT / "vision/templates/trial-input-role-map.template.json"
ROLE_MAP_SCHEMA = ROOT / "vision/schemas/trial-input-role-map-v1.schema.json"
sys.path.insert(0, str(ROOT))

from services.common.strict_json import decode_unique_json  # noqa: E402
TEST_CASES = (
    "test_role_map_builds_exact_manifest_and_rejects_duplicates",
    "test_frozen_registration_bundle_passes_role_map_builder_and_preflight",
    "test_manifest_builder_rejects_invalid_output_schema_before_publication",
    "test_smoke_runner_rejects_corrupted_role_map_contract_before_tests",
    "test_smoke_runner_reports_missing_dependencies_without_summary",
)


def validate_role_map_contract(schema_path: Path, template_path: Path) -> tuple[dict, list[str], bytes]:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError, ValidationError

    try:
        schema = decode_unique_json(schema_path.read_text(encoding="utf-8"))
        template_bytes = template_path.read_bytes()
        template = decode_unique_json(template_bytes.decode("utf-8"))
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(template)
        roles = schema["properties"]["artifacts"]["items"]["properties"]["role"]["enum"]
        template_roles = [item["role"] for item in template["artifacts"]]
    except (OSError, KeyError, TypeError, ValueError, SchemaError, ValidationError):
        raise ValueError("role map template or schema is invalid") from None
    if (
        template.get("schema") != "aetherstack.trial-input-role-map/1"
        or not isinstance(template.get("trial_id"), str)
        or not template["trial_id"].startswith("REPLACE_WITH_")
        or not isinstance(roles, list)
        or not all(isinstance(role, str) for role in roles)
        or not isinstance(template_roles, list)
        or not all(isinstance(role, str) for role in template_roles)
        or len(roles) != 15
        or len(template_roles) != len(roles) - 1
        or set(template_roles) != set(roles) - {"executor_key_rotation_approval"}
        or len(set(template_roles)) != len(template_roles)
    ):
        raise ValueError("role map template must cover all required roles; executor rotation approval stays optional")
    return template, roles, template_bytes


def main() -> int:
    if importlib.util.find_spec("pytest") is None or importlib.util.find_spec("jsonschema") is None:
        print("trial input smoke requires pytest and jsonschema", file=sys.stderr)
        return 2
    try:
        template, roles, template_bytes = validate_role_map_contract(ROLE_MAP_SCHEMA, ROLE_MAP_TEMPLATE)
    except ValueError as exc:
        print(f"trial input {exc}", file=sys.stderr)
        return 2

    command = [
        sys.executable, "-m", "pytest", "-q",
        *(f"{TEST}::{case}" for case in TEST_CASES),
    ]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if result.returncode:
        if result.stdout:
            print(result.stdout, end="", file=sys.stderr)
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        return result.returncode
    summary = {
        "schema": "aetherstack.trial-input-smoke-summary/1",
        "status": "passed",
        "role_map_template_sha256": hashlib.sha256(template_bytes).hexdigest(),
        "role_map_schema_version": 1,
        "schema_versions": [3, 4],
        "verified_source_count": len(template["artifacts"]),
        "frozen_registration_verified": True,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    }
    if (
        set(summary) != {
            "schema", "status", "role_map_template_sha256", "schema_versions",
            "role_map_schema_version",
            "verified_source_count", "frozen_registration_verified", "data_rights_verified",
            "held_out_execution_authorized", "eligible_for_held_out_execution",
        }
        or summary["schema_versions"] != [3, 4]
        or summary["role_map_schema_version"] != 1
        or summary["verified_source_count"] != len(template["artifacts"])
        or summary["frozen_registration_verified"] is not True
        or any(summary[gate] is not False for gate in (
            "data_rights_verified", "held_out_execution_authorized",
            "eligible_for_held_out_execution",
        ))
    ):
        print("trial input smoke summary contract failed", file=sys.stderr)
        return 2
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
