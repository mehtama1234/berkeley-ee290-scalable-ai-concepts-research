#!/usr/bin/env python3
"""Validate a cost manifest and attach its pinned source to a decision export."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.decision_records import (  # noqa: E402
    AttemptCostEvidenceManifest, TaskRecord, extract_json_pointer_number,
    extract_json_pointer_value,
)
from services.common.private_files import FileTooLargeError, hash_file_no_follow  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402

MAX_JSON_BYTES = 32 * 1024 * 1024


class CostManifestError(ValueError):
    """Unsafe, invalid, or non-reconciling cost manifest input."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def _reject_constant(value: str):
    raise ValueError(f"non-JSON numeric constant: {value}")


def _read_json(path: Path, label: str) -> tuple[bytes, dict]:
    try:
        _, _, raw = hash_file_no_follow(path, max_bytes=MAX_JSON_BYTES, collect_bytes=True)
    except FileTooLargeError:
        raise CostManifestError(f"{label} exceeds the {MAX_JSON_BYTES}-byte limit") from None
    except (OSError, ValueError) as exc:
        raise CostManifestError(f"cannot read {label}: {exc}") from None
    if raw is None:
        raise CostManifestError(f"cannot read {label}")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise CostManifestError(f"{label} must be unambiguous UTF-8 JSON: {exc}") from None
    if not isinstance(value, dict):
        raise CostManifestError(f"{label} must be a JSON object")
    return raw, value


def _validate_reference(reference: str, manifest_path: Path, repository_root: Path) -> Path:
    referenced_path = _resolve_evidence_reference(reference, repository_root)
    selected_path = Path(os.path.abspath(manifest_path))
    if referenced_path != selected_path:
        raise CostManifestError("manifest reference must resolve to the selected regular file")
    return referenced_path


def _resolve_evidence_reference(reference: str, repository_root: Path) -> Path:
    if not isinstance(reference, str) or not reference or len(reference) > 2000 or "\x00" in reference:
        raise CostManifestError("evidence reference is invalid")
    relative = PurePosixPath(reference)
    if (
        relative.is_absolute() or not relative.parts or ".." in relative.parts
        or ":" in relative.parts[0] or relative.as_posix() != reference
    ):
        raise CostManifestError("evidence reference must be a safe repository-relative path")
    if not (reference.startswith("data/evidence/") or reference.startswith("data/exports/")):
        raise CostManifestError("evidence reference must be under data/evidence/ or data/exports/")
    referenced_path = Path(os.path.abspath(repository_root / Path(*relative.parts)))
    try:
        referenced_path.relative_to(repository_root)
    except ValueError:
        raise CostManifestError("manifest reference must stay inside the repository") from None
    return referenced_path


def attach_manifest(record_value: dict, manifest_value: dict, *, reference: str,
                    manifest_sha256: str) -> tuple[dict, int]:
    tasks = record_value.get("task_records")
    if not isinstance(tasks, list) or not tasks:
        raise CostManifestError("decision export must include a non-empty task_records array")
    expected: dict[tuple[str, str, int], dict] = {}
    normalized_tasks = []
    for row in tasks:
        try:
            task = TaskRecord.model_validate(row)
        except Exception as exc:
            raise CostManifestError(f"task record is invalid: {exc}") from None
        normalized = task.model_dump(mode="json")
        normalized_tasks.append(normalized)
        for policy_name, policy in task.policies.items():
            for attempt in policy.attempts:
                if attempt.cost_breakdown is None:
                    raise CostManifestError(
                        f"{task.task_id}/{policy_name}/attempt-{attempt.attempt_number} has no cost breakdown"
                    )
                key = (task.task_id, policy_name, attempt.attempt_number)
                expected[key] = {
                    "task_id": task.task_id,
                    "policy": policy_name,
                    "attempt_number": attempt.attempt_number,
                    "spend_usd": attempt.spend_usd,
                    "cost_breakdown": attempt.cost_breakdown.model_dump(mode="json"),
                }
                if attempt.cost_source_reference not in (None, reference) or attempt.cost_source_sha256 not in (None, manifest_sha256):
                    raise CostManifestError(
                        f"{task.task_id}/{policy_name}/attempt-{attempt.attempt_number} already points to a different cost source"
                    )

    try:
        manifest = AttemptCostEvidenceManifest.model_validate(manifest_value)
    except Exception as exc:
        raise CostManifestError(f"cost manifest fails its pinned schema: {exc}") from None
    observed = {
        (entry.task_id, entry.policy, entry.attempt_number): entry.model_dump(mode="json")
        for entry in manifest.entries
    }
    if set(observed) != set(expected):
        missing = len(set(expected) - set(observed))
        extra = len(set(observed) - set(expected))
        raise CostManifestError(f"cost manifest task/policy/attempt coverage differs (missing={missing}, extra={extra})")
    for key, expected_entry in expected.items():
        observed_entry = observed[key]
        if any(observed_entry[field] != expected_entry[field] for field in (
            "task_id", "policy", "attempt_number", "spend_usd", "cost_breakdown",
        )):
            raise CostManifestError(f"cost manifest values do not match decision attempt {key[0]}/{key[1]}/attempt-{key[2]}")

    for task in normalized_tasks:
        for policy in task["policies"].values():
            for attempt in policy["attempts"]:
                attempt["cost_source_reference"] = reference
                attempt["cost_source_sha256"] = manifest_sha256
    updated = {**record_value, "task_records": normalized_tasks}
    return updated, len(expected)


def attach_cost_manifest(*, record_path: Path, manifest_path: Path, output_path: Path,
                         reference: str, repository_root: Path = ROOT,
                         registered_rate_card_sha256: str | None = None) -> dict:
    root = Path(repository_root).resolve()
    record_path = Path(os.path.abspath(Path(record_path)))
    manifest_path = Path(os.path.abspath(Path(manifest_path)))
    output_path = Path(os.path.abspath(Path(output_path)))
    if record_path == output_path or manifest_path == output_path:
        raise CostManifestError("output must not overwrite an input file")
    resolved_manifest = _validate_reference(reference, manifest_path, root)
    raw_manifest, manifest_value = _read_json(resolved_manifest, "cost manifest")
    _raw_record, record_value = _read_json(record_path, "decision export")
    try:
        parsed_manifest = AttemptCostEvidenceManifest.model_validate(manifest_value)
    except Exception as exc:
        raise CostManifestError(f"cost manifest fails its pinned schema: {exc}") from None
    digest = hashlib.sha256(raw_manifest).hexdigest()
    updated, attempt_count = attach_manifest(
        record_value, manifest_value, reference=reference, manifest_sha256=digest,
    )
    if parsed_manifest.schema_version == 4:
        if (not registered_rate_card_sha256 or len(registered_rate_card_sha256) != 64
                or any(char not in "0123456789abcdef" for char in registered_rate_card_sha256)):
            raise CostManifestError("v4 cost manifests require the preregistered lowercase rate-card SHA-256")
        rate_pins = {
            (source.rate_card_source_reference, source.rate_card_source_sha256)
            for entry in parsed_manifest.entries for source in entry.component_evidence
        }
        if len(rate_pins) != 1 or next(iter(rate_pins))[1] != registered_rate_card_sha256:
            raise CostManifestError("cost manifest rate card differs from the preregistered digest")
    for entry in parsed_manifest.entries:
        for source in entry.component_evidence:
            source_path = _resolve_evidence_reference(source.source_reference, root)
            if source_path == resolved_manifest:
                raise CostManifestError("cost component source cannot reference its own manifest")
            try:
                source_sha256, _, source_content = hash_file_no_follow(
                    source_path, max_bytes=MAX_JSON_BYTES,
                    collect_bytes=parsed_manifest.schema_version in (3, 4),
                )
            except FileTooLargeError:
                raise CostManifestError("cost component source exceeds the evidence size limit") from None
            except (OSError, ValueError) as exc:
                raise CostManifestError(f"cannot read cost component source: {exc}") from None
            if source_sha256 != source.source_sha256.lower():
                raise CostManifestError("cost component source SHA-256 does not match its referenced bytes")
            if parsed_manifest.schema_version in (3, 4):
                try:
                    observed_amount = extract_json_pointer_number(
                        source_content or b"", source.source_json_pointer or ""
                    )
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    raise CostManifestError("cost component source claim cannot be verified") from None
                if abs(observed_amount - source.amount_usd) > max(1e-6, abs(source.amount_usd) * 1e-9):
                    raise CostManifestError("cost component source claim does not match the manifest amount")
            if parsed_manifest.schema_version == 4:
                card_path = _resolve_evidence_reference(source.rate_card_source_reference, root)
                if card_path == resolved_manifest or card_path == source_path:
                    raise CostManifestError("rate card must be a separate pinned source")
                try:
                    card_digest, _, card_content = hash_file_no_follow(
                        card_path, max_bytes=MAX_JSON_BYTES, collect_bytes=True,
                    )
                    rate = extract_json_pointer_value(
                        card_content or b"", source.rate_card_json_pointer or "",
                    )
                except FileTooLargeError:
                    raise CostManifestError("rate card exceeds the evidence size limit") from None
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                    raise CostManifestError(f"cannot verify cost rate-card entry: {exc}") from None
                if card_digest != source.rate_card_source_sha256.lower():
                    raise CostManifestError("rate-card source SHA-256 does not match its referenced bytes")
                expected_rate = {
                    "resource": source.resource,
                    "unit": source.unit,
                    "unit_cost_usd": source.unit_rate_usd,
                }
                if rate != expected_rate:
                    raise CostManifestError("rate-card source entry differs from the declared usage rate")
    output_bytes = (json.dumps(updated, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        atomic_create_artifact(output_path, output_bytes, mode=0o600)
    except FileExistsError:
        raise CostManifestError("output already exists; choose a new output path") from None
    except OSError as exc:
        raise CostManifestError(f"cannot create output safely: {exc}") from None
    except ValueError as exc:
        raise CostManifestError(f"cannot create output safely: {exc}") from None
    return {
        "status": "verified_and_attached",
        "cost_manifest_reference": reference,
        "cost_manifest_sha256": digest,
        "attempt_count": attempt_count,
        "output": str(output_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", required=True, type=Path, help="decision-record JSON export")
    parser.add_argument("--manifest", required=True, type=Path, help="cost manifest under data/evidence/ or data/exports/")
    parser.add_argument("--reference", required=True, help="repository-relative manifest reference")
    parser.add_argument("--registered-rate-card-sha256",
                        help="preregistered cost rate-card digest required for manifest v4")
    parser.add_argument("--output", required=True, type=Path, help="new output JSON path; existing files are never overwritten")
    args = parser.parse_args(argv)
    try:
        result = attach_cost_manifest(
            record_path=args.record, manifest_path=args.manifest,
            output_path=args.output, reference=args.reference, repository_root=ROOT,
            registered_rate_card_sha256=args.registered_rate_card_sha256,
        )
    except CostManifestError as exc:
        print(f"cost manifest attachment failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
