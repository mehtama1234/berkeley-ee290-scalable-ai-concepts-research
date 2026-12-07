"""Create, sign, and verify deployment-owner review of the mounted latest-anchor pin."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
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
from scripts.verify_latest_checkpoint_anchor_runtime_pin import PIN_FILE_ENV, verify_pin_file  # noqa: E402
from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

KIND = "deployment_identity_checkpoint_pin_provenance"
CONFIGURATION_KIND = "deployment_identity_runtime_source_configuration"
MAX_ATTESTATION_SECONDS = 90 * 24 * 60 * 60
SCHEMA_PATH = ROOT / "vision/schemas/deployment-identity-checkpoint-pin-provenance-v1.schema.json"


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_attestation(*, attestation_id: str, reviewer_id: str, deployment_system: str,
                       anchor_sequence: int, anchor_receipt_sha256: str, pin_file_sha256: str,
                       mountpoint: str, workload_identity: str, deployment_revision: str,
                       deployment_trust_manifest_sha256: str, valid_for_seconds: int,
                       provenance_registry_path: str, provenance_registry_mountpoint: str,
                       provenance_head_pin_path: str, provenance_head_pin_mountpoint: str,
                       sequence: int = 1, supersedes_attestation_sha256: str | None = None,
                       now: datetime | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= MAX_ATTESTATION_SECONDS:
        raise ValueError("deployment_pin_provenance_validity_must_be_between_1_second_and_90_days")
    instant = now or datetime.now(timezone.utc)
    instant = instant.astimezone(timezone.utc)
    if type(sequence) is not int or sequence < 1 or ((sequence == 1) != (supersedes_attestation_sha256 is None)):
        raise ValueError("deployment_pin_provenance_sequence_supersession_invalid")
    configured_paths = (provenance_registry_path, provenance_registry_mountpoint,
                       provenance_head_pin_path, provenance_head_pin_mountpoint)
    if any(not Path(value).is_absolute() or str(Path(value)) != value for value in configured_paths):
        raise ValueError("deployment_pin_provenance_source_configuration_paths_must_be_normalized_absolute")
    value = {
        "schema": "aetherstack.deployment-identity-checkpoint-pin-provenance/1",
        "attestation_id": attestation_id.strip(), "sequence": sequence,
        "supersedes_attestation_sha256": supersedes_attestation_sha256,
        "reviewer_id": reviewer_id.strip(),
        "deployment_system": deployment_system.strip(), "anchor_sequence": anchor_sequence,
        "anchor_receipt_sha256": anchor_receipt_sha256, "pin_file_sha256": pin_file_sha256,
        "mountpoint": mountpoint, "workload_identity": workload_identity,
        "deployment_revision": deployment_revision,
        "deployment_trust_manifest_sha256": deployment_trust_manifest_sha256,
        "provenance_registry_path": provenance_registry_path,
        "provenance_registry_mountpoint": provenance_registry_mountpoint,
        "provenance_head_pin_path": provenance_head_pin_path,
        "provenance_head_pin_mountpoint": provenance_head_pin_mountpoint,
        "issued_at": instant.isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00", "Z"),
    }
    value["attestation_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema()).validate(value)
    return value


def sign_attestation(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "attestation_sha256"}) != receipt["attestation_sha256"]:
        raise ValueError("deployment_pin_provenance_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("deployment_pin_provenance_requires_ed25519_private_key")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['attestation_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": KIND, "artifact_sha256": receipt["attestation_sha256"], "key_id": key_id,
            "signature_base64": base64.b64encode(key.sign(message)).decode()}


def sign_configuration_attestation(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "attestation_sha256"}) != receipt["attestation_sha256"]:
        raise ValueError("deployment_pin_provenance_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("deployment_source_configuration_requires_ed25519_private_key")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{CONFIGURATION_KIND}\0{receipt['attestation_sha256']}".encode()
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": CONFIGURATION_KIND, "artifact_sha256": receipt["attestation_sha256"], "key_id": key_id,
            "signature_base64": base64.b64encode(key.sign(message)).decode()}


def verify_attestation_signature(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
                                 trust_manifest_path: Path,
                                 expected_trust_manifest_sha256: str,
                                 now: datetime | None = None) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "attestation_sha256"}) != receipt["attestation_sha256"]:
        raise ValueError("deployment_pin_provenance_digest_mismatch")
    key = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("deployment_pin_provenance_requires_ed25519_public_key")
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode())
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != receipt["attestation_sha256"] or signature.get("key_id") != key_id):
        raise ValueError("deployment_pin_provenance_signature_binding_invalid")
    try:
        key.verify(base64.b64decode(signature["signature_base64"], validate=True),
                   f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['attestation_sha256']}".encode())
    except (InvalidSignature, ValueError):
        raise ValueError("deployment_pin_provenance_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
                                  expected_sha256=expected_trust_manifest_sha256,
                                  key_id=key_id, artifact_kind=KIND)
    if receipt["deployment_trust_manifest_sha256"] != expected_trust_manifest_sha256:
        raise ValueError("deployment_pin_provenance_trust_pin_mismatch")
    if trust["owner"] != receipt["reviewer_id"]:
        raise ValueError("deployment_pin_provenance_reviewer_owner_mismatch")
    instant = now or datetime.now(timezone.utc)
    issued_at = datetime.fromisoformat(receipt["issued_at"].replace("Z", "+00:00"))
    expires_at = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if (issued_at.tzinfo is None or expires_at.tzinfo is None or issued_at > instant
            or expires_at <= instant or expires_at <= issued_at
            or (expires_at - issued_at).total_seconds() > MAX_ATTESTATION_SECONDS):
        raise ValueError("deployment_pin_provenance_validity_window_invalid")
    return {"valid_attestation_signature": True,
            "attestation_sha256": receipt["attestation_sha256"],
            "attestation_id": receipt["attestation_id"], "attestation_sequence": receipt["sequence"],
            "supersedes_attestation_sha256": receipt["supersedes_attestation_sha256"],
            "reviewer_id": receipt["reviewer_id"], "deployment_system": receipt["deployment_system"],
            "expires_at": receipt["expires_at"], "pin_file_sha256": receipt["pin_file_sha256"],
            "anchor_sequence": receipt["anchor_sequence"], "anchor_receipt_sha256": receipt["anchor_receipt_sha256"],
            "mountpoint": receipt["mountpoint"], "workload_identity": receipt["workload_identity"],
            "provenance_registry_path": receipt["provenance_registry_path"],
            "provenance_registry_mountpoint": receipt["provenance_registry_mountpoint"],
            "provenance_head_pin_path": receipt["provenance_head_pin_path"],
            "provenance_head_pin_mountpoint": receipt["provenance_head_pin_mountpoint"],
            "deployment_revision": receipt["deployment_revision"], "key_id": key_id,
            "authorization_changed": False, "production_access_granted": False}


def verify_configuration_signature(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
                                   trust_manifest_path: Path, expected_trust_manifest_sha256: str,
                                   owner_key_id: str, owner_reviewer_id: str) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "attestation_sha256"}) != receipt["attestation_sha256"]:
        raise ValueError("deployment_pin_provenance_digest_mismatch")
    key = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("deployment_source_configuration_requires_ed25519_public_key")
    key_id = hashlib.sha256(key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if key_id == owner_key_id:
        raise ValueError("deployment_source_configuration_authority_must_be_distinct")
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode())
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != CONFIGURATION_KIND
            or signature.get("artifact_sha256") != receipt["attestation_sha256"] or signature.get("key_id") != key_id):
        raise ValueError("deployment_source_configuration_signature_binding_invalid")
    try:
        key.verify(base64.b64decode(signature["signature_base64"], validate=True),
                   f"aetherstack-external-governance-receipt-v1\0{CONFIGURATION_KIND}\0{receipt['attestation_sha256']}".encode())
    except (InvalidSignature, ValueError):
        raise ValueError("deployment_source_configuration_signature_invalid") from None
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
                                  expected_sha256=expected_trust_manifest_sha256,
                                  key_id=key_id, artifact_kind=CONFIGURATION_KIND)
    if trust["owner"] == owner_reviewer_id:
        raise ValueError("deployment_source_configuration_owner_must_be_independent")
    return {"configuration_authority_signature_verified": True,
            "configuration_authority_key_id": key_id,
            "configuration_authority_owner": trust["owner"],
            "configuration_authority_trust_manifest_sha256": expected_trust_manifest_sha256}


def verify_attestation(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
                       trust_manifest_path: Path, pin_file_path: Path, runtime_identity,
                       expected_trust_manifest_sha256: str,
                       configuration_signature_path: Path, configuration_public_key_path: Path,
                       configuration_trust_manifest_path: Path,
                       provenance_registry_path: Path,
                       provenance_head_pin_path: Path | None = None,
                       mountinfo_path: Path = Path("/proc/self/mountinfo"),
                       statvfs_fn=None, now: datetime | None = None) -> dict:
    verification = verify_attestation_signature(
        receipt_path=receipt_path, signature_path=signature_path,
        public_key_path=public_key_path, trust_manifest_path=trust_manifest_path,
        expected_trust_manifest_sha256=expected_trust_manifest_sha256, now=now,
    )
    if not isinstance(runtime_identity.runtime_source_configuration_trust_manifest_sha256, str):
        raise ValueError("deployment_source_configuration_trust_pin_required")
    configuration_verification = verify_configuration_signature(
        receipt_path=receipt_path, signature_path=configuration_signature_path,
        public_key_path=configuration_public_key_path,
        trust_manifest_path=configuration_trust_manifest_path,
        expected_trust_manifest_sha256=runtime_identity.runtime_source_configuration_trust_manifest_sha256,
        owner_key_id=verification["key_id"], owner_reviewer_id=verification["reviewer_id"],
    )
    if (verification["workload_identity"] != runtime_identity.workload_identity
            or verification["deployment_revision"] != runtime_identity.deployment_revision):
        raise ValueError("deployment_pin_provenance_runtime_identity_mismatch")
    pin_path = pin_file_path or Path(os.environ.get(PIN_FILE_ENV, ""))
    pin_kwargs = {"anchor_sequence": verification["anchor_sequence"],
                  "anchor_receipt_sha256": verification["anchor_receipt_sha256"],
                  "mountinfo_path": mountinfo_path, "now": now}
    if statvfs_fn is not None:
        pin_kwargs["statvfs_fn"] = statvfs_fn
    pin = verify_pin_file(pin_path, **pin_kwargs)
    if (pin["pin_file_sha256"] != verification["pin_file_sha256"]
            or pin["mount"]["mountpoint"] != verification["mountpoint"]):
        raise ValueError("deployment_pin_provenance_pin_mount_mismatch")
    from scripts.deployment_identity_checkpoint_pin_provenance_registry import reconcile_registry
    chain = reconcile_registry(provenance_registry_path)
    if (chain["head_sequence"] != verification["attestation_sequence"]
            or chain["head_attestation_sha256"] != verification["attestation_sha256"]):
        raise ValueError("deployment_pin_provenance_attestation_is_not_registry_head")
    if (chain["head_configuration_authority_key_id"] != configuration_verification["configuration_authority_key_id"]
            or chain["head_configuration_trust_manifest_sha256"] != runtime_identity.runtime_source_configuration_trust_manifest_sha256):
        raise ValueError("deployment_source_configuration_registry_head_mismatch")
    from scripts.deployment_identity_checkpoint_pin_provenance_head_pin import PIN_FILE_ENV as HEAD_PIN_ENV, verify_head_pin
    head_path = provenance_head_pin_path or Path(os.environ.get(HEAD_PIN_ENV, ""))
    if not os.environ.get(HEAD_PIN_ENV, "").strip() and provenance_head_pin_path is None:
        raise ValueError("deployment_pin_provenance_runtime_head_pin_required")
    head_pin = verify_head_pin(head_path, provenance_registry_path, mountinfo_path=mountinfo_path,
                               statvfs_fn=statvfs_fn if statvfs_fn is not None else os.statvfs, now=now)
    if (str(Path(provenance_registry_path)) != verification["provenance_registry_path"]
            or str(Path(head_path)) != verification["provenance_head_pin_path"]
            or head_pin["registry_mount"]["mountpoint"] != verification["provenance_registry_mountpoint"]
            or head_pin["mount"]["mountpoint"] != verification["provenance_head_pin_mountpoint"]):
        raise ValueError("deployment_pin_provenance_source_configuration_mismatch")
    if head_pin["attestation_sha256"] != verification["attestation_sha256"]:
        raise ValueError("deployment_pin_provenance_runtime_head_pin_mismatch")
    return {"status": "verified", **verification,
            "pin_file_sha256": pin["pin_file_sha256"], "mountpoint": pin["mount"]["mountpoint"],
            "registry_sha256": chain["registry_sha256"],
            "registry_sequence": chain["head_sequence"],
            "configuration_policy_rotation_count": chain["configuration_policy_rotation_count"],
            "registry_head_pin_file_sha256": head_pin["pin_file_sha256"],
            "registry_head_pin_expires_at": head_pin["expires_at"],
            "registry_runtime_path": head_pin["registry_path"],
            "registry_runtime_mountpoint": head_pin["registry_mount"]["mountpoint"],
            "registry_head_pin_runtime_mountpoint": head_pin["mount"]["mountpoint"],
            "registry_read_only_runtime_verified": head_pin["registry_read_only_runtime_verified"],
            "registry_head_pin_origin_independently_authenticated": False,
            "workload_identity": runtime_identity.workload_identity,
            "deployment_revision": runtime_identity.deployment_revision,
            "reviewed_deployment_binding_verified": True,
            "reviewed_provenance_source_configuration_verified": True,
            **configuration_verification,
            "configuration_authority_origin_independently_verified": False,
            "deployment_trust_manifest_origin_independently_verified": False,
            "authorization_changed": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("create")
    for name in ("attestation-id", "reviewer-id", "deployment-system", "anchor-receipt-sha256",
                 "pin-file-sha256", "mountpoint", "workload-identity", "deployment-revision",
                 "deployment-trust-manifest-sha256"):
        create.add_argument(f"--{name}", required=True)
    create.add_argument("--anchor-sequence", type=int, required=True)
    create.add_argument("--sequence", type=int, default=1)
    create.add_argument("--supersedes-attestation-sha256")
    create.add_argument("--provenance-registry-path", required=True)
    create.add_argument("--provenance-registry-mountpoint", required=True)
    create.add_argument("--provenance-head-pin-path", required=True)
    create.add_argument("--provenance-head-pin-mountpoint", required=True)
    create.add_argument("--valid-for-seconds", type=int, required=True)
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("receipt", type=Path)
    sign.add_argument("--private-key", required=True, type=Path)
    sign.add_argument("--output", type=Path, required=True)
    config_sign = sub.add_parser("sign-configuration")
    config_sign.add_argument("receipt", type=Path)
    config_sign.add_argument("--private-key", required=True, type=Path)
    config_sign.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "create":
            value = create_attestation(
                attestation_id=args.attestation_id, reviewer_id=args.reviewer_id,
                deployment_system=args.deployment_system, anchor_sequence=args.anchor_sequence,
                anchor_receipt_sha256=args.anchor_receipt_sha256, pin_file_sha256=args.pin_file_sha256,
                mountpoint=args.mountpoint, workload_identity=args.workload_identity,
                deployment_revision=args.deployment_revision,
                deployment_trust_manifest_sha256=args.deployment_trust_manifest_sha256,
                valid_for_seconds=args.valid_for_seconds, sequence=args.sequence,
                supersedes_attestation_sha256=args.supersedes_attestation_sha256,
                provenance_registry_path=args.provenance_registry_path,
                provenance_registry_mountpoint=args.provenance_registry_mountpoint,
                provenance_head_pin_path=args.provenance_head_pin_path,
                provenance_head_pin_mountpoint=args.provenance_head_pin_mountpoint,
            )
        elif args.action == "sign":
            value = sign_attestation(args.receipt, args.private_key)
        else:
            value = sign_configuration_attestation(args.receipt, args.private_key)
        from scripts.safe_artifact import atomic_create_artifact
        atomic_create_artifact(args.output, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except Exception as exc:
        print(json.dumps({"created": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"created": True, "digest": value.get("attestation_sha256", value.get("artifact_sha256")),
                      "authorization_changed": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
