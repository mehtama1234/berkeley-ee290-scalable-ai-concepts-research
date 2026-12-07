"""Pluggable WORM Object-Lock checkpoint publishers and KMS/HSM Ed25519 signers.

This module defines fail-closed, zero-extra-dependency (stdlib + cryptography)
custody contracts for publishing immutable audit checkpoints and signing
checkpoint envelopes.

IMPORTANT SECURITY & GOVERNANCE BOUNDARY:
- Local simulated WORM storage (`LocalSimulatedWORMPublisher`) is for
  deterministic local/CI testing only and provides NO external durability,
  NO independent latest-head assurance, and NO administrator-resistant
  anti-rollback guarantee.
- The S3 Object-Lock contract adapter (`S3ObjectLockPublisher`) enforces
  client-side header, checksum, conditional-create, and COMPLIANCE mode
  invariants, but STILL keeps `external_durability_verified`,
  `independent_latest_head_assurance`, and `anti_rollback_verified` set to
  `False` unless an externally signed bucket-policy/retention attestation is
  independently verified.
- Signer adapters (`LocalEd25519Signer`, `ExternalKMSSignerAdapter`) verify
  Ed25519 key-ID pins and signature round-trips, while keeping
  `signer_origin_independently_authenticated` set to `False` until
  owner-reviewed trust-root provenance exists.
"""
from __future__ import annotations

import abc
import base64
import fcntl
import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

MAX_PAYLOAD_BYTES = 16 * 1024 * 1024
MAX_HEAD_BYTES = 64 * 1024
DEFAULT_ENVELOPE_DOMAIN = b"aetherstack-audit-custody-envelope-v1\0"

TENANT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
REGION_RE = re.compile(r"^[a-z]{2}(?:-[a-z]+)+-\d+$")
VALID_OBJECT_LOCK_MODES = frozenset({"COMPLIANCE", "GOVERNANCE"})

FALSE_GATE_NAMES = (
    "external_durability_verified",
    "independent_latest_head_assurance",
    "anti_rollback_verified",
    "independent_custody_verified",
    "signer_origin_independently_authenticated",
    "audit_retention_gate_satisfied",
    "held_out_verified",
    "data_rights_verified",
    "production_access_granted",
    "deployment_triggered",
)


class CustodyAdapterError(Exception):
    """Base error for custody adapter contract violations."""


class MonotonicSequenceError(CustodyAdapterError):
    """Raised on sequence rollback, non-1 initial sequence, or skipped sequence."""


class ImmutableOverwriteError(CustodyAdapterError):
    """Raised when attempting to overwrite or mutate an existing sequence."""


class ComplianceModeError(CustodyAdapterError):
    """Raised when S3 Object-Lock compliance or required headers fail closed."""


class CustodyTransportError(CustodyAdapterError):
    """Raised when an injected storage or KMS transport fails."""


class KeyPinMismatchError(CustodyAdapterError):
    """Raised when a signer public key does not match its pinned key ID."""


class SignatureVerificationError(CustodyAdapterError):
    """Raised when an Ed25519 signature fails verification."""


def _canonical_json_bytes(obj: Mapping[str, Any]) -> bytes:
    return (
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    ).encode("utf-8")


def _canonical_sha256(obj: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical_json_bytes(obj)).hexdigest()


def _validate_tenant_id(tenant_id: str) -> str:
    if (
        not isinstance(tenant_id, str)
        or not TENANT_ID_RE.fullmatch(tenant_id)
        or ".." in tenant_id
    ):
        raise ValueError("custody_tenant_id_invalid")
    return tenant_id


def _validate_bundle_digest(bundle_digest: str) -> str:
    if not isinstance(bundle_digest, str) or not SHA256_RE.fullmatch(bundle_digest):
        raise ValueError("custody_bundle_digest_invalid")
    return bundle_digest


def _validate_sequence(sequence: int) -> int:
    if type(sequence) is not int or sequence < 1:
        raise MonotonicSequenceError("custody_sequence_must_be_positive_int")
    return sequence


def _validate_payload(payload_bytes: bytes) -> tuple[bytes, str]:
    if not isinstance(payload_bytes, bytes) or not payload_bytes:
        raise ValueError("custody_payload_must_be_non_empty_bytes")
    if len(payload_bytes) > MAX_PAYLOAD_BYTES:
        raise ValueError("custody_payload_too_large")
    return payload_bytes, hashlib.sha256(payload_bytes).hexdigest()


def _normalize_utc(value: datetime | str, field: str) -> tuple[datetime, str]:
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            raise ValueError(f"custody_{field}_timezone_required")
        dt = value.astimezone(timezone.utc)
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(f"custody_{field}_invalid") from None
        if parsed.utcoffset() is None:
            raise ValueError(f"custody_{field}_timezone_required")
        dt = parsed.astimezone(timezone.utc)
    else:
        raise ValueError(f"custody_{field}_invalid")
    iso = dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return dt, iso


def _assert_all_false_gates(obj: Any) -> None:
    for gate in FALSE_GATE_NAMES:
        if hasattr(obj, gate) and getattr(obj, gate) is not False:
            raise ValueError(f"custody_gate_must_remain_false:{gate}")


def _false_gates_dict() -> dict[str, bool]:
    return {gate: False for gate in FALSE_GATE_NAMES}


@dataclass(frozen=True)
class HeadPointer:
    """Latest published checkpoint pointer for a (tenant_id, bundle_digest) stream."""

    tenant_id: str
    bundle_digest: str
    sequence: int
    payload_sha256: str
    object_identity: str
    retention_until_utc: str
    published_at_utc: str
    custody_mode: str
    etag: str | None = None
    external_durability_verified: bool = False
    independent_latest_head_assurance: bool = False
    anti_rollback_verified: bool = False
    independent_custody_verified: bool = False
    audit_retention_gate_satisfied: bool = False
    held_out_verified: bool = False
    data_rights_verified: bool = False
    production_access_granted: bool = False
    deployment_triggered: bool = False

    def __post_init__(self) -> None:
        _validate_tenant_id(self.tenant_id)
        _validate_bundle_digest(self.bundle_digest)
        _validate_sequence(self.sequence)
        if not SHA256_RE.fullmatch(self.payload_sha256):
            raise ValueError("custody_head_payload_sha256_invalid")
        _assert_all_false_gates(self)

    def gates(self) -> dict[str, bool]:
        return _false_gates_dict()

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "bundle_digest": self.bundle_digest,
            "sequence": self.sequence,
            "payload_sha256": self.payload_sha256,
            "object_identity": self.object_identity,
            "retention_until_utc": self.retention_until_utc,
            "published_at_utc": self.published_at_utc,
            "custody_mode": self.custody_mode,
            "etag": self.etag,
            **_false_gates_dict(),
        }


@dataclass(frozen=True)
class PublishReceipt:
    """Immutable receipt returned by a CheckpointPublisher."""

    tenant_id: str
    bundle_digest: str
    sequence: int
    payload_sha256: str
    payload_size_bytes: int
    object_identity: str
    retention_until_utc: str
    published_at_utc: str
    idempotent_replay: bool
    custody_mode: str
    receipt_sha256: str
    etag: str | None = None
    version_id: str | None = None
    object_lock_mode: str | None = None
    external_durability_verified: bool = False
    independent_latest_head_assurance: bool = False
    anti_rollback_verified: bool = False
    independent_custody_verified: bool = False
    signer_origin_independently_authenticated: bool = False
    audit_retention_gate_satisfied: bool = False
    held_out_verified: bool = False
    data_rights_verified: bool = False
    production_access_granted: bool = False
    deployment_triggered: bool = False

    def __post_init__(self) -> None:
        _validate_tenant_id(self.tenant_id)
        _validate_bundle_digest(self.bundle_digest)
        _validate_sequence(self.sequence)
        if not SHA256_RE.fullmatch(self.payload_sha256):
            raise ValueError("custody_receipt_payload_sha256_invalid")
        if not SHA256_RE.fullmatch(self.receipt_sha256):
            raise ValueError("custody_receipt_sha256_invalid")
        _assert_all_false_gates(self)

    def gates(self) -> dict[str, bool]:
        return _false_gates_dict()

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "bundle_digest": self.bundle_digest,
            "sequence": self.sequence,
            "payload_sha256": self.payload_sha256,
            "payload_size_bytes": self.payload_size_bytes,
            "object_identity": self.object_identity,
            "retention_until_utc": self.retention_until_utc,
            "published_at_utc": self.published_at_utc,
            "idempotent_replay": self.idempotent_replay,
            "custody_mode": self.custody_mode,
            "receipt_sha256": self.receipt_sha256,
            "etag": self.etag,
            "version_id": self.version_id,
            "object_lock_mode": self.object_lock_mode,
            **_false_gates_dict(),
        }


def _make_receipt(
    *,
    tenant_id: str,
    bundle_digest: str,
    sequence: int,
    payload_sha256: str,
    payload_size_bytes: int,
    object_identity: str,
    retention_until_utc: str,
    published_at_utc: str,
    idempotent_replay: bool,
    custody_mode: str,
    etag: str | None = None,
    version_id: str | None = None,
    object_lock_mode: str | None = None,
) -> PublishReceipt:
    body = {
        "tenant_id": tenant_id,
        "bundle_digest": bundle_digest,
        "sequence": sequence,
        "payload_sha256": payload_sha256,
        "payload_size_bytes": payload_size_bytes,
        "object_identity": object_identity,
        "retention_until_utc": retention_until_utc,
        "published_at_utc": published_at_utc,
        "idempotent_replay": idempotent_replay,
        "custody_mode": custody_mode,
        "etag": etag,
        "version_id": version_id,
        "object_lock_mode": object_lock_mode,
    }
    return PublishReceipt(
        **body,
        receipt_sha256=_canonical_sha256(body),
    )


@runtime_checkable
class CheckpointPublisher(Protocol):
    """Pluggable WORM checkpoint publisher contract."""

    def publish_checkpoint(
        self,
        tenant_id: str,
        bundle_digest: str,
        sequence: int,
        payload_bytes: bytes,
        retention_until_utc: datetime | str,
    ) -> PublishReceipt: ...

    def get_latest_head(
        self,
        tenant_id: str,
        bundle_digest: str,
    ) -> HeadPointer | None: ...


class BaseCheckpointPublisher(abc.ABC):
    """Abstract base enforcing shared monotonic sequence and validation rules."""

    custody_mode: str

    def __init__(self, *, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _now_utc(self) -> tuple[datetime, str]:
        return _normalize_utc(self._clock(), "clock")

    def _validate_publish_inputs(
        self,
        tenant_id: str,
        bundle_digest: str,
        sequence: int,
        payload_bytes: bytes,
        retention_until_utc: datetime | str,
    ) -> tuple[str, str, int, bytes, str, str, str]:
        tid = _validate_tenant_id(tenant_id)
        bdig = _validate_bundle_digest(bundle_digest)
        seq = _validate_sequence(sequence)
        payload, payload_sha256 = _validate_payload(payload_bytes)
        now_dt, now_iso = self._now_utc()
        ret_dt, ret_iso = _normalize_utc(retention_until_utc, "retention_until_utc")
        if ret_dt <= now_dt:
            raise ValueError("custody_retention_until_must_be_in_future")
        return tid, bdig, seq, payload, payload_sha256, ret_iso, now_iso

    @staticmethod
    def _check_monotonic_transition(
        head: HeadPointer | None,
        sequence: int,
        payload_sha256: str,
    ) -> bool:
        """Return True if this is an idempotent replay, False if a valid new publish.

        Raises MonotonicSequenceError on rollback or skipped sequence, and
        ImmutableOverwriteError on mutated payload at the existing sequence.
        """
        if head is None:
            if sequence != 1:
                raise MonotonicSequenceError(
                    f"initial_sequence_must_be_1_got_{sequence}"
                )
            return False
        if sequence < head.sequence:
            raise MonotonicSequenceError(
                f"sequence_rollback_rejected:{sequence}<{head.sequence}"
            )
        if sequence == head.sequence:
            if head.payload_sha256 == payload_sha256:
                return True
            raise ImmutableOverwriteError(
                f"conflicting_payload_at_sequence_{sequence}"
            )
        if sequence > head.sequence + 1:
            raise MonotonicSequenceError(
                f"sequence_gap_rejected:{sequence}!={head.sequence + 1}"
            )
        return False

    @abc.abstractmethod
    def publish_checkpoint(
        self,
        tenant_id: str,
        bundle_digest: str,
        sequence: int,
        payload_bytes: bytes,
        retention_until_utc: datetime | str,
    ) -> PublishReceipt: ...

    @abc.abstractmethod
    def get_latest_head(
        self,
        tenant_id: str,
        bundle_digest: str,
    ) -> HeadPointer | None: ...


class LocalSimulatedWORMPublisher(BaseCheckpointPublisher):
    """Deterministic local/CI WORM simulator using atomic temp-files + 0o444 + head index.

    WARNING: Local filesystem chmod(0o444) is NOT administrator-resistant and
    provides NO external durability. All external assurance gates remain False.
    """

    custody_mode = "local_simulated_worm"

    def __init__(
        self,
        root_dir: Path | str,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(clock=clock)
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root_dir(self) -> Path:
        return self._root

    def _bundle_dir(self, tenant_id: str, bundle_digest: str) -> Path:
        tid = _validate_tenant_id(tenant_id)
        bdig = _validate_bundle_digest(bundle_digest)
        candidate = (self._root / tid / bdig).resolve()
        if self._root not in candidate.parents:
            raise ValueError("custody_path_traversal_rejected")
        return candidate

    @staticmethod
    def _object_path(bundle_dir: Path, sequence: int) -> Path:
        return bundle_dir / f"seq_{sequence:012d}.bin"

    @staticmethod
    def _head_path(bundle_dir: Path) -> Path:
        return bundle_dir / "head.json"

    @staticmethod
    def _lock_path(bundle_dir: Path) -> Path:
        return bundle_dir / ".lock"

    def _read_head_unlocked(self, bundle_dir: Path) -> HeadPointer | None:
        head_path = self._head_path(bundle_dir)
        if not head_path.exists():
            return None
        raw = head_path.read_bytes()
        if len(raw) > MAX_HEAD_BYTES:
            raise ValueError("custody_head_index_too_large")
        data = json.loads(raw.decode("utf-8"))
        return HeadPointer(
            tenant_id=data["tenant_id"],
            bundle_digest=data["bundle_digest"],
            sequence=data["sequence"],
            payload_sha256=data["payload_sha256"],
            object_identity=data["object_identity"],
            retention_until_utc=data["retention_until_utc"],
            published_at_utc=data["published_at_utc"],
            custody_mode=self.custody_mode,
        )

    @staticmethod
    def _atomic_create_readonly(target_path: Path, payload_bytes: bytes) -> None:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp_worm_", dir=str(target_path.parent)
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_path, 0o444)
            try:
                os.link(tmp_path, target_path)
            except FileExistsError:
                existing_sha = hashlib.sha256(target_path.read_bytes()).hexdigest()
                new_sha = hashlib.sha256(payload_bytes).hexdigest()
                if existing_sha != new_sha:
                    raise ImmutableOverwriteError(
                        "local_worm_object_already_exists_with_different_bytes"
                    ) from None
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    @staticmethod
    def _atomic_write_head(head_path: Path, head: HeadPointer) -> None:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp_head_", dir=str(head_path.parent)
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(_canonical_json_bytes(head.to_dict()))
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, head_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    def get_latest_head(
        self,
        tenant_id: str,
        bundle_digest: str,
    ) -> HeadPointer | None:
        bundle_dir = self._bundle_dir(tenant_id, bundle_digest)
        if not bundle_dir.exists():
            return None
        lock_file = self._lock_path(bundle_dir)
        with open(lock_file, "a+", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_SH)
            try:
                return self._read_head_unlocked(bundle_dir)
            finally:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)

    def read_checkpoint(
        self,
        tenant_id: str,
        bundle_digest: str,
        sequence: int,
    ) -> bytes:
        seq = _validate_sequence(sequence)
        bundle_dir = self._bundle_dir(tenant_id, bundle_digest)
        obj_path = self._object_path(bundle_dir, seq)
        if not obj_path.is_file():
            raise FileNotFoundError(f"checkpoint_not_found:seq_{seq}")
        return obj_path.read_bytes()

    def publish_checkpoint(
        self,
        tenant_id: str,
        bundle_digest: str,
        sequence: int,
        payload_bytes: bytes,
        retention_until_utc: datetime | str,
    ) -> PublishReceipt:
        tid, bdig, seq, payload, payload_sha256, ret_iso, now_iso = (
            self._validate_publish_inputs(
                tenant_id, bundle_digest, sequence, payload_bytes, retention_until_utc
            )
        )
        bundle_dir = self._bundle_dir(tid, bdig)
        bundle_dir.mkdir(parents=True, exist_ok=True)
        lock_file = self._lock_path(bundle_dir)
        with open(lock_file, "a+", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            try:
                head = self._read_head_unlocked(bundle_dir)
                is_replay = self._check_monotonic_transition(head, seq, payload_sha256)
                obj_path = self._object_path(bundle_dir, seq)
                rel_identity = f"local-worm://{tid}/{bdig}/{obj_path.name}"
                if is_replay:
                    assert head is not None
                    if not obj_path.is_file():
                        raise ImmutableOverwriteError(
                            "local_worm_replay_object_missing"
                        )
                    if hashlib.sha256(obj_path.read_bytes()).hexdigest() != payload_sha256:
                        raise ImmutableOverwriteError(
                            "local_worm_replay_bytes_corrupted"
                        )
                    return _make_receipt(
                        tenant_id=tid,
                        bundle_digest=bdig,
                        sequence=seq,
                        payload_sha256=payload_sha256,
                        payload_size_bytes=len(payload),
                        object_identity=head.object_identity,
                        retention_until_utc=head.retention_until_utc,
                        published_at_utc=head.published_at_utc,
                        idempotent_replay=True,
                        custody_mode=self.custody_mode,
                    )

                self._atomic_create_readonly(obj_path, payload)
                new_head = HeadPointer(
                    tenant_id=tid,
                    bundle_digest=bdig,
                    sequence=seq,
                    payload_sha256=payload_sha256,
                    object_identity=rel_identity,
                    retention_until_utc=ret_iso,
                    published_at_utc=now_iso,
                    custody_mode=self.custody_mode,
                )
                self._atomic_write_head(self._head_path(bundle_dir), new_head)
                return _make_receipt(
                    tenant_id=tid,
                    bundle_digest=bdig,
                    sequence=seq,
                    payload_sha256=payload_sha256,
                    payload_size_bytes=len(payload),
                    object_identity=rel_identity,
                    retention_until_utc=ret_iso,
                    published_at_utc=now_iso,
                    idempotent_replay=False,
                    custody_mode=self.custody_mode,
                )
            finally:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


@dataclass(frozen=True)
class S3Request:
    """Minimal transport-neutral S3 request envelope for injectable transports."""

    operation: str
    bucket: str
    key: str
    region: str
    headers: dict[str, str]
    body: bytes = b""


@dataclass(frozen=True)
class S3Response:
    """Minimal transport-neutral S3 response envelope."""

    status_code: int
    headers: dict[str, str]
    body: bytes = b""
    etag: str | None = None
    version_id: str | None = None


S3TransportCallable = Callable[[S3Request], S3Response]


def validate_s3_object_lock_headers(
    headers: Mapping[str, str],
    *,
    strict_compliance: bool = True,
) -> None:
    """Fail closed if required S3 Object-Lock or integrity headers are missing/weak."""
    lowered = {k.lower(): v for k, v in headers.items()}
    mode = lowered.get("x-amz-object-lock-mode")
    if mode not in VALID_OBJECT_LOCK_MODES:
        raise ComplianceModeError("s3_object_lock_mode_missing_or_invalid")
    if strict_compliance and mode != "COMPLIANCE":
        raise ComplianceModeError(
            f"s3_object_lock_strict_compliance_required_got_{mode}"
        )
    retain_until = lowered.get("x-amz-object-lock-retain-until-date", "").strip()
    if not retain_until:
        raise ComplianceModeError("s3_object_lock_retain_until_date_missing")
    _normalize_utc(retain_until, "x_amz_object_lock_retain_until_date")

    content_md5 = lowered.get("content-md5", "").strip()
    checksum_sha256 = lowered.get("x-amz-checksum-sha256", "").strip()
    if not content_md5 or not checksum_sha256:
        raise ComplianceModeError("s3_integrity_checksum_headers_required")


class S3ObjectLockPublisher(BaseCheckpointPublisher):
    """S3 Object-Lock contract adapter with injectable offline-testable transport.

    Enforces COMPLIANCE mode (in strict mode), Content-MD5 + x-amz-checksum-sha256,
    x-amz-object-lock-retain-until-date, and conditional create-only (`If-None-Match: *`).

    Even on HTTP 200, `external_durability_verified`, `anti_rollback_verified`, and
    `independent_latest_head_assurance` remain `False` unless an externally signed
    bucket-policy/retention attestation is independently verified out-of-band.
    """

    custody_mode = "s3_object_lock_contract"

    def __init__(
        self,
        *,
        bucket: str,
        transport: S3TransportCallable,
        prefix: str = "audit-checkpoints",
        region: str = "us-east-1",
        object_lock_mode: str = "COMPLIANCE",
        strict_compliance: bool = True,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(clock=clock)
        if not isinstance(bucket, str) or not BUCKET_RE.fullmatch(bucket):
            raise ValueError("s3_bucket_name_invalid")
        if not isinstance(region, str) or not REGION_RE.fullmatch(region):
            raise ValueError("s3_region_invalid")
        if not callable(transport):
            raise ValueError("s3_transport_must_be_callable")
        if object_lock_mode not in VALID_OBJECT_LOCK_MODES:
            raise ComplianceModeError("s3_object_lock_mode_invalid")
        if strict_compliance and object_lock_mode != "COMPLIANCE":
            raise ComplianceModeError(
                f"s3_strict_mode_requires_COMPLIANCE_got_{object_lock_mode}"
            )
        clean_prefix = prefix.strip("/")
        if ".." in clean_prefix.split("/"):
            raise ValueError("s3_prefix_invalid")

        self.bucket = bucket
        self.prefix = clean_prefix
        self.region = region
        self.object_lock_mode = object_lock_mode
        self.strict_compliance = strict_compliance
        self._transport = transport

    def _object_key(self, tenant_id: str, bundle_digest: str, sequence: int) -> str:
        base = f"{tenant_id}/{bundle_digest}/seq_{sequence:012d}.bin"
        return f"{self.prefix}/{base}" if self.prefix else base

    def _head_key(self, tenant_id: str, bundle_digest: str) -> str:
        base = f"{tenant_id}/{bundle_digest}/head.json"
        return f"{self.prefix}/{base}" if self.prefix else base

    def get_latest_head(
        self,
        tenant_id: str,
        bundle_digest: str,
    ) -> HeadPointer | None:
        tid = _validate_tenant_id(tenant_id)
        bdig = _validate_bundle_digest(bundle_digest)
        req = S3Request(
            operation="GetObject",
            bucket=self.bucket,
            key=self._head_key(tid, bdig),
            region=self.region,
            headers={},
        )
        resp = self._transport(req)
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise CustodyTransportError(f"s3_get_head_failed_status_{resp.status_code}")
        if len(resp.body) > MAX_HEAD_BYTES:
            raise ValueError("s3_head_index_too_large")
        data = json.loads(resp.body.decode("utf-8"))
        return HeadPointer(
            tenant_id=data["tenant_id"],
            bundle_digest=data["bundle_digest"],
            sequence=data["sequence"],
            payload_sha256=data["payload_sha256"],
            object_identity=data["object_identity"],
            retention_until_utc=data["retention_until_utc"],
            published_at_utc=data["published_at_utc"],
            custody_mode=self.custody_mode,
            etag=resp.etag or resp.headers.get("ETag"),
        )

    def publish_checkpoint(
        self,
        tenant_id: str,
        bundle_digest: str,
        sequence: int,
        payload_bytes: bytes,
        retention_until_utc: datetime | str,
    ) -> PublishReceipt:
        if self.strict_compliance and self.object_lock_mode != "COMPLIANCE":
            raise ComplianceModeError("s3_strict_mode_requires_COMPLIANCE")

        tid, bdig, seq, payload, payload_sha256, ret_iso, now_iso = (
            self._validate_publish_inputs(
                tenant_id, bundle_digest, sequence, payload_bytes, retention_until_utc
            )
        )
        head = self.get_latest_head(tid, bdig)
        is_replay = self._check_monotonic_transition(head, seq, payload_sha256)
        if is_replay:
            assert head is not None
            return _make_receipt(
                tenant_id=tid,
                bundle_digest=bdig,
                sequence=seq,
                payload_sha256=payload_sha256,
                payload_size_bytes=len(payload),
                object_identity=head.object_identity,
                retention_until_utc=head.retention_until_utc,
                published_at_utc=head.published_at_utc,
                idempotent_replay=True,
                custody_mode=self.custody_mode,
                etag=head.etag,
                object_lock_mode=self.object_lock_mode,
            )

        content_md5 = base64.b64encode(hashlib.md5(payload).digest()).decode("ascii")
        checksum_sha256 = base64.b64encode(hashlib.sha256(payload).digest()).decode(
            "ascii"
        )
        obj_key = self._object_key(tid, bdig, seq)
        headers = {
            "Content-MD5": content_md5,
            "x-amz-checksum-sha256": checksum_sha256,
            "x-amz-object-lock-mode": self.object_lock_mode,
            "x-amz-object-lock-retain-until-date": ret_iso,
            "If-None-Match": "*",
        }
        validate_s3_object_lock_headers(
            headers, strict_compliance=self.strict_compliance
        )

        put_req = S3Request(
            operation="PutObject",
            bucket=self.bucket,
            key=obj_key,
            region=self.region,
            headers=headers,
            body=payload,
        )
        put_resp = self._transport(put_req)
        if put_resp.status_code in {409, 412}:
            raise ImmutableOverwriteError(
                f"s3_conditional_create_conflict_status_{put_resp.status_code}"
            )
        if put_resp.status_code not in {200, 201}:
            raise CustodyTransportError(
                f"s3_put_object_failed_status_{put_resp.status_code}"
            )

        resp_headers_lower = {k.lower(): v for k, v in put_resp.headers.items()}
        echoed_mode = resp_headers_lower.get("x-amz-object-lock-mode")
        if echoed_mode is not None and echoed_mode != self.object_lock_mode:
            raise ComplianceModeError(
                f"s3_response_lock_mode_mismatch:{echoed_mode}!={self.object_lock_mode}"
            )
        echoed_sha = resp_headers_lower.get("x-amz-checksum-sha256")
        if echoed_sha is not None and echoed_sha != checksum_sha256:
            raise CustodyTransportError("s3_response_checksum_sha256_mismatch")

        object_identity = f"s3://{self.bucket}/{obj_key}"
        etag = put_resp.etag or put_resp.headers.get("ETag")
        new_head = HeadPointer(
            tenant_id=tid,
            bundle_digest=bdig,
            sequence=seq,
            payload_sha256=payload_sha256,
            object_identity=object_identity,
            retention_until_utc=ret_iso,
            published_at_utc=now_iso,
            custody_mode=self.custody_mode,
            etag=etag,
        )
        head_body = _canonical_json_bytes(new_head.to_dict())
        head_headers = {
            "Content-MD5": base64.b64encode(hashlib.md5(head_body).digest()).decode(
                "ascii"
            ),
            "x-amz-checksum-sha256": base64.b64encode(
                hashlib.sha256(head_body).digest()
            ).decode("ascii"),
        }
        if head is None:
            head_headers["If-None-Match"] = "*"
        elif head.etag is not None:
            head_headers["If-Match"] = head.etag

        head_req = S3Request(
            operation="PutObject",
            bucket=self.bucket,
            key=self._head_key(tid, bdig),
            region=self.region,
            headers=head_headers,
            body=head_body,
        )
        head_resp = self._transport(head_req)
        if head_resp.status_code in {409, 412}:
            raise ImmutableOverwriteError(
                f"s3_head_cas_conflict_status_{head_resp.status_code}"
            )
        if head_resp.status_code not in {200, 201}:
            raise CustodyTransportError(
                f"s3_put_head_failed_status_{head_resp.status_code}"
            )

        return _make_receipt(
            tenant_id=tid,
            bundle_digest=bdig,
            sequence=seq,
            payload_sha256=payload_sha256,
            payload_size_bytes=len(payload),
            object_identity=object_identity,
            retention_until_utc=ret_iso,
            published_at_utc=now_iso,
            idempotent_replay=False,
            custody_mode=self.custody_mode,
            etag=etag,
            version_id=put_resp.version_id or put_resp.headers.get("x-amz-version-id"),
            object_lock_mode=self.object_lock_mode,
        )


def _ed25519_key_id(public_key: Ed25519PublicKey) -> str:
    spki_der = public_key.public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return hashlib.sha256(spki_der).hexdigest()


def _ed25519_public_pem(public_key: Ed25519PublicKey) -> bytes:
    return public_key.public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _load_ed25519_public_key(raw: bytes) -> Ed25519PublicKey:
    if not isinstance(raw, bytes) or not raw:
        raise ValueError("ed25519_public_key_bytes_empty")
    try:
        if raw.lstrip().startswith(b"-----BEGIN "):
            pub = serialization.load_pem_public_key(raw)
        else:
            pub = serialization.load_der_public_key(raw)
    except Exception as exc:
        raise ValueError("ed25519_public_key_parse_failed") from exc
    if not isinstance(pub, Ed25519PublicKey):
        raise ValueError("ed25519_public_key_algorithm_required")
    return pub


@dataclass(frozen=True)
class SignedEnvelope:
    """Domain-separated Ed25519 envelope signature with pinned key metadata."""

    algorithm: str
    key_id: str
    public_key_sha256: str
    domain: str
    payload_sha256: str
    signature_base64: str
    signer_mode: str
    kms_key_ref: str | None = None
    signer_origin_independently_authenticated: bool = False
    external_durability_verified: bool = False
    independent_latest_head_assurance: bool = False
    anti_rollback_verified: bool = False
    independent_custody_verified: bool = False
    audit_retention_gate_satisfied: bool = False
    held_out_verified: bool = False
    data_rights_verified: bool = False
    production_access_granted: bool = False
    deployment_triggered: bool = False

    def __post_init__(self) -> None:
        if self.algorithm != "Ed25519":
            raise ValueError("envelope_algorithm_must_be_Ed25519")
        if not SHA256_RE.fullmatch(self.key_id):
            raise ValueError("envelope_key_id_invalid")
        if not SHA256_RE.fullmatch(self.public_key_sha256):
            raise ValueError("envelope_public_key_sha256_invalid")
        if not SHA256_RE.fullmatch(self.payload_sha256):
            raise ValueError("envelope_payload_sha256_invalid")
        _assert_all_false_gates(self)

    def gates(self) -> dict[str, bool]:
        return _false_gates_dict()

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "key_id": self.key_id,
            "public_key_sha256": self.public_key_sha256,
            "domain": self.domain,
            "payload_sha256": self.payload_sha256,
            "signature_base64": self.signature_base64,
            "signer_mode": self.signer_mode,
            "kms_key_ref": self.kms_key_ref,
            **_false_gates_dict(),
        }


@runtime_checkable
class EnvelopeSigner(Protocol):
    """Pluggable Ed25519 envelope signer contract."""

    @property
    def key_id(self) -> str: ...

    @property
    def signer_mode(self) -> str: ...

    @property
    def signer_origin_independently_authenticated(self) -> bool: ...

    def public_key_pem(self) -> bytes: ...

    def sign_envelope(
        self,
        payload_bytes: bytes,
        *,
        domain: bytes = DEFAULT_ENVELOPE_DOMAIN,
    ) -> SignedEnvelope: ...

    def verify_envelope(
        self,
        payload_bytes: bytes,
        envelope: SignedEnvelope,
        *,
        domain: bytes = DEFAULT_ENVELOPE_DOMAIN,
    ) -> bool: ...


def _signing_input(payload_bytes: bytes, domain: bytes) -> tuple[str, bytes]:
    if not isinstance(payload_bytes, bytes) or not payload_bytes:
        raise ValueError("envelope_payload_must_be_non_empty_bytes")
    if not isinstance(domain, bytes) or not domain:
        raise ValueError("envelope_domain_must_be_non_empty_bytes")
    payload_sha256 = hashlib.sha256(payload_bytes).hexdigest()
    return payload_sha256, domain + payload_sha256.encode("ascii")


def verify_signed_envelope(
    payload_bytes: bytes,
    envelope: SignedEnvelope,
    public_key: Ed25519PublicKey,
    *,
    expected_key_id: str | None = None,
    domain: bytes = DEFAULT_ENVELOPE_DOMAIN,
) -> bool:
    """Verify a SignedEnvelope against an Ed25519 public key and optional key-ID pin."""
    actual_key_id = _ed25519_key_id(public_key)
    if expected_key_id is not None and actual_key_id != expected_key_id:
        raise KeyPinMismatchError("envelope_expected_key_id_mismatch")
    if envelope.key_id != actual_key_id:
        raise KeyPinMismatchError("envelope_signer_key_id_mismatch")

    payload_sha256, message = _signing_input(payload_bytes, domain)
    if envelope.payload_sha256 != payload_sha256:
        raise SignatureVerificationError("envelope_payload_digest_mismatch")
    if envelope.domain != domain.decode("ascii"):
        raise SignatureVerificationError("envelope_domain_mismatch")

    try:
        sig_bytes = base64.b64decode(envelope.signature_base64, validate=True)
        public_key.verify(sig_bytes, message)
    except (InvalidSignature, ValueError) as exc:
        raise SignatureVerificationError("envelope_signature_invalid") from exc
    return True


class LocalEd25519Signer:
    """Local in-process Ed25519 signer wrapping cryptography's Ed25519PrivateKey.

    Always reports `signer_origin_independently_authenticated = False`.
    """

    signer_mode = "local_ed25519"
    signer_origin_independently_authenticated = False

    def __init__(self, private_key: Ed25519PrivateKey) -> None:
        if not isinstance(private_key, Ed25519PrivateKey):
            raise ValueError("local_signer_requires_ed25519_private_key")
        self._private_key = private_key
        self._public_key = private_key.public_key()
        self._key_id = _ed25519_key_id(self._public_key)
        self._public_pem = _ed25519_public_pem(self._public_key)

    @classmethod
    def generate(cls) -> LocalEd25519Signer:
        return cls(Ed25519PrivateKey.generate())

    @classmethod
    def from_pem(
        cls, pem_bytes: bytes, *, password: bytes | None = None
    ) -> LocalEd25519Signer:
        key = serialization.load_pem_private_key(pem_bytes, password=password)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("local_signer_requires_ed25519_private_key")
        return cls(key)

    @property
    def key_id(self) -> str:
        return self._key_id

    def public_key_pem(self) -> bytes:
        return self._public_pem

    def sign_envelope(
        self,
        payload_bytes: bytes,
        *,
        domain: bytes = DEFAULT_ENVELOPE_DOMAIN,
    ) -> SignedEnvelope:
        payload_sha256, message = _signing_input(payload_bytes, domain)
        signature = self._private_key.sign(message)
        envelope = SignedEnvelope(
            algorithm="Ed25519",
            key_id=self._key_id,
            public_key_sha256=hashlib.sha256(self._public_pem).hexdigest(),
            domain=domain.decode("ascii"),
            payload_sha256=payload_sha256,
            signature_base64=base64.b64encode(signature).decode("ascii"),
            signer_mode=self.signer_mode,
        )
        self.verify_envelope(payload_bytes, envelope, domain=domain)
        return envelope

    def verify_envelope(
        self,
        payload_bytes: bytes,
        envelope: SignedEnvelope,
        *,
        domain: bytes = DEFAULT_ENVELOPE_DOMAIN,
    ) -> bool:
        return verify_signed_envelope(
            payload_bytes,
            envelope,
            self._public_key,
            expected_key_id=self._key_id,
            domain=domain,
        )


KMSSignCallable = Callable[[str, bytes], bytes]
KMSGetPublicKeyCallable = Callable[[str], bytes]


class ExternalKMSSignerAdapter:
    """Injectable KMS/HSM Ed25519 signer contract (AWS KMS / GCP KMS / Vault Transit).

    Verifies the pinned SPKI DER SHA-256 `expected_key_id` against the public key
    returned by `get_public_key_fn(kms_key_id)` and round-trip verifies every
    signature returned by `sign_fn(kms_key_id, message)` before returning.

    Keeps `signer_origin_independently_authenticated = False` until owner-reviewed
    trust-root provenance exists.
    """

    signer_mode = "external_kms_adapter"
    signer_origin_independently_authenticated = False

    def __init__(
        self,
        *,
        kms_key_id: str,
        expected_key_id: str,
        sign_fn: KMSSignCallable,
        get_public_key_fn: KMSGetPublicKeyCallable,
    ) -> None:
        if not isinstance(kms_key_id, str) or not kms_key_id.strip():
            raise ValueError("kms_key_id_invalid")
        if not isinstance(expected_key_id, str) or not SHA256_RE.fullmatch(
            expected_key_id
        ):
            raise ValueError("kms_expected_key_id_invalid")
        if not callable(sign_fn) or not callable(get_public_key_fn):
            raise ValueError("kms_transport_callables_required")

        self._kms_key_id = kms_key_id.strip()
        self._expected_key_id = expected_key_id
        self._sign_fn = sign_fn
        self._get_public_key_fn = get_public_key_fn
        # Fail closed at construction time if the remote key does not match the pin.
        self._public_key, self._public_pem = self._fetch_and_pin_public_key()

    def _fetch_and_pin_public_key(self) -> tuple[Ed25519PublicKey, bytes]:
        try:
            raw_pub = self._get_public_key_fn(self._kms_key_id)
        except Exception as exc:
            raise CustodyTransportError("kms_get_public_key_failed") from exc
        pub = _load_ed25519_public_key(raw_pub)
        actual_key_id = _ed25519_key_id(pub)
        if actual_key_id != self._expected_key_id:
            raise KeyPinMismatchError(
                f"kms_public_key_pin_mismatch:{actual_key_id}!={self._expected_key_id}"
            )
        return pub, _ed25519_public_pem(pub)

    @property
    def kms_key_id(self) -> str:
        return self._kms_key_id

    @property
    def key_id(self) -> str:
        return self._expected_key_id

    def public_key_pem(self) -> bytes:
        return self._public_pem

    def sign_envelope(
        self,
        payload_bytes: bytes,
        *,
        domain: bytes = DEFAULT_ENVELOPE_DOMAIN,
    ) -> SignedEnvelope:
        # Re-verify remote public key pin on each sign to detect silent key rotation.
        pub, pub_pem = self._fetch_and_pin_public_key()
        payload_sha256, message = _signing_input(payload_bytes, domain)
        try:
            signature = self._sign_fn(self._kms_key_id, message)
        except Exception as exc:
            raise CustodyTransportError("kms_sign_failed") from exc
        if not isinstance(signature, bytes) or len(signature) != 64:
            raise SignatureVerificationError("kms_signature_length_invalid")

        envelope = SignedEnvelope(
            algorithm="Ed25519",
            key_id=self._expected_key_id,
            public_key_sha256=hashlib.sha256(pub_pem).hexdigest(),
            domain=domain.decode("ascii"),
            payload_sha256=payload_sha256,
            signature_base64=base64.b64encode(signature).decode("ascii"),
            signer_mode=self.signer_mode,
            kms_key_ref=self._kms_key_id,
        )
        verify_signed_envelope(
            payload_bytes,
            envelope,
            pub,
            expected_key_id=self._expected_key_id,
            domain=domain,
        )
        return envelope

    def verify_envelope(
        self,
        payload_bytes: bytes,
        envelope: SignedEnvelope,
        *,
        domain: bytes = DEFAULT_ENVELOPE_DOMAIN,
    ) -> bool:
        pub, _ = self._fetch_and_pin_public_key()
        return verify_signed_envelope(
            payload_bytes,
            envelope,
            pub,
            expected_key_id=self._expected_key_id,
            domain=domain,
        )
