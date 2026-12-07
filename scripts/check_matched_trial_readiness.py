#!/usr/bin/env python3
"""Check trial preregistration fields without claiming data approval or run authorization."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.trial_registration import (
    canonical_preregistration_bytes, decode_unique_json, embed_workbench_planned_block_count,
    embed_policy_configuration_manifest_digest, embed_workbench_preregistration_digest,
    embed_lab09_scenario_configuration,
    MAX_PROTOCOL_BYTES,
    policy_configuration_manifest_sha256,
    validate_protocol_gate_consistency,
    verify_frozen_trial_registration,
)
from services.common.private_files import hash_file_no_follow, open_private_directory, prepare_private_directory


DEFAULT_PROTOCOL = ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md"
MAX_PREREGISTRATION_BYTES = 1024 * 1024
REQUIRED_FIELDS = (
    "Decision owner and approver",
    "Policy owner",
    "Data steward and reviewer(s)",
    "Data rights and access authorization",
    "Trial ID and registration timestamp",
    "Workload and task population",
    "Workload definition SHA-256",
    "Eligible task manifest SHA-256",
    "Held-out split manifest SHA-256",
    "Eligible task count",
    "Held-out split and custodian",
    "Repository/environment snapshot",
    "Model, harness, tools, and policy versions",
    "Three arm policy configurations",
    "Three-arm configuration manifest SHA-256",
    "Acceptance rule",
    "Acceptance rubric SHA-256",
    "Deadline rule",
    "Deadline policy SHA-256",
    "Resource and safety constraints",
    "Safety/resource policy SHA-256",
    "Attributable cost ledger",
    "Cost rate card SHA-256",
    "Environment snapshot SHA-256",
    "Model/toolchain manifest SHA-256",
    "Matched-block source records",
    "Minimum worthwhile cost improvement",
    "Acceptance non-inferiority margin",
    "Deadline non-inferiority margin",
    "Verifier maximum false-accept upper 95%",
    "Verifier maximum false-reject upper 95%",
    "Lab 09 scenario configuration",
    "Analysis block and pairing unit",
    "Sample size and stopping rule",
    "Planned independent matched-block count",
    "Bootstrap method and seed",
    "Reversal condition",
    "Data retention and deletion",
    "Workbench preregistration SHA-256",
)

# Human handoff only: these pointers route each blank to a source of truth; they
# never claim that an approval exists or can be inferred from repository state.
FIELD_GUIDANCE = {
    "Decision owner and approver": ("Decision owner", "Name the person who owns the adoption/stop decision and their approving role."),
    "Policy owner": ("Policy owner", "Name the person who can reproduce and freeze the incumbent, serving planner, and AetherStack configurations."),
    "Data steward and reviewer(s)": ("Data steward", "Name the steward and reviewers authorized for the approved sources and human acceptance rubric."),
    "Data rights and access authorization": ("Decision owner + data steward", "Cite explicit approval for each source, permitted use, held-out access, reviewer access, retention, and deletion. Do not infer rights from public availability."),
    "Trial ID and registration timestamp": ("Trial coordinator", "Assign a unique trial ID and record the UTC time when the frozen registration is approved."),
    "Workload and task population": ("Decision owner + data steward", "Specify source, inclusion/exclusion rules, repository set, and time period from the approved workload definition."),
    "Workload definition SHA-256": ("Trial analyst", "Pin the exact workload definition source and enter its SHA-256 before freezing the protocol."),
    "Eligible task manifest SHA-256": ("Data steward + custodian", "Pin the exact eligible task manifest after checking its denominator and enter its SHA-256 before freezing."),
    "Held-out split manifest SHA-256": ("Data steward + custodian", "Pin the held-out split manifest and enter its SHA-256 before freezing; keep task identities private."),
    "Eligible task count": ("Data steward + custodian", "Freeze the denominator before execution, including eligible tasks that produce no attempt."),
    "Held-out split and custodian": ("Data steward", "Identify the held-out split, access controls, and named custodian who withholds labels until decision freeze."),
    "Repository/environment snapshot": ("Policy owner", "Record immutable repository revisions and environment/image digests for every task."),
    "Model, harness, tools, and policy versions": ("Policy owner", "Record immutable model, harness, tool, and policy versions plus configuration hashes."),
    "Three arm policy configurations": ("Policy owner", "Pin source references and SHA-256 values for incumbent, serving planner, and AetherStack. For preregistration v4, include each policy ID and version."),
    "Three-arm configuration manifest SHA-256": ("Workbench freezer", "Export the three-arm preregistration; the freeze command computes and inserts this digest."),
    "Acceptance rule": ("Decision owner + reviewers", "Freeze automated checks, human rubric, required reviewers, and disagreement handling."),
    "Acceptance rubric SHA-256": ("Trial analyst", "Pin the exact acceptance rubric JSON and enter its SHA-256 before freezing."),
    "Deadline rule": ("Decision owner", "Define the clock start, per-task deadline, and treatment of abandoned or late tasks."),
    "Deadline policy SHA-256": ("Trial analyst", "Pin the exact deadline policy JSON and enter its SHA-256 before freezing."),
    "Resource and safety constraints": ("Decision owner + policy owner", "Set common resource limits, allowed tools, and stop conditions for all three arms."),
    "Safety/resource policy SHA-256": ("Trial analyst", "Pin the safety and resource policy JSON and enter its SHA-256 before freezing."),
    "Attributable cost ledger": ("Policy owner + cost owners", "Pin task/attempt ledger and rate sources; define inference, tool, evaluation, review, infrastructure, other costs, allocations, and exclusions."),
    "Cost rate card SHA-256": ("Cost owner", "Pin the source-backed USD rate card and enter its SHA-256 before freezing."),
    "Environment snapshot SHA-256": ("Policy owner", "Pin the immutable environment component revisions and enter the snapshot SHA-256 before freezing."),
    "Model/toolchain manifest SHA-256": ("Policy owner", "Pin model, harness, and tool artifact versions and enter the manifest SHA-256 before freezing."),
    "Minimum worthwhile cost improvement": ("Decision owner", "Set the minimum cost improvement before seeing held-out outcomes."),
    "Acceptance non-inferiority margin": ("Decision owner + reviewers", "Set the acceptable acceptance-rate margin before held-out outcomes."),
    "Deadline non-inferiority margin": ("Decision owner", "Set the acceptable on-time-rate margin before held-out outcomes."),
    "Verifier maximum false-accept upper 95%": ("Decision owner + trial analyst", "Set a numeric upper confidence bound or explicitly record not registered. The result stays advisory until an independent operator approves the threshold."),
    "Verifier maximum false-reject upper 95%": ("Decision owner + trial analyst", "Set a numeric upper confidence bound or explicitly record not registered. The result stays advisory until an independent operator approves the threshold."),
    "Lab 09 scenario configuration": ("Workbench freezer", "Schema v6 binds the six explicitly selected Lab 09 values as canonical JSON. Enter them in the Workbench preregistration; do not copy illustrative defaults without an explicit operator choice."),
    "Analysis block and pairing unit": ("Trial analyst + decision owner", "Name the independent matched block and pairing unit, with its rationale."),
    "Matched-block source records": ("Trial analyst + data owner", "Pin the source JSON for every block; its JSON Pointer must resolve the block ID, eligible-task denominator, and all three policy metrics exactly."),
    "Sample size and stopping rule": ("Trial analyst + decision owner", "Use blinded variance information to freeze the fixed sample size, precision target, and stopping rule."),
    "Planned independent matched-block count": ("Workbench freezer", "Set the frozen preregistration block count; the freeze command inserts the matching value."),
    "Bootstrap method and seed": ("Trial analyst", "Freeze the block resampling method, resample count, undefined-denominator handling, and seed."),
    "Reversal condition": ("Decision owner", "State the exact observed result that restores the incumbent or changes the operator choice."),
    "Data retention and deletion": ("Data steward", "List retained fields, authorized access, retention period, and deletion process from the approved data plan."),
    "Workbench preregistration SHA-256": ("Workbench freezer", "Export the approved preregistration JSON; the freeze command computes and inserts its canonical digest."),
}
PLACEHOLDER = re.compile(
    r"^(?:\[[^\]]+\]|(?:TODO|TBD|TBA|PLACEHOLDER|PENDING)\b.*)$",
    re.IGNORECASE,
)


def _read_protocol_bytes(path: Path) -> bytes:
    try:
        _, _, raw = hash_file_no_follow(path, max_bytes=MAX_PROTOCOL_BYTES, collect_bytes=True)
    except (OSError, ValueError) as exc:
        if "exceeds the" in str(exc):
            raise ValueError(f"protocol exceeds the {MAX_PROTOCOL_BYTES}-byte limit") from exc
        raise ValueError(f"protocol cannot be read safely: {exc}") from exc
    if raw is None:
        raise ValueError("protocol could not be read")
    return raw


def _inspect_protocol_bytes(path: Path, raw: bytes) -> dict:
    text = raw.decode("utf-8")
    lines = text.splitlines()
    header_index = next(
        (
            index
            for index, line in enumerate(lines)
            if line.strip().lower().startswith("| field | required value |")
        ),
        None,
    )
    if header_index is None:
        raise ValueError("protocol is missing the '| Field | Required value |' table")

    fields: list[dict[str, str]] = []
    for line in lines[header_index + 1 :]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            if fields:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 2 or set(cells[0]) <= {"-", ":"}:
            continue
        name, value = cells[0], cells[1]
        if not name:
            continue
        fields.append({"field": name, "value": value})

    if not fields:
        raise ValueError("protocol preregistration table contains no fields")
    names = [row["field"] for row in fields]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    missing_required = [name for name in REQUIRED_FIELDS if name not in names]
    missing = []
    for row in fields:
        value = row["value"].strip().strip("`").strip()
        explicit_unregistered_verifier_limit = (
            row["field"] in {
                "Verifier maximum false-accept upper 95%",
                "Verifier maximum false-reject upper 95%",
                "Lab 09 scenario configuration",
            }
            and value.lower() == "[not registered]"
        )
        if not value or (PLACEHOLDER.fullmatch(value) and not explicit_unregistered_verifier_limit):
            missing.append(row["field"])
    action_fields = set(missing) | set(missing_required)
    next_actions = [
        {
            "field": name,
            "owner": FIELD_GUIDANCE[name][0],
            "owners": [owner.strip().title() for owner in FIELD_GUIDANCE[name][0].split("+")],
            "guidance": FIELD_GUIDANCE[name][1],
            "status": "definition_missing" if name in missing_required else "value_missing",
        }
        for name in REQUIRED_FIELDS if name in action_fields
    ]
    actions_by_owner: dict[str, list[dict[str, str]]] = {}
    for action in next_actions:
        for owner in action["owners"]:
            actions_by_owner.setdefault(owner, []).append({
                "field": action["field"],
                "guidance": action["guidance"],
                "status": action["status"],
            })
    try:
        protocol_label = path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        protocol_label = path.name
    return {
        "schema": "aetherstack.matched-trial-readiness/1",
        "protocol": protocol_label,
        "protocol_sha256": hashlib.sha256(raw).hexdigest(),
        "required_field_count": len(REQUIRED_FIELDS),
        "expected_required_field_count": len(REQUIRED_FIELDS),
        "completed_field_count": sum(
            1 for name in REQUIRED_FIELDS if name in names and name not in missing
        ),
        "missing_or_placeholder_fields": missing,
        "missing_required_fields": missing_required,
        "next_actions": next_actions,
        "actions_by_owner": actions_by_owner,
        "duplicate_fields": duplicates,
        "registration_fields_complete": not missing and not duplicates and not missing_required,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "status": (
            "fields_complete_review_required"
            if not missing and not duplicates and not missing_required
            else "incomplete"
        ),
    }


def inspect_protocol(path: Path) -> dict:
    """Return a syntactic readiness report for the required-value Markdown table."""
    return _inspect_protocol_bytes(path, _read_protocol_bytes(path))


def _write_registration_file(directory_fd: int, name: str, content: bytes) -> None:
    descriptor = os.open(
        name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o600, dir_fd=directory_fd,
    )
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def freeze_protocol(path: Path, output_dir: Path, *, tenant_id: str,
                    workbench_preregistration_json: Path) -> dict:
    """Freeze a syntactically complete protocol by content hash, without granting approval."""
    source_bytes = _read_protocol_bytes(path)
    report = _inspect_protocol_bytes(path, source_bytes)
    freezer_placeholders = set(report["missing_or_placeholder_fields"])
    allowed_freezer_placeholder = (
        "Workbench preregistration SHA-256" in freezer_placeholders
        and "Planned independent matched-block count" in freezer_placeholders
        and freezer_placeholders <= {
            "Workbench preregistration SHA-256", "Planned independent matched-block count",
            "Three-arm configuration manifest SHA-256",
            "Lab 09 scenario configuration",
        }
        and not report["missing_required_fields"]
        and not report["duplicate_fields"]
    )
    if not report["registration_fields_complete"] and not allowed_freezer_placeholder:
        raise ValueError("cannot freeze protocol with incomplete or duplicate registration fields")
    source_digest = hashlib.sha256(source_bytes).hexdigest()
    if not tenant_id or tenant_id != tenant_id.strip() or "\x00" in tenant_id:
        raise ValueError("tenant_id must be a non-empty stable identifier")
    try:
        _, _, preregistration_raw = hash_file_no_follow(
            Path(workbench_preregistration_json), max_bytes=MAX_PREREGISTRATION_BYTES, collect_bytes=True,
        )
        if preregistration_raw is None:
            raise ValueError("preregistration JSON could not be read")
        preregistration_value = decode_unique_json(preregistration_raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Workbench preregistration JSON is missing, invalid, or oversized: {exc}") from exc
    # Validate the parsed root and schema before reading any fields from it.
    preregistration_bytes = canonical_preregistration_bytes(preregistration_value)
    preregistration_value = decode_unique_json(preregistration_bytes.decode("utf-8"))
    preregistration_digest = hashlib.sha256(preregistration_bytes).hexdigest()
    raw = source_bytes
    if preregistration_value.get("planned_matched_block_count") is not None:
        raw = embed_workbench_planned_block_count(raw, preregistration_value["planned_matched_block_count"])
    if preregistration_value.get("schema_version") >= 3:
        config_digest = policy_configuration_manifest_sha256(preregistration_value["policy_configurations"])
        raw = embed_policy_configuration_manifest_digest(raw, config_digest)
    raw = embed_lab09_scenario_configuration(raw, preregistration_value)
    raw = embed_workbench_preregistration_digest(raw, preregistration_digest)
    validate_protocol_gate_consistency(raw, preregistration_value)
    digest = hashlib.sha256(raw).hexdigest()

    tenant_namespace = "tenant-" + hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
    root = Path(output_dir) / tenant_namespace
    prepare_private_directory(root)
    target = root / digest

    manifest = {
        "schema": "aetherstack.frozen-trial-registration/1",
        "source_protocol": report["protocol"],
        "source_protocol_sha256": source_digest,
        "protocol_sha256": digest,
        "tenant_namespace": tenant_namespace,
        "workbench_preregistration_sha256": preregistration_digest,
        "frozen_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "registration_fields_complete": True,
        "data_rights_verified": False,
        "execution_authorized": False,
    }
    root_fd = open_private_directory(root)
    target_fd = None
    created_target = False
    try:
        try:
            entry = os.stat(digest, dir_fd=root_fd, follow_symlinks=False)
        except FileNotFoundError:
            entry = None
        if entry is not None:
            if not stat.S_ISDIR(entry.st_mode):
                raise ValueError(f"existing content-addressed registration is unsafe: {target}")
            try:
                verify_frozen_trial_registration(
                    output_dir, digest, tenant_namespace,
                    expected_preregistration=preregistration_value,
                )
            except ValueError as exc:
                raise ValueError(f"existing content-addressed registration is unsafe: {target}: {exc}") from exc
            return {"registration_dir": str(target), "protocol_sha256": digest, "created": False}

        os.mkdir(digest, 0o700, dir_fd=root_fd)
        created_target = True
        target_fd = os.open(digest, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
        os.fchmod(target_fd, 0o700)
        for name, content in (
            ("protocol.md", raw),
            ("workbench-preregistration.json", preregistration_bytes),
            ("manifest.json", (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")),
        ):
            _write_registration_file(target_fd, name, content)
        os.fsync(target_fd)
        os.fsync(root_fd)
    except BaseException:
        if created_target and target_fd is not None:
            for name in ("protocol.md", "workbench-preregistration.json", "manifest.json"):
                try:
                    os.unlink(name, dir_fd=target_fd)
                except OSError:
                    pass
            os.close(target_fd)
            target_fd = None
            try:
                os.rmdir(digest, dir_fd=root_fd)
            except OSError:
                pass
        elif created_target:
            try:
                os.rmdir(digest, dir_fd=root_fd)
            except OSError:
                pass
        raise
    finally:
        if target_fd is not None:
            os.close(target_fd)
        os.close(root_fd)
    return {"registration_dir": str(target), "protocol_sha256": digest, "created": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", nargs="?", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument(
        "--freeze-to", type=Path,
        help="freeze a complete protocol under a SHA-256 directory in this local directory",
    )
    parser.add_argument(
        "--tenant-id", help="place the frozen bundle under a SHA-256 namespace for this tenant ID",
    )
    parser.add_argument(
        "--workbench-preregistration-json", type=Path,
        help="exact preregistration JSON exported from the Workbench",
    )
    args = parser.parse_args()
    try:
        report = inspect_protocol(args.protocol)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"protocol check failed: {exc}", file=sys.stderr)
        return 2

    if args.tenant_id and not args.freeze_to:
        print("protocol freeze failed: --tenant-id requires --freeze-to", file=sys.stderr)
        return 2
    if args.freeze_to:
        if not args.tenant_id or not args.workbench_preregistration_json:
            print("protocol freeze failed: --freeze-to requires --tenant-id and --workbench-preregistration-json", file=sys.stderr)
            return 2
        try:
            frozen = freeze_protocol(
                args.protocol, args.freeze_to, tenant_id=args.tenant_id,
                workbench_preregistration_json=args.workbench_preregistration_json,
            )
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            print(f"protocol freeze failed: {exc}", file=sys.stderr)
            return 2
        report = inspect_protocol(Path(frozen["registration_dir"]) / "protocol.md")
        print(json.dumps({**report, **frozen}, indent=2, sort_keys=True))
        print("Data rights verified: no")
        print("Held-out execution authorized: no")
        return 0

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"Status: {report['status']} "
            f"({report['completed_field_count']}/{report['required_field_count']} fields complete)"
        )
        if report["missing_or_placeholder_fields"]:
            print("Incomplete fields:")
            for owner, actions in report["actions_by_owner"].items():
                print(f"\n{owner} ({len(actions)}):")
                for action in actions:
                    print(f"- {action['field']}: {action['guidance']}")
        if report["missing_required_fields"]:
            print("Missing required field definitions:")
            for name in report["missing_required_fields"]:
                print(f"- {name}")
        print("Data rights verified: no")
        print("Held-out execution authorized: no")
        print(f"Protocol SHA-256: {report['protocol_sha256']}")
    return 0 if report["registration_fields_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
