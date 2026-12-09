#!/usr/bin/env python3
"""Create a no-overwrite runtime pin for an operator-approved latest checkpoint anchor."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from scripts.verify_latest_checkpoint_anchor_runtime_pin import create_pin  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor-sequence", type=int, required=True)
    parser.add_argument("--anchor-receipt-sha256", required=True)
    parser.add_argument("--pinned-by", required=True)
    parser.add_argument("--approval-reference", required=True)
    parser.add_argument("--valid-for-seconds", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        value = create_pin(anchor_sequence=args.anchor_sequence,
                           anchor_receipt_sha256=args.anchor_receipt_sha256,
                           pinned_by=args.pinned_by, approval_reference=args.approval_reference,
                           valid_for_seconds=args.valid_for_seconds)
        atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except Exception as exc:
        print(json.dumps({"created": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"created": True, "anchor_sequence": value["anchor_sequence"],
                      "anchor_receipt_sha256": value["anchor_receipt_sha256"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
