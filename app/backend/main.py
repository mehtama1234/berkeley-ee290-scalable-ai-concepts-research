from contextlib import asynccontextmanager
import asyncio
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request as URLRequest, urlopen
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .auth import (
    AuthConfig,
    AuthConfigurationError,
    Identity,
    IdentityProviderUnavailable,
    InvalidBearerToken,
    OIDCTokenVerifier,
    cors_origins_from_env,
    required_role,
)
from .oidc_review_bindings import load_provider_audit_oidc_roster, match_provider_audit_reviewer
from .control_plane.router import router as control_plane_router
from .middleware import TraceAndRateLimitMiddleware
from .routers.shadow import router as shadow_router
from .decision_records import (
    AuditChainIntegrityError, DecisionOutcome, DecisionPreregistrationCreate, DecisionRecordCreate,
    DecisionRecordStore, OperatorDecision, ProviderReviewManifestPinPolicyUpdate,
    SourceEvidenceRightsTrustPinUpdate, PROVIDER_REVIEW_PACKAGE_POLICY_ROLE,
    PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE, SOURCE_RIGHTS_TRUST_PIN_ROLE,
    StaleDecisionReviewPacket,
)
from .decision_feedback_export import (
    canonical_digest as decision_feedback_canonical_digest,
    create_export as create_decision_feedback_export,
)
from .production_gates import (
    PRODUCTION_GATES, RESTORE_ACCEPTANCE_STAGES, TRIAL_EVIDENCE_ORIGIN_ROLE,
    TRIAL_READINESS_OWNER_ROLES, TRIAL_REVIEW_GATES, EvidenceOriginAttestation,
    ProductionGateAttestation, RestoreAcceptanceAttestation, TrialReadinessEvidenceReference,
    TrialReadinessHandoffAcknowledgement, TrialReviewAttestation,
)
from .evidence_record_store import (
    EvidenceRecordError, _verify_local_github_source, compare_evidence_records,
    validate_evidence_record,
)
from .private_evidence import MAX_PRIVATE_EVIDENCE_BYTES, PrivateEvidenceError, PrivateEvidenceStore
from .federated_report import build_federated_report
from scripts.diagnose_federated_exports import diagnose_federated_exports
from .flywheel import calculate
from .loaders import ROOT, Repository
from .lab09_runtime_pin_review_status import load_status as load_lab09_runtime_pin_review_status
from .schemas import LABS, FlywheelInputs, SimulationRequest, SimulationResponse
from .simulators import simulate
from scripts.check_matched_trial_readiness import DEFAULT_PROTOCOL, FIELD_GUIDANCE, inspect_protocol
from scripts.check_private_evidence_root import inspect_private_evidence_root
from services.common.service_auth import SERVICE_TOKEN_HEADER, service_token_from_env, service_token_matches
from services.common.strict_json import decode_unique_json
from services.common.tenant_assertion import TenantAssertionError, mint_tenant_assertion
from services.common.request_body_limit import RequestBodyLimitMiddleware

DIST = ROOT / "app/frontend/dist"


def require_private_evidence_root_ready(auth_mode: str, root: Path) -> None:
    """Fail team-mode startup unless the configured private store passes local checks."""
    if auth_mode != "oidc_api":
        return
    result = inspect_private_evidence_root(root)
    if result.get("status") != "ready":
        checks = result.get("checks", {})
        failed = sorted(name for name, check in checks.items() if check.get("status") != "passed")
        raise RuntimeError(
            "private evidence root preflight blocked team-mode startup"
            + (f" (failed checks: {', '.join(failed)})" if failed else "")
        )


@asynccontextmanager
async def lifespan(app):
    app.state.repo = Repository()
    app.state.auth_config = AuthConfig.from_env()
    require_private_evidence_root_ready(app.state.auth_config.mode, PRIVATE_EVIDENCE_ROOT)
    app.state.token_verifier = (
        OIDCTokenVerifier(app.state.auth_config)
        if app.state.auth_config.mode == "oidc_api"
        else None
    )
    app.state.workbench_service_token = service_token_from_env(
        "AETHERSTACK_WORKBENCH_TOKEN", required=app.state.auth_config.mode == "oidc_api"
    )
    app.state.orchestrator_service_token = service_token_from_env(
        "AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN", required=app.state.auth_config.mode == "oidc_api"
    )
    app.state.guardrails_service_token = service_token_from_env(
        "AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN", required=app.state.auth_config.mode == "oidc_api"
    )
    app.state.router_service_token = service_token_from_env(
        "AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN", required=app.state.auth_config.mode == "oidc_api"
    )
    app.state.tenant_assertion_secret = os.getenv("AETHERSTACK_TENANT_ASSERTION_SECRET") or None
    # A deployment integration must explicitly load an independently pinned config.
    # No request or environment variable can register provider objects or trust pins.
    app.state.feedback_anchor_observers = {}
    yield


app = FastAPI(title="AetherStack Workbench", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=cors_origins_from_env(
    os.getenv("AETHERSTACK_AUTH_MODE", "local").strip().lower()
),
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=[
                       "Authorization", "Content-Type", "X-AetherStack-Content-SHA256"
                   ])
API = "/api/v1"


class PrivateEvidenceCompareRequest(BaseModel):
    left: str
    right: str


class ProviderAuditReviewIdentityBindingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    packet_id: str = Field(min_length=1, max_length=200)
    packet_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    receipt_id: str = Field(min_length=1, max_length=200)
    receipt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer_role: Literal["decision_owner", "security_reviewer", "identity_reviewer", "audit_custodian", "data_steward"]
    reviewer_id: str = Field(min_length=1, max_length=200)


class ProviderFeedbackAnchorObservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider_id: str = Field(min_length=1, max_length=200)
    anchor_json: str = Field(min_length=2, max_length=16 * 1024 * 1024)
    previous_anchor_json: str | None = Field(default=None, max_length=16 * 1024 * 1024)
    key_transition_json: str | None = Field(default=None, max_length=1024 * 1024)


class ProviderReviewBundleReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    preregistration_id: str = Field(min_length=1, max_length=200)
    review_artifact: str = Field(default="provider-review.json", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    rights_trust_manifest_artifact: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    rights_trust_manifest_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    capture_trust_manifest_artifact: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    capture_trust_manifest_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    identity_authority_public_key_artifact: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    identity_trust_manifest_artifact: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    identity_trust_manifest_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    revocation_registry_receipt_artifact: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    revocation_registry_signature_artifact: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ProviderReviewRetentionVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    receipt_artifact: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    signature_artifact: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    checkpoint_artifact: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    export_artifact: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    service_public_key_artifact: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    service_public_key_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_service_id: str = Field(min_length=1, max_length=256)
    provider_bundle_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    last_seen_pin_artifact: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class RecommendationFeedbackPackageReviewRequest(BaseModel):
    """Exact JSON artifact bytes needed to replay a feedback-package build."""
    model_config = ConfigDict(extra="forbid", strict=True)
    package_json: str = Field(min_length=2, max_length=8 * 1024 * 1024)
    trial_input_manifest_json: str = Field(min_length=2, max_length=8 * 1024 * 1024)
    source_preflight_json: str = Field(min_length=2, max_length=8 * 1024 * 1024)
    outcome_preflight_json: str = Field(min_length=2, max_length=8 * 1024 * 1024)
    outcome_evidence_json: str = Field(min_length=2, max_length=8 * 1024 * 1024)
    review_packet_before_json: str = Field(min_length=2, max_length=8 * 1024 * 1024)
    review_packet_after_json: str = Field(min_length=2, max_length=8 * 1024 * 1024)
    preflight_trust_manifest_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    preflight_pin_approval_receipt_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    preflight_pin_approval_signature_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    preflight_pin_approval_public_key_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    preflight_pin_approval_trust_manifest_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    preflight_trust_manifest_rollover_packet_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    source_preflight_signature_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    source_preflight_signer_public_key_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    outcome_preflight_signature_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    outcome_preflight_signer_public_key_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    deployment_pin_provenance_receipt_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    deployment_pin_provenance_signature_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    deployment_pin_provenance_public_key_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    deployment_pin_provenance_trust_manifest_json: str | None = Field(default=None, max_length=8 * 1024 * 1024)


DECISION_DB_PATH = Path(os.getenv(
    "AETHERSTACK_DECISION_DB_PATH", str(ROOT / "data/state/aetherstack_decisions.sqlite3")
))
DECISION_SOURCE_ROOT = Path(os.getenv("AETHERSTACK_DECISION_SOURCE_ROOT", str(ROOT)))
PRIVATE_EVIDENCE_ROOT = Path(os.getenv(
    "AETHERSTACK_PRIVATE_EVIDENCE_ROOT", str(ROOT / "data/state/private-evidence")
))
OPERATOR_GOVERNANCE_ROOT = Path(os.getenv(
    "AETHERSTACK_OPERATOR_GOVERNANCE_ROOT", str(ROOT / "data/state/operator-governance")
))
TRIAL_REGISTRATIONS_ROOT = Path(os.getenv(
    "AETHERSTACK_TRIAL_REGISTRATIONS_ROOT", str(ROOT / "data/registrations")
))
ORCHESTRATOR_STATUS_URL = os.getenv(
    "AETHERSTACK_ORCHESTRATOR_STATUS_URL", "http://127.0.0.1:8092/v1/flywheel/status"
)
GUARDRAILS_CHECK_URL = os.getenv(
    "AETHERSTACK_GUARDRAILS_CHECK_URL", "http://127.0.0.1:8091/v1/check"
)
ROUTER_CHAT_URL = os.getenv(
    "AETHERSTACK_ROUTER_CHAT_URL", "http://127.0.0.1:8090/v1/chat/completions"
)
MAX_INTERNAL_JSON_RESPONSE_BYTES = 64 * 1024
MAX_ROUTER_ERROR_RESPONSE_BYTES = 1024 * 1024
MAX_API_REQUEST_BODY_BYTES = 32 * 1024 * 1024
app.include_router(control_plane_router)
app.include_router(shadow_router)


@app.exception_handler(AuditChainIntegrityError)
async def audit_integrity_failure(_request: Request, exc: AuditChainIntegrityError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.middleware("http")
async def authenticate_api_request(request: Request, call_next):
    if not request.url.path.startswith(API + "/"):
        return await call_next(request)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    is_json_request = content_type == "application/json" or content_type.endswith("+json")
    is_typed_json_endpoint = request.url.path != API + "/private-evidence"
    if is_typed_json_endpoint and request.method in {"POST", "PUT", "PATCH"} and is_json_request:
        try:
            decode_unique_json((await request.body()).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return JSONResponse(status_code=400, content={"detail": "JSON body is invalid or ambiguous"})
    if request.url.path == API + "/health" or request.method == "OPTIONS":
        request.state.identity = None
        return await call_next(request)
    if request.url.path == API + "/auth/config" and request.method == "GET":
        request.state.identity = None
        return await call_next(request)

    # The orchestrator may publish telemetry into shared control-plane state using
    # a dedicated service token. This token is valid for this single ingestion route.
    if request.url.path == API + "/control-plane/ingest/prometheus":
        service_token = getattr(request.app.state, "workbench_service_token", None)
        if service_token_matches(service_token, request.headers.get(SERVICE_TOKEN_HEADER)) and service_token:
            request.state.identity = Identity(
                subject="service:orchestrator", tenant_id="service", roles=frozenset({"aetherstack:write"})
            )
            return await call_next(request)

    config = request.app.state.auth_config
    if config.mode == "local":
        request.state.identity = Identity.local()
        return await call_next(request)

    authorization = request.headers.get("Authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip():
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={"detail": "Bearer authentication required"},
        )
    try:
        identity = request.app.state.token_verifier.verify(token.strip())
    except IdentityProviderUnavailable:
        return JSONResponse(status_code=503, content={"detail": "Identity provider unavailable"})
    except InvalidBearerToken:
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={"detail": "Invalid bearer token"},
        )
    required = required_role(request.method)
    if not identity.allows(required):
        return JSONResponse(status_code=403, content={"detail": "Insufficient role"})
    request.state.identity = identity
    return await call_next(request)


@app.middleware("http")
async def prevent_api_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(API + "/") and request.method != "OPTIONS":
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get(API + "/health")
def health(request: Request):
    return request.app.state.repo.health


@app.get(API + "/auth/config")
def browser_auth_config(request: Request):
    """Public, non-secret browser configuration for the configured OIDC client."""
    config = request.app.state.auth_config
    if config.mode != "oidc_api":
        return {"enabled": False}
    return {
        "enabled": True,
        "issuer": config.issuer,
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "scopes": ["openid", "profile", "email"],
    }


@app.get(API + "/auth/session")
def browser_auth_session(request: Request):
    """Return the operator's draft scope and trial-feedback action capabilities."""
    tenant_id = request.state.identity.tenant_id
    subject = request.state.identity.subject
    scope_material = f"aetherstack-draft-v1\0{tenant_id}\0{subject}".encode("utf-8")
    identity = request.state.identity
    local_mode = request.app.state.auth_config.mode == "local"
    return {
        "draft_scope": hashlib.sha256(scope_material).hexdigest(),
        "trial_action_permissions": {
            "can_record_operator_decision": local_mode or "aetherstack:trial:decision-owner" in identity.roles,
            "can_report_outcomes": local_mode or "aetherstack:trial:outcome-reviewer" in identity.roles,
            "can_review_provider_packages": (not local_mode
                and PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE in identity.roles),
        },
    }


@app.get(API + "/audit/verify")
def verify_audit_chain(request: Request):
    """Verify the local decision audit history; OIDC admins only."""
    if not request.state.identity.allows("aetherstack:admin"):
        raise HTTPException(403, "Audit verification requires the admin role")
    return DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT).verify_audit_chain()


def _require_trial_role(request: Request, role: str) -> str:
    """Require an explicitly mapped operator role for real trial feedback in OIDC mode."""
    if request.app.state.auth_config.mode == "local":
        return "local_synthetic"
    if role not in request.state.identity.roles:
        raise HTTPException(403, f"The {role} role is required for this trial action")
    return role


def _governance_file(root: Path, relative: object) -> Path:
    """Resolve a regular, non-symlink governance bundle file below its tenant root."""
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise ValueError("invalid_governance_bundle_path")
    parts = Path(relative).parts
    if Path(relative).is_absolute() or any(part in ("", ".", "..") for part in parts):
        raise ValueError("invalid_governance_bundle_path")
    candidate = root
    for part in parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise ValueError("governance_bundle_symlink_rejected")
    if not candidate.is_file():
        raise ValueError("governance_bundle_file_missing")
    return candidate


@app.get(API + "/governance/signer-rotation-lifecycle")
def signer_rotation_lifecycle_governance(request: Request):
    """Read a tenant's pinned lifecycle review bundle; this endpoint cannot authorize changes."""
    identity = request.state.identity
    if request.app.state.auth_config.mode != "oidc_api" or "aetherstack:governance:reviewer" not in identity.roles:
        raise HTTPException(403, "The aetherstack:governance:reviewer role is required")
    tenant_root = OPERATOR_GOVERNANCE_ROOT / hashlib.sha256(identity.tenant_id.encode("utf-8")).hexdigest()
    if tenant_root.is_symlink():
        raise HTTPException(503, "Tenant governance bundle failed verification")
    if not tenant_root.is_dir():
        return {"available": False, "reason": "tenant_governance_bundle_not_configured",
                "feedback_anchor_transition_review": None,
                "policy_activation_observed": False, "production_access_granted": False,
                "authorization_changed": False}
    try:
        from scripts.decision_review_registry_checkpoint import read_file
        from scripts.reconcile_signer_rotation_review_acknowledgements import reconcile
        from scripts.review_feedback_anchor_transition_chain import load_entry, review_chain
        from scripts.signer_rotation_lifecycle_artifact import verify_snapshot
        from services.common.strict_json import decode_unique_json

        index_path = _governance_file(tenant_root, "view-index.json")
        bundle = decode_unique_json(read_file(index_path, 64 * 1024).decode("utf-8"))
        required_bundle_fields = {"schema", "snapshot", "governance_index", "acknowledgements"}
        allowed_bundle_fields = required_bundle_fields | {"feedback_anchor_transitions"}
        if (not isinstance(bundle, dict) or not required_bundle_fields <= set(bundle)
                or not set(bundle) <= allowed_bundle_fields
                or bundle["schema"] != "aetherstack.signer-rotation-workbench-bundle/1"
                or not isinstance(bundle["acknowledgements"], list)
                or not isinstance(bundle.get("feedback_anchor_transitions", []), list)):
            raise ValueError("invalid_governance_bundle_index")
        snapshot_path = _governance_file(tenant_root, bundle["snapshot"])
        governance_index_path = _governance_file(tenant_root, bundle["governance_index"])
        snapshot = verify_snapshot(snapshot_path)
        proofs = []
        for item in bundle["acknowledgements"]:
            if not isinstance(item, dict) or set(item) != {"receipt", "signature", "public_key", "trust_manifest", "trust_manifest_sha256", "bound_snapshot"}:
                raise ValueError("invalid_governance_acknowledgement_reference")
            proofs.append(tuple(_governance_file(tenant_root, item[key]) for key in ("receipt", "signature", "public_key", "trust_manifest")) +
                          (item["trust_manifest_sha256"], _governance_file(tenant_root, item["bound_snapshot"])))
        reconciliation = reconcile(snapshot_path, governance_index_path, proofs)
        transition_entries = []
        transition_fields = {
            "receipt", "previous_anchor", "previous_public_key", "previous_public_key_sha256",
            "successor_public_key", "successor_public_key_sha256", "reviewer_public_key",
            "reviewer_public_key_sha256", "expected_transition_sha256",
        }
        for item in bundle.get("feedback_anchor_transitions", []):
            if not isinstance(item, dict) or set(item) != transition_fields:
                raise ValueError("invalid_feedback_anchor_transition_reference")
            pins = (item["previous_public_key_sha256"], item["successor_public_key_sha256"],
                    item["reviewer_public_key_sha256"], item["expected_transition_sha256"])
            if any(not isinstance(pin, str) or len(pin) != 64 or any(ch not in "0123456789abcdef" for ch in pin)
                   for pin in pins):
                raise ValueError("invalid_feedback_anchor_transition_pin")
            paths = {key: _governance_file(tenant_root, item[key]) for key in
                     ("receipt", "previous_anchor", "previous_public_key", "successor_public_key", "reviewer_public_key")}
            transition_entries.append(load_entry([
                paths["receipt"], paths["previous_anchor"], paths["previous_public_key"], pins[0],
                paths["successor_public_key"], pins[1], paths["reviewer_public_key"], pins[2], pins[3],
            ]))
        transition_review = review_chain(transition_entries) if transition_entries else None
        return {"available": True, "snapshot_sha256": snapshot["snapshot_sha256"],
                "captured_at": snapshot["captured_at"], "lifecycle_review": snapshot["lifecycle_review"],
                "reconciliation": reconciliation, "feedback_anchor_transition_review": transition_review,
                "policy_activation_observed": False,
                "production_access_granted": False, "authorization_changed": False}
    except Exception as exc:
        raise HTTPException(503, "Tenant governance bundle failed verification") from exc


@app.get(API + "/production-gates")
def list_production_gates(request: Request):
    identity = request.state.identity
    store = DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT)
    store.record_production_gate_read(tenant_id=identity.tenant_id, actor_sub=identity.subject)
    statuses = store.production_gate_statuses(
        tenant_id=identity.tenant_id
    )
    response = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "tenant_namespace": hashlib.sha256(identity.tenant_id.encode("utf-8")).hexdigest(),
        "gates": [
            {
                "id": gate_id, **definition, **statuses[gate_id],
                "can_record": (
                    request.app.state.auth_config.mode == "oidc_api"
                    and definition["required_role"] in identity.roles
                ),
                "evidence_bytes_verified": False,
            }
            for gate_id, definition in PRODUCTION_GATES.items()
        ],
        "production_access_granted": False,
        "note": "These tenant-scoped audit entries record operator review only; they do not verify evidence bytes, grant trial access, or authorize deployment.",
    }
    if request.app.state.auth_config.mode == "oidc_api":
        response["controller_fetch_identity"] = {
            "subject": identity.subject,
            "tenant_namespace": hashlib.sha256(identity.tenant_id.encode("utf-8")).hexdigest(),
            "issuer": identity.issuer,
            "audience": identity.audience,
            "roles": sorted(identity.roles),
            "token_lifetime_seconds": identity.token_lifetime_seconds,
        }
    return response


@app.post(API + "/production-gates/{gate_id}", status_code=201)
def record_production_gate_attestation(
    request: Request, gate_id: str, body: ProductionGateAttestation,
):
    definition = PRODUCTION_GATES.get(gate_id)
    if definition is None:
        raise HTTPException(404, "Production gate not found")
    identity = request.state.identity
    if (
        request.app.state.auth_config.mode != "oidc_api"
        or definition["required_role"] not in identity.roles
    ):
        raise HTTPException(403, "The gate-specific OIDC role is required to record this review")
    try:
        return DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT).record_production_gate_attestation(
            gate_id, body, tenant_id=identity.tenant_id, actor_sub=identity.subject,
            authorization_role=definition["required_role"],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get(API + "/restore-acceptances/{restore_id}")
def list_restore_acceptance(request: Request, restore_id: str):
    try:
        report = DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT).restore_acceptance_status(
            restore_id, tenant_id=request.state.identity.tenant_id,
        )
        for stage, definition in RESTORE_ACCEPTANCE_STAGES.items():
            report["stages"][stage].update({
                "title": definition["title"],
                "required_role": definition["required_role"],
                "can_record": (
                    request.app.state.auth_config.mode == "oidc_api"
                    and definition["required_role"] in request.state.identity.roles
                ),
            })
        return report
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get(API + "/restore-acceptances/{restore_id}/packet")
def export_restore_acceptance_packet(request: Request, restore_id: str):
    try:
        packet = DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT).restore_acceptance_packet(
            restore_id, tenant_id=request.state.identity.tenant_id,
        )
        return JSONResponse(
            content=packet,
            headers={"Content-Disposition": f'attachment; filename="restore-acceptance-{packet["restore_id"]}.json"'},
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post(API + "/restore-acceptances/{restore_id}/{stage}", status_code=201)
def record_restore_acceptance(
    request: Request, restore_id: str, stage: str, body: RestoreAcceptanceAttestation,
):
    definition = RESTORE_ACCEPTANCE_STAGES.get(stage)
    if definition is None:
        raise HTTPException(404, "Restore acceptance stage not found")
    identity = request.state.identity
    role = definition["required_role"]
    if request.app.state.auth_config.mode != "oidc_api" or role not in identity.roles:
        raise HTTPException(403, "The stage-specific OIDC role is required to record restore acceptance")
    try:
        return DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT).record_restore_acceptance(
            restore_id, stage, body, tenant_id=identity.tenant_id,
            actor_sub=identity.subject, authorization_role=role,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get(API + "/flywheel/status")
def flywheel_service_status(request: Request):
    """Proxy orchestrator status through the Workbench's same-origin API."""
    try:
        service_token = getattr(request.app.state, "orchestrator_service_token", None)
        headers = {SERVICE_TOKEN_HEADER: service_token} if service_token else {}
        with urlopen(URLRequest(ORCHESTRATOR_STATUS_URL, headers=headers), timeout=2.0) as response:
            payload = decode_unique_json(response.read().decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("orchestrator returned a non-object response")
            return payload
    except (OSError, URLError, TimeoutError, ValueError, json.JSONDecodeError):
        return JSONResponse(
            status_code=503,
            content={
                "service": "aetherstack-flywheel-orchestrator",
                "status": "unavailable",
                "cycle_status": "unknown",
            },
        )


@app.post(API + "/guardrails/check")
async def guardrails_check(request: Request):
    """Proxy a tenant-authenticated check to Guardrails with a short-lived assertion."""
    try:
        length = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(400, "Invalid Content-Length") from None
    if length < 1 or length > 32_768:
        raise HTTPException(413, "Guardrails request must be between 1 byte and 32 KiB")
    raw_body = await request.body()
    if not raw_body or len(raw_body) > 32_768:
        raise HTTPException(413, "Guardrails request must be between 1 byte and 32 KiB")
    try:
        payload = decode_unique_json(raw_body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        raise HTTPException(400, "Guardrails request must be valid JSON") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "Guardrails request must be a JSON object")
    service_token = getattr(request.app.state, "guardrails_service_token", None)
    headers = {"Content-Type": "application/json"}
    if service_token:
        headers[SERVICE_TOKEN_HEADER] = service_token
    if request.app.state.auth_config.mode == "oidc_api":
        try:
            headers["X-AetherStack-Tenant-Assertion"] = mint_tenant_assertion(
                request.app.state.tenant_assertion_secret,
                subject=request.state.identity.subject,
                tenant_id=request.state.identity.tenant_id,
                audience="aetherstack-guardrails",
            )
        except TenantAssertionError:
            raise HTTPException(503, "Internal tenant assertion configuration is invalid") from None
    outbound = URLRequest(
        GUARDRAILS_CHECK_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(outbound, timeout=3.0) as response:
            result = decode_unique_json(response.read().decode("utf-8"))
            if not isinstance(result, dict):
                raise ValueError("guardrails response must be an object")
            return result
    except (OSError, URLError, TimeoutError, ValueError, json.JSONDecodeError):
        raise HTTPException(503, "Guardrails service unavailable") from None


def _tenant_assertion_header(request: Request, audience: str) -> dict[str, str]:
    if request.app.state.auth_config.mode != "oidc_api":
        return {}
    try:
        assertion = mint_tenant_assertion(
            request.app.state.tenant_assertion_secret,
            subject=request.state.identity.subject,
            tenant_id=request.state.identity.tenant_id,
            audience=audience,
        )
    except TenantAssertionError:
        raise HTTPException(503, "Internal tenant assertion configuration is invalid") from None
    return {"X-AetherStack-Tenant-Assertion": assertion}


def _chat_guardrail_prompt(payload: dict) -> str:
    if "tenant_id" in payload or "tenant_namespace" in payload:
        raise HTTPException(400, "Tenant identity is derived from the authenticated caller")
    if any(key in payload for key in ("tools", "tool_choice", "functions", "function_call", "parallel_tool_calls")):
        raise HTTPException(400, "Tool calls are not enabled on this guarded chat route")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages or len(messages) > 200:
        raise HTTPException(400, "messages must contain between 1 and 200 entries")
    flattened: list[str] = []
    for message in messages:
        if (
            not isinstance(message, dict)
            or message.get("role") not in {"system", "developer", "user", "assistant"}
            or set(message) - {"role", "content", "name"}
        ):
            raise HTTPException(400, "messages contain an unsupported role or shape")
        content = message.get("content")
        if isinstance(content, str):
            flattened.append(f"{message['role']}: {content}")
            continue
        if isinstance(content, list):
            chunks: list[str] = []
            for item in content:
                if not isinstance(item, dict) or item.get("type") != "text" or not isinstance(item.get("text"), str):
                    raise HTTPException(400, "Only text message content is supported on this guarded chat route")
                chunks.append(item["text"])
            flattened.append(f"{message['role']}: {' '.join(chunks)}")
            continue
        raise HTTPException(400, "message content must be text")
    prompt = "\n".join(flattened)
    if len(prompt.encode("utf-8")) > 14 * 1024:
        raise HTTPException(413, "Guarded prompt exceeds the 14 KiB precheck limit")
    return prompt


def _post_internal_json(url: str, payload: dict, headers: dict[str, str], timeout: float = 3.0) -> tuple[int, dict]:
    outbound = URLRequest(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urlopen(outbound, timeout=timeout) as response:
            raw_response = response.read(MAX_INTERNAL_JSON_RESPONSE_BYTES + 1)
            if len(raw_response) > MAX_INTERNAL_JSON_RESPONSE_BYTES:
                raise ValueError("service response exceeds the 64 KiB limit")
            result = decode_unique_json(raw_response.decode("utf-8"))
            if not isinstance(result, dict):
                raise ValueError("service response must be a JSON object")
            return response.status, result
    except HTTPError as exc:
        try:
            error_body = exc.read(MAX_INTERNAL_JSON_RESPONSE_BYTES + 1)
            if len(error_body) > MAX_INTERNAL_JSON_RESPONSE_BYTES:
                return exc.code, {"error": "service_error_response_too_large"}
            body = decode_unique_json(error_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            body = {"error": "upstream_error"}
        return exc.code, body if isinstance(body, dict) else {"error": "upstream_error"}


@app.post(API + "/chat/completions")
async def guarded_chat_completions(request: Request):
    """Guard an authenticated tenant's prompt, then stream a response from the Go router."""
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(400, "Invalid Content-Length") from None
    if content_length < 1 or content_length > 32 * 1024 * 1024:
        raise HTTPException(413, "Chat request must be between 1 byte and 32 MiB")
    raw_body = await request.body()
    if not raw_body or len(raw_body) > 32 * 1024 * 1024:
        raise HTTPException(413, "Chat request must be between 1 byte and 32 MiB")
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(400, "Chat request must be valid JSON") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "Chat request must be a JSON object")

    guardrail_headers = {
        **({SERVICE_TOKEN_HEADER: request.app.state.guardrails_service_token}
           if request.app.state.guardrails_service_token else {}),
        **_tenant_assertion_header(request, "aetherstack-guardrails"),
    }
    guardrail_payload = {"prompt": _chat_guardrail_prompt(payload)}
    if len(json.dumps(guardrail_payload, ensure_ascii=False).encode("utf-8")) > 32_768:
        raise HTTPException(413, "Guardrails precheck payload exceeds 32 KiB")
    try:
        guard_status, guard_result = await asyncio.to_thread(
            _post_internal_json,
            GUARDRAILS_CHECK_URL,
            guardrail_payload,
            guardrail_headers,
        )
    except (OSError, URLError, TimeoutError, ValueError):
        raise HTTPException(503, "Guardrails service unavailable") from None
    if guard_status != 200:
        raise HTTPException(503, "Guardrails service unavailable")
    if guard_result.get("allowed") is not True:
        return JSONResponse(status_code=403, content={"error": "guardrail_blocked", "guardrails": guard_result})

    # Do not allow a client-provided OpenAI user label to become a worker-side
    # tenant hint or a cross-tenant analytics key.
    payload.pop("user", None)
    router_headers = {
        "Content-Type": "application/json",
        "Accept": request.headers.get("accept", "application/json"),
        **({SERVICE_TOKEN_HEADER: request.app.state.router_service_token}
           if request.app.state.router_service_token else {}),
        **_tenant_assertion_header(request, "aetherstack-router"),
    }
    router_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    router_request = URLRequest(ROUTER_CHAT_URL, data=router_body, headers=router_headers, method="POST")
    try:
        upstream = await asyncio.to_thread(urlopen, router_request, timeout=190.0)
    except HTTPError as exc:
        error_body = exc.read(MAX_ROUTER_ERROR_RESPONSE_BYTES + 1)
        if len(error_body) > MAX_ROUTER_ERROR_RESPONSE_BYTES:
            error_body = json.dumps({"error": "router_error_response_too_large"}).encode("utf-8")
            status_code = 502
        else:
            status_code = exc.code
        return Response(
            content=error_body,
            status_code=status_code,
            media_type=exc.headers.get_content_type(),
            headers={"Cache-Control": "private, no-store"},
        )
    except (OSError, URLError, TimeoutError):
        raise HTTPException(503, "Router service unavailable") from None

    def chunks():
        try:
            while True:
                chunk = upstream.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            upstream.close()

    return StreamingResponse(
        chunks(),
        status_code=upstream.status,
        media_type=upstream.headers.get_content_type(),
        headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
    )


@app.post(API + "/decision-records", status_code=201)
def create_decision_record(request: Request, body: DecisionRecordCreate):
    """Persist a validated matched-policy record in the authenticated tenant."""
    try:
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT
        ).create(
            body, tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get(API + "/source-evidence/rights-trust-manifest-pin")
def get_source_evidence_rights_trust_manifest_pin(request: Request):
    try:
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).source_evidence_rights_trust_manifest_pin(tenant_id=request.state.identity.tenant_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post(API + "/source-evidence/rights-trust-manifest-pin", status_code=201)
def set_source_evidence_rights_trust_manifest_pin(
    request: Request, body: SourceEvidenceRightsTrustPinUpdate,
):
    if request.app.state.auth_config.mode != "oidc_api":
        raise HTTPException(403, "Rights trust-manifest pins require authenticated OIDC policy-owner review")
    authorization_role = _require_trial_role(request, SOURCE_RIGHTS_TRUST_PIN_ROLE)
    try:
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).record_source_evidence_rights_trust_manifest_pin(
            body, tenant_id=request.state.identity.tenant_id,
            actor_sub=request.state.identity.subject, authorization_role=authorization_role,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get(API + "/provider-review/package-pin-policy")
def get_provider_review_package_pin_policy(request: Request):
    try:
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).provider_review_manifest_pin_policy(tenant_id=request.state.identity.tenant_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post(API + "/provider-review/package-pin-policy", status_code=201)
def set_provider_review_package_pin_policy(
    request: Request, body: ProviderReviewManifestPinPolicyUpdate,
):
    if request.app.state.auth_config.mode != "oidc_api":
        raise HTTPException(403, "Provider-review package policy requires authenticated OIDC owner review")
    authorization_role = _require_trial_role(request, PROVIDER_REVIEW_PACKAGE_POLICY_ROLE)
    try:
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).record_provider_review_manifest_pin_policy(
            body, tenant_id=request.state.identity.tenant_id,
            actor_sub=request.state.identity.subject, authorization_role=authorization_role,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post(API + "/decision-preregistrations", status_code=201)
def create_decision_preregistration(request: Request, body: DecisionPreregistrationCreate):
    return DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    ).create_preregistration(
        body, tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject
    )


@app.get(API + "/decision-records")
def list_decision_records(request: Request, limit: int = 25):
    if not 1 <= limit <= 100:
        raise HTTPException(422, "limit must be between 1 and 100")
    return {
        "records": DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).list(
            limit, tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject
        )
    }


@app.get(API + "/decision-records/feedback-report")
def decision_feedback_report(request: Request):
    return DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    ).feedback_report(
        tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject
    )


@app.get(API + "/decision-records/recommendation-feedback-package/trust-status")
def recommendation_feedback_package_trust_status():
    """Report runtime pin readiness without implying independent pin-origin authentication."""
    from scripts.build_recommendation_feedback_package import PIN_APPROVAL_TRUST_SHA_ENV
    from scripts.verify_operator_preflight_trust_root_pin import PIN_FILE_ENV, verify_pin_file

    expected_sha256 = os.environ.get(PIN_APPROVAL_TRUST_SHA_ENV, "")
    pin_path = os.environ.get(PIN_FILE_ENV, "")
    response = {
        "status": "not_configured",
        "runtime_pin_file_configured": bool(pin_path),
        "runtime_pin_digest_configured": bool(expected_sha256),
        "runtime_pin_content_verified": False,
        "trust_manifest_sha256": expected_sha256 if re.fullmatch(r"[0-9a-f]{64}", expected_sha256) else None,
        "pin_origin_independently_authenticated": False,
        "signed_preflight_reports_can_be_verified": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    if not pin_path or not expected_sha256:
        return JSONResponse(content=response, headers={"Cache-Control": "no-store"})
    try:
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise ValueError("runtime_preflight_trust_manifest_digest_invalid")
        pin_report = verify_pin_file(Path(pin_path), expected_sha256)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return JSONResponse(content={**response, "status": "blocked", "reason": str(exc)},
                            headers={"Cache-Control": "no-store"})
    return JSONResponse(content={
        **response,
        "status": pin_report["status"],
        "runtime_pin_content_verified": True,
        "signed_preflight_reports_can_be_verified": True,
        "trust_manifest_sha256": pin_report["trust_manifest_sha256"],
        "runtime_pin_file_sha256": pin_report["pin_file_sha256"],
        "runtime_pin_expires_at": pin_report["expires_at"],
        "runtime_pin_mount_read_only": pin_report["mount"]["runtime_read_only"],
        "pin_origin_independently_authenticated": False,
    }, headers={"Cache-Control": "no-store"})


@app.post(API + "/decision-records/{record_id}/recommendation-feedback-package/review")
def review_recommendation_feedback_package(
    request: Request, record_id: str, body: RecommendationFeedbackPackageReviewRequest,
):
    """Replay a tenant decision's package linkage from exact caller-supplied JSON bytes."""
    _require_trial_role(request, "aetherstack:trial:decision-owner")
    identity = request.state.identity
    store = DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    )
    if store.get(record_id, tenant_id=identity.tenant_id, actor_sub=identity.subject) is None:
        raise HTTPException(404, "Decision record not found")
    current_packet = store.decision_review_packet(
        record_id, tenant_id=identity.tenant_id, actor_sub=identity.subject,
    )
    if current_packet is None:
        raise HTTPException(404, "Decision record not found")

    from jsonschema import ValidationError as JsonSchemaValidationError
    from scripts.verify_recommendation_feedback_package import verify_package
    artifacts = {
        "package": body.package_json,
        "trial-input-manifest": body.trial_input_manifest_json,
        "trial-input-preflight": body.source_preflight_json,
        "decision-outcome-preflight": body.outcome_preflight_json,
        "outcome-evidence": body.outcome_evidence_json,
        "review-packet-before": body.review_packet_before_json,
        "review-packet-after": body.review_packet_after_json,
    }
    signed_preflight_artifacts = {
        "preflight_trust_manifest_json": ("preflight-trust-manifest", "preflight_trust_manifest_path"),
        "preflight_pin_approval_receipt_json": ("preflight-pin-approval-receipt", "preflight_pin_approval_receipt_path"),
        "preflight_pin_approval_signature_json": ("preflight-pin-approval-signature", "preflight_pin_approval_signature_path"),
        "preflight_pin_approval_public_key_json": ("preflight-pin-approval-public-key", "preflight_pin_approval_public_key_path"),
        "preflight_pin_approval_trust_manifest_json": ("preflight-pin-approval-trust-manifest", "preflight_pin_approval_trust_manifest_path"),
        "preflight_trust_manifest_rollover_packet_json": ("preflight-trust-manifest-rollover-packet", "preflight_trust_manifest_rollover_packet_path"),
        "source_preflight_signature_json": ("source-preflight-signature", "source_preflight_signature_path"),
        "source_preflight_signer_public_key_json": ("source-preflight-signer-public-key", "source_preflight_signer_public_key_path"),
        "outcome_preflight_signature_json": ("outcome-preflight-signature", "outcome_preflight_signature_path"),
        "outcome_preflight_signer_public_key_json": ("outcome-preflight-signer-public-key", "outcome_preflight_signer_public_key_path"),
    }
    signed_preflight_values = {
        attribute: getattr(body, attribute) for attribute in signed_preflight_artifacts
    }
    deployment_provenance_artifacts = {
        "deployment_pin_provenance_receipt_json": ("deployment-pin-provenance-receipt", "deployment_pin_provenance_receipt_path"),
        "deployment_pin_provenance_signature_json": ("deployment-pin-provenance-signature", "deployment_pin_provenance_signature_path"),
        "deployment_pin_provenance_public_key_json": ("deployment-pin-provenance-public-key", "deployment_pin_provenance_public_key_path"),
        "deployment_pin_provenance_trust_manifest_json": ("deployment-pin-provenance-trust-manifest", "deployment_pin_provenance_trust_manifest_path"),
    }
    deployment_provenance_values = {
        attribute: getattr(body, attribute) for attribute in deployment_provenance_artifacts
    }
    try:
        supplied_signed_preflight_count = sum(value is not None for value in signed_preflight_values.values())
        if supplied_signed_preflight_count not in (0, len(signed_preflight_values)):
            raise ValueError("preflight_signature_inputs_must_be_supplied_together")
        supplied_deployment_provenance_count = sum(value is not None for value in deployment_provenance_values.values())
        if supplied_deployment_provenance_count not in (0, len(deployment_provenance_values)):
            raise ValueError("deployment_pin_provenance_inputs_must_be_supplied_together")
        with tempfile.TemporaryDirectory(prefix="aetherstack-feedback-review-") as temp_dir:
            paths = {}
            verification_inputs = {}
            for name, content in artifacts.items():
                raw = content.encode("utf-8")
                if len(raw) > 32 * 1024 * 1024:
                    raise ValueError("package_artifact_exceeds_size_limit")
                path = Path(temp_dir) / f"{name}.json"
                path.write_bytes(raw)
                paths[name] = path
            for attribute, (name, argument) in signed_preflight_artifacts.items():
                content = signed_preflight_values[attribute]
                if content is None:
                    continue
                raw = content.encode("utf-8")
                if len(raw) > 32 * 1024 * 1024:
                    raise ValueError("package_artifact_exceeds_size_limit")
                path = Path(temp_dir) / f"{name}.json"
                path.write_bytes(raw)
                verification_inputs[argument] = path
            for attribute, (name, argument) in deployment_provenance_artifacts.items():
                content = deployment_provenance_values[attribute]
                if content is None:
                    continue
                raw = content.encode("utf-8")
                if len(raw) > 32 * 1024 * 1024:
                    raise ValueError("package_artifact_exceeds_size_limit")
                path = Path(temp_dir) / f"{name}.json"
                path.write_bytes(raw)
                verification_inputs[argument] = path
            before = decode_unique_json(body.review_packet_before_json)
            after = decode_unique_json(body.review_packet_after_json)
            if (not isinstance(before, dict) or not isinstance(after, dict)
                    or before.get("tenant_id") != identity.tenant_id
                    or after.get("tenant_id") != identity.tenant_id
                    or before.get("record_id") != record_id or after.get("record_id") != record_id):
                raise ValueError("review_packets_do_not_match_authenticated_tenant_record")
            authoritative_fields = (
                "review_basis_sha256", "review_basis_feedback_cursor", "record",
                "feedback_events", "evidence_origin_mappings",
            )
            if any(after.get(field) != current_packet.get(field) for field in authoritative_fields):
                raise ValueError("review_packet_after_not_current_tenant_audit_snapshot")
            report = verify_package(
                package_path=paths["package"],
                trial_input_manifest_path=paths["trial-input-manifest"],
                source_preflight_path=paths["trial-input-preflight"],
                outcome_preflight_path=paths["decision-outcome-preflight"],
                outcome_evidence_path=paths["outcome-evidence"],
                review_packet_before_path=paths["review-packet-before"],
                review_packet_after_path=paths["review-packet-after"],
                **verification_inputs,
            )
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError, JsonSchemaValidationError) as exc:
        raise HTTPException(422, f"Recommendation feedback package review failed: {str(exc)}") from None
    return JSONResponse(content={
        **report,
        "record_id": record_id,
        "tenant_scoped_review": True,
        "review_is_read_only": True,
        "input_artifacts_are_caller_supplied": True,
        "after_packet_matches_current_audit_snapshot": True,
    }, headers={"Cache-Control": "no-store"})


@app.get(API + "/decision-records/feedback-report/export")
def export_decision_feedback_report(request: Request):
    identity = request.state.identity
    store = DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    )
    report = store.feedback_report(tenant_id=identity.tenant_id, actor_sub=identity.subject)
    report_sha256 = decision_feedback_canonical_digest(report)
    audit_event = store.record_feedback_report_export(
        tenant_id=identity.tenant_id, actor_sub=identity.subject, report_sha256=report_sha256,
    )
    artifact = create_decision_feedback_export(identity.tenant_id, report, audit_event=audit_event)
    return JSONResponse(
        content=artifact,
        headers={"Content-Disposition": 'attachment; filename="aetherstack-decision-feedback-v1.json"'},
    )


@app.get(API + "/decision-records/feedback-report/audit-proofs/{audit_id}")
def get_decision_feedback_audit_proof(request: Request, audit_id: int, report_sha256: str):
    identity = request.state.identity
    store = DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    )
    try:
        proof = store.feedback_report_audit_proof(
            tenant_id=identity.tenant_id, audit_id=audit_id, report_sha256=report_sha256,
        )
    except AuditChainIntegrityError:
        raise HTTPException(503, "Decision audit proof unavailable") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if proof is None:
        raise HTTPException(404, "Feedback export audit proof not found")
    return JSONResponse(content=proof, headers={"Cache-Control": "no-store"})


@app.get(API + "/decision-records/calibration-artifact")
def export_decision_calibration_artifact(request: Request):
    try:
        artifact = DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
            trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
        ).calibration_artifact(
            tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return JSONResponse(
        content=artifact,
        headers={"Content-Disposition": 'attachment; filename="aetherstack-cohort-calibration-v1.json"'},
    )


@app.get(API + "/decision-records/{record_id}/review-packet")
def export_decision_review_packet(request: Request, record_id: str):
    try:
        packet = DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
            trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
        ).decision_review_packet(
            record_id, tenant_id=request.state.identity.tenant_id,
            actor_sub=request.state.identity.subject,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if packet is None:
        raise HTTPException(404, "Decision record not found")
    return JSONResponse(
        content=packet,
        headers={"Content-Disposition": f'attachment; filename="decision-review-{packet["record_id"]}.json"'},
    )


@app.get(API + "/decision-records/{record_id}")
def get_decision_record(request: Request, record_id: str):
    record = DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
    ).get(
        record_id, tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject
    )
    if record is None:
        raise HTTPException(404, "Decision record not found")
    return record


@app.get(API + "/decision-records/{record_id}/review-packet")
def export_decision_review_packet(request: Request, record_id: str):
    try:
        packet = DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
            trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
        ).decision_review_packet(
            record_id, tenant_id=request.state.identity.tenant_id,
            actor_sub=request.state.identity.subject,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if packet is None:
        raise HTTPException(404, "Decision record not found")
    return JSONResponse(
        content=packet,
        headers={"Content-Disposition": f'attachment; filename="decision-review-{packet["record_id"]}.json"'},
    )


@app.post(API + "/decision-records/{record_id}/operator-decision", status_code=201)
def append_operator_decision(request: Request, record_id: str, body: OperatorDecision):
    authorization_role = _require_trial_role(request, "aetherstack:trial:decision-owner")
    store = DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    )
    if body.reviewed_packet_basis_sha256 is not None:
        packet = store.decision_review_packet(
            record_id, tenant_id=request.state.identity.tenant_id,
            actor_sub=request.state.identity.subject,
        )
        if packet is None:
            raise HTTPException(404, "Decision record not found")
        if (body.reviewed_packet_basis_sha256 != packet["review_basis_sha256"]
                or body.review_basis_feedback_cursor != packet["review_basis_feedback_cursor"]):
            raise HTTPException(409, "Decision review packet is stale; reopen and export the latest packet")
        reviewed_bundle_verifications = sorted({
            json.dumps(event["current_provider_review_bundle_verification"], sort_keys=True, separators=(",", ":"))
            for event in packet["feedback_events"]
            if event.get("action") == "decision_record.outcome"
            and isinstance(event.get("current_provider_review_bundle_verification"), dict)
            and event["current_provider_review_bundle_verification"].get("status") == "accepted_for_record_preregistration"
            and isinstance(event["current_provider_review_bundle_verification"].get("bundle_sha256"), str)
        })
        reviewed_bundle_verifications = [json.loads(value) for value in reviewed_bundle_verifications]
        reviewed_bundle_verifications.sort(key=lambda item: item["bundle_sha256"])
        reviewed_bundles = sorted({item["bundle_sha256"] for item in reviewed_bundle_verifications})
    else:
        reviewed_bundles = []
        reviewed_bundle_verifications = []
    try:
        event = store.append_operator_event(
            record_id, tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject,
            action="decision_record.operator_decision",
            details={**body.model_dump(mode="json", exclude_none=True),
                     "reviewed_provider_review_bundle_sha256s": reviewed_bundles,
                     "reviewed_provider_review_bundle_verifications": reviewed_bundle_verifications,
                     "authorization_role": authorization_role},
        )
    except StaleDecisionReviewPacket as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if event is None:
        raise HTTPException(404, "Decision record not found")
    return event


@app.post(API + "/decision-records/{record_id}/outcomes/preflight")
def preflight_decision_outcome(request: Request, record_id: str, body: DecisionOutcome):
    """Preview outcome evidence against the saved tenant record without appending it."""
    _require_trial_role(request, "aetherstack:trial:outcome-reviewer")
    try:
        report = DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
            trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
        ).preflight_operator_outcome(
            record_id, tenant_id=request.state.identity.tenant_id,
            details=body.model_dump(mode="json"),
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if report is None:
        raise HTTPException(404, "Decision record not found")
    return report


@app.post(API + "/decision-records/{record_id}/outcomes", status_code=201)
def append_decision_outcome(request: Request, record_id: str, body: DecisionOutcome):
    authorization_role = _require_trial_role(request, "aetherstack:trial:outcome-reviewer")
    try:
        event = DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT
        ).append_operator_event(
            record_id, tenant_id=request.state.identity.tenant_id, actor_sub=request.state.identity.subject,
            action="decision_record.outcome",
            details={**body.model_dump(mode="json"), "authorization_role": authorization_role},
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if event is None:
        raise HTTPException(404, "Decision record not found")
    return event


@app.get(API + "/evidence/federated-report")
def federated_evidence_report():
    """Return a fresh, read-only local validation/comparability report; never fetch sources."""
    try:
        return build_federated_report(
            repository_root=ROOT,
            records_dir=ROOT / "data/exports/federated-evidence",
        )
    except (EvidenceRecordError, OSError):
        raise HTTPException(503, "Federated evidence report unavailable") from None


@app.get(API + "/evidence/federated-export-status")
def federated_export_status():
    """Expose compact export health without returning file names or evidence details."""
    try:
        diagnostic = diagnose_federated_exports(
            repository_root=ROOT,
            records_dir=ROOT / "data/exports/federated-evidence",
        )
    except (EvidenceRecordError, OSError, ValueError):
        raise HTTPException(503, "Federated export status unavailable") from None
    return {
        "schema": "aetherstack.federated-export-status/1",
        "status": "clear" if diagnostic["diagnostic_count"] == 0 else "attention",
        "record_count": diagnostic["record_count"],
        "diagnostic_count": diagnostic["diagnostic_count"],
        "error_count": diagnostic["error_count"],
        "warning_count": diagnostic["warning_count"],
        "alert_triggered": diagnostic["alert_triggered"],
        "aggregate_status_sha256": diagnostic["aggregate_status_sha256"],
        "read_only": True,
        "claims_allowed_true_count": diagnostic["claims_allowed_true_count"],
        "decision_review_eligible_count": diagnostic["decision_review_eligible_count"],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
    }


def _private_evidence_audit() -> DecisionRecordStore:
    audit = DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT)
    integrity = audit.verify_audit_chain()
    if not integrity["valid"]:
        raise AuditChainIntegrityError(
            f"private evidence audit chain is invalid at event {integrity['invalid_event_id']}"
        )
    return audit


@app.post(API + "/private-evidence", status_code=201)
async def import_private_evidence(request: Request):
    """Store exact validated evidence bytes in the caller's verified tenant namespace."""
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Private evidence uploads require application/json")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            declared_length = int(content_length)
            if declared_length < 0:
                raise HTTPException(400, "Invalid Content-Length")
            if declared_length > MAX_PRIVATE_EVIDENCE_BYTES:
                raise HTTPException(413, "Private evidence exceeds the 4 MiB limit")
        except ValueError:
            raise HTTPException(400, "Invalid Content-Length") from None
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_PRIVATE_EVIDENCE_BYTES:
            raise HTTPException(413, "Private evidence exceeds the 4 MiB limit")
        chunks.extend(chunk)
    raw = bytes(chunks)
    try:
        audit = _private_evidence_audit()
        receipt = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).import_record(
            request.state.identity.tenant_id,
            raw,
            request.headers.get("X-AetherStack-Content-SHA256", ""),
        )
        audit.record_private_evidence_action(
            actor_sub=request.state.identity.subject,
            tenant_id=request.state.identity.tenant_id,
            action="private_evidence.import",
            record_id=receipt["record_sha256"],
        )
    except PrivateEvidenceError as exc:
        raise HTTPException(422, str(exc)) from None
    except OSError:
        raise HTTPException(503, "Private evidence storage unavailable") from None
    return receipt


@app.post(API + "/private-evidence/bundles", status_code=201)
async def import_private_evidence_bundle(request: Request):
    """Store a bounded opaque artifact bundle in the authenticated tenant namespace."""
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Private evidence bundles require application/json")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            declared_length = int(content_length)
            if declared_length < 0:
                raise HTTPException(400, "Invalid Content-Length")
            if declared_length > MAX_PRIVATE_EVIDENCE_BYTES:
                raise HTTPException(413, "Private evidence bundle exceeds the 4 MiB limit")
        except ValueError:
            raise HTTPException(400, "Invalid Content-Length") from None
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_PRIVATE_EVIDENCE_BYTES:
            raise HTTPException(413, "Private evidence bundle exceeds the 4 MiB limit")
        chunks.extend(chunk)
    try:
        audit = _private_evidence_audit()
        receipt = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).import_bundle(
            request.state.identity.tenant_id, bytes(chunks),
            request.headers.get("X-AetherStack-Content-SHA256", ""),
        )
        audit.record_private_evidence_action(
            actor_sub=request.state.identity.subject, tenant_id=request.state.identity.tenant_id,
            action="private_evidence.bundle_import", record_id=receipt["bundle_sha256"],
        )
    except PrivateEvidenceError as exc:
        raise HTTPException(422, str(exc)) from None
    except OSError:
        raise HTTPException(503, "Private evidence bundle storage unavailable") from None
    return receipt


@app.get(API + "/private-evidence/bundles/{bundle_sha256}")
def get_private_evidence_bundle(request: Request, bundle_sha256: str):
    try:
        audit = _private_evidence_audit()
        tenant_id = request.state.identity.tenant_id
        bundle = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).get_bundle(tenant_id, bundle_sha256)
        if bundle is None:
            raise HTTPException(404, "Private evidence bundle not found")
        audit.record_private_evidence_action(
            actor_sub=request.state.identity.subject, tenant_id=tenant_id,
            action="private_evidence.bundle_export", record_id=bundle_sha256,
        )
    except PrivateEvidenceError:
        raise HTTPException(503, "Private evidence bundle integrity check failed") from None
    except OSError:
        raise HTTPException(503, "Private evidence bundle storage unavailable") from None
    return bundle


@app.get(API + "/private-evidence/bundles/{bundle_sha256}/reconciliations")
def get_private_evidence_bundle_reconciliation_history(
    request: Request, bundle_sha256: str, limit: int = 25,
    before_audit_id: int | None = None,
):
    """Return tenant-scoped provider-review attempts and current-basis status."""
    tenant_id = request.state.identity.tenant_id
    try:
        if PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).get_bundle(tenant_id, bundle_sha256) is None:
            raise HTTPException(404, "Private evidence bundle not found")
        audit = _private_evidence_audit()
        audit.record_private_evidence_action(
            actor_sub=request.state.identity.subject,
            tenant_id=tenant_id,
            action="private_evidence.bundle_reconciliation_history",
            record_id=bundle_sha256,
        )
        history = DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).provider_review_bundle_reconciliation_history(
            bundle_sha256, tenant_id=tenant_id, limit=limit,
            before_audit_id=before_audit_id,
        )
    except HTTPException:
        raise
    except AuditChainIntegrityError:
        raise HTTPException(503, "Tenant evidence audit chain integrity check failed") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except OSError:
        raise HTTPException(503, "Tenant bundle history is unavailable") from None
    return JSONResponse(history, headers={"Cache-Control": "private, no-store"})


@app.post(API + "/private-evidence/bundles/{bundle_sha256}/retention/verify")
def verify_private_evidence_bundle_retention_receipt(
    request: Request, bundle_sha256: str, body: ProviderReviewRetentionVerifyRequest,
):
    """Verify tenant-held retention evidence without contacting or trusting a provider."""
    identity = request.state.identity
    if (request.app.state.auth_config.mode != "oidc_api"
            or PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE not in identity.roles):
        raise HTTPException(403, "The provider-review package reviewer OIDC role is required")
    if not re.fullmatch(r"[0-9a-f]{64}", bundle_sha256):
        raise HTTPException(404, "Private evidence bundle not found")
    try:
        audit = _private_evidence_audit()
        tenant_id = identity.tenant_id
        bundle = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).get_bundle(tenant_id, bundle_sha256)
        if bundle is None:
            raise HTTPException(404, "Private evidence bundle not found")
        audit.record_private_evidence_action(
            actor_sub=identity.subject, tenant_id=tenant_id,
            action="private_evidence.bundle_retention_receipt_verification",
            record_id=bundle_sha256,
        )
    except HTTPException:
        raise
    except PrivateEvidenceError:
        raise HTTPException(503, "Private evidence bundle integrity check failed") from None
    except (AuditChainIntegrityError, OSError):
        raise HTTPException(503, "Tenant evidence audit or bundle storage is unavailable") from None

    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from scripts.provider_review_checkpoint_retention import read_object, verify_receipt
        from scripts.restore_private_evidence_bundle import restore_bundle

        with tempfile.TemporaryDirectory(prefix="aetherstack-provider-retention-") as temp_root:
            package_root = Path(temp_root) / "restored"
            restore_bundle(bundle, package_root)
            receipt_path = _governance_file(package_root, body.receipt_artifact)
            signature_path = _governance_file(package_root, body.signature_artifact)
            checkpoint_path = _governance_file(package_root, body.checkpoint_artifact)
            export_path = _governance_file(package_root, body.export_artifact)
            public_key_path = _governance_file(package_root, body.service_public_key_artifact)
            public_key_bytes = public_key_path.read_bytes()
            if hashlib.sha256(public_key_bytes).hexdigest() != body.service_public_key_sha256:
                raise ValueError("provider_review_retention_service_public_key_digest_mismatch")
            public_key = serialization.load_pem_public_key(public_key_bytes)
            if not isinstance(public_key, Ed25519PublicKey):
                raise ValueError("provider_review_retention_requires_ed25519_public_key")
            last_seen_path = (_governance_file(package_root, body.last_seen_pin_artifact)
                              if body.last_seen_pin_artifact else None)
            report = verify_receipt(
                read_object(receipt_path), read_object(signature_path),
                read_object(checkpoint_path), read_object(export_path),
                public_key=public_key, expected_service_id=body.expected_service_id,
                expected_tenant_id=tenant_id, expected_bundle_sha256=body.provider_bundle_sha256,
                last_seen=read_object(last_seen_path) if last_seen_path else None,
            )
    except HTTPException:
        raise
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(422, str(exc)) from None
    return JSONResponse(report, headers={"Cache-Control": "private, no-store"})


@app.post(API + "/private-evidence/bundles/{bundle_sha256}/reconcile")
def reconcile_private_evidence_bundle(
    request: Request, bundle_sha256: str, body: ProviderReviewBundleReconcileRequest,
):
    """Verify one stored provider-review bundle against tenant policy and audit the attempt."""
    identity = request.state.identity
    if (request.app.state.auth_config.mode != "oidc_api"
            or PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE not in identity.roles):
        raise HTTPException(403, "The provider-review package reviewer OIDC role is required")
    if not re.fullmatch(r"[0-9a-f]{64}", bundle_sha256):
        raise HTTPException(404, "Private evidence bundle not found")
    try:
        audit = _private_evidence_audit()
        tenant_id = identity.tenant_id
        policy = audit.provider_review_manifest_pin_policy(tenant_id=tenant_id)
        downloaded = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).get_bundle(tenant_id, bundle_sha256)
        if downloaded is None:
            raise HTTPException(404, "Private evidence bundle not found")
        preregistration = audit.trial_preregistration_binding(
            body.preregistration_id, tenant_id=tenant_id)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (AuditChainIntegrityError, OSError):
        raise HTTPException(503, "Tenant evidence audit or bundle storage is unavailable") from None

    try:
        from scripts.restore_private_evidence_bundle import restore_bundle
        from scripts.reconcile_provider_review_package import reconcile_package

        with tempfile.TemporaryDirectory(prefix="aetherstack-provider-review-") as temp_root:
            package_root = Path(temp_root) / "restored"
            restore_bundle(downloaded, package_root)

            def artifact(name: str | None) -> Path | None:
                return _governance_file(package_root, name) if name is not None else None

            report = reconcile_package(package_root=package_root,
                review_path=_governance_file(package_root, body.review_artifact),
                require_manifest_pin=bool(policy["require_manifest_pin"]),
                expected_tenant_id=tenant_id,
                rights_trust_manifest_path=artifact(body.rights_trust_manifest_artifact),
                rights_trust_manifest_sha256=body.rights_trust_manifest_sha256,
                capture_trust_manifest_path=artifact(body.capture_trust_manifest_artifact),
                capture_trust_manifest_sha256=body.capture_trust_manifest_sha256,
                identity_authority_public_key_path=artifact(body.identity_authority_public_key_artifact),
                identity_trust_manifest_path=artifact(body.identity_trust_manifest_artifact),
                identity_trust_manifest_sha256=body.identity_trust_manifest_sha256,
                revocation_registry_receipt_path=artifact(body.revocation_registry_receipt_artifact),
                revocation_registry_signature_path=artifact(body.revocation_registry_signature_artifact))
        report["evaluation_binding"] = preregistration
        latest_policy = audit.provider_review_manifest_pin_policy(tenant_id=tenant_id)
        if (latest_policy["sequence"], latest_policy["policy_sha256"]) != (
                policy["sequence"], policy["policy_sha256"]):
            policy = latest_policy
            raise ValueError("provider_review_manifest_pin_policy_changed_during_reconciliation")
        report_bytes = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
        review_event = audit.record_provider_review_bundle_reconciliation(
            actor_sub=identity.subject, tenant_id=tenant_id, bundle_sha256=bundle_sha256,
            preregistration_id=preregistration["preregistration_id"],
            preregistration_sha256=preregistration["preregistration_sha256"],
            policy_sequence=policy["sequence"], policy_sha256=policy["policy_sha256"],
            outcome="accepted", reason_code=None, report_sha256=hashlib.sha256(report_bytes).hexdigest(),
            authorization_role=PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE)
        return JSONResponse({"outcome": "accepted", "bundle_sha256": bundle_sha256,
            "review_report": report, "audit": review_event,
            "evidence_use_authorized": False, "production_access_granted": False},
            headers={"Cache-Control": "private, no-store"})
    except AuditChainIntegrityError:
        raise HTTPException(503, "Tenant evidence audit chain changed during reconciliation") from None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        candidate = str(exc).split(":", 1)[0].strip()
        reason_code = candidate if re.fullmatch(r"[a-z0-9_]{1,100}", candidate) else "provider_review_reconciliation_failed"
        try:
            latest_policy = audit.provider_review_manifest_pin_policy(tenant_id=tenant_id)
            if (latest_policy["sequence"], latest_policy["policy_sha256"]) != (
                    policy["sequence"], policy["policy_sha256"]):
                policy = latest_policy
                reason_code = "provider_review_manifest_pin_policy_changed_during_reconciliation"
            review_event = audit.record_provider_review_bundle_reconciliation(
                actor_sub=identity.subject, tenant_id=tenant_id, bundle_sha256=bundle_sha256,
                preregistration_id=preregistration["preregistration_id"],
                preregistration_sha256=preregistration["preregistration_sha256"],
                policy_sequence=policy["sequence"], policy_sha256=policy["policy_sha256"],
                outcome="rejected", reason_code=reason_code, report_sha256=None,
                authorization_role=PROVIDER_REVIEW_PACKAGE_REVIEWER_ROLE)
        except (AuditChainIntegrityError, OSError, ValueError):
            raise HTTPException(503, "Rejection could not be safely added to the tenant audit chain") from None
        return JSONResponse({"outcome": "rejected", "bundle_sha256": bundle_sha256,
            "reason_code": reason_code, "audit": review_event,
            "evidence_use_authorized": False, "production_access_granted": False},
            status_code=422, headers={"Cache-Control": "private, no-store"})


@app.get(API + "/private-evidence")
def list_private_evidence(request: Request):
    try:
        audit = _private_evidence_audit()
        store = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT)
        tenant_id = request.state.identity.tenant_id
        records = store.list_records(tenant_id)
        for record in records:
            record["decision_source_reference"] = store.decision_source_reference(
                tenant_id, record["record_sha256"], DECISION_SOURCE_ROOT
            )
        audit.record_private_evidence_action(
            actor_sub=request.state.identity.subject,
            tenant_id=request.state.identity.tenant_id,
            action="private_evidence.list",
            record_id=None,
        )
    except PrivateEvidenceError:
        raise HTTPException(503, "Private evidence index unavailable") from None
    except OSError:
        raise HTTPException(503, "Private evidence storage unavailable") from None
    return {"records": records}


@app.post(API + "/private-evidence/compare")
def compare_private_evidence(request: Request, body: PrivateEvidenceCompareRequest):
    """Compare two source-pinned records inside the caller's verified tenant."""
    left, right = body.left, body.right
    if left == right or any(
        len(digest) != 64 or any(character not in "0123456789abcdefABCDEF" for character in digest)
        for digest in (left, right)
    ):
        raise HTTPException(422, "left and right must be distinct 64-character SHA-256 values")
    identity = request.state.identity
    try:
        audit = _private_evidence_audit()
        store = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT)
        records = []
        source_checks = []
        for digest in (left.lower(), right.lower()):
            if not store.has_validated_record(identity.tenant_id, digest):
                raise HTTPException(404, "Evidence record not found in this tenant")
            raw = store.get_record(identity.tenant_id, digest)
            if raw is None:
                raise HTTPException(404, "Evidence record not found in this tenant")
            record = validate_evidence_record(raw, schema_path=ROOT / "vision/schemas/evidence-record-v1.schema.json")
            records.append(record)
            source_checks.append(_verify_local_github_source(record, ROOT))
        comparison = compare_evidence_records(*records, source_checks=tuple(source_checks))
        audit.record_private_evidence_action(
            actor_sub=identity.subject, tenant_id=identity.tenant_id,
            action="private_evidence.compare", record_id=f"{left.lower()}:{right.lower()}",
        )
    except HTTPException:
        raise
    except (AuditChainIntegrityError, EvidenceRecordError, PrivateEvidenceError, OSError):
        raise HTTPException(503, "Private evidence comparison unavailable") from None
    return {
        "left_record_id": records[0]["record_id"],
        "right_record_id": records[1]["record_id"],
        "left_source_check": source_checks[0],
        "right_source_check": source_checks[1],
        **comparison,
    }


@app.get(API + "/private-evidence/{record_sha256}")
def get_private_evidence(request: Request, record_sha256: str):
    try:
        audit = _private_evidence_audit()
        raw = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).get_record(
            request.state.identity.tenant_id, record_sha256
        )
        if raw is not None:
            audit.record_private_evidence_action(
                actor_sub=request.state.identity.subject,
                tenant_id=request.state.identity.tenant_id,
                action="private_evidence.export",
                record_id=record_sha256,
            )
    except PrivateEvidenceError:
        raise HTTPException(503, "Private evidence integrity check failed") from None
    except OSError:
        raise HTTPException(503, "Private evidence storage unavailable") from None
    if raw is None:
        raise HTTPException(404, "Private evidence record not found")
    return Response(content=raw, media_type="application/json")


@app.delete(API + "/private-evidence/{record_sha256}", status_code=204)
def delete_private_evidence(request: Request, record_sha256: str):
    try:
        audit = _private_evidence_audit()
        deleted = PrivateEvidenceStore(PRIVATE_EVIDENCE_ROOT, ROOT).delete_record(
            request.state.identity.tenant_id, record_sha256
        )
        if not deleted:
            raise HTTPException(404, "Private evidence record not found")
        audit.record_private_evidence_action(
            actor_sub=request.state.identity.subject,
            tenant_id=request.state.identity.tenant_id,
            action="private_evidence.delete",
            record_id=record_sha256,
        )
    except AuditChainIntegrityError:
        raise
    except PrivateEvidenceError:
        raise HTTPException(503, "Private evidence integrity check failed") from None
    except OSError:
        raise HTTPException(503, "Private evidence storage unavailable") from None
    return Response(status_code=204)


@app.get(API + "/trial/readiness")
def matched_trial_readiness():
    """Report protocol completeness only; never attest to permissions or execution approval."""
    try:
        return inspect_protocol(DEFAULT_PROTOCOL)
    except (OSError, UnicodeDecodeError, ValueError):
        raise HTTPException(503, "Matched trial protocol readiness unavailable") from None


@app.get(API + "/trial/readiness/evidence-references")
def list_trial_readiness_evidence_references(request: Request):
    identity = request.state.identity
    try:
        readiness = inspect_protocol(DEFAULT_PROTOCOL)
        references = DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).trial_readiness_evidence_references(
            tenant_id=identity.tenant_id, protocol_sha256=readiness["protocol_sha256"],
        )
    except AuditChainIntegrityError:
        raise HTTPException(503, "Readiness audit chain verification failed") from None
    except (OSError, UnicodeDecodeError, ValueError):
        raise HTTPException(503, "Readiness evidence references unavailable") from None
    can_record_owners = sorted(
        owner for owner, role in TRIAL_READINESS_OWNER_ROLES.items()
        if request.app.state.auth_config.mode == "oidc_api" and role in identity.roles
    )
    latest_by_action = {}
    for reference in references["references"]:
        key = (reference["field_name"], reference["owner"])
        if key not in latest_by_action or reference["audit_id"] > latest_by_action[key]["audit_id"]:
            latest_by_action[key] = reference
    coverage = []
    for action in readiness["next_actions"]:
        for owner in action["owners"]:
            latest = latest_by_action.get((action["field"], owner))
            coverage.append({
                "field_name": action["field"],
                "owner": owner,
                "guidance": action["guidance"],
                "reference_count": sum(
                    reference["field_name"] == action["field"] and reference["owner"] == owner
                    for reference in references["references"]
                ),
                "latest_source_check_status": latest["source_check_status"] if latest else "no_reference",
                "latest_source_bytes_verified": latest["source_bytes_verified"] if latest else False,
                "latest_audit_id": latest["audit_id"] if latest else None,
            })
    latest_verified = sum(item["latest_source_bytes_verified"] for item in coverage)
    covered = sum(item["reference_count"] > 0 for item in coverage)
    return {
        **references,
        "can_record_owners": can_record_owners,
        "coverage": coverage,
        "coverage_summary": {
            "open_owner_actions": len(coverage),
            "actions_with_references": covered,
            "actions_without_references": len(coverage) - covered,
            "latest_byte_pins_verified": latest_verified,
            "latest_byte_pins_unverified": covered - latest_verified,
            "historical_references": len(references["references"]),
        },
        "note": "Coverage counts open field-owner actions and their append-only citations. The latest source check reports current byte identity only; it does not assess content truth, validate rights, fill protocol fields, or authorize held-out execution.",
    }


def _build_trial_readiness_handoff(request: Request) -> dict:
    """Build a deterministic tenant-scoped handoff without copying evidence bytes."""
    readiness = matched_trial_readiness()
    evidence_report = list_trial_readiness_evidence_references(request)
    latest_by_action = {}
    for reference in evidence_report["references"]:
        key = (reference["field_name"], reference["owner"])
        if key not in latest_by_action or reference["audit_id"] > latest_by_action[key]["audit_id"]:
            latest_by_action[key] = reference
    actions = []
    for action in readiness["next_actions"]:
        owners = []
        for owner in action["owners"]:
            role = TRIAL_READINESS_OWNER_ROLES.get(owner)
            references = [
                {
                    "audit_id": item["audit_id"],
                    "recorded_at": item["occurred_at"],
                    "actor_sub": item["actor_sub"],
                    "authorization_role": item["authorization_role"],
                    "reference": item["evidence_reference"],
                    "claimed_sha256": item["evidence_sha256"],
                    "rationale": item["rationale"],
                    "current_source_check_status": item["source_check_status"],
                    "current_source_bytes_verified": item["source_bytes_verified"],
                }
                for item in evidence_report["references"]
                if item["field_name"] == action["field"] and item["owner"] == owner
            ]
            latest = latest_by_action.get((action["field"], owner))
            owners.append({
                "owner": owner,
                "required_oidc_role": role,
                "guidance": FIELD_GUIDANCE[action["field"]][1],
                "citation_count": len(references),
                "latest_source_check_status": latest["source_check_status"] if latest else "no_reference",
                "latest_source_bytes_verified": latest["source_bytes_verified"] if latest else False,
                "references": references,
            })
        actions.append({"field_name": action["field"], "owners": owners})
    payload = {
        "schema": "aetherstack.trial-readiness-coordinator-handoff/1",
        "protocol": readiness["protocol"],
        "protocol_sha256": readiness["protocol_sha256"],
        "registration_status": readiness["status"],
        "completed_field_count": readiness["completed_field_count"],
        "required_field_count": readiness["required_field_count"],
        "missing_or_placeholder_fields": readiness["missing_or_placeholder_fields"],
        "coverage_summary": evidence_report["coverage_summary"],
        "open_actions": actions,
        "authorization": {
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
        },
        "evidence_boundary": "References, claimed digests, rationales, and current source-check results are metadata only. No evidence bytes are included. Byte identity does not establish content truth, rights, or execution authorization.",
    }
    payload["handoff_sha256"] = hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    return payload


def _readiness_handoff_change_basis(handoff: dict) -> dict:
    """Store only comparison facts; never persist private reference strings or bytes."""
    owner_actions = []
    for action in handoff["open_actions"]:
        for owner in action["owners"]:
            citation_basis = [{
                "audit_id": item["audit_id"],
                "claimed_sha256": item["claimed_sha256"],
                "reference_sha256": hashlib.sha256(item["reference"].encode("utf-8")).hexdigest(),
                "source_check_status": item["current_source_check_status"],
                "source_bytes_verified": item["current_source_bytes_verified"],
            } for item in owner["references"]]
            latest = citation_basis[-1] if citation_basis else None
            owner_actions.append({
                "field_name": action["field_name"],
                "owner": owner["owner"],
                "citation_count": owner["citation_count"],
                "citation_history_sha256": hashlib.sha256(json.dumps(
                    citation_basis, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                ).encode("utf-8")).hexdigest(),
                "latest_citation_audit_id": latest["audit_id"] if latest else None,
                "latest_claimed_sha256": latest["claimed_sha256"] if latest else None,
                "latest_reference_sha256": latest["reference_sha256"] if latest else None,
                "latest_source_check_status": owner["latest_source_check_status"],
                "latest_source_bytes_verified": owner["latest_source_bytes_verified"],
            })
    return {
        "protocol_sha256": handoff["protocol_sha256"],
        "handoff_sha256": handoff["handoff_sha256"],
        "registration_status": handoff["registration_status"],
        "completed_field_count": handoff["completed_field_count"],
        "required_field_count": handoff["required_field_count"],
        "missing_or_placeholder_fields": handoff["missing_or_placeholder_fields"],
        "coverage_summary": handoff["coverage_summary"],
        "owner_actions": owner_actions,
    }


def _compare_readiness_handoff_basis(reviewed: dict, current: dict) -> list[dict]:
    changes = []
    for key, category in (
        ("protocol_sha256", "protocol_changed"),
        ("registration_status", "registration_status_changed"),
        ("completed_field_count", "completed_field_count_changed"),
        ("required_field_count", "required_field_count_changed"),
        ("missing_or_placeholder_fields", "missing_fields_changed"),
        ("coverage_summary", "coverage_changed"),
    ):
        if reviewed.get(key) != current.get(key):
            changes.append({"category": category, "before": reviewed.get(key), "after": current.get(key)})
    key_for = lambda row: (row["field_name"], row["owner"])
    old_actions = {key_for(row): row for row in reviewed.get("owner_actions", [])}
    new_actions = {key_for(row): row for row in current.get("owner_actions", [])}
    for field_name, owner in sorted(old_actions.keys() - new_actions.keys()):
        changes.append({"category": "owner_action_removed", "field_name": field_name, "owner": owner})
    for field_name, owner in sorted(new_actions.keys() - old_actions.keys()):
        changes.append({"category": "owner_action_added", "field_name": field_name, "owner": owner})
    for field_name, owner in sorted(old_actions.keys() & new_actions.keys()):
        before, after = old_actions[(field_name, owner)], new_actions[(field_name, owner)]
        if before["citation_count"] != after["citation_count"]:
            changes.append({
                "category": "citation_count_changed", "field_name": field_name, "owner": owner,
                "before": before["citation_count"], "after": after["citation_count"],
            })
        if before["citation_history_sha256"] != after["citation_history_sha256"]:
            changes.append({
                "category": "citation_history_changed", "field_name": field_name,
                "owner": owner, "before_count": before["citation_count"],
                "after_count": after["citation_count"],
            })
        if before["latest_citation_audit_id"] != after["latest_citation_audit_id"]:
            changes.append({
                "category": "latest_citation_changed", "field_name": field_name,
                "owner": owner, "before_audit_id": before["latest_citation_audit_id"],
                "after_audit_id": after["latest_citation_audit_id"],
                "claimed_sha256": after["latest_claimed_sha256"],
                "current_source_check_status": after["latest_source_check_status"],
            })
        elif before["latest_reference_sha256"] != after["latest_reference_sha256"]:
            changes.append({"category": "latest_citation_reference_changed", "field_name": field_name, "owner": owner})
        elif before["latest_claimed_sha256"] != after["latest_claimed_sha256"]:
            changes.append({
                "category": "latest_claimed_digest_changed", "field_name": field_name,
                "owner": owner, "before": before["latest_claimed_sha256"],
                "after": after["latest_claimed_sha256"],
            })
        if (before["latest_source_check_status"] != after["latest_source_check_status"]
                or before["latest_source_bytes_verified"] != after["latest_source_bytes_verified"]):
            changes.append({
                "category": "latest_source_check_changed", "field_name": field_name,
                "owner": owner,
                "before": {"status": before["latest_source_check_status"], "bytes_verified": before["latest_source_bytes_verified"]},
                "after": {"status": after["latest_source_check_status"], "bytes_verified": after["latest_source_bytes_verified"]},
            })
    return changes


@app.get(API + "/trial/readiness/handoff")
def export_trial_readiness_handoff(request: Request):
    return JSONResponse(
        content=_build_trial_readiness_handoff(request),
        headers={"Content-Disposition": 'attachment; filename="aetherstack-trial-readiness-handoff-v1.json"'},
    )


@app.get(API + "/trial/readiness/handoff/acknowledgements")
def list_trial_readiness_handoff_acknowledgements(request: Request):
    identity = request.state.identity
    try:
        handoff = _build_trial_readiness_handoff(request)
        report = DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT).trial_readiness_handoff_acknowledgements(
            tenant_id=identity.tenant_id,
            protocol_sha256=handoff["protocol_sha256"],
            current_handoff_sha256=handoff["handoff_sha256"],
        )
    except AuditChainIntegrityError:
        raise HTTPException(503, "Readiness audit chain verification failed") from None
    except (OSError, UnicodeDecodeError, ValueError):
        raise HTTPException(503, "Readiness handoff acknowledgements unavailable") from None
    report["can_acknowledge"] = (
        request.app.state.auth_config.mode == "oidc_api"
        and TRIAL_READINESS_OWNER_ROLES["Trial Coordinator"] in identity.roles
    )
    return report


@app.get(API + "/trial/readiness/handoff/change-summary")
def trial_readiness_handoff_change_summary(request: Request):
    identity = request.state.identity
    try:
        handoff = _build_trial_readiness_handoff(request)
        store = DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT)
        report = store.trial_readiness_handoff_acknowledgements(
            tenant_id=identity.tenant_id,
            protocol_sha256=handoff["protocol_sha256"],
            current_handoff_sha256=handoff["handoff_sha256"],
            include_reviewed_snapshot=True,
        )
    except AuditChainIntegrityError:
        raise HTTPException(503, "Readiness audit chain verification failed") from None
    except (OSError, UnicodeDecodeError, ValueError):
        raise HTTPException(503, "Readiness handoff change summary unavailable") from None
    latest = report["acknowledgements"][-1] if report["acknowledgements"] else None
    if latest is None:
        changes = []
        status = "no_acknowledgement"
    else:
        current_basis = _readiness_handoff_change_basis(handoff)
        changes = _compare_readiness_handoff_basis(latest["reviewed_snapshot"], current_basis)
        if not latest["is_current"] and not changes:
            changes.append({"category": "handoff_digest_changed"})
        status = (
            "current" if latest["is_current"] and not changes
            else "changed_since_review"
        )
    return {
        "status": status,
        "acknowledgement": ({
            "audit_id": latest["audit_id"],
            "actor_sub": latest["actor_sub"],
            "occurred_at": latest["occurred_at"],
            "protocol_sha256": latest["protocol_sha256"],
            "handoff_sha256": latest["handoff_sha256"],
            "is_current": latest["is_current"],
        } if latest else None),
        "current_protocol_sha256": handoff["protocol_sha256"],
        "current_handoff_sha256": handoff["handoff_sha256"],
        "change_count": len(changes),
        "changes": changes,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
    }


@app.get(API + "/trial/readiness/handoff/change-packet")
def export_trial_readiness_handoff_change_packet(request: Request):
    summary = trial_readiness_handoff_change_summary(request)
    if summary["acknowledgement"] is None:
        raise HTTPException(409, "A coordinator acknowledgement is required before exporting a change packet")
    packet = {
        "schema": "aetherstack.trial-readiness-handoff-change-packet/1",
        "acknowledgement": summary["acknowledgement"],
        "current_protocol_sha256": summary["current_protocol_sha256"],
        "current_handoff_sha256": summary["current_handoff_sha256"],
        "status": summary["status"],
        "change_count": summary["change_count"],
        "changes": summary["changes"],
        "authorization": {
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_access_granted": False,
        },
        "evidence_boundary": "This packet contains handoff digests and a sanitized metadata delta only. It contains no evidence bytes or private reference strings and grants no access or approval.",
    }
    packet["change_packet_sha256"] = hashlib.sha256(json.dumps(
        packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    return JSONResponse(
        content=packet,
        headers={"Content-Disposition": 'attachment; filename="aetherstack-trial-readiness-change-packet-v1.json"'},
    )


@app.post(API + "/trial/readiness/handoff/acknowledgements", status_code=201)
def record_trial_readiness_handoff_acknowledgement(
    request: Request, body: TrialReadinessHandoffAcknowledgement,
):
    identity = request.state.identity
    required_role = TRIAL_READINESS_OWNER_ROLES["Trial Coordinator"]
    if request.app.state.auth_config.mode != "oidc_api" or required_role not in identity.roles:
        raise HTTPException(403, "The Trial Coordinator OIDC role is required to acknowledge this handoff")
    try:
        handoff = _build_trial_readiness_handoff(request)
        if (body.protocol_sha256 != handoff["protocol_sha256"]
                or body.handoff_sha256 != handoff["handoff_sha256"]):
            raise HTTPException(409, "Readiness handoff changed; export and review the current snapshot before acknowledging")
        return DecisionRecordStore(DECISION_DB_PATH, DECISION_SOURCE_ROOT).record_trial_readiness_handoff_acknowledgement(
            body, tenant_id=identity.tenant_id, actor_sub=identity.subject,
            authorization_role=required_role,
            reviewed_snapshot=_readiness_handoff_change_basis(handoff),
        )
    except HTTPException:
        raise
    except AuditChainIntegrityError:
        raise HTTPException(503, "Readiness audit chain verification failed") from None
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None


@app.post(API + "/trial/readiness/evidence-references", status_code=201)
def record_trial_readiness_evidence_reference(
    request: Request, body: TrialReadinessEvidenceReference,
):
    identity = request.state.identity
    required_role = TRIAL_READINESS_OWNER_ROLES.get(body.owner)
    if request.app.state.auth_config.mode != "oidc_api" or not required_role or required_role not in identity.roles:
        raise HTTPException(403, "The assigned readiness-owner OIDC role is required to append this evidence reference")
    try:
        readiness = inspect_protocol(DEFAULT_PROTOCOL)
        if body.protocol_sha256 != readiness["protocol_sha256"]:
            raise HTTPException(409, "Readiness protocol changed; refresh the checklist before adding a reference")
        next_action = next(
            (action for action in readiness["next_actions"] if action["field"] == body.field_name), None,
        )
        if next_action is None or body.owner not in next_action["owners"]:
            raise HTTPException(409, "This owner-field action is no longer open for the current protocol")
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        ).record_trial_readiness_evidence_reference(
            body, tenant_id=identity.tenant_id, actor_sub=identity.subject,
            authorization_role=required_role,
        )
    except HTTPException:
        raise
    except AuditChainIntegrityError:
        raise HTTPException(503, "Readiness audit chain verification failed") from None
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None


@app.get(API + "/trial/reviews")
def list_trial_reviews(request: Request):
    identity = request.state.identity
    statuses = DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    ).trial_review_statuses(
        tenant_id=identity.tenant_id
    )
    oidc = request.app.state.auth_config.mode == "oidc_api"
    return {
        "reviews": [
            {
                "id": gate_id, **definition, **statuses[gate_id],
                "can_record": oidc and definition["required_role"] in identity.roles,
                "evidence_bytes_verified": False,
            }
            for gate_id, definition in TRIAL_REVIEW_GATES.items()
        ],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "note": "These role-scoped review statements are audit records only; they do not alter protocol readiness, establish data rights, or authorize held-out access.",
    }


@app.post(API + "/trial/reviews/{gate_id}", status_code=201)
def record_trial_review(request: Request, gate_id: str, body: TrialReviewAttestation):
    definition = TRIAL_REVIEW_GATES.get(gate_id)
    if definition is None:
        raise HTTPException(404, "Trial review gate not found")
    identity = request.state.identity
    role = definition["required_role"]
    if request.app.state.auth_config.mode != "oidc_api" or role not in identity.roles:
        raise HTTPException(403, "The gate-specific trial OIDC role is required to record this review")
    if not identity.issuer:
        raise HTTPException(503, "Authenticated issuer is unavailable for this review")
    try:
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT,
            trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
        ).record_trial_review_attestation(
            gate_id, body, tenant_id=identity.tenant_id, actor_sub=identity.subject,
            authorization_role=role, actor_issuer=identity.issuer,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post(API + "/provider-audit/review-identity-bindings", status_code=201)
def bind_provider_audit_review_identity(request: Request, body: ProviderAuditReviewIdentityBindingRequest):
    identity=request.state.identity
    if request.app.state.auth_config.mode!="oidc_api" or not identity.issuer:
        raise HTTPException(403,"OIDC authentication is required for provider-audit reviewer identity binding")
    try:
        roster,roster_sha=load_provider_audit_oidc_roster(request.app.state.auth_config)
    except AuthConfigurationError:
        raise HTTPException(503,"Pinned provider-audit reviewer roster is unavailable") from None
    try:
        binding=match_provider_audit_reviewer(roster,reviewer_role=body.reviewer_role,
            reviewer_id=body.reviewer_id,identity=identity)
    except PermissionError:
        raise HTTPException(403,"Authenticated OIDC claims do not match the assigned reviewer") from None
    try:
        result=DecisionRecordStore(DECISION_DB_PATH,DECISION_SOURCE_ROOT).record_provider_audit_review_identity_binding(
            packet_id=body.packet_id,packet_sha256=body.packet_sha256,receipt_id=body.receipt_id,
            receipt_sha256=body.receipt_sha256,reviewer_role=body.reviewer_role,reviewer_id=body.reviewer_id,
            tenant_id=identity.tenant_id,actor_sub=identity.subject,actor_issuer=identity.issuer,
            role_claim=binding["role_claim"],roster_sha256=roster_sha)
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from None
    return {**result,"identity_binding_authenticated":True,"roster_digest_pin_matched":True,
        "roster_independently_controlled":False,
        "offline_receipt_bytes_verified":False,"production_access_granted":False,
        "deployment_triggered":False}


@app.get(API + "/provider-audit/review-identity-bindings/{packet_sha256}")
def list_provider_audit_review_identity_bindings(request: Request,packet_sha256:str):
    identity=request.state.identity
    if request.app.state.auth_config.mode!="oidc_api" or not identity.issuer:
        raise HTTPException(403,"OIDC authentication is required for provider-audit reviewer identity binding")
    try:
        roster,roster_sha=load_provider_audit_oidc_roster(request.app.state.auth_config)
    except AuthConfigurationError:
        raise HTTPException(503,"Pinned provider-audit reviewer roster is unavailable") from None
    authorized=any(item["subject"]==identity.subject and item["tenant_id"]==identity.tenant_id
        and item["role_claim"] in identity.roles and roster["issuer"]==identity.issuer for item in roster["bindings"])
    if not authorized and not identity.allows("aetherstack:admin"):
        raise HTTPException(403,"A reviewer roster identity is required to read these bindings")
    try:
        report=DecisionRecordStore(DECISION_DB_PATH,DECISION_SOURCE_ROOT).provider_audit_review_identity_bindings(
            packet_sha256,tenant_id=identity.tenant_id)
        for item in report["identity_bindings"]:
            item["current_roster_binding"] = item["review_roster_sha256"]==roster_sha
        return {**report,"schema":"aetherstack.provider-audit-review-identity-bindings/1",
            "tenant_id":identity.tenant_id,"current_roster_sha256":roster_sha,
            "current_roster_issuer":roster["issuer"],"roster_digest_pin_matched":True,
            "roster_independently_controlled":False}
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None


@app.get(API + "/trial/evidence-origin-mappings")
def list_trial_evidence_origin_mappings(request: Request):
    report = DecisionRecordStore(
        DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
        trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
    ).evidence_origin_attestations(tenant_id=request.state.identity.tenant_id)
    report["can_record"] = (
        request.app.state.auth_config.mode == "oidc_api"
        and TRIAL_EVIDENCE_ORIGIN_ROLE in request.state.identity.roles
    )
    return report


@app.post(API + "/trial/evidence-origin-mappings", status_code=201)
def record_trial_evidence_origin_mapping(request: Request, body: EvidenceOriginAttestation):
    identity = request.state.identity
    if (request.app.state.auth_config.mode != "oidc_api"
            or TRIAL_EVIDENCE_ORIGIN_ROLE not in identity.roles):
        raise HTTPException(403, f"The {TRIAL_EVIDENCE_ORIGIN_ROLE} role is required for this trial action")
    try:
        return DecisionRecordStore(
            DECISION_DB_PATH, DECISION_SOURCE_ROOT, private_evidence_root=PRIVATE_EVIDENCE_ROOT,
            trial_registrations_root=TRIAL_REGISTRATIONS_ROOT,
        ).record_evidence_origin_attestation(
            body, tenant_id=identity.tenant_id, actor_sub=identity.subject,
            authorization_role=TRIAL_EVIDENCE_ORIGIN_ROLE,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post(API + "/provider-audit/feedback-anchor-observation")
def observe_provider_feedback_anchor(request: Request, body: ProviderFeedbackAnchorObservationRequest):
    identity = getattr(request.state, "identity", None)
    if (request.app.state.auth_config.mode != "oidc_api" or identity is None
            or not identity.issuer or "aetherstack:gate:audit" not in identity.roles):
        raise HTTPException(403, "Authenticated OIDC audit-custodian role is required")
    namespace = hashlib.sha256(identity.tenant_id.encode("utf-8")).hexdigest()
    observer = getattr(request.app.state, "feedback_anchor_observers", {}).get(namespace)
    if observer is None:
        raise HTTPException(503, "Pinned feedback-anchor observer configuration is unavailable")
    if observer.provider_id != body.provider_id:
        raise HTTPException(403, "Provider is not configured for this tenant")
    try:
        result = observer.observe(identity.subject, body.provider_id, body.anchor_json,
            body.previous_anchor_json, body.key_transition_json)
    except PermissionError:
        raise HTTPException(403, "Provider observation is not authorized") from None
    except ValueError:
        raise HTTPException(422, "Feedback-anchor observation verification failed") from None
    except Exception:
        raise HTTPException(503, "Feedback-anchor observer is unavailable") from None
    return {**result, "provider_transport_identity_verified": False,
        "native_receipt_semantics_verified": False, "external_retention_verified": False,
        "audit_retention_gate_satisfied": False, "production_access_granted": False,
        "deployment_triggered": False}


@app.get(API + "/papers")
def papers(request: Request, theme: str = "", lens: str = "", limit: str = "", plane: str = "", q: str = ""):
    return request.app.state.repo.papers_result(theme=theme, lens=lens, limit=limit, plane=plane, q=q)


@app.get(API + "/findings/summary")
def findings(request: Request):
    return request.app.state.repo.findings


@app.get(API + "/vision/planes")
def vision(request: Request):
    return request.app.state.repo.vision


@app.get(API + "/mml")
def mml(request: Request, limit: str = "", theme: str = ""):
    repo = request.app.state.repo
    return {"packets": [p for p in repo.summaries if (not theme or p["slug"] == theme) and
                       (not limit or p["fundamental_limit"] == limit)], "drive_url": repo.drive_url}


@app.get(API + "/mml/{slug}")
def packet(request: Request, slug: str):
    if slug not in request.app.state.repo.packets:
        raise HTTPException(404, "Unknown packet")
    return request.app.state.repo.packets[slug]


@app.get(API + "/labs")
def labs(request: Request):
    return {key: {"report": request.app.state.repo.labs[key], "fields": cls.model_json_schema()["properties"]}
            for key, cls in LABS.items()}


@app.get(API + "/lab09/runtime-pin-review-status")
def lab09_runtime_pin_review_status():
    """Return byte-pinned Lab 09 provenance for display; this route grants no authority."""
    return load_lab09_runtime_pin_review_status(
        os.getenv("AETHERSTACK_LAB09_ESTIMATE_PATH"),
        os.getenv("AETHERSTACK_LAB09_ESTIMATE_SHA256"))


@app.post(API + "/labs/{lab_id}/simulate", response_model=SimulationResponse)
def run(request: Request, lab_id: str, body: SimulationRequest):
    if lab_id not in LABS:
        raise HTTPException(404, "Unknown lab")
    try:
        return simulate(request.app.state.repo, lab_id, body.params)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()) from exc


@app.post(API + "/vision/flywheel-calc")
def flywheel(body: FlywheelInputs):
    return calculate(body)


@app.get(API + "/fleet/intelligence")
def fleet_intelligence():
    path = ROOT / "data/exports/cross-atlas-intelligence.json"
    if not path.is_file():
        raise HTTPException(404, "Cross-atlas intelligence export not found")
    return FileResponse(path, media_type="application/json")


@app.get("/static-data/documents/{name}")
def document(request: Request, name: str):
    if name not in request.app.state.repo.documents:
        raise HTTPException(404)
    return FileResponse(request.app.state.repo.documents[name], media_type="text/plain; charset=utf-8")


@app.get("/api/{path:path}", include_in_schema=False)
def unknown_api(path: str):
    raise HTTPException(404)


if DIST.is_dir():
    for folder in ("assets", "static-data"):
        app.mount("/" + folder, StaticFiles(directory=DIST / folder), name=folder)

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        page = (DIST / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(page.replace("<head>", '<head><meta name="workbench-api" content="live">', 1))


# Register last so the streaming cap wraps request authentication and FastAPI parsing.
app.add_middleware(
    RequestBodyLimitMiddleware,
    max_bytes=MAX_API_REQUEST_BODY_BYTES,
    api_prefix=API + "/",
)
app.add_middleware(TraceAndRateLimitMiddleware)
