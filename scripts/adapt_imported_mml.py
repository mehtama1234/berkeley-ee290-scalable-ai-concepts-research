#!/usr/bin/env python3
"""Adapt an imported MML packet and its imported cited source as evidence v1."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app/backend"))

from evidence_adapters import (  # noqa: E402
    EvidenceAdapterError, adapt_imported_mml_packet, build_adapter_lineage_receipt,
)
from safe_artifact import atomic_write_artifact  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, help="locally imported MML packet bytes")
    parser.add_argument("cited_source", type=Path, help="locally imported exact source bytes cited by the packet")
    parser.add_argument("--packet-sha256", required=True)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--packet-receipt", type=Path, help="packet provenance receipt; defaults to sibling receipt")
    parser.add_argument("--source-receipt", type=Path, help="source provenance receipt; defaults to sibling receipt")
    parser.add_argument("--output", type=Path, help="write JSON here instead of stdout")
    parser.add_argument("--lineage-output", type=Path, help="write an input-to-record provenance receipt")
    args = parser.parse_args()
    packet_receipt = args.packet_receipt or args.packet.with_suffix(".provenance.json")
    source_receipt = args.source_receipt or args.cited_source.with_suffix(".provenance.json")
    try:
        record, lineage = adapt_imported_mml_packet(
            args.packet,
            packet_receipt,
            args.cited_source,
            source_receipt,
            repository_root=ROOT,
            expected_packet_sha256=args.packet_sha256,
            expected_source_sha256=args.source_sha256,
            return_lineage=True,
        )
        lineage_receipt = build_adapter_lineage_receipt(
            record, lineage, adapter_name="imported_mml_packet", repository_root=ROOT,
        )
    except (EvidenceAdapterError, OSError) as exc:
        print(f"imported MML adaptation failed: {exc}", file=sys.stderr)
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
            print(f"imported MML lineage output failed: {exc}", file=sys.stderr)
            return 2
    if args.output:
        try:
            atomic_write_artifact(args.output, encoded.encode("utf-8"))
        except (OSError, ValueError) as exc:
            print(f"imported MML adaptation output failed: {exc}", file=sys.stderr)
            return 2
    else:
        print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
