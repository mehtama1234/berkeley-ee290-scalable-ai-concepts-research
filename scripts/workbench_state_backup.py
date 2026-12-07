#!/usr/bin/env python3
"""Create and restore integrity-checked local Workbench state bundles.

Bundles contain tenant decision records/audit history, tenant-private evidence,
and optionally the configured orchestrator queue and failure traces.
They are not encrypted and must be stored on approved encrypted storage.
"""
from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
import re
import stat
import sqlite3
import shutil
import sys
import tarfile
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.trial_registration import verify_frozen_trial_registration
from app.backend.evidence_record_store import EvidenceRecordError, validate_evidence_record
from scripts.audit_checkpoint import CheckpointError, verify_checkpoint
from services.common.private_files import (
    FileTooLargeError, NoFollowFileError, hash_file_no_follow,
    list_directory_no_follow, open_private_file_no_follow, pinned_private_path,
)
from services.common.strict_json import decode_unique_json

SCHEMA = "aetherstack.workbench-state-backup/3"
LEGACY_SCHEMAS = {"aetherstack.workbench-state-backup/2"}
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_BACKUP_FILES = 100_000
MAX_PRIVATE_TREE_DEPTH = 64


class BackupError(ValueError):
    """The requested state snapshot is incomplete or unsafe."""


def _ensure_no_symlink_components(path: Path) -> None:
    absolute = path.absolute()
    for component in (absolute, *absolute.parents):
        if component.exists() and component.is_symlink():
            raise BackupError(f"path contains a symlink: {component}")


def _reject_repository_destination(path: Path) -> None:
    if path.absolute().is_relative_to(ROOT.resolve()):
        raise BackupError("backup archives and restore destinations must be outside the repository")


def _rename_directory_noreplace(source: Path, destination: Path) -> None:
    """Atomically publish the verified restore tree without replacing a path."""
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise BackupError("atomic no-overwrite restore requires Linux renameat2 support")
    renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    renameat2.restype = ctypes.c_int
    result = renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    if result != 0:
        error = ctypes.get_errno()
        if error == errno.EEXIST:
            raise BackupError("restore destination appeared during restore; no files were replaced")
        raise OSError(error, os.strerror(error), str(destination))


def _sha256_file(path: Path) -> tuple[str, int]:
    try:
        digest, size, _ = hash_file_no_follow(path, max_bytes=MAX_ARCHIVE_BYTES)
        return digest, size
    except FileTooLargeError as exc:
        raise BackupError("backup component exceeds the 2 GiB byte limit") from exc
    except (NoFollowFileError, OSError, ValueError) as exc:
        raise BackupError("backup component cannot be read as a stable regular file") from exc


class _DigestingReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()
        self.size = 0

    def read(self, size: int = -1) -> bytes:
        chunk = self.stream.read(size)
        self.digest.update(chunk)
        self.size += len(chunk)
        return chunk


def _add_verified_file(archive: tarfile.TarFile, path: Path, archive_name: str,
                       expected_sha256: str) -> None:
    try:
        with open_private_file_no_follow(path, max_bytes=MAX_ARCHIVE_BYTES) as source:
            size = os.fstat(source.fileno()).st_size
            info = tarfile.TarInfo(archive_name)
            info.size = size
            info.mode = 0o600
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = 0
            reader = _DigestingReader(source)
            archive.addfile(info, reader)
            if reader.size != size or reader.digest.hexdigest() != expected_sha256:
                raise BackupError(f"backup component changed after inventory hashing: {archive_name}")
    except BackupError:
        raise
    except (NoFollowFileError, OSError, ValueError) as exc:
        raise BackupError(f"backup component cannot be archived safely: {archive_name}") from exc


@contextmanager
def _stage_archive(archive_path: Path):
    """Copy one bounded archive from a stable no-follow descriptor into private scratch."""
    with tempfile.TemporaryDirectory(prefix="aetherstack-archive-input-") as temp_name:
        staged = Path(temp_name) / "input.tar"
        try:
            with open_private_file_no_follow(archive_path, max_bytes=MAX_ARCHIVE_BYTES) as source:
                with staged.open("xb") as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
                    target.flush()
                    os.fsync(target.fileno())
            os.chmod(staged, 0o600)
            yield staged
        except BackupError:
            raise
        except (NoFollowFileError, OSError, ValueError) as exc:
            raise BackupError("backup archive cannot be staged from a stable regular file") from exc


def _verify_private_tree(root: Path) -> list[Path]:
    root = Path(root)
    try:
        root_entries = list_directory_no_follow(root, max_entries=MAX_BACKUP_FILES)
    except FileNotFoundError as exc:
        raise BackupError("private evidence root does not exist") from exc
    except (OSError, ValueError) as exc:
        raise BackupError("private evidence root cannot be listed safely") from exc

    files: list[Path] = []
    entry_count = len(root_entries)
    for namespace, namespace_info in root_entries:
        namespace_path = root / namespace
        if not stat.S_ISDIR(namespace_info.st_mode):
            raise BackupError("private evidence root contains an unsafe entry")
        if not re.fullmatch(r"[0-9a-f]{64}", namespace):
            raise BackupError("private evidence root contains an invalid tenant namespace")
        try:
            entries = list_directory_no_follow(namespace_path, max_entries=10_001)
        except (OSError, ValueError) as exc:
            raise BackupError("private evidence tenant namespace cannot be traversed safely") from exc
        entry_count += len(entries)
        if entry_count > MAX_BACKUP_FILES:
            raise BackupError("private evidence tree exceeds the 100,000-entry backup limit")

        objects: dict[str, Path] = {}
        receipts: dict[str, Path] = {}
        tombstones: dict[str, Path] = {}
        for name, entry in entries:
            path = namespace_path / name
            if not stat.S_ISREG(entry.st_mode):
                raise BackupError("private evidence tenant namespace contains an unsafe entry")
            object_match = re.fullmatch(r"sha256-([0-9a-f]{64})\.json", name)
            receipt_match = re.fullmatch(r"sha256-([0-9a-f]{64})\.receipt\.json", name)
            tombstone_match = re.fullmatch(r"sha256-([0-9a-f]{64})\.deleted\.json", name)
            match = object_match or receipt_match or tombstone_match
            if match is None:
                raise BackupError("private evidence tenant namespace contains an unknown file")
            digest = match.group(1)
            target = objects if object_match else receipts if receipt_match else tombstones
            target[digest] = path
            files.append(path)

        if set(objects) & set(tombstones) or set(receipts) & set(tombstones):
            raise BackupError("deleted private evidence still has a live object or receipt")
        if set(objects) != set(receipts):
            raise BackupError("private evidence objects and receipts do not match")

        for digest, path in objects.items():
            actual, _ = _sha256_file(path)
            if actual != digest:
                raise BackupError("private evidence bytes do not match their content address")
            try:
                with open_private_file_no_follow(path, max_bytes=4 * 1024 * 1024) as stream:
                    raw = stream.read(4 * 1024 * 1024 + 1)
                record = validate_evidence_record(
                    raw, schema_path=ROOT / "vision/schemas/evidence-record-v1.schema.json",
                )
            except (NoFollowFileError, OSError, ValueError, EvidenceRecordError) as exc:
                raise BackupError("private evidence object does not pass its pinned record schema") from exc
            receipt_path = receipts[digest]
            try:
                with open_private_file_no_follow(receipt_path, max_bytes=1024 * 1024) as stream:
                    receipt_bytes = stream.read(1024 * 1024 + 1)
                receipt = decode_unique_json(receipt_bytes.decode("utf-8"))
            except (NoFollowFileError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                raise BackupError("private evidence receipt is unreadable or ambiguous") from exc
            if not isinstance(receipt, dict) or (
                receipt.get("schema") != "aetherstack.private-evidence-receipt/1"
                or receipt.get("status") != "validated"
                or receipt.get("record_sha256") != digest
                or receipt.get("record_id") != record.get("record_id")
                or receipt.get("evidence_class") != record.get("classification", {}).get("evidence_class")
                or receipt.get("review") != record.get("review")
                or not isinstance(receipt.get("source_check"), dict)
            ):
                raise BackupError("private evidence receipt does not match its object")

        for digest, path in tombstones.items():
            try:
                with open_private_file_no_follow(path, max_bytes=64 * 1024) as stream:
                    tombstone = decode_unique_json(stream.read(64 * 1024 + 1).decode("utf-8"))
            except (NoFollowFileError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                raise BackupError("private evidence deletion tombstone is unreadable") from exc
            if not isinstance(tombstone, dict) or (
                tombstone.get("schema") != "aetherstack.private-evidence-tombstone/1"
                or tombstone.get("record_sha256") != digest
            ):
                raise BackupError("private evidence deletion tombstone does not match its object hash")
    if len(files) > MAX_BACKUP_FILES:
        raise BackupError("private evidence tree exceeds the 100,000-entry backup limit")
    return sorted(files)


def _verify_private_archive_tree(archive_path: Path) -> None:
    """Validate private evidence semantics from the exact bytes packaged in a checked tar."""
    with tempfile.TemporaryDirectory(prefix="aetherstack-private-archive-check-") as temp_name:
        root = Path(temp_name) / "private-evidence"
        root.mkdir(mode=0o700)
        with tarfile.open(archive_path, "r:") as archive:
            for member in archive.getmembers():
                if not member.name.startswith("private-evidence/"):
                    continue
                relative = PurePosixPath(member.name).relative_to("private-evidence")
                target = root.joinpath(*relative.parts)
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with archive.extractfile(member) as source, target.open("xb") as sink:
                    shutil.copyfileobj(source, sink, length=1024 * 1024)
                os.chmod(target, 0o600)
        _verify_private_tree(root)


def _list_regular_tree(root: Path, *, label: str) -> list[Path]:
    """Discover a restored directory tree without following child symlinks."""
    root = Path(root)
    try:
        first_entries = list_directory_no_follow(root, max_entries=MAX_BACKUP_FILES)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise BackupError(f"{label} root cannot be listed safely") from exc
    files: list[Path] = []
    directories_seen = 1
    pending = [(root, 0, first_entries)]
    while pending:
        directory, depth, entries = pending.pop()
        for name, entry in entries:
            path = directory / name
            if stat.S_ISDIR(entry.st_mode):
                if depth >= MAX_PRIVATE_TREE_DEPTH:
                    raise BackupError(f"{label} tree exceeds the 64-directory-depth limit")
                directories_seen += 1
                if directories_seen + len(files) > MAX_BACKUP_FILES:
                    raise BackupError(f"{label} tree exceeds the 100,000-entry limit")
                try:
                    children = list_directory_no_follow(path, max_entries=MAX_BACKUP_FILES)
                except (OSError, ValueError) as exc:
                    raise BackupError(f"{label} directory cannot be traversed safely: {path}") from exc
                pending.append((path, depth + 1, children))
            elif stat.S_ISREG(entry.st_mode):
                if directories_seen + len(files) >= MAX_BACKUP_FILES:
                    raise BackupError(f"{label} tree exceeds the 100,000-entry limit")
                files.append(path)
            else:
                raise BackupError(f"{label} tree contains an unsafe entry: {path}")
    return sorted(files)


def _verify_trial_registrations(root: Path, *, allow_missing: bool = False) -> list[Path]:
    """Validate content-addressed frozen trial protocol bundles before backup or restore."""
    root = Path(root)
    try:
        roots = list_directory_no_follow(root, max_entries=10_000)
    except FileNotFoundError:
        if allow_missing:
            return []
        raise BackupError(f"trial registration root does not exist: {root}") from None
    except (OSError, ValueError) as exc:
        raise BackupError("trial registration root must be a safe regular directory") from exc
    files: list[Path] = []
    bundle_count = 0
    for tenant_name, tenant_info in roots:
        tenant_root = root / tenant_name
        if (not stat.S_ISDIR(tenant_info.st_mode)
                or not re.fullmatch(r"tenant-[0-9a-f]{64}", tenant_name)):
            raise BackupError(f"trial registration tenant namespace is unsafe: {tenant_root}")
        try:
            bundles = list_directory_no_follow(tenant_root, max_entries=10_000)
        except (OSError, ValueError) as exc:
            raise BackupError(f"trial registration tenant cannot be listed safely: {tenant_root}") from exc
        for bundle_name, bundle_info in bundles:
            bundle = tenant_root / bundle_name
            if not stat.S_ISDIR(bundle_info.st_mode) or not re.fullmatch(r"[0-9a-f]{64}", bundle_name):
                raise BackupError(f"trial registration directory is unsafe or not content addressed: {bundle}")
            try:
                verify_frozen_trial_registration(root, bundle_name, tenant_name)
            except (OSError, ValueError) as exc:
                raise BackupError(f"trial registration does not verify: {bundle}: {exc}") from None
            files.extend(bundle / name for name in (
                "protocol.md", "workbench-preregistration.json", "manifest.json"
            ))
            bundle_count += 1
            if bundle_count > 10_000:
                raise BackupError("trial registration root exceeds the 10,000-bundle limit")
    return sorted(files)


def _orchestrator_state(queue_path: Path | None) -> tuple[Path | None, list[Path]]:
    if queue_path is None:
        return None, []
    queue_path = Path(queue_path)
    root = queue_path.parent
    names = {queue_path.name, "flywheel_failure_traces.jsonl"}
    files: set[Path] = set()
    try:
        root_entries = dict(list_directory_no_follow(root, max_entries=10_001))
    except FileNotFoundError:
        return root, []
    except (OSError, ValueError) as exc:
        raise BackupError("orchestrator state root cannot be listed safely") from exc
    for name in names:
        entry = root_entries.get(name)
        if entry is not None:
            if not stat.S_ISREG(entry.st_mode):
                raise BackupError(f"orchestrator state contains an unsafe file: {root / name}")
            files.add(root / name)
    tenants = root / "tenants"
    tenant_entry = root_entries.get("tenants")
    if tenant_entry is not None:
        if not stat.S_ISDIR(tenant_entry.st_mode):
            raise BackupError("orchestrator tenant state root must be a regular directory")
        try:
            namespaces = list_directory_no_follow(tenants, max_entries=10_000)
        except (OSError, ValueError) as exc:
            raise BackupError("orchestrator tenant state cannot be listed safely") from exc
        for namespace_name, namespace_info in namespaces:
            namespace = tenants / namespace_name
            if not stat.S_ISDIR(namespace_info.st_mode):
                raise BackupError(f"orchestrator tenant state contains an unsafe directory: {namespace}")
            try:
                state_entries = dict(list_directory_no_follow(namespace, max_entries=10_000))
            except (OSError, ValueError) as exc:
                raise BackupError(f"orchestrator tenant state cannot be listed safely: {namespace}") from exc
            for name in names:
                entry = state_entries.get(name)
                if entry is not None:
                    if not stat.S_ISREG(entry.st_mode):
                        raise BackupError(f"orchestrator state contains an unsafe file: {namespace / name}")
                    files.add(namespace / name)
            if len(files) > MAX_BACKUP_FILES:
                raise BackupError("orchestrator state exceeds the 100,000-file backup limit")
    return root, sorted(files)


def _verify_database(path: Path) -> dict:
    if not path.is_file() or path.is_symlink():
        raise BackupError("decision database must be a regular file")
    try:
        with pinned_private_path(path) as pinned_path:
            uri = pinned_path.as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
                db.execute("PRAGMA query_only = ON")
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "decision_record_audit" not in tables:
                    raise BackupError("decision database has no audit table")
                from app.backend.decision_records import DecisionRecordStore

                result = DecisionRecordStore._verify_audit_db(db)
    except BackupError:
        raise
    except (sqlite3.Error, OSError, ValueError, json.JSONDecodeError) as exc:
        raise BackupError(f"decision database cannot be read or verified: {exc}") from None
    if not result["valid"]:
        raise BackupError(f"decision audit chain is invalid at event {result['invalid_event_id']}")
    return result


def _manifest_entries(database_snapshot: Path, private_files: list[Path], private_root: Path,
                      orchestrator_root: Path | None = None,
                      orchestrator_files: list[Path] | None = None,
                      registrations_root: Path | None = None,
                      registration_files: list[Path] | None = None,
                      audit_checkpoint: Path | None = None) -> list[dict]:
    paths = [("decision.sqlite3", database_snapshot)]
    paths.extend(
        (PurePosixPath("private-evidence", path.relative_to(private_root).as_posix()).as_posix(), path)
        for path in private_files
    )
    if orchestrator_root is not None:
        paths.extend(
            (PurePosixPath("orchestrator-state", path.relative_to(orchestrator_root).as_posix()).as_posix(), path)
            for path in sorted(orchestrator_files or [])
        )
    if registrations_root is not None:
        paths.extend(
            (PurePosixPath("trial-registrations", path.relative_to(registrations_root).as_posix()).as_posix(), path)
            for path in sorted(registration_files or [])
        )
    if audit_checkpoint is not None:
        paths.append(("audit-checkpoint.json", audit_checkpoint))
    entries = []
    total_size = 0
    for archive_name, path in paths:
        digest, size = _sha256_file(path)
        total_size += size
        if total_size > MAX_ARCHIVE_BYTES:
            raise BackupError("backup components exceed the 2 GiB aggregate byte limit")
        entries.append({"path": archive_name, "sha256": digest, "size_bytes": size})
        if len(entries) > MAX_BACKUP_FILES:
            raise BackupError("backup contains more than 100,000 files")
    return entries


def create_backup(database: Path, private_root: Path, output: Path,
                  curriculum_queue: Path | None = None,
                  trial_registrations_root: Path | None = None,
                  audit_checkpoint: Path | None = None,
                  audit_key_file: Path | None = None) -> dict:
    """Write an atomic, mode-0600 tar bundle; refuse overwrite and unsafe paths."""
    database, private_root, output = Path(database), Path(private_root), Path(output)
    _ensure_no_symlink_components(database)
    _ensure_no_symlink_components(private_root)
    _ensure_no_symlink_components(output.parent)
    _reject_repository_destination(output)
    if output.exists() or output.is_symlink():
        raise BackupError("backup output already exists; choose a new path")
    if not database.is_file():
        raise BackupError("decision database does not exist")
    if (audit_checkpoint is None) != (audit_key_file is None):
        raise BackupError("--audit-checkpoint and --audit-key-file must be supplied together")
    if audit_checkpoint is not None:
        _ensure_no_symlink_components(audit_checkpoint)
    _verify_database(database)
    private_files = _verify_private_tree(private_root)
    orchestrator_root, orchestrator_files = _orchestrator_state(curriculum_queue)
    registrations_root = Path(trial_registrations_root) if trial_registrations_root is not None else None
    if registrations_root is not None:
        _ensure_no_symlink_components(registrations_root)
    registration_files = _verify_trial_registrations(registrations_root) if registrations_root is not None else []
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    with tempfile.TemporaryDirectory(prefix="aetherstack-backup-", dir=output.parent) as temp_name:
        stage = Path(temp_name)
        snapshot = stage / "decision.sqlite3"
        try:
            with pinned_private_path(database) as pinned_database:
                with closing(sqlite3.connect(pinned_database, timeout=10)) as source, closing(
                    sqlite3.connect(snapshot)
                ) as target:
                    source.backup(target)
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise BackupError(f"unable to take a consistent SQLite snapshot: {exc}") from None
        os.chmod(snapshot, 0o600)
        audit = _verify_database(snapshot)
        checkpoint_copy = None
        if audit_checkpoint is not None:
            checkpoint_copy = stage / "audit-checkpoint.json"
            try:
                with Path(audit_checkpoint).open("rb") as source, checkpoint_copy.open("xb") as target:
                    target.write(source.read(64 * 1024 + 1))
                if checkpoint_copy.stat().st_size > 64 * 1024:
                    raise BackupError("audit checkpoint exceeds the 64 KiB limit")
                os.chmod(checkpoint_copy, 0o600)
                verify_checkpoint(snapshot, checkpoint_copy, Path(audit_key_file))
            except CheckpointError as exc:
                raise BackupError(f"audit checkpoint verification failed: {exc}") from None
        entries = _manifest_entries(
            snapshot, private_files, private_root, orchestrator_root, orchestrator_files,
            registrations_root, registration_files, checkpoint_copy,
        )
        components = ["decision_records_and_audit", "tenant_private_evidence"]
        if curriculum_queue is not None:
            components.append("orchestrator_curriculum_and_failure_traces")
        if registrations_root is not None:
            components.append("frozen_trial_registrations")
        if checkpoint_copy is not None:
            components.append("detached_audit_checkpoint")
        manifest = {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "components": components,
            "audit_chain": audit,
            "files": entries,
            "limitations": [
                "manifest hashes detect accidental damage but are not a signature or external trust anchor",
                "bundle is not encrypted and contains tenant-private data",
                "quiesce Workbench and orchestrator writers for a cross-component point-in-time snapshot",
            ],
        }
        manifest_path = stage / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.chmod(manifest_path, 0o600)
        fd, temp_archive_name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent)
        os.close(fd)
        temp_archive = Path(temp_archive_name)
        try:
            os.chmod(temp_archive, 0o600)
            expected_digests = {entry["path"]: entry["sha256"] for entry in entries}
            with tarfile.open(temp_archive, "w", format=tarfile.PAX_FORMAT) as archive:
                archive.add(manifest_path, arcname="manifest.json", recursive=False)
                _add_verified_file(archive, snapshot, "decision.sqlite3", expected_digests["decision.sqlite3"])
                for path in private_files:
                    name = PurePosixPath("private-evidence", path.relative_to(private_root).as_posix()).as_posix()
                    _add_verified_file(archive, path, name, expected_digests[name])
                if orchestrator_root is not None:
                    for path in orchestrator_files:
                        name = PurePosixPath("orchestrator-state", path.relative_to(orchestrator_root).as_posix()).as_posix()
                        _add_verified_file(archive, path, name, expected_digests[name])
                if registrations_root is not None:
                    for path in registration_files:
                        name = PurePosixPath("trial-registrations", path.relative_to(registrations_root).as_posix()).as_posix()
                        _add_verified_file(archive, path, name, expected_digests[name])
                if checkpoint_copy is not None:
                    _add_verified_file(
                        archive, checkpoint_copy, "audit-checkpoint.json", expected_digests["audit-checkpoint.json"]
                    )
            if temp_archive.stat().st_size > MAX_ARCHIVE_BYTES:
                raise BackupError("backup exceeds the 2 GiB bundle limit")
            _read_archive(temp_archive)
            _verify_private_archive_tree(temp_archive)
            os.link(temp_archive, output)
            temp_archive.unlink()
            os.chmod(output, 0o600)
        finally:
            temp_archive.unlink(missing_ok=True)
    digest, size = _sha256_file(output)
    return {
        "path": str(output), "sha256": digest, "size_bytes": size, "audit_chain": audit,
        "private_evidence_file_count": len(private_files),
        "orchestrator_state_file_count": len(orchestrator_files),
        "trial_registration_file_count": len(registration_files),
        "audit_checkpoint_included": checkpoint_copy is not None,
    }


def _read_archive(archive_path: Path) -> tuple[dict, list[tuple[tarfile.TarInfo, str]]]:
    archive_path = Path(archive_path)
    _ensure_no_symlink_components(archive_path)
    if not archive_path.is_file() or archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise BackupError("backup must be a regular archive no larger than 2 GiB")
    try:
        archive = tarfile.open(archive_path, "r:")
    except (tarfile.TarError, OSError) as exc:
        raise BackupError(f"backup archive cannot be opened: {exc}") from None
    with archive:
        members = archive.getmembers()
        if len(members) > 100_000:
            raise BackupError("backup contains too many files")
        by_name: dict[str, tarfile.TarInfo] = {}
        declared_bytes = 0
        for member in members:
            name = PurePosixPath(member.name)
            if (name.is_absolute() or name.as_posix() != member.name
                    or any(part in {"", ".", ".."} for part in name.parts)):
                raise BackupError(f"unsafe archive path: {member.name}")
            if member.name in by_name or not member.isfile():
                raise BackupError(f"duplicate or non-regular archive entry: {member.name}")
            if getattr(member, "sparse", None):
                raise BackupError(f"sparse archive entries are not supported: {member.name}")
            if (member.name != "manifest.json" and member.name != "decision.sqlite3"
                    and not member.name.startswith("private-evidence/")
                    and not member.name.startswith("orchestrator-state/")
                    and not member.name.startswith("trial-registrations/")
                    and member.name != "audit-checkpoint.json"):
                raise BackupError(f"unexpected archive entry: {member.name}")
            if member.size < 0 or member.size > MAX_ARCHIVE_BYTES:
                raise BackupError(f"invalid file size in archive: {member.name}")
            declared_bytes += member.size
            if declared_bytes > MAX_ARCHIVE_BYTES or (member.name == "manifest.json" and member.size > MAX_MANIFEST_BYTES):
                raise BackupError("archive contents exceed their size limit")
            by_name[member.name] = member
        if "manifest.json" not in by_name or "decision.sqlite3" not in by_name:
            raise BackupError("backup is missing its manifest or decision database")
        stream = archive.extractfile(by_name["manifest.json"])
        try:
            manifest = decode_unique_json(stream.read().decode("utf-8"))
        except (AttributeError, TypeError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
            raise BackupError("backup manifest is invalid JSON") from None
        if not isinstance(manifest, dict) or manifest.get("schema") not in {SCHEMA, *LEGACY_SCHEMAS}:
            raise BackupError("unsupported backup manifest schema")
        files = manifest.get("files")
        if not isinstance(files, list):
            raise BackupError("backup manifest has no file inventory")
        inventory: dict[str, dict] = {}
        for entry in files:
            if (not isinstance(entry, dict) or not isinstance(entry.get("path"), str)
                    or not isinstance(entry.get("sha256"), str) or len(entry["sha256"]) != 64
                    or not isinstance(entry.get("size_bytes"), int) or entry["size_bytes"] < 0):
                raise BackupError("backup manifest contains an invalid file entry")
            name = PurePosixPath(entry["path"])
            if name.is_absolute() or any(part in {"", ".", ".."} for part in name.parts):
                raise BackupError("backup manifest contains an unsafe file path")
            if entry["path"] in inventory or entry["path"] not in by_name:
                raise BackupError("backup manifest contains a duplicate or missing file")
            if entry["path"].startswith("private-evidence/"):
                private_parts = PurePosixPath(entry["path"]).parts
                if len(private_parts) != 3 or not re.fullmatch(r"[0-9a-f]{64}", private_parts[1]):
                    raise BackupError("private evidence archive contains an invalid tenant namespace")
                if not re.fullmatch(
                    r"sha256-[0-9a-f]{64}(?:\.receipt|\.deleted)?\.json", private_parts[2],
                ):
                    raise BackupError("private evidence archive contains an invalid file name")
            inventory[entry["path"]] = entry
        archive_files = set(by_name) - {"manifest.json"}
        if set(inventory) != archive_files:
            raise BackupError("archive entries do not match the manifest inventory")
        components = manifest.get("components", [])
        checkpoint_present = "audit-checkpoint.json" in inventory
        if not isinstance(components, list) or (
            ("detached_audit_checkpoint" in components) != checkpoint_present
        ):
            raise BackupError("backup checkpoint component does not match its file inventory")
        if manifest.get("schema") in LEGACY_SCHEMAS and any(
            name.startswith("trial-registrations/") for name in inventory
        ):
            raise BackupError("legacy backup schema cannot contain frozen trial registrations")
        for name, entry in inventory.items():
            member = by_name[name]
            if member.size != entry["size_bytes"]:
                raise BackupError(f"backup size does not match manifest: {name}")
            hasher = hashlib.sha256()
            stream = archive.extractfile(member)
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(chunk)
            if hasher.hexdigest() != entry["sha256"]:
                raise BackupError(f"backup hash does not match manifest: {name}")
        return manifest, [(member, member.name) for member in members if member.name != "manifest.json"]


def verify_backup(archive_path: Path, expected_sha256: str | None = None,
                  audit_key_file: Path | None = None) -> dict:
    """Verify archive inventory and SQLite audit chain without restoring state."""
    original_archive_path = Path(archive_path)
    with _stage_archive(original_archive_path) as staged_archive:
        return _verify_staged_backup(
            staged_archive, expected_sha256, audit_key_file, original_archive_path,
        )


def _verify_staged_backup(archive_path: Path, expected_sha256: str | None,
                          audit_key_file: Path | None, original_archive_path: Path) -> dict:
    manifest, _ = _read_archive(Path(archive_path))
    with tempfile.TemporaryDirectory(prefix="aetherstack-backup-verify-") as temp_name:
        _verify_private_archive_tree(archive_path)

        database = Path(temp_name) / "decision.sqlite3"
        with tarfile.open(archive_path, "r:") as archive:
            member = archive.getmember("decision.sqlite3")
            source = archive.extractfile(member)
            with database.open("xb") as sink:
                while chunk := source.read(1024 * 1024):
                    sink.write(chunk)
        os.chmod(database, 0o600)
        audit = _verify_database(database)
        checkpoint_included = False
        with tarfile.open(archive_path, "r:") as archive:
            try:
                member = archive.getmember("audit-checkpoint.json")
            except KeyError:
                member = None
            if member is not None:
                checkpoint_included = True
                if audit_key_file is None:
                    raise BackupError("backup contains a detached audit checkpoint; --audit-key-file is required")
                checkpoint = Path(temp_name) / "audit-checkpoint.json"
                with archive.extractfile(member) as source, checkpoint.open("xb") as sink:
                    while chunk := source.read(4096):
                        sink.write(chunk)
                os.chmod(checkpoint, 0o600)
                try:
                    verify_checkpoint(database, checkpoint, audit_key_file)
                except CheckpointError as exc:
                    raise BackupError(f"backup audit checkpoint verification failed: {exc}") from None
        if audit_key_file is not None and not checkpoint_included:
            raise BackupError("--audit-key-file was supplied but backup has no detached audit checkpoint")
    if manifest.get("audit_chain") != audit:
        raise BackupError("verified audit result does not match the manifest")
    archive_hash, archive_size = _sha256_file(Path(archive_path))
    if expected_sha256 is not None:
        if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
            raise BackupError("expected SHA-256 must be 64 hexadecimal characters")
        if archive_hash != expected_sha256.lower():
            raise BackupError("archive SHA-256 does not match the separately recorded digest")
    files = manifest["files"]
    return {
        "path": str(original_archive_path),
        "sha256": archive_hash,
        "size_bytes": archive_size,
        "schema": manifest["schema"],
        "audit_chain": audit,
        "private_evidence_file_count": sum(entry["path"].startswith("private-evidence/") for entry in files),
        "orchestrator_state_file_count": sum(entry["path"].startswith("orchestrator-state/") for entry in files),
        "trial_registration_file_count": sum(entry["path"].startswith("trial-registrations/") for entry in files),
        "audit_checkpoint_included": checkpoint_included,
    }


def restore_backup(archive_path: Path, destination: Path, audit_key_file: Path | None = None) -> dict:
    """Verify a bundle and restore it into a new directory without overwriting."""
    original_archive_path = Path(archive_path)
    destination = Path(destination)
    _ensure_no_symlink_components(destination.parent)
    _reject_repository_destination(destination)
    if destination.exists() or destination.is_symlink():
        raise BackupError("restore destination already exists; choose a new empty path")
    with _stage_archive(original_archive_path) as staged_archive:
        return _restore_staged_backup(staged_archive, destination, audit_key_file)


def _restore_staged_backup(archive_path: Path, destination: Path,
                           audit_key_file: Path | None = None) -> dict:
    manifest, _ = _read_archive(Path(archive_path))
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    stage = Path(tempfile.mkdtemp(prefix=f".{destination.name}.restore-", dir=destination.parent))
    os.chmod(stage, 0o700)
    try:
        with tarfile.open(archive_path, "r:") as archive:
            for member in archive.getmembers():
                if member.name == "manifest.json":
                    continue
                relative = PurePosixPath(member.name)
                if (relative.is_absolute() or relative.as_posix() != member.name
                        or any(part in {"", ".", ".."} for part in relative.parts)
                        or (member.name != "decision.sqlite3" and not member.name.startswith("private-evidence/")
                            and not member.name.startswith("orchestrator-state/")
                            and not member.name.startswith("trial-registrations/")
                            and member.name != "audit-checkpoint.json")
                        or not member.isfile() or getattr(member, "sparse", None)):
                    raise BackupError(f"unsafe archive entry during restore: {member.name}")
                target = stage.joinpath(*relative.parts)
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.chmod(target.parent, 0o700)
                source = archive.extractfile(member)
                with target.open("xb") as sink:
                    while chunk := source.read(1024 * 1024):
                        sink.write(chunk)
                os.chmod(target, 0o600)
        audit = _verify_database(stage / "decision.sqlite3")
        if manifest.get("audit_chain") != audit:
            raise BackupError("restored audit verification result does not match the manifest")
        checkpoint_path = stage / "audit-checkpoint.json"
        if checkpoint_path.exists():
            if audit_key_file is None:
                raise BackupError("backup contains a detached audit checkpoint; --audit-key-file is required")
            try:
                verify_checkpoint(stage / "decision.sqlite3", checkpoint_path, audit_key_file)
            except CheckpointError as exc:
                raise BackupError(f"restored audit checkpoint verification failed: {exc}") from None
        elif audit_key_file is not None:
            raise BackupError("--audit-key-file was supplied but backup has no detached audit checkpoint")
        private_root = stage / "private-evidence"
        private_root.mkdir(mode=0o700, exist_ok=True)
        private_files = _verify_private_tree(private_root)
        expected_private_count = sum(entry["path"].startswith("private-evidence/") for entry in manifest["files"])
        if len(private_files) != expected_private_count:
            raise BackupError("restored private evidence file count does not match manifest")
        orchestrator_root = stage / "orchestrator-state"
        orchestrator_files = _list_regular_tree(orchestrator_root, label="restored orchestrator state")
        expected_orchestrator_count = sum(entry["path"].startswith("orchestrator-state/") for entry in manifest["files"])
        if len(orchestrator_files) != expected_orchestrator_count:
            raise BackupError("restored orchestrator state file count does not match manifest")
        registrations_root = stage / "trial-registrations"
        registration_files = _verify_trial_registrations(registrations_root, allow_missing=True)
        expected_registration_count = sum(entry["path"].startswith("trial-registrations/") for entry in manifest["files"])
        if len(registration_files) != expected_registration_count:
            raise BackupError("restored trial registration file count does not match manifest")
        restored_inventory = _manifest_entries(
            stage / "decision.sqlite3", private_files, stage / "private-evidence",
            orchestrator_root if orchestrator_root.exists() else None, orchestrator_files,
            registrations_root if registrations_root.exists() else None, registration_files,
            checkpoint_path if checkpoint_path.exists() else None,
        )
        if restored_inventory != manifest["files"]:
            raise BackupError("restored files no longer match the verified manifest")
        checkpoint_included = checkpoint_path.exists()
        _rename_directory_noreplace(stage, destination)
    except BaseException:
        import shutil

        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {
        "destination": str(destination), "audit_chain": audit,
        "private_evidence_file_count": expected_private_count,
        "orchestrator_state_file_count": expected_orchestrator_count,
        "trial_registration_file_count": expected_registration_count,
        "audit_checkpoint_included": checkpoint_included,
        "schema": manifest["schema"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="write a verified tenant-state archive")
    backup.add_argument("--database", type=Path, required=True)
    backup.add_argument("--private-evidence-root", type=Path, required=True)
    backup.add_argument("--curriculum-queue", type=Path,
                        help="configured orchestrator queue path; also includes adjacent failure traces")
    backup.add_argument("--trial-registrations-root", type=Path,
                        help="directory containing SHA-256-addressed frozen trial protocol bundles")
    backup.add_argument("--audit-checkpoint", type=Path,
                        help="detached HMAC checkpoint to include and validate against this snapshot")
    backup.add_argument("--audit-key-file", type=Path,
                        help="owner-only key file for validating an included audit checkpoint")
    backup.add_argument("--output", type=Path, required=True)
    restore = commands.add_parser("restore", help="restore a verified archive into a fresh directory")
    restore.add_argument("--archive", type=Path, required=True)
    restore.add_argument("--destination", type=Path, required=True)
    restore.add_argument("--audit-key-file", type=Path,
                         help="owner-only key file required when the archive contains a checkpoint")
    verify = commands.add_parser("verify", help="check a backup archive without restoring it")
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--expected-sha256", help="compare against a digest stored separately")
    verify.add_argument("--audit-key-file", type=Path,
                        help="owner-only key file required when the archive contains a checkpoint")
    args = parser.parse_args(argv)
    try:
        result = (
            create_backup(
                args.database, args.private_evidence_root, args.output, args.curriculum_queue,
                args.trial_registrations_root, args.audit_checkpoint, args.audit_key_file,
            )
            if args.command == "backup" else
            restore_backup(args.archive, args.destination, args.audit_key_file)
            if args.command == "restore" else
            verify_backup(args.archive, args.expected_sha256, args.audit_key_file)
        )
    except (BackupError, OSError, sqlite3.Error) as exc:
        print(f"state backup failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
