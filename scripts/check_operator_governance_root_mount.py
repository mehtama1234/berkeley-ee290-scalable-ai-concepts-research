#!/usr/bin/env python3
"""Fail closed unless the operator governance root is a private read-only mount."""
from __future__ import annotations
import argparse
import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.verify_signer_rotation_workbench_mount import _read_only_mount


def inspect_root(root: Path, *, mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=None) -> dict:
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("governance_root_must_be_real_directory")
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise ValueError("governance_root_permissions_too_open")
    if not os.access(root, os.R_OK | os.X_OK):
        raise ValueError("governance_root_not_accessible_to_runtime_user")
    kwargs = {} if statvfs_fn is None else {"statvfs_fn": statvfs_fn}
    mount = _read_only_mount(root, mountinfo_path, **kwargs)
    return {"mount_verified_read_only": True, "root": str(root.resolve()),
            "root_mode": oct(stat.S_IMODE(root.stat().st_mode)), "mount": mount,
            "production_access_granted": False, "production_readiness": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = inspect_root(args.root)
    except Exception as exc:
        print(json.dumps({"mount_verified_read_only": False, "error": str(exc),
                          "production_access_granted": False, "production_readiness": False}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
