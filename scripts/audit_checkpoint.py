#!/usr/bin/env python3
"""Create and verify detached HMAC audit checkpoints for Workbench SQLite state."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import sqlite3
import stat
import sys
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.decision_records import AuditChainIntegrityError, DecisionRecordStore
from services.common.private_files import pinned_private_path

SCHEMA = "aetherstack.audit-checkpoint/1"
MAX_CHECKPOINT_BYTES = 64 * 1024
ZERO_HASH = "0" * 64


class CheckpointError(ValueError):
    """The audit history, key, or detached checkpoint failed validation."""


def _reject_symlink_components(path: Path) -> None:
    for component in (path.absolute(), *path.absolute().parents):
        if component.exists() and component.is_symlink():
            raise CheckpointError("checkpoint paths must not contain symbolic links")


def _reject_repository_path(path: Path) -> None:
    if path.resolve().is_relative_to(ROOT.resolve()):
        raise CheckpointError("HMAC keys and detached checkpoints must be stored outside the repository")


def _open_parent_directory(path: Path) -> tuple[int, str]:
    """Open a path's parent one component at a time without following links."""
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise CheckpointError("platform does not support no-follow checkpoint paths")
    path = Path(path)
    if ".." in path.parts:
        raise CheckpointError("checkpoint paths cannot contain parent-directory traversal")
    absolute = path if path.is_absolute() else Path.cwd() / path
    parts = absolute.parts[1:]
    if not parts:
        raise CheckpointError("checkpoint path must name a file")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory_fd = os.open(os.sep, flags)
    try:
        for component in parts[:-1]:
            next_fd = os.open(component, flags, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        return directory_fd, parts[-1]
    except BaseException:
        os.close(directory_fd)
        raise


def _key_bytes(path: Path) -> bytes:
    _reject_repository_path(path)
    directory_fd = -1
    try:
        directory_fd, name = _open_parent_directory(path)
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise CheckpointError("HMAC key file must be regular and owner-only")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                key = stream.read(1025)
        finally:
            os.close(descriptor)
    except OSError as exc:
        raise CheckpointError("HMAC key file is unavailable") from exc
    finally:
        if directory_fd >= 0:
            os.close(directory_fd)
    if len(key) < 32:
        raise CheckpointError("HMAC key must contain at least 32 bytes")
    if len(key) > 1024:
        raise CheckpointError("HMAC key file exceeds the 1024-byte limit")
    return key


def _canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


@contextmanager
def _read_only_database(database: Path):
    with pinned_private_path(database) as pinned_path:
        connection = sqlite3.connect(pinned_path.as_uri() + "?mode=ro", uri=True)
        try:
            connection.execute("PRAGMA query_only = ON")
            yield connection
        finally:
            connection.close()


def _verified_tail(database: Path, *, checkpoint_count: int | None = None) -> tuple[int, str, str | None]:
    _reject_symlink_components(database)
    if not database.is_file():
        raise CheckpointError("decision database must be a regular, non-symlink file")
    try:
        with _read_only_database(database) as connection:
            verification = DecisionRecordStore(database, ROOT)._verify_audit_db(connection)
            if verification.get("valid") is not True:
                raise CheckpointError(
                    f"decision audit chain is invalid at event {verification.get('invalid_event_id')}"
                )
            row = connection.execute(
                "SELECT audit_id, event_hash FROM decision_record_audit ORDER BY audit_id DESC LIMIT 1"
            ).fetchone()
            checkpoint_row = None
            if checkpoint_count:
                checkpoint_row = connection.execute(
                    "SELECT event_hash FROM decision_record_audit WHERE audit_id = ?", (checkpoint_count,)
                ).fetchone()
    except CheckpointError:
        raise
    except (sqlite3.Error, OSError, ValueError, AuditChainIntegrityError, json.JSONDecodeError) as exc:
        raise CheckpointError("decision audit chain or tail could not be verified read-only") from exc
    if row is None:
        return 0, ZERO_HASH, None
    return int(row[0]), str(row[1]), str(checkpoint_row[0]) if checkpoint_row is not None else None


def create_checkpoint(database: Path, output: Path, key_file: Path) -> dict:
    """Write an owner-only checkpoint without replacing an existing artifact."""
    key = _key_bytes(key_file)
    event_count, tail_hash, _ = _verified_tail(database)
    unsigned = {
        "schema": SCHEMA,
        "checkpointed_at": datetime.now(timezone.utc).isoformat(),
        "audit_event_count": event_count,
        "tail_event_hash": tail_hash,
    }
    payload = {**unsigned, "hmac_sha256": hmac.new(key, _canonical(unsigned), hashlib.sha256).hexdigest()}
    raw = _canonical(payload)
    _reject_repository_path(output)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    directory_fd = -1
    try:
        directory_fd, name = _open_parent_directory(output)
        descriptor = os.open(name, flags, 0o600, dir_fd=directory_fd)
    except FileExistsError as exc:
        if directory_fd >= 0:
            os.close(directory_fd)
        raise CheckpointError("checkpoint output already exists; checkpoints are never overwritten") from exc
    except OSError as exc:
        if directory_fd >= 0:
            os.close(directory_fd)
        raise CheckpointError("checkpoint output could not be created safely") from exc
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(directory_fd)
    except BaseException:
        try:
            os.unlink(name, dir_fd=directory_fd)
        except OSError:
            pass
        raise
    finally:
        os.close(directory_fd)
    return {**unsigned, "checkpoint_sha256": hashlib.sha256(raw).hexdigest(), "output": str(output)}


def _strict_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise CheckpointError("checkpoint JSON contains duplicate keys")
        result[key] = value
    return result


def verify_checkpoint(database: Path, checkpoint: Path, key_file: Path) -> dict:
    key = _key_bytes(key_file)
    _reject_repository_path(checkpoint)
    directory_fd = -1
    try:
        directory_fd, name = _open_parent_directory(checkpoint)
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise CheckpointError("checkpoint must be a bounded regular, non-symlink file")
            if metadata.st_size > MAX_CHECKPOINT_BYTES:
                raise CheckpointError("checkpoint must be a bounded regular, non-symlink file")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                raw = stream.read(MAX_CHECKPOINT_BYTES + 1)
        finally:
            os.close(descriptor)
        if len(raw) > MAX_CHECKPOINT_BYTES:
            raise CheckpointError("checkpoint must be a bounded regular, non-symlink file")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(CheckpointError("checkpoint JSON contains a non-finite number")))
    except OSError as exc:
        raise CheckpointError("checkpoint path cannot be opened without following links") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CheckpointError("checkpoint JSON is invalid") from exc
    finally:
        if directory_fd >= 0:
            os.close(directory_fd)
    required = {"schema", "checkpointed_at", "audit_event_count", "tail_event_hash", "hmac_sha256"}
    if not isinstance(value, dict) or set(value) != required or value.get("schema") != SCHEMA:
        raise CheckpointError("checkpoint schema or fields are unsupported")
    count = value.get("audit_event_count")
    tail = value.get("tail_event_hash")
    signature = value.get("hmac_sha256")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise CheckpointError("checkpoint audit event count is invalid")
    if not isinstance(tail, str) or not re.fullmatch(r"[0-9a-f]{64}", tail):
        raise CheckpointError("checkpoint tail hash is invalid")
    if not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{64}", signature):
        raise CheckpointError("checkpoint HMAC is invalid")
    unsigned = {key: value[key] for key in required - {"hmac_sha256"}}
    expected = hmac.new(key, _canonical(unsigned), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise CheckpointError("checkpoint HMAC verification failed")
    current_count, _, checkpoint_tail = _verified_tail(database, checkpoint_count=count)
    if current_count < count:
        raise CheckpointError("decision database is missing checkpointed audit events")
    if count:
        if checkpoint_tail is None or not hmac.compare_digest(checkpoint_tail, tail):
            raise CheckpointError("decision database does not include the checkpointed audit tail")
    elif tail != ZERO_HASH:
        raise CheckpointError("empty checkpoint must use the zero hash")
    return {
        "valid": True,
        "checkpointed_event_count": count,
        "current_event_count": current_count,
        "checkpointed_tail_hash": tail,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "verify"):
        command = commands.add_parser(name)
        command.add_argument("--database", type=Path, required=True)
        command.add_argument("--checkpoint", type=Path, required=True)
        command.add_argument("--key-file", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = (create_checkpoint(args.database, args.checkpoint, args.key_file)
                  if args.command == "create" else
                  verify_checkpoint(args.database, args.checkpoint, args.key_file))
    except (CheckpointError, OSError, sqlite3.Error) as exc:
        print(f"audit checkpoint failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
