#!/usr/bin/env python3
"""Recompute a Lab 09 estimate from its source-pinned input bundle."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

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
    parser.add_argument("--runtime-pin-origin-review", type=Path, help="independent signed source review (required for input v7)")
    parser.add_argument("--runtime-pin-origin-review-signature", type=Path, help="review signature envelope (required for input v7)")
    parser.add_argument("--runtime-pin-origin-review-public-key", type=Path, help="reviewer verification key (required for input v7)")
    parser.add_argument("--runtime-pin-origin-review-trust-manifest", type=Path, help="reviewer trust manifest (required for input v7)")
    parser.add_argument("--runtime-pin-origin-review-trust-manifest-sha256", help="external reviewer trust digest (required for input v7)")
    parser.add_argument("--runtime-pin-origin-review-sha256", help="externally configured review receipt digest (required for input v7)")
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
            runtime_pin_origin_review_sha256=args.runtime_pin_origin_review_sha256)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
