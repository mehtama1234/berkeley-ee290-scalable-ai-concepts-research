#!/usr/bin/env python3
"""Verify an expiring platform-owner acknowledgment of runtime OIDC configuration."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from jsonschema import ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.runtime_workload_identity import (
    AUDIENCE_ENV, ISSUER_ENV, JWKS_URL_ENV, load_runtime_workload_identity,
)
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json

ENVIRONMENT_ID_ENV = "AETHERSTACK_ENVIRONMENT_ID"


def verify_acknowledgement(*, receipt_path: Path, signature_path: Path, public_key_path: Path,
                           trust_manifest_path: Path, runtime_identity, issuer: str,
                           jwks_url: str, audience: str, environment_id: str) -> dict:
    if not environment_id:
        raise ValueError("deployment_identity_acknowledgement_environment_missing")
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode("utf-8"))
    if not isinstance(receipt, dict):
        raise ValueError("deployment_identity_acknowledgement_must_be_object")
    verification = verify_receipt(
        receipt_path, signature_path, public_key_path, trust_manifest_path,
        runtime_identity.deployment_trust_manifest_sha256,
    )
    expected = {
        "environment_id": environment_id,
        "issuer": issuer,
        "jwks_url": jwks_url,
        "audience": audience,
        "workload_identity_claim": "workload_identity",
        "deployment_revision_claim": "deployment_revision",
        "deployment_trust_manifest_sha256": runtime_identity.deployment_trust_manifest_sha256,
        "runtime_identity_acceptance_receipt_sha256": runtime_identity.runtime_identity_acceptance_receipt_sha256,
        "trust_manifest_sha256": verification["trust_manifest_sha256"],
    }
    if any(receipt.get(field) != value for field, value in expected.items()):
        raise ValueError("deployment_identity_acknowledgement_configuration_mismatch")
    return {
        "valid_receipt": True,
        "receipt_type": "deployment_identity_configuration_acknowledgement",
        "status": "verified_current" if verification["acknowledgement_current"] else "verified_expired",
        "receipt_id": verification["receipt_id"],
        "receipt_sha256": verification["receipt_sha256"],
        "reviewer_id": verification["reviewer_id"],
        "reviewed_at": verification["reviewed_at"],
        "expires_at": verification["expires_at"],
        "supersedes_receipt_sha256": verification["supersedes_receipt_sha256"],
        "environment_id": environment_id,
        "issuer": issuer,
        "jwks_url": jwks_url,
        "audience": audience,
        "deployment_trust_manifest_sha256": runtime_identity.deployment_trust_manifest_sha256,
        "runtime_identity_acceptance_receipt_sha256": receipt["runtime_identity_acceptance_receipt_sha256"],
        "trust_manifest_sha256": verification["trust_manifest_sha256"],
        "signature_verified": True,
        "acknowledgement_current": verification["acknowledgement_current"],
        "independent_origin_review_completed": False,
        "authorization_changed": False,
        "production_access_granted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--signature", type=Path, required=True)
    parser.add_argument("--public-key", type=Path, required=True)
    parser.add_argument("--trust-manifest", type=Path, required=True)
    args = parser.parse_args()
    try:
        runtime_identity = load_runtime_workload_identity()
        issuer = os.environ.get(ISSUER_ENV, "").strip()
        jwks_url = os.environ.get(JWKS_URL_ENV, "").strip()
        audience = os.environ.get(AUDIENCE_ENV, "").strip()
        environment_id = os.environ.get(ENVIRONMENT_ID_ENV, "").strip()
        report = verify_acknowledgement(
            receipt_path=args.receipt, signature_path=args.signature, public_key_path=args.public_key,
            trust_manifest_path=args.trust_manifest, runtime_identity=runtime_identity,
            issuer=issuer, jwks_url=jwks_url, audience=audience, environment_id=environment_id,
        )
    except (OSError, UnicodeDecodeError, ValueError, ValidationError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
