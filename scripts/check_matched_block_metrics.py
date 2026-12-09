#!/usr/bin/env python3
"""Preflight a source-pinned matched-block metrics JSON document."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "vision/schemas/matched-block-metrics-v1.schema.json"
MAX_JSON_BYTES = 32 * 1024 * 1024


class MatchedMetricsError(ValueError):
    """Malformed, oversized, or internally inconsistent matched-block source."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def _reject_constant(value: str):
    raise ValueError(f"non-JSON numeric constant: {value}")


def _read_bounded(path: Path) -> bytes:
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise MatchedMetricsError("platform does not support no-follow source reads")
    path = Path(path)
    if ".." in path.parts:
        raise MatchedMetricsError("source path cannot contain parent-directory traversal")
    absolute = path if path.is_absolute() else Path.cwd() / path
    parts = absolute.parts[1:] if absolute.is_absolute() else absolute.parts
    if not parts:
        raise MatchedMetricsError("source path must name a regular file")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        directory_descriptor = os.open(os.sep, directory_flags)
    except OSError as exc:
        raise MatchedMetricsError(f"cannot open source path without following directory links: {exc}") from None
    try:
        for part in parts[:-1]:
            try:
                next_directory = os.open(part, directory_flags, dir_fd=directory_descriptor)
            except OSError as exc:
                raise MatchedMetricsError(f"cannot traverse source path without following directory links: {exc}") from None
            os.close(directory_descriptor)
            directory_descriptor = next_directory
        try:
            descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_descriptor)
        except OSError as exc:
            raise MatchedMetricsError(f"cannot open source without following links: {exc}") from None
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise MatchedMetricsError("source must be a regular file")
            with os.fdopen(descriptor, "rb", closefd=False) as handle:
                raw = handle.read(MAX_JSON_BYTES + 1)
        finally:
            os.close(descriptor)
    finally:
        os.close(directory_descriptor)
    if len(raw) > MAX_JSON_BYTES:
        raise MatchedMetricsError(f"source exceeds the {MAX_JSON_BYTES}-byte limit")
    return raw


def inspect_source(path: Path) -> dict:
    raw = _read_bounded(path)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise MatchedMetricsError(f"source must be unambiguous UTF-8 JSON: {exc}") from None

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(value), key=lambda error: tuple(str(part) for part in error.absolute_path))
    if errors:
        error = errors[0]
        location = "/" + "/".join(str(part) for part in error.absolute_path) if error.absolute_path else "/"
        raise MatchedMetricsError(f"schema violation at {location}: {error.message}")

    blocks = value["blocks"]
    ids = [block["block_id"] for block in blocks]
    if len(ids) != len(set(ids)):
        raise MatchedMetricsError("block_id values must be unique")
    for index, block in enumerate(blocks):
        eligible = block["eligible_tasks"]
        for arm, metrics in block["policies"].items():
            if metrics["submitted"] > eligible:
                raise MatchedMetricsError(f"blocks[{index}].policies.{arm}.submitted exceeds eligible_tasks")
            if metrics["accepted"] > metrics["submitted"]:
                raise MatchedMetricsError(f"blocks[{index}].policies.{arm}.accepted exceeds submitted")
            if metrics["on_time"] > metrics["submitted"]:
                raise MatchedMetricsError(f"blocks[{index}].policies.{arm}.on_time exceeds submitted")
            if metrics["accepted_on_time"] > min(metrics["accepted"], metrics["on_time"]):
                raise MatchedMetricsError(f"blocks[{index}].policies.{arm}.accepted_on_time exceeds accepted or on_time")
            if metrics["accepted_on_time"] < metrics["accepted"] + metrics["on_time"] - metrics["submitted"]:
                raise MatchedMetricsError(
                    f"blocks[{index}].policies.{arm}.accepted_on_time is below the minimum possible overlap"
                )
            if metrics["human_interventions"] > metrics["submitted"]:
                raise MatchedMetricsError(
                    f"blocks[{index}].policies.{arm}.human_interventions exceeds submitted"
                )

    return {
        "schema": "aetherstack.matched-block-metrics-check/1",
        "status": "valid",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "block_count": len(blocks),
        "blocks": [
            {"block_id": block["block_id"], "eligible_tasks": block["eligible_tasks"],
             "source_json_pointer": f"/blocks/{index}"}
            for index, block in enumerate(blocks)
        ],
        "limitations": [
            "This validates structure and internal count constraints only.",
            "It does not establish source authenticity, data rights, or held-out execution authorization.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="matched-block metrics JSON to preflight")
    args = parser.parse_args(argv)
    try:
        report = inspect_source(args.source)
    except (MatchedMetricsError, OSError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
