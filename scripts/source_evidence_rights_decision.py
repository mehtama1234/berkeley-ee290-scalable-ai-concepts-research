#!/usr/bin/env python3
"""Create, sign, and verify scoped source-evidence rights decisions."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "source_evidence_rights_decision"
MAX_VALIDITY_SECONDS = 365 * 24 * 60 * 60
SCHEMA_PATH = ROOT / "vision/schemas/source-evidence-rights-decision-v1.schema.json"
USES = {"public_evaluation", "internal_evaluation", "private_workload", "held_out_workload"}


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def _load(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("source_evidence_rights_decision_must_be_object")
    Draft202012Validator(_schema()).validate(value)
    if canonical_digest({key: item for key, item in value.items() if key != "decision_sha256"}) != value["decision_sha256"]:
        raise ValueError("source_evidence_rights_decision_digest_mismatch")
    return value


def create_decision(*, decision_id: str, decision_owner: str, basis_reference: str,
        source_evidence_receipt_sha256: str, content_sha256: str, requested_use: str,
        decision: str, valid_for_seconds: int, now: datetime | None = None) -> dict:
    for digest in (source_evidence_receipt_sha256, content_sha256):
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("source_evidence_rights_decision_source_digest_invalid")
    if requested_use not in USES or decision not in {"permitted", "denied"}:
        raise ValueError("source_evidence_rights_decision_scope_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("source_evidence_rights_decision_validity_invalid")
    if not all(isinstance(value, str) and value.strip() for value in (decision_id, decision_owner, basis_reference)):
        raise ValueError("source_evidence_rights_decision_identity_invalid")
    issued = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {"schema": "aetherstack.source-evidence-rights-decision/1",
        "decision_id": decision_id.strip(), "decision_owner": decision_owner.strip(),
        "basis_reference": basis_reference.strip(),
        "source_evidence_receipt_sha256": source_evidence_receipt_sha256,
        "content_sha256": content_sha256, "requested_use": requested_use,
        "decision": decision,
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (issued + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z")}
    value["decision_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def sign_decision(*, decision_path: Path, private_key_path: Path) -> dict:
    decision = _load(decision_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("source_evidence_rights_decision_requires_ed25519_private_key")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{decision['decision_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": decision["decision_sha256"],
        "key_id": key_id, "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_decision(*, decision_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str,
        expected_source_evidence_receipt_sha256: str, expected_content_sha256: str,
        expected_use: str, now: datetime | None = None) -> dict:
    decision = _load(decision_path)
    if (decision["source_evidence_receipt_sha256"] != expected_source_evidence_receipt_sha256
            or decision["content_sha256"] != expected_content_sha256
            or decision["requested_use"] != expected_use):
        raise ValueError("source_evidence_rights_decision_scope_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("source_evidence_rights_decision_requires_ed25519_public_key")
    key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != decision["decision_sha256"]
            or signature.get("key_id") != key_id):
        raise ValueError("source_evidence_rights_decision_signature_binding_invalid")
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{decision['decision_sha256']}".encode()
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True), message)
    except (InvalidSignature, ValueError):
        raise ValueError("source_evidence_rights_decision_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != decision["decision_owner"]:
        raise ValueError("source_evidence_rights_decision_trust_owner_mismatch")
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(decision["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(decision["expires_at"].replace("Z", "+00:00"))
    if issued.tzinfo is None or expires.tzinfo is None or issued > instant or expires <= instant or expires <= issued or (expires-issued).total_seconds() > MAX_VALIDITY_SECONDS:
        raise ValueError("source_evidence_rights_decision_window_invalid")
    return {"decision_verified": True, "decision_sha256": decision["decision_sha256"],
        "decision_owner": decision["decision_owner"], "decision_key_id": key_id,
        "trust_manifest_sha256": trust_manifest_sha256,
        "source_evidence_receipt_sha256": decision["source_evidence_receipt_sha256"],
        "content_sha256": decision["content_sha256"], "requested_use": decision["requested_use"],
        "decision": decision["decision"],
        "use_permitted_by_verified_decision": decision["decision"] == "permitted",
        "private_workload_eligible": False, "held_out_execution_authorized": False,
        "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--decision-id", required=True)
    create.add_argument("--decision-owner", required=True)
    create.add_argument("--basis-reference", required=True)
    create.add_argument("--source-evidence-receipt-sha256", required=True)
    create.add_argument("--content-sha256", required=True)
    create.add_argument("--requested-use", choices=sorted(USES), required=True)
    create.add_argument("--decision", choices=("permitted", "denied"), required=True)
    create.add_argument("--valid-for-seconds", type=int, required=True)
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("--decision", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            result = create_decision(decision_id=args.decision_id, decision_owner=args.decision_owner,
                basis_reference=args.basis_reference,
                source_evidence_receipt_sha256=args.source_evidence_receipt_sha256,
                content_sha256=args.content_sha256, requested_use=args.requested_use,
                decision=args.decision, valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "decision_sha256": result["decision_sha256"]}, sort_keys=True))
        else:
            result = sign_decision(decision_path=args.decision, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": result["artifact_sha256"]}, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc), "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
