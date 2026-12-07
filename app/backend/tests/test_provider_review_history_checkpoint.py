import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.backend.tests.test_provider_review_history_export import BUNDLE, TENANT, _export, _page
from scripts.provider_review_history_checkpoint import create_checkpoint, verify_checkpoint
from scripts.provider_review_history_export import canonical_json


def _write_export(path, export):
    path.write_text(json.dumps(export, sort_keys=True, indent=2), encoding="utf-8")


def test_signed_prefix_checkpoint_and_successor_bind_exact_complete_exports(tmp_path):
    now = datetime.now(timezone.utc)
    private = Ed25519PrivateKey.generate()
    private_path = tmp_path / "custodian-private.pem"
    private_path.write_bytes(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    os.chmod(private_path, 0o600)
    public_path = tmp_path / "custodian-public.pem"
    public_path.write_bytes(private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    key_id = hashlib.sha256(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "provider-review-test-custodians",
        "issued_at": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(days=30)).isoformat().replace("+00:00", "Z"),
        "keys": [{
            "key_id": key_id,
            "owner": "Synthetic review custodian",
            "allowed_artifacts": ["provider_review_history_checkpoint"],
            "valid_from": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(days=30)).isoformat().replace("+00:00", "Z"),
            "revoked": False,
        }],
    }
    trust_path = tmp_path / "trust-manifest.json"
    trust_bytes = json.dumps(trust, sort_keys=True, separators=(",", ":")).encode()
    trust_path.write_bytes(trust_bytes)
    trust_digest = hashlib.sha256(trust_bytes).hexdigest()

    old_export = _export([_page([3, 2, 1])])
    old_path = tmp_path / "history-v1.json"
    _write_export(old_path, old_export)
    checkpoint1, signature1 = create_checkpoint(
        old_path, tenant_id=TENANT, bundle_sha256=BUNDLE,
        custodian_id="Synthetic review custodian", private_key_path=private_path,
        trust_manifest_path=trust_path, trust_manifest_sha256=trust_digest,
    )
    verified1 = verify_checkpoint(
        old_path, checkpoint1, signature1, tenant_id=TENANT, bundle_sha256=BUNDLE,
        public_key_path=public_path, trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_digest,
    )
    assert verified1["valid"] is True
    assert verified1["anti_rollback_protection"] is False

    new_export = _export([_page([4, 3, 2, 1], total=4)])
    new_path = tmp_path / "history-v2.json"
    _write_export(new_path, new_export)
    checkpoint2, signature2 = create_checkpoint(
        new_path, tenant_id=TENANT, bundle_sha256=BUNDLE,
        custodian_id="Synthetic review custodian", private_key_path=private_path,
        trust_manifest_path=trust_path, trust_manifest_sha256=trust_digest,
        previous_checkpoint=checkpoint1, previous_signature=signature1,
        previous_export_path=old_path,
    )
    verified2 = verify_checkpoint(
        new_path, checkpoint2, signature2, tenant_id=TENANT, bundle_sha256=BUNDLE,
        public_key_path=public_path, trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_digest, previous_checkpoint=checkpoint1,
        previous_signature=signature1, previous_export_path=old_path,
    )
    assert verified2["checkpoint_sequence"] == 2
    assert verified2["history_continuity_checked"] is True
    assert verified2["independently_custodied"] is False
    assert verified2["production_access_granted"] is False

    tampered = json.loads(new_path.read_text(encoding="utf-8"))
    tampered["pages"][0]["attempts"][0]["actor_sub"] = "tampered"
    tampered_core = {key: value for key, value in tampered.items() if key != "artifact_sha256"}
    tampered["artifact_sha256"] = hashlib.sha256(canonical_json(tampered_core).encode()).hexdigest()
    _write_export(new_path, tampered)
    with pytest.raises(ValueError):
        verify_checkpoint(
            new_path, checkpoint2, signature2, tenant_id=TENANT, bundle_sha256=BUNDLE,
            public_key_path=public_path, trust_manifest_path=trust_path,
            trust_manifest_sha256=trust_digest, previous_checkpoint=checkpoint1,
            previous_signature=signature1, previous_export_path=old_path,
        )
