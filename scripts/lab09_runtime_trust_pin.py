#!/usr/bin/env python3
"""Verify a Lab 09 approval-policy digest against an externally pinned runtime file."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import argparse
import base64
import binascii
from pathlib import Path
import re
from datetime import timedelta
import sys
import os
import stat
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json
from scripts.safe_artifact import atomic_create_artifact
from scripts.decision_review_registry_checkpoint import canonical_digest, read_file, MAX_KEY_BYTES, MAX_TRUST_BYTES
from scripts.verify_trial_readiness_export import verify_trust_manifest
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount

SCHEMA_PATH = ROOT / "vision/schemas/lab09-approval-trust-runtime-pin-v1.schema.json"
APPROVAL_SCHEMA_PATH = ROOT / "vision/schemas/lab09-runtime-trust-pin-custody-approval-v1.schema.json"
APPROVAL_KIND = "lab09_runtime_trust_pin_custody_approval"
MAX_BYTES = 1024 * 1024


def create_runtime_pin(*, approval_policy_manifest_sha256: str, pinned_by: str,
        approval_reference: str, valid_for_seconds: int = 86400,
        now: datetime | None = None) -> dict:
    if not re.fullmatch(r"[0-9a-f]{64}", approval_policy_manifest_sha256):
        raise ValueError("lab09_runtime_trust_policy_digest_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= 90 * 24 * 60 * 60:
        raise ValueError("lab09_runtime_trust_pin_validity_invalid")
    if not isinstance(pinned_by, str) or not pinned_by.strip() or not isinstance(approval_reference, str) or not approval_reference.strip():
        raise ValueError("lab09_runtime_trust_pin_review_fields_invalid")
    instant = now or datetime.now(timezone.utc)
    value = {"schema":"aetherstack.lab09-approval-trust-runtime-pin/1",
        "approval_policy_manifest_sha256":approval_policy_manifest_sha256,
        "pinned_at":instant.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
        "expires_at":(instant.astimezone(timezone.utc)+timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00","Z"),
        "pinned_by":pinned_by.strip(), "approval_reference":approval_reference.strip()}
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")),
        format_checker=FormatChecker()).validate(value)
    return value


def verify_runtime_pin(pin_path: Path, expected_file_sha256: str,
        expected_policy_sha256: str, *, now: datetime | None = None) -> dict:
    path = Path(pin_path)
    if not path.is_absolute():
        raise ValueError("lab09_runtime_trust_pin_path_must_be_absolute")
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("lab09_runtime_trust_pin_symlink_rejected")
    observed, _, raw = hash_file_no_follow(path, max_bytes=MAX_BYTES, collect_bytes=True)
    if raw is None or not re.fullmatch(r"[0-9a-f]{64}", expected_file_sha256) or observed != expected_file_sha256:
        raise ValueError("lab09_runtime_trust_pin_file_digest_mismatch")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_policy_sha256):
        raise ValueError("lab09_runtime_trust_policy_digest_invalid")
    value = decode_unique_json(raw.decode("utf-8"))
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(value)
    if value["approval_policy_manifest_sha256"] != expected_policy_sha256:
        raise ValueError("lab09_runtime_pin_does_not_match_approval_policy")
    instant = now or datetime.now(timezone.utc)
    pinned = datetime.fromisoformat(value["pinned_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(value["expires_at"].replace("Z", "+00:00"))
    if pinned > instant or expires <= instant or expires <= pinned:
        raise ValueError("lab09_runtime_trust_pin_expired_or_invalid")
    if (expires-pinned).total_seconds() > 90 * 24 * 60 * 60:
        raise ValueError("lab09_runtime_trust_pin_validity_too_long")
    return {"runtime_pin_file_sha256":observed,
        "approval_policy_manifest_sha256":expected_policy_sha256,
        "runtime_pin_matches_external_file_digest":True,
        "runtime_pin_matches_approval_policy":True,
        "pin_owner_claim":value["pinned_by"],
        "pin_origin_independently_authenticated":False,
        "read_only_runtime_mount_verified":False}


def create_custody_approval(pin_path: Path, *, approver_id: str, approval_reference: str,
        trust_manifest_sha256: str, valid_for_seconds: int = 86400,
        now: datetime | None = None) -> dict:
    pin_sha, _, raw = hash_file_no_follow(pin_path, max_bytes=MAX_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("lab09_runtime_pin_unreadable")
    pin = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")),
        format_checker=FormatChecker()).validate(pin)
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= 7 * 24 * 60 * 60:
        raise ValueError("lab09_runtime_custody_approval_validity_invalid")
    if not all(isinstance(x, str) and x.strip() for x in (approver_id, approval_reference)):
        raise ValueError("lab09_runtime_custody_approval_identity_invalid")
    instant = now or datetime.now(timezone.utc)
    pin_expires = datetime.fromisoformat(pin["expires_at"].replace("Z", "+00:00"))
    expires = min(instant + timedelta(seconds=valid_for_seconds), pin_expires)
    value = {"schema":"aetherstack.lab09-runtime-trust-pin-custody-approval/1",
        "approver_id":approver_id.strip(), "runtime_pin_file_sha256":pin_sha,
        "approval_policy_manifest_sha256":pin["approval_policy_manifest_sha256"],
        "approval_reference":approval_reference.strip(),
        "reviewed_at":instant.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
        "expires_at":expires.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
        "trust_manifest_sha256":trust_manifest_sha256}
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(decode_unique_json(APPROVAL_SCHEMA_PATH.read_text(encoding="utf-8")),
        format_checker=FormatChecker()).validate(value)
    return value


def sign_custody_approval(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    schema = decode_unique_json(APPROVAL_SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({k:v for k,v in receipt.items() if k != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("lab09_runtime_custody_approval_digest_mismatch")
    private = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("lab09_runtime_custody_approval_requires_ed25519")
    der = private.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{APPROVAL_KIND}\0{receipt['receipt_sha256']}".encode()
    return {"schema":"aetherstack.external-governance-receipt-signature/1", "algorithm":"Ed25519",
        "artifact_kind":APPROVAL_KIND, "artifact_sha256":receipt["receipt_sha256"], "key_id":key_id,
        "signature_base64":base64.b64encode(private.sign(message)).decode("ascii")}


def verify_custody_approval(pin_path: Path, *, receipt_path: Path, signature_path: Path,
        public_key_path: Path, trust_manifest_path: Path, trust_manifest_sha256: str,
        expected_receipt_sha256: str, expected_pin_sha256: str,
        expected_policy_sha256: str, now: datetime | None = None) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(decode_unique_json(APPROVAL_SCHEMA_PATH.read_text(encoding="utf-8")),
        format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({k:v for k,v in receipt.items() if k != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("lab09_runtime_custody_approval_digest_mismatch")
    observed_pin_sha, _, pin_raw = hash_file_no_follow(pin_path, max_bytes=MAX_BYTES, collect_bytes=True)
    if (pin_raw is None or observed_pin_sha != expected_pin_sha256
            or receipt["runtime_pin_file_sha256"] != expected_pin_sha256
            or receipt["approval_policy_manifest_sha256"] != expected_policy_sha256
            or receipt["trust_manifest_sha256"] != trust_manifest_sha256
            or receipt["receipt_sha256"] != expected_receipt_sha256):
        raise ValueError("lab09_runtime_custody_approval_scope_mismatch")
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    signature_schema = decode_unique_json((ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json").read_text())
    Draft202012Validator(signature_schema).validate(envelope)
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("lab09_runtime_custody_approval_requires_ed25519_public_key")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    if (envelope["artifact_kind"] != APPROVAL_KIND or envelope["artifact_sha256"] != receipt["receipt_sha256"]
            or envelope["key_id"] != key_id):
        raise ValueError("lab09_runtime_custody_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(envelope["signature_base64"], validate=True),
            f"aetherstack-external-governance-receipt-v1\0{APPROVAL_KIND}\0{receipt['receipt_sha256']}".encode())
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("lab09_runtime_custody_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=APPROVAL_KIND, now=now)
    if trust["owner"] != receipt["approver_id"]:
        raise ValueError("lab09_runtime_custody_trusted_owner_mismatch")
    instant = now or datetime.now(timezone.utc)
    reviewed = datetime.fromisoformat(receipt["reviewed_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if reviewed > instant or expires <= instant or expires <= reviewed:
        raise ValueError("lab09_runtime_custody_approval_expired_or_invalid")
    return {"approval_receipt_sha256":receipt["receipt_sha256"], "approver_id":receipt["approver_id"],
        "signature_verified":True, "trust_manifest_verified":True,
        "runtime_pin_origin_independently_authenticated":False}


def verify_read_only_runtime_pin(path: Path, *, mountinfo_path: Path = Path("/proc/self/mountinfo"), statvfs_fn=os.statvfs) -> dict:
    path = Path(path)
    parent_stat, file_stat = path.parent.stat(), path.stat()
    if (not stat.S_ISREG(file_stat.st_mode) or stat.S_IMODE(file_stat.st_mode) & 0o022
            or stat.S_IMODE(parent_stat.st_mode) & 0o022
            or file_stat.st_uid != parent_stat.st_uid or file_stat.st_uid not in {0, os.geteuid()}):
        raise ValueError("lab09_runtime_pin_permissions_or_owner_invalid")
    mount = _read_only_mount(path, mountinfo_path, statvfs_fn)
    return {"mount":mount,"read_only_runtime_mount_verified":True,
        "runtime_pin_origin_independently_authenticated":False}


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval-policy-manifest-sha256")
    parser.add_argument("--pinned-by")
    parser.add_argument("--approval-reference")
    parser.add_argument("--valid-for-seconds",type=int,default=86400)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--custody-approval-for-pin",type=Path,
        help="create a short-lived signed custodian receipt for an existing runtime pin")
    parser.add_argument("--approver-id",help="custodian identity named in the approval receipt")
    parser.add_argument("--trust-manifest-sha256",help="externally pinned custodian trust manifest digest")
    parser.add_argument("--sign-private-key",type=Path,help="Ed25519 private key used to sign a custody receipt")
    parser.add_argument("--signature-output",type=Path,help="signature envelope output path for custody receipt mode")
    args=parser.parse_args()
    try:
        if args.custody_approval_for_pin is not None:
            if not all((args.approver_id,args.approval_reference,args.trust_manifest_sha256,
                    args.sign_private_key,args.signature_output)):
                raise ValueError("custody receipt mode requires approver, reference, trust digest, signing key, and signature output")
            value=create_custody_approval(args.custody_approval_for_pin,approver_id=args.approver_id,
                approval_reference=args.approval_reference,trust_manifest_sha256=args.trust_manifest_sha256,
                valid_for_seconds=args.valid_for_seconds)
            raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
            atomic_create_artifact(args.output,raw,mode=0o600)
            signature=sign_custody_approval(args.output,args.sign_private_key)
            signature_raw=(json.dumps(signature,sort_keys=True,indent=2)+"\n").encode()
            atomic_create_artifact(args.signature_output,signature_raw,mode=0o600)
            print(json.dumps({"created":True,"approval_receipt_sha256":value["receipt_sha256"],
                "runtime_pin_file_sha256":value["runtime_pin_file_sha256"],
                "signature_key_id":signature["key_id"],
                "custodian_trust_manifest_origin_independently_verified":False},sort_keys=True))
            return 0
        if not all((args.approval_policy_manifest_sha256,args.pinned_by,args.approval_reference)):
            raise ValueError("runtime pin mode requires approval policy digest, pin owner, and approval reference")
        value=create_runtime_pin(approval_policy_manifest_sha256=args.approval_policy_manifest_sha256,
            pinned_by=args.pinned_by,approval_reference=args.approval_reference,
            valid_for_seconds=args.valid_for_seconds)
        raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
        atomic_create_artifact(args.output,raw,mode=0o600)
        print(json.dumps({"created":True,"runtime_pin_file_sha256":hashlib.sha256(raw).hexdigest(),
            "approval_policy_manifest_sha256":value["approval_policy_manifest_sha256"],
            "pin_origin_independently_authenticated":False},sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"created":False,"error":str(exc)},sort_keys=True))
        return 2


if __name__=="__main__":
    raise SystemExit(main())
