#!/usr/bin/env python3
"""Build and verify local, source-pinned evidence receipts without fetching sources."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/source-evidence-contract-v1.schema.json"
MAX_SOURCE_BYTES = 32 * 1024 * 1024
USES = ("synthetic_validation", "public_evaluation", "internal_evaluation",
    "private_workload", "held_out_workload")
RIGHTS_STATES = ("not_applicable_synthetic", "pending", "permitted", "denied")


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def _validate_receipt(receipt: dict, *, now: datetime | None = None) -> None:
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(receipt)
    expected = canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"})
    if expected != receipt["receipt_sha256"]:
        raise ValueError("source_evidence_receipt_digest_mismatch")
    retrieved = datetime.fromisoformat(receipt["retrieved_at"].replace("Z", "+00:00"))
    instant = now or datetime.now(timezone.utc)
    if retrieved.utcoffset() is None or retrieved > instant:
        raise ValueError("source_evidence_retrieval_time_invalid")
    rights = receipt["data_rights"]
    parsed_reference = urlsplit(receipt["source_reference"])
    if parsed_reference.username is not None or parsed_reference.password is not None:
        raise ValueError("source_evidence_reference_must_not_embed_credentials")
    if receipt["source_class"] == "synthetic":
        if (rights["status"] != "not_applicable_synthetic"
                or receipt["retrieval_method"] != "synthetic_fixture"
                or rights["authorized_uses"] != ["synthetic_validation"]
                or any(rights[field] is not None for field in ("basis_reference", "decision_owner", "decided_at", "authority_sha256"))):
            raise ValueError("synthetic_source_rights_declaration_invalid")
    elif rights["status"] == "not_applicable_synthetic":
        raise ValueError("non_synthetic_source_cannot_use_synthetic_rights_state")
    elif receipt["retrieval_method"] == "synthetic_fixture":
        raise ValueError("non_synthetic_source_cannot_use_synthetic_retrieval_method")
    if rights["status"] == "permitted":
        if not all(rights[field] for field in ("basis_reference", "decision_owner", "decided_at", "authority_sha256")):
            raise ValueError("permitted_source_rights_declaration_incomplete")
        decided = datetime.fromisoformat(rights["decided_at"].replace("Z", "+00:00"))
        if decided.utcoffset() is None or decided > instant:
            raise ValueError("source_evidence_rights_decision_time_invalid")


def build_receipt(*, metadata: dict, content: bytes, now: datetime | None = None) -> dict:
    if not isinstance(metadata, dict):
        raise ValueError("source_evidence_metadata_must_be_object")
    expected_fields = {"evidence_id", "source_reference", "source_class", "retrieved_at",
        "retrieved_by", "retrieval_method", "inspection_scope", "data_rights"}
    if set(metadata) != expected_fields:
        raise ValueError("source_evidence_metadata_fields_invalid")
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("source_evidence_content_too_large")
    value = {"schema": "aetherstack.source-evidence-contract/1", **metadata,
        "content_sha256": hashlib.sha256(content).hexdigest(), "content_size_bytes": len(content)}
    value["receipt_sha256"] = canonical_digest(value)
    _validate_receipt(value, now=now)
    return value


def verify_receipt(*, receipt: dict, content: bytes, required_use: str,
        rights_decision_path: Path | None = None,
        rights_decision_signature_path: Path | None = None,
        rights_decision_public_key_path: Path | None = None,
        rights_decision_trust_manifest_path: Path | None = None,
        rights_decision_trust_manifest_sha256: str | None = None,
        now: datetime | None = None) -> dict:
    _validate_receipt(receipt, now=now)
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("source_evidence_content_too_large")
    observed = hashlib.sha256(content).hexdigest()
    if observed != receipt["content_sha256"] or len(content) != receipt["content_size_bytes"]:
        raise ValueError("source_evidence_content_digest_mismatch")
    if required_use not in USES:
        raise ValueError("source_evidence_required_use_invalid")
    rights = receipt["data_rights"]
    declared = rights["status"] in {"permitted", "not_applicable_synthetic"} and required_use in rights["authorized_uses"]
    rights_args = (rights_decision_path, rights_decision_signature_path,
        rights_decision_public_key_path, rights_decision_trust_manifest_path,
        rights_decision_trust_manifest_sha256)
    if any(value is not None for value in rights_args) and not all(value is not None for value in rights_args):
        raise ValueError("source_evidence_rights_decision_inputs_must_be_complete")
    verified_rights = None
    if any(value is not None for value in rights_args):
        from scripts.source_evidence_rights_decision import verify_decision
        verified_rights = verify_decision(
            decision_path=rights_decision_path,
            signature_path=rights_decision_signature_path,
            public_key_path=rights_decision_public_key_path,
            trust_manifest_path=rights_decision_trust_manifest_path,
            trust_manifest_sha256=rights_decision_trust_manifest_sha256,
            expected_source_evidence_receipt_sha256=receipt["receipt_sha256"],
            expected_content_sha256=observed, expected_use=required_use, now=now)
        if rights["status"] == "denied" and verified_rights["decision"] == "permitted":
            raise ValueError("source_evidence_rights_decision_conflicts_with_receipt_declaration")
    return {"status": "content_digest_matched", "evidence_id": receipt["evidence_id"],
        "receipt_sha256": receipt["receipt_sha256"], "content_sha256": observed,
        "source_reference": receipt["source_reference"], "source_class": receipt["source_class"],
        "retrieved_at": receipt["retrieved_at"], "retrieved_by": receipt["retrieved_by"],
        "retrieval_method": receipt["retrieval_method"], "inspection_scope": receipt["inspection_scope"],
        "data_rights_declaration_status": rights["status"],
        "required_use": required_use, "use_declared_permitted": declared,
        "rights_decision_signature_verified": bool(verified_rights),
        "rights_decision_sha256": verified_rights["decision_sha256"] if verified_rights else None,
        "rights_decision_owner": verified_rights["decision_owner"] if verified_rights else None,
        "use_permitted_by_verified_decision": verified_rights["use_permitted_by_verified_decision"] if verified_rights else False,
        "data_rights_cryptographically_verified": bool(verified_rights),
        "source_authenticity_verified": False,
        "private_workload_eligible": False, "held_out_execution_authorized": False,
        "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--metadata", type=Path, required=True)
    create.add_argument("--content", type=Path, required=True)
    create.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--content", type=Path, required=True)
    verify.add_argument("--required-use", choices=USES, required=True)
    for name in ("rights-decision", "rights-decision-signature", "rights-decision-public-key",
                 "rights-decision-trust-manifest"):
        verify.add_argument("--" + name, type=Path)
    verify.add_argument("--rights-decision-trust-manifest-sha256")
    args = parser.parse_args()
    try:
        content = read_file(args.content, MAX_SOURCE_BYTES)
        if args.command == "create":
            metadata = decode_unique_json(read_file(args.metadata, MAX_SOURCE_BYTES).decode("utf-8"))
            result = build_receipt(metadata=metadata, content=content)
            atomic_create_artifact(args.output, (json.dumps(result, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "receipt_sha256": result["receipt_sha256"],
                "data_rights_cryptographically_verified": False,
                "production_access_granted": False}, sort_keys=True))
        else:
            receipt = decode_unique_json(read_file(args.receipt, MAX_SOURCE_BYTES).decode("utf-8"))
            result = verify_receipt(receipt=receipt, content=content, required_use=args.required_use,
                rights_decision_path=args.rights_decision,
                rights_decision_signature_path=args.rights_decision_signature,
                rights_decision_public_key_path=args.rights_decision_public_key,
                rights_decision_trust_manifest_path=args.rights_decision_trust_manifest,
                rights_decision_trust_manifest_sha256=args.rights_decision_trust_manifest_sha256)
            print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError, ValidationError) as exc:
        print(json.dumps({"ok": False, "error": str(exc),
            "data_rights_cryptographically_verified": False,
            "held_out_execution_authorized": False, "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
