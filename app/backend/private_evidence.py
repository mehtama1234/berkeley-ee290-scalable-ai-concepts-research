"""Tenant-scoped local storage for private evidence envelopes."""
from __future__ import annotations

import hashlib
import base64
import binascii
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from services.common.private_files import (
    PRIVATE_FILE_MODE, FileTooLargeError, NoFollowFileError, hash_file_no_follow,
    prepare_private_directory, private_file_exists_no_follow, unlink_private_file,
    write_file_once_no_follow,
)
from services.common.strict_json import decode_unique_json

try:
    from .evidence_record_store import (
        EvidenceRecordError,
        _verify_local_github_source,
        validate_evidence_record,
    )
except ImportError:  # Direct app/backend imports used by decision-record test helpers.
    from evidence_record_store import (
        EvidenceRecordError,
        _verify_local_github_source,
        validate_evidence_record,
    )


class PrivateEvidenceError(ValueError):
    """Invalid private evidence request or unsafe local storage path."""


MAX_PRIVATE_EVIDENCE_BYTES = 4 * 1024 * 1024
MAX_PRIVATE_RECEIPT_BYTES = 1024 * 1024
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_BUNDLE_ARTIFACT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MAX_PRIVATE_BUNDLE_ARTIFACTS = 64


def _private_directory(path: Path) -> None:
    try:
        prepare_private_directory(path)
    except (OSError, ValueError) as exc:
        raise PrivateEvidenceError("private evidence directory is unsafe") from exc


def _read_bounded(path: Path, limit: int, label: str) -> bytes:
    try:
        _, _, raw = hash_file_no_follow(
            path, max_bytes=limit, collect_bytes=True, repair_mode=PRIVATE_FILE_MODE,
        )
    except FileTooLargeError as exc:
        raise PrivateEvidenceError(f"{label} exceeds the {limit}-byte limit") from exc
    except (NoFollowFileError, OSError) as exc:
        raise PrivateEvidenceError(f"{label} is unreadable") from exc
    if raw is None:
        raise PrivateEvidenceError(f"{label} is unreadable")
    return raw


def _read_receipt(path: Path) -> dict:
    try:
        receipt = decode_unique_json(
            _read_bounded(path, MAX_PRIVATE_RECEIPT_BYTES, "private evidence receipt").decode("utf-8")
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise PrivateEvidenceError("private evidence receipt is unreadable") from exc
    if not isinstance(receipt, dict):
        raise PrivateEvidenceError("private evidence receipt is unreadable")
    return receipt


def _write_once(path: Path, raw: bytes) -> None:
    try:
        write_file_once_no_follow(path, raw, mode=PRIVATE_FILE_MODE)
    except FileExistsError:
        try:
            existing = _read_bounded(path, len(raw), "private evidence object")
        except PrivateEvidenceError:
            raise PrivateEvidenceError("private evidence content-address collision") from None
        if existing != raw:
            raise PrivateEvidenceError("private evidence content-address collision") from None
        return
    except (OSError, ValueError) as exc:
        raise PrivateEvidenceError("private evidence object could not be written safely") from exc


class PrivateEvidenceStore:
    """Content-addressed files partitioned by a hash of the verified tenant ID."""

    def __init__(self, root: Path, repository_root: Path, schema_path: Path | None = None):
        self.root = Path(root)
        self.repository_root = Path(repository_root).resolve()
        self.schema_path = schema_path or self.repository_root / "vision/schemas/evidence-record-v1.schema.json"

    @staticmethod
    def _tenant_namespace(tenant_id: str) -> str:
        if not isinstance(tenant_id, str) or not tenant_id or len(tenant_id) > 200 or any(ch.isspace() for ch in tenant_id):
            raise PrivateEvidenceError("invalid verified tenant identifier")
        return hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()

    def _tenant_root(self, tenant_id: str) -> Path:
        _private_directory(self.root)
        namespace = self._tenant_namespace(tenant_id)
        path = self.root / namespace
        _private_directory(path)
        return path

    def decision_source_reference(self, tenant_id: str, digest: str, source_root: Path) -> str | None:
        """Return an opaque tenant-scoped reference independent of the storage mount path."""
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            return None
        path = self._tenant_root(tenant_id) / f"sha256-{digest}.json"
        if path.is_symlink() or not path.is_file():
            return None
        if not self.has_validated_record(tenant_id, digest):
            return None
        return f"aetherstack-private://sha256/{digest}"

    def import_record(self, tenant_id: str, raw: bytes, expected_sha256: str) -> dict[str, Any]:
        if not isinstance(raw, bytes) or not raw or len(raw) > MAX_PRIVATE_EVIDENCE_BYTES:
            raise PrivateEvidenceError("private evidence must contain 1 byte to 4 MiB")
        if not isinstance(expected_sha256, str) or not _DIGEST.fullmatch(expected_sha256.lower()):
            raise PrivateEvidenceError("X-AetherStack-Content-SHA256 must be a 64-character hex digest")
        digest = hashlib.sha256(raw).hexdigest()
        if digest != expected_sha256.lower():
            raise PrivateEvidenceError("private evidence bytes do not match the supplied SHA-256")
        try:
            record = validate_evidence_record(raw, schema_path=self.schema_path)
        except EvidenceRecordError as exc:
            raise PrivateEvidenceError(str(exc)) from None
        source_check = _verify_local_github_source(record, self.repository_root)
        if source_check["status"] in {"hash_mismatch", "unsafe_source_path"}:
            raise PrivateEvidenceError(f"source verification failed: {source_check['status']}")

        tenant_root = self._tenant_root(tenant_id)
        object_path = tenant_root / f"sha256-{digest}.json"
        receipt_path = tenant_root / f"sha256-{digest}.receipt.json"
        if (tenant_root / f"sha256-{digest}.deleted.json").exists():
            raise PrivateEvidenceError("this content hash has been deleted and is permanently tombstoned")
        if receipt_path.exists():
            if receipt_path.is_symlink():
                raise PrivateEvidenceError("private evidence receipt cannot be a symlink")
            try:
                prior = _read_receipt(receipt_path)
            except PrivateEvidenceError:
                raise PrivateEvidenceError("existing private evidence receipt is unreadable") from None
            if (
                prior.get("schema") != "aetherstack.private-evidence-receipt/1"
                or prior.get("record_id") != record["record_id"]
                or prior.get("evidence_class") != record["classification"]["evidence_class"]
                or prior.get("record_sha256") != digest
                or prior.get("source_check") != source_check
                or prior.get("review") != record["review"]
            ):
                raise PrivateEvidenceError("existing private evidence receipt conflicts with the record")
            _write_once(object_path, raw)
            return prior
        receipt = {
            "schema": "aetherstack.private-evidence-receipt/1",
            "status": "validated",
            "record_id": record["record_id"],
            "evidence_class": record["classification"]["evidence_class"],
            "record_sha256": digest,
            "source_check": source_check,
            "review": record["review"],
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        receipt_bytes = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode("utf-8")
        _write_once(object_path, raw)
        try:
            _write_once(receipt_path, receipt_bytes)
        except PrivateEvidenceError:
            # Concurrent idempotent imports may each create a different timestamp.
            try:
                prior = _read_receipt(receipt_path)
            except PrivateEvidenceError:
                raise PrivateEvidenceError("concurrent private evidence receipt is unreadable") from None
            if any(prior.get(key) != receipt.get(key) for key in (
                "schema", "status", "record_id", "evidence_class", "record_sha256", "source_check", "review"
            )):
                raise PrivateEvidenceError("concurrent private evidence receipt conflicts with the record") from None
            return prior
        return receipt

    def import_bundle(self, tenant_id: str, raw: bytes, expected_sha256: str) -> dict[str, Any]:
        """Store an opaque, bounded artifact bundle under the verified tenant.

        This only establishes byte integrity and tenant-scoped custody. It does
        not interpret signatures, rights, identity, or authorize evidence use.
        """
        if not isinstance(raw, bytes) or not raw or len(raw) > MAX_PRIVATE_EVIDENCE_BYTES:
            raise PrivateEvidenceError("private evidence bundle must contain 1 byte to 4 MiB")
        if not isinstance(expected_sha256, str) or not _DIGEST.fullmatch(expected_sha256.lower()):
            raise PrivateEvidenceError("X-AetherStack-Content-SHA256 must be a 64-character hex digest")
        upload_sha256 = hashlib.sha256(raw).hexdigest()
        if upload_sha256 != expected_sha256.lower():
            raise PrivateEvidenceError("private evidence bundle does not match the supplied SHA-256")
        try:
            bundle = decode_unique_json(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise PrivateEvidenceError("private evidence bundle JSON is invalid") from exc
        if (not isinstance(bundle, dict) or set(bundle) != {"schema", "artifacts"}
                or bundle.get("schema") != "aetherstack.private-evidence-bundle-upload/1"
                or not isinstance(bundle.get("artifacts"), list)
                or not 1 <= len(bundle["artifacts"]) <= MAX_PRIVATE_BUNDLE_ARTIFACTS):
            raise PrivateEvidenceError("private evidence bundle schema or artifact count is invalid")

        artifacts = []
        names = set()
        decoded_total = 0
        for item in bundle["artifacts"]:
            if not isinstance(item, dict) or set(item) != {"name", "content_base64", "sha256"}:
                raise PrivateEvidenceError("private evidence bundle artifact fields are invalid")
            name, encoded, claimed = item["name"], item["content_base64"], item["sha256"]
            if not isinstance(name, str) or not _BUNDLE_ARTIFACT_NAME.fullmatch(name) or name in names:
                raise PrivateEvidenceError("private evidence bundle artifact name is invalid or duplicated")
            if name in {".", ".."} or not isinstance(encoded, str):
                raise PrivateEvidenceError("private evidence bundle artifact encoding is invalid")
            try:
                content = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError):
                raise PrivateEvidenceError("private evidence bundle artifact encoding is invalid") from None
            if not content or not isinstance(claimed, str) or not _DIGEST.fullmatch(claimed.lower()):
                raise PrivateEvidenceError("private evidence bundle artifact is empty or has an invalid digest")
            observed = hashlib.sha256(content).hexdigest()
            if observed != claimed.lower():
                raise PrivateEvidenceError("private evidence bundle artifact digest mismatch")
            decoded_total += len(content)
            if decoded_total > MAX_PRIVATE_EVIDENCE_BYTES:
                raise PrivateEvidenceError("decoded private evidence bundle exceeds the 4 MiB limit")
            names.add(name)
            artifacts.append({"name": name, "sha256": observed, "size_bytes": len(content), "_content": content})

        public_artifacts = [{key: value for key, value in item.items() if key != "_content"}
                            for item in sorted(artifacts, key=lambda entry: entry["name"])]
        canonical = {"schema": "aetherstack.private-evidence-bundle/1", "artifacts": public_artifacts}
        bundle_digest = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        receipt = {**canonical, "bundle_sha256": bundle_digest, "upload_sha256": upload_sha256,
                   "artifact_count": len(public_artifacts), "decoded_size_bytes": decoded_total,
                   "created_at": datetime.now(timezone.utc).isoformat()}
        tenant_root = self._tenant_root(tenant_id)
        for artifact in artifacts:
            self._write_bundle_object(tenant_root, artifact["sha256"], artifact["_content"])
        index_path = tenant_root / f"sha256-{bundle_digest}.bundle.json"
        index_bytes = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
        if index_path.exists():
            try:
                prior = _read_receipt(index_path)
            except PrivateEvidenceError:
                raise PrivateEvidenceError("existing private evidence bundle index is unreadable") from None
            if any(prior.get(key) != receipt.get(key) for key in ("schema", "artifacts", "bundle_sha256")):
                raise PrivateEvidenceError("private evidence bundle digest collision")
            receipt = prior
        else:
            _write_once(index_path, index_bytes)
        return {key: value for key, value in receipt.items() if key != "created_at"} | {
            "bundle_reference": f"aetherstack-private-bundle://sha256/{bundle_digest}",
            "status": "stored_unverified_bundle", "evidence_use_authorized": False,
            "production_access_granted": False,
        }

    @staticmethod
    def _write_bundle_object(tenant_root: Path, digest: str, content: bytes) -> None:
        if not _DIGEST.fullmatch(digest):
            raise PrivateEvidenceError("private evidence bundle object digest is invalid")
        object_path = tenant_root / f"sha256-{digest}.blob"
        if object_path.exists():
            if object_path.is_symlink() or _read_bounded(object_path, MAX_PRIVATE_EVIDENCE_BYTES, "bundle object") != content:
                raise PrivateEvidenceError("private evidence bundle object conflicts with its digest")
            return
        _write_once(object_path, content)

    def get_bundle(self, tenant_id: str, bundle_sha256: str) -> dict[str, Any] | None:
        if not isinstance(bundle_sha256, str) or not _DIGEST.fullmatch(bundle_sha256):
            return None
        tenant_root = self._tenant_root(tenant_id)
        index_path = tenant_root / f"sha256-{bundle_sha256}.bundle.json"
        try:
            receipt = _read_receipt(index_path)
        except PrivateEvidenceError:
            return None
        if receipt.get("schema") != "aetherstack.private-evidence-bundle/1" or receipt.get("bundle_sha256") != bundle_sha256:
            return None
        entries = receipt.get("artifacts")
        if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_PRIVATE_BUNDLE_ARTIFACTS:
            return None
        names = set()
        canonical = {"schema": "aetherstack.private-evidence-bundle/1", "artifacts": entries}
        observed_bundle_digest = hashlib.sha256(
            json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        if observed_bundle_digest != bundle_sha256 or receipt.get("artifact_count") != len(entries):
            return None
        artifacts = []
        observed_total = 0
        for entry in entries:
            if (not isinstance(entry, dict) or set(entry) != {"name", "sha256", "size_bytes"}
                    or not isinstance(entry.get("name"), str)
                    or not _BUNDLE_ARTIFACT_NAME.fullmatch(entry["name"])
                    or entry["name"] in names):
                return None
            names.add(entry["name"])
            digest = entry.get("sha256")
            if not isinstance(digest, str) or not _DIGEST.fullmatch(digest) or type(entry.get("size_bytes")) is not int:
                return None
            try:
                content = _read_bounded(tenant_root / f"sha256-{digest}.blob", MAX_PRIVATE_EVIDENCE_BYTES, "bundle object")
            except PrivateEvidenceError:
                return None
            if hashlib.sha256(content).hexdigest() != digest or len(content) != entry.get("size_bytes"):
                return None
            observed_total += len(content)
            if observed_total > MAX_PRIVATE_EVIDENCE_BYTES:
                return None
            artifacts.append({"name": entry["name"], "sha256": digest,
                              "content_base64": base64.b64encode(content).decode("ascii")})
        if receipt.get("decoded_size_bytes") != observed_total:
            return None
        return {"schema": "aetherstack.private-evidence-bundle-download/1",
                "bundle_sha256": bundle_sha256,
                "bundle_reference": f"aetherstack-private-bundle://sha256/{bundle_sha256}",
                "artifacts": artifacts,
                "evidence_use_authorized": False, "production_access_granted": False}

    def has_validated_record(self, tenant_id: str, digest: str) -> bool:
        """Confirm source bytes still match an imported schema-validation receipt."""
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            return False
        try:
            tenant_root = self._tenant_root(tenant_id)
            object_path = tenant_root / f"sha256-{digest}.json"
            receipt_path = tenant_root / f"sha256-{digest}.receipt.json"
            if object_path.is_symlink() or receipt_path.is_symlink():
                return False
            raw = self.get_record(tenant_id, digest)
        except (OSError, PrivateEvidenceError):
            return False
        if raw is None or not receipt_path.is_file():
            return False
        try:
            record = validate_evidence_record(raw, schema_path=self.schema_path)
            receipt = _read_receipt(receipt_path)
        except (EvidenceRecordError, OSError, json.JSONDecodeError, ValueError):
            return False
        if not isinstance(receipt, dict):
            return False
        return (
            receipt.get("schema") == "aetherstack.private-evidence-receipt/1"
            and receipt.get("status") == "validated"
            and receipt.get("record_sha256") == digest
            and receipt.get("record_id") == record.get("record_id")
            and receipt.get("evidence_class") == record.get("classification", {}).get("evidence_class")
            and receipt.get("review") == record.get("review")
        )

    def list_records(self, tenant_id: str) -> list[dict[str, Any]]:
        tenant_root = self._tenant_root(tenant_id)
        rows = []
        receipt_paths = sorted(tenant_root.glob("sha256-*.receipt.json"))
        if len(receipt_paths) > 1000:
            raise PrivateEvidenceError("private evidence listing exceeds the 1000-record limit")
        for receipt_path in receipt_paths:
            if receipt_path.is_symlink():
                continue
            try:
                receipt = _read_receipt(receipt_path)
            except PrivateEvidenceError:
                raise PrivateEvidenceError("private evidence receipt is unreadable") from None
            digest = receipt.get("record_sha256")
            if (
                receipt.get("schema") != "aetherstack.private-evidence-receipt/1"
                or receipt.get("status") != "validated"
                or not isinstance(digest, str)
                or not _DIGEST.fullmatch(digest)
                or receipt_path.name != f"sha256-{digest}.receipt.json"
            ):
                raise PrivateEvidenceError("private evidence receipt is invalid")
            raw = self.get_record(tenant_id, digest)
            if raw is None:
                raise PrivateEvidenceError("private evidence object is missing or unsafe")
            try:
                record = validate_evidence_record(raw, schema_path=self.schema_path)
            except EvidenceRecordError:
                raise PrivateEvidenceError("private evidence object is not valid under its receipt") from None
            if (
                receipt.get("record_id") != record.get("record_id")
                or receipt.get("evidence_class") != record.get("classification", {}).get("evidence_class")
                or receipt.get("review") != record.get("review")
            ):
                raise PrivateEvidenceError("private evidence receipt does not match its record")
            rows.append({key: receipt[key] for key in (
                "record_id", "evidence_class", "record_sha256", "source_check", "review", "created_at"
            )})
        return rows

    def get_record(self, tenant_id: str, digest: str) -> bytes | None:
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            return None
        path = self._tenant_root(tenant_id) / f"sha256-{digest}.json"
        if (path.parent / f"sha256-{digest}.deleted.json").exists():
            return None
        if path.is_symlink() or not path.is_file():
            return None
        raw = _read_bounded(path, MAX_PRIVATE_EVIDENCE_BYTES, "private evidence object")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise PrivateEvidenceError("private evidence content hash mismatch")
        return raw

    def delete_record(self, tenant_id: str, digest: str) -> bool:
        """Tombstone then remove private bytes; tombstones prevent later resurrection."""
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            return False
        tenant_root = self._tenant_root(tenant_id)
        tombstone = tenant_root / f"sha256-{digest}.deleted.json"
        if private_file_exists_no_follow(tombstone):
            return False
        object_path = tenant_root / f"sha256-{digest}.json"
        receipt_path = tenant_root / f"sha256-{digest}.receipt.json"
        if not private_file_exists_no_follow(object_path) and not private_file_exists_no_follow(receipt_path):
            return False
        marker = {
            "schema": "aetherstack.private-evidence-tombstone/1",
            "record_sha256": digest,
            "deleted_at": datetime.now(timezone.utc).isoformat(),
        }
        _write_once(tombstone, (json.dumps(marker, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        unlink_private_file(object_path)
        unlink_private_file(receipt_path)
        return True
