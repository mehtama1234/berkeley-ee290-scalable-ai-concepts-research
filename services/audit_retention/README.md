# Audit Retention & Pluggable Custody Adapters

This package contains fail-closed audit-retention verification contracts and pluggable custody adapters (`custody_adapters.py`) using only the Python standard library and `cryptography`.

## Custody Contracts (`custody_adapters.py`)

### 1. `CheckpointPublisher`
- `publish_checkpoint(tenant_id, bundle_digest, sequence, payload_bytes, retention_until_utc) -> PublishReceipt`
- `get_latest_head(tenant_id, bundle_digest) -> HeadPointer | None`

Enforced invariants:
- **Monotonic create-only publication**: Sequence must start at `1` and increment by `1` per `(tenant_id, bundle_digest)` stream. Rollbacks (`sequence < head.sequence`) and skipped sequences (`sequence > head.sequence + 1`) raise `MonotonicSequenceError`.
- **Idempotent replay vs. overwrite conflict**: Re-publishing identical `(tenant_id, bundle_digest, sequence, payload_sha256)` at the current head returns `PublishReceipt(idempotent_replay=True)`. Mutated bytes at an existing sequence or storage-layer conflicts raise `ImmutableOverwriteError`.
- **Cross-tenant isolation**: Streams are partitioned by validated `(tenant_id, bundle_digest)` with path-traversal rejection.

Implementations:
- **`LocalSimulatedWORMPublisher`**: Deterministic local/CI simulator using atomic temp-file writes, `os.chmod(0o444)`, `os.link` create-only placement, and an `fcntl.flock`-guarded monotonic head index (`custody_mode="local_simulated_worm"`).
- **`S3ObjectLockPublisher`**: Offline-testable S3 Object-Lock contract adapter with an injectable transport callable (`Callable[[S3Request], S3Response]`). Fails closed (`ComplianceModeError`) if `object_lock_mode != "COMPLIANCE"` in strict mode or if `Content-MD5`, `x-amz-checksum-sha256`, or `x-amz-object-lock-retain-until-date` is missing. Uses `If-None-Match: *` for create-only objects and `If-Match` CAS for head pointer updates (`custody_mode="s3_object_lock_contract"`).

### 2. `EnvelopeSigner`
- **`LocalEd25519Signer`**: Wraps `cryptography` `Ed25519PrivateKey` with domain-separated SHA-256 envelope signing and SPKI DER SHA-256 `key_id`.
- **`ExternalKMSSignerAdapter`**: Injectable transport adapter (`sign_fn(key_id, message)` + `get_public_key_fn(key_id)`) for AWS KMS / GCP KMS / Vault Transit. Verifies the pinned `expected_key_id` against the remote public key and round-trip verifies every returned Ed25519 signature.

## Governance & False-Gate Invariant
All receipts, head pointers, and signed envelopes enforce that the following gates remain strictly `False` at runtime:
- `external_durability_verified`
- `independent_latest_head_assurance`
- `anti_rollback_verified`
- `independent_custody_verified`
- `signer_origin_independently_authenticated`
- `audit_retention_gate_satisfied`
- `held_out_verified`
- `data_rights_verified`
- `production_access_granted`
- `deployment_triggered`

## Verification
```bash
python3 -m pytest -v services/audit_retention/
```
