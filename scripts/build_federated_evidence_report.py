#!/usr/bin/env python3
"""Validate exported federation records and report source checks/comparability."""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app/backend"))

from federated_report import build_federated_report  # noqa: E402
from services.common.private_files import open_private_directory  # noqa: E402


def _write_report_atomically(output: Path, content: bytes) -> None:
    output = Path(output)
    if not output.name or output.name in {".", ".."} or ".." in output.parts:
        raise ValueError("report output path is unsafe")
    parent_fd = open_private_directory(output.parent, create=True)
    temporary_name = f".{output.name}.{uuid.uuid4().hex}.tmp"
    temporary_created = False
    try:
        try:
            existing = os.stat(output.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            existing = None
        if existing is not None and not stat.S_ISREG(existing.st_mode):
            raise ValueError("report output exists as a symlink or non-regular file")
        descriptor = os.open(
            temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o644, dir_fd=parent_fd,
        )
        temporary_created = True
        with os.fdopen(descriptor, "wb") as handle:
            os.fchmod(handle.fileno(), 0o644)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(
            temporary_name, output.name,
            src_dir_fd=parent_fd, dst_dir_fd=parent_fd,
        )
        temporary_created = False
        os.fsync(parent_fd)
    finally:
        if temporary_created:
            try:
                os.unlink(temporary_name, dir_fd=parent_fd)
            except FileNotFoundError:
                pass
        os.close(parent_fd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data/exports/federated-evidence/validation-report.json")
    args = parser.parse_args()
    report = build_federated_report(
        repository_root=ROOT,
        records_dir=ROOT / "data/exports/federated-evidence",
    )
    try:
        _write_report_atomically(
            args.output,
            (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
    except (OSError, ValueError) as exc:
        print(f"federated report output failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report["summary"], indent=2, sort_keys=True))
    return 0 if report["summary"]["invalid_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
