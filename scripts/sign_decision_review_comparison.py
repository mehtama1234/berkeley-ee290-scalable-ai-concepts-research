#!/usr/bin/env python3
"""Sign one canonical comparison report with an operator-held Ed25519 private key."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

ARTIFACT_KIND = "decision_review_repeatability_comparison"
MAX_BYTES = 8 * 1024 * 1024


def canonical_digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def read(path: Path, max_bytes: int) -> bytes:
    _, _, value = hash_file_no_follow(path, max_bytes=max_bytes, collect_bytes=True)
    if value is None:
        raise ValueError("input_read_failed")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("--private-key", required=True, type=Path, help="operator-held Ed25519 private key in PEM format")
    parser.add_argument("--output", required=True, type=Path, help="new mode-0600 signature envelope; never overwrites")
    args = parser.parse_args()
    try:
        comparison = decode_unique_json(read(args.comparison, MAX_BYTES).decode("utf-8"))
        if not isinstance(comparison, dict):
            raise ValueError("comparison_must_be_object")
        schema = decode_unique_json((ROOT / "vision/schemas/decision-review-repeatability-comparison-v1.schema.json").read_text())
        Draft202012Validator(schema).validate(comparison)
        digest = canonical_digest({key: value for key, value in comparison.items() if key != "comparison_sha256"})
        if digest != comparison["comparison_sha256"]:
            raise ValueError("comparison_sha256_mismatch")
        private_key = serialization.load_pem_private_key(read(args.private_key, 64 * 1024), password=None)
        if not isinstance(private_key, Ed25519PrivateKey):
            raise ValueError("comparison signatures require an Ed25519 private key")
        public_der = private_key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        key_id = hashlib.sha256(public_der).hexdigest()
        message = f"aetherstack-decision-review-repeatability-comparison-signature-v1\0{ARTIFACT_KIND}\0{digest}".encode("ascii")
        envelope = {
            "schema": "aetherstack.decision-review-repeatability-comparison-signature/1",
            "algorithm": "Ed25519", "artifact_kind": ARTIFACT_KIND,
            "artifact_sha256": digest, "key_id": key_id,
            "signature_base64": base64.b64encode(private_key.sign(message)).decode("ascii"),
        }
        envelope_schema = decode_unique_json((ROOT / "vision/schemas/decision-review-repeatability-comparison-signature-v1.schema.json").read_text())
        Draft202012Validator(envelope_schema).validate(envelope)
        content = (json.dumps(envelope, sort_keys=True, indent=2) + "\n").encode()
        atomic_create_artifact(args.output, content, mode=0o600)
    except Exception as exc:
        print(json.dumps({"signed": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"signed": True, "artifact_kind": ARTIFACT_KIND,
                      "artifact_sha256": digest, "key_id": key_id,
                      "signature_file_sha256": hashlib.sha256(content).hexdigest()}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
