# Provider-review history checkpoints

The Workbench can export exact, cursor-linked provider-review history pages. The offline export verifier checks the envelope digest, tenant and bundle binding, each stored audit-event and attempt digest, attempt succession, and whether the pages cover the full reported history:

```sh
python3 scripts/provider_review_history_export.py history.json \
  --expected-tenant-id TENANT_ID \
  --expected-bundle-sha256 BUNDLE_SHA256
```

To combine multiple downloads, pass every export path before the options. A checkpoint requires a complete history; incomplete page chains are rejected.

## Create a custodian-signed checkpoint

The custodian key must be held outside the repository. The trust manifest must name its public-key ID, custodian, validity period, and the `provider_review_history_checkpoint` artifact type. Obtain the exact trust-manifest SHA-256 through a channel controlled separately from the export and signer; passing a digest from the same untrusted package does not establish trust.

Create an Ed25519 key pair in the custodian's protected key store. For a local mechanics check only:

```sh
openssl genpkey -algorithm ED25519 -out /secure/provider-review-custodian.pem
chmod 600 /secure/provider-review-custodian.pem
openssl pkey -in /secure/provider-review-custodian.pem -pubout -out /secure/provider-review-custodian-public.pem
```

Create a detached checkpoint and signature. The outputs are exclusive-create artifacts and will not overwrite prior files:

```sh
python3 scripts/provider_review_history_checkpoint.py create history.json \
  --tenant-id TENANT_ID \
  --bundle-sha256 BUNDLE_SHA256 \
  --custodian-id CUSTODIAN_ID \
  --private-key /secure/provider-review-custodian.pem \
  --trust-manifest /secure/provider-review-trust.json \
  --trust-manifest-sha256 TRUST_MANIFEST_SHA256 \
  --checkpoint-output /secure/history-checkpoint.json \
  --signature-output /secure/history-checkpoint-signature.json
```

Verify the checkpoint against the exact export and caller-pinned trust manifest:

```sh
python3 scripts/provider_review_history_checkpoint.py verify history.json \
  /secure/history-checkpoint.json /secure/history-checkpoint-signature.json \
  --tenant-id TENANT_ID \
  --bundle-sha256 BUNDLE_SHA256 \
  --public-key /secure/provider-review-custodian-public.pem \
  --trust-manifest /secure/provider-review-trust.json \
  --trust-manifest-sha256 TRUST_MANIFEST_SHA256
```

For a successor checkpoint, create a fresh complete export and supply the prior checkpoint, signature, and exact prior export with `--previous-checkpoint`, `--previous-signature`, and `--previous-export` to both `create` and `verify`. The successor must use the same custodian and trust-manifest digest, link the prior checkpoint digest, and retain every previously checkpointed provider-review event. Key rotation requires a separately reviewed transition process; this command rejects it.

The Ed25519 signature proves that the corresponding key signed the checkpoint bytes. Verification checks the supplied key against the supplied manifest and the export against the signed digest. It does **not** authenticate the custodian's real-world identity, prove the manifest's origin, show that key custody is independent, prove that this is the newest checkpoint retained elsewhere, or provide anti-rollback protection. Keep those claims and all evidence-use, held-out, data-rights, and production gates false until accountable operators independently validate the signer, key custody, trust-root distribution, retention, latest-head discovery, recovery, and deployment controls.
