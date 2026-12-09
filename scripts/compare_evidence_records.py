#!/usr/bin/env python3
"""Check whether two v1 records describe compatible evidence dimensions."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/backend"))

from evidence_record_store import EvidenceRecordError, _verify_local_github_source, compare_evidence_records, validate_evidence_record  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    args = parser.parse_args()
    schema = ROOT / "vision/schemas/evidence-record-v1.schema.json"
    try:
        records = [
            validate_evidence_record(path.read_bytes(), schema_path=schema)
            for path in (args.left, args.right)
        ]
    except (OSError, EvidenceRecordError) as exc:
        print(f"evidence record comparison failed: {exc}", file=sys.stderr)
        return 2
    source_checks = tuple(_verify_local_github_source(record, ROOT) for record in records)
    result = compare_evidence_records(*records, source_checks=source_checks)
    result["record_ids"] = [record["record_id"] for record in records]
    result["source_checks"] = list(source_checks)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
