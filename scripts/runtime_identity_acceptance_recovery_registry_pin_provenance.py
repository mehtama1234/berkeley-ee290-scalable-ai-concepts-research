#!/usr/bin/env python3
"""Create, sign, and verify deployment provenance for the recovery registry runtime pin."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "runtime_identity_acceptance_recovery_registry_pin_provenance"
CONFIGURATION_KIND = "runtime_identity_acceptance_recovery_registry_pin_configuration"
DOMAIN = f"aetherstack-external-governance-receipt-v1\0{KIND}\0".encode()
CONFIG_DOMAIN = f"aetherstack-external-governance-receipt-v1\0{CONFIGURATION_KIND}\0".encode()
SCHEMA_PATH = ROOT / "vision/schemas/runtime-identity-acceptance-recovery-registry-pin-provenance-v1.schema.json"
MAX_VALIDITY_SECONDS = 90 * 24 * 60 * 60


def _schema():
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_provenance(*, receipt_id: str, reviewer_id: str, deployment_system: str,
                      pin_report: dict, runtime_identity, valid_for_seconds: int,
                      review_decision: str = "authorize", review_sequence: int = 1,
                      supersedes_receipt_sha256: str | None = None,
                      now: datetime | None = None) -> dict:
    if (pin_report.get("status") != "verified_read_only_current_head_pin"
            or pin_report.get("pin_origin_independently_authenticated") is not False
            or pin_report.get("registry_read_only_runtime_verified") is not True
            or pin_report.get("checkpoint_read_only_runtime_verified") is not True
            or pin_report.get("checkpoint_signature_read_only_runtime_verified") is not True):
        raise ValueError("recovery_registry_pin_provenance_requires_verified_read_only_pin")
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_VALIDITY_SECONDS:
        raise ValueError("recovery_registry_pin_provenance_validity_out_of_range")
    if (review_decision not in {"authorize", "revoke"} or type(review_sequence) is not int
            or review_sequence < 1 or ((review_sequence == 1) != (supersedes_receipt_sha256 is None))):
        raise ValueError("recovery_registry_pin_provenance_sequence_decision_invalid")
    config_pin = runtime_identity.runtime_source_configuration_trust_manifest_sha256
    if not isinstance(config_pin, str) or len(config_pin) != 64:
        raise ValueError("recovery_registry_pin_provenance_configuration_pin_required")
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value = {
        "schema": "aetherstack.runtime-identity-acceptance-recovery-registry-pin-provenance/1",
        "receipt_id": receipt_id.strip(), "reviewer_id": reviewer_id.strip(),
        "review_sequence": review_sequence, "supersedes_receipt_sha256": supersedes_receipt_sha256,
        "review_decision": review_decision, "deployment_system": deployment_system.strip(),
        "environment_id": pin_report["environment_id"],
        "pin_sha256": pin_report["pin_sha256"], "pin_path": str(Path(pin_report["pin_path"]).absolute()),
        "pin_mountpoint": pin_report["pin_mount"]["mountpoint"],
        "registry_sha256": pin_report["registry_sha256"],
        "registry_path": str(Path(pin_report["registry_path"]).absolute()),
        "registry_mountpoint": pin_report["registry_mount"]["mountpoint"],
        "checkpoint_sha256": pin_report["checkpoint_sha256"],
        "checkpoint_sequence": pin_report["checkpoint_sequence"],
        "checkpoint_path": str(Path(pin_report["checkpoint_path"]).absolute()),
        "checkpoint_mountpoint": pin_report["checkpoint_mount"]["mountpoint"],
        "checkpoint_signature_path": str(Path(pin_report["signature_path"]).absolute()),
        "checkpoint_signature_mountpoint": pin_report["checkpoint_signature_mount"]["mountpoint"],
        "recovery_registry_review_sequence": pin_report["review_sequence"],
        "review_receipt_sha256": pin_report["review_receipt_sha256"],
        "deployment_workload_identity": runtime_identity.workload_identity,
        "deployment_revision": runtime_identity.deployment_revision,
        "deployment_trust_manifest_sha256": runtime_identity.deployment_trust_manifest_sha256,
        "runtime_source_configuration_trust_manifest_sha256": config_pin,
        "issued_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def _load_receipt(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema()).validate(value)
    if canonical_digest({k: v for k, v in value.items() if k != "receipt_sha256"}) != value["receipt_sha256"]:
        raise ValueError("recovery_registry_pin_provenance_digest_mismatch")
    return value


def _signature(receipt: dict, signature_path: Path, public_key_path: Path,
               trust_path: Path, trust_sha: str, *, kind: str, domain: bytes) -> dict:
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("recovery_registry_pin_provenance_ed25519_key_required")
    key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    if (envelope.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or envelope.get("algorithm") != "Ed25519" or envelope.get("artifact_kind") != kind
            or envelope.get("artifact_sha256") != receipt["receipt_sha256"] or envelope.get("key_id") != key_id):
        raise ValueError("recovery_registry_pin_provenance_signature_binding_invalid")
    try:
        public.verify(base64.b64decode(envelope["signature_base64"], validate=True), domain + receipt["receipt_sha256"].encode())
    except (InvalidSignature, ValueError):
        raise ValueError("recovery_registry_pin_provenance_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_path, MAX_TRUST_BYTES), expected_sha256=trust_sha,
                                  key_id=key_id, artifact_kind=kind)
    return {"key_id": key_id, "owner": trust["owner"], "trust_manifest_sha256": trust_sha}


def sign_receipt(receipt_path: Path, private_key_path: Path, *, configuration: bool = False) -> dict:
    receipt = _load_receipt(receipt_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("recovery_registry_pin_provenance_ed25519_key_required")
    kind, domain = (CONFIGURATION_KIND, CONFIG_DOMAIN) if configuration else (KIND, DOMAIN)
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": kind, "artifact_sha256": receipt["receipt_sha256"], "key_id": key_id,
            "signature_base64": base64.b64encode(key.sign(domain + receipt["receipt_sha256"].encode())).decode()}


def verify_provenance(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
                      trust_manifest_path: Path, trust_manifest_sha256: str,
                      configuration_signature_path: Path, configuration_public_key_path: Path,
                      configuration_trust_manifest_path: Path,
                      runtime_identity, pin_report: dict,
                      now: datetime | None = None) -> dict:
    receipt = _load_receipt(receipt_path)
    owner = _signature(receipt, signature_path, public_key_path, trust_manifest_path,
                       trust_manifest_sha256, kind=KIND, domain=DOMAIN)
    config_sha = runtime_identity.runtime_source_configuration_trust_manifest_sha256
    if receipt["runtime_source_configuration_trust_manifest_sha256"] != config_sha:
        raise ValueError("recovery_registry_pin_provenance_configuration_claim_mismatch")
    configuration = _signature(receipt, configuration_signature_path, configuration_public_key_path,
                               configuration_trust_manifest_path, config_sha,
                               kind=CONFIGURATION_KIND, domain=CONFIG_DOMAIN)
    if configuration["key_id"] == owner["key_id"] or configuration["owner"] == owner["owner"]:
        raise ValueError("recovery_registry_pin_configuration_authority_must_be_distinct")
    exact = {
        "environment_id": pin_report["environment_id"], "pin_sha256": pin_report["pin_sha256"],
        "pin_path": str(Path(pin_report["pin_path"]).absolute()),
        "pin_mountpoint": pin_report["pin_mount"]["mountpoint"],
        "registry_sha256": pin_report["registry_sha256"],
        "registry_path": str(Path(pin_report["registry_path"]).absolute()),
        "registry_mountpoint": pin_report["registry_mount"]["mountpoint"],
        "checkpoint_sha256": pin_report["checkpoint_sha256"],
        "checkpoint_sequence": pin_report["checkpoint_sequence"],
        "checkpoint_path": str(Path(pin_report["checkpoint_path"]).absolute()),
        "checkpoint_mountpoint": pin_report["checkpoint_mount"]["mountpoint"],
        "checkpoint_signature_path": str(Path(pin_report["signature_path"]).absolute()),
        "checkpoint_signature_mountpoint": pin_report["checkpoint_signature_mount"]["mountpoint"],
        "recovery_registry_review_sequence": pin_report["review_sequence"],
        "review_receipt_sha256": pin_report["review_receipt_sha256"],
        "deployment_workload_identity": runtime_identity.workload_identity,
        "deployment_revision": runtime_identity.deployment_revision,
        "deployment_trust_manifest_sha256": runtime_identity.deployment_trust_manifest_sha256,
    }
    if any(receipt.get(key) != value for key, value in exact.items()):
        raise ValueError("recovery_registry_pin_provenance_current_runtime_mismatch")
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(receipt["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if issued.tzinfo is None or expires.tzinfo is None or issued > instant or expires <= instant or (expires-issued).total_seconds() > MAX_VALIDITY_SECONDS:
        raise ValueError("recovery_registry_pin_provenance_expired_or_invalid")
    from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance_registry import _VerifiedPinProvenance
    return _VerifiedPinProvenance({"status": "verified" if receipt["review_decision"] == "authorize" else "verified_revocation",
            "receipt_id": receipt["receipt_id"], "receipt_sha256": receipt["receipt_sha256"],
            "review_sequence": receipt["review_sequence"],
            "supersedes_receipt_sha256": receipt["supersedes_receipt_sha256"],
            "review_decision": receipt["review_decision"], "reviewer_id": receipt["reviewer_id"], "expires_at": receipt["expires_at"],
            "configuration_authority_owner": configuration["owner"],
            "configuration_authority_key_id": configuration["key_id"],
            "configuration_authority_trust_manifest_sha256": config_sha,
            "deployment_owner_key_id": owner["key_id"], "deployment_trust_manifest_sha256": trust_manifest_sha256,
            "pin_sha256": pin_report["pin_sha256"], "checkpoint_sha256": pin_report["checkpoint_sha256"],
            "registry_sha256": pin_report["registry_sha256"],
            "deployment_binding_verified": True, "configuration_signature_verified": True,
            "origin_independently_authenticated": False, "authorization_changed": False,
            "production_access_granted": False})


def main() -> int:
    import argparse
    import json
    import os
    import sys
    from scripts.runtime_identity_acceptance_pin_recovery_registry_checkpoint import (
        verify_recovery_checkpoint, verify_recovery_registry_pin,
    )
    from scripts.runtime_workload_identity import load_runtime_workload_identity
    from scripts.safe_artifact import atomic_create_artifact

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    sign = sub.add_parser("sign")
    sign_configuration = sub.add_parser("sign-configuration")
    verify = sub.add_parser("verify")
    index = sub.add_parser("index")
    for item in (create, verify, index):
        for name in ("registry", "pin", "checkpoint", "checkpoint-signature", "checkpoint-public-key", "checkpoint-trust-manifest"):
            item.add_argument(f"--{name}", type=Path, required=True)
        item.add_argument("--checkpoint-trust-manifest-sha256", required=True)
        item.add_argument("--environment-id", required=True)
        item.add_argument("--previous-checkpoint", type=Path)
        item.add_argument("--previous-signature", type=Path)
        item.add_argument("--previous-public-key", type=Path)
        item.add_argument("--previous-trust-manifest", type=Path)
        item.add_argument("--previous-trust-manifest-sha256")
    create.add_argument("--receipt-id", required=True)
    create.add_argument("--reviewer-id", required=True)
    create.add_argument("--deployment-system", required=True)
    create.add_argument("--decision", choices=["authorize", "revoke"], default="authorize")
    create.add_argument("--provenance-registry", type=Path, required=True)
    create.add_argument("--valid-for-seconds", type=int, default=86400)
    create.add_argument("--output", type=Path, required=True)
    for command in (sign, sign_configuration):
        command.add_argument("receipt", type=Path)
        command.add_argument("--private-key", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
    verify.add_argument("--output", type=Path)
    for item in (verify, index):
        item.add_argument("--receipt", type=Path, required=True)
        item.add_argument("--signature", type=Path, required=True)
        item.add_argument("--public-key", type=Path, required=True)
        item.add_argument("--trust-manifest", type=Path, required=True)
        item.add_argument("--configuration-signature", type=Path, required=True)
        item.add_argument("--configuration-public-key", type=Path, required=True)
        item.add_argument("--configuration-trust-manifest", type=Path, required=True)
    index.add_argument("--provenance-registry", type=Path, required=True)
    index.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command in {"sign", "sign-configuration"}:
            envelope = sign_receipt(args.receipt, args.private_key,
                                    configuration=args.command == "sign-configuration")
            atomic_create_artifact(args.output, (json.dumps(envelope, sort_keys=True) + "\n").encode(), mode=0o600)
            print(json.dumps({"signed": True, "artifact_sha256": envelope["artifact_sha256"]}, sort_keys=True))
            return 0
        predecessor = (args.previous_checkpoint, args.previous_signature,
                       args.previous_public_key, args.previous_trust_manifest)
        if any(predecessor) and not all(predecessor):
            raise ValueError("recovery_registry_pin_provenance_predecessor_inputs_incomplete")
        report = verify_recovery_checkpoint(
            registry_path=args.registry, checkpoint_path=args.checkpoint,
            signature_path=args.checkpoint_signature, public_key_path=args.checkpoint_public_key,
            trust_manifest_path=args.checkpoint_trust_manifest,
            trust_manifest_sha256=args.checkpoint_trust_manifest_sha256,
            environment_id=args.environment_id,
            previous_checkpoint_path=args.previous_checkpoint,
            previous_signature_path=args.previous_signature,
            previous_public_key_path=args.previous_public_key,
            previous_trust_manifest_path=args.previous_trust_manifest,
            previous_trust_manifest_sha256=args.previous_trust_manifest_sha256,
        )
        pin_report = verify_recovery_registry_pin(
            args.pin, args.registry, args.checkpoint, args.checkpoint_signature, report,
            environment_id=args.environment_id,
        )
        identity = load_runtime_workload_identity()
        if args.command == "create":
            from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance_registry import reconcile_registry
            current = reconcile_registry(args.provenance_registry)
            value = create_provenance(
                receipt_id=args.receipt_id, reviewer_id=args.reviewer_id,
                deployment_system=args.deployment_system, pin_report=pin_report,
                runtime_identity=identity, valid_for_seconds=args.valid_for_seconds,
                review_decision=args.decision, review_sequence=(current["head_sequence"] or 0) + 1,
                supersedes_receipt_sha256=current["head_receipt_sha256"],
            )
            atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True) + "\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "receipt_sha256": value["receipt_sha256"],
                              "expires_at": value["expires_at"]}, sort_keys=True))
            return 0
        result = verify_provenance(
            receipt_path=args.receipt, signature_path=args.signature, public_key_path=args.public_key,
            trust_manifest_path=args.trust_manifest,
            trust_manifest_sha256=identity.deployment_trust_manifest_sha256,
            configuration_signature_path=args.configuration_signature,
            configuration_public_key_path=args.configuration_public_key,
            configuration_trust_manifest_path=args.configuration_trust_manifest,
            runtime_identity=identity, pin_report=pin_report,
        )
        if args.command == "index":
            from scripts.runtime_identity_acceptance_recovery_registry_pin_provenance_registry import append_review, reconcile_registry
            entry = append_review(args.provenance_registry, result)
            result = {**result, "indexed": True, "registry_sequence": entry["sequence"],
                      "registry_sha256": reconcile_registry(args.provenance_registry)["registry_sha256"]}
        encoded = json.dumps(result, sort_keys=True) + "\n"
        if args.output:
            atomic_create_artifact(args.output, encoded.encode(), mode=0o600)
        print(encoded, end="")
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
