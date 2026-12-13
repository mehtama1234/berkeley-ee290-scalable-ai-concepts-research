"""Tests for AetherStack Plane 1-5 Observability Pack and offline validator."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate_observability_pack as obs_val  # noqa: E402


def _load_real_dashboard() -> dict:
    path = REPO_ROOT / obs_val.DEFAULT_DASHBOARD_REL
    return json.loads(path.read_text(encoding="utf-8"))


def _load_real_alerts_docs() -> list[dict]:
    path = REPO_ROOT / obs_val.DEFAULT_ALERTS_REL
    return obs_val.load_yaml_documents(path.read_text(encoding="utf-8"))


def test_real_observability_pack_passes_validator() -> None:
    report = obs_val.validate_all(REPO_ROOT)
    assert report["ok"] is True, report["errors"]
    assert report["error_count"] == 0
    assert report["panel_count"] >= 8
    assert report["alert_count"] >= 6
    assert report["rule_group_count"] >= 1


def test_real_observability_pack_cli_exits_zero() -> None:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "validate_observability_pack.py")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["panel_count"] >= 8
    assert payload["alert_count"] >= 6


def test_real_dashboard_references_verified_repo_metrics() -> None:
    dashboard = _load_real_dashboard()
    assert "authorization" in dashboard["description"].lower()
    all_exprs = "\n".join(
        target["expr"]
        for panel in dashboard["panels"]
        for target in panel["targets"]
    )
    for expected_metric in (
        "aetherstack_router_ttft_ms_sum",
        "aetherstack_router_prefix_hits_total",
        "aetherstack_flywheel_rlvr_leases_deferred_total",
        "vllm:gpu_cache_usage_perc",
        "sglang:token_usage",
        "aetherstack_guardrails_blocks_total",
        "aetherstack_guardrails_latency_us_avg",
        "aetherstack_router_chat_rejected_total",
    ):
        assert expected_metric in all_exprs, f"Missing expected metric {expected_metric}"


def test_negative_duplicate_panel_id_rejected() -> None:
    dashboard = copy.deepcopy(_load_real_dashboard())
    dashboard["panels"][1]["id"] = dashboard["panels"][0]["id"]
    errors, _ = obs_val.validate_grafana_dashboard_data(dashboard, label="synthetic-dashboard.json")
    assert any("duplicate panel id" in err for err in errors), errors


def test_negative_empty_promql_expr_rejected() -> None:
    dashboard = copy.deepcopy(_load_real_dashboard())
    dashboard["panels"][0]["targets"][0]["expr"] = "   "
    errors, _ = obs_val.validate_grafana_dashboard_data(dashboard, label="synthetic-dashboard.json")
    assert any("empty or missing PromQL 'expr'" in err for err in errors), errors


def test_negative_old_schema_version_and_few_panels_rejected() -> None:
    dashboard = copy.deepcopy(_load_real_dashboard())
    dashboard["schemaVersion"] = 30
    dashboard["panels"] = dashboard["panels"][:3]
    errors, _ = obs_val.validate_grafana_dashboard_data(dashboard, label="synthetic-dashboard.json")
    assert any("schemaVersion" in err for err in errors), errors
    assert any("at least 8 panels" in err for err in errors), errors


def test_negative_missing_annotations_summary_rejected() -> None:
    docs = copy.deepcopy(_load_real_alerts_docs())
    del docs[0]["spec"]["groups"][0]["rules"][0]["annotations"]["summary"]
    errors, _, _ = obs_val.validate_prometheus_rules_data(docs, label="synthetic-alerts.yaml")
    assert any("annotations.summary" in err for err in errors), errors


def test_negative_invalid_severity_rejected() -> None:
    docs = copy.deepcopy(_load_real_alerts_docs())
    docs[0]["spec"]["groups"][0]["rules"][0]["labels"]["severity"] = "urgent"
    errors, _, _ = obs_val.validate_prometheus_rules_data(docs, label="synthetic-alerts.yaml")
    assert any("labels.severity" in err for err in errors), errors


def test_negative_wrong_kind_rejected() -> None:
    docs = copy.deepcopy(_load_real_alerts_docs())
    docs[0]["kind"] = "ConfigMap"
    errors, _, _ = obs_val.validate_prometheus_rules_data(docs, label="synthetic-alerts.yaml")
    assert any("kind must be 'PrometheusRule'" in err for err in errors), errors


def test_negative_empty_alert_expr_and_too_few_alerts_rejected() -> None:
    docs = copy.deepcopy(_load_real_alerts_docs())
    docs[0]["spec"]["groups"] = [docs[0]["spec"]["groups"][0]]
    docs[0]["spec"]["groups"][0]["rules"][0]["expr"] = ""
    errors, _, _ = obs_val.validate_prometheus_rules_data(docs, label="synthetic-alerts.yaml")
    assert any("missing non-empty PromQL 'expr'" in err for err in errors), errors
    assert any("at least 6 SLO alerts" in err for err in errors), errors
