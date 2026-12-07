#!/usr/bin/env python3
"""Read-only diagnostics for federated evidence record and adapter receipt exports."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app/backend"))

from federated_report import MAX_FEDERATED_DIRECTORY_ENTRIES, build_federated_report  # noqa: E402
from services.common.private_files import hash_file_no_follow, open_private_directory  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402

_ERROR_STATUSES = {
    "unsafe_or_invalid_record_entry",
    "invalid_record",
    "invalid_adapter_sidecar",
    "unsafe_orphan_adapter_sidecar",
}
_WARNING_STATUSES = {"missing_adapter_sidecar", "orphan_adapter_sidecar"}
_ALLOWED_ISSUES = {"errors": 0, "warnings": 0}
_STATUS_SCHEMA = "aetherstack.federated-export-status/1"
_MAX_BASELINE_BYTES = 16 * 1024


def diagnose_federated_exports(*, repository_root: Path, records_dir: Path) -> dict:
    """Report incomplete, malformed, and orphan adapter exports without changing files."""
    root = Path(repository_root).resolve()
    records_dir = Path(records_dir)
    records_dir = records_dir if records_dir.is_absolute() else root / records_dir
    records_dir = Path(os.path.abspath(records_dir))
    try:
        records_dir.relative_to(root / "data/exports/federated-evidence")
    except ValueError:
        raise ValueError("federated record scan must stay under data/exports/federated-evidence") from None

    directory_fd = open_private_directory(records_dir)
    try:
        pinned = os.fstat(directory_fd)

        def assert_path_still_pinned() -> None:
            current = os.stat(records_dir, follow_symlinks=False)
            if not stat.S_ISDIR(current.st_mode) or (current.st_dev, current.st_ino) != (pinned.st_dev, pinned.st_ino):
                raise ValueError("federated export directory changed during diagnosis")

        assert_path_still_pinned()
        report = build_federated_report(repository_root=root, records_dir=records_dir)
        assert_path_still_pinned()
        names = os.listdir(directory_fd)
        if len(names) > MAX_FEDERATED_DIRECTORY_ENTRIES:
            raise ValueError("federated export directory exceeds the entry limit")
        entry_types = {
            name: os.stat(name, dir_fd=directory_fd, follow_symlinks=False).st_mode
            for name in names
        }
    finally:
        os.close(directory_fd)

    rows_by_name = {Path(row["file"]).name: row for row in report["records"] if row.get("file")}
    diagnostics = []
    for name, row in sorted(rows_by_name.items()):
        mode = entry_types.get(name)
        if mode is None or not stat.S_ISREG(mode):
            diagnostics.append({"file": name, "status": "unsafe_or_invalid_record_entry"})
        elif row.get("status") == "invalid":
            diagnostics.append({"file": name, "status": "invalid_record"})
        elif row.get("adapter_lineage_status") == "missing":
            diagnostics.append({"file": name, "status": "missing_adapter_sidecar"})
        elif row.get("adapter_lineage_status") == "invalid_lineage_receipt":
            diagnostics.append({"file": name, "status": "invalid_adapter_sidecar"})

    sidecar_suffix = ".adapter-provenance.json"
    for name, mode in sorted(entry_types.items()):
        if not name.endswith(sidecar_suffix):
            continue
        record_name = name.removesuffix(sidecar_suffix) + ".json"
        if record_name not in entry_types:
            diagnostics.append({
                "file": name,
                "status": "orphan_adapter_sidecar" if stat.S_ISREG(mode) else "unsafe_orphan_adapter_sidecar",
            })

    diagnostics.sort(key=lambda item: (item["file"], item["status"]))
    for item in diagnostics:
        if item["status"] in _ERROR_STATUSES:
            item["severity"] = "error"
        elif item["status"] in _WARNING_STATUSES:
            item["severity"] = "warning"
        else:
            item["severity"] = "error"
    error_count = sum(item["severity"] == "error" for item in diagnostics)
    warning_count = sum(item["severity"] == "warning" for item in diagnostics)
    alert_triggered = error_count > _ALLOWED_ISSUES["errors"] or warning_count > _ALLOWED_ISSUES["warnings"]
    aggregate_status = {
        "schema": _STATUS_SCHEMA,
        "record_count": len(report["records"]),
        "diagnostic_count": len(diagnostics),
        "error_count": error_count,
        "warning_count": warning_count,
        "allowed_issues": dict(_ALLOWED_ISSUES),
        "alert_triggered": alert_triggered,
    }
    aggregate_status_sha256 = hashlib.sha256(
        json.dumps(aggregate_status, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "schema": "aetherstack.federated-export-diagnostics/1",
        "records_dir": records_dir.relative_to(root).as_posix(),
        "record_count": len(report["records"]),
        "diagnostic_count": len(diagnostics),
        "error_count": error_count,
        "warning_count": warning_count,
        "allowed_issues": dict(_ALLOWED_ISSUES),
        "alert_triggered": alert_triggered,
        "aggregate_status_sha256": aggregate_status_sha256,
        "diagnostics": diagnostics,
        "claims_allowed_true_count": report["summary"]["claims_allowed_true_count"],
        "decision_review_eligible_count": report["summary"]["decision_review_eligible_count"],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "read_only": True,
    }


def aggregate_status_snapshot(diagnostic: dict) -> dict:
    """Return only non-identifying counts and policy state for optional local comparison."""
    return {
        "schema": _STATUS_SCHEMA,
        "record_count": diagnostic["record_count"],
        "diagnostic_count": diagnostic["diagnostic_count"],
        "error_count": diagnostic["error_count"],
        "warning_count": diagnostic["warning_count"],
        "allowed_issues": diagnostic["allowed_issues"],
        "alert_triggered": diagnostic["alert_triggered"],
        "aggregate_status_sha256": diagnostic["aggregate_status_sha256"],
    }


def read_aggregate_baseline(path: Path) -> dict:
    """Read and validate a small, no-follow aggregate status snapshot."""
    _, _, raw = hash_file_no_follow(path, max_bytes=_MAX_BASELINE_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("aggregate baseline could not be read")
    baseline = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(baseline, dict) or baseline.get("schema") != _STATUS_SCHEMA:
        raise ValueError("aggregate baseline schema is unsupported")
    expected_fields = {
        "schema", "record_count", "diagnostic_count", "error_count", "warning_count",
        "allowed_issues", "alert_triggered", "aggregate_status_sha256",
    }
    if set(baseline) != expected_fields:
        raise ValueError("aggregate baseline must contain only approved status fields")
    integer_fields = ("record_count", "diagnostic_count", "error_count", "warning_count")
    if any(type(baseline.get(key)) is not int or baseline[key] < 0 for key in integer_fields):
        raise ValueError("aggregate baseline counts are invalid")
    allowed = baseline.get("allowed_issues")
    if allowed != _ALLOWED_ISSUES or type(baseline.get("alert_triggered")) is not bool:
        raise ValueError("aggregate baseline alert policy is invalid")
    content = {key: baseline[key] for key in (
        "schema", "record_count", "diagnostic_count", "error_count", "warning_count",
        "allowed_issues", "alert_triggered",
    )}
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    if baseline.get("aggregate_status_sha256") != digest:
        raise ValueError("aggregate baseline digest does not match its counts")
    if baseline["diagnostic_count"] != baseline["error_count"] + baseline["warning_count"]:
        raise ValueError("aggregate baseline diagnostic counts do not reconcile")
    expected_alert = baseline["error_count"] > _ALLOWED_ISSUES["errors"] or baseline["warning_count"] > _ALLOWED_ISSUES["warnings"]
    if baseline["alert_triggered"] != expected_alert:
        raise ValueError("aggregate baseline alert does not match its counts")
    return content | {"aggregate_status_sha256": digest}


def compare_aggregate_status(current: dict, baseline: dict) -> dict:
    """Describe aggregate count movement; this is a trend hint, not a workload quality claim."""
    error_delta = current["error_count"] - baseline["error_count"]
    warning_delta = current["warning_count"] - baseline["warning_count"]
    if error_delta <= 0 and warning_delta <= 0 and (error_delta < 0 or warning_delta < 0):
        direction = "improved"
    elif error_delta >= 0 and warning_delta >= 0 and (error_delta > 0 or warning_delta > 0):
        direction = "worsened"
    elif error_delta != 0 or warning_delta != 0:
        direction = "mixed"
    else:
        direction = "unchanged"
    return {
        "direction": direction,
        "record_count_change": current["record_count"] - baseline["record_count"],
        "error_count_change": error_delta,
        "warning_count_change": warning_delta,
        "alert_cleared": baseline["alert_triggered"] and not current["alert_triggered"],
        "baseline_aggregate_status_sha256": baseline["aggregate_status_sha256"],
        "current_aggregate_status_sha256": current["aggregate_status_sha256"],
        "interpretation_limit": "Counts describe export structure only; they do not measure workload evidence quality or decision correctness.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--records-dir", type=Path,
        default=ROOT / "data/exports/federated-evidence",
        help="federated export directory under data/exports/federated-evidence",
    )
    parser.add_argument("--status-only", action="store_true", help="print only the non-identifying aggregate status")
    parser.add_argument("--compare-to", type=Path, help="compare counts with a saved status-only snapshot")
    args = parser.parse_args()
    if args.status_only and args.compare_to:
        parser.error("--status-only cannot be combined with --compare-to")
    try:
        result = diagnose_federated_exports(repository_root=ROOT, records_dir=args.records_dir)
        current_status = aggregate_status_snapshot(result)
        if args.compare_to:
            baseline = read_aggregate_baseline(args.compare_to)
            output = {"current": current_status, "trend": compare_aggregate_status(current_status, baseline)}
        elif args.status_only:
            output = current_status
        else:
            output = result
    except (OSError, ValueError) as exc:
        print(f"federated export diagnosis failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2, sort_keys=True))
    return 1 if result["alert_triggered"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
