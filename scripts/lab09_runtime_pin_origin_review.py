#!/usr/bin/env python3
"""Create, sign, and verify an independent review of Lab 09 runtime trust pins."""
from __future__ import annotations

import argparse
import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "lab09_runtime_pin_origin_review"
MAX_REVIEW_SECONDS = 90 * 24 * 60 * 60
PIN_NAMES = ("approval_policy_manifest", "runtime_pin_file", "custody_approval_receipt",
    "custody_trust_manifest", "custodian_public_key")
SCHEMA_PATH = ROOT / "vision/schemas/lab09-runtime-pin-origin-review-v1.schema.json"


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_review(*, review_id: str, reviewer_id: str, calibration_input_sha256: str,
        pins: dict[str, str], sources: list[dict], valid_for_seconds: int = 86400,
        now: datetime | None = None) -> dict:
    if set(pins) != set(PIN_NAMES):
        raise ValueError("lab09_runtime_pin_origin_review_pins_incomplete")
    if any(not isinstance(pin, str) or len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin) for pin in pins.values()):
        raise ValueError("lab09_runtime_pin_origin_review_pin_invalid")
    if len(calibration_input_sha256) != 64 or any(c not in "0123456789abcdef" for c in calibration_input_sha256):
        raise ValueError("lab09_runtime_pin_origin_review_input_digest_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_REVIEW_SECONDS:
        raise ValueError("lab09_runtime_pin_origin_review_validity_invalid")
    if not isinstance(sources, list) or len(sources) != len(PIN_NAMES):
        raise ValueError("lab09_runtime_pin_origin_review_sources_incomplete")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    entries = []
    for source in sources:
        if not isinstance(source, dict) or set(source) != {"pin_name", "source_reference", "source_owner", "reviewed_at"}:
            raise ValueError("lab09_runtime_pin_origin_review_source_shape_invalid")
        name = source["pin_name"]
        if name not in PIN_NAMES:
            raise ValueError("lab09_runtime_pin_origin_review_source_pin_unknown")
        if not all(isinstance(source[key], str) and source[key].strip() for key in ("source_reference", "source_owner")):
            raise ValueError("lab09_runtime_pin_origin_review_source_reference_invalid")
        if source["source_owner"].strip() == reviewer_id.strip():
            raise ValueError("lab09_runtime_pin_origin_reviewer_must_be_independent_of_source_owners")
        if not isinstance(source["reviewed_at"], str):
            raise ValueError("lab09_runtime_pin_origin_review_timestamp_invalid")
        reviewed_at = datetime.fromisoformat(source["reviewed_at"].replace("Z", "+00:00"))
        if reviewed_at.tzinfo is None or reviewed_at.utcoffset() is None or reviewed_at > instant:
            raise ValueError("lab09_runtime_pin_origin_review_timestamp_invalid")
        entries.append({**source, "pin_sha256": pins[name]})
    if {item["pin_name"] for item in entries} != set(PIN_NAMES):
        raise ValueError("lab09_runtime_pin_origin_review_sources_must_cover_each_pin_once")
    value = {"schema": "aetherstack.lab09-runtime-pin-origin-review/1",
        "review_id": review_id.strip(), "reviewer_id": reviewer_id.strip(),
        "calibration_input_sha256": calibration_input_sha256,
        "pin_sources": sorted(entries, key=lambda item: item["pin_name"]),
        "issued_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z")}
    value["review_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def _load_review(path: Path) -> dict:
    review = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema()).validate(review)
    if canonical_digest({key: value for key, value in review.items() if key != "review_sha256"}) != review["review_sha256"]:
        raise ValueError("lab09_runtime_pin_origin_review_digest_mismatch")
    return review


def sign_review(*, review_path: Path, private_key_path: Path) -> dict:
    review = _load_review(review_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("lab09_runtime_pin_origin_review_requires_ed25519_private_key")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{review['review_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": review["review_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_review(*, review_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str,
        expected_calibration_input_sha256: str, expected_pins: dict[str, str],
        now: datetime | None = None) -> dict:
    review_raw = read_file(review_path, MAX_BYTES)
    review = decode_unique_json(review_raw.decode("utf-8"))
    Draft202012Validator(_schema()).validate(review)
    if canonical_digest({key: value for key, value in review.items() if key != "review_sha256"}) != review["review_sha256"]:
        raise ValueError("lab09_runtime_pin_origin_review_digest_mismatch")
    if review["calibration_input_sha256"] != expected_calibration_input_sha256:
        raise ValueError("lab09_runtime_pin_origin_review_input_mismatch")
    if set(expected_pins) != set(PIN_NAMES):
        raise ValueError("lab09_runtime_pin_origin_review_expected_pins_incomplete")
    observed = {item["pin_name"]: item["pin_sha256"] for item in review["pin_sources"]}
    if observed != expected_pins:
        raise ValueError("lab09_runtime_pin_origin_review_pin_set_mismatch")
    owners = set()
    for item in review["pin_sources"]:
        if not item["source_owner"].strip() or not item["source_reference"].strip():
            raise ValueError("lab09_runtime_pin_origin_review_source_reference_invalid")
        owners.add(item["source_owner"].strip())
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(review["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(review["expires_at"].replace("Z", "+00:00"))
    if issued.tzinfo is None or issued.utcoffset() is None or expires.tzinfo is None or expires.utcoffset() is None:
        raise ValueError("lab09_runtime_pin_origin_review_validity_window_invalid")
    for item in review["pin_sources"]:
        reviewed = datetime.fromisoformat(item["reviewed_at"].replace("Z", "+00:00"))
        if reviewed.tzinfo is None or reviewed.utcoffset() is None or reviewed > issued:
            raise ValueError("lab09_runtime_pin_origin_review_source_timestamp_invalid")
    if not review["reviewer_id"].strip() or review["reviewer_id"].strip() in {owner.strip() for owner in owners}:
        raise ValueError("lab09_runtime_pin_origin_reviewer_not_independent")
    public_key_raw = read_file(public_key_path, MAX_KEY_BYTES)
    key = serialization.load_pem_public_key(public_key_raw)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("lab09_runtime_pin_origin_review_requires_ed25519_public_key")
    key_id = hashlib.sha256(key.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    signature_raw = read_file(signature_path, MAX_BYTES)
    signature = decode_unique_json(signature_raw.decode("utf-8"))
    signature_schema = decode_unique_json((ROOT / "vision/schemas/external-governance-receipt-signature-v1.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(signature_schema).validate(signature)
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != review["review_sha256"] or signature.get("key_id") != key_id):
        raise ValueError("lab09_runtime_pin_origin_review_signature_binding_invalid")
    try:
        key.verify(base64.b64decode(signature["signature_base64"], validate=True),
            f"aetherstack-external-governance-receipt-v1\0{KIND}\0{review['review_sha256']}".encode())
    except (InvalidSignature, binascii.Error, ValueError):
        raise ValueError("lab09_runtime_pin_origin_review_signature_invalid") from None
    trust_raw = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    trust = verify_trust_manifest(trust_raw,
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != review["reviewer_id"]:
        raise ValueError("lab09_runtime_pin_origin_review_trust_owner_mismatch")
    if (issued > instant or expires <= instant or expires <= issued
            or (expires - issued).total_seconds() > MAX_REVIEW_SECONDS):
        raise ValueError("lab09_runtime_pin_origin_review_validity_window_invalid")
    return {"review_sha256": review["review_sha256"], "reviewer_id": review["reviewer_id"],
        "reviewer_key_id": key_id, "trust_manifest_sha256": trust_manifest_sha256,
        "calibration_input_sha256": expected_calibration_input_sha256,
        "reviewed_pins": observed, "reviewed_sources": review["pin_sources"],
        "evidence_file_sha256": {"review": hashlib.sha256(review_raw).hexdigest(),
            "signature": hashlib.sha256(signature_raw).hexdigest(),
            "public_key": hashlib.sha256(public_key_raw).hexdigest(),
            "trust_manifest": hashlib.sha256(trust_raw).hexdigest()},
        "reviewer_receipt_verified": True,
        "runtime_pin_origin_independently_authenticated": False,
        "reviewer_trust_manifest_origin_independently_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--review-id", required=True)
    create.add_argument("--reviewer-id", required=True)
    create.add_argument("--calibration-input-sha256", required=True)
    create.add_argument("--pins-json", type=Path, required=True)
    create.add_argument("--sources-json", type=Path, required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--output", type=Path, required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("--review", type=Path, required=True)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    for name in ("review", "signature", "public-key", "trust-manifest"):
        verify.add_argument("--" + name, type=Path, required=True)
    for name in ("trust-manifest-sha256", "calibration-input-sha256", *(f"{pin.replace('_','-')}-sha256" for pin in PIN_NAMES)):
        verify.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            pins = decode_unique_json(read_file(args.pins_json, MAX_BYTES).decode("utf-8"))
            sources = decode_unique_json(read_file(args.sources_json, MAX_BYTES).decode("utf-8"))
            report = create_review(review_id=args.review_id, reviewer_id=args.reviewer_id,
                calibration_input_sha256=args.calibration_input_sha256, pins=pins,
                sources=sources, valid_for_seconds=args.valid_for_seconds)
            atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "review_sha256": report["review_sha256"]}, sort_keys=True))
            return 0
        if args.command == "sign":
            report = sign_review(review_path=args.review, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": report["artifact_sha256"]}, sort_keys=True))
            return 0
        pins = {name: getattr(args, f"{name}_sha256") for name in PIN_NAMES}
        report = verify_review(review_path=args.review, signature_path=args.signature,
            public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
            trust_manifest_sha256=args.trust_manifest_sha256,
            expected_calibration_input_sha256=args.calibration_input_sha256, expected_pins=pins)
        print(json.dumps(report, sort_keys=True))
        return 0
    except (OSError, UnicodeError, ValueError, ValidationError) as exc:
        print(json.dumps({"verified": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
