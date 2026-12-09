#!/usr/bin/env python3
"""AetherStack Horizon 2->3 Autonomous Closed-Loop Flywheel Orchestrator.

Continuously closes all 3 Cross-Plane Flywheels across the live services:
  - Scrapes live Prometheus /metrics from Plane 4 (services/router-go) and Plane 5 (services/guardrails)
  - Pushes merged telemetry into ControlPlane (POST /api/v1/control-plane/ingest/prometheus)
  - Flywheel 2 (Serving -> RLVR): Automatically leases off-peak Plane 4 decode slots for Plane 3 RLVR
    rollouts ONLY when ControlPlane reports healthy/non-blocked serving & interactive queue == 0.
  - Flywheel 3 (Harness & Security Failures -> Verifiable RLVR Curriculum): Ingests failed harness/security
    traces, deduplicates by SHA-256, and appends verifiable mid-difficulty tasks into
    data/state/rlvr_curriculum_queue.jsonl.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from services.common.service_auth import SERVICE_TOKEN_HEADER
from services.common.private_files import (
    open_private_append, prepare_private_directory, prepare_private_file,
    read_private_file_no_follow,
)
from services.common.tenant_assertion import tenant_namespace

MAX_CURRICULUM_QUEUE_FILE_BYTES = 64 * 1024 * 1024
MAX_CURRICULUM_QUEUE_TOTAL_BYTES = 256 * 1024 * 1024


def _http_text(method: str, url: str, body: str | None = None, timeout: float = 4.0,
               service_token: str | None = None) -> tuple[int, str]:
    data = body.encode("utf-8") if body is not None else None
    headers = {"Content-Type": "text/plain; charset=utf-8"} if body is not None else {}
    if service_token:
        headers[SERVICE_TOKEN_HEADER] = service_token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8")


def _http_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 4.0,
               service_token: str | None = None) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    if service_token:
        headers[SERVICE_TOKEN_HEADER] = service_token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return exc.code, {"error": raw}


@dataclass
class FlywheelOrchestrator:
    router_url: str = "http://127.0.0.1:8090"
    guardrails_url: str = "http://127.0.0.1:8091"
    control_plane_url: str = "http://127.0.0.1:8000"
    curriculum_queue_path: Path = Path("data/state/rlvr_curriculum_queue.jsonl")
    router_service_token: str | None = None
    guardrails_service_token: str | None = None
    workbench_service_token: str | None = None
    cycles_completed: int = 0
    rlvr_leases_granted: int = 0
    rlvr_leases_deferred: int = 0
    curriculum_tasks_enqueued: int = 0
    _seen_hashes: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        team_mode = os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower() == "oidc_api"
        if not team_mode:
            prepare_private_file(self.curriculum_queue_path, create=False)
        queue_paths = [] if team_mode else [self.curriculum_queue_path]
        tenant_root = self.curriculum_queue_path.parent / "tenants"
        if tenant_root.is_dir() and not tenant_root.is_symlink():
            prepare_private_directory(tenant_root)
            queue_paths.extend(
                path for path in tenant_root.glob(f"*/{self.curriculum_queue_path.name}")
                if not path.is_symlink() and path.parent.is_dir() and not path.parent.is_symlink()
            )
        if len(queue_paths) > 10_001:
            raise ValueError("tenant curriculum queue discovery exceeds its 10,000-tenant limit")
        queue_bytes_read = 0
        for queue_path in queue_paths:
            if not queue_path.is_file():
                continue
            prepare_private_file(queue_path, create=False)
            remaining = MAX_CURRICULUM_QUEUE_TOTAL_BYTES - queue_bytes_read
            raw_queue = read_private_file_no_follow(
                queue_path, max_bytes=min(MAX_CURRICULUM_QUEUE_FILE_BYTES, remaining),
            )
            queue_bytes_read += len(raw_queue)
            for line in raw_queue.decode("utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                    if "task_sha256" in item:
                        self._seen_hashes.add(item["task_sha256"])
                except json.JSONDecodeError:
                    continue

    def enqueue_verifiable_failure(
        self,
        source_plane: str,
        category: str,
        prompt: str,
        verifier_check: str,
        observed_pass_rate: float,
        tenant_id: str | None = None,
    ) -> dict[str, Any]:
        """Flywheel 3: Convert a Plane 5 harness/security failure into a deduplicated Plane 3 RLVR task."""
        namespace = tenant_namespace(tenant_id) if tenant_id is not None else None
        canonical_record = {
            "source_plane": source_plane,
            "category": category,
            "prompt": prompt,
            "verifier_check": verifier_check,
        }
        if namespace:
            canonical_record["tenant_namespace"] = namespace
        canonical = json.dumps(canonical_record, sort_keys=True)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        in_curriculum_band = 0.20 <= observed_pass_rate <= 0.80
        if digest in self._seen_hashes:
            return {"enqueued": False, "reason": "duplicate_sha256", "task_sha256": digest}

        record = {
            "enqueued_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "task_sha256": digest,
            "source_plane": source_plane,
            "category": category,
            "prompt": prompt,
            "verifier_check": verifier_check,
            "observed_pass_rate": round(observed_pass_rate, 3),
            "priority": "high_mid_band" if in_curriculum_band else "deferred_extreme_difficulty",
        }
        if namespace:
            record["tenant_namespace"] = namespace
            tenant_root = prepare_private_directory(self.curriculum_queue_path.parent / "tenants")
            tenant_directory = prepare_private_directory(tenant_root / namespace)
            queue_path = tenant_directory / self.curriculum_queue_path.name
        else:
            queue_path = self.curriculum_queue_path
        with open_private_append(queue_path) as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._seen_hashes.add(digest)
        self.curriculum_tasks_enqueued += 1
        return {"enqueued": True, "priority": record["priority"], "task_sha256": digest}

    def run_cycle(
        self,
        extra_prometheus_lines: list[str] | None = None,
        interactive_queue_depth: int = 0,
        rlvr_batch_size: int = 8,
    ) -> dict[str, Any]:
        """Execute one live closed-loop scrape -> policy evaluate -> RLVR lease decision cycle."""
        _, router_prom = _http_text("GET", f"{self.router_url}/metrics", service_token=self.router_service_token)
        _, guard_prom = _http_text("GET", f"{self.guardrails_url}/metrics", service_token=self.guardrails_service_token)
        merged_prom = "\n".join([router_prom, guard_prom] + (extra_prometheus_lines or []))

        code, cp_text = _http_text(
            "POST",
            f"{self.control_plane_url}/api/v1/control-plane/ingest/prometheus",
            merged_prom,
            service_token=self.workbench_service_token,
        )
        if code != 200:
            raise RuntimeError(f"ControlPlane ingest failed ({code}): {cp_text}")
        cp_report = json.loads(cp_text)

        # Flywheel 2: Only lease Plane 4 decode capacity for Plane 3 RLVR when deploy gate is open
        # and interactive traffic is idle.
        rlvr_decision: dict[str, Any]
        if cp_report.get("deploy_allowed") and interactive_queue_depth == 0:
            _, lease = _http_json(
                "POST",
                f"{self.router_url}/v1/rlvr/lease",
                {
                    "rollout_id": f"flywheel-cycle-{self.cycles_completed + 1}",
                    "batch_size": rlvr_batch_size,
                    "interactive_queue_depth": interactive_queue_depth,
                },
                service_token=self.router_service_token,
            )
            rlvr_decision = lease
            if lease.get("admitted"):
                self.rlvr_leases_granted += 1
            else:
                self.rlvr_leases_deferred += 1
        else:
            self.rlvr_leases_deferred += 1
            rlvr_decision = {
                "admitted": False,
                "preempted": True,
                "reason": "deferred_by_control_plane_or_interactive_queue",
            }

        self.cycles_completed += 1
        return {
            "cycle": self.cycles_completed,
            "control_plane_health": cp_report["overall_health"],
            "deploy_allowed": cp_report["deploy_allowed"],
            "alert_count": len(cp_report.get("alerts", [])),
            "rlvr_lease": rlvr_decision,
            "curriculum_tasks_enqueued": self.curriculum_tasks_enqueued,
        }

    def prometheus_metrics(self) -> str:
        return "\n".join([
            "# HELP aetherstack_flywheel_cycles_total Total closed-loop orchestrator cycles completed.",
            "# TYPE aetherstack_flywheel_cycles_total counter",
            f"aetherstack_flywheel_cycles_total {self.cycles_completed}",
            "# HELP aetherstack_flywheel_rlvr_leases_granted_total Off-peak RLVR leases granted via Flywheel 2.",
            "# TYPE aetherstack_flywheel_rlvr_leases_granted_total counter",
            f"aetherstack_flywheel_rlvr_leases_granted_total {self.rlvr_leases_granted}",
            "# HELP aetherstack_flywheel_rlvr_leases_deferred_total RLVR leases deferred due to interactive load or alerts.",
            "# TYPE aetherstack_flywheel_rlvr_leases_deferred_total counter",
            f"aetherstack_flywheel_rlvr_leases_deferred_total {self.rlvr_leases_deferred}",
            "# HELP aetherstack_flywheel_curriculum_tasks_total Verifiable Plane 5 failures enqueued for Plane 3 RLVR.",
            "# TYPE aetherstack_flywheel_curriculum_tasks_total counter",
            f"aetherstack_flywheel_curriculum_tasks_total {self.curriculum_tasks_enqueued}",
            "",
        ])
