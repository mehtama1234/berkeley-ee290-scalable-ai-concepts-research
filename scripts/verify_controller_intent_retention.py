#!/usr/bin/env python3
"""Verify that a retained external checkpoint covers the current controller intent ledger."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.external_audit_retention import verify_retention_attestation
from scripts.signer_rotation_controller import verify_intent_ledger, verify_ledger_checkpoint


def verify_controller_intent_retention(*, ledger_path: Path, checkpoint_path: Path,
        retrieved_checkpoint_path: Path, checkpoint_public_key_path: Path,
        checkpoint_public_key_sha256: str, attestation_path: Path,
        provider_receipt_evidence_path: Path, provider_observation_path: Path,
        provider_public_key_path: Path, provider_public_key_sha256: str,
        attestor_public_key_path: Path, attestor_public_key_sha256: str,
        custody_receipt_path: Path | None = None, custody_signature_path: Path | None = None,
        custody_signer_public_key_path: Path | None = None,
        custody_trust_manifest_path: Path | None = None,
        custody_trust_manifest_sha256: str | None = None, now=None) -> dict:
    """Compose local ledger/checkpoint verification with provider retention verification."""
    ledger = verify_intent_ledger(ledger_path)
    checkpoint = verify_ledger_checkpoint(checkpoint_path, ledger_path,
        checkpoint_public_key_path, checkpoint_public_key_sha256)
    if (checkpoint["entry_count"] != ledger["entry_count"]
            or checkpoint["current_ledger_entry_count"] != ledger["entry_count"]
            or checkpoint["ledger_has_appends"]):
        raise ValueError("checkpoint_does_not_cover_current_controller_ledger")
    retention = verify_retention_attestation(attestation_path, checkpoint_path,
        retrieved_checkpoint_path, provider_receipt_evidence_path, provider_observation_path,
        checkpoint_public_key_path, checkpoint_public_key_sha256,
        provider_public_key_path, provider_public_key_sha256,
        attestor_public_key_path, attestor_public_key_sha256,
        custody_receipt_path=custody_receipt_path,
        custody_signature_path=custody_signature_path,
        custody_signer_public_key_path=custody_signer_public_key_path,
        custody_trust_manifest_path=custody_trust_manifest_path,
        custody_trust_manifest_sha256=custody_trust_manifest_sha256,
        now=now)
    if retention["retention_window_current"] is not True:
        raise ValueError("external_audit_retention_window_expired")
    return {
        "schema": "aetherstack.controller-intent-retention-verification/1",
        "controller_ledger_integrity_verified": ledger["valid_ledger"],
        "checkpoint_signature_verified": checkpoint["valid_checkpoint"],
        "checkpoint_matches_current_ledger": True,
        "ledger_entry_count": ledger["entry_count"],
        "ledger_tail_sha256": ledger["last_entry_sha256"],
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "provider_id_claim": retention["provider_id_claim"],
        "external_receipt_id": retention["external_receipt_id"],
        "retention_until": retention["retention_until"],
        "object_identity": retention["object_identity"],
        "retention_attestation_verified": retention["valid_retention_attestation"],
        "retention_window_current": retention["retention_window_current"],
        "provider_receipt_signature_verified": retention["provider_receipt_signature_verified"],
        "provider_retention_independently_verified": retention["provider_retention_independently_verified"],
        "external_anchor_independently_observed": False,
        "custodian_key_owner_independently_pinned": retention["custodian_key_owner_independently_pinned"],
        "production_access_granted": False,
        "external_release_authorized": False,
        "deployment_triggered": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ledger", "checkpoint", "retrieved-checkpoint", "checkpoint-public-key",
                 "attestation", "provider-receipt-evidence", "provider-observation",
                 "provider-public-key", "attestor-public-key"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("checkpoint-public-key-sha256", "provider-public-key-sha256", "attestor-public-key-sha256"):
        parser.add_argument("--" + name, required=True)
    for name in ("custody-receipt", "custody-signature", "custody-signer-public-key", "custody-trust-manifest"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--custody-trust-manifest-sha256")
    args = parser.parse_args()
    try:
        report = verify_controller_intent_retention(
            ledger_path=args.ledger, checkpoint_path=args.checkpoint,
            retrieved_checkpoint_path=args.retrieved_checkpoint,
            checkpoint_public_key_path=args.checkpoint_public_key,
            checkpoint_public_key_sha256=args.checkpoint_public_key_sha256,
            attestation_path=args.attestation,
            provider_receipt_evidence_path=args.provider_receipt_evidence,
            provider_observation_path=args.provider_observation,
            provider_public_key_path=args.provider_public_key,
            provider_public_key_sha256=args.provider_public_key_sha256,
            attestor_public_key_path=args.attestor_public_key,
            attestor_public_key_sha256=args.attestor_public_key_sha256,
            custody_receipt_path=args.custody_receipt,
            custody_signature_path=args.custody_signature,
            custody_signer_public_key_path=args.custody_signer_public_key,
            custody_trust_manifest_path=args.custody_trust_manifest,
            custody_trust_manifest_sha256=args.custody_trust_manifest_sha256)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc),
            "production_access_granted": False, "external_release_authorized": False,
            "deployment_triggered": False}, sort_keys=True))
        return 2
    print(json.dumps({"ok": True, **report}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
