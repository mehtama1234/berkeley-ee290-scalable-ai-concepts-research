#!/usr/bin/env python3
"""Verify the checked-in static federation report against current local inputs."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app/backend"))

from services.common.private_files import hash_file_no_follow  # noqa: E402
from federated_report import (
    EvidenceRecordError, MAX_FEDERATED_REPORT_BYTES, build_federated_report,
)  # noqa: E402


SNAPSHOT = ROOT / "app/frontend/public/static-data/evidence-federated-report.json"


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def verify_snapshot(snapshot_path: Path, expected: dict) -> str:
    try:
        _, _, raw = hash_file_no_follow(
            snapshot_path, max_bytes=MAX_FEDERATED_REPORT_BYTES, collect_bytes=True,
        )
        if raw is None:
            raise ValueError("snapshot bytes could not be read")
        snapshot = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_object
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise EvidenceRecordError(f"static federation report is unreadable or ambiguous: {exc}") from None
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "aetherstack.federated-validation-report/1":
        raise EvidenceRecordError("static federation report has an unsupported shape or schema")
    content = {key: value for key, value in snapshot.items() if key not in {"generated_at", "content_sha256"}}
    calculated = hashlib.sha256(
        json.dumps(content, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if snapshot.get("content_sha256") != calculated:
        raise EvidenceRecordError("static federation report content digest does not verify")
    if snapshot["content_sha256"] != expected.get("content_sha256"):
        raise EvidenceRecordError("static federation report is stale for the current records, sources, schema, or builder")
    return calculated


def main() -> int:
    expected = build_federated_report(
        repository_root=ROOT,
        records_dir=ROOT / "data/exports/federated-evidence",
    )
    try:
        digest = verify_snapshot(SNAPSHOT, expected)
    except EvidenceRecordError as exc:
        print(f"federated report snapshot check failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": "verified", "content_sha256": digest}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
