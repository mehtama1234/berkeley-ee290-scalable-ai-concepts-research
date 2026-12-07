#!/usr/bin/env python3
"""Review a sequence of signed feedback-anchor custodian transitions.

This report checks continuity and supplied signature pins. It does not
authenticate reviewer identities, activate keys, or authorize production.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from scripts.feedback_anchor_key_transition import verify_transition
from services.common.strict_json import decode_unique_json

SCHEMA = ROOT / "vision/schemas/feedback-anchor-transition-chain-review-v1.schema.json"


def _object(path: Path) -> dict:
    value = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("feedback_transition_chain_artifact_must_be_object")
    return value


def review_chain(entries: list[dict], *, now: datetime | None = None) -> dict:
    if not entries:
        raise ValueError("feedback_transition_chain_requires_entry")
    reviewed = []
    transition_ids: set[str] = set()
    transition_digests: set[str] = set()
    now = now or datetime.now(timezone.utc)
    for index, item in enumerate(entries):
        transition = item["transition"]
        anchor = item["previous_anchor"]
        if transition["transition_id"] in transition_ids or transition["transition_sha256"] in transition_digests:
            raise ValueError("feedback_transition_chain_duplicate_entry")
        transition_ids.add(transition["transition_id"])
        transition_digests.add(transition["transition_sha256"])
        if index:
            prior = reviewed[-1]
            if (anchor["sequence"] != prior["sequence"]
                    or anchor["custodian_id"] != prior["successor_custodian_id"]
                    or anchor["signature"]["key_id"] != prior["successor_key_id"]):
                raise ValueError("feedback_transition_chain_successor_anchor_mismatch")
        result = verify_transition(
            transition, anchor,
            previous_public_key_path=item["previous_public_key_path"],
            previous_public_key_sha256=item["previous_public_key_sha256"],
            successor_public_key_path=item["successor_public_key_path"],
            successor_public_key_sha256=item["successor_public_key_sha256"],
            reviewer_public_key_path=item["reviewer_public_key_path"],
            reviewer_public_key_sha256=item["reviewer_public_key_sha256"],
            expected_transition_sha256=item["expected_transition_sha256"],
            now=now,
        )
        reviewed.append({
            "transition_id": transition["transition_id"],
            "transition_sha256": result["transition_sha256"],
            "previous_anchor_sha256": anchor["anchor_sha256"],
            "sequence": transition["sequence"],
            "previous_custodian_id": transition["previous_custodian_id"],
            "previous_key_id": transition["previous_key_id"],
            "successor_custodian_id": transition["successor_custodian_id"],
            "successor_key_id": result["successor_key_id"],
            "reviewer_id_claim": result["reviewer_id_claim"],
            "effective": result["effective"],
            "valid_transition": True,
        })
    report = {
        "schema": "aetherstack.feedback-anchor-transition-chain-review/1",
        "transitions": reviewed,
        "transition_count": len(reviewed),
        "all_signatures_verified": True,
        "chain_continuity_verified": True,
        "reviewer_identity_independently_verified": False,
        "anchor_key_activated": False,
        "production_access_granted": False,
        "authorization_changed": False,
    }
    schema = decode_unique_json(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(report)
    return report


def load_entry(paths: list[str | Path]) -> dict:
    (transition, previous_anchor, previous_public, previous_pin, successor_public,
     successor_pin, reviewer_public, reviewer_pin, expected_digest) = paths
    return {
        "transition": _object(Path(transition)), "previous_anchor": _object(Path(previous_anchor)),
        "previous_public_key_path": Path(previous_public), "previous_public_key_sha256": previous_pin,
        "successor_public_key_path": Path(successor_public), "successor_public_key_sha256": successor_pin,
        "reviewer_public_key_path": Path(reviewer_public), "reviewer_public_key_sha256": reviewer_pin,
        "expected_transition_sha256": expected_digest,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transition", action="append", nargs=9, required=True,
                        metavar=("RECEIPT", "PREVIOUS_ANCHOR", "PREVIOUS_PEM", "PREVIOUS_PEM_SHA256",
                                 "SUCCESSOR_PEM", "SUCCESSOR_PEM_SHA256", "REVIEWER_PEM",
                                 "REVIEWER_PEM_SHA256", "EXPECTED_TRANSITION_SHA256"),
                        help="add entries in anchor sequence order")
    args = parser.parse_args()
    try:
        report = review_chain([load_entry(paths) for paths in args.transition])
    except Exception as exc:
        print(json.dumps({"valid_report": False, "error": str(exc),
                          "anchor_key_activated": False, "production_access_granted": False}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
