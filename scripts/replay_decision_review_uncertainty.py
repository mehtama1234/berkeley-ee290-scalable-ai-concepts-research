#!/usr/bin/env python3
"""Replay aggregate point projections and paired-block uncertainty offline."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import pydantic
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.decision_records import (  # noqa: E402
    DecisionRecordCreate, _annotate_current_verifier_source_status,
    _paired_block_bootstrap, _verifier_audit_uncertainty,
)
from scripts.verify_decision_review_packet import verify_packet  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

MAX_PACKET_BYTES = 32 * 1024 * 1024
REPLAY_CONTRACT = "aetherstack.decision-review-replay/2"
CALCULATION_IMPLEMENTATION_VERSION = "aetherstack.decision-evaluation-calculation/3"
REPEATABILITY_MANIFEST_SCHEMA = "aetherstack.decision-review-repeatability-manifest/2"


def _canonical_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()


def _source_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _calculation_implementation(replayed_uncertainty: dict) -> dict:
    decision_logic = ROOT / "app/backend/decision_records.py"
    replay_logic = Path(__file__).resolve()
    return {
        "version": CALCULATION_IMPLEMENTATION_VERSION,
        "bootstrap_method": replayed_uncertainty.get("method"),
        "bootstrap_resamples": replayed_uncertainty.get("resamples"),
        "source_sha256": {
            "decision_records.py": _source_sha256(decision_logic),
            "replay_decision_review_uncertainty.py": _source_sha256(replay_logic),
        },
        "python_version": sys.version.split()[0],
        "pydantic_version": pydantic.__version__,
        "cross_version_comparison_rule": (
            "Compare replay results only after reviewing both implementation versions and matching source fingerprints."
        ),
    }


def _original_bootstrap_rng_seed(body: DecisionRecordCreate) -> int:
    """Expose the frozen pre-outcome seed so the redacted input bundle is replayable."""
    return body.bootstrap_seed


def _repeatability_schema() -> dict:
    path = ROOT / "vision/schemas/decision-review-repeatability-manifest-v2.schema.json"
    schema = decode_unique_json(path.read_text(encoding="utf-8"))
    if not isinstance(schema, dict):
        raise ValueError("repeatability_manifest_schema_invalid")
    Draft202012Validator.check_schema(schema)
    return schema


def build_repeatability_manifest(packet: dict, replay_report: dict) -> bytes:
    if replay_report.get("replay_matches_recorded") is not True:
        raise ValueError("repeatability_manifest_requires_matching_replay")
    record = packet["record"]
    body = DecisionRecordCreate.model_validate({
        key: record[key] for key in DecisionRecordCreate.model_fields if key in record
    })
    if any(block.eligible_tasks is None for block in body.matched_blocks):
        raise ValueError("repeatability_manifest_requires_per_block_eligible_counts")
    denominator = replay_report.get("eligible_task_denominator")
    uncertainty_values = {
        key: value for key, value in record["comparison"]["uncertainty"].items()
        if key != "verifier_audit"
    }
    point_values = _recorded_point_projections(record)
    feasibility_values = _recorded_feasibility_projections(record)
    gate_values = _gate_component_projections(body, uncertainty_values)
    blocks = [{
        "eligible_tasks": block.eligible_tasks,
        "policies": block.policies.model_dump(mode="json")
        if hasattr(block.policies, "model_dump") else {
            policy: outcome.model_dump(mode="json") for policy, outcome in block.policies.items()
        },
    } for block in body.matched_blocks]
    manifest = {
        "schema": REPEATABILITY_MANIFEST_SCHEMA,
        "origin_packet_sha256": packet["packet_sha256"],
        "calculation_implementation": replay_report["calculation_implementation"],
        "replay_inputs": {
            "bootstrap_seed": body.bootstrap_seed,
            "bootstrap_rng_seed": _original_bootstrap_rng_seed(body),
            "evidence_status": body.evidence_status,
            "eligible_task_denominator": denominator,
            "denominator_source": replay_report["eligible_task_denominator_source"],
            "minimum_reduction_pct": body.minimum_reduction_pct,
            "minimum_acceptance_rate_pct": body.minimum_acceptance_rate_pct,
            "minimum_deadline_rate_pct": body.minimum_deadline_rate_pct,
            "acceptance_noninferiority_margin_pct": body.acceptance_noninferiority_margin_pct,
            "deadline_noninferiority_margin_pct": body.deadline_noninferiority_margin_pct,
            "policies": {name: outcome.model_dump(mode="json") for name, outcome in body.policies.items()},
            "matched_blocks": blocks,
        },
        "source_integrity_status_reused_from_packet": packet["record"]["comparison"]["source_integrity"]["source_bytes_verified"],
        "expected_projection_sha256": {
            "uncertainty": replay_report["replayed_paired_block_uncertainty_sha256"],
            "point": replay_report["replayed_point_projection_sha256"],
            "feasibility": replay_report["replayed_feasibility_projection_sha256"],
            "gate_components": replay_report["replayed_gate_component_projection_sha256"],
        },
        "expected_projection_values": {
            "uncertainty": uncertainty_values,
            "point": point_values,
            "feasibility": feasibility_values,
            "gate_components": gate_values,
        },
        "task_rows_included": False,
        "source_references_included": False,
        "authorization_changed": False,
    }
    manifest["manifest_sha256"] = _canonical_digest(manifest)
    schema = _repeatability_schema()
    Draft202012Validator(schema).validate(manifest)
    return (json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _point_projections(record: dict) -> tuple[dict, str | None]:
    policies = record["policies"]
    costs = {
        name: (metrics["total_spend_usd"] / metrics["accepted_on_time"]
               if metrics["accepted_on_time"] else None)
        for name, metrics in policies.items()
    }
    candidates = [(cost, name) for name, cost in costs.items() if cost is not None]
    lowest = min(candidates)[1] if candidates else None
    denominator = record.get("eligible_task_count")
    denominator_source = "registered_eligible_task_count"
    if denominator is None:
        task_count = record.get("task_record_count")
        if isinstance(task_count, int) and not isinstance(task_count, bool) and task_count > 0:
            denominator = task_count
            denominator_source = "committed_task_record_count"
        else:
            blocks = record.get("matched_blocks", [])
            counts = [block.get("eligible_tasks") for block in blocks]
            if counts and all(isinstance(count, int) and not isinstance(count, bool) for count in counts):
                denominator = sum(counts)
                denominator_source = "matched_block_eligible_counts"
            else:
                denominator = None
                denominator_source = None
    rates = {
        name: {
            "acceptance_rate_pct": metrics["accepted"] / denominator * 100 if denominator else None,
            "deadline_rate_pct": metrics["on_time"] / denominator * 100 if denominator else None,
        }
        for name, metrics in policies.items()
    }
    return {
        "cost_per_accepted_on_time_usd": costs,
        "lowest_observed_cost_policy": lowest,
        "quality_rates_pct": rates,
        "eligible_task_denominator": denominator,
        "denominator_source": denominator_source,
    }, denominator_source


def _recorded_point_projections(record: dict) -> dict:
    comparison = record["comparison"]
    feasibility = comparison.get("absolute_quality_feasibility", {})
    return {
        "cost_per_accepted_on_time_usd": comparison.get("cost_per_accepted_on_time_usd"),
        "lowest_observed_cost_policy": comparison.get("lowest_observed_cost_policy"),
        "quality_rates_pct": {
            name: {
                "acceptance_rate_pct": values.get("acceptance_rate_pct"),
                "deadline_rate_pct": values.get("deadline_rate_pct"),
            }
            for name, values in feasibility.items()
        },
    }


def _feasibility_projections(
    body: DecisionRecordCreate, uncertainty: dict, *, denominator: int | None,
    source_bytes_verified: bool, point_projection: dict,
) -> dict:
    gates_registered = (
        body.minimum_acceptance_rate_pct is not None
        and body.minimum_deadline_rate_pct is not None
    )
    intervals = uncertainty.get("absolute_quality_rate_95_pct", {})
    result = {}
    for name, outcome in body.policies.items():
        rate = point_projection["quality_rates_pct"][name]
        acceptance_interval = intervals.get(name, {}).get("acceptance_rate_pct")
        deadline_interval = intervals.get(name, {}).get("deadline_rate_pct")
        if not gates_registered:
            status = "not_registered"
            blockers = ["minimum acceptance and deadline rates are required"]
        elif denominator is None:
            status = "not_estimated"
            blockers = ["an explicit eligible task count or complete task ledger is required"]
        elif not body.matched_blocks:
            status = "not_estimated"
            blockers = ["source-linked matched blocks are required for uncertainty-aware feasibility"]
        elif not source_bytes_verified:
            status = "unverified"
            blockers = ["all supplied task, policy-configuration, cost, patch, review, and matched-block source bytes must verify"]
        elif acceptance_interval is None or deadline_interval is None:
            status = "inconclusive"
            blockers = ["at least 95% of paired block resamples must have defined quality rates"]
        else:
            blockers = []
            if acceptance_interval[0] < body.minimum_acceptance_rate_pct:
                blockers.append("acceptance lower confidence bound is below the registered minimum")
            if deadline_interval[0] < body.minimum_deadline_rate_pct:
                blockers.append("deadline lower confidence bound is below the registered minimum")
            status = "infeasible" if blockers else "feasible"
        result[name] = {
            "status": status,
            "eligible_task_count": denominator,
            "acceptance_rate_pct": rate["acceptance_rate_pct"],
            "acceptance_minimum_pct": body.minimum_acceptance_rate_pct,
            "acceptance_95_pct": acceptance_interval,
            "deadline_rate_pct": rate["deadline_rate_pct"],
            "deadline_minimum_pct": body.minimum_deadline_rate_pct,
            "deadline_95_pct": deadline_interval,
            "blockers": blockers,
        }
    return result


def _recorded_feasibility_projections(record: dict) -> dict:
    comparison = record["comparison"]
    fields = (
        "status", "eligible_task_count", "acceptance_rate_pct", "acceptance_minimum_pct",
        "acceptance_95_pct", "deadline_rate_pct", "deadline_minimum_pct", "deadline_95_pct", "blockers",
    )
    return {
        name: {field: value.get(field) for field in fields}
        for name, value in comparison.get("absolute_quality_feasibility", {}).items()
    }


def _gate_component_projections(body: DecisionRecordCreate, uncertainty: dict) -> dict:
    comparisons = uncertainty.get("comparisons", {})
    quality = uncertainty.get("quality_rate_comparisons_vs_incumbent", {})
    cost_components = {}
    for name in ("servingPlanner", "aetherstack", "aetherstack_vs_servingPlanner"):
        result = comparisons.get(name, {})
        estimate = (result.get("relative_cost_change_pct_vs_incumbent")
                    if name != "aetherstack_vs_servingPlanner"
                    else result.get("relative_cost_change_pct"))
        interval = result.get("paired_block_bootstrap_95_pct")
        threshold_clear = None
        if (body.minimum_reduction_pct is not None and estimate is not None
                and isinstance(interval, list) and len(interval) == 2):
            threshold_clear = estimate <= -body.minimum_reduction_pct and interval[1] < 0
        cost_components[name] = {
            "relative_cost_change_pct": estimate,
            "paired_block_bootstrap_95_pct": interval,
            "minimum_reduction_pct": body.minimum_reduction_pct,
            "point_and_interval_threshold_clear": threshold_clear,
        }
    quality_components = {}
    for name in ("servingPlanner", "aetherstack"):
        result = quality.get(name, {})
        acceptance_interval = result.get("acceptance_difference_95_pct_points")
        deadline_interval = result.get("deadline_difference_95_pct_points")
        acceptance_clear = (
            acceptance_interval[0] >= -body.acceptance_noninferiority_margin_pct
            if (isinstance(acceptance_interval, list) and len(acceptance_interval) == 2
                and body.acceptance_noninferiority_margin_pct is not None) else None
        )
        deadline_clear = (
            deadline_interval[0] >= -body.deadline_noninferiority_margin_pct
            if (isinstance(deadline_interval, list) and len(deadline_interval) == 2
                and body.deadline_noninferiority_margin_pct is not None) else None
        )
        quality_components[name] = {
            "acceptance_difference_95_pct_points": acceptance_interval,
            "acceptance_margin_pct_points": body.acceptance_noninferiority_margin_pct,
            "acceptance_noninferiority_threshold_clear": acceptance_clear,
            "deadline_difference_95_pct_points": deadline_interval,
            "deadline_margin_pct_points": body.deadline_noninferiority_margin_pct,
            "deadline_noninferiority_threshold_clear": deadline_clear,
        }
    return {"cost_reduction": cost_components, "quality_noninferiority": quality_components}


def _recorded_gate_component_projections(uncertainty: dict) -> dict:
    comparisons = uncertainty.get("comparisons", {})
    quality = uncertainty.get("quality_rate_comparisons_vs_incumbent", {})
    cost_components = {}
    for name in ("servingPlanner", "aetherstack", "aetherstack_vs_servingPlanner"):
        result = comparisons.get(name, {})
        cost_components[name] = {
            "relative_cost_change_pct": (result.get("relative_cost_change_pct_vs_incumbent")
                                          if name != "aetherstack_vs_servingPlanner"
                                          else result.get("relative_cost_change_pct")),
            "paired_block_bootstrap_95_pct": result.get("paired_block_bootstrap_95_pct"),
            "minimum_reduction_pct": uncertainty.get("registered_minimum_reduction_pct"),
            "point_and_interval_threshold_clear": result.get("point_and_interval_gate_clear_from_submitted_values"),
        }
    quality_components = {}
    for name in ("servingPlanner", "aetherstack"):
        result = quality.get(name, {})
        quality_components[name] = {
            "acceptance_difference_95_pct_points": result.get("acceptance_difference_95_pct_points"),
            "acceptance_margin_pct_points": result.get("acceptance_margin_pct_points"),
            "acceptance_noninferiority_threshold_clear": result.get("acceptance_noninferiority_gate_clear"),
            "deadline_difference_95_pct_points": result.get("deadline_difference_95_pct_points"),
            "deadline_margin_pct_points": result.get("deadline_margin_pct_points"),
            "deadline_noninferiority_threshold_clear": result.get("deadline_noninferiority_gate_clear"),
        }
    return {"cost_reduction": cost_components, "quality_noninferiority": quality_components}


def replay_packet(packet: object) -> dict:
    verification = verify_packet(packet)
    if not isinstance(packet, dict):
        raise ValueError("decision review packet must be an object")
    record = packet["record"]
    comparison = record["comparison"]
    recorded = comparison.get("uncertainty")
    if not isinstance(recorded, dict):
        raise ValueError("recorded paired-block uncertainty is unavailable")
    point_replay, denominator_source = _point_projections(record)
    recorded_point = _recorded_point_projections(record)
    replayed_point = {key: point_replay[key] for key in (
        "cost_per_accepted_on_time_usd", "lowest_observed_cost_policy", "quality_rates_pct",
    )}
    point_matches = replayed_point == recorded_point
    model_fields = DecisionRecordCreate.model_fields
    body = DecisionRecordCreate.model_validate({
        key: record[key] for key in model_fields if key in record
    })
    point_costs = {
        name: (outcome.total_spend_usd / outcome.accepted_on_time
               if outcome.accepted_on_time else None)
        for name, outcome in body.policies.items()
    }
    source_integrity = comparison.get("source_integrity")
    if not isinstance(source_integrity, dict) or not isinstance(source_integrity.get("source_bytes_verified"), bool):
        raise ValueError("recorded source-integrity status is unavailable")
    replayed_paired_block_uncertainty = _paired_block_bootstrap(
        body, point_costs,
        source_integrity,
    )
    replayed = dict(replayed_paired_block_uncertainty)
    replayed["verifier_audit"] = _verifier_audit_uncertainty(body, source_integrity)
    replay_shell = {"comparison": {"uncertainty": replayed}}
    _annotate_current_verifier_source_status(replay_shell, source_integrity)
    matches = replayed == recorded
    uncertainty_mismatch_fields = sorted(
        key for key in set(recorded) | set(replayed)
        if recorded.get(key) != replayed.get(key)
    )
    replayed_feasibility = _feasibility_projections(
        body, replayed, denominator=point_replay["eligible_task_denominator"],
        source_bytes_verified=source_integrity["source_bytes_verified"],
        point_projection=point_replay,
    )
    recorded_feasibility = _recorded_feasibility_projections(record)
    feasibility_matches = replayed_feasibility == recorded_feasibility
    replayed_gate_components = _gate_component_projections(body, replayed)
    recorded_gate_components = _recorded_gate_component_projections(recorded)
    gate_components_match = replayed_gate_components == recorded_gate_components
    return {
        "schema": REPLAY_CONTRACT,
        "valid_packet": verification["valid"],
        "calculation_implementation": _calculation_implementation(replayed),
        "replay_matches_recorded_uncertainty": matches,
        "uncertainty_mismatch_fields": uncertainty_mismatch_fields,
        "replay_matches_recorded_point_projections": point_matches,
        "replay_matches_recorded_feasibility": feasibility_matches,
        "replay_matches_recorded_gate_components": gate_components_match,
        "replay_matches_recorded": matches and point_matches and feasibility_matches and gate_components_match,
        "recorded_uncertainty_sha256": _canonical_digest(recorded),
        "replayed_uncertainty_sha256": _canonical_digest(replayed),
        "replayed_paired_block_uncertainty_sha256": _canonical_digest(replayed_paired_block_uncertainty),
        "recorded_point_projection_sha256": _canonical_digest(recorded_point),
        "replayed_point_projection_sha256": _canonical_digest(replayed_point),
        "recorded_feasibility_projection_sha256": _canonical_digest(recorded_feasibility),
        "replayed_feasibility_projection_sha256": _canonical_digest(replayed_feasibility),
        "recorded_gate_component_projection_sha256": _canonical_digest(recorded_gate_components),
        "replayed_gate_component_projection_sha256": _canonical_digest(replayed_gate_components),
        "feasibility_status_by_policy": {
            name: item["status"] for name, item in replayed_feasibility.items()
        },
        "cost_reduction_threshold_components": replayed_gate_components["cost_reduction"],
        "quality_noninferiority_threshold_components": replayed_gate_components["quality_noninferiority"],
        "matched_block_count": len(body.matched_blocks),
        "eligible_task_denominator": point_replay["eligible_task_denominator"],
        "eligible_task_denominator_source": denominator_source,
        "bootstrap_seed": body.bootstrap_seed,
        "resamples": replayed.get("resamples"),
        "replay_scope": [
            "aggregate point cost", "aggregate acceptance/deadline rates",
            "paired-block uncertainty", "absolute quality floor/feasibility projections",
        ],
        "source_integrity_status_reused_from_packet": source_integrity["source_bytes_verified"],
        "source_bytes_rehashed": False,
        "task_rows_included": False,
        "operator_decision_gates_replayed": False,
        "full_recommendation_replayed": False,
        "source_integrity_gate_replayed": False,
        "source_integrity_gate_satisfied_by_replay": False,
        "task_ledger_gate_replayed": False,
        "task_ledger_gate_satisfied_by_replay": False,
        "cost_ledger_gate_replayed": False,
        "cost_ledger_gate_satisfied_by_replay": False,
        "full_decision_gate_clear": False,
        "authorization_changed": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }


def replay_repeatability_manifest(manifest: object) -> dict:
    if not isinstance(manifest, dict) or manifest.get("schema") != REPEATABILITY_MANIFEST_SCHEMA:
        raise ValueError("unsupported repeatability manifest schema")
    schema = _repeatability_schema()
    try:
        Draft202012Validator(schema).validate(manifest)
    except ValidationError:
        raise ValueError("repeatability_manifest_schema_validation_failed") from None
    manifest_digest = manifest.get("manifest_sha256")
    observed_digest = _canonical_digest({key: value for key, value in manifest.items() if key != "manifest_sha256"})
    if manifest_digest != observed_digest:
        raise ValueError("repeatability manifest SHA-256 mismatch")
    inputs = manifest["replay_inputs"]
    sanitized_blocks = [{
        "block_id": f"redacted-block-{index:06d}",
        "eligible_tasks": block["eligible_tasks"],
        "source_reference": f"redacted://matched-block/{index:06d}",
        "source_sha256": "0" * 64,
        "policies": block["policies"],
    } for index, block in enumerate(inputs["matched_blocks"])]
    model_input = {
        "evidence_status": inputs["evidence_status"],
        "workload": "redacted repeatability input",
        "acceptance_rule": "redacted repeatability input",
        "deadline_rule": "redacted repeatability input",
        "reversal_condition": "redacted repeatability input",
        "bootstrap_seed": inputs["bootstrap_seed"],
        "minimum_reduction_pct": inputs["minimum_reduction_pct"],
        "minimum_acceptance_rate_pct": inputs["minimum_acceptance_rate_pct"],
        "minimum_deadline_rate_pct": inputs["minimum_deadline_rate_pct"],
        "acceptance_noninferiority_margin_pct": inputs["acceptance_noninferiority_margin_pct"],
        "deadline_noninferiority_margin_pct": inputs["deadline_noninferiority_margin_pct"],
        "eligible_task_count": inputs["eligible_task_denominator"],
        "policies": inputs["policies"],
        "matched_blocks": sanitized_blocks,
    }
    body = DecisionRecordCreate.model_validate(model_input)
    point_record = {
        "policies": inputs["policies"],
        "eligible_task_count": inputs["eligible_task_denominator"],
        "matched_blocks": sanitized_blocks,
    }
    point_projection, _ = _point_projections(point_record)
    point_projection["denominator_source"] = inputs["denominator_source"]
    point_projections = {key: point_projection[key] for key in (
        "cost_per_accepted_on_time_usd", "lowest_observed_cost_policy", "quality_rates_pct",
    )}
    costs = {
        name: (outcome.total_spend_usd / outcome.accepted_on_time if outcome.accepted_on_time else None)
        for name, outcome in body.policies.items()
    }
    source_status = manifest["source_integrity_status_reused_from_packet"]
    uncertainty = _paired_block_bootstrap(
        body, costs, {"source_bytes_verified": source_status},
        bootstrap_rng_seed=inputs["bootstrap_rng_seed"],
    )
    feasibility = _feasibility_projections(
        body, uncertainty, denominator=inputs["eligible_task_denominator"],
        source_bytes_verified=source_status, point_projection=point_projection,
    )
    gate_components = _gate_component_projections(body, uncertainty)
    observed = {
        "uncertainty": _canonical_digest(uncertainty),
        "point": _canonical_digest(point_projections),
        "feasibility": _canonical_digest(feasibility),
        "gate_components": _canonical_digest(gate_components),
    }
    expected = manifest["expected_projection_sha256"]
    current_implementation = _calculation_implementation(uncertainty)
    implementation_matches = current_implementation == manifest["calculation_implementation"]
    projection_matches = observed == expected
    return {
        "schema": REPLAY_CONTRACT,
        "valid_repeatability_manifest": True,
        "origin_packet_sha256": manifest["origin_packet_sha256"],
        "manifest_sha256": manifest_digest,
        "calculation_implementation": current_implementation,
        "calculation_implementation_matches_manifest": implementation_matches,
        "expected_projection_sha256": expected,
        "expected_projection_values": manifest["expected_projection_values"],
        "replayed_projection_sha256": observed,
        "replay_matches_manifest_expected": projection_matches,
        "repeatability_match": projection_matches and implementation_matches,
        "matched_block_count": len(body.matched_blocks),
        "eligible_task_denominator": inputs["eligible_task_denominator"],
        "eligible_task_denominator_source": inputs["denominator_source"],
        "bootstrap_seed": body.bootstrap_seed,
        "resamples": uncertainty.get("resamples"),
        "source_integrity_status_reused_from_packet": source_status,
        "source_bytes_rehashed": False,
        "task_rows_included": False,
        "source_references_included": False,
        "source_integrity_gate_satisfied_by_replay": False,
        "task_ledger_gate_satisfied_by_replay": False,
        "cost_ledger_gate_satisfied_by_replay": False,
        "full_decision_gate_clear": False,
        "authorization_changed": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="decision review packet or privacy-reduced repeatability manifest JSON")
    parser.add_argument("--write-repeatability-manifest", type=Path,
                        help="publish a mode-0600, no-overwrite privacy-reduced manifest from a matching decision packet")
    args = parser.parse_args()
    try:
        _, _, raw = hash_file_no_follow(args.input, max_bytes=MAX_PACKET_BYTES, collect_bytes=True)
        if raw is None:
            raise ValueError("input_read_failed")
        artifact = decode_unique_json(raw.decode("utf-8"))
        if isinstance(artifact, dict) and artifact.get("packet_type") == "aetherstack.decision_review":
            report = replay_packet(artifact)
            if args.write_repeatability_manifest is not None:
                content = build_repeatability_manifest(artifact, report)
                atomic_create_artifact(args.write_repeatability_manifest, content, mode=0o600)
                report["repeatability_manifest_publication"] = {
                    "created": True,
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "authorization_changed": False,
                }
        elif isinstance(artifact, dict) and artifact.get("schema") == REPEATABILITY_MANIFEST_SCHEMA:
            if args.write_repeatability_manifest is not None:
                raise ValueError("cannot publish a repeatability manifest from another repeatability manifest")
            report = replay_repeatability_manifest(artifact)
        else:
            raise ValueError("input must be a decision review packet or repeatability manifest")
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError, ValidationError, SchemaError) as exc:
        print(json.dumps({"valid_input": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    matches = report.get("replay_matches_recorded", report.get("repeatability_match"))
    return 0 if matches else 1


if __name__ == "__main__":
    raise SystemExit(main())
