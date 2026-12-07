import base64
import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.backend.tests.test_provider_review_history_export import BUNDLE, TENANT, _export, _page
from scripts.provider_review_checkpoint_retention import (
    DOMAIN,
    SIGNATURE_SCHEMA,
    canonical_digest,
    verify_receipt,
)


def _fixture(now=None):
    instant = now or datetime.now(timezone.utc)
    export = _export([_page([3, 2, 1])])
    core = {
        "schema": "aetherstack.provider-review-history-checkpoint/1",
        "sequence": 1,
        "custodian_id": "Synthetic custodian",
        "created_at": instant.isoformat().replace("+00:00", "Z"),
        "tenant_id": TENANT,
        "bundle_sha256": BUNDLE,
        "export_sha256": export["artifact_sha256"],
        "signer_trust_manifest_sha256": "a" * 64,
        "page_count": 1,
        "attempt_count": 3,
        "newest_attempt_audit_id": 3,
        "oldest_attempt_audit_id": 1,
        "previous_checkpoint_sha256": None,
        "evidence_use_authorized": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    checkpoint = {**core, "checkpoint_sha256": canonical_digest(core)}
    receipt = {
        "schema": "aetherstack.provider-review-checkpoint-retention-receipt/1",
        "service_id": "synthetic-retention-service",
        "service_key_id": "",
        "tenant_id": TENANT,
        "bundle_sha256": BUNDLE,
        "checkpoint_sequence": 1,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "previous_checkpoint_sha256": None,
        "export_sha256": export["artifact_sha256"],
        "generation": 1,
        "published_at": (instant - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
    }
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    public_bytes = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    receipt["service_key_id"] = hashlib.sha256(public_bytes).hexdigest()
    receipt_digest = canonical_digest(receipt)
    signature = {
        "schema": SIGNATURE_SCHEMA,
        "algorithm": "Ed25519",
        "receipt_sha256": receipt_digest,
        "key_id": receipt["service_key_id"],
        "signature_base64": base64.b64encode(private.sign(DOMAIN + receipt_digest.encode("ascii"))).decode("ascii"),
    }
    return instant, export, checkpoint, receipt, signature, public


def test_verifies_exact_tenant_scoped_receipt_and_keeps_service_claims_false():
    now, export, checkpoint, receipt, signature, public = _fixture()
    result = verify_receipt(receipt, signature, checkpoint, export, public_key=public,
                            expected_service_id="synthetic-retention-service",
                            expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE,
                            last_seen={"tenant_id": TENANT, "bundle_sha256": BUNDLE,
                                       "service_id": receipt["service_id"], "service_key_id": receipt["service_key_id"],
                                       "generation": 1, "checkpoint_sequence": 1,
                                       "checkpoint_sha256": checkpoint["checkpoint_sha256"]}, now=now)
    assert result["valid"] is True
    assert result["signature_verified_under_caller_pinned_key"] is True
    assert result["monotonic_against_caller_pin"] is True
    assert result["service_identity_authenticated"] is False
    assert result["external_durability_verified"] is False
    assert result["rollback_protection_independently_verified"] is False


def test_rejects_expired_receipt_and_service_scope_mismatch():
    now, export, checkpoint, receipt, signature, public = _fixture()
    with pytest.raises(ValueError, match="stale_or_not_yet_valid"):
        verify_receipt(receipt, signature, checkpoint, export, public_key=public,
                       expected_service_id="synthetic-retention-service",
                       expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE,
                       now=now + timedelta(minutes=6))
    with pytest.raises(ValueError, match="service_id_mismatch"):
        verify_receipt(receipt, signature, checkpoint, export, public_key=public,
                       expected_service_id="other-service", expected_tenant_id=TENANT,
                       expected_bundle_sha256=BUNDLE, now=now)


def test_rejects_stale_or_conflicting_last_seen_generation():
    now, export, checkpoint, receipt, signature, public = _fixture()
    stale = {"tenant_id": TENANT, "bundle_sha256": BUNDLE,
             "service_id": receipt["service_id"], "service_key_id": receipt["service_key_id"],
             "generation": 2, "checkpoint_sequence": 1,
             "checkpoint_sha256": checkpoint["checkpoint_sha256"]}
    with pytest.raises(ValueError, match="is_stale"):
        verify_receipt(receipt, signature, checkpoint, export, public_key=public,
                       expected_service_id="synthetic-retention-service",
                       expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE,
                       last_seen=stale, now=now)
    conflict = {"tenant_id": TENANT, "bundle_sha256": BUNDLE,
                "service_id": receipt["service_id"], "service_key_id": receipt["service_key_id"],
                "generation": 0, "checkpoint_sequence": 1,
                "checkpoint_sha256": "0" * 64}
    with pytest.raises(ValueError, match="same_sequence_conflict"):
        verify_receipt(receipt, signature, checkpoint, export, public_key=public,
                       expected_service_id="synthetic-retention-service",
                       expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE,
                       last_seen=conflict, now=now)

    wrong_scope = {"tenant_id": "another-tenant", "bundle_sha256": BUNDLE,
                   "service_id": receipt["service_id"], "service_key_id": receipt["service_key_id"],
                   "generation": 1, "checkpoint_sequence": 1,
                   "checkpoint_sha256": checkpoint["checkpoint_sha256"]}
    with pytest.raises(ValueError, match="last_seen_scope_mismatch"):
        verify_receipt(receipt, signature, checkpoint, export, public_key=public,
                       expected_service_id="synthetic-retention-service",
                       expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE,
                       last_seen=wrong_scope, now=now)


def test_rejects_modified_receipt_after_signing():
    now, export, checkpoint, receipt, signature, public = _fixture()
    receipt["generation"] += 1
    with pytest.raises(ValueError, match="signature_binding_invalid"):
        verify_receipt(receipt, signature, checkpoint, export, public_key=public,
                       expected_service_id="synthetic-retention-service",
                       expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE, now=now)
