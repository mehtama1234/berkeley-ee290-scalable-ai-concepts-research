#!/usr/bin/env python3
"""Index a signed deployment pin-provenance attestation in its append-only renewal chain."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.deployment_identity_checkpoint_pin_provenance import verify_attestation_signature, verify_configuration_signature  # noqa: E402
from scripts.deployment_identity_checkpoint_pin_provenance_registry import append_attestation, reconcile_registry  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--signature", required=True, type=Path)
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--trust-manifest", required=True, type=Path)
    parser.add_argument("--trust-manifest-sha256", required=True)
    parser.add_argument("--configuration-signature", required=True, type=Path)
    parser.add_argument("--configuration-public-key", required=True, type=Path)
    parser.add_argument("--configuration-trust-manifest", required=True, type=Path)
    parser.add_argument("--configuration-trust-manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        verified = verify_attestation_signature(
            receipt_path=args.receipt, signature_path=args.signature, public_key_path=args.public_key,
            trust_manifest_path=args.trust_manifest,
            expected_trust_manifest_sha256=args.trust_manifest_sha256,
        )
        configuration = verify_configuration_signature(
            receipt_path=args.receipt, signature_path=args.configuration_signature,
            public_key_path=args.configuration_public_key,
            trust_manifest_path=args.configuration_trust_manifest,
            expected_trust_manifest_sha256=args.configuration_trust_manifest_sha256,
            owner_key_id=verified["key_id"], owner_reviewer_id=verified["reviewer_id"],
        )
        verified.update(configuration)
        record = append_attestation(args.registry, verified)
        chain = reconcile_registry(args.registry)
    except Exception as exc:
        print(json.dumps({"indexed": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"indexed": True, "sequence": record["attestation_sequence"],
                      "attestation_sha256": record["attestation_sha256"],
                      "registry_sha256": chain["registry_sha256"],
                      "authorization_changed": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
