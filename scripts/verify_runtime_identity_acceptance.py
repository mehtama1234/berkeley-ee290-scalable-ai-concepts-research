#!/usr/bin/env python3
"""Verify exact OIDC discovery/JWKS bytes, a projected workload token, and signed owner acceptance."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import jwt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file  # noqa: E402
from scripts.runtime_workload_identity import MAX_TOKEN_BYTES, verify_workload_token  # noqa: E402
from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

KIND = "runtime_identity_acceptance"
REQUIRED_CLAIMS = ["sub", "workload_identity", "deployment_revision",
                   "deployment_trust_manifest_sha256", "runtime_source_configuration_trust_manifest_sha256",
                   "runtime_identity_acceptance_receipt_sha256"]
SCHEMA_PATH = ROOT / "vision/schemas/runtime-identity-acceptance-v1.schema.json"
REPORT_SCHEMA_PATH = ROOT / "vision/schemas/runtime-identity-acceptance-report-v1.schema.json"
MAX_ACCEPTANCE_SECONDS = 90 * 24 * 60 * 60
DOMAIN = f"aetherstack-external-governance-receipt-v1\0{KIND}\0".encode()


def _schema() -> dict:
    return decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))


def create_receipt(*, acceptance_id: str, reviewer_id: str, environment_id: str,
                   issuer: str, jwks_url: str, audience: str, discovery_path: Path,
                   jwks_path: Path, deployment_trust_manifest_sha256: str,
                   runtime_source_configuration_trust_manifest_sha256: str,
                   decision: str, rationale: str, expires_at: str,
                   sequence: int = 1, supersedes_receipt_sha256: str | None = None) -> dict:
    if type(sequence) is not int or sequence < 1 or ((sequence == 1) != (supersedes_receipt_sha256 is None)):
        raise ValueError("runtime_identity_acceptance_sequence_supersession_invalid")
    discovery_raw = read_file(discovery_path, MAX_BYTES)
    jwks_raw = read_file(jwks_path, MAX_BYTES)
    value = {
        "schema": "aetherstack.runtime-identity-acceptance/1",
        "acceptance_id": acceptance_id.strip(), "sequence": sequence,
        "supersedes_receipt_sha256": supersedes_receipt_sha256,
        "reviewer_id": reviewer_id.strip(),
        "environment_id": environment_id.strip(), "issuer": issuer.strip(),
        "jwks_url": jwks_url.strip(), "audience": audience.strip(),
        "discovery_sha256": hashlib.sha256(discovery_raw).hexdigest(),
        "jwks_sha256": hashlib.sha256(jwks_raw).hexdigest(),
        "deployment_trust_manifest_sha256": deployment_trust_manifest_sha256,
        "runtime_source_configuration_trust_manifest_sha256": runtime_source_configuration_trust_manifest_sha256,
        "required_claims": REQUIRED_CLAIMS, "decision": decision,
        "reviewed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "expires_at": expires_at, "rationale": rationale.strip(),
    }
    value["receipt_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(value)
    expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc) or (expiry - datetime.now(timezone.utc)).total_seconds() > MAX_ACCEPTANCE_SECONDS:
        raise ValueError("runtime_identity_acceptance_expiry_must_be_within_90_days")
    return value


def sign_receipt(receipt_path: Path, private_key_path: Path) -> dict:
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({k: v for k, v in receipt.items() if k != "receipt_sha256"}) != receipt["receipt_sha256"]:
        raise ValueError("runtime_identity_acceptance_receipt_digest_mismatch")
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("runtime_identity_acceptance_requires_ed25519_private_key")
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"schema": "aetherstack.external-governance-receipt-signature/1", "algorithm": "Ed25519",
            "artifact_kind": KIND, "artifact_sha256": receipt["receipt_sha256"],
            "key_id": hashlib.sha256(der).hexdigest(),
            "signature_base64": base64.b64encode(key.sign(DOMAIN + receipt["receipt_sha256"].encode())).decode()}


class _PinnedJWKS:
    def __init__(self, keys: list[dict]):
        self.keys = {item["kid"]: item for item in keys if isinstance(item, dict) and isinstance(item.get("kid"), str)}
        if len(self.keys) != len(keys):
            raise ValueError("runtime_identity_acceptance_jwks_kid_missing_or_duplicate")

    def get_signing_key_from_jwt(self, token: str):
        header = jwt.get_unverified_header(token)
        item = self.keys.get(header.get("kid"))
        if item is None or item.get("use", "sig") != "sig" or item.get("alg") not in {None, header.get("alg")}:
            raise ValueError("runtime_identity_acceptance_jwks_signing_key_not_found")
        return SimpleNamespace(key=jwt.PyJWK.from_dict(item).key)


def verify_acceptance(*, discovery_path: Path, jwks_path: Path, token_path: Path,
                      receipt_path: Path, signature_path: Path, public_key_path: Path,
                      trust_manifest_path: Path, expected_issuer: str,
                      expected_jwks_url: str, expected_audience: str,
                      environment_id: str, now: datetime | None = None) -> dict:
    discovery_raw = read_file(discovery_path, MAX_BYTES)
    jwks_raw = read_file(jwks_path, MAX_BYTES)
    token_raw = read_file(token_path, MAX_TOKEN_BYTES)
    receipt = decode_unique_json(read_file(receipt_path, MAX_BYTES).decode())
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(receipt)
    digest = canonical_digest({k: v for k, v in receipt.items() if k != "receipt_sha256"})
    if digest != receipt["receipt_sha256"]:
        raise ValueError("runtime_identity_acceptance_receipt_digest_mismatch")
    public_key = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("runtime_identity_acceptance_requires_ed25519_public_key")
    der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode())
    if (signature.get("schema") != "aetherstack.external-governance-receipt-signature/1"
            or signature.get("algorithm") != "Ed25519" or signature.get("artifact_kind") != KIND
            or signature.get("artifact_sha256") != digest or signature.get("key_id") != key_id):
        raise ValueError("runtime_identity_acceptance_signature_binding_invalid")
    try:
        public_key.verify(base64.b64decode(signature["signature_base64"], validate=True), DOMAIN + digest.encode())
    except (InvalidSignature, ValueError):
        raise ValueError("runtime_identity_acceptance_signature_invalid") from None
    manifest = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
                                     expected_sha256=receipt["deployment_trust_manifest_sha256"],
                                     key_id=key_id, artifact_kind=KIND)
    if manifest["owner"] != receipt["reviewer_id"]:
        raise ValueError("runtime_identity_acceptance_reviewer_owner_mismatch")
    instant = now or datetime.now(timezone.utc)
    reviewed_at = datetime.fromisoformat(receipt["reviewed_at"].replace("Z", "+00:00"))
    expires_at = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    if (reviewed_at.tzinfo is None or expires_at.tzinfo is None or reviewed_at > instant
            or expires_at <= instant or expires_at <= reviewed_at
            or (expires_at - reviewed_at).total_seconds() > MAX_ACCEPTANCE_SECONDS):
        raise ValueError("runtime_identity_acceptance_validity_window_invalid")
    discovery = decode_unique_json(discovery_raw.decode("utf-8"))
    jwks = decode_unique_json(jwks_raw.decode("utf-8"))
    if not isinstance(jwks, dict) or not isinstance(jwks.get("keys"), list):
        raise ValueError("runtime_identity_acceptance_jwks_invalid")
    expected = {"environment_id": environment_id, "issuer": expected_issuer,
                "jwks_url": expected_jwks_url, "audience": expected_audience,
                "discovery_sha256": hashlib.sha256(discovery_raw).hexdigest(),
                "jwks_sha256": hashlib.sha256(jwks_raw).hexdigest()}
    if any(receipt.get(field) != value for field, value in expected.items()):
        raise ValueError("runtime_identity_acceptance_receipt_does_not_bind_supplied_configuration")
    if discovery.get("issuer") != expected_issuer or discovery.get("jwks_uri") != expected_jwks_url:
        raise ValueError("runtime_identity_acceptance_discovery_mismatch")
    try:
        token = token_raw.decode("ascii").strip()
    except UnicodeDecodeError:
        raise ValueError("runtime_identity_acceptance_token_encoding_invalid") from None
    runtime_identity = verify_workload_token(token, issuer=expected_issuer, audience=expected_audience,
                                             jwks_client=_PinnedJWKS(jwks["keys"]))
    if (runtime_identity.deployment_trust_manifest_sha256 != receipt["deployment_trust_manifest_sha256"]
            or runtime_identity.runtime_source_configuration_trust_manifest_sha256 != receipt["runtime_source_configuration_trust_manifest_sha256"]
            or runtime_identity.runtime_identity_acceptance_receipt_sha256 != digest):
        raise ValueError("runtime_identity_acceptance_token_policy_claim_mismatch")
    if receipt["decision"] != "accept":
        raise ValueError("runtime_identity_acceptance_operator_rejected_configuration")
    report = {"schema": "aetherstack.runtime-identity-acceptance-report/1",
            "status": "verified_operator_acceptance", "acceptance_id": receipt["acceptance_id"],
            "sequence": receipt["sequence"], "supersedes_receipt_sha256": receipt["supersedes_receipt_sha256"],
            "reviewer_id": receipt["reviewer_id"], "environment_id": environment_id,
            "issuer": expected_issuer, "jwks_url": expected_jwks_url, "audience": expected_audience,
            "discovery_sha256": expected["discovery_sha256"], "jwks_sha256": expected["jwks_sha256"],
            "runtime_identity_token_sha256": runtime_identity.token_sha256,
            "workload_identity": runtime_identity.workload_identity,
            "deployment_revision": runtime_identity.deployment_revision,
            "deployment_trust_manifest_sha256": runtime_identity.deployment_trust_manifest_sha256,
            "runtime_source_configuration_trust_manifest_sha256": runtime_identity.runtime_source_configuration_trust_manifest_sha256,
            "runtime_identity_acceptance_receipt_sha256": runtime_identity.runtime_identity_acceptance_receipt_sha256,
            "required_claims_verified": REQUIRED_CLAIMS, "receipt_sha256": digest,
            "signature_verified": True, "operator_acceptance_verified": True,
            "review_expires_at": receipt["expires_at"], "issuer_origin_independently_verified": False,
            "configuration_authority_origin_independently_verified": False,
            "production_access_granted": False, "authorization_changed": False}
    Draft202012Validator(decode_unique_json(REPORT_SCHEMA_PATH.read_text(encoding="utf-8")),
                         format_checker=FormatChecker()).validate(report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    for name in ("acceptance-id", "reviewer-id", "environment-id", "issuer", "jwks-url", "audience",
                 "deployment-trust-manifest-sha256", "runtime-source-configuration-trust-manifest-sha256",
                 "decision", "rationale", "expires-at"):
        create.add_argument(f"--{name}", required=True)
    create.add_argument("--discovery", type=Path, required=True)
    create.add_argument("--jwks", type=Path, required=True)
    create.add_argument("--sequence", type=int, default=1)
    create.add_argument("--supersedes-receipt-sha256")
    create.add_argument("--output", type=Path, required=True)
    sign = sub.add_parser("sign")
    sign.add_argument("receipt", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    for name in ("discovery", "jwks", "token", "receipt", "signature", "public-key", "trust-manifest"):
        verify.add_argument(f"--{name}", type=Path, required=True)
    for name in ("issuer", "jwks-url", "audience", "environment-id"):
        verify.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            receipt = create_receipt(
                acceptance_id=args.acceptance_id, reviewer_id=args.reviewer_id, environment_id=args.environment_id,
                issuer=args.issuer, jwks_url=args.jwks_url, audience=args.audience,
                discovery_path=args.discovery, jwks_path=args.jwks,
                deployment_trust_manifest_sha256=args.deployment_trust_manifest_sha256,
                runtime_source_configuration_trust_manifest_sha256=args.runtime_source_configuration_trust_manifest_sha256,
                decision=args.decision, rationale=args.rationale, expires_at=args.expires_at,
                sequence=args.sequence, supersedes_receipt_sha256=args.supersedes_receipt_sha256,
            )
            from scripts.safe_artifact import atomic_create_artifact
            atomic_create_artifact(args.output, (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"created": True, "receipt_sha256": receipt["receipt_sha256"], "authorization_changed": False}
        elif args.command == "sign":
            signature = sign_receipt(args.receipt, args.private_key)
            from scripts.safe_artifact import atomic_create_artifact
            atomic_create_artifact(args.output, (json.dumps(signature, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            report = {"signed": True, "receipt_sha256": signature["artifact_sha256"], "authorization_changed": False}
        else:
            report = verify_acceptance(discovery_path=args.discovery, jwks_path=args.jwks, token_path=args.token,
                                       receipt_path=args.receipt, signature_path=args.signature,
                                       public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                                       expected_issuer=args.issuer, expected_jwks_url=args.jwks_url,
                                       expected_audience=args.audience, environment_id=args.environment_id)
    except Exception as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
