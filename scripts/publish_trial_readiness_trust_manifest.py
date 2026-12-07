#!/usr/bin/env python3
"""Validate and publish a reviewed organization signer trust manifest."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

MAX_INPUT_BYTES = 1024 * 1024
SCHEMA_PATH = ROOT / "vision/schemas/trial-readiness-export-trust-manifest-v1.schema.json"
SCHEMA_ID = "aetherstack.trial-readiness-trust-manifest/1"


def _timestamp(value: str, label: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise ValueError(f"invalid_{label}_timestamp") from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"timezone_required_{label}")
    return result.astimezone(timezone.utc)


def validate_and_canonicalize(raw: bytes) -> bytes:
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("manifest_too_large")
    try:
        manifest = decode_unique_json(raw.decode("utf-8"))
        schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError, ValueError):
        raise ValueError("invalid_manifest_json_or_schema") from None
    if not isinstance(manifest, dict):
        raise ValueError("manifest_root_must_be_object")
    try:
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(manifest)
    except Exception as exc:
        # Keep diagnostics bounded and free of paths or manifest content.
        from jsonschema.exceptions import SchemaError, ValidationError
        if isinstance(exc, (SchemaError, ValidationError)):
            raise ValueError("manifest_schema_validation_failed") from None
        raise
    if manifest.get("schema") != SCHEMA_ID:
        raise ValueError("unsupported_manifest_schema")
    issued = _timestamp(manifest["issued_at"], "issued_at")
    expires = _timestamp(manifest["expires_at"], "expires_at")
    if expires <= issued:
        raise ValueError("manifest_expiry_must_follow_issue_time")
    ids = [entry["key_id"] for entry in manifest["keys"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate_signer_key_id")
    keys = []
    for entry in manifest["keys"]:
        start = _timestamp(entry["valid_from"], "key_valid_from")
        end = _timestamp(entry["valid_until"], "key_valid_until")
        if end <= start:
            raise ValueError("key_expiry_must_follow_valid_from")
        keys.append(entry)
    manifest = dict(manifest)
    manifest["keys"] = sorted(keys, key=lambda entry: entry["key_id"])
    encoded = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    if len(encoded) > MAX_INPUT_BYTES:
        raise ValueError("canonical_manifest_too_large")
    return encoded


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_draft", type=Path, help="organization-reviewed trust manifest JSON")
    parser.add_argument("--output", type=Path, required=True, help="new private manifest file; never overwrites")
    args = parser.parse_args()
    try:
        _, _, raw = hash_file_no_follow(args.reviewed_draft, max_bytes=MAX_INPUT_BYTES, collect_bytes=True)
        if raw is None:
            raise ValueError("manifest_read_failed")
        content = validate_and_canonicalize(raw)
        atomic_create_artifact(args.output, content, mode=0o600)
    except (OSError, ValueError) as exc:
        print(json.dumps({"published": False, "error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({
        "published": True,
        "schema": SCHEMA_ID,
        "manifest_id": json.loads(content)["manifest_id"],
        "manifest_sha256": hashlib.sha256(content).hexdigest(),
        "pin_must_be_independently_approved": True,
        "authorization_changed": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
