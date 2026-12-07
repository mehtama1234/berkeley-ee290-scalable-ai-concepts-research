#!/usr/bin/env python3
"""Verify and safely materialize a downloaded tenant evidence bundle."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.private_files import FileTooLargeError, NoFollowFileError, hash_file_no_follow, open_private_directory
from services.common.strict_json import decode_unique_json

MAX_BUNDLE_BYTES = 4 * 1024 * 1024
MAX_ARTIFACTS = 64
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _read_download(path: Path) -> bytes:
    try:
        _, _, raw = hash_file_no_follow(path, max_bytes=MAX_BUNDLE_BYTES, collect_bytes=True)
    except (FileTooLargeError, NoFollowFileError, OSError) as exc:
        raise ValueError("downloaded bundle is oversized, unsafe, or unreadable") from exc
    if raw is None:
        raise ValueError("downloaded bundle is unreadable")
    return raw


def _validated_artifacts(download: dict) -> tuple[str, list[tuple[str, bytes, str]]]:
    required = {"schema", "bundle_sha256", "bundle_reference", "artifacts",
                "evidence_use_authorized", "production_access_granted"}
    if not isinstance(download, dict) or set(download) != required:
        raise ValueError("private evidence bundle download fields are invalid")
    bundle_sha = download["bundle_sha256"]
    if (download["schema"] != "aetherstack.private-evidence-bundle-download/1"
            or not isinstance(bundle_sha, str) or not _DIGEST.fullmatch(bundle_sha)
            or download["bundle_reference"] != f"aetherstack-private-bundle://sha256/{bundle_sha}"
            or download["evidence_use_authorized"] is not False
            or download["production_access_granted"] is not False):
        raise ValueError("private evidence bundle download identity or authorization fields are invalid")
    entries = download["artifacts"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_ARTIFACTS:
        raise ValueError("private evidence bundle artifact count is invalid")
    names = set()
    files = []
    total = 0
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"name", "sha256", "content_base64"}:
            raise ValueError("private evidence bundle artifact fields are invalid")
        name, digest, encoded = entry["name"], entry["sha256"], entry["content_base64"]
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name in names:
            raise ValueError("private evidence bundle artifact name is invalid or duplicated")
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest) or not isinstance(encoded, str):
            raise ValueError("private evidence bundle artifact digest or encoding is invalid")
        try:
            content = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("private evidence bundle artifact encoding is invalid") from None
        if not content or hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("private evidence bundle artifact digest mismatch")
        total += len(content)
        if total > MAX_BUNDLE_BYTES:
            raise ValueError("decoded private evidence bundle exceeds the 4 MiB limit")
        names.add(name)
        files.append((name, content, digest))
    manifest = {"schema": "aetherstack.private-evidence-bundle/1", "artifacts": [
        {"name": name, "sha256": digest, "size_bytes": len(content)}
        for name, content, digest in sorted(files, key=lambda row: row[0])
    ]}
    observed_bundle_sha = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if observed_bundle_sha != bundle_sha:
        raise ValueError("private evidence bundle manifest digest mismatch")
    return bundle_sha, files


def _write_at(directory_fd: int, name: str, content: bytes) -> None:
    descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                         dir_fd=directory_fd)
    try:
        offset = 0
        while offset < len(content):
            written = os.write(descriptor, content[offset:])
            if written <= 0:
                raise OSError("artifact write made no progress")
            offset += written
        os.fsync(descriptor)
    except BaseException:
        try:
            os.unlink(name, dir_fd=directory_fd)
        except OSError:
            pass
        raise
    finally:
        os.close(descriptor)


def restore_bundle(download: dict, output_directory: Path) -> dict:
    """Verify all bytes before writing files into an empty private directory."""
    bundle_sha, files = _validated_artifacts(download)
    output_directory = Path(output_directory)
    try:
        directory_fd = open_private_directory(output_directory, create=True)
    except (OSError, ValueError) as exc:
        raise ValueError("restore destination contains an unsafe directory path") from exc
    created = []
    try:
        os.fchmod(directory_fd, 0o700)
        if os.listdir(directory_fd):
            raise ValueError("restore destination must be empty")
        try:
            for name, content, _ in files:
                _write_at(directory_fd, name, content)
                created.append(name)
            os.fsync(directory_fd)
        except BaseException:
            for name in created:
                try:
                    os.unlink(name, dir_fd=directory_fd)
                except OSError:
                    pass
            raise
    finally:
        os.close(directory_fd)
    return {"status": "bundle_bytes_verified_and_restored", "bundle_sha256": bundle_sha,
            "artifact_count": len(files),
            "artifacts": [{"name": name, "sha256": digest, "size_bytes": len(content)}
                          for name, content, digest in files],
            "evidence_use_authorized": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", type=Path, required=True,
                        help="JSON response saved from GET /private-evidence/bundles/{digest}")
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    try:
        raw = _read_download(args.download)
        download = decode_unique_json(raw.decode("utf-8"))
        print(json.dumps(restore_bundle(download, args.output_directory), sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc),
                          "evidence_use_authorized": False, "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
