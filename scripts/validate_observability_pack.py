#!/usr/bin/env python3
"""Deterministic offline validator for AetherStack Plane 1-5 Observability Pack.

Validates:
  1. deploy/observability/grafana-aetherstack-dashboard.json:
     - Valid JSON object with schemaVersion >= 38, non-empty uid/title/description/tags
     - At least 8 panels with unique positive integer IDs, valid gridPos, and
       non-empty PromQL targets[].expr expressions
  2. deploy/observability/prometheus-alerts.yaml:
     - Valid Kubernetes monitoring.coreos.com/v1 PrometheusRule manifest
     - metadata.name == "aetherstack-slo-alerts", metadata.namespace == "aetherstack"
     - At least 6 unique SLO alerts across spec.groups
     - Every alert has non-empty alert, expr, for, labels.severity in {warning, critical},
       annotations.summary, and annotations.description

Works with pure Python 3.12 stdlib (uses PyYAML when installed, otherwise falls
back to the deterministic stdlib YAML subset parser).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

try:
    import yaml  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - stdlib fallback path
    yaml = None

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_DASHBOARD_REL = "deploy/observability/grafana-aetherstack-dashboard.json"
DEFAULT_ALERTS_REL = "deploy/observability/prometheus-alerts.yaml"

MIN_SCHEMA_VERSION = 38
MIN_PANEL_COUNT = 8
MIN_ALERT_COUNT = 6
ALLOWED_SEVERITIES = frozenset({"warning", "critical"})
EXPECTED_DASHBOARD_UID = "aetherstack-planes-1-5"
EXPECTED_PROM_API_VERSION = "monitoring.coreos.com/v1"
EXPECTED_PROM_KIND = "PrometheusRule"
EXPECTED_PROM_NAME = "aetherstack-slo-alerts"
EXPECTED_PROM_NAMESPACE = "aetherstack"


# ---------------------------------------------------------------------------
# Minimal deterministic YAML subset parser (stdlib fallback when PyYAML absent)
# ---------------------------------------------------------------------------


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def _parse_scalar(raw: str) -> Any:
    text = raw.strip()
    if text == "":
        return None
    if text.startswith("[") and text.endswith("]"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            inner = text[1:-1].strip()
            if not inner:
                return []
            return [_parse_scalar(part) for part in inner.split(",")]
    if text.startswith("{") and text.endswith("}"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith("'") and text.endswith("'")
    ):
        if text[0] == '"':
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text[1:-1]
        return text[1:-1]
    lower = text.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if lower in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _split_key_value(text: str) -> tuple[str, str] | None:
    in_single = False
    in_double = False
    for idx, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(text) or text[idx + 1].isspace():
                key = text[:idx].strip().strip('"').strip("'")
                val = text[idx + 1 :].strip()
                return key, val
    return None


def _tokenize_yaml_doc(doc_text: str) -> list[tuple[int, str]]:
    tokens: list[tuple[int, str]] = []
    for raw_line in doc_text.splitlines():
        cleaned = _strip_yaml_comment(raw_line).rstrip()
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((indent, cleaned.lstrip(" ")))
    return tokens


def _parse_block(tokens: list[tuple[int, str]], idx: int, indent: int) -> tuple[Any, int]:
    if idx >= len(tokens):
        return None, idx
    cur_indent, cur_text = tokens[idx]
    if cur_indent < indent:
        return None, idx
    if cur_text == "-" or cur_text.startswith("- "):
        return _parse_list(tokens, idx, cur_indent)
    return _parse_dict(tokens, idx, cur_indent)


def _parse_list(tokens: list[tuple[int, str]], idx: int, list_indent: int) -> tuple[list[Any], int]:
    items: list[Any] = []
    while idx < len(tokens):
        cur_indent, cur_text = tokens[idx]
        if cur_indent != list_indent:
            break
        if not (cur_text == "-" or cur_text.startswith("- ")):
            break
        rest = cur_text[1:].strip() if len(cur_text) > 1 else ""
        idx += 1
        if not rest:
            if idx < len(tokens) and tokens[idx][0] > list_indent:
                child, idx = _parse_block(tokens, idx, tokens[idx][0])
                items.append(child)
            else:
                items.append(None)
            continue

        kv = _split_key_value(rest)
        if kv is not None:
            key, val_raw = kv
            entry: dict[str, Any] = {}
            item_indent = list_indent + 2
            if val_raw:
                entry[key] = _parse_scalar(val_raw)
            elif idx < len(tokens) and tokens[idx][0] > item_indent:
                child, idx = _parse_block(tokens, idx, tokens[idx][0])
                entry[key] = child
            else:
                entry[key] = None
            while idx < len(tokens) and tokens[idx][0] >= item_indent:
                sub_indent, sub_text = tokens[idx]
                if sub_indent != item_indent:
                    break
                sub_kv = _split_key_value(sub_text)
                if sub_kv is None:
                    break
                sub_key, sub_val_raw = sub_kv
                idx += 1
                if sub_val_raw:
                    entry[sub_key] = _parse_scalar(sub_val_raw)
                elif idx < len(tokens) and tokens[idx][0] > item_indent:
                    child, idx = _parse_block(tokens, idx, tokens[idx][0])
                    entry[sub_key] = child
                else:
                    entry[sub_key] = None
            items.append(entry)
        else:
            items.append(_parse_scalar(rest))
    return items, idx


def _parse_dict(tokens: list[tuple[int, str]], idx: int, dict_indent: int) -> tuple[dict[str, Any], int]:
    mapping: dict[str, Any] = {}
    while idx < len(tokens):
        cur_indent, cur_text = tokens[idx]
        if cur_indent != dict_indent:
            break
        if cur_text == "-" or cur_text.startswith("- "):
            break
        kv = _split_key_value(cur_text)
        if kv is None:
            idx += 1
            continue
        key, val_raw = kv
        idx += 1
        if val_raw:
            mapping[key] = _parse_scalar(val_raw)
        elif idx < len(tokens) and tokens[idx][0] > dict_indent:
            child, idx = _parse_block(tokens, idx, tokens[idx][0])
            mapping[key] = child
        elif (
            idx < len(tokens)
            and tokens[idx][0] == dict_indent
            and (tokens[idx][1] == "-" or tokens[idx][1].startswith("- "))
        ):
            child, idx = _parse_list(tokens, idx, dict_indent)
            mapping[key] = child
        else:
            mapping[key] = None
    return mapping, idx


def load_yaml_documents(text: str) -> list[Any]:
    """Load one or more YAML documents using PyYAML if available, else stdlib fallback."""
    if yaml is not None:
        return [doc for doc in yaml.safe_load_all(text) if doc is not None]
    raw_docs = re.split(r"(?m)^---\s*$", text)
    docs: list[Any] = []
    for raw_doc in raw_docs:
        tokens = _tokenize_yaml_doc(raw_doc)
        if not tokens:
            continue
        parsed, _ = _parse_block(tokens, 0, tokens[0][0])
        if parsed is not None:
            docs.append(parsed)
    return docs


# ---------------------------------------------------------------------------
# Grafana Dashboard Validator
# ---------------------------------------------------------------------------


def validate_grafana_dashboard_data(data: Any, label: str = DEFAULT_DASHBOARD_REL) -> tuple[list[str], int]:
    """Validate parsed Grafana dashboard JSON object. Returns (errors, panel_count)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return [f"{label}: top-level JSON must be an object"], 0

    schema_version = data.get("schemaVersion")
    if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version < MIN_SCHEMA_VERSION:
        errors.append(
            f"{label}: schemaVersion must be an integer >= {MIN_SCHEMA_VERSION} (found {schema_version!r})"
        )

    uid = data.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        errors.append(f"{label}: missing non-empty string 'uid'")
    elif uid != EXPECTED_DASHBOARD_UID:
        errors.append(f"{label}: expected uid '{EXPECTED_DASHBOARD_UID}' (found {uid!r})")

    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append(f"{label}: missing non-empty string 'title'")

    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        errors.append(f"{label}: missing non-empty string 'description'")

    tags = data.get("tags")
    if not isinstance(tags, list) or not tags or not all(isinstance(t, str) and t.strip() for t in tags):
        errors.append(f"{label}: 'tags' must be a non-empty list of non-empty strings")

    panels = data.get("panels")
    if not isinstance(panels, list):
        errors.append(f"{label}: 'panels' must be a list")
        return errors, 0

    if len(panels) < MIN_PANEL_COUNT:
        errors.append(f"{label}: must define at least {MIN_PANEL_COUNT} panels (found {len(panels)})")

    seen_ids: set[int] = set()
    for idx, panel in enumerate(panels):
        p_label = f"{label}: panel[{idx}]"
        if not isinstance(panel, dict):
            errors.append(f"{p_label} must be an object")
            continue

        pid = panel.get("id")
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            errors.append(f"{p_label} must have a positive integer 'id' (found {pid!r})")
        elif pid in seen_ids:
            errors.append(f"{p_label} has duplicate panel id {pid}")
        else:
            seen_ids.add(pid)

        p_title = panel.get("title")
        if not isinstance(p_title, str) or not p_title.strip():
            errors.append(f"{p_label} missing non-empty 'title'")

        grid = panel.get("gridPos")
        if not isinstance(grid, dict):
            errors.append(f"{p_label} missing 'gridPos' object")
        else:
            for key in ("h", "w", "x", "y"):
                val = grid.get(key)
                if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                    errors.append(f"{p_label} gridPos.{key} must be a non-negative integer")
            if isinstance(grid.get("h"), int) and grid["h"] <= 0:
                errors.append(f"{p_label} gridPos.h must be > 0")
            if isinstance(grid.get("w"), int) and grid["w"] <= 0:
                errors.append(f"{p_label} gridPos.w must be > 0")

        targets = panel.get("targets")
        if not isinstance(targets, list) or not targets:
            errors.append(f"{p_label} must define a non-empty 'targets' list")
        else:
            for t_idx, target in enumerate(targets):
                if not isinstance(target, dict):
                    errors.append(f"{p_label} targets[{t_idx}] must be an object")
                    continue
                expr = target.get("expr")
                if not isinstance(expr, str) or not expr.strip():
                    errors.append(f"{p_label} targets[{t_idx}] has empty or missing PromQL 'expr'")

    return errors, len(panels)


def validate_grafana_dashboard(path: Path) -> tuple[list[str], int]:
    """Load and validate a Grafana dashboard JSON file."""
    label = str(path)
    if not path.is_file():
        return [f"{label}: dashboard file does not exist"], 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{label}: invalid JSON ({exc})"], 0
    return validate_grafana_dashboard_data(data, label=label)


# ---------------------------------------------------------------------------
# PrometheusRule Alerts Validator
# ---------------------------------------------------------------------------


def validate_prometheus_rules_data(
    docs: list[Any],
    label: str = DEFAULT_ALERTS_REL,
) -> tuple[list[str], int, int]:
    """Validate parsed PrometheusRule YAML documents. Returns (errors, group_count, alert_count)."""
    errors: list[str] = []
    if not docs or not isinstance(docs[0], dict):
        return [f"{label}: failed to parse top-level YAML mapping"], 0, 0

    doc = docs[0]
    api_version = doc.get("apiVersion")
    if api_version != EXPECTED_PROM_API_VERSION:
        errors.append(
            f"{label}: apiVersion must be '{EXPECTED_PROM_API_VERSION}' (found {api_version!r})"
        )

    kind = doc.get("kind")
    if kind != EXPECTED_PROM_KIND:
        errors.append(f"{label}: kind must be '{EXPECTED_PROM_KIND}' (found {kind!r})")

    metadata = doc.get("metadata")
    if not isinstance(metadata, dict):
        errors.append(f"{label}: missing 'metadata' mapping")
    else:
        if metadata.get("name") != EXPECTED_PROM_NAME:
            errors.append(
                f"{label}: metadata.name must be '{EXPECTED_PROM_NAME}' (found {metadata.get('name')!r})"
            )
        if metadata.get("namespace") != EXPECTED_PROM_NAMESPACE:
            errors.append(
                f"{label}: metadata.namespace must be '{EXPECTED_PROM_NAMESPACE}' (found {metadata.get('namespace')!r})"
            )

    spec = doc.get("spec")
    if not isinstance(spec, dict):
        errors.append(f"{label}: missing 'spec' mapping")
        return errors, 0, 0

    groups = spec.get("groups")
    if not isinstance(groups, list) or not groups:
        errors.append(f"{label}: spec.groups must be a non-empty list")
        return errors, 0, 0

    alert_count = 0
    seen_alerts: set[str] = set()
    for g_idx, group in enumerate(groups):
        g_label = f"{label}: spec.groups[{g_idx}]"
        if not isinstance(group, dict):
            errors.append(f"{g_label} must be a mapping")
            continue
        g_name = group.get("name")
        if not isinstance(g_name, str) or not g_name.strip():
            errors.append(f"{g_label} missing non-empty group 'name'")
        rules = group.get("rules")
        if not isinstance(rules, list) or not rules:
            errors.append(f"{g_label} must define a non-empty 'rules' list")
            continue

        for r_idx, rule in enumerate(rules):
            r_label = f"{g_label}.rules[{r_idx}]"
            if not isinstance(rule, dict):
                errors.append(f"{r_label} must be a mapping")
                continue

            alert_name = rule.get("alert")
            if not isinstance(alert_name, str) or not alert_name.strip():
                errors.append(f"{r_label} missing non-empty 'alert' name")
            else:
                alert_count += 1
                if alert_name in seen_alerts:
                    errors.append(f"{r_label} duplicates alert name '{alert_name}'")
                else:
                    seen_alerts.add(alert_name)

            expr = rule.get("expr")
            if not isinstance(expr, str) or not expr.strip():
                errors.append(f"{r_label} missing non-empty PromQL 'expr'")

            for_dur = rule.get("for")
            if not isinstance(for_dur, str) or not for_dur.strip():
                errors.append(f"{r_label} missing non-empty 'for' duration")

            labels = rule.get("labels")
            if not isinstance(labels, dict):
                errors.append(f"{r_label} missing 'labels' mapping")
            else:
                severity = labels.get("severity")
                if severity not in ALLOWED_SEVERITIES:
                    errors.append(
                        f"{r_label} labels.severity must be one of {sorted(ALLOWED_SEVERITIES)} (found {severity!r})"
                    )

            annotations = rule.get("annotations")
            if not isinstance(annotations, dict):
                errors.append(f"{r_label} missing 'annotations' mapping")
            else:
                summary = annotations.get("summary")
                if not isinstance(summary, str) or not summary.strip():
                    errors.append(f"{r_label} missing non-empty 'annotations.summary'")
                description = annotations.get("description")
                if not isinstance(description, str) or not description.strip():
                    errors.append(f"{r_label} missing non-empty 'annotations.description'")

    if alert_count < MIN_ALERT_COUNT:
        errors.append(
            f"{label}: must define at least {MIN_ALERT_COUNT} SLO alerts (found {alert_count})"
        )

    return errors, len(groups), alert_count


def validate_prometheus_rules(path: Path) -> tuple[list[str], int, int]:
    """Load and validate a PrometheusRule YAML file."""
    label = str(path)
    if not path.is_file():
        return [f"{label}: PrometheusRule file does not exist"], 0, 0
    text = path.read_text(encoding="utf-8")
    try:
        docs = load_yaml_documents(text)
    except Exception as exc:
        return [f"{label}: failed to parse YAML ({exc})"], 0, 0
    return validate_prometheus_rules_data(docs, label=label)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def validate_all(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Validate the full observability pack and return a structured JSON report."""
    dashboard_path = repo_root / DEFAULT_DASHBOARD_REL
    alerts_path = repo_root / DEFAULT_ALERTS_REL

    dash_errors, panel_count = validate_grafana_dashboard(dashboard_path)
    alert_errors, group_count, alert_count = validate_prometheus_rules(alerts_path)
    errors = dash_errors + alert_errors

    return {
        "ok": len(errors) == 0,
        "yaml_backend": "pyyaml" if yaml is not None else "stdlib_fallback",
        "checked_dashboard": DEFAULT_DASHBOARD_REL,
        "checked_alerts": DEFAULT_ALERTS_REL,
        "panel_count": panel_count,
        "rule_group_count": group_count,
        "alert_count": alert_count,
        "error_count": len(errors),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate AetherStack Plane 1-5 Grafana dashboard and PrometheusRule alerts."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root path (defaults to parent of scripts/).",
    )
    args = parser.parse_args(argv)
    report = validate_all(args.repo_root.resolve())
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
