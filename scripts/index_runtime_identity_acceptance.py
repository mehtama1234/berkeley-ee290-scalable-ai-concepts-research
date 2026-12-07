#!/usr/bin/env python3
"""Verify and append a signed runtime-identity acceptance receipt to its renewal chain."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.runtime_identity_acceptance_registry import append_acceptance, reconcile_registry  # noqa: E402
from scripts.verify_runtime_identity_acceptance import verify_acceptance  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    for name in ("discovery", "jwks", "token", "receipt", "signature", "public-key", "trust-manifest"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("issuer", "jwks-url", "audience", "environment-id"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    try:
        report = verify_acceptance(
            discovery_path=args.discovery, jwks_path=args.jwks, token_path=args.token,
            receipt_path=args.receipt, signature_path=args.signature,
            public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
            expected_issuer=args.issuer, expected_jwks_url=args.jwks_url,
            expected_audience=args.audience, environment_id=args.environment_id,
        )
        record = append_acceptance(args.registry, report)
        chain = reconcile_registry(args.registry, environment_id=args.environment_id)
    except Exception as exc:
        print(json.dumps({"indexed": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"indexed": True, "sequence": record["supersession_sequence"],
                      "receipt_sha256": record["receipt_sha256"],
                      "registry_sha256": chain["registry_sha256"],
                      "authorization_changed": False, "production_access_granted": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
