#!/usr/bin/env python3
"""Create, sign, and verify an independent review of external-audit key pins."""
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
from scripts.verify_trial_readiness_export import verify_trust_manifest
from scripts.safe_artifact import atomic_create_artifact
from services.common.strict_json import decode_unique_json

KIND = "external_audit_pin_origin_review"
MAX_REVIEW_SECONDS = 90 * 24 * 60 * 60
PIN_NAMES = ("checkpoint_public_key", "provider_public_key", "attestor_public_key", "custody_trust_manifest")
SCHEMA_PATH = ROOT / "vision/schemas/external-audit-pin-origin-review-v1.schema.json"


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_review(*, review_id: str, reviewer_id: str, inventory_sha256: str,
                  inspection_manifest_sha256: str, pins: dict[str, str], sources: list[dict], valid_for_seconds: int,
                  sequence: int = 1, supersedes_review_sha256: str | None = None,
                  review_action: str = "accept", now: datetime | None = None) -> dict:
    if set(pins) != set(PIN_NAMES):
        raise ValueError("external_audit_pin_review_pins_incomplete")
    if any(not isinstance(pin, str) or len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin) for pin in pins.values()):
        raise ValueError("external_audit_pin_review_pin_invalid")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_REVIEW_SECONDS:
        raise ValueError("external_audit_pin_review_validity_must_be_between_1_second_and_90_days")
    if (type(sequence) is not int or sequence < 1
            or ((sequence == 1) != (supersedes_review_sha256 is None))
            or review_action not in {"accept", "revoke"}):
        raise ValueError("external_audit_pin_review_sequence_or_action_invalid")
    if not isinstance(sources, list) or len(sources) != len(PIN_NAMES):
        raise ValueError("external_audit_pin_review_sources_incomplete")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    entries = []
    for source in sources:
        if not isinstance(source, dict) or set(source) != {"pin_name", "source_reference", "source_owner", "reviewed_at"}:
            raise ValueError("external_audit_pin_review_source_shape_invalid")
        name = source["pin_name"]
        if name not in PIN_NAMES:
            raise ValueError("external_audit_pin_review_source_pin_unknown")
        if not all(isinstance(source[key], str) and source[key].strip() for key in ("source_reference", "source_owner")):
            raise ValueError("external_audit_pin_review_source_reference_invalid")
        if source["source_owner"].strip() == reviewer_id.strip():
            raise ValueError("external_audit_pin_review_reviewer_must_be_independent_of_source_owner")
        reviewed_at = datetime.fromisoformat(source["reviewed_at"].replace("Z", "+00:00"))
        if reviewed_at.tzinfo is None or reviewed_at > instant:
            raise ValueError("external_audit_pin_review_timestamp_invalid")
        entries.append({**source, "pin_sha256": pins[name]})
    if {item["pin_name"] for item in entries} != set(PIN_NAMES):
        raise ValueError("external_audit_pin_review_sources_must_cover_each_pin_once")
    if not isinstance(inventory_sha256, str) or len(inventory_sha256) != 64 or any(c not in "0123456789abcdef" for c in inventory_sha256):
        raise ValueError("external_audit_pin_review_inventory_digest_invalid")
    if not isinstance(inspection_manifest_sha256, str) or len(inspection_manifest_sha256) != 64 or any(c not in "0123456789abcdef" for c in inspection_manifest_sha256):
        raise ValueError("external_audit_pin_review_inspection_digest_invalid")
    value = {
        "schema": "aetherstack.external-audit-pin-origin-review/1",
        "review_id": review_id.strip(), "sequence": sequence,
        "supersedes_review_sha256": supersedes_review_sha256,
        "review_action": review_action, "reviewer_id": reviewer_id.strip(),
        "inventory_sha256": inventory_sha256,
        "inspection_manifest_sha256": inspection_manifest_sha256,
        "pin_sources": sorted(entries, key=lambda item: item["pin_name"]),
        "issued_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
    }
    value["review_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def _load_review(path: Path) -> dict:
    review = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema()).validate(review)
    if canonical_digest({key: value for key, value in review.items() if key != "review_sha256"}) != review["review_sha256"]:
        raise ValueError("external_audit_pin_review_digest_mismatch")
    return review


def sign_review(*, review_path: Path, private_key_path: Path) -> dict:
    review = _load_review(review_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("external_audit_pin_review_requires_ed25519_private_key")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{review['review_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": review["review_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_review(*, review_path: Path, signature_path: Path, public_key_path: Path,
                  trust_manifest_path: Path, trust_manifest_sha256: str,
                  expected_inventory_sha256: str, expected_inspection_manifest_sha256: str,
                  expected_pins: dict[str, str],
                  now: datetime | None = None) -> dict:
    review = _load_review(review_path)
    if review["inventory_sha256"] != expected_inventory_sha256:
        raise ValueError("external_audit_pin_review_inventory_mismatch")
    if review["inspection_manifest_sha256"] != expected_inspection_manifest_sha256:
        raise ValueError("external_audit_pin_review_inspection_mismatch")
    if set(expected_pins) != set(PIN_NAMES):
        raise ValueError("external_audit_pin_review_expected_pins_incomplete")
    observed = {item["pin_name"]: item["pin_sha256"] for item in review["pin_sources"]}
    if observed != expected_pins:
        raise ValueError("external_audit_pin_review_pin_set_mismatch")
    key = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("external_audit_pin_review_requires_ed25519_public_key")
    key_id = hashlib.sha256(key.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != review["review_sha256"] or signature.get("key_id") != key_id):
        raise ValueError("external_audit_pin_review_signature_binding_invalid")
    try:
        key.verify(base64.b64decode(signature["signature_base64"], validate=True),
            f"aetherstack-external-governance-receipt-v1\0{KIND}\0{review['review_sha256']}".encode())
    except (InvalidSignature, ValueError):
        raise ValueError("external_audit_pin_review_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if trust["owner"] != review["reviewer_id"]:
        raise ValueError("external_audit_pin_review_trust_owner_mismatch")
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(review["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(review["expires_at"].replace("Z", "+00:00"))
    if issued.tzinfo is None or expires.tzinfo is None or issued > instant or expires <= instant or expires <= issued or (expires-issued).total_seconds() > MAX_REVIEW_SECONDS:
        raise ValueError("external_audit_pin_review_validity_window_invalid")
    return {"status": "verified_reviewer_receipt", "review_sha256": review["review_sha256"],
        "review_id": review["review_id"], "reviewer_id": review["reviewer_id"],
        "review_sequence": review["sequence"], "supersedes_review_sha256": review["supersedes_review_sha256"],
        "review_action": review["review_action"],
        "reviewer_key_id": key_id, "trust_manifest_sha256": trust_manifest_sha256,
        "inventory_sha256": expected_inventory_sha256, "reviewed_pin_count": len(observed),
        "reviewed_pins": observed,
        "reviewed_sources": [{key: item[key] for key in (
            "pin_name", "pin_sha256", "source_reference", "source_owner", "reviewed_at")}
            for item in review["pin_sources"]],
        "inspection_manifest_sha256": review["inspection_manifest_sha256"],
        "reviewer_receipt_verified": True,
        "pin_origin_independently_verified": False, "provider_identity_independently_verified": False,
        "external_retention_verified": False, "production_access_granted": False, "deployment_triggered": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--review-id", required=True)
    create.add_argument("--reviewer-id", required=True)
    create.add_argument("--inventory-sha256", required=True)
    create.add_argument("--inspection-manifest-sha256", required=True)
    create.add_argument("--pins-json", required=True, type=Path)
    create.add_argument("--sources-json", required=True, type=Path)
    create.add_argument("--valid-for-seconds", required=True, type=int)
    create.add_argument("--sequence", type=int, default=1)
    create.add_argument("--supersedes-review-sha256")
    create.add_argument("--review-action", choices=("accept", "revoke"), default="accept")
    create.add_argument("--output", required=True, type=Path)
    sign = commands.add_parser("sign")
    sign.add_argument("--review", required=True, type=Path)
    sign.add_argument("--private-key", required=True, type=Path)
    sign.add_argument("--output", required=True, type=Path)
    verify = commands.add_parser("verify")
    for name in ("review", "signature", "public-key", "trust-manifest"):
        verify.add_argument("--" + name, required=True, type=Path)
    for name in ("trust-manifest-sha256", "inventory-sha256", "inspection-manifest-sha256", *(f"{pin.replace('_', '-')}-sha256" for pin in PIN_NAMES)):
        verify.add_argument("--" + name, required=True)
    register = commands.add_parser("register")
    for name in ("review", "signature", "public-key", "trust-manifest"):
        register.add_argument("--" + name, required=True, type=Path)
    for name in ("trust-manifest-sha256", "inventory-sha256", "inspection-manifest-sha256", *(f"{pin.replace('_', '-')}-sha256" for pin in PIN_NAMES)):
        register.add_argument("--" + name, required=True)
    register.add_argument("--registry", required=True, type=Path)
    register.add_argument("--policy-rotation-authorization", type=Path)
    register.add_argument("--policy-rotation-signature", type=Path)
    register.add_argument("--policy-rotation-public-key", type=Path)
    register.add_argument("--policy-rotation-old-trust-manifest", type=Path)
    register.add_argument("--rotation-evidence-bundle", type=Path)
    register.add_argument("--rotation-evidence-bundle-sha256")
    register.add_argument("--rotation-evidence-bundle-reference")
    register.add_argument("--inventory", type=Path)
    register.add_argument("--inspection-manifest", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "create":
            pins = decode_unique_json(read_file(args.pins_json, MAX_BYTES).decode("utf-8"))
            sources = decode_unique_json(read_file(args.sources_json, MAX_BYTES).decode("utf-8"))
            report = create_review(review_id=args.review_id, reviewer_id=args.reviewer_id,
                inventory_sha256=args.inventory_sha256,
                inspection_manifest_sha256=args.inspection_manifest_sha256,
                pins=pins, sources=sources,
                valid_for_seconds=args.valid_for_seconds, sequence=args.sequence,
                supersedes_review_sha256=args.supersedes_review_sha256,
                review_action=args.review_action)
            raw = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
            atomic_create_artifact(args.output, raw, mode=0o600)
            print(json.dumps({"created": True, "review_sha256": report["review_sha256"],
                "pin_origin_independently_verified": False}, sort_keys=True))
        elif args.command == "sign":
            report = sign_review(review_path=args.review, private_key_path=args.private_key)
            atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": report["artifact_sha256"]}, sort_keys=True))
        else:
            pins = {name: getattr(args, f"{name}_sha256") for name in PIN_NAMES}
            report = verify_review(review_path=args.review, signature_path=args.signature,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                expected_inventory_sha256=args.inventory_sha256,
                expected_inspection_manifest_sha256=args.inspection_manifest_sha256,
                expected_pins=pins)
            if args.command == "register":
                from scripts.external_audit_pin_review_registry import append_verified_review, validate_registry
                rotation_args = (args.policy_rotation_authorization, args.policy_rotation_signature,
                    args.policy_rotation_public_key, args.policy_rotation_old_trust_manifest)
                bundle_args = (args.rotation_evidence_bundle, args.rotation_evidence_bundle_sha256,
                    args.rotation_evidence_bundle_reference, args.inventory, args.inspection_manifest)
                if any(rotation_args) and not all(rotation_args):
                    raise ValueError("external_audit_pin_policy_rotation_inputs_must_be_complete")
                if any(bundle_args) and not all(bundle_args):
                    raise ValueError("external_audit_pin_rotation_bundle_inputs_must_be_complete")
                records = validate_registry(read_file(args.registry, MAX_BYTES) if args.registry.exists() else b"")
                prior = records[-1] if records else None
                if prior and (prior["trust_manifest_sha256"] != report["trust_manifest_sha256"]
                        or prior["reviewer_key_id"] != report["reviewer_key_id"]):
                    if not all(rotation_args):
                        raise ValueError("external_audit_pin_policy_rotation_authorization_required")
                    from scripts.external_audit_pin_policy_rotation import verify_authorization
                    proposed_bindings = {
                        "previous_policy_sha256": prior["trust_manifest_sha256"],
                        "next_policy_sha256": report["trust_manifest_sha256"],
                        "previous_reviewer_key_id": prior["reviewer_key_id"],
                        "next_reviewer_key_id": report["reviewer_key_id"],
                        "previous_review_sha256": prior["review_sha256"],
                        "next_review_sha256": report["review_sha256"],
                        "inventory_sha256": report["inventory_sha256"],
                        "inspection_manifest_sha256": report["inspection_manifest_sha256"],
                    }
                    report["policy_rotation_authorization"] = verify_authorization(
                        authorization_path=args.policy_rotation_authorization,
                        signature_path=args.policy_rotation_signature,
                        public_key_path=args.policy_rotation_public_key,
                        trust_manifest_path=args.policy_rotation_old_trust_manifest,
                        trust_manifest_sha256=prior["trust_manifest_sha256"],
                        expected_bindings=proposed_bindings,
                        expected_sequence=report["review_sequence"],
                        expected_authorizer_id=prior["reviewer_id"])
                    if not all(bundle_args):
                        raise ValueError("external_audit_pin_rotation_bundle_required")
                    from scripts.external_audit_pin_rotation_evidence_bundle import verify_bundle
                    registry_raw = read_file(args.registry, MAX_BYTES) if args.registry.exists() else b""
                    bundle_report = verify_bundle(bundle_dir=args.rotation_evidence_bundle,
                        expected_bundle_sha256=args.rotation_evidence_bundle_sha256,
                        expected_previous_registry_sha256=hashlib.sha256(registry_raw).hexdigest(),
                        expected_authorization_sha256=report["policy_rotation_authorization"]["authorization_sha256"],
                        expected_review_sha256=report["review_sha256"])
                    by_role = bundle_report["artifact_sha256_by_role"]
                    paths = {"authorization": args.policy_rotation_authorization,
                        "authorization_signature": args.policy_rotation_signature,
                        "proposed_review": args.review, "proposed_review_signature": args.signature,
                        "previous_reviewer_public_key": args.policy_rotation_public_key,
                        "previous_policy": args.policy_rotation_old_trust_manifest,
                        "next_reviewer_public_key": args.public_key, "next_policy": args.trust_manifest,
                        "inventory": args.inventory, "inspection_manifest": args.inspection_manifest}
                    for role, path in paths.items():
                        if hashlib.sha256(read_file(path, MAX_BYTES)).hexdigest() != by_role[role]:
                            raise ValueError("external_audit_pin_rotation_bundle_cli_input_mismatch")
                    inventory_value = decode_unique_json(read_file(args.inventory, MAX_BYTES).decode("utf-8"))
                    if (inventory_value.get("inventory_sha256") != report["inventory_sha256"]
                            or hashlib.sha256(read_file(args.inspection_manifest, MAX_BYTES)).hexdigest()
                            != report["inspection_manifest_sha256"]):
                        raise ValueError("external_audit_pin_rotation_bundle_evidence_mismatch")
                    report["policy_rotation_bundle_sha256"] = bundle_report["bundle_sha256"]
                    report["policy_rotation_bundle_reference"] = args.rotation_evidence_bundle_reference
                elif any(bundle_args):
                    raise ValueError("external_audit_pin_rotation_bundle_without_transition")
                record = append_verified_review(args.registry, report)
                registry_raw = read_file(args.registry, MAX_BYTES)
                print(json.dumps({"registered": True, "sequence": record["sequence"],
                    "review_sha256": record["review_sha256"],
                    "registry_sha256": hashlib.sha256(registry_raw).hexdigest(),
                    "pin_origin_independently_verified": False}, sort_keys=True))
            else:
                print(json.dumps({"ok": True, **report}, sort_keys=True))
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc),
            "pin_origin_independently_verified": False, "provider_identity_independently_verified": False,
            "external_retention_verified": False, "production_access_granted": False,
            "deployment_triggered": False}, sort_keys=True))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
