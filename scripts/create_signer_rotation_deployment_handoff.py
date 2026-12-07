#!/usr/bin/env python3
"""Assemble immutable image, read-only mount, and runtime-verifier evidence for human review."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_approval_registry import canonical_digest
from scripts.safe_artifact import atomic_create_artifact
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

MAX_INPUT_BYTES = 4 * 1024 * 1024
IMAGE_DIGEST = re.compile(r"^.+@sha256:[0-9a-f]{64}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DEPLOYMENT_ROLE = "aetherstack:gate:deployment"


def _read_json(path: Path) -> tuple[bytes, object]:
    _, _, raw = hash_file_no_follow(Path(path), max_bytes=MAX_INPUT_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("deployment_handoff_input_read_failed")
    return raw, decode_unique_json(raw.decode("utf-8"))


def create_handoff(compose_config_path: Path, verification_report_path: Path, tenant_id: str,
                   environment_scope: str) -> dict:
    """Validate source artifacts and produce a release-blocked human review packet."""
    if not tenant_id or tenant_id != tenant_id.strip() or "\x00" in tenant_id:
        raise ValueError("tenant_id_must_be_exact_nonempty_identity")
    if not environment_scope or environment_scope != environment_scope.strip() or len(environment_scope) > 500:
        raise ValueError("environment_scope_must_be_exact_nonempty_text")
    expected_tenant = hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
    compose_raw, compose = _read_json(compose_config_path)
    verification_raw, verification = _read_json(verification_report_path)
    if not isinstance(compose, dict) or not isinstance(compose.get("services"), dict):
        raise ValueError("compose_config_must_be_resolved_services_json")
    service = compose["services"].get("workbench-api")
    if not isinstance(service, dict):
        raise ValueError("workbench_api_service_missing")
    image = service.get("image")
    if not isinstance(image, str) or not IMAGE_DIGEST.fullmatch(image):
        raise ValueError("deployment_image_must_be_immutable_sha256_reference")
    if not isinstance(verification, dict) or verification.get("verified") is not True:
        raise ValueError("runtime_mount_verification_not_successful")
    if verification.get("tenant_namespace") != expected_tenant:
        raise ValueError("runtime_verification_tenant_mismatch")
    if verification.get("policy_activation_observed") is not False or verification.get("production_access_granted") is not False or verification.get("authorization_changed") is not False or verification.get("production_readiness") is not False:
        raise ValueError("runtime_verification_gate_values_invalid")
    snapshot_sha256 = verification.get("snapshot_sha256")
    index_sha256 = verification.get("governance_index_sha256")
    if not isinstance(snapshot_sha256, str) or not SHA256.fullmatch(snapshot_sha256) or not isinstance(index_sha256, str) or not SHA256.fullmatch(index_sha256):
        raise ValueError("runtime_verification_artifact_digests_invalid")
    mount = verification.get("mount")
    if (not isinstance(mount, dict) or mount.get("runtime_read_only") is not True
            or not isinstance(mount.get("mount_options"), list)
            or "ro" not in mount["mount_options"]):
        raise ValueError("runtime_mount_not_read_only")
    target = mount.get("mountpoint")
    if not isinstance(target, str) or not target.startswith("/"):
        raise ValueError("runtime_mountpoint_invalid")
    volumes = service.get("volumes")
    if not isinstance(volumes, list):
        raise ValueError("workbench_api_volume_declarations_missing")
    matches = [volume for volume in volumes if isinstance(volume, dict) and volume.get("target") == target]
    if len(matches) != 1:
        raise ValueError("compose_must_declare_exactly_one_matching_governance_mount")
    volume = matches[0]
    if volume.get("type") != "bind" or volume.get("read_only") is not True:
        raise ValueError("compose_governance_mount_must_be_read_only_bind")
    source = volume.get("source")
    if not isinstance(source, str) or not source.startswith("/"):
        raise ValueError("compose_governance_mount_source_must_be_absolute")
    files = verification.get("files")
    if not isinstance(files, list) or not files or any(not isinstance(item, dict) or not isinstance(item.get("path"), str) or not isinstance(item.get("sha256"), str) or not SHA256.fullmatch(item["sha256"]) or not isinstance(item.get("bytes"), int) or item["bytes"] < 0 for item in files):
        raise ValueError("runtime_verification_file_manifest_invalid")
    matching_index = [item for item in files if item["sha256"] == index_sha256 and item["path"].endswith(".jsonl")]
    if len(matching_index) != 1:
        raise ValueError("runtime_report_governance_index_digest_not_bound_to_file_manifest")

    packet = {
        "schema": "aetherstack.signer-rotation-deployment-handoff/1",
        "evidence": {
            "container_image": image,
            "resolved_compose_config_sha256": hashlib.sha256(compose_raw).hexdigest(),
            "runtime_verification_report_sha256": hashlib.sha256(verification_raw).hexdigest(),
            "runtime_verification_report": verification,
            "tenant_namespace": expected_tenant,
            "environment_scope": environment_scope,
            "snapshot_sha256": snapshot_sha256,
            "governance_index_sha256": index_sha256,
            "mount": {"source": source, "target": target, "type": "bind", "read_only": True},
            "verified_files": sorted(files, key=lambda item: item["path"]),
        },
        "human_acceptance": {
            "gate_id": "deployment",
            "required_role": DEPLOYMENT_ROLE,
            "responsible_role": "Platform Security Owner",
            "status": "pending",
            "evidence_needed": "Review this packet, the exact deployment environment, monitoring, rollback, and the retained read-only mount report; record the decision in the tenant Workbench deployment gate.",
            "workbench_gate_record_required": True,
        },
        "release_blockers": ["platform_security_owner_deployment_acceptance_pending"],
        "release_eligible": False,
        "policy_activation_observed": False,
        "production_access_granted": False,
        "authorization_changed": False,
        "production_readiness": False,
    }
    packet["handoff_sha256"] = canonical_digest(packet)
    return packet


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-config-json", required=True, type=Path,
                        help="Resolved `docker compose config --format json` output")
    parser.add_argument("--runtime-verification", required=True, type=Path,
                        help="Output of verify_signer_rotation_workbench_mount.py")
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--environment-scope", required=True,
                        help="Exact deployment environment/configuration scope reviewed later by the deployment gate")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        packet = create_handoff(args.compose_config_json, args.runtime_verification,
                                args.tenant_id, args.environment_scope)
        atomic_create_artifact(args.output, (json.dumps(packet, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except Exception as exc:
        print(json.dumps({"created": False, "error": str(exc), "release_eligible": False,
                          "production_access_granted": False, "production_readiness": False}, sort_keys=True))
        return 2
    print(json.dumps({"created": True, "handoff_sha256": packet["handoff_sha256"],
                      "release_eligible": packet["release_eligible"],
                      "acceptance_status": packet["human_acceptance"]["status"],
                      "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
