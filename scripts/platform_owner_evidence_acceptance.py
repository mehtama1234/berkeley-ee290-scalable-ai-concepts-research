#!/usr/bin/env python3
"""Create, sign, verify, and index platform-owner evidence packet decisions."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_platform_owner_evidence_packet import CATEGORIES, verify_packet
from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES, canonical_digest, validate_registry
from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "platform_owner_evidence_acceptance"
DOMAIN = f"aetherstack-external-governance-receipt-v1\0{KIND}\0".encode()
EVENT = "platform_owner_evidence_acceptance_reviewed"
SCHEMA_PATH = ROOT / "vision/schemas/platform-owner-evidence-acceptance-v1.schema.json"
MAX_VALIDITY_SECONDS = 90 * 24 * 60 * 60


class _VerifiedAcceptance(dict):
    """Capability returned only after detached signature and packet verification."""


def _schema():
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_receipt(*, acceptance_id: str, environment_id: str, packet_path: Path,
                   reviewer_id: str, decision: str, rationale: str, expires_at: str,
                   sequence: int = 1, supersedes_receipt_sha256: str | None = None,
                   now: datetime | None = None) -> dict:
    packet_report = verify_packet(packet_path)
    packet = decode_unique_json(read_file(packet_path, MAX_BYTES).decode("utf-8"))
    if packet_report["missing_categories"] or packet["status"] != "awaiting_operator_review":
        raise ValueError("platform_owner_acceptance_requires_complete_packet")
    if packet["environment_id"] != environment_id:
        raise ValueError("platform_owner_acceptance_environment_mismatch")
    if type(sequence) is not int or sequence < 1 or ((sequence == 1) != (supersedes_receipt_sha256 is None)):
        raise ValueError("platform_owner_acceptance_sequence_supersession_invalid")
    if decision not in {"accept", "revoke"}:
        raise ValueError("platform_owner_acceptance_decision_invalid")
    instant = now or datetime.now(timezone.utc)
    expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    if (expiry.tzinfo is None or expiry <= instant or (expiry-instant).total_seconds() > MAX_VALIDITY_SECONDS):
        raise ValueError("platform_owner_acceptance_expiry_must_be_within_90_days")
    value = {
        "schema": "aetherstack.platform-owner-evidence-acceptance/1",
        "acceptance_id": acceptance_id.strip(), "environment_id": environment_id.strip(),
        "packet_sha256": packet["packet_sha256"], "sequence": sequence,
        "supersedes_receipt_sha256": supersedes_receipt_sha256,
        "reviewer_id": reviewer_id.strip(), "decision": decision,
        "reviewed_at": instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "expires_at": expiry.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "rationale": rationale.strip(),
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(value)
    return value


def sign_receipt(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("platform_owner_acceptance_receipt_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("platform_owner_acceptance_requires_ed25519_private_key")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": KIND, "artifact_sha256": receipt["receipt_sha256"],
            "key_id": hashlib.sha256(der).hexdigest(),
            "signature_base64": base64.b64encode(key.sign(DOMAIN + receipt["receipt_sha256"].encode())).decode()}


def verify_receipt(*, packet_path: Path, receipt_path: Path, signature_path: Path,
                   public_key_path: Path, trust_manifest_path: Path,
                   trust_manifest_sha256: str, environment_id: str,
                   now: datetime | None = None) -> dict:
    packet_report = verify_packet(packet_path)
    packet = decode_unique_json(read_file(packet_path, MAX_BYTES).decode("utf-8"))
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(receipt)
    digest = canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"})
    if digest != receipt["receipt_sha256"]:
        raise ValueError("platform_owner_acceptance_receipt_digest_mismatch")
    if packet_report["missing_categories"] or packet["status"] != "awaiting_operator_review":
        raise ValueError("platform_owner_acceptance_requires_complete_packet")
    if (receipt["environment_id"] != environment_id or packet["environment_id"] != environment_id
            or receipt["packet_sha256"] != packet["packet_sha256"]):
        raise ValueError("platform_owner_acceptance_packet_or_environment_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("platform_owner_acceptance_requires_ed25519_public_key")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != digest or signature.get("key_id") != key_id):
        raise ValueError("platform_owner_acceptance_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True), DOMAIN + digest.encode())
    except (InvalidSignature, ValueError):
        raise ValueError("platform_owner_acceptance_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
                                  expected_sha256=trust_manifest_sha256,
                                  key_id=key_id, artifact_kind=KIND)
    if trust["owner"] != receipt["reviewer_id"]:
        raise ValueError("platform_owner_acceptance_reviewer_owner_mismatch")
    instant = now or datetime.now(timezone.utc)
    reviewed = datetime.fromisoformat(receipt["reviewed_at"].replace("Z", "+00:00"))
    expiry = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if (reviewed.tzinfo is None or expiry.tzinfo is None or reviewed > instant or expiry <= instant
            or expiry <= reviewed or (expiry-reviewed).total_seconds() > MAX_VALIDITY_SECONDS):
        raise ValueError("platform_owner_acceptance_expired_or_invalid")
    return _VerifiedAcceptance({"status": "verified_operator_acceptance", "acceptance_id": receipt["acceptance_id"],
        "receipt_sha256": digest, "packet_sha256": receipt["packet_sha256"],
        "environment_id": environment_id, "reviewer_id": receipt["reviewer_id"],
        "decision": receipt["decision"], "sequence": receipt["sequence"],
        "supersedes_receipt_sha256": receipt["supersedes_receipt_sha256"],
        "expires_at": receipt["expires_at"], "trust_manifest_sha256": trust_manifest_sha256,
        "signer_key_id": key_id, "signature_verified": True,
        "source_origin_independently_authenticated": False, "authorization_changed": False,
        "production_access_granted": False})


def reconcile_registry(path: Path, *, environment_id: str) -> dict:
    raw = read_file(path, MAX_REGISTRY_BYTES) if Path(path).exists() else b""
    records = validate_registry(raw)
    reviews = [item for item in records if item.get("event") == EVENT and item.get("environment_id") == environment_id]
    prior = None
    seen_digests, seen_ids = set(), set()
    for expected, item in enumerate(reviews, 1):
        digest, acceptance_id = item.get("receipt_sha256"), item.get("acceptance_id")
        if (item.get("review_sequence") != expected or item.get("supersedes_receipt_sha256") != prior
                or not isinstance(digest, str) or len(digest) != 64 or digest in seen_digests
                or not isinstance(acceptance_id, str) or not acceptance_id or acceptance_id in seen_ids
                or item.get("decision") not in {"accept", "revoke"}
                or not isinstance(item.get("packet_sha256"), str) or len(item["packet_sha256"]) != 64):
            raise ValueError("platform_owner_acceptance_registry_supersession_chain_invalid")
        prior = digest
        seen_digests.add(digest); seen_ids.add(acceptance_id)
    head = reviews[-1] if reviews else None
    return {"registry_sha256": hashlib.sha256(raw).hexdigest(), "entry_count": len(records),
        "review_count": len(reviews), "head_sequence": head["review_sequence"] if head else None,
        "head_receipt_sha256": head["receipt_sha256"] if head else None,
        "head_packet_sha256": head["packet_sha256"] if head else None,
        "head_decision": head["decision"] if head else None,
        "head_reviewer_id": head["reviewer_id"] if head else None,
        "head_signer_key_id": head["signer_key_id"] if head else None,
        "head_expires_at": head["expires_at"] if head else None,
        "hash_chain_verified": True, "checkpoint_status": "not_provided",
        "origin_independently_authenticated": False,
        "production_access_granted": False}


def append_review(path: Path, report: dict) -> dict:
    if type(report) is not _VerifiedAcceptance:
        raise ValueError("platform_owner_acceptance_registry_requires_verified_report")
    path = Path(path).absolute()
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("platform_owner_acceptance_registry_symlink_rejected")
    parent = path.parent.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or parent.st_uid not in {0, os.geteuid()}):
        raise ValueError("platform_owner_acceptance_registry_parent_permissions_invalid")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("platform_owner_acceptance_registry_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            part = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not part:
                break
            chunks.append(part); total += len(part)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("platform_owner_acceptance_registry_too_large")
        raw = b"".join(chunks)
        records = validate_registry(raw)
        history = [item for item in records if item.get("event") == EVENT
                   and item.get("environment_id") == report["environment_id"]]
        expected = len(history) + 1
        prior = history[-1]["receipt_sha256"] if history else None
        if report["sequence"] != expected or report["supersedes_receipt_sha256"] != prior:
            raise ValueError("platform_owner_acceptance_must_supersede_current_head")
        if any(item["receipt_sha256"] == report["receipt_sha256"] or item["acceptance_id"] == report["acceptance_id"] for item in history):
            raise ValueError("platform_owner_acceptance_receipt_already_indexed")
        unsigned = {"sequence": len(records)+1, "event": EVENT,
            "environment_id": report["environment_id"], "acceptance_id": report["acceptance_id"],
            "receipt_sha256": report["receipt_sha256"], "packet_sha256": report["packet_sha256"],
            "review_sequence": report["sequence"], "supersedes_receipt_sha256": report["supersedes_receipt_sha256"],
            "reviewer_id": report["reviewer_id"], "decision": report["decision"],
            "expires_at": report["expires_at"], "signer_key_id": report["signer_key_id"],
            "trust_manifest_sha256": report["trust_manifest_sha256"],
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
            "authorization_changed": False, "production_access_granted": False}
        record = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)+"\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("platform_owner_acceptance_registry_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            remaining = remaining[os.write(fd, remaining):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def current_status(path: Path, report: dict) -> dict:
    chain = reconcile_registry(path, environment_id=report["environment_id"])
    current = chain["head_receipt_sha256"] == report["receipt_sha256"]
    decision = chain["head_decision"] if current else "stale"
    status = "accepted_uncheckpointed" if current and decision == "accept" else "revoked_uncheckpointed" if current and decision == "revoke" else "stale"
    return {**chain, "status": status, "current": current,
            "receipt_sha256": report["receipt_sha256"], "packet_sha256": report["packet_sha256"],
            "authorization_changed": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--packet", type=Path, required=True)
    for name in ("acceptance-id", "environment-id", "reviewer-id", "decision", "rationale", "expires-at"):
        create.add_argument(f"--{name}", required=True)
    create.add_argument("--sequence", type=int, default=1)
    create.add_argument("--supersedes-receipt-sha256")
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("receipt", type=Path); sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    for name in ("verify", "index"):
        verify = commands.add_parser(name)
        for arg in ("packet", "receipt", "signature", "public-key", "trust-manifest"):
            verify.add_argument(f"--{arg}", type=Path, required=True)
        verify.add_argument("--trust-manifest-sha256", required=True)
        verify.add_argument("--environment-id", required=True)
        if name == "index":
            verify.add_argument("--registry", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            value = create_receipt(acceptance_id=args.acceptance_id, environment_id=args.environment_id,
                packet_path=args.packet, reviewer_id=args.reviewer_id, decision=args.decision,
                rationale=args.rationale, expires_at=args.expires_at, sequence=args.sequence,
                supersedes_receipt_sha256=args.supersedes_receipt_sha256)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            result = {"created": True, "receipt_sha256": value["receipt_sha256"], "decision": value["decision"]}
        elif args.command == "sign":
            value = sign_receipt(args.receipt, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            result = {"signed": True, "receipt_sha256": value["artifact_sha256"]}
        else:
            verified = verify_receipt(packet_path=args.packet, receipt_path=args.receipt,
                signature_path=args.signature, public_key_path=args.public_key,
                trust_manifest_path=args.trust_manifest, trust_manifest_sha256=args.trust_manifest_sha256,
                environment_id=args.environment_id)
            if args.command == "index":
                entry = append_review(args.registry, verified)
                result = {**current_status(args.registry, verified), "indexed": True,
                          "entry_sha256": entry["entry_sha256"]}
            else:
                result = {**verified, "signature_verified": True}
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
