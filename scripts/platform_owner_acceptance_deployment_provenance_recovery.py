#!/usr/bin/env python3
"""Authorize exact-snapshot recovery for deployment provenance registry and origin pin."""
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
from scripts.decision_review_registry_checkpoint import (  # noqa: E402
    MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, load_checkpoint, read_file, verify_checkpoint,
)
from scripts.platform_owner_acceptance_deployment_provenance import (  # noqa: E402
    KIND as PROVENANCE_KIND, SCHEMA_PATH as PROVENANCE_SCHEMA_PATH, _canonical,
    create_runtime_pin, reconcile_registry, verify_attestation,
)
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

KIND = "platform_owner_acceptance_deployment_provenance_recovery"
DOMAIN = f"aetherstack-external-governance-receipt-v1\0{KIND}\0".encode()
SCHEMA_PATH = ROOT / "vision/schemas/platform-owner-acceptance-deployment-provenance-recovery-v1.schema.json"
MAX_RECOVERY_SECONDS = 7 * 24 * 60 * 60


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def checkpoint_snapshot_report(*, snapshot_path: Path, checkpoint_path: Path,
        signature_path: Path, public_key_path: Path, trust_manifest_path: Path,
        trust_manifest_sha256: str, environment_id: str) -> dict:
    signer = verify_checkpoint(checkpoint_path, signature_path, public_key_path,
        snapshot_path, trust_manifest_path, trust_manifest_sha256)
    checkpoint = load_checkpoint(checkpoint_path)
    state = reconcile_registry(snapshot_path, environment_id=environment_id)
    if (state["registry_sha256"] != checkpoint["registry_sha256"]
            or state["entry_count"] != checkpoint["entry_count"]):
        raise ValueError("recovery_snapshot_does_not_match_exact_signed_checkpoint")
    if not state["head_attestation_sha256"]:
        raise ValueError("recovery_checkpoint_snapshot_has_no_provenance_head")
    return {"status": "verified_current", "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"], "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": signer["checkpoint_signer_key_id"],
        "trust_manifest_sha256": trust_manifest_sha256, "registry_sha256": state["registry_sha256"],
        "registry_entry_count": state["entry_count"], "head_sequence": state["head_sequence"],
        "registry_sequence": state["head_sequence"],
        "registry_head_record_sha256": state["head_record_sha256"],
        "head_attestation_sha256": state["head_attestation_sha256"], "head_decision": state["head_decision"],
        "head_reviewer_id": state["head_reviewer_id"], "head_expires_at": state["head_expires_at"],
        "environment_id": environment_id,
        "production_access_granted": False, "authorization_changed": False}


def create_recovery_receipt(*, checkpoint_report: dict, provenance_report: dict | None = None,
        receipt_id: str, reviewer_id: str, reason: str, trust_manifest_sha256: str,
        expires_at: str, previous_pin_path: Path | None = None,
        now: datetime | None = None) -> dict:
    if provenance_report is None:
        provenance_report = {"status": "authorize_current" if checkpoint_report.get("head_decision") == "authorize" else "revoked_current",
            "registry_sha256": checkpoint_report.get("registry_sha256"),
            "attestation_sha256": checkpoint_report.get("head_attestation_sha256"),
            "reviewer_id": checkpoint_report.get("head_reviewer_id"),
            "environment_id": checkpoint_report.get("environment_id"), "production_access_granted": False}
    if (checkpoint_report.get("status") != "verified_current"
            or provenance_report.get("status") not in {"authorize_current", "revoked_current"}
            or checkpoint_report.get("registry_sha256") != provenance_report.get("registry_sha256")
            or checkpoint_report.get("head_attestation_sha256") != provenance_report.get("attestation_sha256")
            or checkpoint_report.get("production_access_granted") is not False
            or provenance_report.get("production_access_granted") is not False):
        raise ValueError("recovery_requires_current_signed_registry_checkpoint_and_head")
    reviewer = reviewer_id.strip()
    if (not reviewer or reviewer in {checkpoint_report["checkpoint_owner_id"], provenance_report["reviewer_id"]}
            or checkpoint_report["checkpoint_signer_key_id"] == provenance_report["signer_key_id"]):
        raise ValueError("recovery_reviewer_and_signer_must_be_distinct_from_checkpoint_and_provenance_custodians")
    if reason not in {"lost", "expired"}:
        raise ValueError("recovery_reason_must_be_lost_or_expired")
    instant = now or datetime.now(timezone.utc)
    prior_digest = None
    if reason == "lost":
        if previous_pin_path is not None:
            raise ValueError("lost_origin_pin_recovery_must_not_supply_previous_pin")
    else:
        if previous_pin_path is None:
            raise ValueError("expired_origin_pin_recovery_requires_previous_pin")
        raw = read_file(previous_pin_path, MAX_BYTES)
        pin = decode_unique_json(raw.decode("utf-8"))
        Draft202012Validator(decode_unique_json((ROOT / "vision/schemas/platform-owner-acceptance-deployment-origin-pin-v1.schema.json").read_text())).validate(pin)
        expected = {"environment_id": provenance_report["environment_id"],
            "attestation_sha256": provenance_report["attestation_sha256"],
            "registry_sha256": checkpoint_report["registry_sha256"],
            "registry_sequence": checkpoint_report["registry_sequence"],
            "registry_head_record_sha256": checkpoint_report["registry_head_record_sha256"],
            "registry_checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
            "registry_checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
            "registry_checkpoint_trust_manifest_sha256": checkpoint_report["trust_manifest_sha256"],
            "decision": checkpoint_report["head_decision"]}
        if any(pin.get(k) != value for k, value in expected.items()):
            raise ValueError("expired_origin_pin_does_not_match_checkpointed_head")
        expiry = datetime.fromisoformat(pin["expires_at"].replace("Z", "+00:00"))
        if expiry.tzinfo is None or expiry > instant or pin["pinned_by"] == reviewer:
            raise ValueError("expired_origin_pin_not_expired_or_reviewer_not_distinct")
        prior_digest = hashlib.sha256(raw).hexdigest()
    expires = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    if (expires.tzinfo is None or expires <= instant or (expires - instant).total_seconds() > MAX_RECOVERY_SECONDS):
        raise ValueError("recovery_receipt_expiry_must_be_within_7_days")
    value = {"schema": "aetherstack.platform-owner-acceptance-deployment-provenance-recovery/1",
        "receipt_id": receipt_id.strip(), "environment_id": provenance_report["environment_id"],
        "reviewer_id": reviewer, "reason": reason,
        "registry_sha256": checkpoint_report["registry_sha256"],
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "head_attestation_sha256": checkpoint_report["head_attestation_sha256"],
        "head_decision": checkpoint_report["head_decision"], "previous_pin_sha256": prior_digest,
        "trust_manifest_sha256": trust_manifest_sha256,
        "issued_at": instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "expires_at": expires.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}
    value["receipt_sha256"] = hashlib.sha256(_canonical(value)).hexdigest()
    Draft202012Validator(_schema()).validate(value)
    return value


def sign_recovery_receipt(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    digest = hashlib.sha256(_canonical({k: v for k, v in receipt.items() if k != "receipt_sha256"})).hexdigest()
    if digest != receipt["receipt_sha256"]:
        raise ValueError("recovery_receipt_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("recovery_requires_ed25519_private_key")
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": digest, "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(DOMAIN + digest.encode())).decode()}


def verify_recovery_receipt(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, checkpoint_report: dict,
        provenance_report: dict, previous_pin_path: Path | None = None,
        now: datetime | None = None) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    digest = hashlib.sha256(_canonical({k: v for k, v in receipt.items() if k != "receipt_sha256"})).hexdigest()
    if digest != receipt["receipt_sha256"]:
        raise ValueError("recovery_receipt_digest_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("recovery_requires_ed25519_public_key")
    key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if key_id in {checkpoint_report.get("checkpoint_signer_key_id"), provenance_report.get("signer_key_id")}:
        raise ValueError("recovery_signer_must_be_distinct_from_checkpoint_and_provenance_signers")
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode())
    if (envelope.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or envelope.get("algorithm") != "Ed25519" or envelope.get("artifact_kind") != KIND
            or envelope.get("artifact_sha256") != digest or envelope.get("key_id") != key_id):
        raise ValueError("recovery_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(envelope["signature_base64"], validate=True), DOMAIN + digest.encode())
    except (InvalidSignature, ValueError):
        raise ValueError("recovery_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256, key_id=key_id, artifact_kind=KIND, now=now)
    if (receipt["trust_manifest_sha256"] != trust_manifest_sha256 or trust["owner"] != receipt["reviewer_id"]
            or receipt["reviewer_id"] in {checkpoint_report["checkpoint_owner_id"], provenance_report["reviewer_id"]}):
        raise ValueError("recovery_trust_owner_or_distinct_reviewer_invalid")
    exact = {"environment_id": checkpoint_report.get("environment_id", provenance_report["environment_id"]),
        "registry_sha256": checkpoint_report["registry_sha256"],
        "checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
        "head_attestation_sha256": checkpoint_report["head_attestation_sha256"],
        "head_decision": checkpoint_report["head_decision"]}
    if any(receipt.get(k) != v for k, v in exact.items()):
        raise ValueError("recovery_receipt_does_not_bind_current_checkpoint_snapshot")
    if receipt["reason"] == "lost":
        if previous_pin_path is not None or receipt["previous_pin_sha256"] is not None:
            raise ValueError("lost_origin_pin_recovery_must_not_bind_previous_pin")
    else:
        if previous_pin_path is None:
            raise ValueError("expired_origin_pin_recovery_requires_previous_pin")
        raw = read_file(previous_pin_path, MAX_BYTES)
        if hashlib.sha256(raw).hexdigest() != receipt["previous_pin_sha256"]:
            raise ValueError("expired_origin_pin_recovery_digest_mismatch")
        prior = decode_unique_json(raw.decode())
        Draft202012Validator(decode_unique_json((ROOT / "vision/schemas/platform-owner-acceptance-deployment-origin-pin-v1.schema.json").read_text())).validate(prior)
        expiry = datetime.fromisoformat(prior["expires_at"].replace("Z", "+00:00"))
        instant = now or datetime.now(timezone.utc)
        expected = {"environment_id": provenance_report["environment_id"],
            "attestation_sha256": provenance_report["attestation_sha256"],
            "registry_sha256": checkpoint_report["registry_sha256"],
            "registry_sequence": checkpoint_report["registry_sequence"],
            "registry_head_record_sha256": checkpoint_report["registry_head_record_sha256"],
            "registry_checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
            "registry_checkpoint_sequence": checkpoint_report["checkpoint_sequence"],
            "registry_checkpoint_trust_manifest_sha256": checkpoint_report["trust_manifest_sha256"],
            "decision": checkpoint_report["head_decision"]}
        if (expiry.tzinfo is None or expiry > instant or prior.get("pinned_by") == receipt["reviewer_id"]
                or any(prior.get(k) != v for k, v in expected.items())):
            raise ValueError("expired_origin_pin_recovery_evidence_invalid")
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(receipt["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if (issued.tzinfo is None or expires.tzinfo is None or issued > instant or expires <= instant
            or expires <= issued or (expires - issued).total_seconds() > MAX_RECOVERY_SECONDS):
        raise ValueError("recovery_receipt_expired_or_invalid")
    return {"status": "verified_recovery_authorization", "receipt_sha256": digest,
        "receipt_id": receipt["receipt_id"], "reviewer_id": receipt["reviewer_id"],
        "reason": receipt["reason"], "registry_sha256": receipt["registry_sha256"],
        "checkpoint_sha256": receipt["checkpoint_sha256"], "checkpoint_sequence": receipt["checkpoint_sequence"],
        "head_attestation_sha256": receipt["head_attestation_sha256"], "expires_at": receipt["expires_at"],
        "signature_verified": True, "authorization_changed": False, "production_access_granted": False}


def restore_registry_and_origin_pin(*, snapshot_path: Path, output_registry_path: Path,
        checkpoint_path: Path, checkpoint_signature_path: Path, checkpoint_public_key_path: Path,
        checkpoint_trust_manifest_path: Path, checkpoint_trust_manifest_sha256: str,
        recovery_receipt_path: Path, recovery_signature_path: Path, recovery_public_key_path: Path,
        recovery_trust_manifest_path: Path, recovery_trust_manifest_sha256: str,
        provenance_receipt_path: Path, provenance_signature_path: Path, provenance_public_key_path: Path,
        provenance_trust_manifest_path: Path, provenance_trust_manifest_sha256: str,
        environment_id: str, workload_identity: str, deployment_revision: str,
        acceptance_registry_path: Path, acceptance_checkpoint_path: Path,
        acceptance_checkpoint_signature_path: Path, acceptance_runtime_pin_path: Path,
        acceptance_checkpoint_trust_manifest_path: Path, acceptance_checkpoint_trust_manifest_sha256: str,
        origin_pin_output_path: Path, pinned_by: str, approval_reference: str,
        previous_pin_path: Path | None = None) -> dict:
    snapshot = read_file(snapshot_path, MAX_BYTES)
    checkpoint_report = checkpoint_snapshot_report(snapshot_path=snapshot_path,
        checkpoint_path=checkpoint_path, signature_path=checkpoint_signature_path,
        public_key_path=checkpoint_public_key_path, trust_manifest_path=checkpoint_trust_manifest_path,
        trust_manifest_sha256=checkpoint_trust_manifest_sha256, environment_id=environment_id)
    provenance_report = verify_attestation(receipt_path=provenance_receipt_path,
        signature_path=provenance_signature_path, public_key_path=provenance_public_key_path,
        trust_manifest_path=provenance_trust_manifest_path,
        trust_manifest_sha256=provenance_trust_manifest_sha256,
        expected_environment_id=environment_id, expected_workload_identity=workload_identity,
        expected_deployment_revision=deployment_revision,
        checkpoint_trust_manifest_sha256=acceptance_checkpoint_trust_manifest_sha256,
        registry_path=acceptance_registry_path, checkpoint_path=acceptance_checkpoint_path,
        checkpoint_signature_path=acceptance_checkpoint_signature_path,
        runtime_pin_path=acceptance_runtime_pin_path,
        checkpoint_trust_manifest_path=acceptance_checkpoint_trust_manifest_path,
        provenance_registry_path=snapshot_path)
    recovery_report = verify_recovery_receipt(receipt_path=recovery_receipt_path,
        signature_path=recovery_signature_path, public_key_path=recovery_public_key_path,
        trust_manifest_path=recovery_trust_manifest_path,
        trust_manifest_sha256=recovery_trust_manifest_sha256, checkpoint_report=checkpoint_report,
        provenance_report=provenance_report, previous_pin_path=previous_pin_path)
    if recovery_report["status"] != "verified_recovery_authorization":
        raise ValueError("recovery_authorization_not_verified")
    atomic_create_artifact(output_registry_path, snapshot, mode=0o600)
    pin = create_runtime_pin(provenance_report, checkpoint_report, pinned_by=pinned_by,
        approval_reference=approval_reference, valid_for_seconds=86400)
    encoded = (json.dumps(pin, sort_keys=True) + "\n").encode()
    atomic_create_artifact(origin_pin_output_path, encoded, mode=0o600)
    return {"restored": True, "registry_sha256": recovery_report["registry_sha256"],
        "checkpoint_sha256": recovery_report["checkpoint_sha256"],
        "recovery_receipt_sha256": recovery_report["receipt_sha256"],
        "origin_pin_sha256": hashlib.sha256(encoded).hexdigest(),
        "origin_pin_expires_at": pin["expires_at"], "authorization_changed": False,
        "production_access_granted": False}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--snapshot", required=True, type=Path)
    for name in ("checkpoint", "checkpoint-signature", "checkpoint-public-key", "checkpoint-trust-manifest"):
        create.add_argument("--" + name, required=True, type=Path)
    for name in ("checkpoint-trust-manifest-sha256", "environment-id", "receipt-id", "reviewer-id", "recovery-reason", "recovery-trust-manifest-sha256", "expires-at"):
        create.add_argument("--" + name, required=True)
    create.add_argument("--previous-pin", type=Path); create.add_argument("--output", required=True, type=Path)
    sign = sub.add_parser("sign")
    sign.add_argument("--receipt", required=True, type=Path); sign.add_argument("--private-key", required=True, type=Path)
    sign.add_argument("--output", required=True, type=Path)
    restore = sub.add_parser("restore")
    restore.add_argument("--snapshot", required=True, type=Path); restore.add_argument("--output-registry", required=True, type=Path)
    for name in ("checkpoint", "checkpoint-signature", "checkpoint-public-key", "checkpoint-trust-manifest",
                 "recovery-receipt", "recovery-signature", "recovery-public-key", "recovery-trust-manifest",
                 "provenance-receipt", "provenance-signature", "provenance-public-key", "provenance-trust-manifest",
                 "registry", "acceptance-checkpoint", "acceptance-checkpoint-signature", "acceptance-runtime-pin",
                 "acceptance-checkpoint-trust-manifest", "origin-pin-output"):
        restore.add_argument("--" + name, required=True, type=Path)
    for name in ("checkpoint-trust-manifest-sha256", "recovery-trust-manifest-sha256",
                 "provenance-trust-manifest-sha256", "environment-id", "workload-identity",
                 "deployment-revision", "acceptance-checkpoint-trust-manifest-sha256", "pinned-by", "approval-reference"):
        restore.add_argument("--" + name, required=True)
    restore.add_argument("--previous-pin", type=Path)
    a = p.parse_args()
    try:
        if a.command == "create":
            checkpoint_report = checkpoint_snapshot_report(snapshot_path=a.snapshot,
                checkpoint_path=a.checkpoint, signature_path=a.checkpoint_signature,
                public_key_path=a.checkpoint_public_key, trust_manifest_path=a.checkpoint_trust_manifest,
                trust_manifest_sha256=a.checkpoint_trust_manifest_sha256, environment_id=a.environment_id)
            value = create_recovery_receipt(checkpoint_report=checkpoint_report,
                receipt_id=a.receipt_id, reviewer_id=a.reviewer_id, reason=a.recovery_reason,
                trust_manifest_sha256=a.recovery_trust_manifest_sha256, expires_at=a.expires_at,
                previous_pin_path=a.previous_pin)
            atomic_create_artifact(a.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "receipt_sha256": value["receipt_sha256"],
                "registry_sha256": value["registry_sha256"], "checkpoint_sha256": value["checkpoint_sha256"]}, sort_keys=True))
            return 0
        if a.command == "sign":
            envelope = sign_recovery_receipt(a.receipt, a.private_key)
            atomic_create_artifact(a.output, (json.dumps(envelope, sort_keys=True) + "\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": envelope["artifact_sha256"]}, sort_keys=True))
            return 0
        report = restore_registry_and_origin_pin(snapshot_path=a.snapshot, output_registry_path=a.output_registry,
            checkpoint_path=a.checkpoint, checkpoint_signature_path=a.checkpoint_signature,
            checkpoint_public_key_path=a.checkpoint_public_key, checkpoint_trust_manifest_path=a.checkpoint_trust_manifest,
            checkpoint_trust_manifest_sha256=a.checkpoint_trust_manifest_sha256,
            recovery_receipt_path=a.recovery_receipt, recovery_signature_path=a.recovery_signature,
            recovery_public_key_path=a.recovery_public_key, recovery_trust_manifest_path=a.recovery_trust_manifest,
            recovery_trust_manifest_sha256=a.recovery_trust_manifest_sha256,
            provenance_receipt_path=a.provenance_receipt, provenance_signature_path=a.provenance_signature,
            provenance_public_key_path=a.provenance_public_key, provenance_trust_manifest_path=a.provenance_trust_manifest,
            provenance_trust_manifest_sha256=a.provenance_trust_manifest_sha256,
            environment_id=a.environment_id, workload_identity=a.workload_identity,
            deployment_revision=a.deployment_revision, acceptance_registry_path=a.registry,
            acceptance_checkpoint_path=a.acceptance_checkpoint,
            acceptance_checkpoint_signature_path=a.acceptance_checkpoint_signature,
            acceptance_runtime_pin_path=a.acceptance_runtime_pin,
            acceptance_checkpoint_trust_manifest_path=a.acceptance_checkpoint_trust_manifest,
            acceptance_checkpoint_trust_manifest_sha256=a.acceptance_checkpoint_trust_manifest_sha256,
            origin_pin_output_path=a.origin_pin_output, pinned_by=a.pinned_by,
            approval_reference=a.approval_reference, previous_pin_path=a.previous_pin)
        print(json.dumps(report, sort_keys=True)); return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
