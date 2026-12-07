#!/usr/bin/env python3
"""Check that the pinned Python lock still resolves from backend requirements."""
from __future__ import annotations

import difflib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = ROOT / "app/backend/requirements.txt"
LOCK = ROOT / "app/backend/requirements.lock"
EXPECTED_UV_VERSION = "0.13.9"


def normalized_requirements(path: Path) -> list[str]:
    """Ignore generated headers and provenance annotations, preserve pins and hashes."""
    return [
        line.rstrip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def main() -> int:
    try:
        version = subprocess.run(
            ["uv", "--version"], cwd=ROOT, check=True, capture_output=True, text=True,
        ).stdout.strip()
        match = re.match(r"uv\s+(\S+)", version)
        if not match or match.group(1) != EXPECTED_UV_VERSION:
            raise RuntimeError(f"lock check requires uv {EXPECTED_UV_VERSION}; found {version or 'unknown'}")
        with tempfile.TemporaryDirectory(prefix="aetherstack-lock-check-") as directory:
            resolved = Path(directory) / "resolved.lock"
            result = subprocess.run(
                [
                    "uv", "pip", "compile", "--generate-hashes", "--no-annotate", "--no-header",
                    "--python-version", "3.12", "--constraint", str(LOCK),
                    "--output-file", str(resolved), str(REQUIREMENTS),
                ],
                cwd=ROOT, check=False, capture_output=True, text=True,
            )
            if result.returncode:
                detail = result.stderr.strip() or result.stdout.strip()
                raise RuntimeError(f"dependency lock resolution failed: {detail}")
            expected = normalized_requirements(LOCK)
            actual = normalized_requirements(resolved)
            if expected != actual:
                diff = "\n".join(difflib.unified_diff(
                    expected, actual, fromfile="requirements.lock", tofile="resolved requirements",
                    lineterm="",
                ))
                print(
                    "Python dependency lock is out of sync. Regenerate it with "
                    "`uv pip compile --generate-hashes --python-version 3.12 "
                    "--output-file app/backend/requirements.lock app/backend/requirements.txt`.\n"
                    + diff,
                    file=sys.stderr,
                )
                return 1
    except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"Python dependency lock check failed: {exc}", file=sys.stderr)
        return 1

    print(f"Python dependency lock matches app/backend/requirements.txt ({EXPECTED_UV_VERSION}, Python 3.12).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
