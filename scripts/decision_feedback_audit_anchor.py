#!/usr/bin/env python3
"""Create and verify detached Ed25519 anchors for tenant feedback audit proofs.

An anchor is evidence signed by the supplied custodian key. It becomes an
independent anchor only when operators obtain that key pin and anchor through
an independently controlled channel and retain the latest sequence safely.
"""
from __future__ import annotations

import base64
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import canonical_digest, read_file, MAX_KEY_BYTES
from services.common.private_files import read_private_file_no_follow
from services.common.strict_json import decode_unique_json
from scripts.safe_artifact import atomic_create_artifact

SCHEMA_PATH = ROOT / "vision/schemas/decision-feedback-audit-anchor-v1.schema.json"
SCHEMA_ID = "aetherstack.decision-feedback-audit-anchor/1"
DOMAIN = b"aetherstack-decision-feedback-audit-anchor-v1\0"
def _validate_anchor(anchor: object) -> dict:
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(anchor)
    if canonical_digest({k: v for k, v in anchor.items() if k not in {"anchor_sha256", "signature"}}) != anchor["anchor_sha256"]:
        raise ValueError("feedback_audit_anchor_digest_mismatch")
    return anchor


def _validate_proof(proof: object) -> dict:
    schema_path = ROOT / "vision/schemas/decision-feedback-audit-proof-v1.schema.json"
    Draft202012Validator(decode_unique_json(schema_path.read_text(encoding="utf-8"))).validate(proof)
    unsigned_proof = {k: v for k, v in proof.items() if k != "proof_sha256"}
    if canonical_digest(unsigned_proof) != proof["proof_sha256"]:
        raise ValueError("feedback_audit_proof_digest_mismatch")
    event = proof["audit_event"]
    unsigned_event = {k: v for k, v in event.items() if k != "event_hash"}
    event_digest = hashlib.sha256(json.dumps(unsigned_event, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if event_digest != event["event_hash"]:
        raise ValueError("feedback_audit_proof_event_hash_mismatch")
    if (event["tenant_id"] != proof["tenant_id"] or event["details"]["report_sha256"] != proof["report_sha256"]
            or proof["predecessor"]["audit_id"] != event["audit_id"] - 1
            or proof["predecessor"]["event_hash"] != event["previous_hash"]
            or proof["current_chain_head"]["audit_id"] < event["audit_id"]
            or proof["audit_chain_event_count"] < proof["current_chain_head"]["audit_id"]
            or (proof["current_chain_head"]["audit_id"] == event["audit_id"]
                and proof["current_chain_head"]["event_hash"] != event["event_hash"])):
        raise ValueError("feedback_audit_proof_chain_binding_mismatch")
    return proof


def create_anchor(proof: object, custodian_id: str, private_key_path: Path, *,
                  sequence: int, previous_anchor: dict | None = None,
                  key_transition: dict | None = None, transition_key_inputs: dict | None = None, now=None) -> dict:
    checked = _validate_proof(proof)
    owner = custodian_id.strip()
    if not owner or len(owner) > 200:
        raise ValueError("feedback_audit_anchor_custodian_invalid")
    if not isinstance(sequence, int) or sequence < 1:
        raise ValueError("feedback_audit_anchor_sequence_invalid")
    previous_digest = None
    if previous_anchor is None:
        if sequence != 1:
            raise ValueError("feedback_audit_anchor_previous_required")
        if key_transition is not None or transition_key_inputs is not None:
            raise ValueError("feedback_audit_anchor_transition_without_predecessor")
    else:
        previous = _validate_anchor(previous_anchor)
        if sequence != previous["sequence"] + 1:
            raise ValueError("feedback_audit_anchor_sequence_not_monotonic")
        head = checked["current_chain_head"]
        if (head["audit_id"] < previous["audit_chain_head_id"]
                or (head["audit_id"] == previous["audit_chain_head_id"]
                    and head["event_hash"] != previous["audit_chain_head_hash"])):
            raise ValueError("feedback_audit_anchor_audit_head_regressed")
        previous_digest = previous["anchor_sha256"]
    if Path(private_key_path).resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("feedback_audit_anchor_private_key_must_be_outside_repository")
    key = serialization.load_pem_private_key(
        read_private_file_no_follow(private_key_path, max_bytes=MAX_KEY_BYTES), password=None,
    )
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("feedback_audit_anchor_requires_ed25519_private_key")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    transition_sha256 = None
    if previous_anchor is not None:
        previous_key_id = previous_anchor["signature"]["key_id"]
        if key_id == previous_key_id:
            if key_transition is not None or transition_key_inputs is not None:
                raise ValueError("feedback_audit_anchor_transition_not_required")
            if previous_anchor["custodian_id"] != owner:
                raise ValueError("feedback_audit_anchor_custodian_changed_without_transition")
            try:
                key.public_key().verify(
                    base64.b64decode(previous_anchor["signature"]["signature_base64"], validate=True),
                    DOMAIN + previous_anchor["anchor_sha256"].encode(),
                )
            except (InvalidSignature, ValueError):
                raise ValueError("feedback_audit_anchor_signature_invalid") from None
        else:
            if key_transition is None or not isinstance(transition_key_inputs, dict):
                raise ValueError("feedback_audit_anchor_custodian_changed_without_transition")
            from scripts.feedback_anchor_key_transition import verify_transition
            required = {
                "previous_public_key_path", "previous_public_key_sha256",
                "successor_public_key_path", "successor_public_key_sha256",
                "reviewer_public_key_path", "reviewer_public_key_sha256", "expected_transition_sha256",
            }
            if not required.issubset(transition_key_inputs):
                raise ValueError("feedback_audit_anchor_transition_verification_inputs_incomplete")
            if (key_transition.get("successor_key_id") != key_id
                    or key_transition.get("successor_custodian_id") != owner
                    or key_transition.get("previous_anchor_sha256") != previous_anchor["anchor_sha256"]):
                raise ValueError("feedback_audit_anchor_transition_does_not_bind_successor")
            verified_transition = verify_transition(
                key_transition, previous_anchor,
                previous_public_key_path=transition_key_inputs["previous_public_key_path"],
                previous_public_key_sha256=transition_key_inputs["previous_public_key_sha256"],
                successor_public_key_path=transition_key_inputs["successor_public_key_path"],
                successor_public_key_sha256=transition_key_inputs["successor_public_key_sha256"],
                reviewer_public_key_path=transition_key_inputs["reviewer_public_key_path"],
                reviewer_public_key_sha256=transition_key_inputs["reviewer_public_key_sha256"],
                expected_transition_sha256=transition_key_inputs["expected_transition_sha256"], now=now,
            )
            if verified_transition["effective"] is not True:
                raise ValueError("feedback_audit_anchor_transition_not_yet_effective")
            transition_sha256 = verified_transition["transition_sha256"]
    value = {
        "schema": SCHEMA_ID,
        "custodian_id": owner,
        "sequence": sequence,
        "created_at": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "previous_anchor_sha256": previous_digest,
        "proof_sha256": checked["proof_sha256"],
        "tenant_id": checked["tenant_id"],
        "report_sha256": checked["report_sha256"],
        "audit_event_id": checked["audit_event"]["audit_id"],
        "audit_event_hash": checked["audit_event"]["event_hash"],
        "audit_chain_head_id": checked["current_chain_head"]["audit_id"],
        "audit_chain_head_hash": checked["current_chain_head"]["event_hash"],
    }
    if transition_sha256 is not None:
        value["key_transition_sha256"] = transition_sha256
    value["anchor_sha256"] = canonical_digest(value)
    signature = key.sign(DOMAIN + value["anchor_sha256"].encode())
    value["signature"] = {
        "algorithm": "Ed25519",
        "key_id": key_id,
        "signature_base64": base64.b64encode(signature).decode("ascii"),
    }
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(value)
    return value


def verify_anchor_signature(anchor: object, public_key_path: Path, expected_public_key_sha256: str, *,
                            expected_anchor_sha256: str | None = None) -> tuple[dict, str]:
    checked = _validate_anchor(anchor)
    raw_public = read_file(public_key_path, MAX_KEY_BYTES)
    if hashlib.sha256(raw_public).hexdigest() != expected_public_key_sha256:
        raise ValueError("feedback_audit_anchor_public_key_pin_mismatch")
    public = serialization.load_pem_public_key(raw_public)
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("feedback_audit_anchor_requires_ed25519_public_key")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    if checked["signature"]["key_id"] != key_id:
        raise ValueError("feedback_audit_anchor_signer_key_mismatch")
    try:
        public.verify(base64.b64decode(checked["signature"]["signature_base64"], validate=True),
                      DOMAIN + checked["anchor_sha256"].encode())
    except (InvalidSignature, ValueError):
        raise ValueError("feedback_audit_anchor_signature_invalid") from None
    if expected_anchor_sha256 is not None and checked["anchor_sha256"] != expected_anchor_sha256:
        raise ValueError("feedback_audit_anchor_latest_pin_mismatch")
    return checked, key_id


def verify_anchor(anchor: object, public_key_path: Path, expected_public_key_sha256: str, *,
                  previous_anchor: dict | None = None, expected_anchor_sha256: str | None = None,
                  key_transition: dict | None = None, transition_key_inputs: dict | None = None) -> dict:
    checked, key_id = verify_anchor_signature(anchor, public_key_path, expected_public_key_sha256,
                                              expected_anchor_sha256=expected_anchor_sha256)
    if previous_anchor is None:
        if checked["sequence"] != 1 or checked["previous_anchor_sha256"] is not None:
            raise ValueError("feedback_audit_anchor_previous_required")
        if key_transition is not None or checked.get("key_transition_sha256") is not None:
            raise ValueError("feedback_audit_anchor_transition_without_predecessor")
    else:
        previous = _validate_anchor(previous_anchor)
        if (checked["sequence"] != previous["sequence"] + 1
                or checked["previous_anchor_sha256"] != previous["anchor_sha256"]
                or checked["audit_chain_head_id"] < previous["audit_chain_head_id"]
                or (checked["audit_chain_head_id"] == previous["audit_chain_head_id"]
                    and checked["audit_chain_head_hash"] != previous["audit_chain_head_hash"])):
            raise ValueError("feedback_audit_anchor_history_discontinuity")
        if key_id == previous["signature"]["key_id"]:
            if key_transition is not None or checked.get("key_transition_sha256") is not None:
                raise ValueError("feedback_audit_anchor_transition_not_required")
            if checked["custodian_id"] != previous["custodian_id"]:
                raise ValueError("feedback_audit_anchor_custodian_changed_without_transition")
            verify_anchor_signature(previous, public_key_path, expected_public_key_sha256,
                                    expected_anchor_sha256=previous["anchor_sha256"])
        else:
            if key_transition is None or transition_key_inputs is None:
                raise ValueError("feedback_audit_anchor_custodian_changed_without_transition")
            from scripts.feedback_anchor_key_transition import verify_transition
            required = {
                "previous_public_key_path", "previous_public_key_sha256",
                "successor_public_key_path", "successor_public_key_sha256",
                "reviewer_public_key_path", "reviewer_public_key_sha256", "expected_transition_sha256",
            }
            if (not required.issubset(transition_key_inputs)
                    or checked.get("key_transition_sha256") != key_transition.get("transition_sha256")
                    or key_transition.get("successor_key_id") != key_id
                    or key_transition.get("successor_custodian_id") != checked["custodian_id"]
                    or key_transition.get("previous_anchor_sha256") != previous["anchor_sha256"]):
                raise ValueError("feedback_audit_anchor_transition_does_not_bind_successor")
            verified_transition = verify_transition(
                key_transition, previous,
                previous_public_key_path=transition_key_inputs["previous_public_key_path"],
                previous_public_key_sha256=transition_key_inputs["previous_public_key_sha256"],
                successor_public_key_path=transition_key_inputs["successor_public_key_path"],
                successor_public_key_sha256=transition_key_inputs["successor_public_key_sha256"],
                reviewer_public_key_path=transition_key_inputs["reviewer_public_key_path"],
                reviewer_public_key_sha256=transition_key_inputs["reviewer_public_key_sha256"],
                expected_transition_sha256=transition_key_inputs["expected_transition_sha256"],
            )
            if verified_transition["effective"] is not True:
                raise ValueError("feedback_audit_anchor_transition_not_yet_effective")
    return {
        "valid_signature": True,
        "anchor_sha256": checked["anchor_sha256"],
        "sequence": checked["sequence"],
        "key_id": key_id,
        "key_transition_verified": bool(key_transition is not None),
        "latest_anchor_pin_checked": expected_anchor_sha256 is not None,
        "history_continuity_checked": previous_anchor is not None or checked["sequence"] == 1,
        "issuer_authenticated": False,
        "independent_durability_verified": False,
        "anti_rollback_protection": expected_anchor_sha256 is not None,
        "production_access_granted": False,
    }


def _load_object(path: Path, limit: int = 2 * 1024 * 1024) -> dict:
    value = decode_unique_json(read_file(path, limit).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("feedback_audit_anchor_input_must_be_object")
    return value


def _transition_inputs(args) -> dict | None:
    values = {
        "key_transition": getattr(args, "key_transition", None),
        "previous_public_key_path": getattr(args, "previous_public_key", None),
        "previous_public_key_sha256": getattr(args, "previous_public_key_sha256", None),
        "successor_public_key_path": getattr(args, "successor_public_key", None),
        "successor_public_key_sha256": getattr(args, "successor_public_key_sha256", None),
        "reviewer_public_key_path": getattr(args, "reviewer_public_key", None),
        "reviewer_public_key_sha256": getattr(args, "reviewer_public_key_sha256", None),
        "expected_transition_sha256": getattr(args, "expected_transition_sha256", None),
    }
    supplied = [value is not None for value in values.values()]
    if not any(supplied):
        return None
    if not all(supplied):
        raise ValueError("feedback_audit_anchor_transition_verification_inputs_incomplete")
    transition = _load_object(values.pop("key_transition"))
    return {"key_transition": transition, "transition_key_inputs": values}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--proof", required=True, type=Path)
    create.add_argument("--custodian-id", required=True)
    create.add_argument("--sequence", required=True, type=int)
    create.add_argument("--private-key", required=True, type=Path)
    create.add_argument("--previous-anchor", type=Path)
    create.add_argument("--key-transition", type=Path)
    create.add_argument("--previous-public-key", type=Path)
    create.add_argument("--previous-public-key-sha256")
    create.add_argument("--successor-public-key", type=Path)
    create.add_argument("--successor-public-key-sha256")
    create.add_argument("--reviewer-public-key", type=Path)
    create.add_argument("--reviewer-public-key-sha256")
    create.add_argument("--expected-transition-sha256")
    create.add_argument("--output", required=True, type=Path)
    verify = sub.add_parser("verify")
    verify.add_argument("anchor", type=Path)
    verify.add_argument("--public-key", required=True, type=Path)
    verify.add_argument("--public-key-sha256", required=True)
    verify.add_argument("--expected-anchor-sha256", required=True)
    verify.add_argument("--previous-anchor", type=Path)
    verify.add_argument("--key-transition", type=Path)
    verify.add_argument("--previous-public-key", type=Path)
    verify.add_argument("--previous-public-key-sha256")
    verify.add_argument("--successor-public-key", type=Path)
    verify.add_argument("--successor-public-key-sha256")
    verify.add_argument("--reviewer-public-key", type=Path)
    verify.add_argument("--reviewer-public-key-sha256")
    verify.add_argument("--expected-transition-sha256")
    args = parser.parse_args()
    try:
        if args.command == "create":
            previous = _load_object(args.previous_anchor) if args.previous_anchor else None
            transition_args = _transition_inputs(args)
            anchor = create_anchor(_load_object(args.proof), args.custodian_id, args.private_key,
                                   sequence=args.sequence, previous_anchor=previous,
                                   **(transition_args or {}))
            atomic_create_artifact(args.output, (json.dumps(anchor, sort_keys=True, separators=(",", ":")) + "\n").encode(), mode=0o600)
            result = {"created": True, "anchor_sha256": anchor["anchor_sha256"], "sequence": anchor["sequence"],
                      "custodian_id_claim": anchor["custodian_id"], "output": str(args.output),
                      "external_durability_verified": False, "anti_rollback_protection": False}
        else:
            previous = _load_object(args.previous_anchor) if args.previous_anchor else None
            transition_args = _transition_inputs(args)
            result = verify_anchor(_load_object(args.anchor), args.public_key, args.public_key_sha256,
                                   previous_anchor=previous, expected_anchor_sha256=args.expected_anchor_sha256,
                                   **(transition_args or {}))
        print(json.dumps({"ok": True, **result}, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc), "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
