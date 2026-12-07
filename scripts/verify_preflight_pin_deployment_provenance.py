#!/usr/bin/env python3
"""Verify a deployment-owner signature binding the runtime trust pin to a workload."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.verify_operator_preflight_trust_root_pin import PIN_FILE_ENV, verify_pin_file
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

ARTIFACT_KIND = "preflight_pin_deployment_provenance"
DOMAIN = b"aetherstack-preflight-pin-deployment-provenance-v1\0"
SCHEMA_PATH = ROOT / "vision/schemas/preflight-pin-deployment-provenance-v1.schema.json"


def _time(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"deployment_attestation_{field}_invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"deployment_attestation_{field}_timezone_required")
    return parsed.astimezone(timezone.utc)


def verify_provenance(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
                      trust_manifest_path: Path,
                      expected_pin_manifest_sha256: str, pin_file_path: Path,
                      runtime_identity,
                      mountinfo_path: Path = Path("/proc/self/mountinfo"),
                      statvfs_fn=os.statvfs, now: datetime | None = None) -> dict:
    receipt_raw = read_file(receipt_path, MAX_BYTES)
    signature_raw = read_file(signature_path, 64 * 1024)
    public_raw = read_file(public_key_path, 64 * 1024)
    manifest_raw = read_file(trust_manifest_path, 1024 * 1024)
    receipt = decode_unique_json(receipt_raw.decode("utf-8"))
    signature = decode_unique_json(signature_raw.decode("utf-8"))
    if not isinstance(receipt, dict) or not isinstance(signature, dict):
        raise ValueError("deployment_attestation_inputs_must_be_objects")
    Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(receipt)
    if set(signature) != {"schema", "algorithm", "artifact_kind", "receipt_sha256", "key_id", "signature_base64"}:
        raise ValueError("deployment_attestation_signature_fields_invalid")
    if signature["schema"] != "aetherstack.preflight-pin-deployment-signature/1" or signature["algorithm"] != "Ed25519" or signature["artifact_kind"] != ARTIFACT_KIND:
        raise ValueError("deployment_attestation_signature_kind_invalid")
    receipt_sha = hashlib.sha256(receipt_raw).hexdigest()
    if signature["receipt_sha256"] != receipt_sha:
        raise ValueError("deployment_attestation_receipt_digest_mismatch")
    try:
        public_key = serialization.load_pem_public_key(public_raw)
    except (ValueError, TypeError):
        raise ValueError("deployment_attestation_public_key_invalid") from None
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("deployment_attestation_requires_ed25519")
    public_der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    if signature["key_id"] != key_id:
        raise ValueError("deployment_attestation_key_id_mismatch")
    trust_manifest_sha256 = runtime_identity.deployment_trust_manifest_sha256
    trust = verify_trust_manifest(manifest_raw, expected_sha256=trust_manifest_sha256,
                                  key_id=key_id, artifact_kind=ARTIFACT_KIND)
    try:
        public_key.verify(base64.b64decode(signature["signature_base64"], validate=True),
                          DOMAIN + ARTIFACT_KIND.encode("ascii") + b"\0" + receipt_sha.encode("ascii"))
    except (InvalidSignature, ValueError):
        raise ValueError("deployment_attestation_signature_invalid") from None

    instant = now or datetime.now(timezone.utc)
    if _time(receipt["issued_at"], "issued_at") > instant:
        raise ValueError("deployment_attestation_not_yet_valid")
    if instant >= _time(receipt["expires_at"], "expires_at"):
        raise ValueError("deployment_attestation_expired")
    if _time(receipt["expires_at"], "expires_at") <= _time(receipt["issued_at"], "issued_at"):
        raise ValueError("deployment_attestation_validity_window_invalid")
    if receipt["workload_identity"] != runtime_identity.workload_identity:
        raise ValueError("deployment_attestation_workload_identity_mismatch")
    if receipt["deployment_revision"] != runtime_identity.deployment_revision:
        raise ValueError("deployment_attestation_revision_mismatch")
    pin = verify_pin_file(pin_file_path, expected_pin_manifest_sha256,
                          mountinfo_path=mountinfo_path, statvfs_fn=statvfs_fn, now=instant)
    if receipt["pin_file_sha256"] != pin["pin_file_sha256"] or receipt["mountpoint"] != pin["mount"]["mountpoint"]:
        raise ValueError("deployment_attestation_pin_mount_binding_mismatch")
    return {
        "status": "verified_deployment_pin_provenance",
        "attestation_id": receipt["attestation_id"],
        "receipt_sha256": receipt_sha,
        "signer_key_id": key_id,
        "deployment_owner_claim": trust["owner"],
        "deployment_system": receipt["deployment_system"],
        "workload_identity": receipt["workload_identity"],
        "deployment_revision": receipt["deployment_revision"],
        "runtime_identity_token_sha256": runtime_identity.token_sha256,
        "runtime_identity_issuer": runtime_identity.issuer,
        "runtime_identity_audience": runtime_identity.audience,
        "deployment_trust_manifest_sha256": trust_manifest_sha256,
        "deployment_trust_manifest_digest_attested_by_runtime_identity": True,
        "runtime_identity_signature_verified": True,
        "pin_file_sha256": pin["pin_file_sha256"],
        "mountpoint": pin["mount"]["mountpoint"],
        "signature_verified": True,
        "deployment_trust_manifest_origin_independently_verified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("receipt", "signature", "public-key", "trust-manifest", "pin-file"):
        parser.add_argument(f"--{option}", type=Path, required=option != "pin-file",
                            default=Path(os.environ.get(PIN_FILE_ENV, "")) if option == "pin-file" else None)
    parser.add_argument("--preflight-trust-manifest-sha256", default=os.environ.get("AETHERSTACK_PREFLIGHT_PIN_APPROVAL_TRUST_MANIFEST_SHA256", ""))
    args = parser.parse_args()
    try:
        from scripts.runtime_workload_identity import load_runtime_workload_identity
        runtime_identity = load_runtime_workload_identity()
        result = verify_provenance(
            receipt_path=args.receipt, signature_path=args.signature, public_key_path=args.public_key,
            trust_manifest_path=args.trust_manifest,
            expected_pin_manifest_sha256=args.preflight_trust_manifest_sha256,
            pin_file_path=args.pin_file, runtime_identity=runtime_identity,
        )
    except (OSError, UnicodeDecodeError, ValueError, ValidationError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
