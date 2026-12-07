#!/usr/bin/env python3
"""Fetch current Workbench gates over HTTPS and evaluate release prerequisites without deploying."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_signer_rotation_deployment_gate import (
    REQUIRED_ROLE as DEPLOYMENT_ROLE,
    verify_gate_record,
)
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json
from scripts.decision_review_registry_checkpoint import canonical_digest, read_file, MAX_KEY_BYTES

MAX_RESPONSE_BYTES = 4 * 1024 * 1024
SHA256 = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_GATES = {
    "identity": "aetherstack:gate:identity",
    "tenant_isolation": "aetherstack:gate:isolation",
    "audit_retention": "aetherstack:gate:audit",
    "deployment": DEPLOYMENT_ROLE,
    "recovery": "aetherstack:gate:recovery",
}
ACCEPTED_STATUSES = {"satisfied", "accepted_exception"}
EVALUATION_DOMAIN = b"aetherstack-signer-rotation-candidate-evaluation-v1\0"


def sign_candidate_evaluation(report: dict, private_key_path: Path) -> dict:
    """Attach a detached-in-object Ed25519 signature over the canonical report body."""
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("candidate_evaluator_signing_requires_ed25519")
    public_der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    signature = key.sign(EVALUATION_DOMAIN + canonical_digest(report).encode())
    return {**report, "evaluation_signature": {
        "schema": "aetherstack.signer-rotation-candidate-evaluation-signature/1",
        "algorithm": "Ed25519", "key_id": key_id,
        "signature_base64": base64.b64encode(signature).decode("ascii"),
    }}


class _RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _api_endpoint(base_url: str) -> tuple[str, str]:
    parsed = urlsplit(base_url)
    if (parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment):
        raise ValueError("workbench_api_url_must_be_https_without_credentials_or_query")
    if any(character.isspace() for character in base_url):
        raise ValueError("workbench_api_url_invalid")
    host = parsed.hostname.lower()
    port = parsed.port
    origin = f"https://{host}" + (f":{port}" if port and port != 443 else "")
    endpoint_path = parsed.path.rstrip("/") + "/api/v1/production-gates"
    return urlunsplit(("https", parsed.netloc, endpoint_path, "", "")), origin


def fetch_gate_export(base_url: str, bearer_token: str, *, timeout: float = 10,
                      opener_factory=urllib.request.build_opener) -> tuple[bytes, str, str]:
    """Fetch tenant-scoped gate state with normal certificate and hostname validation."""
    endpoint, origin = _api_endpoint(base_url)
    if not bearer_token or bearer_token != bearer_token.strip() or any(ch.isspace() for ch in bearer_token):
        raise ValueError("release_controller_bearer_token_missing_or_invalid")
    request = urllib.request.Request(endpoint, headers={
        "Accept": "application/json",
        "Authorization": f"Bearer {bearer_token}",
        "Cache-Control": "no-cache",
    }, method="GET")
    opener = opener_factory(_RejectRedirects())
    try:
        response = opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"workbench_gate_fetch_http_{exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError("workbench_gate_fetch_failed") from None
    with response:
        final = urlsplit(response.geturl())
        final_origin = f"{final.scheme.lower()}://{(final.hostname or '').lower()}" + (
            f":{final.port}" if final.port and final.port != 443 else ""
        )
        if final_origin != origin:
            raise ValueError("workbench_gate_response_origin_mismatch")
        if not 200 <= response.getcode() < 300:
            raise ValueError("workbench_gate_fetch_non_success_status")
        if "application/json" not in response.headers.get("Content-Type", "").lower():
            raise ValueError("workbench_gate_response_not_json")
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("workbench_gate_response_too_large")
    return raw, endpoint, origin


def _timestamp(value: object, name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"gate_{name}_invalid")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"gate_{name}_invalid") from None
    if result.utcoffset() is None:
        raise ValueError(f"gate_{name}_invalid")
    return result.astimezone(timezone.utc)


def evaluate_candidate(handoff_path: Path, gate_export_raw: bytes, tenant_id: str,
                       *, api_endpoint: str, api_origin: str,
                       now: datetime | None = None) -> dict:
    """Evaluate all five production gates and exact deployment evidence, never execute a release."""
    if not tenant_id or tenant_id != tenant_id.strip() or "\x00" in tenant_id:
        raise ValueError("tenant_id_must_be_exact_nonempty_identity")
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("evaluation_time_must_be_timezone_aware")
    instant = instant.astimezone(timezone.utc)
    export = decode_unique_json(gate_export_raw.decode("utf-8"))
    if not isinstance(export, dict):
        raise ValueError("workbench_gate_export_must_be_object")
    verification = verify_gate_record(handoff_path, None, tenant_id,
                                      gate_export_raw=gate_export_raw, now=instant)
    handoff_file_sha256, _, handoff_raw = hash_file_no_follow(
        handoff_path, max_bytes=MAX_RESPONSE_BYTES, collect_bytes=True,
    )
    if handoff_raw is None:
        raise ValueError("deployment_handoff_read_failed")
    handoff = decode_unique_json(handoff_raw.decode("utf-8"))
    environment_scope = handoff["evidence"]["environment_scope"]
    gates = export.get("gates")
    if not isinstance(gates, list):
        raise ValueError("workbench_gate_export_missing_gates")
    by_id = {}
    for gate in gates:
        if not isinstance(gate, dict) or not isinstance(gate.get("id"), str):
            raise ValueError("workbench_gate_entry_invalid")
        if gate["id"] in by_id:
            raise ValueError("workbench_gate_entry_duplicated")
        by_id[gate["id"]] = gate
    blockers = []
    unexpected_gate_ids = sorted(set(by_id) - set(REQUIRED_GATES))
    if unexpected_gate_ids:
        blockers.append("gates:unexpected:" + ",".join(unexpected_gate_ids))
    summaries = []
    exceptions = []
    for gate_id, required_role in REQUIRED_GATES.items():
        gate = by_id.get(gate_id)
        if gate is None:
            blockers.append(f"{gate_id}:missing")
            continue
        issue = None
        if gate.get("required_role") != required_role or gate.get("authorization_role") != required_role:
            issue = "role_unverified"
        elif gate.get("status") not in ACCEPTED_STATUSES or gate.get("recorded_status") != gate.get("status"):
            issue = "not_currently_accepted"
        elif gate.get("review_scope") != environment_scope:
            issue = "environment_scope_mismatch"
        elif not isinstance(gate.get("actor_sub"), str) or not gate["actor_sub"].strip():
            issue = "actor_missing"
        elif not isinstance(gate.get("rationale"), str) or not gate["rationale"].strip():
            issue = "rationale_missing"
        elif not isinstance(gate.get("evidence_reference"), str) or not gate["evidence_reference"].strip():
            issue = "evidence_reference_missing"
        elif not isinstance(gate.get("evidence_sha256"), str) or not SHA256.fullmatch(gate["evidence_sha256"].lower()):
            issue = "evidence_digest_missing"
        else:
            expiry = _timestamp(gate.get("expires_at"), "expiry")
            occurred = _timestamp(gate.get("occurred_at"), "occurred_at")
            if expiry <= instant:
                issue = "expired"
            elif occurred > instant:
                issue = "recorded_in_future"
        if gate_id == "deployment" and issue is None and gate.get("evidence_sha256", "").lower() != verification["handoff_sha256"]:
            issue = "handoff_digest_mismatch"
        if issue:
            blockers.append(f"{gate_id}:{issue}")
        else:
            if gate["status"] == "accepted_exception":
                exceptions.append(gate_id)
            summaries.append({"gate_id": gate_id, "status": gate["status"],
                              "authorization_role": required_role, "actor_sub": gate["actor_sub"],
                              "review_scope": gate["review_scope"], "expires_at": gate["expires_at"],
                              "evidence_sha256": gate["evidence_sha256"].lower()})
    if export.get("tenant_namespace") != verification["tenant_namespace"]:
        blockers.append("tenant:namespace_mismatch")
    if export.get("production_access_granted") is not False:
        blockers.append("production_access:unexpectedly_granted")
    decision = "allow" if not blockers else "deny"
    return {
        "schema": "aetherstack.signer-rotation-release-candidate-evaluation/2",
        "generated_at": instant.isoformat().replace("+00:00", "Z"),
        "api_endpoint": api_endpoint,
        "api_origin": api_origin,
        "tenant_namespace": verification["tenant_namespace"],
        "handoff_sha256": verification["handoff_sha256"],
        "handoff_file_sha256": handoff_file_sha256,
        "gate_export_sha256": hashlib.sha256(gate_export_raw).hexdigest(),
        "controller_fetch_identity": export.get("controller_fetch_identity"),
        "candidate_decision": decision,
        "blockers": blockers,
        "accepted_exceptions": exceptions,
        "verified_gate_summaries": summaries,
        "external_release_authorized": False,
        "deployment_triggered": False,
        "production_access_granted": False,
        "production_readiness": False,
        "decision_limit": "This is a prerequisite evaluation for an external controller; it does not release or deploy the candidate.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", required=True, type=Path)
    parser.add_argument("--api-url", required=True, help="HTTPS Workbench API base URL")
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--signing-key", required=True, type=Path,
                        help="Ed25519 evaluator signing key; public-key PEM digest must be pinned in controller policy")
    parser.add_argument("--token-env", default="AETHERSTACK_RELEASE_CONTROLLER_BEARER_TOKEN",
                        help="Environment variable holding a short-lived bearer token; never pass the token as an argument")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    raw = None
    endpoint = None
    origin = None
    try:
        token = os.environ.get(args.token_env, "")
        raw, endpoint, origin = fetch_gate_export(args.api_url, token)
        report = evaluate_candidate(args.handoff, raw, args.tenant_id,
                                    api_endpoint=endpoint, api_origin=origin)
    except Exception as exc:
        blockers = [str(exc) if isinstance(exc, ValueError) else "live_gate_fetch_or_evaluation_failed"]
        report = {"schema": "aetherstack.signer-rotation-release-candidate-evaluation/2",
                  "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                  "api_endpoint": endpoint, "api_origin": origin,
                  "tenant_namespace": hashlib.sha256(args.tenant_id.encode("utf-8")).hexdigest()
                  if args.tenant_id and args.tenant_id == args.tenant_id.strip() else None,
                  "handoff_file_sha256": None, "gate_export_sha256": hashlib.sha256(raw).hexdigest() if raw is not None else None,
                  "candidate_decision": "deny", "blockers": blockers,
                  "external_release_authorized": False, "deployment_triggered": False,
                  "production_access_granted": False, "production_readiness": False}
        try:
            report["handoff_file_sha256"], _, _ = hash_file_no_follow(args.handoff, max_bytes=MAX_RESPONSE_BYTES)
        except Exception:
            pass
    try:
        report = sign_candidate_evaluation(report, args.signing_key)
    except Exception:
        print(json.dumps({"report_written": False, "error": "candidate_evaluator_signing_failed",
                          "candidate_decision": "deny", "external_release_authorized": False,
                          "deployment_triggered": False}, sort_keys=True))
        return 2
    try:
        atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except Exception as exc:
        print(json.dumps({"report_written": False, "error": str(exc), "candidate_decision": "deny",
                          "external_release_authorized": False, "deployment_triggered": False}, sort_keys=True))
        return 2
    print(json.dumps({"report_written": True, "candidate_decision": report["candidate_decision"],
                      "blockers": report["blockers"], "external_release_authorized": False,
                      "output": str(args.output)}, sort_keys=True))
    return 0 if report["candidate_decision"] == "allow" else 3


if __name__ == "__main__":
    raise SystemExit(main())
