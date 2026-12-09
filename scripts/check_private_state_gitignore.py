#!/usr/bin/env python3
"""Ensure default operator-private state is ignored without hiding public inputs."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PRIVATE_PATHS = (
    "data/state/aetherstack_decisions.sqlite3",
    "data/state/aetherstack_decisions.sqlite3-journal",
    "data/state/aetherstack_decisions.sqlite3-shm",
    "data/state/aetherstack_decisions.sqlite3-wal",
    "data/state/private-evidence/tenant/sha256-record.json",
)
REVIEWABLE_PATHS = (
    "data/state/backfill_registry.jsonl",
    "data/state/gdrive_sync_state.json",
    "data/exports/federated-evidence/record.json",
    "data/evidence/federated-imports/00/sha256-record.json",
)


def is_ignored(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", "--", path],
        cwd=ROOT,
        check=False,
    )
    if result.returncode not in {0, 1}:
        raise RuntimeError(f"git check-ignore failed for {path!r} (exit {result.returncode})")
    return result.returncode == 0


def main() -> int:
    try:
        missing = [path for path in PRIVATE_PATHS if not is_ignored(path)]
        hidden = [path for path in REVIEWABLE_PATHS if is_ignored(path)]
    except (OSError, RuntimeError) as exc:
        print(f"private state ignore check failed: {exc}", file=sys.stderr)
        return 2
    if missing or hidden:
        if missing:
            print("private runtime paths are not ignored: " + ", ".join(missing), file=sys.stderr)
        if hidden:
            print("reviewable public paths are unexpectedly ignored: " + ", ".join(hidden), file=sys.stderr)
        return 1
    print("private runtime paths are ignored; public evidence and workflow state remain visible")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
