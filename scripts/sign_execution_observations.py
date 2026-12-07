#!/usr/bin/env python3
"""Sign an execution-observation manifest with an executor-held Ed25519 key."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from app.backend.execution_observations import (
    OBSERVATION_SIGNATURE_DOMAIN, ExecutionObservationManifest, canonical_observation_bytes,
)
from services.common.private_files import FileTooLargeError, NoFollowFileError, hash_file_no_follow
from services.common.strict_json import decode_unique_json
from scripts.safe_artifact import atomic_create_artifact

MAX_MANIFEST_BYTES = 8 * 1024 * 1024
MAX_KEY_BYTES = 64 * 1024


def _read(path: Path, limit: int, label: str) -> bytes:
    try:
        _, _, payload = hash_file_no_follow(path, max_bytes=limit, collect_bytes=True)
    except FileTooLargeError:
        raise ValueError(f"{label} exceeds the {limit}-byte limit") from None
    except (NoFollowFileError, OSError, ValueError):
        raise ValueError(f"{label} cannot be read safely") from None
    if payload is None:
        raise ValueError(f"{label} cannot be read safely")
    return payload


def sign_manifest(manifest_bytes: bytes, private_key_pem: bytes) -> tuple[bytes, str, str]:
    try:
        source_value = decode_unique_json(manifest_bytes.decode("utf-8"))
        manifest = ExecutionObservationManifest.model_validate(source_value)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        raise ValueError("execution-observation manifest is invalid") from None
    if manifest.signature is not None:
        raise ValueError("refusing to replace an existing observation signature")
    try:
        private_key = serialization.load_pem_private_key(private_key_pem, password=None)
    except (TypeError, ValueError):
        raise ValueError("executor private key is not an unencrypted PEM key") from None
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("executor private key must use Ed25519")
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_id = hashlib.sha256(public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    signature = private_key.sign(OBSERVATION_SIGNATURE_DOMAIN + canonical_observation_bytes(manifest))
    source_value["signature"] = {
        "schema": "aetherstack.execution-observations-signature/1",
        "algorithm": "Ed25519",
        "key_id": key_id,
        "signature_base64": base64.b64encode(signature).decode("ascii"),
    }
    signed_manifest = ExecutionObservationManifest.model_validate(source_value)
    signed_bytes = (json.dumps(
        signed_manifest.model_dump(mode="json", by_alias=True),
        sort_keys=True, separators=(",", ":"),
    ) + "\n").encode("utf-8")
    return signed_bytes, key_id, hashlib.sha256(public_pem).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="unsigned observation manifest")
    parser.add_argument("--private-key", required=True, type=Path, help="executor-held Ed25519 private PEM")
    parser.add_argument("--output", required=True, type=Path, help="new signed manifest path")
    args = parser.parse_args(argv)
    try:
        unsigned = _read(args.manifest, MAX_MANIFEST_BYTES, "observation manifest")
        private = _read(args.private_key, MAX_KEY_BYTES, "executor private key")
        signed, key_id, public_key_sha256 = sign_manifest(unsigned, private)
        atomic_create_artifact(args.output, signed, mode=0o600)
    except FileExistsError:
        print("signing failed: output already exists", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"signing failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "status": "signed",
        "output_sha256": hashlib.sha256(signed).hexdigest(),
        "executor_key_id": key_id,
        "executor_public_key_sha256": public_key_sha256,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
