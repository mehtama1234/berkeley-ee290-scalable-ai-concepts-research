#!/usr/bin/env python3
"""Check the configured private-evidence root without repairing or retaining state."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.private_files import PRIVATE_DIRECTORY_MODE, PRIVATE_FILE_MODE, open_private_directory


def _unescape_mount_field(value: str) -> str:
    return value.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def _mount_details(path: Path, mountinfo_path: Path) -> dict:
    try:
        lines = mountinfo_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"status": "unavailable", "is_mount_point": None, "read_only": None, "filesystem_type": None}

    matching = []
    for line in lines:
        fields = line.split()
        try:
            separator = fields.index("-")
            mount_path = Path(_unescape_mount_field(fields[4]))
            mount_options = fields[5].split(",")
            super_options = fields[separator + 3].split(",")
            filesystem_type = fields[separator + 1]
        except (IndexError, ValueError):
            continue
        if path == mount_path or mount_path in path.parents:
            matching.append((len(mount_path.parts), mount_path, mount_options, super_options, filesystem_type))
    if not matching:
        return {"status": "unavailable", "is_mount_point": None, "read_only": None, "filesystem_type": None}
    _, mount_path, mount_options, super_options, filesystem_type = max(matching, key=lambda item: item[0])
    return {
        "status": "observed",
        "is_mount_point": path == mount_path,
        "read_only": "ro" in mount_options or "ro" in super_options,
        "filesystem_type": filesystem_type,
    }


def _parent_directory_check(path: Path, process_uid: int) -> dict:
    """Require path parents to be root/service-owned and protected from untrusted writes."""
    if ".." in path.parts:
        return {"status": "blocked", "checked_count": 0, "unsafe_paths": [str(path)]}
    parts = path.parts[1:-1]
    descriptor = os.open(Path(path.anchor), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    current = Path(path.anchor)
    unsafe_paths = []
    try:
        for component in parts:
            current = current / component
            next_descriptor = os.open(
                component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor,
            )
            os.close(descriptor)
            descriptor = next_descriptor
            metadata = os.fstat(descriptor)
            mode = stat.S_IMODE(metadata.st_mode)
            owner_is_trusted = metadata.st_uid in {0, process_uid}
            group_or_other_writable = bool(mode & 0o022)
            sticky_shared_directory = bool(mode & stat.S_ISVTX) and owner_is_trusted
            if not owner_is_trusted or (group_or_other_writable and not sticky_shared_directory):
                unsafe_paths.append(str(current))
    finally:
        os.close(descriptor)
    return {
        "status": "passed" if not unsafe_paths else "blocked",
        "checked_count": len(parts), "unsafe_paths": unsafe_paths,
    }


def inspect_private_evidence_root(path: Path, *, mountinfo_path: Path = Path("/proc/self/mountinfo")) -> dict:
    """Check no-follow traversal, service-user ownership, mode, mount flags, and write/delete."""
    requested_path = Path(path)
    absolute_path = requested_path if requested_path.is_absolute() else Path.cwd() / requested_path
    checks = {
        "no_follow_directory": {"status": "blocked"},
        "parent_directories": {"status": "blocked", "checked_count": 0, "unsafe_paths": []},
        "owner_matches_process": {"status": "blocked", "uid": None},
        "owner_only_permissions": {"status": "blocked", "mode": None, "expected_mode": f"{PRIVATE_DIRECTORY_MODE:04o}"},
        "mount": {"status": "unavailable", "is_mount_point": None, "read_only": None, "filesystem_type": None},
        "write_probe": {"status": "not_run", "cleanup_verified": False},
    }
    directory_fd = None
    try:
        directory_fd = open_private_directory(absolute_path)
        metadata = os.fstat(directory_fd)
    except (OSError, ValueError):
        result = {"schema": "aetherstack.private-evidence-root-preflight/1", "status": "blocked",
                  "root": str(absolute_path), "checks": checks}
        return result

    checks["no_follow_directory"] = {"status": "passed", "is_directory": stat.S_ISDIR(metadata.st_mode)}
    process_uid = os.geteuid()
    checks["parent_directories"] = _parent_directory_check(absolute_path, process_uid)
    owner_ok = metadata.st_uid == process_uid
    checks["owner_matches_process"] = {"status": "passed" if owner_ok else "blocked", "uid": metadata.st_uid}
    mode = stat.S_IMODE(metadata.st_mode)
    mode_ok = mode == PRIVATE_DIRECTORY_MODE
    checks["owner_only_permissions"] = {
        "status": "passed" if mode_ok else "blocked", "mode": f"{mode:04o}",
        "expected_mode": f"{PRIVATE_DIRECTORY_MODE:04o}",
    }
    checks["mount"] = _mount_details(absolute_path, mountinfo_path)
    if checks["mount"].get("read_only") is True:
        checks["write_probe"] = {"status": "blocked_read_only_mount", "cleanup_verified": True}
    elif owner_ok and mode_ok and checks["parent_directories"]["status"] == "passed":
        probe_name = f".aetherstack-private-root-probe-{secrets.token_hex(12)}"
        probe_fd = None
        created = False
        cleanup_verified = False
        try:
            probe_fd = os.open(
                probe_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                PRIVATE_FILE_MODE,
                dir_fd=directory_fd,
            )
            created = True
            os.fchmod(probe_fd, PRIVATE_FILE_MODE)
            remaining = memoryview(b"aetherstack-private-root-preflight\n")
            while remaining:
                written = os.write(probe_fd, remaining)
                if written <= 0:
                    raise OSError("write probe did not make progress")
                remaining = remaining[written:]
            os.fsync(probe_fd)
            probe_metadata = os.fstat(probe_fd)
            if (
                not stat.S_ISREG(probe_metadata.st_mode)
                or probe_metadata.st_uid != process_uid
                or stat.S_IMODE(probe_metadata.st_mode) != PRIVATE_FILE_MODE
            ):
                raise OSError("write probe did not create an owner-only regular file")
        except OSError:
            checks["write_probe"] = {"status": "blocked", "cleanup_verified": False}
        else:
            checks["write_probe"] = {"status": "passed", "cleanup_verified": False}
        finally:
            if probe_fd is not None:
                os.close(probe_fd)
            if created:
                try:
                    os.unlink(probe_name, dir_fd=directory_fd)
                    os.fsync(directory_fd)
                    cleanup_verified = True
                except OSError:
                    cleanup_verified = False
            checks["write_probe"]["cleanup_verified"] = cleanup_verified
            if checks["write_probe"]["status"] == "passed" and not cleanup_verified:
                checks["write_probe"]["status"] = "blocked_cleanup_failed"
    else:
        checks["write_probe"] = {"status": "not_run_permissions_blocked", "cleanup_verified": True}

    os.close(directory_fd)
    directory_fd = None
    passed = all(checks[name]["status"] == "passed" for name in (
        "no_follow_directory", "parent_directories", "owner_matches_process",
        "owner_only_permissions", "write_probe",
    )) and checks["mount"].get("read_only") is not True
    return {
        "schema": "aetherstack.private-evidence-root-preflight/1",
        "status": "ready" if passed else "blocked",
        "root": str(absolute_path),
        "checks": checks,
        "limits": [
            "This is a local path and permission check, not proof of encryption, backup retention, or production recovery.",
            "Mount metadata is observational; it does not establish storage-provider durability or custody.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path,
        default=Path(os.environ.get("AETHERSTACK_PRIVATE_EVIDENCE_ROOT", ROOT / "data/state/private-evidence")),
        help="configured private-evidence root (defaults to AETHERSTACK_PRIVATE_EVIDENCE_ROOT or the repo state path)",
    )
    parser.add_argument(
        "--summary", action="store_true",
        help="print status-only JSON without filesystem paths or ownership identifiers",
    )
    args = parser.parse_args(argv)
    result = inspect_private_evidence_root(args.root)
    if args.summary:
        result = {
            "schema": result["schema"],
            "status": result["status"],
            "checks": {name: check.get("status") for name, check in result["checks"].items()},
        }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "ready" else 2


if __name__ == "__main__":
    raise SystemExit(main())
