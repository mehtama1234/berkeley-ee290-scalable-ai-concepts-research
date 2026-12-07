#!/usr/bin/env python3
"""Verify dual-control approval for a trial-bound executor-key rotation."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES, MAX_KEY_BYTES
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/executor-key-rotation-approval-v1.schema.json"
DOMAIN = b"aetherstack-executor-key-rotation-approval-v1\0"
APPROVAL_ROLE = "executor_key_rotation_approval"
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def canonical_digest(value: dict) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def trial_binding_digest(manifest: dict) -> str:
    """Hash the preregistration with only this approval artifact omitted."""
    if (not isinstance(manifest, dict)
            or manifest.get("schema") != "aetherstack.trial-input-manifest/1"
            or not isinstance(manifest.get("artifacts"), list)):
        raise ValueError("trial_input_manifest_invalid")
    proofs = [item for item in manifest["artifacts"]
              if isinstance(item, dict) and item.get("role") == "executor_key_rotation_approval"]
    if len(proofs) > 1:
        raise ValueError("trial_manifest_has_duplicate_rotation_approvals")
    bound = dict(manifest)
    bound["artifacts"] = [
        item for item in manifest["artifacts"]
        if not isinstance(item, dict) or item.get("role") != "executor_key_rotation_approval"
    ]
    return canonical_digest(bound)


def _artifact(root: Path, reference: str, limit: int = MAX_BYTES) -> tuple[Path, bytes]:
    pure = PurePosixPath(reference)
    if (not reference or pure.is_absolute() or "\\" in reference
            or any(part in {"", ".", ".."} for part in pure.parts)):
        raise ValueError("rotation_evidence_reference_invalid")
    path = root.joinpath(*pure.parts)
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        raw = read_file(path, limit)
    except (OSError, ValueError):
        raise ValueError("rotation_evidence_artifact_unavailable") from None
    return path, raw


def _public_key(root: Path, reference: str, expected_sha256: str) -> tuple[Ed25519PublicKey, str]:
    path, raw = _artifact(root, reference, MAX_KEY_BYTES)
    observed, _, _ = hash_file_no_follow(path, max_bytes=MAX_KEY_BYTES, collect_bytes=False)
    if observed != expected_sha256:
        raise ValueError("rotation_signer_public_key_pin_mismatch")
    key = serialization.load_pem_public_key(raw)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("rotation_approvals_require_ed25519")
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return key, hashlib.sha256(der).hexdigest()


def verify_rotation_approval(
    approval_path: Path, source_root: Path, trial_manifest: dict, *,
    expected_previous_key_sha256: str, expected_successor_key_sha256: str,
    expected_trust_manifest_sha256: str, expected_approval_sha256: str,
    now: datetime | None = None,
) -> dict:
    root = source_root.resolve(strict=True)
    raw = read_file(approval_path, MAX_BYTES)
    approval_digest, _, _ = hash_file_no_follow(approval_path, max_bytes=MAX_BYTES, collect_bytes=False)
    if approval_digest != expected_approval_sha256:
        raise ValueError("rotation_approval_bytes_differ_from_preregistered_source")
    proof_item = next(item for item in trial_manifest["artifacts"]
                      if item.get("role") == "executor_key_rotation_approval")
    try:
        approval_reference = approval_path.resolve(strict=True).relative_to(root).as_posix()
    except (OSError, ValueError):
        raise ValueError("rotation_approval_outside_source_root") from None
    if proof_item.get("reference") != approval_reference or proof_item.get("sha256") != expected_approval_sha256:
        raise ValueError("rotation_approval_reference_differs_from_trial_manifest")
    value = decode_unique_json(raw.decode("utf-8"))
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    try:
        Draft202012Validator(schema).validate(value)
    except ValidationError as exc:
        raise ValueError("rotation_approval_schema_invalid") from exc

    if value["trial_binding_sha256"] != trial_binding_digest(trial_manifest):
        raise ValueError("rotation_approval_trial_binding_mismatch")
    if value["trust_manifest_sha256"] != expected_trust_manifest_sha256:
        raise ValueError("rotation_approval_trust_pin_mismatch")

    for label, item, expected in (
        ("previous", value["previous_key"], expected_previous_key_sha256),
        ("successor", value["successor_key"], expected_successor_key_sha256),
    ):
        if item["public_key_pem_sha256"] != expected:
            raise ValueError(f"rotation_{label}_key_pin_mismatch")
        key_path, key_raw = _artifact(root, item["public_key_reference"], MAX_KEY_BYTES)
        observed, _, _ = hash_file_no_follow(key_path, max_bytes=MAX_KEY_BYTES, collect_bytes=False)
        if observed != expected:
            raise ValueError(f"rotation_{label}_key_bytes_mismatch")
        key = serialization.load_pem_public_key(key_raw)
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("rotation_executor_keys_require_ed25519")
        der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        if hashlib.sha256(der).hexdigest() != item["key_id"]:
            raise ValueError(f"rotation_{label}_key_id_mismatch")

    effective = datetime.fromisoformat(value["effective_at"].replace("Z", "+00:00"))
    if effective.tzinfo is None or effective.utcoffset() is None:
        raise ValueError("rotation_effective_at_requires_timezone")
    instant = now or datetime.now(timezone.utc)
    if effective.astimezone(timezone.utc) > instant.astimezone(timezone.utc):
        raise ValueError("rotation_not_yet_effective")

    trust_path, trust_raw = _artifact(root, value["trust_manifest_reference"], MAX_BYTES)
    trust_digest, _, _ = hash_file_no_follow(trust_path, max_bytes=MAX_BYTES, collect_bytes=False)
    if trust_digest != expected_trust_manifest_sha256:
        raise ValueError("rotation_trust_manifest_bytes_mismatch")
    trust = decode_unique_json(trust_raw.decode("utf-8"))
    # The policy pin is common to both approvers. A revoked disposition is
    # accepted only when the same pinned manifest explicitly revokes the old key.
    old_key_id = value["previous_key"]["key_id"]
    if value["old_key_disposition"] == "revoked":
        old_entry = next((item for item in trust.get("keys", []) if item.get("key_id") == old_key_id), None)
        if old_entry is None or old_entry.get("revoked") is not True:
            raise ValueError("previous_executor_key_not_revoked_in_pinned_trust_manifest")

    payload = {key: item for key, item in value.items() if key not in {
        "approvals", "rotation_payload_sha256", "production_access_granted", "authorization_changed",
    }}
    payload_digest = canonical_digest(payload)
    if value["rotation_payload_sha256"] != payload_digest:
        raise ValueError("rotation_payload_digest_mismatch")

    approver_ids: set[str] = set()
    signer_ids: set[str] = set()
    roles: set[str] = set()
    changing_artifacts: list[tuple[Path, str]] = [(approval_path, expected_approval_sha256),
                                                   (trust_path, expected_trust_manifest_sha256)]
    for approval in value["approvals"]:
        signer_path, signer_raw = _artifact(root, approval["signer_public_key_reference"], MAX_KEY_BYTES)
        key, signer_id = _public_key(
            root, approval["signer_public_key_reference"], approval["signer_public_key_sha256"],
        )
        changing_artifacts.append((signer_path, approval["signer_public_key_sha256"]))
        if signer_id in signer_ids or approval["approver_id"] in approver_ids:
            raise ValueError("rotation_approvers_and_signer_keys_must_be_distinct")
        policy = verify_trust_manifest(
            trust_raw, expected_sha256=expected_trust_manifest_sha256,
            key_id=signer_id, artifact_kind=APPROVAL_ROLE, now=instant,
        )
        if policy["owner"] != approval["approver_id"]:
            raise ValueError("rotation_approver_does_not_match_trust_manifest_owner")
        trust_entry = next(item for item in trust["keys"] if item["key_id"] == signer_id)
        if approval["role"] not in trust_entry.get("authorized_roles", []):
            raise ValueError("rotation_signer_role_not_authorized_by_trust_manifest")
        try:
            key.verify(base64.b64decode(approval["signature_base64"], validate=True), DOMAIN + payload_digest.encode())
        except (InvalidSignature, ValueError):
            raise ValueError("rotation_approval_signature_invalid") from None
        signer_ids.add(signer_id)
        approver_ids.add(approval["approver_id"])
        roles.add(approval["role"])
    if roles != {"executor_key_owner", "independent_security_approver"}:
        raise ValueError("rotation_approval_roles_incomplete")

    # Recheck source bytes after verification to detect mutation during reads.
    changing_artifacts.extend((root.joinpath(*PurePosixPath(item["public_key_reference"]).parts),
                               item["public_key_pem_sha256"])
                              for item in (value["previous_key"], value["successor_key"]))
    for path, expected in changing_artifacts:
        observed, _, _ = hash_file_no_follow(path, max_bytes=MAX_BYTES, collect_bytes=False)
        if observed != expected:
            raise ValueError("rotation_evidence_changed_during_verification")
    return {
        "status": "verified",
        "rotation_id": value["rotation_id"],
        "rotation_payload_sha256": payload_digest,
        "trial_binding_sha256": value["trial_binding_sha256"],
        "previous_key_id": value["previous_key"]["key_id"],
        "successor_key_id": value["successor_key"]["key_id"],
        "old_key_disposition": value["old_key_disposition"],
        "approval_count": 2,
        "approver_ids": sorted(approver_ids),
        "approval_roles_authorized_by_pinned_policy": True,
        "physical_key_custody_independently_observed": False,
        "production_access_granted": False,
        "authorization_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approval", type=Path)
    parser.add_argument("trial_input_manifest", type=Path)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--previous-key-sha256", required=True)
    parser.add_argument("--successor-key-sha256", required=True)
    parser.add_argument("--trust-manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        manifest = decode_unique_json(read_file(args.trial_input_manifest, MAX_BYTES).decode("utf-8"))
        result = verify_rotation_approval(
            args.approval, args.source_root, manifest,
            expected_previous_key_sha256=args.previous_key_sha256,
            expected_successor_key_sha256=args.successor_key_sha256,
            expected_trust_manifest_sha256=args.trust_manifest_sha256,
            expected_approval_sha256=hashlib.sha256(read_file(args.approval, MAX_BYTES)).hexdigest(),
        )
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
