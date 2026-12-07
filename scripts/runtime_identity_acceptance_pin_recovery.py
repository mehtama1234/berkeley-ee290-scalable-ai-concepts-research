#!/usr/bin/env python3
"""Create and verify distinct-operator reviews for acceptance registry pin recovery."""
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
from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file  # noqa: E402
from scripts.runtime_identity_acceptance_registry_checkpoint import create_runtime_pin  # noqa: E402
from scripts.runtime_identity_acceptance_registry_checkpoint import verify_acceptance_checkpoint  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

KIND = "runtime_identity_acceptance_pin_recovery"
DOMAIN = f"aetherstack-external-governance-receipt-v1\0{KIND}\0".encode()
SCHEMA_PATH = ROOT / "vision/schemas/runtime-identity-acceptance-pin-recovery-v1.schema.json"
MAX_REVIEW_SECONDS = 7 * 24 * 60 * 60


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def _distinct_reviewer(checkpoint_report: dict, reviewer_id: str) -> None:
    if (checkpoint_report.get("status") != "verified_current"
            or checkpoint_report.get("checkpoint_signature_verified") is not True
            or checkpoint_report.get("production_access_granted") is not False
            or checkpoint_report.get("authorization_changed") is not False):
        raise ValueError("pin_recovery_requires_verified_current_non_authorizing_checkpoint")
    previous_owners = set(checkpoint_report.get("acceptance_reviewer_ids", []))
    previous_owners.add(checkpoint_report.get("checkpoint_owner_id"))
    if not reviewer_id.strip() or reviewer_id.strip() in previous_owners:
        raise ValueError("pin_recovery_reviewer_must_be_distinct_from_acceptance_and_checkpoint_owners")


def create_recovery_receipt(checkpoint_report: dict, *, environment_id: str, receipt_id: str,
                            reviewer_id: str, recovery_reason: str, rationale: str,
                            trust_manifest_sha256: str, expires_at: str,
                            review_decision: str = "authorize", sequence: int = 1,
                            supersedes_receipt_sha256: str | None = None,
                            previous_pin_path: Path | None = None,
                            now: datetime | None = None) -> dict:
    reviewer_id = reviewer_id.strip()
    _distinct_reviewer(checkpoint_report, reviewer_id)
    if (type(sequence) is not int or sequence < 1
            or ((sequence == 1) != (supersedes_receipt_sha256 is None))):
        raise ValueError("pin_recovery_review_sequence_supersession_invalid")
    if review_decision not in {"authorize", "revoke"}:
        raise ValueError("pin_recovery_review_decision_invalid")
    if recovery_reason not in {"lost", "expired"}:
        raise ValueError("pin_recovery_reason_must_be_lost_or_expired")
    instant = now or datetime.now(timezone.utc)
    prior_digest = None
    if recovery_reason == "lost":
        if previous_pin_path is not None:
            raise ValueError("lost_pin_recovery_must_not_supply_prior_pin")
    else:
        if previous_pin_path is None:
            raise ValueError("expired_pin_recovery_requires_prior_pin_artifact")
        prior_raw = read_file(previous_pin_path, MAX_BYTES)
        prior_pin = decode_unique_json(prior_raw.decode("utf-8"))
        Draft202012Validator(_schema_pin()).validate(prior_pin)
        if (prior_pin["environment_id"] != environment_id
                or prior_pin["registry_sha256"] != checkpoint_report["registry_sha256"]
                or prior_pin["checkpoint_sha256"] != checkpoint_report["checkpoint_sha256"]
                or prior_pin["checkpoint_sequence"] != checkpoint_report["checkpoint_sequence"]
                or prior_pin["acceptance_sequence"] != checkpoint_report["acceptance_sequence"]
                or prior_pin["acceptance_receipt_sha256"] != checkpoint_report["acceptance_receipt_sha256"]):
            raise ValueError("expired_pin_recovery_prior_pin_does_not_match_current_checkpoint")
        if reviewer_id == prior_pin["pinned_by"]:
            raise ValueError("expired_pin_recovery_reviewer_must_differ_from_prior_pin_operator")
        prior_expiry = datetime.fromisoformat(prior_pin["expires_at"].replace("Z", "+00:00"))
        if prior_expiry.tzinfo is None or prior_expiry > instant:
            raise ValueError("pin_recovery_prior_pin_is_not_expired")
        prior_digest = hashlib.sha256(prior_raw).hexdigest()
    expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    reviewed = instant.astimezone(timezone.utc)
    if (expiry.tzinfo is None or expiry <= reviewed
            or (expiry - reviewed).total_seconds() > MAX_REVIEW_SECONDS):
        raise ValueError("pin_recovery_review_expiry_must_be_within_7_days")
    value = {
        "schema": "aetherstack.runtime-identity-acceptance-pin-recovery/1",
        "receipt_id": receipt_id.strip(), "environment_id": environment_id.strip(),
        "sequence": sequence, "supersedes_receipt_sha256": supersedes_receipt_sha256,
        "reviewer_id": reviewer_id, "recovery_reason": recovery_reason,
        "review_decision": review_decision,
        "previous_pin_sha256": prior_digest,
        "registry_sha256": checkpoint_report["registry_sha256"],
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "acceptance_sequence": checkpoint_report["acceptance_sequence"],
        "acceptance_receipt_sha256": checkpoint_report["acceptance_receipt_sha256"],
        "reviewed_at": reviewed.isoformat().replace("+00:00", "Z"), "expires_at": expires_at,
        "rationale": rationale.strip(), "trust_manifest_sha256": trust_manifest_sha256,
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def _schema_pin() -> dict:
    return decode_unique_json((ROOT / "vision/schemas/runtime-identity-acceptance-registry-runtime-pin-v1.schema.json").read_text())


def sign_recovery_receipt(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("pin_recovery_receipt_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("pin_recovery_requires_ed25519_private_key")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": KIND, "artifact_sha256": receipt["receipt_sha256"],
            "key_id": hashlib.sha256(der).hexdigest(),
            "signature_base64": base64.b64encode(key.sign(DOMAIN + receipt["receipt_sha256"].encode())).decode()}


def verify_recovery_receipt(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
                            trust_manifest_path: Path, trust_manifest_sha256: str,
                            checkpoint_report: dict, environment_id: str,
                            previous_pin_path: Path | None = None,
                            now: datetime | None = None) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema()).validate(receipt)
    digest = canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"})
    if digest != receipt["receipt_sha256"]:
        raise ValueError("pin_recovery_receipt_digest_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("pin_recovery_requires_ed25519_public_key")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    if key_id == checkpoint_report.get("checkpoint_signer_key_id"):
        raise ValueError("pin_recovery_signer_key_must_be_distinct_from_checkpoint_signer")
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (envelope.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or envelope.get("algorithm") != "Ed25519" or envelope.get("artifact_kind") != KIND
            or envelope.get("artifact_sha256") != digest or envelope.get("key_id") != key_id):
        raise ValueError("pin_recovery_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(envelope["signature_base64"], validate=True), DOMAIN + digest.encode())
    except (InvalidSignature, ValueError):
        raise ValueError("pin_recovery_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
                                  expected_sha256=trust_manifest_sha256, key_id=key_id,
                                  artifact_kind=KIND)
    if receipt["trust_manifest_sha256"] != trust_manifest_sha256 or trust["owner"] != receipt["reviewer_id"]:
        raise ValueError("pin_recovery_trust_owner_or_digest_mismatch")
    _distinct_reviewer(checkpoint_report, receipt["reviewer_id"])
    exact = {"environment_id": environment_id,
             "registry_sha256": checkpoint_report["registry_sha256"],
             "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
             "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
             "acceptance_sequence": checkpoint_report["acceptance_sequence"],
             "acceptance_receipt_sha256": checkpoint_report["acceptance_receipt_sha256"]}
    if any(receipt.get(field) != expected for field, expected in exact.items()):
        raise ValueError("pin_recovery_receipt_does_not_bind_current_checkpoint")
    reason = receipt["recovery_reason"]
    if reason == "lost":
        if previous_pin_path is not None or receipt["previous_pin_sha256"] is not None:
            raise ValueError("lost_pin_recovery_must_not_bind_prior_pin")
    else:
        if previous_pin_path is None:
            raise ValueError("expired_pin_recovery_requires_prior_pin_artifact")
        raw = read_file(previous_pin_path, MAX_BYTES)
        prior = decode_unique_json(raw.decode("utf-8"))
        Draft202012Validator(_schema_pin()).validate(prior)
        instant = now or datetime.now(timezone.utc)
        expiry = datetime.fromisoformat(prior["expires_at"].replace("Z", "+00:00"))
        if (hashlib.sha256(raw).hexdigest() != receipt["previous_pin_sha256"]
                or prior["environment_id"] != environment_id
                or prior["registry_sha256"] != checkpoint_report["registry_sha256"]
                or prior["checkpoint_sha256"] != checkpoint_report["checkpoint_sha256"]
                or prior["checkpoint_sequence"] != checkpoint_report["checkpoint_sequence"]
                or prior["acceptance_sequence"] != checkpoint_report["acceptance_sequence"]
                or prior["acceptance_receipt_sha256"] != checkpoint_report["acceptance_receipt_sha256"]
                or receipt["reviewer_id"] == prior["pinned_by"]
                or expiry.tzinfo is None or expiry > instant):
            raise ValueError("expired_pin_recovery_prior_pin_evidence_mismatch")
    instant = now or datetime.now(timezone.utc)
    reviewed = datetime.fromisoformat(receipt["reviewed_at"].replace("Z", "+00:00"))
    expiry = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if reviewed.tzinfo is None or expiry.tzinfo is None or reviewed > instant or expiry <= instant or (expiry - reviewed).total_seconds() > MAX_REVIEW_SECONDS:
        raise ValueError("pin_recovery_receipt_expired_or_invalid")
    report_status = ("verified_pin_recovery_review" if receipt["review_decision"] == "authorize"
                     else "verified_pin_recovery_revocation")
    from scripts.runtime_identity_acceptance_pin_recovery_registry import _VerifiedRecoveryReview
    return _VerifiedRecoveryReview({"status": report_status, "receipt_id": receipt["receipt_id"],
            "receipt_sha256": digest, "reviewer_id": receipt["reviewer_id"],
            "sequence": receipt["sequence"],
            "supersedes_receipt_sha256": receipt["supersedes_receipt_sha256"],
            "review_decision": receipt["review_decision"],
            "recovery_reason": reason, "previous_pin_sha256": receipt["previous_pin_sha256"],
            **exact, "expires_at": receipt["expires_at"],
            "signature_verified": True, "distinct_reviewer_verified": True,
            "authorization_changed": False, "production_access_granted": False})


def _add_checkpoint_args(parser, *, include_registry: bool = True) -> None:
    if include_registry:
        parser.add_argument("--registry", type=Path, required=True)
    for name in ("checkpoint", "signature", "public-key", "trust-manifest"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--trust-manifest-sha256", required=True)
    parser.add_argument("--environment-id", required=True)


def _checkpoint_report(args) -> dict:
    return verify_acceptance_checkpoint(
        registry_path=args.registry, checkpoint_path=args.checkpoint,
        signature_path=args.signature, public_key_path=args.public_key,
        trust_manifest_path=args.trust_manifest,
        trust_manifest_sha256=args.trust_manifest_sha256,
        environment_id=args.environment_id,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    _add_checkpoint_args(create)
    create.add_argument("--recovery-registry", type=Path, required=True)
    create.add_argument("--receipt-id", required=True)
    create.add_argument("--reviewer-id", required=True)
    create.add_argument("--reason", choices=["lost", "expired"], required=True)
    create.add_argument("--decision", choices=["authorize", "revoke"], default="authorize")
    create.add_argument("--previous-pin", type=Path)
    create.add_argument("--rationale", required=True)
    create.add_argument("--recovery-trust-manifest-sha256", required=True)
    create.add_argument("--expires-at", required=True)
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("receipt", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    _add_checkpoint_args(verify)
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--recovery-signature", type=Path, required=True)
    verify.add_argument("--recovery-public-key", type=Path, required=True)
    verify.add_argument("--recovery-trust-manifest", type=Path, required=True)
    verify.add_argument("--recovery-trust-manifest-sha256", required=True)
    verify.add_argument("--previous-pin", type=Path)
    verify.add_argument("--output", type=Path)
    index = sub.add_parser("index")
    _add_checkpoint_args(index)
    index.add_argument("--recovery-registry", type=Path, required=True)
    index.add_argument("--receipt", type=Path, required=True)
    index.add_argument("--recovery-signature", type=Path, required=True)
    index.add_argument("--recovery-public-key", type=Path, required=True)
    index.add_argument("--recovery-trust-manifest", type=Path, required=True)
    index.add_argument("--recovery-trust-manifest-sha256", required=True)
    index.add_argument("--previous-pin", type=Path)
    index.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "create":
            report = _checkpoint_report(args)
            from scripts.runtime_identity_acceptance_pin_recovery_registry import reconcile_registry
            prior = reconcile_registry(args.recovery_registry, environment_id=args.environment_id)
            value = create_recovery_receipt(
                report, environment_id=args.environment_id, receipt_id=args.receipt_id,
                reviewer_id=args.reviewer_id, recovery_reason=args.reason,
                review_decision=args.decision,
                rationale=args.rationale, trust_manifest_sha256=args.recovery_trust_manifest_sha256,
                expires_at=args.expires_at, previous_pin_path=args.previous_pin,
                sequence=(prior["head_sequence"] or 0) + 1,
                supersedes_receipt_sha256=prior["head_receipt_sha256"],
            )
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "receipt_sha256": value["receipt_sha256"],
                              "expires_at": value["expires_at"]}, sort_keys=True))
        elif args.command == "sign":
            envelope = sign_recovery_receipt(args.receipt, args.private_key)
            atomic_create_artifact(args.output, (json.dumps(envelope, sort_keys=True) + "\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": envelope["artifact_sha256"]}, sort_keys=True))
        elif args.command in {"verify", "index"}:
            report = _checkpoint_report(args)
            result = verify_recovery_receipt(
                receipt_path=args.receipt, signature_path=args.recovery_signature,
                public_key_path=args.recovery_public_key,
                trust_manifest_path=args.recovery_trust_manifest,
                trust_manifest_sha256=args.recovery_trust_manifest_sha256,
                checkpoint_report=report, environment_id=args.environment_id,
                previous_pin_path=args.previous_pin,
            )
            if args.command == "index":
                from scripts.runtime_identity_acceptance_pin_recovery_registry import append_review, reconcile_registry
                record = append_review(args.recovery_registry, result)
                chain = reconcile_registry(args.recovery_registry, environment_id=args.environment_id)
                result = {**result, "indexed": True, "registry_sequence": record["sequence"],
                          "recovery_head_sequence": chain["head_sequence"],
                          "recovery_registry_sha256": chain["registry_sha256"],
                          "recovery_head_decision": chain["head_decision"]}
            encoded = json.dumps(result, sort_keys=True) + "\n"
            if args.output:
                atomic_create_artifact(args.output, encoded.encode(), mode=0o600)
            print(encoded, end="")
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
