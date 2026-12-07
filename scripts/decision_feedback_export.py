#!/usr/bin/env python3
"""Create or verify a tenant-bound saved decision feedback report export."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.decision_feedback_export import create_export, verify_export  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402


def _load(path: Path) -> object:
    return decode_unique_json(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    export = subparsers.add_parser("export", help="wrap a saved authenticated feedback report")
    export.add_argument("--tenant-id", required=True)
    export.add_argument("--report", type=Path, required=True, help="saved response from GET /decision-records/feedback-report")
    export.add_argument("--output", type=Path, required=True)
    verify = subparsers.add_parser("verify", help="verify digests and optionally check staleness")
    verify.add_argument("artifact", type=Path)
    verify.add_argument("--expected-tenant-id", required=True)
    verify.add_argument("--current-report", type=Path, help="latest authenticated feedback export from /feedback-report/export")
    verify.add_argument("--audit-proof", type=Path, help="tenant-scoped proof from /feedback-report/audit-proofs/{audit_id}")
    args = parser.parse_args()
    try:
        if args.command == "export":
            artifact = create_export(args.tenant_id, _load(args.report))
            atomic_create_artifact(
                args.output,
                (json.dumps(artifact, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
                mode=0o600,
            )
            result = {"valid": True, "artifact_sha256": artifact["artifact_sha256"],
                      "report_sha256": artifact["report_sha256"], "tenant_id": artifact["tenant_id"]}
        else:
            result = verify_export(
                _load(args.artifact), expected_tenant_id=args.expected_tenant_id,
                current_report=_load(args.current_report) if args.current_report else None,
                audit_proof=_load(args.audit_proof) if args.audit_proof else None,
            )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
