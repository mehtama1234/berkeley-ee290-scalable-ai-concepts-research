#!/usr/bin/env python3
"""Capture bounded local exports for external-audit pin review; makes no network requests."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, canonical_digest
from scripts.safe_artifact import atomic_create_artifact
from services.common.private_files import hash_file_no_follow, open_private_directory
from services.common.strict_json import decode_unique_json

PIN_NAMES = ("checkpoint_public_key", "provider_public_key", "attestor_public_key", "custody_trust_manifest")
MAX_SOURCE_BYTES = 2 * 1024 * 1024
INPUT_SCHEMA = ROOT / "vision/schemas/external-audit-pin-source-capture-input-v1.schema.json"
OUTPUT_SCHEMA = ROOT / "vision/schemas/external-audit-pin-source-capture-v1.schema.json"


def _read_json(path: Path, max_bytes: int) -> tuple[dict, bytes]:
    _, _, raw = hash_file_no_follow(path, max_bytes=max_bytes, collect_bytes=True)
    if raw is None:
        raise ValueError("pin_source_capture_input_read_failed")
    value = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("pin_source_capture_input_must_be_object")
    return value, raw


def _safe_relative(value: str) -> tuple[str, ...]:
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or ".." in path.parts or "." in path.parts
            or "\\" in value or "\x00" in value):
        raise ValueError("pin_source_capture_source_path_invalid")
    return path.parts


def _prepare_output_dir(output_root: Path, capture_id: str) -> Path:
    descriptor = open_private_directory(output_root, create=True)
    try:
        info = os.fstat(descriptor)
        if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077
                or info.st_uid not in {0, os.geteuid()}):
            raise ValueError("pin_source_capture_output_root_must_be_private")
        os.mkdir(capture_id, 0o700, dir_fd=descriptor)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return output_root / capture_id


def capture_sources(*, input_path: Path, source_root: Path, output_root: Path,
                    retrieved_by: str, now: datetime | None = None) -> dict:
    manifest, _ = _read_json(input_path, MAX_BYTES)
    Draft202012Validator(decode_unique_json(INPUT_SCHEMA.read_text(encoding="utf-8"))).validate(manifest)
    if not isinstance(retrieved_by, str) or not retrieved_by.strip():
        raise ValueError("pin_source_capture_retriever_required")
    root = source_root.resolve(strict=True)
    observed_names = [item["pin_name"] for item in manifest["sources"]]
    if len(set(observed_names)) != len(PIN_NAMES) or set(observed_names) != set(PIN_NAMES):
        raise ValueError("pin_source_capture_sources_must_cover_each_pin_once")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    captured_at = instant.isoformat().replace("+00:00", "Z")
    output_dir = _prepare_output_dir(output_root, manifest["capture_id"])
    entries = []
    for source in sorted(manifest["sources"], key=lambda item: item["pin_name"]):
        relative_parts = _safe_relative(source["path"])
        source_path = root.joinpath(*relative_parts)
        observed_sha, size, raw = hash_file_no_follow(source_path,
            max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
        if raw is None:
            raise ValueError("pin_source_capture_source_read_failed")
        capture_path = f"{source['pin_name']}.bin"
        atomic_create_artifact(output_dir / capture_path, raw, mode=0o600)
        entries.append({
            "pin_name": source["pin_name"],
            "expected_sha256": source["expected_sha256"],
            "observed_sha256": observed_sha,
            "size_bytes": size,
            "source_reference": source["source_reference"],
            "source_owner": source["source_owner"],
            "capture_path": capture_path,
            "retrieved_by": retrieved_by.strip(),
            "captured_at": captured_at,
            "pin_digest_matches": observed_sha == source["expected_sha256"],
        })
    report = {
        "schema": "aetherstack.external-audit-pin-source-capture/1",
        "capture_id": manifest["capture_id"],
        "inventory_sha256": manifest["inventory_sha256"],
        "retrieved_by": retrieved_by.strip(), "captured_at": captured_at,
        "sources": entries,
        "all_pin_digests_match": all(item["pin_digest_matches"] for item in entries),
        "source_origin_independently_verified": False,
    }
    report["capture_sha256"] = canonical_digest(report)
    Draft202012Validator(decode_unique_json(OUTPUT_SCHEMA.read_text(encoding="utf-8"))).validate(report)
    output_path = output_dir / "capture-manifest.json"
    raw_report = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode("utf-8")
    atomic_create_artifact(output_path, raw_report, mode=0o600)
    return {"report": report, "manifest_path": output_path,
        "manifest_file_sha256": hashlib.sha256(raw_report).hexdigest()}


def verify_capture_manifest(*, manifest_path: Path, expected_manifest_sha256: str,
        expected_inventory_sha256: str, expected_pins: dict[str, str]) -> dict:
    manifest, raw = _read_json(manifest_path, MAX_BYTES)
    if hashlib.sha256(raw).hexdigest() != expected_manifest_sha256:
        raise ValueError("pin_source_capture_manifest_pin_mismatch")
    Draft202012Validator(decode_unique_json(OUTPUT_SCHEMA.read_text(encoding="utf-8"))).validate(manifest)
    unsigned = {key: value for key, value in manifest.items() if key != "capture_sha256"}
    if canonical_digest(unsigned) != manifest["capture_sha256"]:
        raise ValueError("pin_source_capture_manifest_digest_mismatch")
    if manifest["inventory_sha256"] != expected_inventory_sha256:
        raise ValueError("pin_source_capture_inventory_mismatch")
    if set(expected_pins) != set(PIN_NAMES):
        raise ValueError("pin_source_capture_expected_pins_incomplete")
    source_items = manifest["sources"]
    names = [item["pin_name"] for item in source_items]
    capture_paths = [item["capture_path"] for item in source_items]
    observed = {item["pin_name"]: item["observed_sha256"] for item in source_items}
    expected = {item["pin_name"]: item["expected_sha256"] for item in source_items}
    if (len(set(names)) != len(PIN_NAMES) or set(names) != set(PIN_NAMES)
            or len(set(capture_paths)) != len(PIN_NAMES)
            or observed != expected_pins or expected != expected_pins
            or any(item["pin_digest_matches"] is not True for item in source_items)
            or not manifest["all_pin_digests_match"]):
        raise ValueError("pin_source_capture_pin_comparison_failed")
    root = manifest_path.parent
    before = {}
    for item in manifest["sources"]:
        parts = _safe_relative(item["capture_path"])
        path = root.joinpath(*parts)
        digest, size, _ = hash_file_no_follow(path, max_bytes=MAX_SOURCE_BYTES)
        if digest != item["observed_sha256"] or size != item["size_bytes"]:
            raise ValueError("pin_source_capture_artifact_digest_mismatch")
        before[item["pin_name"]] = digest
    current, current_raw = _read_json(manifest_path, MAX_BYTES)
    if current_raw != raw or current != manifest:
        raise ValueError("pin_source_capture_manifest_changed_during_verification")
    for item in manifest["sources"]:
        path = root.joinpath(*_safe_relative(item["capture_path"]))
        digest, size, _ = hash_file_no_follow(path, max_bytes=MAX_SOURCE_BYTES)
        if digest != before[item["pin_name"]] or size != item["size_bytes"]:
            raise ValueError("pin_source_capture_artifact_changed_during_verification")
    return {"capture_sha256": manifest["capture_sha256"],
        "manifest_file_sha256": expected_manifest_sha256,
        "inventory_sha256": expected_inventory_sha256,
        "retrieved_by": manifest["retrieved_by"], "captured_at": manifest["captured_at"],
        "captured_source_count": len(manifest["sources"]),
        "sources": manifest["sources"],
        "all_pin_digests_match": True,
        "source_origin_independently_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--retrieved-by", required=True)
    args = parser.parse_args()
    try:
        result = capture_sources(input_path=args.input, source_root=args.source_root,
            output_root=args.output_root, retrieved_by=args.retrieved_by)
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"captured": False, "error": str(exc),
            "source_origin_independently_verified": False,
            "production_access_granted": False, "deployment_triggered": False}, sort_keys=True))
        return 2
    report = result["report"]
    print(json.dumps({"captured": True, "manifest_path": str(result["manifest_path"]),
        "capture_sha256": report["capture_sha256"],
        "manifest_file_sha256": result["manifest_file_sha256"],
        "all_pin_digests_match": report["all_pin_digests_match"],
        "source_origin_independently_verified": False}, sort_keys=True))
    return 0 if report["all_pin_digests_match"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
