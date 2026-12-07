"""Create, sign, and verify an expiring custodian claim for the latest registry checkpoint."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import (  # noqa: E402
    MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, load_checkpoint, read_file, verify_checkpoint,
)
from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

KIND = "decision_review_checkpoint_latest_anchor"
MAX_VALIDITY_SECONDS = 7 * 24 * 60 * 60


def _schema() -> dict:
    return decode_unique_json((ROOT / "vision/schemas/decision-review-checkpoint-latest-anchor-v1.schema.json").read_text())


def create_anchor(checkpoint_path: Path, *, anchor_id: str, custodian_id: str,
                  anchor_reference: str, valid_for_seconds: int, now: datetime | None = None,
                  previous_anchor_path: Path | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("latest_checkpoint_anchor_validity_must_be_between_1_second_and_7_days")
    checkpoint = load_checkpoint(checkpoint_path)
    prior = None
    if previous_anchor_path is not None:
        prior = decode_unique_json(read_file(previous_anchor_path, MAX_BYTES).decode())
        Draft202012Validator(_schema()).validate(prior)
        if canonical_digest({key: value for key, value in prior.items() if key != "receipt_sha256"}) != prior["receipt_sha256"]:
            raise ValueError("previous_latest_checkpoint_anchor_digest_mismatch")
    observed = now or datetime.now(timezone.utc)
    observed = observed.astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.decision-review-checkpoint-latest-anchor/1",
        "anchor_id": anchor_id.strip(), "custodian_id": custodian_id.strip(),
        "anchor_sequence": prior["anchor_sequence"] + 1 if prior else 1,
        "previous_anchor_receipt_sha256": prior["receipt_sha256"] if prior else None,
        "observed_at": observed.isoformat().replace("+00:00", "Z"),
        "valid_until": (observed + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
        "anchor_reference": anchor_reference.strip(),
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"],
        "registry_sha256": checkpoint["registry_sha256"],
        "entry_count": checkpoint["entry_count"], "latest_checkpoint_claim": True,
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def sign_anchor(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("latest_checkpoint_anchor_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("latest_checkpoint_anchor_requires_ed25519_private_key")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode()
    return {
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": receipt["receipt_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode(),
    }


def verify_anchor(receipt_path: Path, signature_path: Path, public_key_path: Path,
                  trust_manifest_path: Path, trust_manifest_sha256: str, *,
                  checkpoint_path: Path, checkpoint_signature_path: Path,
                  checkpoint_public_key_path: Path, registry_path: Path,
                  checkpoint_trust_manifest_path: Path, checkpoint_trust_manifest_sha256: str,
                  previous_anchor_receipt_path: Path | None = None,
                  previous_anchor_signature_path: Path | None = None,
                  previous_anchor_public_key_path: Path | None = None,
                  previous_anchor_trust_manifest_path: Path | None = None,
                  previous_anchor_trust_manifest_sha256: str | None = None,
                  previous_checkpoint_path: Path | None = None,
                  previous_checkpoint_signature_path: Path | None = None,
                  previous_checkpoint_public_key_path: Path | None = None,
                  previous_checkpoint_trust_manifest_path: Path | None = None,
                  previous_checkpoint_trust_manifest_sha256: str | None = None,
                  _verify_succession: bool = True,
                  now: datetime | None = None) -> dict:
    previous_anchor_inputs = (previous_anchor_receipt_path, previous_anchor_signature_path,
                              previous_anchor_public_key_path, previous_anchor_trust_manifest_path)
    previous_checkpoint_inputs = (previous_checkpoint_path, previous_checkpoint_signature_path,
                                  previous_checkpoint_public_key_path, previous_checkpoint_trust_manifest_path)
    if any(value is not None for value in previous_anchor_inputs) and not all(value is not None for value in previous_anchor_inputs):
        raise ValueError("previous_latest_checkpoint_anchor_inputs_must_be_supplied_together")
    if any(value is not None for value in previous_checkpoint_inputs) and not all(value is not None for value in previous_checkpoint_inputs):
        raise ValueError("previous_latest_checkpoint_inputs_must_be_supplied_together")
    if bool(previous_anchor_inputs[0]) != bool(previous_checkpoint_inputs[0]):
        raise ValueError("latest_checkpoint_anchor_successor_requires_previous_anchor_and_checkpoint")
    if previous_anchor_trust_manifest_sha256 is not None and not all(previous_anchor_inputs):
        raise ValueError("previous_latest_checkpoint_anchor_pin_requires_anchor_inputs")
    if previous_checkpoint_trust_manifest_sha256 is not None and not all(previous_checkpoint_inputs):
        raise ValueError("previous_latest_checkpoint_pin_requires_checkpoint_inputs")
    checkpoint_result = verify_checkpoint(
        checkpoint_path, checkpoint_signature_path, checkpoint_public_key_path,
        registry_path, checkpoint_trust_manifest_path, checkpoint_trust_manifest_sha256,
    )
    checkpoint = load_checkpoint(checkpoint_path)
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("latest_checkpoint_anchor_digest_mismatch")
    key_bytes = read_file(public_key_path, MAX_KEY_BYTES)
    public_key = serialization.load_pem_public_key(key_bytes)
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("latest_checkpoint_anchor_requires_ed25519_public_key")
    der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode())
    if (envelope.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or envelope.get("algorithm") != "Ed25519" or envelope.get("artifact_kind") != KIND
            or envelope.get("artifact_sha256") != receipt["receipt_sha256"]
            or envelope.get("key_id") != key_id):
        raise ValueError("latest_checkpoint_anchor_signature_binding_invalid")
    try:
        public_key.verify(base64.b64decode(envelope["signature_base64"], validate=True),
                          f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode())
    except Exception as exc:
        raise ValueError("latest_checkpoint_anchor_signature_invalid") from exc
    trust = verify_trust_manifest(
        read_file(trust_manifest_path, MAX_TRUST_BYTES), expected_sha256=trust_manifest_sha256,
        key_id=key_id, artifact_kind=KIND,
    )
    if trust["owner"] != receipt["custodian_id"]:
        raise ValueError("latest_checkpoint_anchor_signer_owner_mismatch")
    if key_id == checkpoint_result["checkpoint_signer_key_id"] or receipt["custodian_id"] == checkpoint["checkpoint_owner_id"]:
        raise ValueError("latest_checkpoint_anchor_custodian_must_be_distinct")
    bound = (receipt["checkpoint_sha256"] == checkpoint["checkpoint_sha256"]
             and receipt["checkpoint_sequence"] == checkpoint["sequence"]
             and receipt["registry_sha256"] == checkpoint["registry_sha256"]
             and receipt["entry_count"] == checkpoint["entry_count"])
    if not bound:
        raise ValueError("latest_checkpoint_anchor_does_not_bind_supplied_checkpoint")
    observed = datetime.fromisoformat(receipt["observed_at"].replace("Z", "+00:00"))
    valid_until = datetime.fromisoformat(receipt["valid_until"].replace("Z", "+00:00"))
    instant = now or datetime.now(timezone.utc)
    if observed > instant:
        raise ValueError("latest_checkpoint_anchor_observation_is_in_the_future")
    if ((receipt["anchor_sequence"] == 1) != (receipt["previous_anchor_receipt_sha256"] is None)):
        raise ValueError("latest_checkpoint_anchor_sequence_and_predecessor_disagree")
    validity_seconds = (valid_until - observed).total_seconds()
    if validity_seconds <= 0 or validity_seconds > MAX_VALIDITY_SECONDS:
        raise ValueError("latest_checkpoint_anchor_validity_window_invalid")
    succession_status = "root"
    previous_anchor_digest = None
    previous_anchor_sequence = None
    if not _verify_succession:
        succession_status = "not_checked"
    elif receipt["anchor_sequence"] == 1:
        if receipt["previous_anchor_receipt_sha256"] is not None or all(previous_anchor_inputs):
            raise ValueError("latest_checkpoint_anchor_root_must_not_have_predecessor")
    else:
        if not all(previous_anchor_inputs):
            raise ValueError("latest_checkpoint_anchor_successor_requires_predecessor")
        prior_report = verify_anchor(
            previous_anchor_receipt_path, previous_anchor_signature_path,
            previous_anchor_public_key_path, previous_anchor_trust_manifest_path,
            previous_anchor_trust_manifest_sha256 or trust_manifest_sha256,
            checkpoint_path=previous_checkpoint_path,
            checkpoint_signature_path=previous_checkpoint_signature_path,
            checkpoint_public_key_path=previous_checkpoint_public_key_path,
            registry_path=registry_path,
            checkpoint_trust_manifest_path=previous_checkpoint_trust_manifest_path,
            checkpoint_trust_manifest_sha256=previous_checkpoint_trust_manifest_sha256 or checkpoint_trust_manifest_sha256,
            _verify_succession=False,
            now=instant,
        )
        prior_receipt = decode_unique_json(read_file(previous_anchor_receipt_path, MAX_BYTES).decode())
        if receipt["anchor_sequence"] != prior_receipt["anchor_sequence"] + 1:
            raise ValueError("latest_checkpoint_anchor_sequence_does_not_follow_predecessor")
        if receipt["previous_anchor_receipt_sha256"] != prior_report["anchor_receipt_sha256"]:
            raise ValueError("latest_checkpoint_anchor_hash_link_invalid")
        if observed < datetime.fromisoformat(prior_receipt["observed_at"].replace("Z", "+00:00")):
            raise ValueError("latest_checkpoint_anchor_observation_precedes_predecessor")
        succession_status = "verified_successor"
        previous_anchor_digest = prior_report["anchor_receipt_sha256"]
        previous_anchor_sequence = prior_receipt["anchor_sequence"]
    return {
        "valid_anchor": True, "anchor_id": receipt["anchor_id"],
        "anchor_sequence": receipt["anchor_sequence"],
        "succession_status": succession_status,
        "previous_anchor_receipt_sha256": previous_anchor_digest,
        "previous_anchor_sequence": previous_anchor_sequence,
        "anchor_receipt_sha256": receipt["receipt_sha256"], "custodian_id": receipt["custodian_id"],
        "checkpoint_sha256": checkpoint["checkpoint_sha256"], "checkpoint_sequence": checkpoint["sequence"],
        "observed_at": receipt["observed_at"], "valid_until": receipt["valid_until"],
        "freshness_status": "verified_current" if instant < valid_until else "verified_expired",
        "validity_window_seconds": int(validity_seconds), "maximum_validity_window_seconds": MAX_VALIDITY_SECONDS,
        "latest_checkpoint_claim_authenticated": True, "anchor_origin_independently_verified": False,
        "external_storage_independently_observed": False, "authorization_changed": False,
        "production_access_granted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("create")
    create.add_argument("checkpoint", type=Path)
    create.add_argument("--anchor-id", required=True)
    create.add_argument("--custodian-id", required=True)
    create.add_argument("--anchor-reference", required=True)
    create.add_argument("--valid-for-seconds", type=int, required=True)
    create.add_argument("--previous-anchor", type=Path)
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("receipt", type=Path)
    sign.add_argument("--private-key", required=True, type=Path)
    sign.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        value = (create_anchor(args.checkpoint, anchor_id=args.anchor_id, custodian_id=args.custodian_id,
                               anchor_reference=args.anchor_reference, valid_for_seconds=args.valid_for_seconds,
                               previous_anchor_path=args.previous_anchor)
                 if args.action == "create" else sign_anchor(args.receipt, args.private_key))
        from scripts.safe_artifact import atomic_create_artifact
        atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except Exception as exc:
        print(json.dumps({"created": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"created": True, "receipt_sha256": value.get("receipt_sha256", value.get("artifact_sha256")),
                      "authorization_changed": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
