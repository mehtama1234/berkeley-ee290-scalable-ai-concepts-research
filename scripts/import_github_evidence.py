#!/usr/bin/env python3
"""Stage a pinned GitHub source for local AetherStack evidence verification."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/backend"))

from github_evidence import GitHubEvidenceError, import_pinned_github_source  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_uri", help="GitHub blob/raw URL pinned to a full commit SHA")
    parser.add_argument("sha256", help="expected SHA-256 of the exact file bytes")
    args = parser.parse_args()
    try:
        receipt = import_pinned_github_source(
            args.source_uri,
            args.sha256,
            repository_root=ROOT,
            token=os.environ.get("AETHERSTACK_GITHUB_TOKEN"),
        )
    except GitHubEvidenceError as exc:
        print(f"evidence import failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
