#!/usr/bin/env python3
"""Export one hash-pinned Signal Desk signal as a conservative v1 record."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app/backend"))

from evidence_adapters import (  # noqa: E402
    EvidenceAdapterError, _read_stable_file, _repository_file, adapt_signaldesk_signal,
    build_adapter_lineage_receipt,
)
from github_evidence import parse_pinned_github_source  # noqa: E402
from safe_artifact import atomic_write_artifact  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", help="locally staged Signal Desk signal-ledger JSON")
    parser.add_argument("signal_id", help="exact append-only signal identifier")
    parser.add_argument("--ledger-sha256", required=True, help="expected SHA-256 from the pinned-source record")
    parser.add_argument("--receipt", type=Path, help="import receipt (defaults to the ledger's .provenance.json sibling)")
    parser.add_argument("--source-revision", help="full local Git revision for the cited AetherStack source")
    parser.add_argument("--output", type=Path, help="write JSON here instead of stdout")
    parser.add_argument("--lineage-output", type=Path, help="write an input-to-record provenance receipt")
    args = parser.parse_args()
    receipt = args.receipt or Path(args.ledger).with_suffix(".provenance.json")
    source_revision = args.source_revision
    if not source_revision:
        try:
            source_revision = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            parser.error("could not resolve local Git HEAD; pass --source-revision explicitly")
    try:
        record, lineage = adapt_signaldesk_signal(
            Path(args.ledger),
            receipt,
            args.signal_id,
            repository_root=ROOT,
            source_revision=source_revision,
            expected_ledger_sha256=args.ledger_sha256,
            return_lineage=True,
        )
        pinned = parse_pinned_github_source(record["source"]["uri"])
        if pinned.commit != source_revision.lower():
            raise EvidenceAdapterError("cited source URI revision differs from the requested source revision")
        source_path = pinned.source_path
        pinned_source_bytes = subprocess.run(
            ["git", "show", f"{source_revision}:{source_path}"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        ).stdout
        local_path, _ = _repository_file(ROOT, Path(source_path), label="cited AetherStack source")
        local_bytes = _read_stable_file(
            local_path, max_bytes=32 * 1024 * 1024, label="cited AetherStack source",
        )
        if local_bytes != pinned_source_bytes:
            raise EvidenceAdapterError(f"cited source differs from local revision {source_revision}")
        lineage_receipt = build_adapter_lineage_receipt(
            record, lineage, adapter_name="signaldesk_signal", repository_root=ROOT,
        )
    except (EvidenceAdapterError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Signal Desk adaptation failed: {exc}", file=sys.stderr)
        return 2
    encoded = json.dumps(record, indent=2, sort_keys=True) + "\n"
    lineage_output = args.lineage_output
    if lineage_output is None and args.output is not None:
        lineage_output = args.output.with_suffix(".adapter-provenance.json")
    if lineage_output is not None:
        try:
            # Publish provenance first; the record file is the report's commit marker.
            atomic_write_artifact(
                lineage_output,
                (json.dumps(lineage_receipt, indent=2, sort_keys=True) + "\n").encode("utf-8"),
            )
        except (OSError, ValueError) as exc:
            print(f"Signal Desk lineage output failed: {exc}", file=sys.stderr)
            return 2
    if args.output:
        try:
            atomic_write_artifact(args.output, encoded.encode("utf-8"))
        except (OSError, ValueError) as exc:
            print(f"Signal Desk adaptation output failed: {exc}", file=sys.stderr)
            return 2
    else:
        print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
