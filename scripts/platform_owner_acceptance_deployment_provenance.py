#!/usr/bin/env python3
"""Attest and pin the deployment origin of platform-owner acceptance evidence."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import (  # noqa: E402
    MAX_BYTES, create_checkpoint, load_checkpoint, read_file, sign_checkpoint, verify_checkpoint,
)
from scripts.decision_review_approval_registry import validate_registry  # noqa: E402
from scripts.platform_owner_evidence_acceptance_checkpoint import _runtime_readonly_file  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

KIND = "platform_owner_acceptance_deployment_provenance"
SCHEMA_PATH = ROOT / "vision/schemas/platform-owner-acceptance-deployment-provenance-v1.schema.json"
PIN_SCHEMA_PATH = ROOT / "vision/schemas/platform-owner-acceptance-deployment-origin-pin-v1.schema.json"
PIN_SCHEMA = "aetherstack.platform-owner-acceptance-deployment-origin-pin/1"
MAX_ATTESTATION_SECONDS = 30 * 24 * 60 * 60
MAX_PIN_SECONDS = 24 * 60 * 60
MAX_REGISTRY_BYTES = 8 * 1024 * 1024


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def _source(path: Path, label: str, mountinfo_path: Path, statvfs_fn) -> dict:
    path = Path(path)
    if not path.is_absolute() or str(path) != os.path.normpath(str(path)):
        raise ValueError(f"deployment_provenance_{label}_path_must_be_normalized_absolute")
    mount = _runtime_readonly_file(path, label, mountinfo_path, statvfs_fn)
    raw = read_file(path, MAX_BYTES)
    return {"path": str(path), "mountpoint": mount["mountpoint"], "sha256": hashlib.sha256(raw).hexdigest()}


def create_attestation(*, reviewer_id: str, environment_id: str, workload_identity: str,
        deployment_revision: str, checkpoint_trust_manifest_sha256: str, registry_path: Path,
        checkpoint_path: Path, signature_path: Path, runtime_pin_path: Path,
        checkpoint_trust_manifest_path: Path, valid_for_seconds: int = 86400,
        decision: str = "authorize", sequence: int = 1,
        supersedes_attestation_sha256: str | None = None,
        mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=None,
        now: datetime | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_ATTESTATION_SECONDS:
        raise ValueError("deployment_provenance_validity_must_be_between_1_second_and_30_days")
    if decision not in {"authorize", "revoke"} or type(sequence) is not int or sequence < 1:
        raise ValueError("deployment_provenance_review_sequence_or_decision_invalid")
    if (sequence == 1) != (supersedes_attestation_sha256 is None):
        raise ValueError("deployment_provenance_review_supersession_invalid")
    statvfs_fn = statvfs_fn or os.statvfs
    sources = {name: _source(path, name, mountinfo_path, statvfs_fn) for name, path in {
        "registry": registry_path, "checkpoint": checkpoint_path, "signature": signature_path,
        "runtime_pin": runtime_pin_path, "checkpoint_trust_manifest": checkpoint_trust_manifest_path,
    }.items()}
    if sources["checkpoint_trust_manifest"]["sha256"] != checkpoint_trust_manifest_sha256:
        raise ValueError("deployment_provenance_checkpoint_trust_digest_mismatch")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {"schema": "aetherstack.platform-owner-acceptance-deployment-provenance/1",
        "reviewer_id": reviewer_id.strip(), "environment_id": environment_id.strip(),
        "workload_identity": workload_identity.strip(), "deployment_revision": deployment_revision.strip(),
        "checkpoint_trust_manifest_sha256": checkpoint_trust_manifest_sha256, "sources": sources,
        "decision": decision, "sequence": sequence,
        "supersedes_attestation_sha256": supersedes_attestation_sha256,
        "issued_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z")}
    value["attestation_sha256"] = hashlib.sha256(_canonical(value)).hexdigest()
    Draft202012Validator(_schema()).validate(value)
    return value


def sign_attestation(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    digest = hashlib.sha256(_canonical({k: v for k, v in receipt.items() if k != "attestation_sha256"})).hexdigest()
    if digest != receipt["attestation_sha256"]:
        raise ValueError("deployment_provenance_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("deployment_provenance_requires_ed25519_private_key")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{digest}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": digest, "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode()}


def reconcile_registry(registry_path: Path, *, environment_id: str) -> dict:
    path = Path(registry_path)
    if path.is_symlink():
        raise ValueError("deployment_provenance_registry_symlink_rejected")
    raw = read_file(path, MAX_REGISTRY_BYTES) if path.exists() else b""
    validate_registry(raw)
    records = []
    previous_sha = None
    seen = set()
    for index, line in enumerate(raw.splitlines(), 1):
        record = decode_unique_json(line.decode("utf-8"))
        expected_sha = hashlib.sha256(_canonical({k: v for k, v in record.items() if k != "entry_sha256"})).hexdigest()
        if (record.get("schema") != "aetherstack.platform-owner-acceptance-deployment-provenance-registry-entry/1"
                or record.get("environment_id") != environment_id or record.get("sequence") != index
                or record.get("previous_entry_sha256") != previous_sha
                or record.get("entry_sha256") != expected_sha
                or record.get("decision") not in {"authorize", "revoke"}
                or record.get("attestation_sha256") in seen):
            raise ValueError("deployment_provenance_registry_chain_invalid")
        seen.add(record["attestation_sha256"])
        records.append(record)
        previous_sha = expected_sha
    return {"status": "verified_current" if records else "empty", "registry_sha256": hashlib.sha256(raw).hexdigest(),
        "entry_count": len(records), "head_sequence": records[-1]["sequence"] if records else None,
        "head_record_sha256": previous_sha,
        "head_attestation_sha256": records[-1]["attestation_sha256"] if records else None,
        "head_decision": records[-1]["decision"] if records else None,
        "head_reviewer_id": records[-1]["reviewer_id"] if records else None,
        "head_expires_at": records[-1]["expires_at"] if records else None,
        "hash_chain_verified": True, "production_access_granted": False}


def append_review(registry_path: Path, report: dict) -> dict:
    if report.get("signature_verified") is not True or report.get("production_access_granted") is not False:
        raise ValueError("deployment_provenance_registry_requires_verified_signed_review")
    path = Path(registry_path)
    if not path.is_absolute() or path.is_symlink():
        raise ValueError("deployment_provenance_registry_path_invalid")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        file_info = os.fstat(fd)
        if not path.is_file() or path.stat().st_ino != file_info.st_ino or file_info.st_uid not in {0, os.geteuid()}:
            raise ValueError("deployment_provenance_registry_owner_or_identity_invalid")
        state = reconcile_registry(path, environment_id=report["environment_id"])
        expected_sequence = state["entry_count"] + 1
        expected_previous = state["head_attestation_sha256"]
        if (report["sequence"] != expected_sequence
                or report["supersedes_attestation_sha256"] != expected_previous
                or (expected_sequence == 1 and report["supersedes_attestation_sha256"] is not None)):
            raise ValueError("deployment_provenance_registry_successor_mismatch")
        entry = {"schema": "aetherstack.platform-owner-acceptance-deployment-provenance-registry-entry/1",
            "environment_id": report["environment_id"], "sequence": expected_sequence,
            "previous_entry_sha256": state["head_record_sha256"],
            "attestation_sha256": report["attestation_sha256"], "decision": report["decision"],
            "reviewer_id": report["reviewer_id"], "expires_at": report["expires_at"]}
        entry["entry_sha256"] = hashlib.sha256(_canonical(entry)).hexdigest()
        existing = read_file(path, MAX_REGISTRY_BYTES) if path.stat().st_size else b""
        payload = existing + _canonical(entry) + b"\n"
        if len(payload) > MAX_REGISTRY_BYTES:
            raise ValueError("deployment_provenance_registry_size_limit_exceeded")
        os.write(fd, _canonical(entry) + b"\n")
        os.fsync(fd)
    finally:
        os.close(fd)
    return reconcile_registry(path, environment_id=report["environment_id"])


def verify_provenance_checkpoint(*, registry_path: Path, checkpoint_path: Path,
        signature_path: Path, public_key_path: Path, trust_manifest_path: Path,
        trust_manifest_sha256: str, environment_id: str,
        provenance_report: dict | None = None) -> dict:
    mounts = {name: _runtime_readonly_file(path, name, Path("/proc/self/mountinfo"), os.statvfs)
        for name, path in (("provenance_checkpoint", checkpoint_path),
                           ("provenance_checkpoint_signature", signature_path),
                           ("provenance_checkpoint_trust", trust_manifest_path))}
    signer = verify_checkpoint(checkpoint_path, signature_path, public_key_path,
        registry_path, trust_manifest_path, trust_manifest_sha256)
    checkpoint = load_checkpoint(checkpoint_path)
    chain = reconcile_registry(registry_path, environment_id=environment_id)
    if (checkpoint["registry_sha256"] != chain["registry_sha256"]
            or checkpoint["entry_count"] != chain["entry_count"]):
        raise ValueError("deployment_provenance_checkpoint_does_not_cover_current_registry")
    if provenance_report is not None and signer["checkpoint_signer_key_id"] == provenance_report.get("signer_key_id"):
        raise ValueError("deployment_provenance_checkpoint_custodian_must_be_distinct_from_review_signer")
    return {"status": "verified_current", "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"], "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": signer["checkpoint_signer_key_id"],
        "trust_manifest_sha256": trust_manifest_sha256, "registry_sha256": chain["registry_sha256"],
        "registry_entry_count": chain["entry_count"], "head_sequence": chain["head_sequence"],
        "registry_sequence": chain["head_sequence"],
        "registry_head_record_sha256": chain["head_record_sha256"],
        "head_attestation_sha256": chain["head_attestation_sha256"], "head_decision": chain["head_decision"],
        "mounts": mounts,
        "authorization_changed": False, "production_access_granted": False}


def verify_attestation(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, expected_environment_id: str,
        expected_workload_identity: str, expected_deployment_revision: str,
        checkpoint_trust_manifest_sha256: str, registry_path: Path, checkpoint_path: Path,
        checkpoint_signature_path: Path, runtime_pin_path: Path,
        checkpoint_trust_manifest_path: Path, mountinfo_path: Path = Path("/proc/self/mountinfo"),
        provenance_registry_path: Path | None = None, statvfs_fn=None, now: datetime | None = None) -> dict:
    statvfs_fn = statvfs_fn or os.statvfs
    raw = read_file(receipt_path, MAX_BYTES)
    receipt = decode_unique_json(raw.decode())
    Draft202012Validator(_schema()).validate(receipt)
    digest = hashlib.sha256(_canonical({k: v for k, v in receipt.items() if k != "attestation_sha256"})).hexdigest()
    if digest != receipt["attestation_sha256"]:
        raise ValueError("deployment_provenance_digest_mismatch")
    key = serialization.load_pem_public_key(read_file(public_key_path, MAX_BYTES))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("deployment_provenance_requires_ed25519_public_key")
    key_id = hashlib.sha256(key.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode())
    if (envelope.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or envelope.get("algorithm") != "Ed25519" or envelope.get("artifact_kind") != KIND
            or envelope.get("artifact_sha256") != digest or envelope.get("key_id") != key_id):
        raise ValueError("deployment_provenance_signature_binding_invalid")
    try:
        key.verify(base64.b64decode(envelope["signature_base64"], validate=True),
            f"aetherstack-external-governance-receipt-v1\0{KIND}\0{digest}".encode())
    except (InvalidSignature, ValueError):
        raise ValueError("deployment_provenance_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != receipt["reviewer_id"]:
        raise ValueError("deployment_provenance_reviewer_owner_mismatch")
    expected_fields = {"environment_id": expected_environment_id, "workload_identity": expected_workload_identity,
        "deployment_revision": expected_deployment_revision,
        "checkpoint_trust_manifest_sha256": checkpoint_trust_manifest_sha256}
    if any(receipt.get(k) != v for k, v in expected_fields.items()):
        raise ValueError("deployment_provenance_runtime_binding_mismatch")
    sources = {name: _source(path, name, mountinfo_path, statvfs_fn) for name, path in {
        "registry": registry_path, "checkpoint": checkpoint_path, "signature": checkpoint_signature_path,
        "runtime_pin": runtime_pin_path, "checkpoint_trust_manifest": checkpoint_trust_manifest_path,
    }.items()}
    if sources != receipt["sources"]:
        raise ValueError("deployment_provenance_source_or_mount_drift")
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(receipt["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if (issued.tzinfo is None or expires.tzinfo is None or issued > instant or expires <= instant
            or expires <= issued or (expires - issued).total_seconds() > MAX_ATTESTATION_SECONDS):
        raise ValueError("deployment_provenance_validity_window_invalid")
    report = {"status": "verified_signature", "attestation_sha256": digest,
        "trust_manifest_sha256": trust_manifest_sha256, "signer_key_id": key_id,
        "reviewer_id": trust["owner"], "expires_at": receipt["expires_at"], "sources": sources,
        "environment_id": expected_environment_id, "checkpoint_trust_manifest_sha256": checkpoint_trust_manifest_sha256,
        "decision": receipt["decision"], "sequence": receipt["sequence"],
        "supersedes_attestation_sha256": receipt["supersedes_attestation_sha256"],
        "signature_verified": True,
        "origin_independently_authenticated": False, "authorization_changed": False,
        "production_access_granted": False}
    if provenance_registry_path is not None:
        registry_mount = _runtime_readonly_file(provenance_registry_path, "provenance_registry", mountinfo_path, statvfs_fn)
        state = reconcile_registry(provenance_registry_path, environment_id=expected_environment_id)
        if (state["head_attestation_sha256"] != digest or state["head_sequence"] != receipt["sequence"]
                or state["head_decision"] != receipt["decision"]):
            raise ValueError("deployment_provenance_receipt_is_not_current_registry_head")
        report.update({"status": "authorize_current" if receipt["decision"] == "authorize" else "revoked_current",
            "registry_sha256": state["registry_sha256"], "registry_sequence": state["head_sequence"],
            "registry_head_record_sha256": state["head_record_sha256"],
            "registry_head_attestation_sha256": state["head_attestation_sha256"],
            "registry_mountpoint": registry_mount["mountpoint"],
            "registry_read_only_verified": True,
            "registry_hash_chain_verified": state["hash_chain_verified"]})
    return report


def create_runtime_pin(report: dict, checkpoint_report: dict, *, pinned_by: str, approval_reference: str,
                       valid_for_seconds: int = 3600, now: datetime | None = None) -> dict:
    if (report.get("status") not in {"authorize_current", "revoked_current"}
            or checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("registry_sha256") != report.get("registry_sha256")
            or checkpoint_report.get("head_attestation_sha256") != report.get("attestation_sha256")):
        raise ValueError("deployment_origin_pin_requires_checkpointed_current_registry_head")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_PIN_SECONDS:
        raise ValueError("deployment_origin_pin_validity_must_be_1_second_to_24_hours")
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {"schema": PIN_SCHEMA, "environment_id": report["environment_id"],
        "attestation_sha256": report["attestation_sha256"],
        "checkpoint_trust_manifest_sha256": report["checkpoint_trust_manifest_sha256"],
        "registry_sha256": report["registry_sha256"], "registry_sequence": report["registry_sequence"],
        "registry_head_record_sha256": report["registry_head_record_sha256"],
        "registry_mountpoint": report["registry_mountpoint"],
        "registry_checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "registry_checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "registry_checkpoint_trust_manifest_sha256": checkpoint_report["trust_manifest_sha256"],
        "decision": report["decision"],
        "pinned_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "pinned_by": pinned_by.strip(), "approval_reference": approval_reference.strip()}
    Draft202012Validator(decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def verify_runtime_pin(*, pin_path: Path, attestation_report: dict, checkpoint_report: dict,
                       mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=None,
                       now: datetime | None = None) -> dict:
    statvfs_fn = statvfs_fn or os.statvfs
    _runtime_readonly_file(pin_path, "origin_pin", mountinfo_path, statvfs_fn)
    raw = read_file(pin_path, MAX_BYTES)
    pin = decode_unique_json(raw.decode())
    Draft202012Validator(decode_unique_json(PIN_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(pin)
    if (attestation_report.get("status") not in {"authorize_current", "revoked_current"}
            or checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("registry_sha256") != attestation_report.get("registry_sha256")
            or checkpoint_report.get("head_attestation_sha256") != attestation_report.get("attestation_sha256")):
        raise ValueError("deployment_origin_pin_requires_checkpointed_current_registry_head")
    expected = {"schema": PIN_SCHEMA, "environment_id": attestation_report["environment_id"],
        "attestation_sha256": attestation_report["attestation_sha256"],
        "checkpoint_trust_manifest_sha256": attestation_report["checkpoint_trust_manifest_sha256"],
        "registry_sha256": attestation_report["registry_sha256"],
        "registry_sequence": attestation_report["registry_sequence"],
        "registry_head_record_sha256": attestation_report["registry_head_record_sha256"],
        "registry_mountpoint": attestation_report["registry_mountpoint"],
        "registry_checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "registry_checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "registry_checkpoint_trust_manifest_sha256": checkpoint_report["trust_manifest_sha256"],
        "decision": attestation_report["decision"]}
    if any(pin.get(k) != v for k, v in expected.items()):
        raise ValueError("deployment_origin_pin_binding_mismatch")
    now = now or datetime.now(timezone.utc)
    pinned = datetime.fromisoformat(pin["pinned_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(pin["expires_at"].replace("Z", "+00:00"))
    if (pinned.tzinfo is None or expires.tzinfo is None or pinned > now or expires <= now
            or expires <= pinned or (expires-pinned).total_seconds() > MAX_PIN_SECONDS):
        raise ValueError("deployment_origin_pin_expired_or_invalid")
    return {"status": "verified_read_only_current_origin_pin", "pin_sha256": hashlib.sha256(raw).hexdigest(),
        "expires_at": pin["expires_at"], "read_only_verified": True,
        "origin_independently_authenticated": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    for name in ("registry", "checkpoint", "checkpoint-signature", "runtime-pin", "checkpoint-trust-manifest"):
        create.add_argument(f"--{name}", type=Path, required=True)
    for name in ("reviewer-id", "environment-id", "workload-identity", "deployment-revision", "checkpoint-trust-manifest-sha256"):
        create.add_argument(f"--{name}", required=True)
    create.add_argument("--decision", choices=("authorize", "revoke"), default="authorize")
    create.add_argument("--sequence", type=int, default=1)
    create.add_argument("--supersedes-attestation-sha256")
    create.add_argument("--valid-for-seconds", type=int, default=86400); create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign"); sign.add_argument("--receipt", type=Path, required=True); sign.add_argument("--private-key", type=Path, required=True); sign.add_argument("--output", type=Path, required=True)
    def verify_args(name: str):
        command = sub.add_parser(name)
        for arg in ("receipt", "signature", "public-key", "trust-manifest", "registry", "provenance-registry", "checkpoint", "checkpoint-signature", "runtime-pin", "checkpoint-trust-manifest"):
            command.add_argument(f"--{arg}", type=Path, required=True)
        for arg in ("trust-manifest-sha256", "environment-id", "workload-identity", "deployment-revision", "checkpoint-trust-manifest-sha256"):
            command.add_argument(f"--{arg}", required=True)
        for arg in ("provenance-checkpoint", "provenance-checkpoint-signature", "provenance-checkpoint-public-key", "provenance-checkpoint-trust-manifest"):
            command.add_argument(f"--{arg}", type=Path, required=name in {"pin-create", "pin-verify"})
        command.add_argument("--provenance-checkpoint-trust-manifest-sha256", required=name in {"pin-create", "pin-verify"})
        if name == "pin-create":
            command.add_argument("--pinned-by", required=True); command.add_argument("--approval-reference", required=True)
            command.add_argument("--valid-for-seconds", type=int, default=3600); command.add_argument("--output", type=Path, required=True)
        if name == "pin-verify":
            command.add_argument("--pin", type=Path, required=True)
    verify_args("verify")
    verify_args("index")
    verify_args("pin-create")
    verify_args("pin-verify")
    args = parser.parse_args()
    try:
        if args.command == "create":
            value = create_attestation(reviewer_id=args.reviewer_id, environment_id=args.environment_id,
                workload_identity=args.workload_identity, deployment_revision=args.deployment_revision,
                checkpoint_trust_manifest_sha256=args.checkpoint_trust_manifest_sha256,
                registry_path=args.registry, checkpoint_path=args.checkpoint, signature_path=args.checkpoint_signature,
                runtime_pin_path=args.runtime_pin, checkpoint_trust_manifest_path=args.checkpoint_trust_manifest,
                valid_for_seconds=args.valid_for_seconds, decision=args.decision, sequence=args.sequence,
                supersedes_attestation_sha256=args.supersedes_attestation_sha256)
            atomic_create_artifact(args.output, (_canonical(value)+b"\n"), mode=0o600)
            report = {"created": True, "attestation_sha256": value["attestation_sha256"]}
        elif args.command == "sign":
            value = sign_attestation(args.receipt, args.private_key)
            atomic_create_artifact(args.output, (_canonical(value)+b"\n"), mode=0o600)
            report = {"signed": True, "attestation_sha256": value["artifact_sha256"]}
        else:
            verified = verify_attestation(receipt_path=args.receipt, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256, expected_environment_id=args.environment_id,
                expected_workload_identity=args.workload_identity, expected_deployment_revision=args.deployment_revision,
                checkpoint_trust_manifest_sha256=args.checkpoint_trust_manifest_sha256,
                registry_path=args.registry, checkpoint_path=args.checkpoint,
                checkpoint_signature_path=args.checkpoint_signature, runtime_pin_path=args.runtime_pin,
                checkpoint_trust_manifest_path=args.checkpoint_trust_manifest,
                provenance_registry_path=args.provenance_registry if args.command != "index" else None)
            if args.command == "index":
                report = append_review(args.provenance_registry, verified)
                report = {"indexed": True, "sequence": report["head_sequence"],
                    "attestation_sha256": report["head_attestation_sha256"], "decision": report["head_decision"]}
            elif args.command == "pin-create":
                checkpoint_report = verify_provenance_checkpoint(registry_path=args.provenance_registry,
                    checkpoint_path=args.provenance_checkpoint, signature_path=args.provenance_checkpoint_signature,
                    public_key_path=args.provenance_checkpoint_public_key,
                    trust_manifest_path=args.provenance_checkpoint_trust_manifest,
                    trust_manifest_sha256=args.provenance_checkpoint_trust_manifest_sha256,
                    environment_id=args.environment_id, provenance_report=verified)
                value = create_runtime_pin(verified, checkpoint_report, pinned_by=args.pinned_by,
                    approval_reference=args.approval_reference, valid_for_seconds=args.valid_for_seconds)
                atomic_create_artifact(args.output, (_canonical(value)+b"\n"), mode=0o600)
                report = {"created": True, "attestation_sha256": value["attestation_sha256"], "expires_at": value["expires_at"]}
            elif args.command == "pin-verify":
                checkpoint_report = verify_provenance_checkpoint(registry_path=args.provenance_registry,
                    checkpoint_path=args.provenance_checkpoint, signature_path=args.provenance_checkpoint_signature,
                    public_key_path=args.provenance_checkpoint_public_key,
                    trust_manifest_path=args.provenance_checkpoint_trust_manifest,
                    trust_manifest_sha256=args.provenance_checkpoint_trust_manifest_sha256,
                    environment_id=args.environment_id, provenance_report=verified)
                report = verify_runtime_pin(pin_path=args.pin, attestation_report=verified,
                    checkpoint_report=checkpoint_report)
            else:
                report = verified
        print(json.dumps(report, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
