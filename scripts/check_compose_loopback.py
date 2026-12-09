#!/usr/bin/env python3
"""Fail if a Compose-published service port is reachable on non-loopback hosts."""
from __future__ import annotations

import ipaddress
import json
import subprocess
import sys
from typing import Any

READINESS_DEPENDENCIES = {
    "workbench-api": {"router-go", "guardrails"},
    "orchestrator": {"router-go", "guardrails", "workbench-api"},
}


def find_non_loopback_bindings(config: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    services = config.get("services")
    if not isinstance(services, dict):
        return ["Compose config has no services mapping"]

    for service_name, service in services.items():
        ports = service.get("ports", []) if isinstance(service, dict) else []
        if not isinstance(ports, list):
            problems.append(f"{service_name}: ports is not a list")
            continue
        for index, port in enumerate(ports):
            if not isinstance(port, dict):
                problems.append(f"{service_name} port #{index + 1}: normalized port is not an object")
                continue
            host_ip = port.get("host_ip")
            try:
                loopback = bool(host_ip) and ipaddress.ip_address(host_ip).is_loopback
            except ValueError:
                loopback = False
            if not loopback:
                target = port.get("target", "unknown")
                published = port.get("published", "unknown")
                problems.append(
                    f"{service_name}: published port {published}->{target} must bind to an explicit loopback address; got {host_ip!r}"
                )
    return problems


def find_readiness_problems(config: dict[str, Any]) -> list[str]:
    """Require probes and healthy startup dependencies for the local service graph."""
    problems: list[str] = []
    services = config.get("services")
    if not isinstance(services, dict):
        return ["Compose config has no services mapping"]
    for name in ("router-go", "guardrails", "workbench-api", "orchestrator"):
        service = services.get(name)
        if not isinstance(service, dict):
            problems.append(f"{name}: service is missing")
            continue
        healthcheck = service.get("healthcheck")
        if not isinstance(healthcheck, dict) or not healthcheck.get("test"):
            problems.append(f"{name}: readiness healthcheck is required")
        elif name == "router-go" and "-Y off" not in " ".join(map(str, healthcheck["test"])):
            problems.append("router-go: loopback healthcheck must bypass inherited HTTP proxies")
        environment = service.get("environment")
        if not isinstance(environment, dict):
            problems.append(f"{name}: explicit proxy bypass for internal service calls is required")
        else:
            bypass = f"{environment.get('NO_PROXY', '')},{environment.get('no_proxy', '')}"
            missing = sorted(set(services) - {part.strip() for part in bypass.split(",")})
            if missing:
                problems.append(f"{name}: NO_PROXY must include Compose services {', '.join(missing)}")
    for name, required_dependencies in READINESS_DEPENDENCIES.items():
        service = services.get(name)
        if not isinstance(service, dict):
            continue
        dependencies = service.get("depends_on")
        if not isinstance(dependencies, dict):
            problems.append(f"{name}: dependencies must wait for healthy services")
            continue
        for dependency in sorted(required_dependencies):
            config_for_dependency = dependencies.get(dependency)
            if not isinstance(config_for_dependency, dict) or config_for_dependency.get("condition") != "service_healthy":
                problems.append(f"{name}: {dependency} must be healthy before startup")
    return problems


def find_governance_mount_problems(config: dict[str, Any]) -> list[str]:
    """Require one read-only governance bind mount in the API runtime config."""
    services = config.get("services")
    service = services.get("workbench-api") if isinstance(services, dict) else None
    if not isinstance(service, dict):
        return ["workbench-api: governance mount cannot be checked because the service is missing"]
    environment = service.get("environment")
    expected_target = (
        environment.get("AETHERSTACK_OPERATOR_GOVERNANCE_ROOT", "/workspace/data/state/operator-governance")
        if isinstance(environment, dict) else "/workspace/data/state/operator-governance"
    )
    volumes = service.get("volumes")
    if not isinstance(volumes, list):
        return ["workbench-api: operator governance read-only bind mount is required"]
    matching = [volume for volume in volumes if isinstance(volume, dict) and volume.get("target") == expected_target]
    if len(matching) != 1:
        return ["workbench-api: exactly one operator governance bind mount must match AETHERSTACK_OPERATOR_GOVERNANCE_ROOT"]
    volume = matching[0]
    problems = []
    if volume.get("type") != "bind":
        problems.append("workbench-api: operator governance root must use a bind mount")
    if volume.get("read_only") is not True:
        problems.append("workbench-api: operator governance bind mount must be read-only")
    if not isinstance(volume.get("source"), str) or not volume["source"].startswith("/"):
        problems.append("workbench-api: operator governance bind source must resolve to an absolute host path")
    return problems


def main() -> int:
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        print(result.stderr.strip() or "docker compose config failed", file=sys.stderr)
        return result.returncode
    try:
        config = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        print(f"docker compose config returned invalid JSON: {exc}", file=sys.stderr)
        return 1

    problems = find_non_loopback_bindings(config)
    problems.extend(find_readiness_problems(config))
    problems.extend(find_governance_mount_problems(config))
    if problems:
        print("Compose safety/readiness checks failed:", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1
    print("Compose ports are loopback-bound and service readiness dependencies are healthy-gated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
