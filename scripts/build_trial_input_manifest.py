#!/usr/bin/env python3
"""Build a source-pinned trial-input manifest from an explicit role map."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.private_files import hash_file_no_follow, open_private_directory  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402
from scripts.preflight_trial_inputs import (  # noqa: E402
    MANIFEST_SCHEMA,
    MAX_MANIFEST_BYTES,
    MAX_TOTAL_SOURCE_BYTES,
    REQUIRED_ROLES,
    _hash_source_at,
    _safe_source_reference,
)
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402

ROLE_MAP_SCHEMA = "aetherstack.trial-input-role-map/1"
MANIFEST_SCHEMA_PATH = ROOT / "vision/schemas/trial-input-manifest-v1.schema.json"
OPTIONAL_ROLES = ("executor_key_rotation_approval",)


def build_trial_input_manifest(*, role_map_path: Path, source_root: Path) -> bytes:
    """Hash exactly the explicitly mapped roles without following links."""
    try:
        _, _, raw = hash_file_no_follow(
            role_map_path, max_bytes=MAX_MANIFEST_BYTES, collect_bytes=True,
        )
        if raw is None:
            raise ValueError("invalid_role_map")
        role_map = decode_unique_json(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise ValueError("invalid_role_map") from None

    if not isinstance(role_map, dict) or set(role_map) != {"schema", "trial_id", "artifacts"}:
        raise ValueError("invalid_role_map_fields")
    if role_map["schema"] != ROLE_MAP_SCHEMA:
        raise ValueError("unsupported_role_map_schema")
    trial_id = role_map["trial_id"]
    if not isinstance(trial_id, str) or not trial_id.strip() or len(trial_id) > 120:
        raise ValueError("invalid_trial_id")
    entries = role_map["artifacts"]
    if not isinstance(entries, list) or not len(REQUIRED_ROLES) <= len(entries) <= len(REQUIRED_ROLES) + len(OPTIONAL_ROLES):
        raise ValueError("role_map_must_contain_required_roles_and_supported_optional_roles")

    references: dict[str, Path] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"role", "reference"}:
            raise ValueError("invalid_role_map_entry")
        role = entry["role"]
        relative = _safe_source_reference(entry["reference"])
        if not isinstance(role, str) or role not in (*REQUIRED_ROLES, *OPTIONAL_ROLES) or relative is None or role in references:
            raise ValueError("invalid_or_duplicate_role_reference")
        references[role] = relative
    if not set(REQUIRED_ROLES).issubset(references):
        raise ValueError("role_map_must_contain_each_required_role_once")

    try:
        root_fd = open_private_directory(Path(source_root))
    except (OSError, ValueError):
        raise ValueError("source_root_unavailable") from None
    artifacts: list[dict[str, str]] = []
    total_bytes = 0
    try:
        for role in (*REQUIRED_ROLES, *OPTIONAL_ROLES):
            if role not in references:
                continue
            try:
                digest, size, _ = _hash_source_at(root_fd, references[role])
            except (OSError, ValueError):
                raise ValueError(f"source_unreadable:{role}") from None
            total_bytes += size
            if total_bytes > MAX_TOTAL_SOURCE_BYTES:
                raise ValueError("source_set_exceeds_aggregate_read_limit")
            artifacts.append({
                "role": role,
                "reference": references[role].as_posix(),
                "sha256": digest,
            })
    finally:
        os.close(root_fd)

    by_role = {item["role"]: item["sha256"] for item in artifacts}
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "trial_id": trial_id,
        "protocol_sha256": by_role["frozen_trial_protocol"],
        "workbench_preregistration_sha256": by_role["frozen_workbench_preregistration"],
        "artifacts": artifacts,
    }
    try:
        schema = json.loads(MANIFEST_SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(manifest)
    except (OSError, json.JSONDecodeError, SchemaError, ValidationError):
        raise ValueError("generated_manifest_schema_invalid") from None
    encoded = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(encoded) > MAX_MANIFEST_BYTES:
        raise ValueError("generated_manifest_exceeds_size_limit")
    return encoded


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role_map", type=Path, help="explicit trial-input-role-map-v1 JSON")
    parser.add_argument("--source-root", type=Path, required=True,
                        help="root directory for all role references")
    parser.add_argument("--output", type=Path,
                        help="new manifest path; existing files are never replaced")
    preview = parser.add_mutually_exclusive_group()
    preview.add_argument("--dry-run", action="store_true",
                         help="print the exact proposed manifest to stdout without writing it")
    preview.add_argument("--diff-to", type=Path,
                         help="show a read-only diff against an existing manifest")
    args = parser.parse_args()
    if not args.dry_run and args.diff_to is None and args.output is None:
        parser.error("--output is required unless --dry-run or --diff-to is used")
    if (args.dry_run or args.diff_to is not None) and args.output is not None:
        parser.error("preview modes cannot be combined with --output")
    try:
        content = build_trial_input_manifest(role_map_path=args.role_map, source_root=args.source_root)
        if args.dry_run:
            sys.stdout.buffer.write(content)
            return 0
        if args.diff_to is not None:
            try:
                _, _, existing_bytes = hash_file_no_follow(
                    args.diff_to, max_bytes=MAX_MANIFEST_BYTES, collect_bytes=True,
                )
            except FileNotFoundError:
                existing_bytes = b""
            if existing_bytes is None:
                raise ValueError("existing_manifest_unreadable")
            try:
                existing_text = existing_bytes.decode("utf-8")
                decode_unique_json(existing_text)
            except (UnicodeDecodeError, ValueError):
                raise ValueError("existing_manifest_invalid") from None
            proposed_text = content.decode("utf-8")
            sys.stdout.writelines(difflib.unified_diff(
                existing_text.splitlines(keepends=True),
                proposed_text.splitlines(keepends=True),
                fromfile="existing manifest", tofile="proposed manifest",
            ))
            return 0
        atomic_create_artifact(args.output, content, mode=0o600)
    except (OSError, ValueError) as exc:
        print(f"trial input manifest construction failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "schema": MANIFEST_SCHEMA,
        "manifest_sha256": hashlib.sha256(content).hexdigest(),
        "required_source_count": len(REQUIRED_ROLES),
        "output_created": True,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "eligible_for_held_out_execution": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
