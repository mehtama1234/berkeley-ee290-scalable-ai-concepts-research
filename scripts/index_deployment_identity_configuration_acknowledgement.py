#!/usr/bin/env python3
"""Verify a platform-owner acknowledgment and append it to the private hash-chain index."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.deployment_identity_acknowledgement_registry import append_acknowledgement
from scripts.runtime_workload_identity import AUDIENCE_ENV, ISSUER_ENV, JWKS_URL_ENV, load_runtime_workload_identity
from scripts.verify_deployment_identity_configuration_acknowledgement import verify_acknowledgement
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--signature", type=Path, required=True)
    parser.add_argument("--public-key", type=Path, required=True)
    parser.add_argument("--trust-manifest", type=Path, required=True)
    parser.add_argument("--index", type=Path, required=True)
    args = parser.parse_args()
    try:
        identity = load_runtime_workload_identity()
        verified = verify_acknowledgement(
            receipt_path=args.receipt, signature_path=args.signature, public_key_path=args.public_key,
            trust_manifest_path=args.trust_manifest, runtime_identity=identity,
            issuer=os.environ.get(ISSUER_ENV, "").strip(), jwks_url=os.environ.get(JWKS_URL_ENV, "").strip(),
            audience=os.environ.get(AUDIENCE_ENV, "").strip(),
            environment_id=os.environ.get("AETHERSTACK_ENVIRONMENT_ID", "").strip(),
        )
        record = append_acknowledgement(args.index, verified)
    except Exception as exc:
        print(json.dumps({"appended": False, "error": str(exc).replace(" ", "_")}, sort_keys=True))
        return 2
    print(json.dumps({"appended": True, "sequence": record["sequence"],
                      "entry_sha256": record["entry_sha256"],
                      "authorization_changed": False, "production_access_granted": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
