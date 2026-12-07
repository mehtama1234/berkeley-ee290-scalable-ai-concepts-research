"""Strict import and conservative comparability checks for federated evidence v1."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from jsonschema import Draft202012Validator, FormatChecker
from services.common.strict_json import decode_unique_json
from services.common.private_files import hash_file_no_follow, open_private_directory, prepare_private_directory
try:  # Support both package imports (Uvicorn) and direct script/test imports.
    from github_evidence import GitHubEvidenceError, parse_pinned_github_source
except ModuleNotFoundError:  # pragma: no cover - exercised by package startup smoke
    from .github_evidence import GitHubEvidenceError, parse_pinned_github_source

MAX_RECORD_BYTES = 4 * 1024 * 1024
MAX_SCHEMA_BYTES = 1024 * 1024
MAX_RECEIPT_BYTES = 1024 * 1024
SUPPORTED_SCHEMA = "aetherstack.evidence/1.0"


class EvidenceRecordError(ValueError):
    """Invalid evidence record or unsafe local import."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def _reject_non_json_constant(value: str):
    raise ValueError(f"non-JSON numeric constant: {value}")


def _load_contract(schema_path: Path) -> dict:
    try:
        _, _, raw = hash_file_no_follow(schema_path, max_bytes=MAX_SCHEMA_BYTES, collect_bytes=True)
        if raw is None:
            raise ValueError("schema bytes could not be read")
        schema = json.loads(raw.decode("utf-8"))
        Draft202012Validator.check_schema(schema)
        return schema
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise EvidenceRecordError(f"cannot load pinned evidence schema: {exc}") from None


def validate_evidence_record(
    record_bytes: bytes,
    *,
    schema_path: Path,
) -> dict:
    """Parse exact UTF-8 JSON and reject unsupported versions or extra fields."""
    if len(record_bytes) > MAX_RECORD_BYTES:
        raise EvidenceRecordError("evidence record exceeds the 4 MiB import limit")
    try:
        record = json.loads(
            record_bytes.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_non_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        if "duplicate JSON property" in str(exc):
            raise EvidenceRecordError(str(exc)) from None
        if "non-JSON numeric constant" in str(exc):
            raise EvidenceRecordError(str(exc)) from None
        raise EvidenceRecordError("evidence record must be valid UTF-8 JSON") from None
    if not isinstance(record, dict):
        raise EvidenceRecordError("evidence record must be a JSON object")
    if record.get("schema_version") != SUPPORTED_SCHEMA:
        raise EvidenceRecordError(f"unsupported schema_version: {record.get('schema_version')!r}")
    schema = _load_contract(schema_path)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(record),
        key=lambda error: (list(error.absolute_path), error.message),
    )
    if errors:
        summary = "; ".join(f"/{'/'.join(map(str, error.absolute_path))}: {error.message}" for error in errors)
        raise EvidenceRecordError(f"record fails pinned schema: {summary}")
    return record


def _verify_local_github_source(record: dict, repository_root: Path) -> dict:
    """Verify exact commit bytes only for this local repository; never fetch the network."""
    source_uri = record["source"]["uri"]
    try:
        pinned_source = parse_pinned_github_source(source_uri)
    except (GitHubEvidenceError, ValueError):
        return {"status": "remote_not_rehashed", "reference": source_uri}
    repository = pinned_source.repository
    revision = pinned_source.commit
    relative_path = pinned_source.source_path
    try:
        local_remote = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=repository_root,
            check=False,
            capture_output=True,
            text=True,
        ).stdout.strip().removesuffix(".git")
    except OSError:
        return {"status": "remote_not_rehashed", "reference": source_uri}
    source_repo = f"https://github.com/{repository}"
    if local_remote.lower() != source_repo.lower():
        return _verify_imported_remote_source(record, repository_root)
    source_path = Path(relative_path)
    if source_path.is_absolute() or ".." in source_path.parts or not source_path.parts:
        return {"status": "unsafe_source_path", "reference": source_uri}
    cursor = repository_root
    for part in source_path.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return {"status": "unsafe_source_path", "reference": source_uri}
    try:
        pinned = subprocess.run(
            ["git", "show", f"{revision}:{source_path.as_posix()}"],
            cwd=repository_root,
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return {"status": "unavailable_revision", "reference": source_uri}
    observed = hashlib.sha256(pinned).hexdigest()
    expected = record["source"]["sha256"]
    status = "verified" if observed == expected else "hash_mismatch"
    return {"status": status, "reference": source_uri, "sha256": observed}


def _verify_imported_remote_source(record: dict, repository_root: Path) -> dict:
    """Re-hash a pinned remote source already staged by the explicit GitHub importer."""
    root = repository_root.resolve()
    evidence_root = root / "data/evidence/imported-github"
    source_uri = record["source"]["uri"]
    expected = record["source"]["sha256"]
    try:
        evidence_fd = open_private_directory(evidence_root)
    except FileNotFoundError:
        return {"status": "remote_not_rehashed", "reference": source_uri}
    except (OSError, ValueError):
        return {"status": "unsafe_import_path", "reference": source_uri}

    def list_at(directory_fd: int, *, limit: int) -> list[tuple[str, os.stat_result]]:
        names = os.listdir(directory_fd)
        if len(names) > limit:
            raise OverflowError("directory entry limit exceeded")
        return [(name, os.stat(name, dir_fd=directory_fd, follow_symlinks=False)) for name in names]

    def hash_relative(relative_parts: tuple[str, ...], *, max_bytes: int) -> str:
        current_fd = os.dup(evidence_fd)
        try:
            for component in relative_parts[:-1]:
                next_fd = os.open(
                    component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=current_fd,
                )
                os.close(current_fd)
                current_fd = next_fd
            descriptor = os.open(
                relative_parts[-1], os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
                dir_fd=current_fd,
            )
            try:
                before = os.fstat(descriptor)
                if not stat.S_ISREG(before.st_mode):
                    raise OSError("source is not a regular file")
                if before.st_size > max_bytes:
                    raise OverflowError("source exceeds byte limit")
                digest = hashlib.sha256()
                total = 0
                while True:
                    chunk = os.read(descriptor, min(1024 * 1024, max_bytes + 1 - total))
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise OverflowError("source exceeds byte limit")
                    digest.update(chunk)
                after = os.fstat(descriptor)
                if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns
                ) or total != after.st_size:
                    raise OSError("source changed while being hashed")
                return digest.hexdigest()
            finally:
                os.close(descriptor)
        finally:
            os.close(current_fd)

    matches = 0
    try:
        shards = list_at(evidence_fd, limit=10000)
        entries_seen = len(shards)
        for shard_name, shard_entry in shards:
            if stat.S_ISLNK(shard_entry.st_mode):
                return {"status": "unsafe_import_path", "reference": source_uri}
            if not stat.S_ISDIR(shard_entry.st_mode):
                if not stat.S_ISREG(shard_entry.st_mode):
                    return {"status": "unsafe_import_path", "reference": source_uri}
                continue
            shard_fd = os.open(
                shard_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=evidence_fd,
            )
            try:
                entries = list_at(shard_fd, limit=max(0, 10000 - entries_seen))
                entries_seen += len(entries)
                for receipt_name, receipt_entry in entries:
                    if not receipt_name.endswith(".provenance.json"):
                        if not stat.S_ISREG(receipt_entry.st_mode):
                            return {"status": "unsafe_import_path", "reference": source_uri}
                        continue
                    if not stat.S_ISREG(receipt_entry.st_mode):
                        return {"status": "unsafe_import_path", "reference": source_uri}
                    matches += 1
                    if matches > 10000:
                        return {"status": "verification_limit_exceeded", "reference": source_uri}
                    try:
                        receipt_raw = _read_at(shard_fd, receipt_name, max_bytes=MAX_RECEIPT_BYTES)
                        if receipt_raw is None:
                            continue
                        receipt = json.loads(
                            receipt_raw.decode("utf-8"),
                            object_pairs_hook=_unique_object,
                            parse_constant=_reject_non_json_constant,
                        )
                    except (EvidenceRecordError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                        continue
                    if not isinstance(receipt, dict) or receipt.get("source_uri") != source_uri:
                        continue
                    if receipt.get("sha256") != expected:
                        return {"status": "hash_mismatch", "reference": source_uri}
                    try:
                        pinned = parse_pinned_github_source(source_uri)
                    except (ValueError, TypeError):
                        return {"status": "unsafe_source_uri", "reference": source_uri}
                    if (
                        receipt.get("schema") != "aetherstack.github-evidence-import/1"
                        or receipt.get("status") != "content_hash_verified"
                        or receipt.get("repository") != pinned.repository
                        or receipt.get("commit") != pinned.commit
                        or receipt.get("source_path") != pinned.source_path
                    ):
                        return {"status": "invalid_import_receipt", "reference": source_uri}
                    local_reference = receipt.get("local_reference")
                    if not isinstance(local_reference, str):
                        return {"status": "invalid_import_receipt", "reference": source_uri}
                    relative = Path(local_reference)
                    if (
                        relative.is_absolute() or ".." in relative.parts or "\x00" in local_reference
                        or relative.parts != (
                            "data", "evidence", "imported-github", expected[:2], f"sha256-{expected}.blob"
                        )
                    ):
                        return {"status": "unsafe_import_path", "reference": source_uri}
                    try:
                        observed = hash_relative(relative.parts[3:], max_bytes=32 * 1024 * 1024)
                    except OverflowError:
                        return {"status": "source_too_large", "reference": source_uri}
                    except (OSError, ValueError):
                        return {"status": "unreadable_source", "reference": source_uri}
                    return {
                        "status": "verified" if observed == expected else "hash_mismatch",
                        "reference": source_uri,
                        "sha256": observed,
                        "verification_path": local_reference,
                    }
            finally:
                os.close(shard_fd)
    except OverflowError:
        return {"status": "verification_limit_exceeded", "reference": source_uri}
    except (OSError, ValueError):
        return {"status": "unsafe_import_path", "reference": source_uri}
    finally:
        os.close(evidence_fd)
    return {"status": "remote_not_rehashed", "reference": source_uri}


def _read_at(directory_fd: int, name: str, *, max_bytes: int) -> bytes | None:
    try:
        descriptor = os.open(
            name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=directory_fd,
        )
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise EvidenceRecordError("evidence import destination is unsafe or unreadable") from exc
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_size > max_bytes:
            raise EvidenceRecordError("evidence import destination is not a bounded regular file")
        content = bytearray()
        while len(content) <= max_bytes:
            chunk = os.read(descriptor, min(1024 * 1024, max_bytes + 1 - len(content)))
            if not chunk:
                break
            content.extend(chunk)
        after = os.fstat(descriptor)
        if len(content) > max_bytes:
            raise EvidenceRecordError("evidence import destination exceeds its byte limit")
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns
        ) or len(content) != after.st_size:
            raise EvidenceRecordError("evidence import destination changed while being read")
        return bytes(content)
    finally:
        os.close(descriptor)


def _read_bounded_file(path: Path, *, max_bytes: int) -> bytes | None:
    try:
        _, _, raw = hash_file_no_follow(path, max_bytes=max_bytes, collect_bytes=True)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise EvidenceRecordError(f"evidence import file is unsafe or unreadable: {exc}") from None
    if raw is None:
        raise EvidenceRecordError("evidence import file could not be read")
    return raw


def _atomic_create(path: Path, data: bytes) -> None:
    prepare_private_directory(path.parent)
    directory_fd = open_private_directory(path.parent)
    temporary_name = f".record-import-{uuid.uuid4().hex}.tmp"
    descriptor = None
    created = False
    try:
        existing = _read_at(directory_fd, path.name, max_bytes=max(len(data), MAX_RECEIPT_BYTES))
        if existing is not None:
            if existing != data:
                raise EvidenceRecordError("content-addressed evidence destination exists with different or unsafe bytes")
            return
        descriptor = os.open(
            temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600, dir_fd=directory_fd,
        )
        created = True
        with os.fdopen(descriptor, "wb", closefd=True) as temporary:
            descriptor = None
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
        try:
            # Publish the complete inode atomically without replacing any existing entry.
            os.link(
                temporary_name, path.name,
                src_dir_fd=directory_fd, dst_dir_fd=directory_fd, follow_symlinks=False,
            )
        except FileExistsError:
            existing = _read_at(directory_fd, path.name, max_bytes=max(len(data), MAX_RECEIPT_BYTES))
            if existing != data:
                raise EvidenceRecordError("evidence import destination changed during write") from None
            return
        os.fsync(directory_fd)
    except OSError as exc:
        raise EvidenceRecordError(f"evidence import write failed safely: {exc}") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if created:
            try:
                os.unlink(temporary_name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
        os.close(directory_fd)


def import_evidence_record(
    record_bytes: bytes,
    *,
    expected_sha256: str,
    repository_root: Path,
    schema_path: Path | None = None,
) -> dict:
    """Validate then preserve exact envelope bytes and a source-verification receipt."""
    root = repository_root.resolve()
    schema_path = schema_path or root / "vision/schemas/evidence-record-v1.schema.json"
    record = validate_evidence_record(record_bytes, schema_path=schema_path)
    digest = hashlib.sha256(record_bytes).hexdigest()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256) or digest != expected_sha256.lower():
        raise EvidenceRecordError("record bytes do not match the expected SHA-256")
    source_check = _verify_local_github_source(record, root)
    if source_check["status"] in {
        "hash_mismatch", "unsafe_source_path", "unsafe_import_path", "unsafe_source_uri",
        "invalid_import_receipt", "source_too_large", "unreadable_source",
        "verification_limit_exceeded",
    }:
        raise EvidenceRecordError(f"source verification failed: {source_check['status']}")

    base = root / "data/evidence/federated-imports" / digest[:2]
    target = base / f"sha256-{digest}.json"
    if not (base == root / "data/evidence" or root / "data/evidence" in base.parents):
        raise EvidenceRecordError("import destination must stay inside data/evidence")
    cursor = root
    for part in base.relative_to(root).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise EvidenceRecordError("evidence import path cannot contain symlinks")
    _atomic_create(target, record_bytes)
    receipt_path = target.with_suffix(".provenance.json")
    receipt = {
        "schema": "aetherstack.evidence-record-import/1",
        "status": "validated",
        "schema_version": record["schema_version"],
        "record_id": record["record_id"],
        "record_sha256": digest,
        "source_check": source_check,
        "review": record["review"],
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "record_reference": target.relative_to(root).as_posix(),
    }
    existing_receipt = _read_bounded_file(receipt_path, max_bytes=MAX_RECEIPT_BYTES)
    if existing_receipt is not None:
        try:
            prior = decode_unique_json(existing_receipt.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise EvidenceRecordError("existing evidence import receipt is unreadable") from None
        if not isinstance(prior, dict):
            raise EvidenceRecordError("existing evidence import receipt is invalid")
        identity_fields = ("schema", "status", "schema_version", "record_id", "record_sha256", "source_check", "review", "record_reference")
        if any(prior.get(field) != receipt.get(field) for field in identity_fields):
            raise EvidenceRecordError("existing evidence import receipt conflicts with the record")
        receipt = prior
    else:
        receipt_bytes = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
        _atomic_create(receipt_path, receipt_bytes)
    receipt["receipt_reference"] = receipt_path.relative_to(root).as_posix()
    return receipt


def _metric_signature(metrics: list[dict[str, Any]]) -> set[tuple]:
    signature = set()
    for metric in metrics:
        signature.add((
            metric["name"],
            metric["unit"],
            metric["reference"] if isinstance(metric["reference"], str) else None,
            metric["candidate"] if isinstance(metric["candidate"], str) else None,
        ))
    return signature


def compare_evidence_records(left: dict, right: dict, *, source_checks: tuple[dict, dict] | None = None) -> dict:
    """Report compatibility dimensions without ranking records or implying truth."""
    dimensions = {
        "schema_version": (left.get("schema_version"), right.get("schema_version")),
        "classification.evidence_class": (
            left.get("classification", {}).get("evidence_class"),
            right.get("classification", {}).get("evidence_class"),
        ),
        "evaluation.workload": (
            left.get("evaluation", {}).get("workload"), right.get("evaluation", {}).get("workload")
        ),
        "evaluation.population": (
            left.get("evaluation", {}).get("population"), right.get("evaluation", {}).get("population")
        ),
        "evaluation.acceptance_rule": (
            left.get("evaluation", {}).get("acceptance_rule"), right.get("evaluation", {}).get("acceptance_rule")
        ),
        "evaluation.deadline": (
            left.get("evaluation", {}).get("deadline"), right.get("evaluation", {}).get("deadline")
        ),
        "evaluation.cost_attribution": (
            left.get("evaluation", {}).get("cost_attribution"), right.get("evaluation", {}).get("cost_attribution")
        ),
        "evaluation.protocol_uri": (
            left.get("evaluation", {}).get("protocol_uri"), right.get("evaluation", {}).get("protocol_uri")
        ),
        "uncertainty.method": (left.get("uncertainty", {}).get("method"), right.get("uncertainty", {}).get("method")),
        "uncertainty.confidence_level": (
            left.get("uncertainty", {}).get("confidence_level"), right.get("uncertainty", {}).get("confidence_level")
        ),
        "decision.rule": (left.get("decision", {}).get("rule"), right.get("decision", {}).get("rule")),
    }
    mismatches = [name for name, values in dimensions.items() if values[0] != values[1]]
    left_metrics = _metric_signature(left.get("claim", {}).get("metrics", []))
    right_metrics = _metric_signature(right.get("claim", {}).get("metrics", []))
    if not left_metrics or not right_metrics:
        mismatches.append("claim.metrics (no evaluable metrics)")
    elif left_metrics != right_metrics:
        mismatches.append("claim.metrics (names, units, or comparator definitions differ)")
    both_reviewed = all(
        record.get("review", {}).get("review_status") == "accepted"
        and record.get("review", {}).get("claims_allowed") is True
        for record in (left, right)
    )
    measured = all(
        record.get("classification", {}).get("evidence_class") == "measured"
        for record in (left, right)
    )
    sources_verified = bool(source_checks) and all(check.get("status") == "verified" for check in source_checks)
    dimensions_compatible = not mismatches
    return {
        "dimensions_compatible": dimensions_compatible,
        "eligible_for_decision_review": dimensions_compatible and both_reviewed and measured and sources_verified,
        "mismatches": mismatches,
        "eligibility_blockers": [
            reason for condition, reason in (
                (not dimensions_compatible, "evidence dimensions differ; see mismatches"),
                (not both_reviewed, "both records must be human accepted with claims_allowed true"),
                (not measured, "both records must be classified as measured for a decision recommendation"),
                (not sources_verified, "both exact source byte sets must be re-hashed and verified"),
            ) if condition
        ],
        "limitations": [
            "Compatibility checks do not validate claim truth or authorize production rollout.",
            "Decision review eligibility also requires both records to be accepted and claims_allowed.",
            "Source hashes and tenant-scoped storage do not establish permission to use or share the evidence.",
        ],
    }
