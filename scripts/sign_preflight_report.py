#!/usr/bin/env python3
"""Create a detached Ed25519 signature over exact preflight report bytes."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.preflight_report_signatures import sign_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--artifact-kind", choices=["trial_input_preflight_report", "decision_outcome_preflight_report"], required=True)
    parser.add_argument("--private-key", type=Path, required=True,
                        help="unencrypted Ed25519 PEM key; signing is performed in the operator-controlled environment")
    parser.add_argument("--output", type=Path, required=True,
                        help="new mode-0600 signature envelope; existing files are never replaced")
    args = parser.parse_args()
    try:
        envelope = sign_report(report_path=args.report, private_key_path=args.private_key,
                               artifact_kind=args.artifact_kind)
        from scripts.safe_artifact import atomic_create_artifact
        atomic_create_artifact(args.output, (json.dumps(envelope, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps({"status": "signature_created", "artifact_kind": args.artifact_kind,
                      "report_sha256": envelope["report_sha256"], "key_id": envelope["key_id"],
                      "trust_verified": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
