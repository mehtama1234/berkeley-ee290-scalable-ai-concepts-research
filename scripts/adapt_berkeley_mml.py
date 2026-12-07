#!/usr/bin/env python3
"""Export a Berkeley MML packet as an AetherStack v1 evidence record."""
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
    EvidenceAdapterError, _read_stable_file, _repository_file, adapt_berkeley_mml_packet,
    build_adapter_lineage_receipt,
)
from safe_artifact import atomic_write_artifact  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", help="repository-relative mml/*.json path")
    parser.add_argument("--revision", help="full Git commit SHA; defaults to the checked-out HEAD")
    parser.add_argument("--output", type=Path, help="write JSON here instead of stdout")
    parser.add_argument("--lineage-output", type=Path, help="write an input-to-record provenance receipt")
    args = parser.parse_args()
    revision = args.revision
    if not revision:
        try:
            revision = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            parser.error("could not resolve git HEAD; pass --revision explicitly")
    try:
        packet_path, packet_relative = _repository_file(ROOT, Path(args.packet), label="MML packet")
        packet_bytes = _read_stable_file(packet_path, max_bytes=4 * 1024 * 1024, label="MML packet")
        packet_data = json.loads(packet_bytes)
        pinned_paths = [packet_relative, packet_data["evidence"]["source"]]
        for repo_path in pinned_paths:
            pinned_bytes = subprocess.run(
                ["git", "show", f"{revision}:{repo_path}"],
                cwd=ROOT,
                check=True,
                capture_output=True,
            ).stdout
            current_path, _ = _repository_file(ROOT, Path(repo_path), label="pinned MML source")
            current_bytes = _read_stable_file(current_path, max_bytes=32 * 1024 * 1024, label="pinned MML source")
            if current_bytes != pinned_bytes:
                raise EvidenceAdapterError(
                    f"{repo_path} differs from revision {revision}; export from the matching checkout"
                )
        record, lineage = adapt_berkeley_mml_packet(
            args.packet, repository_root=ROOT, revision=revision, return_lineage=True,
        )
        lineage_receipt = build_adapter_lineage_receipt(
            record, lineage, adapter_name="berkeley_mml_packet", repository_root=ROOT,
        )
    except (EvidenceAdapterError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"MML adaptation failed: {exc}", file=sys.stderr)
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
            print(f"MML lineage output failed: {exc}", file=sys.stderr)
            return 2
    if args.output:
        try:
            atomic_write_artifact(args.output, encoded.encode("utf-8"))
        except (OSError, ValueError) as exc:
            print(f"MML adaptation output failed: {exc}", file=sys.stderr)
            return 2
    else:
        print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
