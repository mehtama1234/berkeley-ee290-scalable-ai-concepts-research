#!/usr/bin/env python3
"""Hash operator-supplied evidence references without granting acceptance."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/platform-owner-evidence-packet-v1.schema.json"
LIFECYCLE_RECONCILIATION_SCHEMA = ROOT / "vision/schemas/signer-rotation-acknowledgement-reconciliation-v1.schema.json"
MAX_EVIDENCE_BYTES = 32 * 1024 * 1024
CATEGORIES = (
    "issuer_jwks_control", "runtime_policy_claim_issuance", "checkpoint_key_custody",
    "provenance_registry_custody", "deployment_mount_observation",
    "recovery_procedure_and_drill", "signer_lifecycle_review",
)
PRODUCTION_GATES = {"production_identity": False, "authorization": False, "data_rights": False,
                    "private_workload_evidence": False, "deployment": False, "recovery": False}


def _verify_lifecycle_review(source: Path, inputs: dict | None) -> dict:
    try:
        if not isinstance(inputs, dict):
            raise ValueError("lifecycle_reconciliation_inputs_missing")
        raw = read_file(source, MAX_EVIDENCE_BYTES)
        report = decode_unique_json(raw.decode("utf-8"))
        Draft202012Validator(decode_unique_json(LIFECYCLE_RECONCILIATION_SCHEMA.read_text(encoding="utf-8")),
                             format_checker=FormatChecker()).validate(report)
        from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile
        proof_args = []
        for proof in inputs["acknowledgement_proofs"]:
            if isinstance(proof, dict):
                proof_args.append((Path(proof["receipt_path"]), Path(proof["signature_path"]),
                                   Path(proof["public_key_path"]), Path(proof["trust_manifest_path"]),
                                   proof["trust_manifest_sha256"], Path(proof["bound_snapshot_path"])))
            else:
                proof_args.append((Path(proof[0]), Path(proof[1]), Path(proof[2]),
                                   Path(proof[3]), proof[4], Path(proof[5])))
        verified = reconcile(Path(inputs["latest_snapshot_path"]),
                             Path(inputs["governance_index_path"]), proof_args)
        if verified != report:
            raise ValueError("lifecycle_reconciliation_report_does_not_match_source_proofs")
    except Exception as exc:
        raise ValueError("platform_owner_evidence_lifecycle_review_report_invalid") from exc
    current = report.get("current_acknowledgement")
    complete = (
        report.get("current_acknowledgement_status") == "accepted_current"
        and report.get("current_snapshot_acknowledged") is True
        and report.get("all_indexed_acknowledgements_verified") is True
        and report.get("indexed_acknowledgement_count", 0) >= 1
        and report.get("unverified_indexed_acknowledgements") == []
        and isinstance(current, dict)
        and current.get("snapshot_sha256") == report.get("latest_snapshot_sha256")
        and current.get("decision") == "accept"
        and current.get("acknowledgement_current") is True
        and current.get("expires_at") is not None
        and report.get("policy_activation_observed") is False
        and report.get("production_access_granted") is False
        and report.get("authorization_changed") is False
    )
    if not complete:
        raise ValueError("platform_owner_evidence_lifecycle_review_not_current_and_fully_verified")
    return report


def _serialize_lifecycle_inputs(inputs: dict) -> dict:
    return {
        "latest_snapshot_path": str(Path(inputs["latest_snapshot_path"]).absolute()),
        "governance_index_path": str(Path(inputs["governance_index_path"]).absolute()),
        "acknowledgement_proofs": [{
            "receipt_path": str(Path(proof[0]).absolute()),
            "signature_path": str(Path(proof[1]).absolute()),
            "public_key_path": str(Path(proof[2]).absolute()),
            "trust_manifest_path": str(Path(proof[3]).absolute()),
            "trust_manifest_sha256": proof[4],
            "bound_snapshot_path": str(Path(proof[5]).absolute()),
        } for proof in inputs["acknowledgement_proofs"]],
    }


def _lifecycle_inputs_from_cli(args) -> dict | None:
    provided = (args.signer_lifecycle_snapshot is not None,
                args.signer_lifecycle_governance_index is not None,
                bool(args.signer_lifecycle_acknowledgement))
    if not any(provided):
        return None
    if not all(provided):
        raise ValueError("signer_lifecycle_snapshot_index_and_acknowledgements_must_be_supplied_together")
    proofs = [(Path(receipt), Path(signature), Path(public), Path(trust), pin, Path(snapshot))
              for receipt, signature, public, trust, pin, snapshot in args.signer_lifecycle_acknowledgement]
    return {"latest_snapshot_path": args.signer_lifecycle_snapshot,
            "governance_index_path": args.signer_lifecycle_governance_index,
            "acknowledgement_proofs": proofs}


def build_packet(*, packet_id: str, environment_id: str, prepared_by: str,
                 evidence: list[tuple[str, Path]],
                 lifecycle_reconciliation_inputs: dict | None = None) -> dict:
    records = []
    seen = set()
    for category, source in evidence:
        if category not in CATEGORIES:
            raise ValueError("platform_owner_evidence_category_invalid")
        if category in seen:
            raise ValueError("platform_owner_evidence_category_duplicate")
        source = Path(source).absolute()
        raw = read_file(source, MAX_EVIDENCE_BYTES)
        if category == "signer_lifecycle_review":
            _verify_lifecycle_review(source, lifecycle_reconciliation_inputs)
        record = {"category": category, "source_path": str(source),
                        "artifact_name": source.name, "artifact_sha256": hashlib.sha256(raw).hexdigest(),
                        "size_bytes": len(raw), "content_review_status": "bytes_hashed_content_not_reviewed"}
        if category == "signer_lifecycle_review":
            record["lifecycle_reconciliation_inputs"] = _serialize_lifecycle_inputs(lifecycle_reconciliation_inputs)
        records.append(record)
        seen.add(category)
    missing = [category for category in CATEGORIES if category not in seen]
    value = {
        "schema": "aetherstack.platform-owner-evidence-packet/1",
        "packet_id": packet_id.strip(), "environment_id": environment_id.strip(),
        "prepared_by": prepared_by.strip(),
        "prepared_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "required_categories": list(CATEGORIES), "evidence": records,
        "missing_categories": missing,
        "status": "awaiting_evidence" if missing else "awaiting_operator_review",
        "operator_acceptance": "pending", "production_gates": PRODUCTION_GATES,
    }
    value["packet_sha256"] = canonical_digest(value)
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")),
                         format_checker=FormatChecker()).validate(value)
    return value


def verify_packet(path: Path) -> dict:
    raw = read_file(path, MAX_EVIDENCE_BYTES)
    packet = decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")),
                         format_checker=FormatChecker()).validate(packet)
    if canonical_digest({key: value for key, value in packet.items() if key != "packet_sha256"}) != packet["packet_sha256"]:
        raise ValueError("platform_owner_evidence_packet_digest_mismatch")
    seen = set()
    for item in packet["evidence"]:
        source = Path(item["source_path"])
        artifact = read_file(source, MAX_EVIDENCE_BYTES)
        if (source.name != item["artifact_name"] or len(artifact) != item["size_bytes"]
                or hashlib.sha256(artifact).hexdigest() != item["artifact_sha256"]):
            raise ValueError("platform_owner_evidence_source_changed")
        if item["category"] == "signer_lifecycle_review":
            _verify_lifecycle_review(source, item.get("lifecycle_reconciliation_inputs"))
        if item["category"] in seen:
            raise ValueError("platform_owner_evidence_category_duplicate")
        seen.add(item["category"])
    missing = [category for category in CATEGORIES if category not in seen]
    if packet["missing_categories"] != missing or packet["status"] != ("awaiting_evidence" if missing else "awaiting_operator_review"):
        raise ValueError("platform_owner_evidence_packet_completeness_mismatch")
    return {"status": "verified_packet", "packet_sha256": packet["packet_sha256"],
            "evidence_count": len(seen), "missing_categories": missing,
            "operator_acceptance": "pending", "production_gates": PRODUCTION_GATES,
            "source_origin_independently_authenticated": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("build")
    create.add_argument("--packet-id", required=True)
    create.add_argument("--environment-id", required=True)
    create.add_argument("--prepared-by", required=True)
    create.add_argument("--evidence", action="append", default=[], metavar="CATEGORY=PATH")
    create.add_argument("--signer-lifecycle-snapshot", type=Path)
    create.add_argument("--signer-lifecycle-governance-index", type=Path)
    create.add_argument("--signer-lifecycle-acknowledgement", action="append", nargs=6, default=[],
                        metavar=("RECEIPT", "SIGNATURE", "PUBLIC_KEY", "TRUST_MANIFEST", "TRUST_PIN", "BOUND_SNAPSHOT"))
    create.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("packet", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build":
            pairs = []
            for entry in args.evidence:
                if "=" not in entry:
                    raise ValueError("platform_owner_evidence_must_be_CATEGORY_equals_PATH")
                category, path = entry.split("=", 1)
                pairs.append((category, Path(path)))
            lifecycle_inputs = _lifecycle_inputs_from_cli(args)
            packet = build_packet(packet_id=args.packet_id, environment_id=args.environment_id,
                                  prepared_by=args.prepared_by, evidence=pairs,
                                  lifecycle_reconciliation_inputs=lifecycle_inputs)
            atomic_create_artifact(args.output, (json.dumps(packet, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            print(json.dumps({"created": True, "status": packet["status"],
                              "missing_categories": packet["missing_categories"],
                              "packet_sha256": packet["packet_sha256"]}, sort_keys=True))
        else:
            print(json.dumps(verify_packet(args.packet), sort_keys=True))
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc).replace(" ", "_")}, sort_keys=True), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
