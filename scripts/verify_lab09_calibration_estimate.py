#!/usr/bin/env python3
"""Recompute a Lab 09 estimate from its source-pinned input bundle."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from jsonschema import ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.calibrate_lab09_scenario import MAX_SOURCE_BYTES, _digest, calibrate
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json


def verify_artifact(artifact: object, bundle: object, source_root: Path, *,
        approval_trust_runtime_pin: Path | None = None,
        approval_trust_runtime_pin_sha256: str | None = None,
        runtime_pin_custody_approval: Path | None = None,
        runtime_pin_custody_signature: Path | None = None,
        runtime_pin_custody_public_key: Path | None = None,
        runtime_pin_custody_trust_manifest: Path | None = None,
        runtime_pin_custody_trust_manifest_sha256: str | None = None,
        runtime_pin_custody_approval_sha256: str | None = None,
        runtime_pin_origin_review: Path | None = None,
        runtime_pin_origin_review_signature: Path | None = None,
        runtime_pin_origin_review_public_key: Path | None = None,
        runtime_pin_origin_review_trust_manifest: Path | None = None,
        runtime_pin_origin_review_trust_manifest_sha256: str | None = None,
        runtime_pin_origin_review_sha256: str | None = None,
        runtime_pin_origin_review_registry: Path | None = None,
        runtime_pin_origin_review_checkpoint: Path | None = None,
        runtime_pin_origin_review_checkpoint_signature: Path | None = None,
        runtime_pin_origin_review_checkpoint_public_key: Path | None = None,
        runtime_pin_origin_review_checkpoint_trust_manifest: Path | None = None,
        runtime_pin_origin_review_checkpoint_trust_manifest_sha256: str | None = None,
        runtime_pin_origin_review_checkpoint_sha256: str | None = None,
        runtime_pin_origin_review_deployment_policy: Path | None = None,
        runtime_pin_origin_review_deployment_policy_signature: Path | None = None,
        runtime_pin_origin_review_deployment_policy_public_key: Path | None = None,
        runtime_pin_origin_review_deployment_policy_trust_manifest: Path | None = None,
        runtime_pin_origin_review_deployment_policy_trust_manifest_sha256: str | None = None,
        runtime_pin_origin_review_deployment_policy_sha256: str | None = None,
        runtime_pin_origin_review_deployment_policy_sequence: int | None = None,
        runtime_pin_origin_review_deployment_policy_previous_sha256: str | None = None,
        runtime_pin_origin_review_deployment_policy_registry: Path | None = None,
        runtime_pin_origin_review_deployment_policy_registry_sha256: str | None = None,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint: Path | None = None,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature: Path | None = None,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key: Path | None = None,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest: Path | None = None,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256: str | None = None,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256: str | None = None,
        runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint: Path | None = None,
        runtime_pin_origin_review_deployment_policy_succession_previous_signature: Path | None = None,
        runtime_pin_origin_review_deployment_policy_succession_head_pin: Path | None = None,
        runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256: str | None = None,
        runtime_pin_mountinfo_path: Path = Path("/proc/self/mountinfo"),
        runtime_pin_statvfs_fn=None) -> dict:
    if not isinstance(artifact, dict):
        raise ValueError("Lab 09 calibration estimate must be a JSON object")
    if _digest({key: value for key, value in artifact.items() if key != "artifact_sha256"}) != artifact.get("artifact_sha256"):
        raise ValueError("Lab 09 calibration estimate SHA-256 mismatch")
    if artifact.get("calibration_input_sha256") != _digest(bundle):
        raise ValueError("Lab 09 calibration estimate is bound to a different input bundle")
    expected = calibrate(bundle, source_root,
        approval_trust_runtime_pin=approval_trust_runtime_pin,
        approval_trust_runtime_pin_sha256=approval_trust_runtime_pin_sha256,
        runtime_pin_custody_approval=runtime_pin_custody_approval,
        runtime_pin_custody_signature=runtime_pin_custody_signature,
        runtime_pin_custody_public_key=runtime_pin_custody_public_key,
        runtime_pin_custody_trust_manifest=runtime_pin_custody_trust_manifest,
        runtime_pin_custody_trust_manifest_sha256=runtime_pin_custody_trust_manifest_sha256,
        runtime_pin_custody_approval_sha256=runtime_pin_custody_approval_sha256,
        runtime_pin_origin_review=runtime_pin_origin_review,
        runtime_pin_origin_review_signature=runtime_pin_origin_review_signature,
        runtime_pin_origin_review_public_key=runtime_pin_origin_review_public_key,
        runtime_pin_origin_review_trust_manifest=runtime_pin_origin_review_trust_manifest,
        runtime_pin_origin_review_trust_manifest_sha256=runtime_pin_origin_review_trust_manifest_sha256,
        runtime_pin_origin_review_sha256=runtime_pin_origin_review_sha256,
        runtime_pin_origin_review_registry=runtime_pin_origin_review_registry,
        runtime_pin_origin_review_checkpoint=runtime_pin_origin_review_checkpoint,
        runtime_pin_origin_review_checkpoint_signature=runtime_pin_origin_review_checkpoint_signature,
        runtime_pin_origin_review_checkpoint_public_key=runtime_pin_origin_review_checkpoint_public_key,
        runtime_pin_origin_review_checkpoint_trust_manifest=runtime_pin_origin_review_checkpoint_trust_manifest,
        runtime_pin_origin_review_checkpoint_trust_manifest_sha256=runtime_pin_origin_review_checkpoint_trust_manifest_sha256,
        runtime_pin_origin_review_checkpoint_sha256=runtime_pin_origin_review_checkpoint_sha256,
        runtime_pin_origin_review_deployment_policy=runtime_pin_origin_review_deployment_policy,
        runtime_pin_origin_review_deployment_policy_signature=runtime_pin_origin_review_deployment_policy_signature,
        runtime_pin_origin_review_deployment_policy_public_key=runtime_pin_origin_review_deployment_policy_public_key,
        runtime_pin_origin_review_deployment_policy_trust_manifest=runtime_pin_origin_review_deployment_policy_trust_manifest,
        runtime_pin_origin_review_deployment_policy_trust_manifest_sha256=runtime_pin_origin_review_deployment_policy_trust_manifest_sha256,
        runtime_pin_origin_review_deployment_policy_sha256=runtime_pin_origin_review_deployment_policy_sha256,
        runtime_pin_origin_review_deployment_policy_sequence=runtime_pin_origin_review_deployment_policy_sequence,
        runtime_pin_origin_review_deployment_policy_previous_sha256=runtime_pin_origin_review_deployment_policy_previous_sha256,
        runtime_pin_origin_review_deployment_policy_registry=runtime_pin_origin_review_deployment_policy_registry,
        runtime_pin_origin_review_deployment_policy_registry_sha256=runtime_pin_origin_review_deployment_policy_registry_sha256,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint=runtime_pin_origin_review_deployment_policy_succession_checkpoint,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature=runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key=runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest=runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256=runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256,
        runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256=runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256,
        runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint=runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint,
        runtime_pin_origin_review_deployment_policy_succession_previous_signature=runtime_pin_origin_review_deployment_policy_succession_previous_signature,
        runtime_pin_origin_review_deployment_policy_succession_head_pin=runtime_pin_origin_review_deployment_policy_succession_head_pin,
        runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256=runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256,
        runtime_pin_mountinfo_path=runtime_pin_mountinfo_path,
        runtime_pin_statvfs_fn=runtime_pin_statvfs_fn)
    observed_comparison = {key: value for key, value in artifact.items() if key not in {"generated_at", "artifact_sha256"}}
    expected_comparison = {key: value for key, value in expected.items() if key not in {"generated_at", "artifact_sha256"}}
    if observed_comparison != expected_comparison:
        raise ValueError("Lab 09 calibration estimate does not match recomputed source-pinned estimates")
    return {
        "valid": True, "artifact_sha256": artifact["artifact_sha256"],
        "calibration_input_sha256": artifact["calibration_input_sha256"],
        "source_rehash_and_estimate_recomputation": True,
        "promotion_eligible": False, "source_rights_verified": False,
        "held_out_execution_authorized": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--approval-trust-runtime-pin", type=Path, help="operator-managed runtime pin file (required for input v5/v6)")
    parser.add_argument("--approval-trust-runtime-pin-sha256", help="externally configured SHA-256 pin for the runtime pin file (required for input v5/v6)")
    parser.add_argument("--runtime-pin-custody-approval", type=Path, help="external custodian receipt (required for input v6/v7)")
    parser.add_argument("--runtime-pin-custody-signature", type=Path, help="external custodian receipt signature (required for input v6/v7)")
    parser.add_argument("--runtime-pin-custody-public-key", type=Path, help="external custodian verification key (required for input v6/v7)")
    parser.add_argument("--runtime-pin-custody-trust-manifest", type=Path, help="externally managed custodian trust manifest (required for input v6/v7)")
    parser.add_argument("--runtime-pin-custody-trust-manifest-sha256", help="externally configured SHA-256 for the custodian trust manifest (required for input v6/v7)")
    parser.add_argument("--runtime-pin-custody-approval-sha256", help="externally configured receipt digest (required for input v6/v7)")
    parser.add_argument("--runtime-pin-origin-review", type=Path, help="independent signed source review (required for input v7/v8)")
    parser.add_argument("--runtime-pin-origin-review-signature", type=Path, help="review signature envelope (required for input v7/v8)")
    parser.add_argument("--runtime-pin-origin-review-public-key", type=Path, help="reviewer verification key (required for input v7/v8)")
    parser.add_argument("--runtime-pin-origin-review-trust-manifest", type=Path, help="reviewer trust manifest (required for input v7/v8)")
    parser.add_argument("--runtime-pin-origin-review-trust-manifest-sha256", help="external reviewer trust digest (required for input v7/v8)")
    parser.add_argument("--runtime-pin-origin-review-sha256", help="externally configured review receipt digest (required for input v7/v8)")
    parser.add_argument("--runtime-pin-origin-review-registry", type=Path, help="external hash-linked review registry (required for input v8)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint", type=Path, help="signed registry current-head checkpoint (required for input v8)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-signature", type=Path, help="checkpoint signature (required for input v8)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-public-key", type=Path, help="checkpoint signer public key (required for input v8)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-trust-manifest", type=Path, help="checkpoint signer trust policy (required for input v8)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-trust-manifest-sha256", help="externally pinned checkpoint trust policy digest (required for input v8)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-sha256", help="externally pinned current checkpoint digest (required for input v8)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy", type=Path, help="signed deployment policy bound to the current checkpoint (required for input v9)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-signature", type=Path, help="deployment policy signature (required for input v9)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-public-key", type=Path, help="deployment policy signer public key (required for input v9)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-trust-manifest", type=Path, help="deployment policy signer trust manifest (required for input v9-v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-trust-manifest-sha256", help="separately configured deployment policy trust digest (required for input v9-v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-sha256", help="separately configured current deployment policy digest (required for input v9-v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-sequence", type=int, help="operator-pinned expected policy sequence (required for input v10-v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-previous-sha256", help="operator-pinned expected predecessor policy digest (required for input v10-v12; omit for sequence 1)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-registry", type=Path, help="append-only succession registry (required for input v11/v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-registry-sha256", help="external registry-byte digest (required for input v11/v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-checkpoint", type=Path, help="signed policy succession checkpoint (required for input v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-checkpoint-signature", type=Path, help="checkpoint signature (required for input v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-checkpoint-public-key", type=Path, help="checkpoint signer public key (required for input v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-checkpoint-trust-manifest", type=Path, help="separate checkpoint signer trust policy (required for input v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-checkpoint-trust-manifest-sha256", help="checkpoint trust policy digest (required for input v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-checkpoint-sha256", help="expected succession checkpoint digest (required for input v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-previous-checkpoint", type=Path, help="predecessor checkpoint when renewing a checkpoint")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-previous-signature", type=Path, help="predecessor checkpoint signature")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-head-pin", type=Path, help="read-only current-head pin (required for input v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-succession-head-pin-sha256", help="exact current-head pin digest (required for input v12)")
    args = parser.parse_args(argv)
    try:
        _, _, artifact_raw = hash_file_no_follow(args.artifact, max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
        _, _, input_raw = hash_file_no_follow(args.input, max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
        if artifact_raw is None or input_raw is None:
            raise ValueError("artifact or calibration input could not be read")
        artifact = decode_unique_json(artifact_raw.decode("utf-8"))
        bundle = decode_unique_json(input_raw.decode("utf-8"))
        report = verify_artifact(artifact, bundle, args.source_root,
            approval_trust_runtime_pin=args.approval_trust_runtime_pin,
            approval_trust_runtime_pin_sha256=args.approval_trust_runtime_pin_sha256,
            runtime_pin_custody_approval=args.runtime_pin_custody_approval,
            runtime_pin_custody_signature=args.runtime_pin_custody_signature,
            runtime_pin_custody_public_key=args.runtime_pin_custody_public_key,
            runtime_pin_custody_trust_manifest=args.runtime_pin_custody_trust_manifest,
            runtime_pin_custody_trust_manifest_sha256=args.runtime_pin_custody_trust_manifest_sha256,
            runtime_pin_custody_approval_sha256=args.runtime_pin_custody_approval_sha256,
            runtime_pin_origin_review=args.runtime_pin_origin_review,
            runtime_pin_origin_review_signature=args.runtime_pin_origin_review_signature,
            runtime_pin_origin_review_public_key=args.runtime_pin_origin_review_public_key,
            runtime_pin_origin_review_trust_manifest=args.runtime_pin_origin_review_trust_manifest,
            runtime_pin_origin_review_trust_manifest_sha256=args.runtime_pin_origin_review_trust_manifest_sha256,
            runtime_pin_origin_review_sha256=args.runtime_pin_origin_review_sha256,
            runtime_pin_origin_review_registry=args.runtime_pin_origin_review_registry,
            runtime_pin_origin_review_checkpoint=args.runtime_pin_origin_review_checkpoint,
            runtime_pin_origin_review_checkpoint_signature=args.runtime_pin_origin_review_checkpoint_signature,
            runtime_pin_origin_review_checkpoint_public_key=args.runtime_pin_origin_review_checkpoint_public_key,
            runtime_pin_origin_review_checkpoint_trust_manifest=args.runtime_pin_origin_review_checkpoint_trust_manifest,
            runtime_pin_origin_review_checkpoint_trust_manifest_sha256=args.runtime_pin_origin_review_checkpoint_trust_manifest_sha256,
            runtime_pin_origin_review_checkpoint_sha256=args.runtime_pin_origin_review_checkpoint_sha256,
            runtime_pin_origin_review_deployment_policy=args.runtime_pin_origin_review_deployment_policy,
            runtime_pin_origin_review_deployment_policy_signature=args.runtime_pin_origin_review_deployment_policy_signature,
            runtime_pin_origin_review_deployment_policy_public_key=args.runtime_pin_origin_review_deployment_policy_public_key,
            runtime_pin_origin_review_deployment_policy_trust_manifest=args.runtime_pin_origin_review_deployment_policy_trust_manifest,
            runtime_pin_origin_review_deployment_policy_trust_manifest_sha256=args.runtime_pin_origin_review_deployment_policy_trust_manifest_sha256,
            runtime_pin_origin_review_deployment_policy_sha256=args.runtime_pin_origin_review_deployment_policy_sha256,
            runtime_pin_origin_review_deployment_policy_sequence=args.runtime_pin_origin_review_deployment_policy_sequence,
            runtime_pin_origin_review_deployment_policy_previous_sha256=args.runtime_pin_origin_review_deployment_policy_previous_sha256,
            runtime_pin_origin_review_deployment_policy_registry=args.runtime_pin_origin_review_deployment_policy_registry,
            runtime_pin_origin_review_deployment_policy_registry_sha256=args.runtime_pin_origin_review_deployment_policy_registry_sha256,
            runtime_pin_origin_review_deployment_policy_succession_checkpoint=args.runtime_pin_origin_review_deployment_policy_succession_checkpoint,
            runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature=args.runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature,
            runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key=args.runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key,
            runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest=args.runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest,
            runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256=args.runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256,
            runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256=args.runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256,
            runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint=args.runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint,
            runtime_pin_origin_review_deployment_policy_succession_previous_signature=args.runtime_pin_origin_review_deployment_policy_succession_previous_signature,
            runtime_pin_origin_review_deployment_policy_succession_head_pin=args.runtime_pin_origin_review_deployment_policy_succession_head_pin,
            runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256=args.runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, ValidationError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
