#!/usr/bin/env python3
"""Read-only review of changes between two organization trust manifests."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.publish_trial_readiness_trust_manifest import (  # noqa: E402
    MAX_INPUT_BYTES, _timestamp, validate_and_canonicalize,
)
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402


def _load(path: Path) -> tuple[dict, str]:
    _, _, raw = hash_file_no_follow(path, max_bytes=MAX_INPUT_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("manifest_read_failed")
    raw_digest = hashlib.sha256(raw).hexdigest()
    canonical = validate_and_canonicalize(raw)
    value = decode_unique_json(canonical.decode("utf-8"))
    return value, raw_digest


def review_transition(current_path: Path, proposed_path: Path) -> dict:
    current, current_digest = _load(current_path)
    proposed, proposed_digest = _load(proposed_path)
    current_keys = {item["key_id"]: item for item in current["keys"]}
    proposed_keys = {item["key_id"]: item for item in proposed["keys"]}
    added = [proposed_keys[key] for key in sorted(proposed_keys.keys() - current_keys.keys())]
    removed = [current_keys[key] for key in sorted(current_keys.keys() - proposed_keys.keys())]
    changed = []
    for key_id in sorted(current_keys.keys() & proposed_keys.keys()):
        before, after = current_keys[key_id], proposed_keys[key_id]
        changes = {
            field: {"before": before[field], "after": after[field]}
            for field in ("owner", "allowed_artifacts", "valid_from", "valid_until", "revoked")
            if before[field] != after[field]
        }
        if changes:
            changed.append({"key_id": key_id, "changes": changes})
    metadata_changes = {
        field: {"before": current[field], "after": proposed[field]}
        for field in ("manifest_id", "issued_at", "expires_at")
        if current[field] != proposed[field]
    }
    now = datetime.now(timezone.utc)
    findings = []

    def finding(code: str, detail: str, key_id: str | None = None) -> None:
        item = {"code": code, "detail": detail}
        if key_id is not None:
            item["key_id"] = key_id
        findings.append(item)

    current_issue = _timestamp(current["issued_at"], "current_issued_at")
    proposed_issue = _timestamp(proposed["issued_at"], "proposed_issued_at")
    current_expiry = _timestamp(current["expires_at"], "current_expires_at")
    proposed_expiry = _timestamp(proposed["expires_at"], "proposed_expires_at")
    if current_digest != proposed_digest and current["manifest_id"] == proposed["manifest_id"]:
        finding("manifest_id_reused", "The same manifest ID names different exact bytes.")
    if proposed_issue <= current_issue:
        finding("issue_time_not_advanced", "The proposed issue time is not later than the current manifest.")
    if proposed_issue > now:
        finding("manifest_not_yet_valid", "The proposed manifest issue time is in the future.")
    if proposed_expiry <= now:
        finding("manifest_expired", "The proposed manifest has already expired.")
    if proposed_expiry < current_expiry:
        finding("manifest_expiry_shortened", "The proposed manifest expires before the current manifest.")

    active_proposed: set[str] = set()
    for key_id, item in current_keys.items():
        active = (not item["revoked"]
                  and _timestamp(item["valid_from"], "current_key_valid_from") <= now
                  and now < _timestamp(item["valid_until"], "current_key_valid_until"))
        if active:
            replacement = proposed_keys.get(key_id)
            if replacement is None:
                finding("active_signer_removed", "A currently valid signer is absent from the proposed manifest.", key_id)
            elif replacement["revoked"]:
                finding("active_signer_revoked", "A currently valid signer is revoked by the proposed manifest.", key_id)
            elif _timestamp(replacement["valid_until"], "proposed_key_valid_until") < _timestamp(item["valid_until"], "current_key_valid_until"):
                finding("active_signer_window_shortened", "The proposed validity window ends earlier for a currently valid signer.", key_id)
        replacement = proposed_keys.get(key_id)
        if item["revoked"] and replacement is not None and not replacement["revoked"]:
            finding("revoked_signer_reactivated", "A key revoked by the current manifest is active again in the proposal.", key_id)
    for key_id, item in proposed_keys.items():
        if (not item["revoked"]
                and _timestamp(item["valid_from"], "proposed_key_valid_from") <= now
                and now < _timestamp(item["valid_until"], "proposed_key_valid_until")):
            active_proposed.add(key_id)
    if not active_proposed:
        finding("no_currently_valid_signers", "The proposed manifest has no unrevoked signer valid at review time.")
    findings.sort(key=lambda item: (item.get("key_id", ""), item["code"]))
    return {
        "schema": "aetherstack.trial-readiness-trust-transition-review/1",
        "current": {"manifest_id": current["manifest_id"], "sha256": current_digest},
        "proposed": {"manifest_id": proposed["manifest_id"], "sha256": proposed_digest},
        "metadata_changes": metadata_changes,
        "added_signers": added,
        "removed_signers": removed,
        "changed_signers": changed,
        "policy_findings": findings,
        "review_required": True,
        "proposed_manifest_approved": False,
        "proposed_manifest_active": False,
        "independent_pin_approval_required": True,
        "policy_findings_are_advisory": True,
        "authorization_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current_manifest", type=Path, help="currently approved manifest snapshot")
    parser.add_argument("proposed_manifest", type=Path, help="new candidate manifest")
    args = parser.parse_args()
    try:
        report = review_transition(args.current_manifest, args.proposed_manifest)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
