"""Comprehensive unit tests for pluggable WORM custody and KMS/Ed25519 signer adapters."""
from __future__ import annotations

import base64
import hashlib
import os
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from services.audit_retention.custody_adapters import (
    FALSE_GATE_NAMES,
    CheckpointPublisher,
    ComplianceModeError,
    CustodyTransportError,
    EnvelopeSigner,
    ExternalKMSSignerAdapter,
    HeadPointer,
    ImmutableOverwriteError,
    KeyPinMismatchError,
    LocalEd25519Signer,
    LocalSimulatedWORMPublisher,
    MonotonicSequenceError,
    PublishReceipt,
    S3ObjectLockPublisher,
    S3Request,
    S3Response,
    SignatureVerificationError,
    SignedEnvelope,
    validate_s3_object_lock_headers,
)

FIXED_NOW = datetime(2026, 12, 7, 21, 0, 0, tzinfo=timezone.utc)
RETENTION_UNTIL = FIXED_NOW + timedelta(days=365)
BUNDLE_A = hashlib.sha256(b"bundle-a").hexdigest()
BUNDLE_B = hashlib.sha256(b"bundle-b").hexdigest()


def _fixed_clock() -> datetime:
    return FIXED_NOW


def _assert_all_gates_false(obj: PublishReceipt | HeadPointer | SignedEnvelope) -> None:
    gates = obj.gates()
    assert set(gates.keys()) == set(FALSE_GATE_NAMES)
    for name in FALSE_GATE_NAMES:
        assert gates[name] is False, f"gate {name} must remain False"
        if hasattr(obj, name):
            assert getattr(obj, name) is False, f"attribute {name} must remain False"
    as_dict = obj.to_dict()
    for name in FALSE_GATE_NAMES:
        assert as_dict[name] is False, f"serialized gate {name} must remain False"


class MockS3Transport:
    """In-memory S3 Object-Lock transport for offline deterministic testing."""

    def __init__(
        self,
        *,
        override_response_lock_mode: str | None = None,
        override_response_sha256: str | None = None,
    ) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, dict[str, str], str]] = {}
        self.requests: list[S3Request] = []
        self.override_response_lock_mode = override_response_lock_mode
        self.override_response_sha256 = override_response_sha256

    def __call__(self, req: S3Request) -> S3Response:
        self.requests.append(req)
        key = (req.bucket, req.key)
        if req.operation == "GetObject":
            if key not in self.objects:
                return S3Response(status_code=404, headers={})
            body, _, etag = self.objects[key]
            return S3Response(status_code=200, headers={"ETag": etag}, body=body, etag=etag)
        if req.operation == "PutObject":
            if req.headers.get("If-None-Match") == "*" and key in self.objects:
                return S3Response(status_code=412, headers={})
            if "If-Match" in req.headers:
                if key not in self.objects or self.objects[key][2] != req.headers["If-Match"]:
                    return S3Response(status_code=412, headers={})
            etag = f'"{hashlib.md5(req.body).hexdigest()}"'
            self.objects[key] = (req.body, dict(req.headers), etag)
            resp_headers = {"ETag": etag, "x-amz-version-id": f"v-{len(self.requests)}"}
            if "x-amz-object-lock-mode" in req.headers:
                resp_headers["x-amz-object-lock-mode"] = (
                    self.override_response_lock_mode or req.headers["x-amz-object-lock-mode"]
                )
            if "x-amz-checksum-sha256" in req.headers:
                resp_headers["x-amz-checksum-sha256"] = (
                    self.override_response_sha256 or req.headers["x-amz-checksum-sha256"]
                )
            return S3Response(
                status_code=200,
                headers=resp_headers,
                etag=etag,
                version_id=resp_headers["x-amz-version-id"],
            )
        return S3Response(status_code=400, headers={})


# ---------------------------------------------------------------------------
# LocalSimulatedWORMPublisher tests
# ---------------------------------------------------------------------------


def test_local_worm_monotonic_publish_idempotent_replay_and_readonly_mode(tmp_path: Path) -> None:
    pub = LocalSimulatedWORMPublisher(tmp_path, clock=_fixed_clock)
    assert isinstance(pub, CheckpointPublisher)
    assert pub.get_latest_head("tenant-alpha", BUNDLE_A) is None

    r1 = pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"checkpoint-1", RETENTION_UNTIL)
    assert r1.sequence == 1
    assert r1.idempotent_replay is False
    assert r1.custody_mode == "local_simulated_worm"
    assert r1.payload_sha256 == hashlib.sha256(b"checkpoint-1").hexdigest()
    _assert_all_gates_false(r1)

    # Verify stored file is chmod 0o444 and exact readback matches.
    stored = tmp_path / "tenant-alpha" / BUNDLE_A / "seq_000000000001.bin"
    assert stat.S_IMODE(stored.stat().st_mode) == 0o444
    assert pub.read_checkpoint("tenant-alpha", BUNDLE_A, 1) == b"checkpoint-1"

    head1 = pub.get_latest_head("tenant-alpha", BUNDLE_A)
    assert head1 is not None
    assert head1.sequence == 1
    assert head1.payload_sha256 == r1.payload_sha256
    _assert_all_gates_false(head1)

    # Idempotent replay of exact same (tenant, bundle, sequence, payload) succeeds.
    r1_replay = pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"checkpoint-1", RETENTION_UNTIL)
    assert r1_replay.idempotent_replay is True
    assert r1_replay.sequence == 1
    assert r1_replay.payload_sha256 == r1.payload_sha256
    _assert_all_gates_false(r1_replay)

    # Monotonic advance to sequence 2.
    r2 = pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 2, b"checkpoint-2", RETENTION_UNTIL)
    assert r2.sequence == 2
    assert r2.idempotent_replay is False
    head2 = pub.get_latest_head("tenant-alpha", BUNDLE_A)
    assert head2 is not None and head2.sequence == 2
    _assert_all_gates_false(r2)
    _assert_all_gates_false(head2)


def test_local_worm_rejects_rollback_skipped_and_conflicting_overwrite(tmp_path: Path) -> None:
    pub = LocalSimulatedWORMPublisher(tmp_path, clock=_fixed_clock)

    # Initial sequence must be 1.
    with pytest.raises(MonotonicSequenceError):
        pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 2, b"skip-1", RETENTION_UNTIL)

    pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"seq-1-bytes", RETENTION_UNTIL)

    # Conflicting payload at same sequence -> ImmutableOverwriteError.
    with pytest.raises(ImmutableOverwriteError):
        pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"mutated-seq-1", RETENTION_UNTIL)

    # Skipped sequence (1 -> 3) -> MonotonicSequenceError.
    with pytest.raises(MonotonicSequenceError):
        pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 3, b"seq-3-bytes", RETENTION_UNTIL)

    pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 2, b"seq-2-bytes", RETENTION_UNTIL)

    # Rollback to sequence 1 -> MonotonicSequenceError.
    with pytest.raises(MonotonicSequenceError):
        pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"seq-1-bytes", RETENTION_UNTIL)

    # Conflicting payload at sequence 2 -> ImmutableOverwriteError.
    with pytest.raises(ImmutableOverwriteError):
        pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 2, b"mutated-seq-2", RETENTION_UNTIL)

    # Past retention timestamp rejected.
    with pytest.raises(ValueError, match="future"):
        pub.publish_checkpoint(
            "tenant-alpha", BUNDLE_A, 3, b"seq-3", FIXED_NOW - timedelta(seconds=1)
        )


def test_local_worm_detects_out_of_band_object_tampering_on_replay(tmp_path: Path) -> None:
    pub = LocalSimulatedWORMPublisher(tmp_path, clock=_fixed_clock)
    pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"original-bytes", RETENTION_UNTIL)

    stored = tmp_path / "tenant-alpha" / BUNDLE_A / "seq_000000000001.bin"
    os.chmod(stored, 0o600)
    stored.write_bytes(b"tampered-bytes")
    os.chmod(stored, 0o444)

    with pytest.raises(ImmutableOverwriteError, match="corrupted"):
        pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"original-bytes", RETENTION_UNTIL)


def test_local_worm_cross_tenant_and_cross_bundle_isolation(tmp_path: Path) -> None:
    pub = LocalSimulatedWORMPublisher(tmp_path, clock=_fixed_clock)
    pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 1, b"alpha-a-1", RETENTION_UNTIL)
    pub.publish_checkpoint("tenant-alpha", BUNDLE_A, 2, b"alpha-a-2", RETENTION_UNTIL)

    # Different tenant starts independently at sequence 1.
    assert pub.get_latest_head("tenant-beta", BUNDLE_A) is None
    rb1 = pub.publish_checkpoint("tenant-beta", BUNDLE_A, 1, b"beta-a-1", RETENTION_UNTIL)
    assert rb1.sequence == 1

    # Different bundle for same tenant starts independently at sequence 1.
    assert pub.get_latest_head("tenant-alpha", BUNDLE_B) is None
    ra_b1 = pub.publish_checkpoint("tenant-alpha", BUNDLE_B, 1, b"alpha-b-1", RETENTION_UNTIL)
    assert ra_b1.sequence == 1

    assert pub.get_latest_head("tenant-alpha", BUNDLE_A).sequence == 2
    assert pub.get_latest_head("tenant-beta", BUNDLE_A).sequence == 1
    assert pub.get_latest_head("tenant-alpha", BUNDLE_B).sequence == 1

    # Path traversal tenant_id rejected.
    with pytest.raises(ValueError, match="tenant_id"):
        pub.publish_checkpoint("../escape", BUNDLE_A, 1, b"bad", RETENTION_UNTIL)


# ---------------------------------------------------------------------------
# S3ObjectLockPublisher tests
# ---------------------------------------------------------------------------


def test_s3_object_lock_headers_checksum_compliance_and_cas() -> None:
    transport = MockS3Transport()
    pub = S3ObjectLockPublisher(
        bucket="aetherstack-audit-worm-test",
        prefix="checkpoints/v1",
        region="us-west-2",
        object_lock_mode="COMPLIANCE",
        strict_compliance=True,
        transport=transport,
        clock=_fixed_clock,
    )
    assert isinstance(pub, CheckpointPublisher)

    payload1 = b'{"checkpoint":"seq-1"}'
    r1 = pub.publish_checkpoint("tenant-1", BUNDLE_A, 1, payload1, RETENTION_UNTIL)
    assert r1.sequence == 1
    assert r1.idempotent_replay is False
    assert r1.custody_mode == "s3_object_lock_contract"
    assert r1.object_lock_mode == "COMPLIANCE"
    _assert_all_gates_false(r1)

    # Inspect exact S3 PutObject headers sent to mock transport.
    put_obj_reqs = [
        req for req in transport.requests if req.operation == "PutObject" and req.key.endswith(".bin")
    ]
    assert len(put_obj_reqs) == 1
    headers = put_obj_reqs[0].headers
    assert headers["Content-MD5"] == base64.b64encode(hashlib.md5(payload1).digest()).decode("ascii")
    assert headers["x-amz-checksum-sha256"] == base64.b64encode(
        hashlib.sha256(payload1).digest()
    ).decode("ascii")
    assert headers["x-amz-object-lock-mode"] == "COMPLIANCE"
    assert headers["x-amz-object-lock-retain-until-date"] == "2027-12-07T21:00:00Z"
    assert headers["If-None-Match"] == "*"

    # Idempotent replay returns idempotent_replay=True without another PutObject.
    req_count_before = len(transport.requests)
    r1_replay = pub.publish_checkpoint("tenant-1", BUNDLE_A, 1, payload1, RETENTION_UNTIL)
    assert r1_replay.idempotent_replay is True
    assert len(transport.requests) == req_count_before + 1  # only GetObject(head)
    _assert_all_gates_false(r1_replay)

    # Advance to sequence 2 uses If-Match CAS on head update.
    r2 = pub.publish_checkpoint("tenant-1", BUNDLE_A, 2, b'{"checkpoint":"seq-2"}', RETENTION_UNTIL)
    assert r2.sequence == 2
    _assert_all_gates_false(r2)
    head_puts = [
        req for req in transport.requests if req.operation == "PutObject" and req.key.endswith("head.json")
    ]
    assert len(head_puts) == 2
    assert head_puts[0].headers.get("If-None-Match") == "*"
    assert "If-Match" in head_puts[1].headers

    # Rollback & overwrite rejected.
    with pytest.raises(MonotonicSequenceError):
        pub.publish_checkpoint("tenant-1", BUNDLE_A, 1, payload1, RETENTION_UNTIL)
    with pytest.raises(ImmutableOverwriteError):
        pub.publish_checkpoint("tenant-1", BUNDLE_A, 2, b"mutated", RETENTION_UNTIL)

    # Cross-tenant isolation in S3 keys.
    assert pub.get_latest_head("tenant-2", BUNDLE_A) is None


def test_s3_object_lock_fails_closed_on_governance_and_missing_headers() -> None:
    transport = MockS3Transport()

    # Strict mode rejects GOVERNANCE at construction.
    with pytest.raises(ComplianceModeError):
        S3ObjectLockPublisher(
            bucket="aetherstack-audit-worm-test",
            transport=transport,
            object_lock_mode="GOVERNANCE",
            strict_compliance=True,
        )

    # Non-strict mode permits GOVERNANCE but still keeps all false gates False.
    gov_pub = S3ObjectLockPublisher(
        bucket="aetherstack-audit-worm-test",
        transport=transport,
        object_lock_mode="GOVERNANCE",
        strict_compliance=False,
        clock=_fixed_clock,
    )
    rec = gov_pub.publish_checkpoint("tenant-gov", BUNDLE_A, 1, b"gov-bytes", RETENTION_UNTIL)
    assert rec.object_lock_mode == "GOVERNANCE"
    _assert_all_gates_false(rec)

    # Direct header validator fails closed on missing Content-MD5, SHA-256, retain-until, or GOVERNANCE in strict mode.
    base_headers = {
        "Content-MD5": "1B2M2Y8AsgTpgAmY7PhCfg==",
        "x-amz-checksum-sha256": "47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=",
        "x-amz-object-lock-mode": "COMPLIANCE",
        "x-amz-object-lock-retain-until-date": "2027-12-07T21:00:00Z",
    }
    validate_s3_object_lock_headers(base_headers, strict_compliance=True)

    for missing_key in (
        "Content-MD5",
        "x-amz-checksum-sha256",
        "x-amz-object-lock-mode",
        "x-amz-object-lock-retain-until-date",
    ):
        broken = {k: v for k, v in base_headers.items() if k != missing_key}
        with pytest.raises(ComplianceModeError):
            validate_s3_object_lock_headers(broken, strict_compliance=True)

    with pytest.raises(ComplianceModeError):
        validate_s3_object_lock_headers(
            {**base_headers, "x-amz-object-lock-mode": "GOVERNANCE"},
            strict_compliance=True,
        )


def test_s3_object_lock_rejects_server_downgrade_or_conflict() -> None:
    # Server echoes GOVERNANCE when COMPLIANCE was requested -> fail closed.
    downgrade_transport = MockS3Transport(override_response_lock_mode="GOVERNANCE")
    pub = S3ObjectLockPublisher(
        bucket="aetherstack-audit-worm-test",
        transport=downgrade_transport,
        clock=_fixed_clock,
    )
    with pytest.raises(ComplianceModeError, match="mismatch"):
        pub.publish_checkpoint("tenant-1", BUNDLE_A, 1, b"payload", RETENTION_UNTIL)

    # Server echoes mismatched checksum -> CustodyTransportError.
    bad_sha_transport = MockS3Transport(override_response_sha256="AAAA")
    pub_bad_sha = S3ObjectLockPublisher(
        bucket="aetherstack-audit-worm-test",
        transport=bad_sha_transport,
        clock=_fixed_clock,
    )
    with pytest.raises(CustodyTransportError, match="checksum"):
        pub_bad_sha.publish_checkpoint("tenant-1", BUNDLE_A, 1, b"payload", RETENTION_UNTIL)

    # Pre-existing object at target key triggers 412 -> ImmutableOverwriteError.
    conflict_transport = MockS3Transport()
    conflict_transport.objects[
        ("aetherstack-audit-worm-test", f"audit-checkpoints/tenant-1/{BUNDLE_A}/seq_000000000001.bin")
    ] = (b"existing", {}, '"etag"')
    pub_conflict = S3ObjectLockPublisher(
        bucket="aetherstack-audit-worm-test",
        transport=conflict_transport,
        clock=_fixed_clock,
    )
    with pytest.raises(ImmutableOverwriteError, match="412"):
        pub_conflict.publish_checkpoint("tenant-1", BUNDLE_A, 1, b"new-payload", RETENTION_UNTIL)


# ---------------------------------------------------------------------------
# EnvelopeSigner tests (LocalEd25519Signer + ExternalKMSSignerAdapter)
# ---------------------------------------------------------------------------


def test_local_ed25519_signer_round_trip_and_wrong_key_rejection() -> None:
    signer_a = LocalEd25519Signer.generate()
    signer_b = LocalEd25519Signer.generate()
    assert isinstance(signer_a, EnvelopeSigner)
    assert signer_a.signer_mode == "local_ed25519"
    assert signer_a.signer_origin_independently_authenticated is False

    payload = b"canonical-checkpoint-envelope"
    env = signer_a.sign_envelope(payload)
    assert env.algorithm == "Ed25519"
    assert env.key_id == signer_a.key_id
    assert env.signer_origin_independently_authenticated is False
    _assert_all_gates_false(env)

    assert signer_a.verify_envelope(payload, env) is True

    # Tampered payload fails verification.
    with pytest.raises(SignatureVerificationError):
        signer_a.verify_envelope(b"tampered-checkpoint-envelope", env)

    # Wrong key fails with KeyPinMismatchError.
    with pytest.raises(KeyPinMismatchError):
        signer_b.verify_envelope(payload, env)


def test_external_kms_signer_round_trip_pin_verification_and_wrong_key_rejection() -> None:
    kms_priv = Ed25519PrivateKey.generate()
    other_priv = Ed25519PrivateKey.generate()
    spki_der = kms_priv.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    spki_pem = kms_priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    expected_key_id = hashlib.sha256(spki_der).hexdigest()
    kms_ref = "arn:aws:kms:us-west-2:123456789012:key/ed25519-audit-key"

    # Both PEM and DER public keys from KMS are accepted.
    for pub_bytes in (spki_pem, spki_der):
        adapter = ExternalKMSSignerAdapter(
            kms_key_id=kms_ref,
            expected_key_id=expected_key_id,
            sign_fn=lambda kid, msg: kms_priv.sign(msg) if kid == kms_ref else b"",
            get_public_key_fn=lambda kid, pb=pub_bytes: pb,
        )
        assert isinstance(adapter, EnvelopeSigner)
        assert adapter.signer_origin_independently_authenticated is False

        payload = b"kms-signed-checkpoint"
        env = adapter.sign_envelope(payload)
        assert env.key_id == expected_key_id
        assert env.kms_key_ref == kms_ref
        assert env.signer_mode == "external_kms_adapter"
        assert env.signer_origin_independently_authenticated is False
        _assert_all_gates_false(env)
        assert adapter.verify_envelope(payload, env) is True

    # Wrong key pin at construction fails closed.
    other_der = other_priv.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    with pytest.raises(KeyPinMismatchError):
        ExternalKMSSignerAdapter(
            kms_key_id=kms_ref,
            expected_key_id=expected_key_id,
            sign_fn=lambda kid, msg: other_priv.sign(msg),
            get_public_key_fn=lambda kid: other_der,
        )

    # KMS returning signature from wrong private key fails round-trip verification!
    bad_sig_adapter = ExternalKMSSignerAdapter(
        kms_key_id=kms_ref,
        expected_key_id=expected_key_id,
        sign_fn=lambda kid, msg: other_priv.sign(msg),
        get_public_key_fn=lambda kid: spki_pem,
    )
    with pytest.raises(SignatureVerificationError):
        bad_sig_adapter.sign_envelope(b"checkpoint-bytes")


# ---------------------------------------------------------------------------
# Strict false-gate enforcement tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("gate_name", FALSE_GATE_NAMES)
def test_receipt_and_envelope_forbid_promoting_any_false_gate_to_true(gate_name: str) -> None:
    digest = hashlib.sha256(b"data").hexdigest()
    if hasattr(PublishReceipt, gate_name):
        with pytest.raises(ValueError, match="custody_gate_must_remain_false"):
            PublishReceipt(
                tenant_id="tenant-1",
                bundle_digest=BUNDLE_A,
                sequence=1,
                payload_sha256=digest,
                payload_size_bytes=4,
                object_identity="local-worm://tenant-1/obj",
                retention_until_utc="2027-12-07T21:00:00Z",
                published_at_utc="2026-12-07T21:00:00Z",
                idempotent_replay=False,
                custody_mode="local_simulated_worm",
                receipt_sha256=digest,
                **{gate_name: True},
            )
    if hasattr(SignedEnvelope, gate_name):
        with pytest.raises(ValueError, match="custody_gate_must_remain_false"):
            SignedEnvelope(
                algorithm="Ed25519",
                key_id=digest,
                public_key_sha256=digest,
                domain="domain",
                payload_sha256=digest,
                signature_base64="AAAA",
                signer_mode="local_ed25519",
                **{gate_name: True},
            )
