#!/usr/bin/env python3
"""Preflight and publish a verified tenant-scoped signer lifecycle review bundle."""
from __future__ import annotations
import argparse
import ctypes
import errno
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES
from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile
from scripts.signer_rotation_lifecycle_artifact import MAX_SNAPSHOT_BYTES, verify_snapshot
from scripts.review_feedback_anchor_transition_chain import load_entry, review_chain
from scripts.safe_artifact import atomic_create_artifact
from services.common.private_files import hash_file_no_follow

MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_SMALL_FILE_BYTES = MAX_REGISTRY_BYTES


def _rename_directory_noreplace(source: Path, destination: Path) -> None:
    """Use Linux's atomic no-replace rename so a concurrent run cannot overwrite."""
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise OSError("atomic no-replace directory publication is unavailable")
    renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    renameat2.restype = ctypes.c_int
    result = renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)  # AT_FDCWD, RENAME_NOREPLACE
    if result != 0:
        error = ctypes.get_errno()
        if error == errno.EEXIST:
            raise FileExistsError("tenant_bundle_already_exists")
        raise OSError(error, os.strerror(error), str(destination))


def _read(path: Path, limit: int) -> bytes:
    _, _, data = hash_file_no_follow(path, max_bytes=limit, collect_bytes=True)
    if data is None:
        raise ValueError("bundle_input_read_failed")
    return data


def _tenant_digest(tenant_id: str) -> str:
    if not tenant_id or tenant_id != tenant_id.strip() or "\x00" in tenant_id:
        raise ValueError("tenant_id_must_be_exact_nonempty_identity")
    return hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()


def _file_name(prefix: str, data: bytes, suffix: str) -> str:
    return f"{prefix}/{hashlib.sha256(data).hexdigest()}.{suffix}"


def publish_bundle(tenant_id: str, snapshot_path: Path, index_path: Path,
                   acknowledgement_args: list[tuple[Path, Path, Path, Path, str, Path]],
                   output_root: Path,
                   feedback_transition_args: list[tuple[Path, Path, Path, str, Path, str, Path, str, str]] | None = None) -> dict:
    """Verify an exact staged copy of every input before atomically exposing the bundle."""
    tenant_sha = _tenant_digest(tenant_id)
    output_root = Path(output_root)
    if output_root.is_symlink():
        raise ValueError("output_root_symlink_rejected")
    output_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root_mode = stat.S_IMODE(output_root.stat().st_mode)
    if not output_root.is_dir() or root_mode & 0o077:
        raise ValueError("output_root_must_be_private_directory")
    destination = output_root / tenant_sha
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("tenant_bundle_already_exists")

    # Read bounded, no-follow input bytes before creating output. The verifier then
    # checks the staged immutable-by-convention copies that will actually publish.
    source_entries: list[tuple[str, Path, bytes]] = []
    all_refs: list[dict] = []

    def capture(category: str, path: Path, limit: int, extension: str) -> str:
        data = _read(Path(path), limit)
        if sum(len(item[2]) for item in source_entries) + len(data) > MAX_TOTAL_BYTES:
            raise ValueError("bundle_total_size_limit_exceeded")
        relative = _file_name(category, data, extension)
        if not any(item[0] == relative for item in source_entries):
            source_entries.append((relative, Path(path), data))
        return relative

    snapshot_ref = capture("snapshots", snapshot_path, MAX_SNAPSHOT_BYTES, "json")
    index_ref = capture("governance", index_path, MAX_REGISTRY_BYTES, "jsonl")
    proofs = []
    for receipt, signature, public_key, trust_manifest, trust_pin, bound_snapshot in acknowledgement_args:
        receipt_ref = capture("acknowledgements", receipt, MAX_SMALL_FILE_BYTES, "receipt.json")
        signature_ref = capture("acknowledgements", signature, MAX_SMALL_FILE_BYTES, "signature.json")
        public_ref = capture("reviewer-keys", public_key, MAX_SMALL_FILE_BYTES, "public.pem")
        trust_ref = capture("reviewer-policies", trust_manifest, MAX_SMALL_FILE_BYTES, "json")
        bound_ref = capture("snapshots", bound_snapshot, MAX_SNAPSHOT_BYTES, "json")
        pin = str(trust_pin)
        if len(pin) != 64 or any(character not in "0123456789abcdef" for character in pin):
            raise ValueError("trust_manifest_pin_must_be_lowercase_sha256")
        proofs.append((receipt_ref, signature_ref, public_ref, trust_ref, pin, bound_ref))
        all_refs.append({"receipt": receipt_ref, "signature": signature_ref,
                         "public_key": public_ref, "trust_manifest": trust_ref,
                         "trust_manifest_sha256": pin, "bound_snapshot": bound_ref})

    transition_refs = []
    for (transition, previous_anchor, previous_public, previous_pin, successor_public,
         successor_pin, reviewer_public, reviewer_pin, expected_digest) in feedback_transition_args or []:
        pins = (str(previous_pin), str(successor_pin), str(reviewer_pin), str(expected_digest))
        if any(len(pin) != 64 or any(ch not in "0123456789abcdef" for ch in pin) for pin in pins):
            raise ValueError("feedback_transition_pin_must_be_lowercase_sha256")
        transition_refs.append({
            "receipt": capture("feedback-anchor-transitions", transition, MAX_SMALL_FILE_BYTES, "receipt.json"),
            "previous_anchor": capture("feedback-anchor-history", previous_anchor, MAX_SNAPSHOT_BYTES, "anchor.json"),
            "previous_public_key": capture("feedback-anchor-keys", previous_public, MAX_SMALL_FILE_BYTES, "previous.pem"),
            "previous_public_key_sha256": str(previous_pin),
            "successor_public_key": capture("feedback-anchor-keys", successor_public, MAX_SMALL_FILE_BYTES, "successor.pem"),
            "successor_public_key_sha256": str(successor_pin),
            "reviewer_public_key": capture("feedback-anchor-keys", reviewer_public, MAX_SMALL_FILE_BYTES, "reviewer.pem"),
            "reviewer_public_key_sha256": str(reviewer_pin),
            "expected_transition_sha256": str(expected_digest),
        })

    staging = Path(tempfile.mkdtemp(prefix=f".{tenant_sha}.", dir=output_root))
    os.chmod(staging, 0o700)
    try:
        for relative, _source, data in source_entries:
            atomic_create_artifact(staging / relative, data, mode=0o600)
        staged_snapshot = staging / snapshot_ref
        staged_index = staging / index_ref
        staged_proofs = [(staging / r, staging / s, staging / p, staging / t, pin, staging / b)
                         for r, s, p, t, pin, b in proofs]
        staged_transition_entries = [load_entry([
            staging / item["receipt"], staging / item["previous_anchor"],
            staging / item["previous_public_key"], item["previous_public_key_sha256"],
            staging / item["successor_public_key"], item["successor_public_key_sha256"],
            staging / item["reviewer_public_key"], item["reviewer_public_key_sha256"],
            item["expected_transition_sha256"],
        ]) for item in transition_refs]
        feedback_transition_review = review_chain(staged_transition_entries) if staged_transition_entries else None
        snapshot = verify_snapshot(staged_snapshot)
        report = reconcile(staged_snapshot, staged_index, staged_proofs)
        if report["indexed_acknowledgement_count"] != len(staged_proofs) or report["unverified_indexed_acknowledgements"]:
            raise ValueError("every_indexed_acknowledgement_requires_verified_proof")
        view_index = {"schema": "aetherstack.signer-rotation-workbench-bundle/1",
                      "snapshot": snapshot_ref, "governance_index": index_ref,
                      "acknowledgements": all_refs,
                      **({"feedback_anchor_transitions": transition_refs} if transition_refs else {})}
        checklist = {
            "schema": "aetherstack.signer-rotation-workbench-operator-checklist/1",
            "bundle_integrity_verified": True,
            "responsible_reviews": [
                {"role": "Governance Reviewer", "identity_mapping": "aetherstack:governance:reviewer",
                 "evidence_needed": "Confirm the identity-to-role mapping and review the exact snapshot digest.",
                 "status": "operator_confirmation_required"},
                {"role": "Key Custodian", "identity_mapping": "organization-managed",
                 "evidence_needed": "Confirm key provenance, custody controls, and approved recovery recipients through the organization's independent process.",
                 "status": "operator_confirmation_required"},
                {"role": "Platform Security Owner", "identity_mapping": "organization-managed",
                 "evidence_needed": "Confirm tenant isolation, audit retention, deployment, and recovery procedures for the target environment.",
                 "status": "operator_confirmation_required"},
            ],
            "policy_activation_observed": False, "production_access_granted": False,
            "authorization_changed": False, "production_readiness": False,
            "feedback_anchor_transition_count": (feedback_transition_review or {}).get("transition_count", 0),
            "feedback_anchor_transition_review_verified": feedback_transition_review is not None,
        }
        if feedback_transition_review is not None:
            checklist["responsible_reviews"].append({
                "role": "Feedback Anchor Transition Reviewer",
                "identity_mapping": "organization-managed",
                "evidence_needed": "Independently confirm reviewer identity and independence, the prior and successor custodian identities, and the transition's approved operational effective time.",
                "status": "operator_confirmation_required",
            })
        atomic_create_artifact(staging / "view-index.json",
                               (json.dumps(view_index, sort_keys=True, separators=(",", ":")) + "\n").encode(), mode=0o600)
        atomic_create_artifact(staging / "operator-checklist.json",
                               (json.dumps(checklist, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
        # The private output root is assumed to be controlled by the operator;
        # refuse pre-existing destinations and publish only after verification.
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("tenant_bundle_already_exists")
        _rename_directory_noreplace(staging, destination)
        staging = None  # type: ignore[assignment]
        return {"published": True, "tenant_namespace": tenant_sha,
                "snapshot_sha256": snapshot["snapshot_sha256"],
                "governance_index_sha256": report["governance_index_sha256"],
                "indexed_acknowledgement_count": report["indexed_acknowledgement_count"],
                "bundle_path": str(destination), "operator_checklist": "operator-checklist.json",
                "policy_activation_observed": False, "production_access_granted": False,
                "authorization_changed": False, "production_readiness": False,
                "feedback_anchor_transition_count": (feedback_transition_review or {}).get("transition_count", 0),
                "feedback_anchor_transition_review_verified": feedback_transition_review is not None}
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant-id", required=True, help="Exact authenticated tenant ID; never a display name")
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--governance-index", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--acknowledgement", action="append", nargs=6, default=[],
                        metavar=("RECEIPT", "SIGNATURE", "PUBLIC_KEY", "TRUST_MANIFEST", "TRUST_PIN", "BOUND_SNAPSHOT"))
    parser.add_argument("--feedback-anchor-transition", action="append", nargs=9, default=[],
                        metavar=("RECEIPT", "PREVIOUS_ANCHOR", "PREVIOUS_PEM", "PREVIOUS_PEM_SHA256",
                                 "SUCCESSOR_PEM", "SUCCESSOR_PEM_SHA256", "REVIEWER_PEM",
                                 "REVIEWER_PEM_SHA256", "TRANSITION_SHA256"),
                        help="include and verify one feedback-anchor custodian transition")
    args = parser.parse_args()
    try:
        acknowledgements = [(Path(receipt), Path(signature), Path(public), Path(trust), pin, Path(snapshot))
                            for receipt, signature, public, trust, pin, snapshot in args.acknowledgement]
        feedback_transitions = [(Path(receipt), Path(anchor), Path(previous), previous_pin,
                                 Path(successor), successor_pin, Path(reviewer), reviewer_pin, digest)
                                for receipt, anchor, previous, previous_pin, successor, successor_pin,
                                reviewer, reviewer_pin, digest in args.feedback_anchor_transition]
        result = publish_bundle(args.tenant_id, args.snapshot, args.governance_index,
                                acknowledgements, args.output_root, feedback_transitions)
    except Exception as exc:
        print(json.dumps({"published": False, "error": str(exc),
                          "policy_activation_observed": False,
                          "production_access_granted": False,
                          "authorization_changed": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
