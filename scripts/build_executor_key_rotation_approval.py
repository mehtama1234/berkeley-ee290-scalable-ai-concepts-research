#!/usr/bin/env python3
"""Prepare and assemble an executor-key rotation proof without private keys."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from scripts.preflight_trial_inputs import MAX_MANIFEST_BYTES
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_executor_key_rotation_approval import (
    DOMAIN, canonical_digest, trial_binding_digest, verify_rotation_approval,
)
from services.common.strict_json import decode_unique_json

PREPARED_SCHEMA = "aetherstack.executor-key-rotation-preparation/1"


def _json(path: Path, limit: int = MAX_BYTES) -> dict:
    value = decode_unique_json(read_file(path, limit).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("input_must_be_object")
    return value


def prepare_rotation(*, draft_path: Path, trial_manifest_path: Path) -> dict:
    draft = _json(draft_path)
    manifest = _json(trial_manifest_path, MAX_MANIFEST_BYTES)
    required = {"schema", "rotation_id", "trust_manifest_sha256", "trust_manifest_reference",
                "previous_key", "successor_key", "effective_at", "old_key_disposition", "approvers"}
    if set(draft) != required or draft.get("schema") != "aetherstack.executor-key-rotation-draft/1":
        raise ValueError("rotation_draft_fields_or_schema_invalid")
    if not isinstance(draft["approvers"], list) or len(draft["approvers"]) != 2:
        raise ValueError("rotation_draft_requires_two_approvers")
    approvals = []
    for item in draft["approvers"]:
        if not isinstance(item, dict) or set(item) != {
            "approver_id", "role", "signer_public_key_reference", "signer_public_key_sha256",
        }:
            raise ValueError("rotation_draft_approver_invalid")
        approvals.append(dict(item))
    base = {
        "schema": "aetherstack.executor-key-rotation-approval/1",
        "rotation_id": draft["rotation_id"],
        "trial_binding_sha256": trial_binding_digest(manifest),
        "trust_manifest_sha256": draft["trust_manifest_sha256"],
        "trust_manifest_reference": draft["trust_manifest_reference"],
        "previous_key": draft["previous_key"],
        "successor_key": draft["successor_key"],
        "effective_at": draft["effective_at"],
        "old_key_disposition": draft["old_key_disposition"],
        "approvals": approvals,
        "production_access_granted": False,
        "authorization_changed": False,
    }
    payload = {key: value for key, value in base.items() if key not in {
        "approvals", "production_access_granted", "authorization_changed",
    }}
    payload_sha256 = canonical_digest(payload)
    signing_message = DOMAIN + payload_sha256.encode("ascii")
    return {
        "schema": PREPARED_SCHEMA,
        "approval_template": base,
        "rotation_payload_sha256": payload_sha256,
        "signing_message_base64": base64.b64encode(signing_message).decode("ascii"),
        "private_keys_requested_or_loaded": False,
    }


def assemble_rotation(*, prepared_path: Path, signatures_path: Path, trial_manifest_path: Path,
                      source_root: Path, approval_output: Path, manifest_output: Path) -> tuple[bytes, bytes]:
    prepared = _json(prepared_path)
    signatures = _json(signatures_path)
    manifest = _json(trial_manifest_path, MAX_MANIFEST_BYTES)
    if prepared.get("schema") != PREPARED_SCHEMA or set(prepared) != {
        "schema", "approval_template", "rotation_payload_sha256", "signing_message_base64",
        "private_keys_requested_or_loaded",
    } or prepared.get("private_keys_requested_or_loaded") is not False:
        raise ValueError("prepared_rotation_document_invalid")
    if not isinstance(signatures, dict) or set(signatures) != {"signatures"} or not isinstance(signatures["signatures"], list):
        raise ValueError("detached_signatures_document_invalid")
    approval = dict(prepared["approval_template"])
    if prepared["rotation_payload_sha256"] != canonical_digest({
        key: value for key, value in approval.items() if key not in {
            "approvals", "production_access_granted", "authorization_changed",
        }
    }):
        raise ValueError("prepared_rotation_payload_digest_mismatch")
    signatures_by_owner = {}
    for item in signatures["signatures"]:
        if not isinstance(item, dict) or set(item) != {"approver_id", "signature_base64"}:
            raise ValueError("detached_signature_fields_invalid")
        if item["approver_id"] in signatures_by_owner:
            raise ValueError("duplicate_detached_approver")
        signatures_by_owner[item["approver_id"]] = item["signature_base64"]
    for approver in approval["approvals"]:
        signature = signatures_by_owner.get(approver["approver_id"])
        if not isinstance(signature, str):
            raise ValueError("detached_signature_missing_for_approver")
        approver["signature_base64"] = signature
    if set(signatures_by_owner) != {item["approver_id"] for item in approval["approvals"]}:
        raise ValueError("unexpected_detached_approver_signature")
    approval["rotation_payload_sha256"] = prepared["rotation_payload_sha256"]
    proof_role = next((item for item in manifest["artifacts"]
                       if isinstance(item, dict) and item.get("role") == "executor_key_rotation_approval"), None)
    root = source_root.resolve(strict=True)
    approval_target = approval_output.resolve(strict=False)
    try:
        approval_ref = approval_target.relative_to(root).as_posix()
    except ValueError:
        raise ValueError("approval_output_must_be_inside_source_root") from None
    if proof_role is not None and proof_role["reference"] != approval_ref:
        raise ValueError("approval_output_does_not_match_trial_manifest_reference")
    approval_bytes = (json.dumps(approval, sort_keys=True, indent=2) + "\n").encode("utf-8")
    approval_digest = hashlib.sha256(approval_bytes).hexdigest()
    if proof_role is None:
        proof_role = {"role": "executor_key_rotation_approval", "reference": approval_ref,
                      "sha256": approval_digest}
        manifest["artifacts"].append(proof_role)
    else:
        proof_role["sha256"] = approval_digest

    # Resolve preregistered executor and trust pins from the model/toolchain role.
    toolchain_role = next(item for item in manifest["artifacts"] if item.get("role") == "model_toolchain_manifest")
    toolchain_path = root.joinpath(*PurePosixPath(toolchain_role["reference"]).parts)
    toolchain_raw = read_file(toolchain_path, MAX_BYTES)
    if hashlib.sha256(toolchain_raw).hexdigest() != toolchain_role["sha256"]:
        raise ValueError("model_toolchain_source_pin_mismatch")
    toolchain = decode_unique_json(toolchain_raw.decode("utf-8"))
    components = {item["role"]: item["artifact_sha256"] for item in toolchain["components"]}
    if components.get("executor_previous_signing_key") is None:
        raise ValueError("previous_executor_key_not_preregistered")
    if components.get("executor_signing_key") is None or components.get("executor_custody_trust_manifest") is None:
        raise ValueError("successor_executor_key_or_trust_policy_not_preregistered")
    fd, temporary_name = tempfile.mkstemp(prefix=".rotation-proof-check-", dir=root)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(approval_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        staged_manifest = json.loads(json.dumps(manifest))
        staged_role = next((item for item in staged_manifest["artifacts"]
                            if item.get("role") == "executor_key_rotation_approval"), None)
        if staged_role is None:
            staged_role = {"role": "executor_key_rotation_approval"}
            staged_manifest["artifacts"].append(staged_role)
        staged_role["reference"] = temporary_path.relative_to(root).as_posix()
        staged_role["sha256"] = hashlib.sha256(approval_bytes).hexdigest()
        verify_rotation_approval(
            temporary_path, root, staged_manifest,
            expected_previous_key_sha256=components["executor_previous_signing_key"],
            expected_successor_key_sha256=components["executor_signing_key"],
            expected_trust_manifest_sha256=components["executor_custody_trust_manifest"],
            expected_approval_sha256=hashlib.sha256(approval_bytes).hexdigest(),
        )
    finally:
        temporary_path.unlink(missing_ok=True)
    manifest_bytes = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
    return approval_bytes, manifest_bytes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("draft", type=Path)
    prep.add_argument("trial_input_manifest", type=Path)
    prep.add_argument("--output", type=Path, required=True)
    assemble = sub.add_parser("assemble")
    assemble.add_argument("prepared", type=Path)
    assemble.add_argument("signatures", type=Path)
    assemble.add_argument("trial_input_manifest", type=Path)
    assemble.add_argument("--source-root", type=Path, required=True)
    assemble.add_argument("--approval-output", type=Path, required=True)
    assemble.add_argument("--manifest-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare_rotation(draft_path=args.draft, trial_manifest_path=args.trial_input_manifest)
            atomic_create_artifact(args.output, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode(), mode=0o600)
        else:
            if args.approval_output.exists() or args.manifest_output.exists():
                raise ValueError("assembly_outputs_must_be_new_files")
            proof, manifest = assemble_rotation(
                prepared_path=args.prepared, signatures_path=args.signatures,
                trial_manifest_path=args.trial_input_manifest, source_root=args.source_root,
                approval_output=args.approval_output, manifest_output=args.manifest_output,
            )
            atomic_create_artifact(args.approval_output, proof, mode=0o600)
            atomic_create_artifact(args.manifest_output, manifest, mode=0o600)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}), file=sys.stderr)
        return 2
    print(json.dumps({"status": "prepared" if args.command == "prepare" else "assembled",
                      "private_keys_loaded": False, "production_access_granted": False,
                      "authorization_changed": False, "data_rights_verified": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
