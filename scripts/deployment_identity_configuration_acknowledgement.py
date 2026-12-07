#!/usr/bin/env python3
"""Create and sign an expiring platform-owner review of workload identity configuration."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from services.common.strict_json import decode_unique_json

KIND = "deployment_identity_configuration_acknowledgement"
SCHEMA_PATH = ROOT / "vision/schemas/deployment-identity-configuration-acknowledgement-v1.schema.json"
DOMAIN = b"aetherstack-external-governance-receipt-v1\0" + KIND.encode() + b"\0"


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_acknowledgement(*, receipt_id: str, environment_id: str, reviewer_id: str,
                           issuer: str, jwks_url: str, audience: str,
                           deployment_trust_manifest_sha256: str, trust_manifest_sha256: str,
                           runtime_identity_acceptance_receipt_sha256: str,
                           expires_at: str, rationale: str,
                           supersedes_receipt_sha256: str | None = None) -> dict:
    if deployment_trust_manifest_sha256 != trust_manifest_sha256:
        raise ValueError("acknowledgement_trust_manifest_digests_must_match")
    receipt = {
        "schema": "aetherstack.deployment-identity-configuration-acknowledgement/1",
        "receipt_id": receipt_id, "environment_id": environment_id,
        "reviewer_id": reviewer_id, "reviewer_role": "platform_identity_owner",
        "issuer": issuer, "jwks_url": jwks_url, "audience": audience,
        "workload_identity_claim": "workload_identity",
        "deployment_revision_claim": "deployment_revision",
        "deployment_trust_manifest_sha256": deployment_trust_manifest_sha256,
        "runtime_identity_acceptance_receipt_sha256": runtime_identity_acceptance_receipt_sha256,
        "reviewed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "expires_at": expires_at, "rationale": rationale,
        "trust_manifest_sha256": trust_manifest_sha256,
        "supersedes_receipt_sha256": supersedes_receipt_sha256,
    }
    receipt["receipt_sha256"] = canonical_digest(receipt)
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(receipt)
    expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    if expiry.tzinfo is None or expiry.utcoffset() is None or expiry <= datetime.now(timezone.utc):
        raise ValueError("acknowledgement_expiry_must_be_future_utc")
    return receipt


def sign_acknowledgement(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({key: value for key, value in receipt.items() if key != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("deployment_identity_acknowledgement_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("deployment_identity_acknowledgement_requires_ed25519")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return {
        "schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
        "artifact_kind": KIND, "artifact_sha256": receipt["receipt_sha256"],
        "key_id": hashlib.sha256(der).hexdigest(),
        "signature_base64": base64.b64encode(key.sign(DOMAIN + receipt["receipt_sha256"].encode("ascii"))).decode("ascii"),
    }


def _write(path: Path, value: dict) -> None:
    atomic_create_artifact(path, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    for option in ("receipt-id", "environment-id", "reviewer-id", "issuer", "jwks-url", "audience",
                   "deployment-trust-manifest-sha256", "trust-manifest-sha256",
                   "runtime-identity-acceptance-receipt-sha256", "expires-at", "rationale"):
        create.add_argument(f"--{option}", required=True)
    create.add_argument("--supersedes-receipt-sha256")
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("receipt", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            value = create_acknowledgement(
                receipt_id=args.receipt_id, environment_id=args.environment_id, reviewer_id=args.reviewer_id,
                issuer=args.issuer, jwks_url=args.jwks_url, audience=args.audience,
                deployment_trust_manifest_sha256=args.deployment_trust_manifest_sha256,
                trust_manifest_sha256=args.trust_manifest_sha256, expires_at=args.expires_at,
                runtime_identity_acceptance_receipt_sha256=args.runtime_identity_acceptance_receipt_sha256,
                rationale=args.rationale, supersedes_receipt_sha256=args.supersedes_receipt_sha256,
            )
            _write(args.output, value)
            result = {"created": True, "receipt_sha256": value["receipt_sha256"], "production_access_granted": False}
        else:
            value = sign_acknowledgement(args.receipt, args.private_key)
            _write(args.output, value)
            result = {"signed": True, "artifact_kind": KIND, "artifact_sha256": value["artifact_sha256"],
                      "key_id": value["key_id"], "production_access_granted": False}
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
