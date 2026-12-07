#!/usr/bin/env python3
"""Estimate Lab 09 calibration parameters from source-pinned matched tasks.

The output is an analysis draft. It never promotes scenario values or grants trial,
rights, held-out, or production authorization.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator, ValidationError
from app.backend.decision_records import extract_json_pointer_value
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json
from scripts.source_evidence_contract import verify_receipt
from scripts.lab09_split_custody import verify_attestation as verify_split_custody_attestation
from scripts.verify_external_governance_receipt import verify_receipt as verify_external_governance_receipt
from scripts.lab09_runtime_trust_pin import (verify_runtime_pin as verify_lab09_runtime_trust_pin,
    verify_custody_approval as verify_lab09_runtime_pin_custody_approval,
    verify_read_only_runtime_pin as verify_lab09_read_only_runtime_pin)
from scripts.lab09_runtime_pin_origin_review import verify_review as verify_lab09_runtime_pin_origin_review
from scripts.lab09_runtime_pin_origin_review_registry import (verify_checkpoint as verify_lab09_runtime_review_checkpoint,
    verify_read_only_current_head as verify_lab09_runtime_review_head_mount)
from scripts.lab09_runtime_pin_review_deployment_policy import verify_policy as verify_lab09_runtime_deployment_policy

MAX_SOURCE_BYTES = 32 * 1024 * 1024
BOOTSTRAP_RESAMPLES = 10_000
SUPPORTED_BUNDLE_SCHEMAS = frozenset(
    f"aetherstack.lab09-calibration-input/{version}" for version in range(1, 13))


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _read_pinned(root: Path, reference: str, expected_sha256: str) -> bytes:
    relative = Path(reference)
    if relative.is_absolute() or ".." in relative.parts or not reference:
        raise ValueError("calibration source reference is unsafe")
    candidate = root / relative
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("calibration source reference cannot contain symlinks")
    observed, _, raw = hash_file_no_follow(candidate, max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
    if raw is None or observed != expected_sha256:
        raise ValueError("calibration source bytes are unavailable or do not match the pinned digest")
    return raw


def _percentile(values: list[float], probability: float) -> float:
    if not values:
        raise ValueError("bootstrap interval has no valid resamples")
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def calibrate(bundle: object, source_root: Path, *, approval_trust_runtime_pin: Path | None = None,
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
    bundle_schema = bundle.get("schema") if isinstance(bundle, dict) else None
    if bundle_schema not in SUPPORTED_BUNDLE_SCHEMAS:
        raise ValueError("unsupported Lab 09 calibration input schema")
    schema_version = f"v{bundle_schema.rsplit('/', 1)[1]}"
    schema = decode_unique_json((ROOT / f"vision/schemas/lab09-calibration-input-{schema_version}.schema.json").read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(bundle), key=lambda error: tuple(str(x) for x in error.absolute_path))
    if errors:
        error = errors[0]
        raise ValueError(f"calibration input schema violation at {list(error.absolute_path)}: {error.message}")
    source_root = source_root.resolve()
    source_pins = set()
    for key in ("preregistration", "acceptance_rubric", "cost_rate_card",
                "large_model_configuration", "compact_model_configuration"):
        pin = bundle[key]
        raw = _read_pinned(source_root, pin["source_reference"], pin["source_sha256"])
        source_pins.add((pin["source_reference"], pin["source_sha256"]))
        if key == "preregistration":
            preregistration = decode_unique_json(raw.decode("utf-8"))
            if not isinstance(preregistration, dict) or preregistration.get("schema_version") != 6 or not isinstance(
                preregistration.get("lab09_scenario_configuration"), dict
            ):
                raise ValueError("calibration must be tied to a schema-v6 preregistration with explicit Lab 09 values")
            prereg_schema = decode_unique_json((ROOT / "vision/schemas/decision-preregistration-v6.schema.json").read_text(encoding="utf-8"))
            prereg_errors = list(Draft202012Validator(prereg_schema).iter_errors(preregistration))
            if prereg_errors:
                raise ValueError("pinned Lab 09 preregistration does not satisfy the v6 schema")
            if pin["source_sha256"] != bundle["preregistration_sha256"]:
                raise ValueError("preregistration source digest does not match the declared preregistration pin")
            policy_configs = preregistration.get("policy_configurations")
            for role in ("large_model", "compact_model"):
                arm = bundle[f"{role}_arm"]
                expected = policy_configs.get(arm) if isinstance(policy_configs, dict) else None
                if (arm == bundle["compact_model_arm" if role == "large_model" else "large_model_arm"]
                        or not isinstance(expected, dict)
                        or expected.get("source_reference") != bundle[f"{role}_configuration"]["source_reference"]
                        or expected.get("source_sha256") != bundle[f"{role}_configuration"]["source_sha256"]):
                    raise ValueError("model role configuration must match distinct arms in the v6 preregistration")
    manifest_raw = _read_pinned(source_root, bundle["cohort_manifest"]["source_reference"], bundle["cohort_manifest"]["source_sha256"])
    source_pins.add((bundle["cohort_manifest"]["source_reference"], bundle["cohort_manifest"]["source_sha256"]))
    manifest = decode_unique_json(manifest_raw.decode("utf-8"))
    rights_evidence = {"cohort_manifest_rights_decision_verified": False,
        "internal_evaluation_use_permitted": False, "rights_decision_sha256": None,
        "rights_decision_owner": None, "production_data_rights_gate": False}
    if schema_version in {"v2", "v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        receipt_raw = _read_pinned(source_root, bundle["cohort_manifest_receipt"]["source_reference"], bundle["cohort_manifest_receipt"]["source_sha256"])
        receipt = decode_unique_json(receipt_raw.decode("utf-8"))
        rights_pins = {}
        for key in ("rights_decision", "rights_decision_signature", "rights_decision_public_key", "rights_decision_trust_manifest"):
            pin = bundle[key]
            _read_pinned(source_root, pin["source_reference"], pin["source_sha256"])
            rights_pins[key] = source_root / pin["source_reference"]
            source_pins.add((pin["source_reference"], pin["source_sha256"]))
        verified = verify_receipt(receipt=receipt, content=manifest_raw, required_use="internal_evaluation",
            rights_decision_path=rights_pins["rights_decision"],
            rights_decision_signature_path=rights_pins["rights_decision_signature"],
            rights_decision_public_key_path=rights_pins["rights_decision_public_key"],
            rights_decision_trust_manifest_path=rights_pins["rights_decision_trust_manifest"],
            rights_decision_trust_manifest_sha256=bundle["rights_decision_trust_manifest_sha256"])
        source_pins.add((bundle["cohort_manifest_receipt"]["source_reference"], bundle["cohort_manifest_receipt"]["source_sha256"]))
        if not verified["rights_decision_signature_verified"] or not verified["use_permitted_by_verified_decision"]:
            raise ValueError("cohort manifest lacks a current signed internal-evaluation rights decision")
        rights_evidence = {"cohort_manifest_rights_decision_verified": True,
            "internal_evaluation_use_permitted": True, "rights_decision_sha256": verified["rights_decision_sha256"],
            "rights_decision_owner": verified["rights_decision_owner"], "production_data_rights_gate": False}
    if schema_version in {"v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        custody_paths = {}
        for key in ("split_custody_attestation", "split_custody_signature", "split_custody_public_key", "split_custody_trust_manifest"):
            pin = bundle[key]
            _read_pinned(source_root, pin["source_reference"], pin["source_sha256"])
            custody_paths[key] = source_root / pin["source_reference"]
            source_pins.add((pin["source_reference"], pin["source_sha256"]))
        custody = verify_split_custody_attestation(
            custody_paths["split_custody_attestation"], custody_paths["split_custody_signature"],
            custody_paths["split_custody_public_key"], custody_paths["split_custody_trust_manifest"],
            bundle["split_custody_trust_manifest_sha256"],
            source_root / bundle["cohort_manifest"]["source_reference"])
        split_custody_evidence = {"attestation_signature_verified": True,
            "commitments_match_manifest": True, "custodian_id": custody["custodian_id"],
            "split_custody_verified": False, "held_out_execution_authorized": False}
    trust_pin_provenance = {"source_rights_manifest_approval_verified": False,
        "split_custody_manifest_approval_verified": False,
        "approval_signer_trust_manifest_origin_independently_verified": False,
        "runtime_pin_origin_independently_authenticated": False,
        "runtime_pin_custody_trust_manifest_origin_independently_verified": False,
        "runtime_pin_origin_review_receipt_verified": False,
        "runtime_pin_origin_review_trust_manifest_origin_independently_verified": False,
        "runtime_pin_origin_review_trust_manifest_sha256": None,
        "runtime_pin_origin_review_reviewer_id": None,
        "runtime_pin_origin_review_reviewer_key_id": None,
        "runtime_pin_origin_review_registry_current_head_matched": False,
        "runtime_pin_origin_review_registry_sha256": None,
        "runtime_pin_origin_review_registry_entry_count": None,
        "runtime_pin_origin_review_registry_head_sequence": None,
        "runtime_pin_origin_review_registry_checkpoint_sha256": None,
        "runtime_pin_origin_review_registry_checkpoint_owner_id": None,
        "runtime_pin_origin_review_registry_checkpoint_matched": False,
        "runtime_pin_origin_review_registry_read_only_mount_verified": False,
        "runtime_pin_origin_review_registry_checkpoint_read_only_mount_verified": False,
        "runtime_pin_origin_review_registry_checkpoint_origin_independently_authenticated": False,
        "runtime_pin_origin_review_rollback_protection_independently_verified": False,
        "runtime_pin_origin_review_deployment_policy_verified": False,
        "runtime_pin_origin_review_deployment_policy_sha256": None,
        "runtime_pin_origin_review_deployment_owner_id": None,
        "runtime_pin_origin_review_deployment_checkpoint_binding_matched": False,
        "runtime_pin_origin_review_deployment_trust_manifest_origin_independently_verified": False,
        "runtime_pin_origin_review_deployment_rollback_protection_independently_verified": False,
        "runtime_pin_origin_review_deployment_policy_sequence": None,
        "runtime_pin_origin_review_deployment_policy_previous_sha256": None,
        "runtime_pin_origin_review_deployment_policy_succession_pin_matched": False,
        "runtime_pin_origin_review_deployment_policy_sequence_pin_origin_independently_verified": False,
        "runtime_pin_origin_review_deployment_policy_registry_sha256": None,
        "runtime_pin_origin_review_deployment_policy_registry_entry_count": None,
        "runtime_pin_origin_review_deployment_policy_registry_head_entry_sha256": None,
        "runtime_pin_origin_review_deployment_policy_registry_current_head_matched": False,
        "runtime_pin_origin_review_deployment_policy_registry_origin_independently_authenticated": False,
        "runtime_pin_origin_review_deployment_policy_registry_rollback_protection_independently_verified": False}
    if schema_version in {"v4", "v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        approval_pin = bundle["trust_pin_approval_trust_manifest"]
        approval_raw = _read_pinned(source_root, approval_pin["source_reference"], approval_pin["source_sha256"])
        approval_sha = hashlib.sha256(approval_raw).hexdigest()
        if approval_sha != approval_pin["source_sha256"] or approval_sha != bundle["trust_pin_approval_trust_manifest_sha256"]:
            raise ValueError("trust-pin approval trust manifest digest mismatch")
        pin_inputs = {"trust_manifest_path": source_root / approval_pin["source_reference"],
            "trust_manifest_sha256": bundle["trust_pin_approval_trust_manifest_sha256"]}
        public_pin = bundle["trust_pin_approval_public_key"]
        _read_pinned(source_root, public_pin["source_reference"], public_pin["source_sha256"])
        pin_inputs["public_key_path"] = source_root / public_pin["source_reference"]
        for label, manifest_pin_key in (("source_rights", "rights_decision_trust_manifest"),
                                        ("split_custody", "split_custody_trust_manifest")):
            artifact_keys = (f"{label}_pin_approval", f"{label}_pin_approval_signature", f"{label}_pin_rollover_packet")
            resolved = {}
            for key in artifact_keys:
                pin = bundle[key]
                _read_pinned(source_root, pin["source_reference"], pin["source_sha256"])
                source_pins.add((pin["source_reference"], pin["source_sha256"]))
                resolved[key] = source_root / pin["source_reference"]
            candidate = bundle[manifest_pin_key]
            result = verify_external_governance_receipt(resolved[artifact_keys[0]], resolved[artifact_keys[1]],
                pin_inputs["public_key_path"], pin_inputs["trust_manifest_path"], pin_inputs["trust_manifest_sha256"],
                manifest_path=source_root / candidate["source_reference"],
                rollover_packet_path=resolved[artifact_keys[2]])
            if result.get("pin_approval_authenticated") is not True or result.get("manifest_sha256") != candidate["source_sha256"]:
                raise ValueError(f"{label} trust manifest lacks an authenticated exact-digest approval")
            trust_pin_provenance[f"{label}_manifest_approval_verified"] = True
        for key, pin in (("trust_pin_approval_trust_manifest", approval_pin), ("trust_pin_approval_public_key", public_pin)):
            source_pins.add((pin["source_reference"], pin["source_sha256"]))
        trust_pin_provenance["approval_signer_trust_manifest_origin_independently_verified"] = False
    if schema_version in {"v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        if approval_trust_runtime_pin is None or approval_trust_runtime_pin_sha256 is None:
            raise ValueError("v5-v12 calibration requires an externally supplied approval trust runtime pin and its exact file digest")
        if Path(approval_trust_runtime_pin).resolve().is_relative_to(source_root):
            raise ValueError("approval trust runtime pin must be outside the source bundle")
        runtime_pin_report = verify_lab09_runtime_trust_pin(approval_trust_runtime_pin,
            approval_trust_runtime_pin_sha256, bundle["trust_pin_approval_trust_manifest_sha256"])
        source_pins.add(("runtime://lab09/approval-trust-policy", runtime_pin_report["runtime_pin_file_sha256"]))
        trust_pin_provenance["approval_signer_trust_manifest_runtime_pin_matched"] = True
        trust_pin_provenance["approval_trust_runtime_pin_read_only_mount_verified"] = False
    if schema_version in {"v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        custody_args = (runtime_pin_custody_approval, runtime_pin_custody_signature,
            runtime_pin_custody_public_key, runtime_pin_custody_trust_manifest,
            runtime_pin_custody_trust_manifest_sha256, runtime_pin_custody_approval_sha256)
        if any(value is None for value in custody_args):
            raise ValueError("v6-v9 calibration requires an externally supplied runtime pin custody approval, signature, key, trust manifest, and exact digests")
        external_paths = (runtime_pin_custody_approval, runtime_pin_custody_signature,
            runtime_pin_custody_public_key, runtime_pin_custody_trust_manifest)
        if any(Path(path).resolve().is_relative_to(source_root) for path in external_paths):
            raise ValueError("runtime pin custody approval materials must be outside the source bundle")
        custody_report = verify_lab09_runtime_pin_custody_approval(approval_trust_runtime_pin,
            receipt_path=runtime_pin_custody_approval, signature_path=runtime_pin_custody_signature,
            public_key_path=runtime_pin_custody_public_key,
            trust_manifest_path=runtime_pin_custody_trust_manifest,
            trust_manifest_sha256=runtime_pin_custody_trust_manifest_sha256,
            expected_receipt_sha256=runtime_pin_custody_approval_sha256,
            expected_pin_sha256=approval_trust_runtime_pin_sha256,
            expected_policy_sha256=bundle["trust_pin_approval_trust_manifest_sha256"])
        mount_args = {} if runtime_pin_statvfs_fn is None else {"statvfs_fn": runtime_pin_statvfs_fn}
        mount_report = verify_lab09_read_only_runtime_pin(approval_trust_runtime_pin,
            mountinfo_path=runtime_pin_mountinfo_path, **mount_args)
        trust_pin_provenance["runtime_pin_custodian_approval_verified"] = custody_report["signature_verified"]
        trust_pin_provenance["approval_trust_runtime_pin_read_only_mount_verified"] = mount_report["read_only_runtime_mount_verified"]
        for label, path in (("runtime-pin-custody-approval", runtime_pin_custody_approval),
                ("runtime-pin-custody-signature", runtime_pin_custody_signature),
                ("runtime-pin-custody-public-key", runtime_pin_custody_public_key),
                ("runtime-pin-custody-trust-manifest", runtime_pin_custody_trust_manifest)):
            digest, _, raw = hash_file_no_follow(path, max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
            if raw is None:
                raise ValueError("runtime pin custody evidence could not be read")
            source_pins.add((f"runtime://lab09/{label}", digest))
    review_report = None
    if schema_version in {"v7", "v8", "v9", "v10", "v11", "v12"}:
        review_args = (runtime_pin_origin_review, runtime_pin_origin_review_signature,
            runtime_pin_origin_review_public_key, runtime_pin_origin_review_trust_manifest,
            runtime_pin_origin_review_trust_manifest_sha256, runtime_pin_origin_review_sha256)
        if any(value is None for value in review_args):
            raise ValueError("v7-v9 calibration requires an external independent runtime-pin review, signature, reviewer key, trust manifest, and exact digests")
        review_paths = (runtime_pin_origin_review, runtime_pin_origin_review_signature,
            runtime_pin_origin_review_public_key, runtime_pin_origin_review_trust_manifest)
        if any(Path(path).resolve().is_relative_to(source_root) for path in review_paths):
            raise ValueError("runtime pin origin review materials must be outside the source bundle")
        public_key_sha, _, public_key_raw = hash_file_no_follow(runtime_pin_custody_public_key,
            max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
        if public_key_raw is None:
            raise ValueError("runtime pin custodian public key could not be read")
        expected_review_pins = {"approval_policy_manifest": bundle["trust_pin_approval_trust_manifest_sha256"],
            "runtime_pin_file": approval_trust_runtime_pin_sha256,
            "custody_approval_receipt": runtime_pin_custody_approval_sha256,
            "custody_trust_manifest": runtime_pin_custody_trust_manifest_sha256,
            "custodian_public_key": public_key_sha}
        review_report = verify_lab09_runtime_pin_origin_review(review_path=runtime_pin_origin_review,
            signature_path=runtime_pin_origin_review_signature,
            public_key_path=runtime_pin_origin_review_public_key,
            trust_manifest_path=runtime_pin_origin_review_trust_manifest,
            trust_manifest_sha256=runtime_pin_origin_review_trust_manifest_sha256,
            expected_calibration_input_sha256=_digest(bundle), expected_pins=expected_review_pins)
        if review_report["review_sha256"] != runtime_pin_origin_review_sha256:
            raise ValueError("lab09_runtime_pin_origin_review_external_digest_mismatch")
        trust_pin_provenance["runtime_pin_origin_review_receipt_verified"] = review_report["reviewer_receipt_verified"]
        trust_pin_provenance["runtime_pin_origin_review_trust_manifest_sha256"] = runtime_pin_origin_review_trust_manifest_sha256
        trust_pin_provenance["runtime_pin_origin_review_reviewer_id"] = review_report["reviewer_id"]
        trust_pin_provenance["runtime_pin_origin_review_reviewer_key_id"] = review_report["reviewer_key_id"]
        for label, digest in review_report["evidence_file_sha256"].items():
            source_pins.add((f"runtime://lab09/runtime-pin-origin-review-{label}", digest))
    if schema_version in {"v8", "v9", "v10", "v11", "v12"}:
        checkpoint_args = (runtime_pin_origin_review_registry, runtime_pin_origin_review_checkpoint,
            runtime_pin_origin_review_checkpoint_signature, runtime_pin_origin_review_checkpoint_public_key,
            runtime_pin_origin_review_checkpoint_trust_manifest,
            runtime_pin_origin_review_checkpoint_trust_manifest_sha256,
            runtime_pin_origin_review_checkpoint_sha256)
        if any(value is None for value in checkpoint_args):
            raise ValueError("v8-v9 calibration requires an externally checkpointed runtime-pin review registry and exact checkpoint digest")
        checkpoint_paths = (runtime_pin_origin_review_registry, runtime_pin_origin_review_checkpoint,
            runtime_pin_origin_review_checkpoint_signature, runtime_pin_origin_review_checkpoint_public_key,
            runtime_pin_origin_review_checkpoint_trust_manifest)
        if any(Path(path).resolve().is_relative_to(source_root) for path in checkpoint_paths):
            raise ValueError("runtime pin review registry and checkpoint materials must be outside the source bundle")
        checkpoint_report = verify_lab09_runtime_review_checkpoint(
            checkpoint_path=runtime_pin_origin_review_checkpoint,
            signature_path=runtime_pin_origin_review_checkpoint_signature,
            public_key_path=runtime_pin_origin_review_checkpoint_public_key,
            trust_manifest_path=runtime_pin_origin_review_checkpoint_trust_manifest,
            trust_manifest_sha256=runtime_pin_origin_review_checkpoint_trust_manifest_sha256,
            registry_path=runtime_pin_origin_review_registry,
            calibration_input_sha256=_digest(bundle),
            expected_checkpoint_sha256=runtime_pin_origin_review_checkpoint_sha256,
            expected_review_sha256=review_report["review_sha256"])
        mount_args = {} if runtime_pin_statvfs_fn is None else {"statvfs_fn": runtime_pin_statvfs_fn}
        mount_report = verify_lab09_runtime_review_head_mount(
            registry_path=runtime_pin_origin_review_registry,
            checkpoint_path=runtime_pin_origin_review_checkpoint,
            mountinfo_path=runtime_pin_mountinfo_path, **mount_args)
        for label, path in (("registry", runtime_pin_origin_review_registry),
                ("checkpoint", runtime_pin_origin_review_checkpoint)):
            mounted_digest, _, mounted_raw = hash_file_no_follow(path,
                max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
            if (mounted_raw is None or mounted_digest != checkpoint_report["evidence_file_sha256"][label]):
                raise ValueError("lab09_runtime_pin_origin_checkpoint_evidence_changed_during_verification")
        trust_pin_provenance.update({
            "runtime_pin_origin_review_registry_current_head_matched": checkpoint_report["current_head_matched"],
            "runtime_pin_origin_review_registry_sha256": checkpoint_report["registry_sha256"],
            "runtime_pin_origin_review_registry_entry_count": checkpoint_report["entry_count"],
            "runtime_pin_origin_review_registry_head_sequence": checkpoint_report["entry_count"],
            "runtime_pin_origin_review_registry_checkpoint_sha256": checkpoint_report["checkpoint_sha256"],
            "runtime_pin_origin_review_registry_checkpoint_owner_id": checkpoint_report["checkpoint_owner_id"],
            "runtime_pin_origin_review_registry_checkpoint_matched": True,
            "runtime_pin_origin_review_registry_read_only_mount_verified": mount_report["registry_read_only_mount_verified"],
            "runtime_pin_origin_review_registry_checkpoint_read_only_mount_verified": mount_report["checkpoint_read_only_mount_verified"],
            "runtime_pin_origin_review_registry_checkpoint_origin_independently_authenticated": False,
            "runtime_pin_origin_review_rollback_protection_independently_verified": False})
        for label, digest in checkpoint_report["evidence_file_sha256"].items():
            source_pins.add((f"runtime://lab09/runtime-pin-origin-review-registry-{label}", digest))
    if schema_version in {"v9", "v10", "v11", "v12"}:
        policy_args = (runtime_pin_origin_review_deployment_policy,
            runtime_pin_origin_review_deployment_policy_signature,
            runtime_pin_origin_review_deployment_policy_public_key,
            runtime_pin_origin_review_deployment_policy_trust_manifest,
            runtime_pin_origin_review_deployment_policy_trust_manifest_sha256,
            runtime_pin_origin_review_deployment_policy_sha256)
        if any(value is None for value in policy_args):
            raise ValueError("v9-v12 calibration requires a separately pinned and signed deployment policy for the current checkpoint")
        policy_paths = (runtime_pin_origin_review_deployment_policy,
            runtime_pin_origin_review_deployment_policy_signature,
            runtime_pin_origin_review_deployment_policy_public_key,
            runtime_pin_origin_review_deployment_policy_trust_manifest)
        if any(Path(path).resolve().is_relative_to(source_root) for path in policy_paths):
            raise ValueError("runtime pin deployment policy materials must be outside the source bundle")
        deployment_report = verify_lab09_runtime_deployment_policy(
            policy_path=runtime_pin_origin_review_deployment_policy,
            signature_path=runtime_pin_origin_review_deployment_policy_signature,
            public_key_path=runtime_pin_origin_review_deployment_policy_public_key,
            trust_manifest_path=runtime_pin_origin_review_deployment_policy_trust_manifest,
            trust_manifest_sha256=runtime_pin_origin_review_deployment_policy_trust_manifest_sha256,
            expected_policy_sha256=runtime_pin_origin_review_deployment_policy_sha256,
            expected_calibration_input_sha256=_digest(bundle), checkpoint=checkpoint_report,
            expected_sequence=runtime_pin_origin_review_deployment_policy_sequence,
            expected_previous_policy_sha256=runtime_pin_origin_review_deployment_policy_previous_sha256)
        trust_pin_provenance.update({
            "runtime_pin_origin_review_deployment_policy_verified": deployment_report["deployment_policy_signature_verified"],
            "runtime_pin_origin_review_deployment_policy_sha256": deployment_report["policy_sha256"],
            "runtime_pin_origin_review_deployment_owner_id": deployment_report["deployment_owner_id"],
            "runtime_pin_origin_review_deployment_checkpoint_binding_matched": deployment_report["checkpoint_binding_matched"],
            "runtime_pin_origin_review_deployment_trust_manifest_origin_independently_verified": False,
            "runtime_pin_origin_review_deployment_rollback_protection_independently_verified": False,
            "runtime_pin_origin_review_deployment_policy_sequence": deployment_report["policy_sequence"],
            "runtime_pin_origin_review_deployment_policy_previous_sha256": deployment_report["previous_policy_sha256"],
            "runtime_pin_origin_review_deployment_policy_succession_pin_matched": deployment_report["succession_pin_matched"],
            "runtime_pin_origin_review_deployment_policy_sequence_pin_origin_independently_verified": False})
        for label, digest in deployment_report["evidence_file_sha256"].items():
            source_pins.add((f"runtime://lab09/runtime-pin-review-deployment-policy-{label}", digest))
        if schema_version in {"v11", "v12"}:
            if (runtime_pin_origin_review_deployment_policy_registry is None
                    or runtime_pin_origin_review_deployment_policy_registry_sha256 is None):
                raise ValueError("v11-v12 calibration requires an externally pinned deployment-policy succession registry")
            if Path(runtime_pin_origin_review_deployment_policy_registry).resolve().is_relative_to(source_root):
                raise ValueError("deployment-policy succession registry must be external to the source root")
            from scripts.lab09_runtime_pin_review_deployment_policy_registry import verify_current_head
            registry_report = verify_current_head(
                runtime_pin_origin_review_deployment_policy_registry,
                expected_registry_sha256=runtime_pin_origin_review_deployment_policy_registry_sha256,
                expected_policy_sha256=deployment_report["policy_sha256"],
                expected_policy_sequence=deployment_report["policy_sequence"],
                expected_previous_policy_sha256=deployment_report["previous_policy_sha256"])
            trust_pin_provenance.update({
                "runtime_pin_origin_review_deployment_policy_registry_sha256": registry_report["registry_sha256"],
                "runtime_pin_origin_review_deployment_policy_registry_entry_count": registry_report["registry_entry_count"],
                "runtime_pin_origin_review_deployment_policy_registry_head_entry_sha256": registry_report["registry_head_entry_sha256"],
                "runtime_pin_origin_review_deployment_policy_registry_current_head_matched": True,
                "runtime_pin_origin_review_deployment_policy_registry_origin_independently_authenticated": False,
                "runtime_pin_origin_review_deployment_policy_registry_rollback_protection_independently_verified": False})
        if schema_version == "v12":
            anchor_args = (
                runtime_pin_origin_review_deployment_policy_succession_checkpoint,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256,
                runtime_pin_origin_review_deployment_policy_succession_head_pin,
                runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256)
            if any(value is None for value in anchor_args):
                raise ValueError("v12 calibration requires a signed succession checkpoint and exact current-head pin")
            anchor_paths = list(anchor_args[:4]) + [anchor_args[6]]
            if runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint is not None:
                anchor_paths.append(runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint)
            if runtime_pin_origin_review_deployment_policy_succession_previous_signature is not None:
                anchor_paths.append(runtime_pin_origin_review_deployment_policy_succession_previous_signature)
            if any(Path(path).resolve().is_relative_to(source_root) for path in anchor_paths):
                raise ValueError("deployment-policy succession witness materials must be outside the source root")
            from scripts.lab09_runtime_pin_review_deployment_policy_succession_anchor import (
                verify_checkpoint as verify_succession_checkpoint,
                verify_head_pin as verify_succession_head_pin)
            succession_checkpoint_report = verify_succession_checkpoint(
                runtime_pin_origin_review_deployment_policy_succession_checkpoint,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_public_key,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest,
                runtime_pin_origin_review_deployment_policy_succession_checkpoint_trust_manifest_sha256,
                runtime_pin_origin_review_deployment_policy_registry,
                expected_checkpoint_sha256=runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256,
                previous_checkpoint_path=runtime_pin_origin_review_deployment_policy_succession_previous_checkpoint,
                previous_signature_path=runtime_pin_origin_review_deployment_policy_succession_previous_signature)
            if (succession_checkpoint_report["registry_sha256"] != registry_report["registry_sha256"]
                    or succession_checkpoint_report["head_policy_sha256"] != deployment_report["policy_sha256"]
                    or succession_checkpoint_report["head_policy_sequence"] != deployment_report["policy_sequence"]):
                raise ValueError("deployment-policy succession checkpoint does not match the calibrated registry head")
            succession_head_pin_report = verify_succession_head_pin(
                runtime_pin_origin_review_deployment_policy_succession_head_pin,
                succession_checkpoint_report,
                expected_pin_sha256=runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256,
                mountinfo_path=runtime_pin_mountinfo_path,
                statvfs_fn=runtime_pin_statvfs_fn or os.statvfs)
            trust_pin_provenance.update({
                "runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256": succession_checkpoint_report["checkpoint_sha256"],
                "runtime_pin_origin_review_deployment_policy_succession_checkpoint_sequence": succession_checkpoint_report["checkpoint_sequence"],
                "runtime_pin_origin_review_deployment_policy_succession_checkpoint_owner_id": succession_checkpoint_report["checkpoint_owner_id"],
                "runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature_verified": True,
                "runtime_pin_origin_review_deployment_policy_succession_checkpoint_current_head_matched": True,
                "runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256": succession_head_pin_report["head_pin_sha256"],
                "runtime_pin_origin_review_deployment_policy_succession_head_pin_read_only_mount_verified": succession_head_pin_report["head_pin_read_only_mount_verified"],
                "runtime_pin_origin_review_deployment_policy_succession_checkpoint_origin_independently_authenticated": False,
                "runtime_pin_origin_review_deployment_policy_succession_head_pin_origin_independently_authenticated": False,
                "runtime_pin_origin_review_deployment_policy_succession_rollback_protection_independently_verified": False})
    if not isinstance(manifest, dict):
        raise ValueError("cohort manifest must be a JSON object")
    if (manifest.get("schema") != "aetherstack.lab09-calibration-cohort/1"
            or bundle["calibration_cohort_id"] == bundle["confirmatory_cohort_id"]
            or manifest.get("calibration_cohort_id") != bundle["calibration_cohort_id"]
            or manifest.get("confirmatory_cohort_id") != bundle["confirmatory_cohort_id"]
            or manifest.get("preregistration_sha256") != bundle["preregistration_sha256"]):
        raise ValueError("cohort manifest identity does not match the calibration bundle")
    calibration_ids = manifest.get("calibration_task_ids")
    confirmatory_ids = manifest.get("confirmatory_task_ids")
    block_ids = manifest.get("calibration_block_ids")
    if (not isinstance(calibration_ids, list) or not all(isinstance(item, str) and item for item in calibration_ids)
            or not isinstance(confirmatory_ids, list) or not all(isinstance(item, str) and item for item in confirmatory_ids)
            or not isinstance(block_ids, list) or not all(isinstance(item, str) and item for item in block_ids)
            or len(calibration_ids) != len(set(calibration_ids))
            or len(confirmatory_ids) != len(set(confirmatory_ids)) or len(block_ids) != len(set(block_ids))
            or set(calibration_ids) & set(confirmatory_ids)
            or set(calibration_ids) != {task["task_id"] for task in bundle["tasks"]}
            or set(block_ids) != {task["block_id"] for task in bundle["tasks"]}):
        raise ValueError("calibration and confirmatory task manifests must be disjoint and match the selected tasks")
    if len(block_ids) < 2:
        raise ValueError("Lab 09 calibration requires at least two independent matched blocks")

    materialized = []
    cost_evidence_classes: set[str] = set()
    for task in bundle["tasks"]:
        task_raw = _read_pinned(source_root, task["task_source_reference"], task["task_source_sha256"])
        task_value = decode_unique_json(task_raw.decode("utf-8"))
        if not isinstance(task_value, dict) or task_value.get("task_id") != task["task_id"]:
            raise ValueError("task source does not match its registered task ID")
        outcome_raw = _read_pinned(source_root, task["outcome_source_reference"], task["outcome_source_sha256"])
        outcome = extract_json_pointer_value(outcome_raw, task["outcome_json_pointer"])
        cost_raw = _read_pinned(source_root, task["cost_source_reference"], task["cost_source_sha256"])
        cost = extract_json_pointer_value(cost_raw, task["cost_json_pointer"])
        if (not isinstance(outcome, dict) or outcome.get("task_id") != task["task_id"]
                or outcome.get("reviewer_blinded_to_policy") is not True
                or outcome.get("rubric_sha256") != bundle["acceptance_rubric"]["source_sha256"]
                or not isinstance(cost, dict) or cost.get("task_id") != task["task_id"]
                or cost.get("rate_card_sha256") != bundle["cost_rate_card"]["source_sha256"]
                or cost.get("cost_attribution_complete") is not True
                or cost.get("cost_basis") not in {"metered", "registered_allocation"}):
            raise ValueError("task labels or costs do not match the pinned blinded rubric and rate card")
        cost_evidence_classes.add(cost["cost_basis"])
        large_success = outcome.get("large_model_first_sample_acceptable")
        compact_success = outcome.get("compact_model_first_sample_acceptable")
        large_cost = cost.get("large_model_first_attempt_cost_usd")
        compact_cost = cost.get("compact_model_first_attempt_cost_usd")
        if (not isinstance(large_success, bool) or not isinstance(compact_success, bool)
                or isinstance(large_cost, bool) or not isinstance(large_cost, (int, float)) or large_cost <= 0
                or isinstance(compact_cost, bool) or not isinstance(compact_cost, (int, float)) or compact_cost < 0):
            raise ValueError("task outcome or attributable attempt costs are invalid")
        for reference_key, digest_key in (
            ("task_source_reference", "task_source_sha256"),
            ("outcome_source_reference", "outcome_source_sha256"),
            ("cost_source_reference", "cost_source_sha256"),
        ):
            source_pins.add((task[reference_key], task[digest_key]))
        materialized.append({
            "task_id": task["task_id"], "block_id": task["block_id"],
            "large_success": large_success, "compact_success": compact_success,
            "large_cost": float(large_cost), "compact_cost": float(compact_cost),
        })
    if len({task["task_id"] for task in materialized}) != len(materialized):
        raise ValueError("calibration task IDs must be unique")
    by_block = {block_id: [task for task in materialized if task["block_id"] == block_id] for block_id in block_ids}
    if any(not rows for rows in by_block.values()):
        raise ValueError("every declared calibration block must contain at least one task")

    rng = random.Random(bundle["bootstrap_seed"])
    large_rates, compact_rates, cost_ratios = [], [], []
    for _ in range(BOOTSTRAP_RESAMPLES):
        sampled_blocks = [rng.choice(block_ids) for _ in block_ids]
        sampled = [task for block_id in sampled_blocks for task in by_block[block_id]]
        large_rates.append(100 * sum(task["large_success"] for task in sampled) / len(sampled))
        compact_rates.append(100 * sum(task["compact_success"] for task in sampled) / len(sampled))
        large_cost = sum(task["large_cost"] for task in sampled)
        if large_cost > 0:
            cost_ratios.append(sum(task["compact_cost"] for task in sampled) / large_cost)
    if len(cost_ratios) < int(0.95 * BOOTSTRAP_RESAMPLES):
        raise ValueError("fewer than 95% of paired block bootstrap cost-ratio resamples are defined")
    values = {
        "large_model_single_sample_success_pct": 100 * sum(task["large_success"] for task in materialized) / len(materialized),
        "compact_model_single_sample_success_pct": 100 * sum(task["compact_success"] for task in materialized) / len(materialized),
        "compact_attempt_cost_ratio": sum(task["compact_cost"] for task in materialized) / sum(task["large_cost"] for task in materialized),
    }
    estimates = {
        "large_model_single_sample_success_pct": {"estimate": values["large_model_single_sample_success_pct"], "unit": "percent", "block_bootstrap_95": [_percentile(large_rates, .025), _percentile(large_rates, .975)]},
        "compact_model_single_sample_success_pct": {"estimate": values["compact_model_single_sample_success_pct"], "unit": "percent", "block_bootstrap_95": [_percentile(compact_rates, .025), _percentile(compact_rates, .975)]},
        "compact_attempt_cost_ratio": {"estimate": values["compact_attempt_cost_ratio"], "unit": "compact_total_usd / large_total_usd", "block_bootstrap_95": [_percentile(cost_ratios, .025), _percentile(cost_ratios, .975)]},
    }
    artifact = {
        "schema_version": 1, "artifact_type": "aetherstack.lab09_calibration_estimate",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "calibration_cohort_id": bundle["calibration_cohort_id"],
        "confirmatory_cohort_id": bundle["confirmatory_cohort_id"],
        "preregistration_sha256": bundle["preregistration_sha256"],
        "calibration_input_sha256": _digest(bundle),
        "policy_arm_bindings": {
            "large_model_arm": bundle["large_model_arm"],
            "compact_model_arm": bundle["compact_model_arm"],
            "large_model_configuration_sha256": bundle["large_model_configuration"]["source_sha256"],
            "compact_model_configuration_sha256": bundle["compact_model_configuration"]["source_sha256"],
        },
        "bootstrap_seed": bundle["bootstrap_seed"], "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "independent_block_count": len(block_ids), "task_count": len(materialized),
        "cost_evidence_classes": sorted(cost_evidence_classes),
        "source_rights_evidence": rights_evidence,
        "estimates": estimates,
        "source_pins": [{"source_reference": ref, "source_sha256": sha} for ref, sha in sorted(source_pins)],
        "limitations": {
            "sources_rehashed": True, "source_rights_verified": False,
            "operator_identity_verified": False, "held_out_execution_authorized": False,
            "split_custody_verified": False,
            "confirmatory_outcomes_observed": False, "production_authorization": False,
            "promotion_eligible": False,
        },
        "promotion_status": "blocked_pending_responsible_operator_review",
        "artifact_sha256": "",
    }
    if schema_version in {"v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        artifact["split_custody_evidence"] = split_custody_evidence
    if schema_version in {"v4", "v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        artifact["trust_pin_provenance_evidence"] = trust_pin_provenance
    artifact["artifact_sha256"] = _digest({key: value for key, value in artifact.items() if key != "artifact_sha256"})
    output_schema = decode_unique_json((ROOT / "vision/schemas/lab09-calibration-estimate-v1.schema.json").read_text(encoding="utf-8"))
    output_errors = sorted(Draft202012Validator(output_schema).iter_errors(artifact), key=lambda error: tuple(str(x) for x in error.absolute_path))
    if output_errors:
        raise ValueError(f"calibration estimate schema violation: {output_errors[0].message}")
    return artifact


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="source-pinned Lab 09 calibration bundle JSON")
    parser.add_argument("--source-root", type=Path, required=True, help="root for pinned cohort evidence files")
    parser.add_argument("--approval-trust-runtime-pin", type=Path, help="operator-managed runtime pin file outside the source bundle (required for input v5/v6)")
    parser.add_argument("--approval-trust-runtime-pin-sha256", help="externally configured SHA-256 pin for the exact runtime pin file (required for input v5/v6)")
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
    parser.add_argument("--runtime-pin-origin-review-registry", type=Path, help="external hash-linked review registry (required for input v8/v9)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint", type=Path, help="signed registry current-head checkpoint (required for input v8/v9)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-signature", type=Path, help="checkpoint signature (required for input v8/v9)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-public-key", type=Path, help="checkpoint signer public key (required for input v8/v9)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-trust-manifest", type=Path, help="checkpoint signer trust policy (required for input v8/v9)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-trust-manifest-sha256", help="externally pinned checkpoint trust policy digest (required for input v8/v9)")
    parser.add_argument("--runtime-pin-origin-review-checkpoint-sha256", help="externally pinned current checkpoint digest (required for input v8/v9)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy", type=Path, help="signed deployment policy bound to the current checkpoint (required for input v9-v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-signature", type=Path, help="deployment policy signature (required for input v9-v12)")
    parser.add_argument("--runtime-pin-origin-review-deployment-policy-public-key", type=Path, help="deployment policy signer public key (required for input v9-v12)")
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
        input_digest, _, raw = hash_file_no_follow(args.input, max_bytes=MAX_SOURCE_BYTES, collect_bytes=True)
        if raw is None:
            raise ValueError("calibration input could not be read")
        bundle = decode_unique_json(raw.decode("utf-8"))
        artifact = calibrate(bundle, args.source_root,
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
        print(json.dumps({"valid": False, "input_sha256": locals().get("input_digest"), "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(artifact, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
