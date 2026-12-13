#!/usr/bin/env python3
"""Deterministic offline validator for AetherStack deployment artifacts.

Validates:
  1. Multi-stage production-hardened Dockerfiles under deploy/docker/:
     - Multi-stage build (FROM ... AS builder -> final runtime stage)
     - Non-root USER 65532 (rejects missing USER, USER root, USER 0)
     - HEALTHCHECK instruction hitting each service's real health endpoint
     - Zero hardcoded secrets, tokens, or credentials
  2. Local multi-plane deploy/docker-compose.yml:
     - All 5 services present (postgres, backend, router-go, guardrails, orchestrator)
     - postgres:16* image with read-only mount of 001_aetherstack_rls_schema.sql
     - security_opt includes no-new-privileges:true on every service
     - healthcheck defined on every service
     - depends_on entries use condition: service_healthy
     - Ports and health endpoints consistent with deploy/k8s/services.yaml
     - Zero hardcoded secrets and production authorization flags explicitly false

Works with pure Python 3.12 stdlib (uses PyYAML when installed, otherwise falls
back to a deterministic built-in YAML subset parser).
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

EXPECTED_DOCKERFILES: dict[str, dict[str, Any]] = {
    "deploy/docker/Dockerfile.backend": {
        "service": "backend",
        "health_path": "/api/v1/health",
        "port": 8000,
    },
    "deploy/docker/Dockerfile.router-go": {
        "service": "router-go",
        "health_path": "/healthz",
        "port": 8090,
    },
    "deploy/docker/Dockerfile.services": {
        "service": "services",
        "health_path": "/healthz",
        "port": 8091,
    },
}

REQUIRED_COMPOSE_SERVICES = (
    "postgres",
    "backend",
    "router-go",
    "guardrails",
    "orchestrator",
)

COMPOSE_TO_K8S_DEPLOYMENT = {
    "backend": "workbench-api",
    "router-go": "router-go",
    "guardrails": "guardrails",
    "orchestrator": "orchestrator",
}

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_pat", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("github_fine_grained_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai_like_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    (
        "hardcoded_credential_assignment",
        re.compile(
            r"(?im)^[\s-]*(?:ENV|ARG)?\s*"
            r"([A-Z0-9_]*(?:PASSWORD|SECRET|API_KEY|PRIVATE_KEY|ACCESS_KEY|AUTH_TOKEN|BEARER_TOKEN))"
            r"\s*[:=]\s*['\"]?([^\s'\"$#]{6,})['\"]?"
        ),
    ),
)

ALLOWED_NON_SECRET_ENV_VALUES = frozenset({"false", "true", "none", "null", ""})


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
        if cur_indent < list_indent:
            break
        if cur_indent > list_indent:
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
        if cur_indent < dict_indent or cur_indent > dict_indent:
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
# Secret scanning & Dockerfile validation
# ---------------------------------------------------------------------------


def scan_for_secrets(text: str, label: str) -> list[str]:
    """Return error strings for any suspected hardcoded secret or credential."""
    errors: list[str] = []
    for pattern_name, regex in SECRET_PATTERNS:
        for match in regex.finditer(text):
            if pattern_name == "hardcoded_credential_assignment":
                key_name = match.group(1)
                value = match.group(2).strip().lower()
                if value in ALLOWED_NON_SECRET_ENV_VALUES or value.startswith("${"):
                    continue
                errors.append(
                    f"{label}: potential hardcoded secret in {key_name} ({pattern_name})"
                )
            else:
                errors.append(f"{label}: matched forbidden secret pattern '{pattern_name}'")
    return errors


def _join_dockerfile_continuations(text: str) -> list[str]:
    logical_lines: list[str] = []
    buf = ""
    for raw in text.splitlines():
        stripped = raw.strip()
        if not buf and (not stripped or stripped.startswith("#")):
            continue
        if stripped.endswith("\\"):
            buf += stripped[:-1] + " "
        else:
            buf += stripped
            logical_lines.append(buf.strip())
            buf = ""
    if buf.strip():
        logical_lines.append(buf.strip())
    return logical_lines


def validate_dockerfile(
    path: Path,
    expected_health_path: str | None = None,
    expected_uid: str = "65532",
) -> list[str]:
    """Validate a single Dockerfile against production-hardening rules."""
    label = str(path)
    if not path.is_file():
        return [f"{label}: Dockerfile does not exist"]

    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    lines = _join_dockerfile_continuations(text)

    from_indices = [i for i, line in enumerate(lines) if re.match(r"(?i)^FROM\s+", line)]
    if len(from_indices) < 2:
        errors.append(
            f"{label}: must use multi-stage build (>= 2 FROM stages; found {len(from_indices)})"
        )

    has_builder_stage = any(
        re.search(r"(?i)^FROM\s+\S+\s+AS\s+builder\b", lines[i]) for i in from_indices
    )
    if not has_builder_stage:
        errors.append(f"{label}: missing named builder stage ('FROM ... AS builder')")

    # Inspect final runtime stage for USER and HEALTHCHECK
    final_stage_lines = lines[from_indices[-1] :] if from_indices else lines

    user_directives = [
        re.sub(r"(?i)^USER\s+", "", line).strip()
        for line in final_stage_lines
        if re.match(r"(?i)^USER\s+", line)
    ]
    if not user_directives:
        errors.append(f"{label}: final stage is missing non-root USER {expected_uid} directive")
    else:
        final_user = user_directives[-1]
        uid_part = final_user.split(":", 1)[0].strip().lower()
        if uid_part in ("0", "root"):
            errors.append(f"{label}: final stage runs as root ('USER {final_user}')")
        elif uid_part != expected_uid:
            errors.append(
                f"{label}: final stage USER must be non-root UID {expected_uid} (found 'USER {final_user}')"
            )

    healthchecks = [
        line for line in final_stage_lines if re.match(r"(?i)^HEALTHCHECK\s+", line)
    ]
    if not healthchecks:
        errors.append(f"{label}: final stage is missing HEALTHCHECK instruction")
    else:
        final_hc = healthchecks[-1]
        if re.match(r"(?i)^HEALTHCHECK\s+NONE\b", final_hc):
            errors.append(f"{label}: HEALTHCHECK NONE is forbidden")
        elif expected_health_path and expected_health_path not in final_hc:
            errors.append(
                f"{label}: HEALTHCHECK must target '{expected_health_path}' (found: {final_hc})"
            )

    errors.extend(scan_for_secrets(text, label))
    return errors


# ---------------------------------------------------------------------------
# Kubernetes & Docker Compose validation
# ---------------------------------------------------------------------------


def extract_k8s_service_specs(k8s_services_path: Path) -> dict[str, dict[str, Any]]:
    """Extract containerPort and livenessProbe.httpGet.path per Deployment from k8s services.yaml."""
    if not k8s_services_path.is_file():
        return {}
    docs = load_yaml_documents(k8s_services_path.read_text(encoding="utf-8"))
    specs: dict[str, dict[str, Any]] = {}
    for doc in docs:
        if not isinstance(doc, dict) or doc.get("kind") != "Deployment":
            continue
        name = (doc.get("metadata") or {}).get("name")
        containers = (
            ((doc.get("spec") or {}).get("template") or {}).get("spec") or {}
        ).get("containers") or []
        if not name or not containers or not isinstance(containers, list):
            continue
        container = containers[0]
        ports = container.get("ports") or []
        port = None
        if ports and isinstance(ports, list) and isinstance(ports[0], dict):
            port = ports[0].get("containerPort")
        health_path = (
            (container.get("livenessProbe") or {}).get("httpGet") or {}
        ).get("path")
        specs[str(name)] = {
            "port": int(port) if port is not None else None,
            "health_path": health_path,
        }
    return specs


def _extract_container_ports(ports_entry: Any) -> list[int]:
    result: list[int] = []
    if not isinstance(ports_entry, list):
        return result
    for item in ports_entry:
        if isinstance(item, int):
            result.append(item)
        elif isinstance(item, str):
            # Formats: "8000:8000", "127.0.0.1:8000:8000/tcp", "8000"
            cleaned = item.split("/", 1)[0]
            parts = cleaned.split(":")
            if parts and parts[-1].isdigit():
                result.append(int(parts[-1]))
        elif isinstance(item, dict) and "target" in item:
            result.append(int(item["target"]))
    return result


def _env_to_dict(env_entry: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(env_entry, dict):
        for k, v in env_entry.items():
            out[str(k)] = "" if v is None else str(v)
    elif isinstance(env_entry, list):
        for item in env_entry:
            if isinstance(item, str) and "=" in item:
                k, v = item.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def validate_compose(
    compose_path: Path,
    k8s_services_path: Path | None = None,
) -> list[str]:
    """Validate deploy/docker-compose.yml against hardening and k8s consistency rules."""
    label = str(compose_path)
    if not compose_path.is_file():
        return [f"{label}: docker-compose.yml does not exist"]

    text = compose_path.read_text(encoding="utf-8")
    errors: list[str] = []
    errors.extend(scan_for_secrets(text, label))

    docs = load_yaml_documents(text)
    if not docs or not isinstance(docs[0], dict):
        return errors + [f"{label}: failed to parse top-level YAML mapping"]

    compose = docs[0]
    services = compose.get("services")
    if not isinstance(services, dict):
        return errors + [f"{label}: missing top-level 'services' mapping"]

    # 1. All 5 required services present
    for svc_name in REQUIRED_COMPOSE_SERVICES:
        if svc_name not in services or not isinstance(services[svc_name], dict):
            errors.append(f"{label}: missing required service '{svc_name}'")

    # 2. Postgres 16 + read-only RLS schema mount
    pg = services.get("postgres")
    if isinstance(pg, dict):
        pg_image = str(pg.get("image") or "")
        if not pg_image.startswith("postgres:16"):
            errors.append(
                f"{label}: service 'postgres' must use postgres:16* image (found '{pg_image}')"
            )
        volumes = pg.get("volumes") or []
        rls_mounted_ro = False
        if isinstance(volumes, list):
            for vol in volumes:
                vol_str = str(vol)
                if (
                    "001_aetherstack_rls_schema.sql" in vol_str
                    and "/docker-entrypoint-initdb.d/001_aetherstack_rls_schema.sql" in vol_str
                    and vol_str.endswith(":ro")
                ):
                    rls_mounted_ro = True
                    break
        if not rls_mounted_ro:
            errors.append(
                f"{label}: service 'postgres' must mount 001_aetherstack_rls_schema.sql read-only (:ro) into /docker-entrypoint-initdb.d/"
            )

    # 3. Per-service security_opt, healthcheck, depends_on, production flag
    for svc_name, svc_cfg in services.items():
        if not isinstance(svc_cfg, dict):
            continue
        sec_opts = svc_cfg.get("security_opt") or []
        if not isinstance(sec_opts, list) or "no-new-privileges:true" not in [
            str(opt) for opt in sec_opts
        ]:
            errors.append(
                f"{label}: service '{svc_name}' must include security_opt 'no-new-privileges:true'"
            )

        hc = svc_cfg.get("healthcheck")
        if not isinstance(hc, dict) or not hc.get("test"):
            errors.append(f"{label}: service '{svc_name}' is missing a healthcheck")

        deps = svc_cfg.get("depends_on")
        if isinstance(deps, dict):
            for dep_name, dep_cfg in deps.items():
                if not isinstance(dep_cfg, dict) or dep_cfg.get("condition") != "service_healthy":
                    errors.append(
                        f"{label}: service '{svc_name}' depends_on '{dep_name}' must specify condition: service_healthy"
                    )
        elif isinstance(deps, list):
            errors.append(
                f"{label}: service '{svc_name}' depends_on must use mapping form with condition: service_healthy"
            )

        if svc_name != "postgres":
            env_map = _env_to_dict(svc_cfg.get("environment"))
            for flag_name in (
                "AETHERSTACK_PRODUCTION_AUTHORIZED",
                "AETHERSTACK_PRODUCTION_GATES_AUTHORIZED",
            ):
                if env_map.get(flag_name, "").lower() != "false":
                    errors.append(
                        f"{label}: service '{svc_name}' must set {flag_name}='false' for local/synthetic Compose"
                    )

    # 4. Cross-check ports & health endpoints with deploy/k8s/services.yaml
    if k8s_services_path is not None and k8s_services_path.is_file():
        k8s_specs = extract_k8s_service_specs(k8s_services_path)
        for compose_svc, k8s_deploy in COMPOSE_TO_K8S_DEPLOYMENT.items():
            svc_cfg = services.get(compose_svc)
            k8s_spec = k8s_specs.get(k8s_deploy)
            if not isinstance(svc_cfg, dict) or not k8s_spec:
                continue
            expected_port = k8s_spec.get("port")
            if expected_port is not None:
                compose_ports = _extract_container_ports(svc_cfg.get("ports"))
                if expected_port not in compose_ports:
                    errors.append(
                        f"{label}: service '{compose_svc}' port {compose_ports} does not match k8s '{k8s_deploy}' containerPort {expected_port}"
                    )
            expected_health = k8s_spec.get("health_path")
            if expected_health:
                hc_test = str((svc_cfg.get("healthcheck") or {}).get("test") or "")
                if expected_health not in hc_test:
                    errors.append(
                        f"{label}: service '{compose_svc}' healthcheck must target '{expected_health}' matching k8s '{k8s_deploy}'"
                    )

    return errors


def validate_all(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Run all deployment artifact checks and return a structured JSON-serializable report."""
    errors: list[str] = []
    checked_dockerfiles: list[str] = []

    for rel_path, spec in EXPECTED_DOCKERFILES.items():
        df_path = repo_root / rel_path
        checked_dockerfiles.append(rel_path)
        errors.extend(
            validate_dockerfile(
                df_path,
                expected_health_path=spec["health_path"],
                expected_uid="65532",
            )
        )

    compose_path = repo_root / "deploy/docker-compose.yml"
    k8s_services_path = repo_root / "deploy/k8s/services.yaml"
    errors.extend(validate_compose(compose_path, k8s_services_path=k8s_services_path))

    rls_sql_path = repo_root / "deploy/db/001_aetherstack_rls_schema.sql"
    if not rls_sql_path.is_file():
        errors.append(f"{rls_sql_path}: referenced Postgres RLS schema SQL file is missing")

    return {
        "ok": len(errors) == 0,
        "yaml_backend": "pyyaml" if yaml is not None else "stdlib_fallback",
        "checked_dockerfiles": checked_dockerfiles,
        "checked_compose": "deploy/docker-compose.yml",
        "checked_k8s_reference": "deploy/k8s/services.yaml",
        "error_count": len(errors),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate AetherStack Dockerfiles and docker-compose.yml offline."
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
