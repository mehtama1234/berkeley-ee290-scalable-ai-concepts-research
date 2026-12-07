#!/usr/bin/env python3
"""Strictly validate and preserve an AetherStack federated evidence record."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app/backend"))

from evidence_record_store import (  # noqa: E402
    MAX_RECORD_BYTES, EvidenceRecordError, import_evidence_record,
)
from services.common.private_files import FileTooLargeError, hash_file_no_follow  # noqa: E402


def read_record_bytes(path: Path) -> bytes:
    """Read at most the evidence schema's size limit plus one byte."""
    try:
        _, _, record_bytes = hash_file_no_follow(
            path, max_bytes=MAX_RECORD_BYTES, collect_bytes=True,
        )
    except FileTooLargeError as exc:
        raise EvidenceRecordError("evidence record exceeds the 4 MiB import limit") from exc
    except (OSError, ValueError) as exc:
        raise EvidenceRecordError(f"evidence record cannot be read safely: {exc}") from None
    if record_bytes is None:
        raise EvidenceRecordError("evidence record cannot be read safely")
    if len(record_bytes) > MAX_RECORD_BYTES:
        raise EvidenceRecordError("evidence record exceeds the 4 MiB import limit")
    return record_bytes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="v1 JSON record to import")
    parser.add_argument("--sha256", required=True, help="expected SHA-256 of the exact JSON bytes")
    args = parser.parse_args()
    record_path = args.record if args.record.is_absolute() else ROOT / args.record
    try:
        record_bytes = read_record_bytes(record_path)
        receipt = import_evidence_record(
            record_bytes,
            expected_sha256=args.sha256,
            repository_root=ROOT,
        )
    except (OSError, EvidenceRecordError) as exc:
        print(f"evidence record import failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
