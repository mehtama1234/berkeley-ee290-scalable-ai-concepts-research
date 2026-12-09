"""Operator-owned production gate definitions and attestation input validation."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


PRODUCTION_GATES = {
    "identity": {
        "title": "Production identity and role mapping",
        "required_role": "aetherstack:gate:identity",
    },
    "tenant_isolation": {
        "title": "Tenant, worker, and network isolation",
        "required_role": "aetherstack:gate:isolation",
    },
    "audit_retention": {
        "title": "Protected audit retention",
        "required_role": "aetherstack:gate:audit",
    },
    "deployment": {
        "title": "Deployment, monitoring, and rollback",
        "required_role": "aetherstack:gate:deployment",
    },
    "recovery": {
        "title": "Encrypted backup and tested recovery",
        "required_role": "aetherstack:gate:recovery",
    },
}

TRIAL_REVIEW_GATES = {
    "data_rights": {
        "title": "Trial data rights and access authorization",
        "required_role": "aetherstack:trial:data-steward",
    },
    "held_out_custody": {
        "title": "Held-out split and custodian",
        "required_role": "aetherstack:trial:custodian",
    },
}
TRIAL_EVIDENCE_ORIGIN_ROLE = "aetherstack:trial:data-steward"

# Field-level readiness references are separate from legal/data-rights review
# and use narrowly scoped claims. Recording one never fills a protocol field.
TRIAL_READINESS_OWNER_ROLES = {
    "Decision Owner": "aetherstack:trial:readiness:decision-owner",
    "Policy Owner": "aetherstack:trial:readiness:policy-owner",
    "Data Steward": "aetherstack:trial:readiness:data-steward",
    "Reviewers": "aetherstack:trial:readiness:reviewers",
    "Trial Coordinator": "aetherstack:trial:readiness:coordinator",
    "Trial Analyst": "aetherstack:trial:readiness:analyst",
    "Workbench Freezer": "aetherstack:trial:readiness:freezer",
    "Custodian": "aetherstack:trial:readiness:custodian",
    "Data Owner": "aetherstack:trial:readiness:data-owner",
    "Cost Owner": "aetherstack:trial:readiness:cost-owner",
    "Cost Owners": "aetherstack:trial:readiness:cost-owners",
}

RESTORE_ACCEPTANCE_STAGES = {
    "archive_custody": {"title": "Archive custody and independent digest", "required_role": "aetherstack:gate:recovery"},
    "audit_checkpoint_custody": {"title": "Detached audit checkpoint and key custody", "required_role": "aetherstack:gate:audit"},
    "tenant_identity_mapping": {"title": "Restored tenant identity mapping", "required_role": "aetherstack:gate:identity"},
    "isolated_service_restore": {"title": "Isolated service restore and rollback", "required_role": "aetherstack:gate:deployment"},
    "data_rights_separation": {"title": "Data-rights and held-out separation", "required_role": "aetherstack:trial:data-steward"},
    "decision_owner_acceptance": {"title": "Decision-owner recovery acceptance", "required_role": "aetherstack:trial:decision-owner"},
}


class ProductionGateAttestation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["satisfied", "accepted_exception", "open"]
    rationale: str = Field(min_length=1, max_length=4000)
    review_scope: str | None = Field(default=None, min_length=1, max_length=500)
    expires_at: datetime | None = None
    evidence_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    evidence_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")

    @model_validator(mode="after")
    def validate_evidence_pair(self):
        if bool(self.evidence_reference) != bool(self.evidence_sha256):
            raise ValueError("evidence_reference and evidence_sha256 must be provided together")
        if self.status != "open" and not self.evidence_reference:
            raise ValueError("satisfied and accepted_exception statuses require an evidence reference and SHA-256")
        if self.status != "open" and not self.review_scope:
            raise ValueError("satisfied and accepted_exception statuses require a review scope")
        if self.status != "open" and self.expires_at is None:
            raise ValueError("satisfied and accepted_exception statuses require an expiry timestamp")
        if self.expires_at is not None and self.expires_at.utcoffset() is None:
            raise ValueError("expires_at must include a timezone")
        return self


class TrialReviewAttestation(ProductionGateAttestation):
    protocol_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def require_protocol_binding(self):
        if self.status != "open" and self.protocol_sha256 is None:
            raise ValueError("satisfied and accepted trial reviews must name the frozen protocol SHA-256")
        return self


class TrialReadinessEvidenceReference(BaseModel):
    """An attributable evidence pointer for one field-owner assignment, not an approval."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    protocol_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    field_name: str = Field(min_length=1, max_length=200)
    owner: str = Field(min_length=1, max_length=100)
    evidence_reference: str = Field(min_length=1, max_length=2000)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rationale: str = Field(min_length=1, max_length=2000)


class TrialReadinessHandoffAcknowledgement(BaseModel):
    """Coordinator's attributable review statement bound to one handoff snapshot."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    protocol_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    handoff_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    disposition: Literal["reviewed"]
    rationale: str = Field(min_length=1, max_length=2000)


class EvidenceOriginAttestation(BaseModel):
    """Data-steward statement mapping exact source bytes to an origin and permitted scope."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: Literal[1] = 1
    status: Literal["attested", "revoked"]
    source_reference: str = Field(min_length=1, max_length=2000)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evidence_origin: Literal["synthetic", "public", "operator_supplied"]
    rights_scope: Literal["permitted_within_scope", "restricted", "not_permitted"]
    review_scope: str = Field(min_length=1, max_length=500)
    protocol_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rationale: str = Field(min_length=1, max_length=4000)
    expires_at: datetime | None = None
    approval_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    approval_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_attestation(self):
        if bool(self.approval_reference) != bool(self.approval_sha256):
            raise ValueError("approval_reference and approval_sha256 must be provided together")
        if self.status == "attested":
            if self.expires_at is None or self.expires_at.utcoffset() is None:
                raise ValueError("active origin attestations require a timezone-aware expiry")
            if not self.approval_reference:
                raise ValueError("active origin attestations require an approval reference and SHA-256")
        elif self.expires_at is not None and self.expires_at.utcoffset() is None:
            raise ValueError("expires_at must include a timezone")
        return self


class RestoreAcceptanceAttestation(BaseModel):
    """Append-only evidence statement for one owner role in a recovery event."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["accepted", "blocked"]
    rationale: str = Field(min_length=1, max_length=4000)
    review_scope: str = Field(min_length=1, max_length=500)
    evidence_reference: str = Field(min_length=1, max_length=2000)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
