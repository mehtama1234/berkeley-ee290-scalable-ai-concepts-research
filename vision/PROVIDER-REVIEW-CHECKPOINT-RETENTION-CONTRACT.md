# Provider-review checkpoint retention service contract

## Purpose and boundary

This contract describes a future, separately administered service that stores
complete provider-review history exports and publishes the current checkpoint
head for one tenant and bundle. It is a protocol definition only: this
repository contains no production client, server, credentials, deployment, or
provider selection for it.

The custodian-signed checkpoint remains the evidence that a particular key
signed a checkpoint for exact export bytes. A retention-service pointer is a
separate statement about which checkpoint the service currently retains. Neither
statement proves real-world identity, independent administration, durable
storage, or resistance to rollback without separately reviewed service and
operator evidence. All authorization and production gates remain false.

## Tenant and object identity

Every request and response is scoped by the pair `(tenant_id, bundle_sha256)`.
The service derives the authenticated tenant namespace from its verified client
identity and requires it to equal the request scope. It must not trust a tenant
identifier supplied only in a URL, query string, or JSON body. A scope mismatch
returns the same not-found response as an absent object, without revealing
whether another tenant has a checkpoint.

The object key is a canonical encoding of both scope fields. Writes are
create-only by checkpoint digest and idempotent by a caller-generated request
id. Reusing a request id with different bytes or scope is a conflict. An
existing object is never overwritten. The checkpoint, detached signature,
complete export, and content digests are retained as one verifiable bundle.

## Publish and retrieve the head

After independently verifying the checkpoint, its signature, and the complete
export, an authorized publisher submits the scope, checkpoint sequence and
digest, predecessor checkpoint digest, export digest, and exact artifact bytes.
The service accepts sequence 1 only without a predecessor. Every later write
must be exactly one sequence greater than the stored head and name the stored
checkpoint digest as predecessor. A repeated identical request returns the
original receipt; a sequence gap, competing successor, or changed replay is
rejected. The service commits the artifacts and head update atomically.

The read operation returns the current head for the requested scope, its
service-signed receipt, and the exact retained checkpoint artifacts. The signed
receipt binds the service identifier, tenant and bundle, checkpoint sequence
and digest, export digest, previous checkpoint digest, monotonically increasing
service generation, publication time, and receipt expiry. The receipt schema is
defined in `schemas/provider-review-checkpoint-retention-receipt-v1.schema.json`.
The detached signature envelope is defined in
`schemas/provider-review-checkpoint-retention-signature-v1.schema.json`.
The signature key and service identifier must be pinned through an independently
reviewed configuration before a client can treat the receipt as authenticated
service output.

An offline verifier must compare the retrieved checkpoint and export to the
signed receipt, then compare the retrieved sequence and digest to the locally
expected head (or a newer, valid successor). A lower sequence, mismatched
predecessor, expired receipt, same-sequence different digest, or generation
regression is stale or conflicting and fails closed. A client with no saved
expected head can verify internal consistency only; it cannot establish that
the response is the newest head. This protocol does not make a signed response
monotonic by itself: the client needs a protected last-seen generation or an
independently witnessed head to detect a service rollback.

A last-seen pin must also bind `tenant_id`, `bundle_sha256`, `service_id`, and
`service_key_id`, in addition to `generation`, `checkpoint_sequence`, and
`checkpoint_sha256`. The offline verifier rejects reuse across tenant, bundle,
service, or key scopes. This local comparison still cannot show that the pin
was stored where the service administrator cannot roll it back.

## Service identity and transport

The eventual client must authenticate the service using a configured issuer,
audience, and key or certificate policy. It must validate TLS, the exact service
identifier, the service signing-key id, key validity and revocation status, and
the tenant namespace. The response's own `service_id`, signer owner label, or
key id is not identity evidence. No endpoint, trust root, key, owner, or provider
is selected here. Until those are supplied and independently reviewed, reports
must say `service_identity_authenticated: false` and
`external_durability_verified: false`.

## Outage, freshness, and recovery

The service returns explicit `available`, `not_found`, `stale`, and
`temporarily_unavailable` outcomes. A client must not convert a timeout, bad
signature, scope mismatch, or expired receipt into a successful current-head
check. Cached receipts may be displayed as historical observations with their
original publication and expiry times, but cannot be reported as current after
expiry. Writes are retried only with the same request id and exact bytes; the
service's reviewed idempotency window must cover the configured retry and
recovery interval.

Recovery restores immutable checkpoint objects and the head generation from a
consistent backup. Before serving writes, the recovered service verifies the
head-to-checkpoint chain and records the recovery event in an append-only
service audit log. If recovery cannot establish the last acknowledged
generation, reads report unavailable and writes remain disabled until a
separately authorized reconciliation selects a verified head. A restore from an
older backup must never silently publish an older head as current. Recovery
drills, backup custody, retention locks, deletion behavior, and the service's
own audit retention require evidence from accountable service and audit owners.

## Evidence required before implementation can claim service guarantees

- A named service owner and a separately named audit/recovery owner.
- Independently reviewed service identity, issuer/audience, key rotation and
  revocation controls, and tenant-to-service-role mapping.
- Provider evidence for create-only storage, atomic head updates, idempotency,
  retention/deletion semantics, exact-byte readback, and audit export.
- A tested backup restore and rollback-detection drill with the responsible
  owners, plus a protected or independently witnessed last-seen head.
- An operator-approved outage policy and maximum receipt freshness window.

Until these artifacts exist, this document is a reviewable design contract only.
The local checkpoint verifier remains useful for signature and byte-integrity
checks, but it must not report external retention, latest-head assurance,
independent service identity, or anti-rollback as established.

## Tenant workspace and local receipt mechanics verifier

The tenant Private evidence workspace includes a review-only form for this
check. It loads the receipt and exact artifacts from a tenant-scoped stored
bundle, checks the API session's provider-package-reviewer permission, submits
the request to the authenticated Workbench API, and records a hash-only access
event in the tenant audit chain. No service network call occurs. The API uses
the authenticated tenant ID and a separately entered provider-review bundle
digest; the uploaded storage bundle digest is only an artifact container ID.
The reviewer supplies the expected service identifier and SHA-256 of the
service public-key file from separately controlled configuration. The UI
shows the current trust limitations and does not persist verification results.

The provider-neutral offline checker verifies a receipt signature under an
operator-pinned Ed25519 public key, exact tenant/bundle/checkpoint/export
bindings, expiry, and an optional last-seen generation/head:

```sh
python3 scripts/provider_review_checkpoint_retention.py \
  receipt.json receipt-signature.json checkpoint.json complete-export.json \
  --service-public-key /secure/retention-service.pub \
  --expected-service-id retention-service.example \
  --tenant-id TENANT_ID --bundle-sha256 BUNDLE_SHA256 \
  --last-seen-pin /secure/last-seen-head.json
```

The supplied public key and service-id expectation must themselves come from a
reviewed configuration. The command verifies local receipt mechanics only. It
does not authenticate how that key or expected service id was obtained, verify
the custodian signature (run the checkpoint verifier separately), contact a
service, or establish current-head status without a protected last-seen pin.
Its report keeps service identity, external durability, independent latest-head
assurance, rollback protection, and every authorization gate false.
