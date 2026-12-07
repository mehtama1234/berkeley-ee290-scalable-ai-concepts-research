"""Owner-only filesystem helpers for private local service state."""
from __future__ import annotations

import os
import hashlib
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import IO


PRIVATE_DIRECTORY_MODE = 0o700
PRIVATE_FILE_MODE = 0o600


class NoFollowFileError(ValueError):
    """A bounded file read failed its regular-file or stability checks."""


class FileTooLargeError(NoFollowFileError):
    """A no-follow file exceeds the caller's byte limit."""


def open_private_directory(path: Path, *, create: bool = False) -> int:
    """Open a directory by traversing each component without following links."""
    path = Path(path)
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise OSError("platform does not support no-follow directory access")
    if ".." in path.parts:
        raise ValueError("directory path cannot contain parent traversal")
    absolute = path if path.is_absolute() else Path.cwd() / path
    if absolute == Path(os.sep):
        raise ValueError("filesystem root cannot be used as private state")
    descriptor = os.open(os.sep, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in absolute.parts[1:]:
            if create:
                try:
                    os.mkdir(component, PRIVATE_DIRECTORY_MODE, dir_fd=descriptor)
                except FileExistsError:
                    pass
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_fd
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def list_directory_no_follow(path: Path, *, max_entries: int) -> list[tuple[str, os.stat_result]]:
    """List and classify direct children through one pinned directory descriptor."""
    if max_entries < 0:
        raise ValueError("directory entry limit must be non-negative")
    descriptor = open_private_directory(path)
    try:
        names = os.listdir(descriptor)
        if len(names) > max_entries:
            raise ValueError(f"directory exceeds the {max_entries}-entry limit")
        return [
            (name, os.stat(name, dir_fd=descriptor, follow_symlinks=False))
            for name in names
        ]
    finally:
        os.close(descriptor)


@contextmanager
def pinned_private_path(path: Path, *, create_parent: bool = False):
    """Yield a path beneath a held directory descriptor (Linux procfs required)."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts:
        raise ValueError("private file path is unsafe")
    if not Path("/proc/self/fd").is_dir():
        raise OSError("pinned private paths require procfs descriptor paths")
    if create_parent:
        prepare_private_directory(path.parent)
    descriptor = open_private_directory(path.parent)
    try:
        yield Path(f"/proc/self/fd/{descriptor}") / path.name
    finally:
        os.close(descriptor)


@contextmanager
def open_private_file_no_follow(path: Path, *, max_bytes: int):
    """Open one bounded regular file beneath pinned no-follow parent descriptors."""
    path = Path(path)
    if max_bytes < 0 or not path.name or path.name in {".", ".."} or ".." in path.parts:
        raise ValueError("private file path or byte limit is invalid")
    directory_fd = open_private_directory(path.parent)
    descriptor = None
    stream = None
    try:
        descriptor = os.open(
            path.name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
            dir_fd=directory_fd,
        )
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise NoFollowFileError("private file is not a regular file")
        if before.st_size > max_bytes:
            raise FileTooLargeError(f"private file exceeds the {max_bytes}-byte limit")
        stream = os.fdopen(descriptor, "rb", closefd=False)
        try:
            yield stream
        except BaseException:
            raise
        else:
            after = os.fstat(descriptor)
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns
            ):
                raise NoFollowFileError("private file changed while it was open")
    finally:
        if stream is not None:
            stream.close()
        if descriptor is not None:
            os.close(descriptor)
        os.close(directory_fd)


def hash_file_no_follow(
    path: Path, *, max_bytes: int, collect_bytes: bool = False, repair_mode: int | None = None,
) -> tuple[str, int, bytes | None]:
    """Hash a bounded regular file without following any path component.

    Directory descriptors pin each parent during traversal. The opened file
    descriptor pins the inode while reading; metadata is checked again to fail
    closed if the file changes during the hash.
    """
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise OSError("platform does not support no-follow file reads")
    path = Path(path)
    if ".." in path.parts:
        raise OSError("file path cannot contain parent-directory traversal")
    absolute = path if path.is_absolute() else Path.cwd() / path
    parts = absolute.parts[1:]
    if not parts:
        raise OSError("file path must name a regular file")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory_fd = os.open(os.sep, directory_flags)
    try:
        for component in parts[:-1]:
            next_fd = os.open(component, directory_flags, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        descriptor = os.open(
            parts[-1], os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
            dir_fd=directory_fd,
        )
        try:
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode):
                raise NoFollowFileError("source is not a regular file")
            if repair_mode is not None:
                os.fchmod(descriptor, repair_mode)
                before = os.fstat(descriptor)
            if before.st_size > max_bytes:
                raise FileTooLargeError(f"source exceeds the {max_bytes}-byte limit")
            digest = hashlib.sha256()
            payload = bytearray() if collect_bytes else None
            total = 0
            with os.fdopen(descriptor, "rb", closefd=False) as source:
                for chunk in iter(lambda: source.read(min(1024 * 1024, max_bytes + 1 - total)), b""):
                    total += len(chunk)
                    if total > max_bytes:
                        raise FileTooLargeError(f"source exceeds the {max_bytes}-byte limit")
                    digest.update(chunk)
                    if payload is not None:
                        payload.extend(chunk)
            after = os.fstat(descriptor)
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns
            ) or total != after.st_size:
                raise NoFollowFileError("source changed while it was being hashed")
            return digest.hexdigest(), total, bytes(payload) if payload is not None else None
        finally:
            os.close(descriptor)
    finally:
        os.close(directory_fd)


def read_private_file_no_follow(path: Path, *, max_bytes: int) -> bytes:
    """Read a bounded private file through the stable no-follow descriptor path."""
    _, _, payload = hash_file_no_follow(
        path, max_bytes=max_bytes, collect_bytes=True, repair_mode=PRIVATE_FILE_MODE,
    )
    if payload is None:
        raise NoFollowFileError("private file could not be read")
    return payload


def prepare_private_directory(path: Path) -> Path:
    """Create or repair a private directory without following path symlinks."""
    path = Path(path)
    absolute = path if path.is_absolute() else Path.cwd() / path
    descriptor = open_private_directory(absolute, create=True)
    try:
        os.fchmod(descriptor, PRIVATE_DIRECTORY_MODE)
    finally:
        os.close(descriptor)
    return absolute


def write_file_once_no_follow(path: Path, raw: bytes, *, mode: int = PRIVATE_FILE_MODE) -> None:
    """Create a file exclusively beneath no-follow directory descriptors."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts:
        raise ValueError("private file path is unsafe")
    parent = prepare_private_directory(path.parent)
    absolute = parent / path.name
    directory_fd = os.open(os.sep, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in absolute.parent.parts[1:]:
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
    except BaseException:
        os.close(directory_fd)
        raise
    descriptor = None
    created = False
    try:
        descriptor = os.open(
            absolute.name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            mode,
            dir_fd=directory_fd,
        )
        created = True
        os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "wb", closefd=True) as stream:
            descriptor = None
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(directory_fd)
    except BaseException:
        if descriptor is not None:
            os.close(descriptor)
        if created:
            try:
                os.unlink(absolute.name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
        raise
    finally:
        os.close(directory_fd)


def unlink_private_file(path: Path, *, missing_ok: bool = True) -> bool:
    """Unlink one regular file without following parent or final symlinks."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts:
        raise ValueError("private file path is unsafe")
    absolute = path if path.is_absolute() else Path.cwd() / path
    directory_fd = os.open(os.sep, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in absolute.parent.parts[1:]:
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        try:
            entry = os.stat(absolute.name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            if missing_ok:
                return False
            raise
        if not stat.S_ISREG(entry.st_mode):
            raise OSError("private file is not a regular file")
        os.unlink(absolute.name, dir_fd=directory_fd)
        os.fsync(directory_fd)
        return True
    finally:
        os.close(directory_fd)


def private_file_exists_no_follow(path: Path) -> bool:
    """Check for a regular file using no-follow parent traversal."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts:
        raise ValueError("private file path is unsafe")
    absolute = path if path.is_absolute() else Path.cwd() / path
    directory_fd = os.open(os.sep, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in absolute.parent.parts[1:]:
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        try:
            entry = os.stat(absolute.name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(entry.st_mode):
            raise OSError("private file is not a regular file")
        return True
    finally:
        os.close(directory_fd)


def prepare_private_file(path: Path, *, create: bool) -> bool:
    """Secure the parent and file modes; optionally create an empty file."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts:
        raise ValueError("private file path is unsafe")
    prepare_private_directory(path.parent)
    directory_fd = open_private_directory(path.parent)
    flags = os.O_RDWR | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    if create:
        flags |= os.O_CREAT
    try:
        try:
            descriptor = os.open(path.name, flags, PRIVATE_FILE_MODE, dir_fd=directory_fd)
        except FileNotFoundError:
            if create:
                raise
            return False
    finally:
        os.close(directory_fd)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise NoFollowFileError("private file is not a regular file")
        os.fchmod(descriptor, PRIVATE_FILE_MODE)
    finally:
        os.close(descriptor)
    return True


def open_private_append(path: Path) -> IO[str]:
    """Open an owner-only append handle, repairing permissive existing modes."""
    path = Path(path)
    if not path.name or path.name in {".", ".."} or ".." in path.parts:
        raise ValueError("private file path is unsafe")
    prepare_private_directory(path.parent)
    directory_fd = open_private_directory(path.parent)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(path.name, flags, PRIVATE_FILE_MODE, dir_fd=directory_fd)
    finally:
        os.close(directory_fd)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise NoFollowFileError("private file is not a regular file")
        os.fchmod(descriptor, PRIVATE_FILE_MODE)
        return os.fdopen(descriptor, "a", encoding="utf-8")
    except BaseException:
        os.close(descriptor)
        raise
