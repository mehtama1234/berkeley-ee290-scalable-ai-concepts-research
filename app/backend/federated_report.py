"""Build a local validation and comparability report for exported evidence v1 records."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from services.common.private_files import hash_file_no_follow, open_private_directory

try:  # Support both package imports (Uvicorn) and direct script/test imports.
    from evidence_record_store import (
        EvidenceRecordError,
        _verify_local_github_source,
        compare_evidence_records,
        MAX_RECORD_BYTES,
        parse_pinned_github_source,
        validate_evidence_record,
    )
    from evidence_adapters import ADAPTER_SOURCE_PATHS

except ModuleNotFoundError:  # pragma: no cover - exercised by package startup smoke
    from .evidence_record_store import (
        EvidenceRecordError,
        _verify_local_github_source,
        compare_evidence_records,
        MAX_RECORD_BYTES,
        parse_pinned_github_source,
        validate_evidence_record,
    )
    from .evidence_adapters import ADAPTER_SOURCE_PATHS


MAX_FEDERATED_RECORDS = 100
MAX_FEDERATED_REPORT_BYTES = 64 * 1024 * 1024
MAX_FEDERATED_DIRECTORY_ENTRIES = 10_000
MAX_IMPORTED_GITHUB_BYTES = 32 * 1024 * 1024
MAX_IMPORTED_GITHUB_TOTAL_BYTES = 256 * 1024 * 1024
_IMPORTED_GITHUB_NAME = re.compile(r"^sha256-([0-9a-f]{64})(\.blob|\.provenance\.json)$")


def _read_repository_reference(root: Path, relative: str, *, max_bytes: int) -> bytes:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or "\x00" in relative:
        raise ValueError("lineage reference is unsafe")
    parent_fd = open_private_directory(root / path.parent)
    try:
        return _read_at(parent_fd, path.name, max_bytes=max_bytes)
    finally:
        os.close(parent_fd)


def _verify_adapter_lineage(
    lineage: dict,
    *,
    record: dict,
    record_sha256: str,
    repository_root: Path,
    inventory_by_digest: dict[str, dict],
) -> set[tuple[str, str]] | None:
    """Verify an adapter sidecar against its output, code, and pinned inputs."""
    adapter_name = lineage.get("adapter") if isinstance(lineage, dict) else None
    if adapter_name not in ADAPTER_SOURCE_PATHS:
        return None
    if (
        lineage.get("schema") != "aetherstack.evidence-adapter-lineage/1"
        or lineage.get("status") != "inputs_verified_at_adaptation"
        or lineage.get("record_sha256") != record_sha256
        or lineage.get("record_id") != record.get("record_id")
    ):
        return None
    expected_sources = []
    for relative in ADAPTER_SOURCE_PATHS[adapter_name]:
        try:
            digest, _, _ = hash_file_no_follow(repository_root / relative, max_bytes=16 * 1024 * 1024)
        except (OSError, ValueError):
            return None
        expected_sources.append({"path": relative, "sha256": digest})
    if lineage.get("adapter_sources") != expected_sources:
        return None

    inputs = lineage.get("inputs")
    if not isinstance(inputs, list) or len(inputs) != 2:
        return None
    by_role = {item.get("role"): item for item in inputs if isinstance(item, dict)}
    if len(by_role) != 2:
        return None
    linked = set()
    verified_imports = {}
    for item in inputs:
        if not isinstance(item, dict) or not isinstance(item.get("sha256"), str):
            return None
        role, kind, digest = item.get("role"), item.get("kind"), item.get("sha256")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            return None
        if kind == "imported_github":
            expected_reference = f"data/evidence/imported-github/{digest[:2]}/sha256-{digest}.blob"
            expected_receipt = f"data/evidence/imported-github/{digest[:2]}/sha256-{digest}.provenance.json"
            if item.get("reference") != expected_reference or item.get("receipt_reference") != expected_receipt:
                return None
            artifact = inventory_by_digest.get(digest)
            receipt_sha256 = item.get("receipt_sha256")
            if (
                not artifact
                or artifact.get("blob_status") != "verified"
                or artifact.get("receipt_status") != "verified"
                or artifact.get("receipt_sha256") != receipt_sha256
            ):
                return None
            try:
                receipt_raw = _read_repository_reference(repository_root, expected_receipt, max_bytes=1024 * 1024)
                if hashlib.sha256(receipt_raw).hexdigest() != receipt_sha256:
                    return None
                receipt = json.loads(
                    receipt_raw.decode("utf-8"), object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                pinned = parse_pinned_github_source(receipt["source_uri"])
            except (KeyError, TypeError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                return None
            if not isinstance(receipt, dict) or (
                receipt.get("schema") != "aetherstack.github-evidence-import/1"
                or receipt.get("status") != "content_hash_verified"
                or receipt.get("sha256") != digest
                or receipt.get("local_reference") != expected_reference
                or receipt.get("repository") != pinned.repository
                or receipt.get("commit") != pinned.commit
                or receipt.get("source_path") != pinned.source_path
            ):
                return None
            verified_imports[role] = (pinned, digest)
            linked.add((digest, receipt_sha256))
        elif kind == "repository_source":
            if role not in {"cited_source", "berkeley_mml_packet"} or not isinstance(item.get("revision"), str):
                return None
            try:
                source_bytes = _read_repository_reference(
                    repository_root, item["reference"], max_bytes=MAX_IMPORTED_GITHUB_BYTES,
                )
                if source_bytes is None:
                    return None
                current_sha = hashlib.sha256(source_bytes).hexdigest()
                pinned_record_source = parse_pinned_github_source(record["source"]["uri"])
            except (KeyError, TypeError, OSError, ValueError):
                return None
            if (
                current_sha != digest
            ):
                return None
            if role == "cited_source" and (
                record["source"]["sha256"] != digest
                or pinned_record_source.commit != item["revision"]
                or pinned_record_source.source_path != item["reference"]
            ):
                return None
            if role == "berkeley_mml_packet" and (
                record["origin"]["revision"] != item["revision"]
                or record["origin"]["path"] != item["reference"]
                or record["origin"]["repository"].removeprefix("https://github.com/")
                != pinned_record_source.repository
                or pinned_record_source.commit != item["revision"]
            ):
                return None
        else:
            return None

    if adapter_name == "imported_mml_packet":
        if set(by_role) != {"mml_packet", "cited_source"} or set(verified_imports) != {"mml_packet", "cited_source"}:
            return None
        packet_source = verified_imports["mml_packet"][0]
        cited_source = verified_imports["cited_source"][0]
        try:
            record_source = parse_pinned_github_source(record["source"]["uri"])
        except (KeyError, ValueError):
            return None
        if (
            packet_source.repository != cited_source.repository
            or packet_source.commit != cited_source.commit
            or cited_source.source_uri != record_source.source_uri
            or packet_source.commit != record["origin"]["revision"]
            or packet_source.repository != record["origin"]["repository"].removeprefix("https://github.com/")
            or packet_source.source_path != record["origin"]["path"]
            or verified_imports["cited_source"][1] != record["source"]["sha256"]
        ):
            return None
    elif adapter_name == "signaldesk_signal":
        if set(by_role) != {"signaldesk_ledger", "cited_source"} or set(verified_imports) != {"signaldesk_ledger"}:
            return None
        ledger_source = verified_imports["signaldesk_ledger"][0]
        try:
            record_source = parse_pinned_github_source(record["source"]["uri"])
        except (KeyError, ValueError):
            return None
        if (
            ledger_source.repository != record["origin"]["repository"].removeprefix("https://github.com/")
            or ledger_source.commit != record["origin"]["revision"]
            or ledger_source.source_path != record["origin"]["path"]
            or record_source.commit != by_role["cited_source"].get("revision")
            or record_source.source_path != by_role["cited_source"].get("reference")
            or by_role["cited_source"].get("sha256") != record["source"]["sha256"]
        ):
            return None
    elif adapter_name == "berkeley_mml_packet":
        if set(by_role) != {"berkeley_mml_packet", "cited_source"} or verified_imports:
            return None
        packet_input = by_role["berkeley_mml_packet"]
        cited_input = by_role["cited_source"]
        try:
            record_source = parse_pinned_github_source(record["source"]["uri"])
        except (KeyError, ValueError):
            return None
        if (
            packet_input.get("kind") != "repository_source"
            or cited_input.get("kind") != "repository_source"
            or packet_input.get("revision") != cited_input.get("revision")
            or packet_input.get("reference") != record["origin"]["path"]
            or packet_input.get("revision") != record["origin"]["revision"]
            or record["origin"]["repository"].removeprefix("https://github.com/") != record_source.repository
            or cited_input.get("reference") != record_source.source_path
            or cited_input.get("revision") != record_source.commit
            or cited_input.get("sha256") != record["source"]["sha256"]
        ):
            return None
    return linked


def _read_at(directory_fd: int, name: str, *, max_bytes: int) -> bytes:
    descriptor = os.open(
        name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=directory_fd,
    )
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("evidence record is not a regular file")
        if before.st_size > max_bytes:
            raise OverflowError("evidence file exceeds its byte limit")
        content = bytearray()
        while len(content) <= max_bytes:
            chunk = os.read(descriptor, min(1024 * 1024, max_bytes + 1 - len(content)))
            if not chunk:
                break
            content.extend(chunk)
        after = os.fstat(descriptor)
        if len(content) > max_bytes:
            raise OverflowError("evidence file exceeds its byte limit")
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns
        ) or len(content) != after.st_size:
            raise OSError("evidence file changed while being read")
        return bytes(content)
    finally:
        os.close(descriptor)


def _inventory_imported_github_evidence(
    repository_root: Path,
    *,
    referenced_sources: set[tuple[str, str]],
) -> dict:
    """Reconcile staged GitHub objects with exact source references in current records.

    The `unreferenced_by_federated_record` status is deliberately scoped to direct
    record citations; adapters may have separate transformation lineage.
    """
    evidence_root = repository_root / "data/evidence/imported-github"
    try:
        evidence_fd = open_private_directory(evidence_root)
    except FileNotFoundError:
        return {
            "summary": {"artifact_count": 0, "directly_referenced_count": 0,
                        "unreferenced_count": 0, "invalid_count": 0, "unsafe_entry_count": 0},
            "artifacts": [],
        }
    except (OSError, ValueError):
        raise EvidenceRecordError("cannot safely open imported GitHub evidence directory") from None

    artifacts = []
    unsafe_count = 0
    entries_seen = 0
    bytes_seen = 0
    try:
        shards = os.listdir(evidence_fd)
        if len(shards) > MAX_FEDERATED_DIRECTORY_ENTRIES:
            raise EvidenceRecordError("imported GitHub evidence exceeds the directory-entry limit")
        entries_seen += len(shards)
        for shard_name in sorted(shards):
            try:
                shard_entry = os.stat(shard_name, dir_fd=evidence_fd, follow_symlinks=False)
            except OSError:
                artifacts.append({"path": f"data/evidence/imported-github/{shard_name}", "status": "unsafe_entry"})
                unsafe_count += 1
                continue
            if not stat.S_ISDIR(shard_entry.st_mode) or len(shard_name) != 2 or any(c not in "0123456789abcdef" for c in shard_name):
                artifacts.append({"path": f"data/evidence/imported-github/{shard_name}", "status": "unsafe_entry"})
                unsafe_count += 1
                continue
            try:
                shard_fd = os.open(shard_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=evidence_fd)
            except OSError:
                artifacts.append({"path": f"data/evidence/imported-github/{shard_name}", "status": "unsafe_entry"})
                unsafe_count += 1
                continue
            try:
                names = os.listdir(shard_fd)
                entries_seen += len(names)
                if entries_seen > MAX_FEDERATED_DIRECTORY_ENTRIES:
                    raise EvidenceRecordError("imported GitHub evidence exceeds the directory-entry limit")
                grouped: dict[str, dict[str, tuple[str, os.stat_result]]] = {}
                for name in sorted(names):
                    matched = _IMPORTED_GITHUB_NAME.fullmatch(name)
                    try:
                        entry = os.stat(name, dir_fd=shard_fd, follow_symlinks=False)
                    except OSError:
                        entry = None
                    if matched is None or matched.group(1)[:2] != shard_name:
                        artifacts.append({
                            "path": f"data/evidence/imported-github/{shard_name}/{name}",
                            "status": "unsafe_entry" if entry is None or not stat.S_ISREG(entry.st_mode) else "unrecognized_entry",
                        })
                        unsafe_count += 1
                        continue
                    digest, suffix = matched.groups()
                    grouped.setdefault(digest, {})[suffix] = (name, entry) if entry is not None else (name, None)

                for digest, files in sorted(grouped.items()):
                    artifact = {"sha256": digest}
                    blob_bytes = None
                    receipt_bytes = None
                    blob_entry = files.get(".blob")
                    receipt_entry = files.get(".provenance.json")
                    if blob_entry is None:
                        blob_status = "missing_blob"
                    elif blob_entry[1] is None or not stat.S_ISREG(blob_entry[1].st_mode):
                        blob_status = "invalid_blob"
                    elif blob_entry[1].st_size > MAX_IMPORTED_GITHUB_BYTES:
                        blob_status = "invalid_blob"
                    else:
                        if bytes_seen + blob_entry[1].st_size > MAX_IMPORTED_GITHUB_TOTAL_BYTES:
                            raise EvidenceRecordError("imported GitHub evidence exceeds the aggregate read limit")
                        try:
                            blob_bytes = _read_at(shard_fd, blob_entry[0], max_bytes=MAX_IMPORTED_GITHUB_BYTES)
                            bytes_seen += len(blob_bytes)
                            if bytes_seen > MAX_IMPORTED_GITHUB_TOTAL_BYTES:
                                raise EvidenceRecordError("imported GitHub evidence exceeds the aggregate read limit")
                            observed_blob = hashlib.sha256(blob_bytes).hexdigest()
                            artifact["blob_sha256"] = observed_blob
                            blob_status = "verified" if observed_blob == digest else "invalid_blob"
                        except EvidenceRecordError:
                            raise
                        except (OSError, ValueError, OverflowError):
                            blob_status = "invalid_blob"

                    if receipt_entry is None:
                        receipt_status = "missing_receipt"
                    elif receipt_entry[1] is None or not stat.S_ISREG(receipt_entry[1].st_mode):
                        receipt_status = "invalid_receipt"
                    elif receipt_entry[1].st_size > 1024 * 1024:
                        receipt_status = "invalid_receipt"
                    else:
                        if bytes_seen + receipt_entry[1].st_size > MAX_IMPORTED_GITHUB_TOTAL_BYTES:
                            raise EvidenceRecordError("imported GitHub evidence exceeds the aggregate read limit")
                        try:
                            receipt_bytes = _read_at(shard_fd, receipt_entry[0], max_bytes=1024 * 1024)
                            bytes_seen += len(receipt_bytes)
                            if bytes_seen > MAX_IMPORTED_GITHUB_TOTAL_BYTES:
                                raise EvidenceRecordError("imported GitHub evidence exceeds the aggregate read limit")
                            receipt = json.loads(
                                receipt_bytes.decode("utf-8"),
                                object_pairs_hook=_unique_json_object,
                                parse_constant=_reject_json_constant,
                            )
                            pinned = parse_pinned_github_source(receipt.get("source_uri", "")) if isinstance(receipt, dict) else None
                            expected_reference = (
                                f"data/evidence/imported-github/{shard_name}/sha256-{digest}.blob"
                            )
                            valid_receipt = (
                                isinstance(receipt, dict) and pinned is not None
                                and receipt.get("schema") == "aetherstack.github-evidence-import/1"
                                and receipt.get("status") == "content_hash_verified"
                                and receipt.get("repository") == pinned.repository
                                and receipt.get("commit") == pinned.commit
                                and receipt.get("source_path") == pinned.source_path
                                and receipt.get("sha256") == digest
                                and receipt.get("local_reference") == expected_reference
                            )
                            receipt_status = "verified" if valid_receipt else "invalid_receipt"
                            if valid_receipt:
                                artifact["receipt_sha256"] = hashlib.sha256(receipt_bytes).hexdigest()
                                artifact["directly_referenced"] = (pinned.source_uri, digest) in referenced_sources
                        except EvidenceRecordError:
                            raise
                        except (AttributeError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                            receipt_status = "invalid_receipt"

                    artifact["blob_status"] = blob_status
                    artifact["receipt_status"] = receipt_status
                    if blob_status != "verified" or receipt_status != "verified":
                        artifact["status"] = "invalid_artifact"
                    elif artifact.get("directly_referenced"):
                        artifact["status"] = "verified_direct_reference"
                    else:
                        artifact["status"] = "unreferenced_by_federated_record"
                    artifacts.append(artifact)
            finally:
                os.close(shard_fd)
    finally:
        os.close(evidence_fd)

    summary = {
        "artifact_count": sum("sha256" in item for item in artifacts),
        "directly_referenced_count": sum(item.get("status") == "verified_direct_reference" for item in artifacts),
        "unreferenced_count": sum(item.get("status") == "unreferenced_by_federated_record" for item in artifacts),
        "invalid_count": sum(item.get("status") == "invalid_artifact" for item in artifacts),
        "unsafe_entry_count": unsafe_count,
    }
    return {"summary": summary, "artifacts": artifacts}


def build_federated_report(
    *,
    repository_root: Path,
    records_dir: Path,
    schema_path: Path | None = None,
) -> dict:
    root = repository_root.resolve()
    records_dir = records_dir if records_dir.is_absolute() else root / records_dir
    records_dir = Path(os.path.abspath(records_dir))
    allowed_records_root = root / "data/exports/federated-evidence"
    try:
        records_dir.relative_to(allowed_records_root)
    except ValueError:
        raise EvidenceRecordError("federated record scan must stay under data/exports/federated-evidence") from None
    schema_path = schema_path or root / "vision/schemas/evidence-record-v1.schema.json"
    try:
        schema_sha256, _, _ = hash_file_no_follow(schema_path, max_bytes=4 * 1024 * 1024)
    except (OSError, ValueError) as exc:
        raise EvidenceRecordError(f"cannot hash pinned evidence schema: {exc}") from None
    rows: list[dict] = []
    valid: list[tuple[dict, dict]] = []
    referenced_sources: set[tuple[str, str]] = set()
    adapter_lineage_checks = []

    candidate_names = []
    try:
        records_fd = open_private_directory(records_dir)
    except (OSError, ValueError) as exc:
        raise EvidenceRecordError(f"cannot safely open federated evidence record directory: {exc}") from None
    try:
        try:
            names = os.listdir(records_fd)
            if len(names) > MAX_FEDERATED_DIRECTORY_ENTRIES:
                raise EvidenceRecordError(
                    f"federated record directory exceeds the {MAX_FEDERATED_DIRECTORY_ENTRIES}-entry limit"
                )
            candidates = []
            for name in names:
                if (
                    not name.endswith(".json") or name.endswith("-comparability.json")
                    or name.endswith(".adapter-provenance.json") or name == "validation-report.json"
                ):
                    continue
                candidates.append((name, os.stat(name, dir_fd=records_fd, follow_symlinks=False)))
                if len(candidates) > MAX_FEDERATED_RECORDS:
                    raise EvidenceRecordError(
                        f"federated report exceeds the {MAX_FEDERATED_RECORDS}-record limit"
                    )
            candidate_names = sorted(candidates, key=lambda item: item[0])
        except OSError as exc:
            raise EvidenceRecordError("cannot enumerate federated evidence records safely") from exc

        total_bytes = 0
        for name, entry in candidate_names:
            path = records_dir / name
            relative_path = path.relative_to(root).as_posix()
            if not stat.S_ISREG(entry.st_mode):
                rows.append({
                    "file": relative_path,
                    "record_sha256": None,
                    "status": "invalid",
                    "error": "evidence record is not a regular file" if not stat.S_ISLNK(entry.st_mode)
                    else "evidence record cannot be read safely",
                })
                continue
            try:
                raw = _read_at(records_fd, name, max_bytes=MAX_RECORD_BYTES)
            except OverflowError:
                rows.append({
                    "file": relative_path,
                    "record_sha256": None,
                    "status": "invalid",
                    "error": f"evidence record exceeds the {MAX_RECORD_BYTES}-byte import limit",
                })
                continue
            except (OSError, ValueError):
                rows.append({
                    "file": relative_path,
                    "record_sha256": None,
                    "status": "invalid",
                    "error": "evidence record cannot be read safely",
                })
                continue
            total_bytes += len(raw)
            if total_bytes > MAX_FEDERATED_REPORT_BYTES:
                raise EvidenceRecordError(
                    f"federated report exceeds the {MAX_FEDERATED_REPORT_BYTES}-byte aggregate limit"
                )
            digest = hashlib.sha256(raw).hexdigest()
            row = {"file": relative_path, "record_sha256": digest}
            try:
                record = validate_evidence_record(raw, schema_path=schema_path)
            except EvidenceRecordError as exc:
                row.update({"status": "invalid", "error": str(exc)})
                rows.append(row)
                continue

            source_check = _verify_local_github_source(record, root)
            referenced_sources.add((record["source"]["uri"], record["source"]["sha256"]))
            adapter_receipt_name = f"{Path(name).stem}.adapter-provenance.json"
            adapter_receipt = None
            adapter_receipt_sha256 = None
            adapter_lineage_status = "missing"
            try:
                adapter_receipt = _read_at(records_fd, adapter_receipt_name, max_bytes=1024 * 1024)
                adapter_receipt_sha256 = hashlib.sha256(adapter_receipt).hexdigest()
                adapter_receipt = json.loads(
                    adapter_receipt.decode("utf-8"),
                    object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                adapter_lineage_status = "pending_verification"
            except FileNotFoundError:
                adapter_receipt = None
            except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError, OverflowError):
                adapter_lineage_status = "invalid_lineage_receipt"
                adapter_receipt = None
            import_receipt_path = root / "data/evidence/federated-imports" / digest[:2] / f"sha256-{digest}.provenance.json"
            import_status = "missing_import_receipt"
            import_receipt_sha256 = None
            receipt_parent_fd = None
            try:
                receipt_parent_fd = open_private_directory(import_receipt_path.parent)
                receipt_bytes = _read_at(receipt_parent_fd, import_receipt_path.name, max_bytes=1024 * 1024)
                import_receipt_sha256 = hashlib.sha256(receipt_bytes).hexdigest()
            except FileNotFoundError:
                receipt_bytes = None
            except OverflowError:
                receipt_bytes = None
                import_status = "invalid_receipt"
            except (OSError, ValueError):
                receipt_bytes = None
                import_status = "invalid_receipt"
            finally:
                if receipt_parent_fd is not None:
                    os.close(receipt_parent_fd)
            if receipt_bytes is not None:
                try:
                    if len(receipt_bytes) > 1024 * 1024:
                        raise ValueError("import receipt exceeds 1 MiB")
                    receipt = json.loads(
                        receipt_bytes.decode("utf-8"),
                        object_pairs_hook=_unique_json_object,
                        parse_constant=_reject_json_constant,
                    )
                    record_reference = f"data/evidence/federated-imports/{digest[:2]}/sha256-{digest}.json"
                    if (
                        isinstance(receipt, dict)
                        and receipt.get("schema") == "aetherstack.evidence-record-import/1"
                        and receipt.get("status") == "validated"
                        and receipt.get("schema_version") == record["schema_version"]
                        and receipt.get("record_sha256") == digest
                        and receipt.get("record_id") == record["record_id"]
                        and receipt.get("review") == record["review"]
                        and receipt.get("record_reference") == record_reference
                        and _bound_import_source_check(receipt.get("source_check"), record)
                    ):
                        import_status = "validated"
                        import_source_check = receipt["source_check"]
                    else:
                        import_status = "invalid_receipt"
                        import_source_check = None
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    import_status = "invalid_receipt"
                    import_source_check = None
            elif import_status != "invalid_receipt":
                import_source_check = None
            row.update({
                "status": "validated",
                "record_id": record["record_id"],
                "schema_version": record["schema_version"],
                "evidence_class": record["classification"]["evidence_class"],
                "review": record["review"],
                "source_sha256": record["source"]["sha256"],
                "source_check": source_check,
                "import_source_check": import_source_check,
                "import_status": import_status,
                "import_receipt_sha256": import_receipt_sha256,
                "adapter_lineage_status": adapter_lineage_status,
                "adapter_lineage_sha256": adapter_receipt_sha256,
            })
            rows.append(row)
            valid.append((record, source_check))
            adapter_lineage_checks.append((row, record, adapter_receipt))

    finally:
        os.close(records_fd)

    imported_github_reconciliation = _inventory_imported_github_evidence(
        root, referenced_sources=referenced_sources,
    )
    inventory_by_digest = {
        item["sha256"]: item
        for item in imported_github_reconciliation["artifacts"] if "sha256" in item
    }
    adapter_linked_inputs = set()
    for row, record, lineage in adapter_lineage_checks:
        if row["adapter_lineage_status"] == "pending_verification":
            links = _verify_adapter_lineage(
                lineage,
                record=record,
                record_sha256=row["record_sha256"],
                repository_root=root,
                inventory_by_digest=inventory_by_digest,
            )
            if links is None:
                row["adapter_lineage_status"] = "invalid_lineage_receipt"
            else:
                row["adapter_lineage_status"] = "verified"
                adapter_linked_inputs.update(links)
    for artifact in imported_github_reconciliation["artifacts"]:
        if (
            artifact.get("status") == "unreferenced_by_federated_record"
            and (artifact.get("sha256"), artifact.get("receipt_sha256")) in adapter_linked_inputs
        ):
            artifact["status"] = "verified_adapter_input"
    inventory_summary = imported_github_reconciliation["summary"]
    inventory_summary["adapter_linked_count"] = sum(
        artifact.get("status") == "verified_adapter_input"
        for artifact in imported_github_reconciliation["artifacts"]
    )
    inventory_summary["unreferenced_count"] = sum(
        artifact.get("status") == "unreferenced_by_federated_record"
        for artifact in imported_github_reconciliation["artifacts"]
    )

    comparisons = []
    for left_index, (left, left_source_check) in enumerate(valid):
        for right, right_source_check in valid[left_index + 1:]:
            comparison = compare_evidence_records(
                left,
                right,
                source_checks=(left_source_check, right_source_check),
            )
            comparisons.append({
                "left_record_id": left["record_id"],
                "right_record_id": right["record_id"],
                **comparison,
            })
    builder_paths = (
        root / "scripts/build_federated_evidence_report.py",
        root / "app/backend/export_static.py",
        Path(__file__).resolve(),
        root / "app/backend/evidence_record_store.py",
        root / "app/backend/github_evidence.py",
        root / "app/backend/evidence_adapters.py",
        root / "scripts/adapt_berkeley_mml.py",
        root / "scripts/adapt_imported_mml.py",
        root / "scripts/adapt_signaldesk_signal.py",
    )
    builder_sources = []
    for path in builder_paths:
        try:
            digest, _, _ = hash_file_no_follow(path, max_bytes=16 * 1024 * 1024)
            builder_sources.append({
                "path": path.relative_to(root).as_posix(),
                "sha256": digest,
            })
        except (OSError, ValueError):
            raise EvidenceRecordError("federated report builder provenance is incomplete") from None
    core = {
        "schema": "aetherstack.federated-validation-report/1",
        "scan_root": records_dir.relative_to(root).as_posix(),
        "input_manifest": {
            "schema": {
                "path": schema_path.relative_to(root).as_posix() if schema_path.is_relative_to(root) else schema_path.name,
                "sha256": schema_sha256,
            },
            "builder_sources": builder_sources,
            "records": [
                {"path": row["file"], "sha256": row["record_sha256"]}
                for row in rows
            ],
            "import_receipts": [
                {
                    "path": f"data/evidence/federated-imports/{row['record_sha256'][:2]}/sha256-{row['record_sha256']}.provenance.json",
                    "sha256": row["import_receipt_sha256"],
                }
                for row in rows if row.get("import_receipt_sha256")
            ],
            "adapter_receipts": [
                {
                    "path": f"{Path(row['file']).with_suffix('').as_posix()}.adapter-provenance.json",
                    "sha256": row["adapter_lineage_sha256"],
                    "status": row["adapter_lineage_status"],
                }
                for row in rows if row.get("adapter_lineage_sha256")
            ],
            "imported_github_artifacts": [
                {
                    "sha256": item["sha256"],
                    "blob_sha256": item.get("blob_sha256"),
                    "receipt_sha256": item.get("receipt_sha256"),
                    "status": item["status"],
                }
                for item in imported_github_reconciliation["artifacts"] if "sha256" in item
            ],
        },
        "summary": {
            "record_count": len(rows),
            "validated_count": sum(row.get("status") == "validated" for row in rows),
            "invalid_count": sum(row.get("status") == "invalid" for row in rows),
            "source_verified_count": sum(row.get("source_check", {}).get("status") == "verified" for row in rows),
            "imported_count": sum(row.get("import_status") == "validated" for row in rows),
            "draft_count": sum(row.get("review", {}).get("review_status") == "draft_awaiting_meaning_review" for row in rows),
            "claims_allowed_true_count": sum(row.get("review", {}).get("claims_allowed") is True for row in rows),
            "comparison_count": len(comparisons),
            "non_comparable_count": sum(not pair["dimensions_compatible"] for pair in comparisons),
            "decision_review_eligible_count": sum(pair["eligible_for_decision_review"] for pair in comparisons),
            "imported_github_artifact_count": imported_github_reconciliation["summary"]["artifact_count"],
            "imported_github_directly_referenced_count": imported_github_reconciliation["summary"]["directly_referenced_count"],
            "imported_github_unreferenced_count": imported_github_reconciliation["summary"]["unreferenced_count"],
            "imported_github_adapter_linked_count": imported_github_reconciliation["summary"]["adapter_linked_count"],
            "imported_github_invalid_count": imported_github_reconciliation["summary"]["invalid_count"],
            "imported_github_unsafe_entry_count": imported_github_reconciliation["summary"]["unsafe_entry_count"],
            "adapter_lineage_verified_count": sum(row.get("adapter_lineage_status") == "verified" for row in rows),
            "adapter_lineage_invalid_count": sum(row.get("adapter_lineage_status") == "invalid_lineage_receipt" for row in rows),
        },
        "records": rows,
        "pairwise_comparisons": comparisons,
        "imported_github_reconciliation": imported_github_reconciliation,
        "limitations": [
            "A validated schema and verified source hash do not establish that a claim is true or independently reviewed.",
            "Adapter-linked artifacts are validated from local lineage receipts and current source hashes; receipts do not provide an external signature or data-rights authorization.",
            "This report is local and read-only; it does not publish records or authorize production rollout.",
        ],
    }
    canonical_core = json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        **core,
        "content_sha256": hashlib.sha256(canonical_core).hexdigest(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str):
    raise ValueError(f"non-JSON numeric constant: {value}")


def _bound_import_source_check(value: object, record: dict) -> bool:
    if not isinstance(value, dict):
        return False
    if value.get("reference") != record["source"]["uri"]:
        return False
    status = value.get("status")
    if status == "verified":
        return value.get("sha256") == record["source"]["sha256"]
    return status in {"remote_not_rehashed", "unavailable_revision"} and "sha256" not in value
