"""Safe local publication for generated evidence artifacts."""
from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path

from services.common.private_files import open_private_directory


def atomic_write_artifact(path: Path, content: bytes, *, mode: int = 0o644) -> None:
    """Atomically replace a regular output through its pinned parent directory."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts or "\x00" in str(path):
        raise ValueError("artifact output path is unsafe")
    parent_fd = open_private_directory(path.parent, create=True)
    temporary_name = f".{path.name}.{uuid.uuid4().hex}.tmp"
    temporary_created = False
    try:
        try:
            existing = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            existing = None
        if existing is not None and not stat.S_ISREG(existing.st_mode):
            raise ValueError("artifact output exists as a symlink or non-regular file")
        descriptor = os.open(
            temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            mode, dir_fd=parent_fd,
        )
        temporary_created = True
        with os.fdopen(descriptor, "wb") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path.name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
        temporary_created = False
        os.fsync(parent_fd)
    finally:
        if temporary_created:
            try:
                os.unlink(temporary_name, dir_fd=parent_fd)
            except FileNotFoundError:
                pass
        os.close(parent_fd)


def atomic_create_artifact(path: Path, content: bytes, *, mode: int = 0o600) -> None:
    """Atomically publish a new file without replacing an existing entry."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts or "\x00" in str(path):
        raise ValueError("artifact output path is unsafe")
    parent_fd = open_private_directory(path.parent, create=True)
    temporary_name = f".{path.name}.{uuid.uuid4().hex}.tmp"
    temporary_created = False
    try:
        descriptor = os.open(
            temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            mode, dir_fd=parent_fd,
        )
        temporary_created = True
        with os.fdopen(descriptor, "wb") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(
            temporary_name, path.name,
            src_dir_fd=parent_fd, dst_dir_fd=parent_fd, follow_symlinks=False,
        )
        os.fsync(parent_fd)
    finally:
        if temporary_created:
            try:
                os.unlink(temporary_name, dir_fd=parent_fd)
            except FileNotFoundError:
                pass
        os.close(parent_fd)
