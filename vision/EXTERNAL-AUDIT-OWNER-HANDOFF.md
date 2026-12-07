# External Audit Owner Evidence Handoff

**Purpose:** request the evidence needed to verify retention of a consumed AetherStack controller intent outside the local controller host. This checklist is for the responsible audit/provider owner and independent key custodian. It does not authorize production use, deployment, or retention of any new data.

## Scope and owners

Identify the exact controller environment, tenant namespace, controller-ledger checkpoint digest, retention provider, external object, and requested retention interval. Assign separate accountable people for:

- the audit provider or service owner who can retrieve and explain the retained artifact;
- the key custodian who can attest provider-signing and checkpoint/attestor key custody;
- an independent reviewer who can record key and evidence digests through a separately controlled channel.

Do not place bearer tokens, private keys, raw workload evidence, or held-out task data in this evidence package.

## Required evidence from the responsible owner

1. **Provider identity and scope:** provider/service identifier, accountable owner, tenant/account or storage boundary, object identity, region or failure domain, and the access-control policy relevant to this artifact.
2. **Exact stored checkpoint:** signed controller-ledger checkpoint, checkpoint signer public key, a copy retrieved from the provider, and a provider-signed readback observation binding checkpoint digest, stored-object digest, object identity, retrieval reference, and observation time.
3. **Retention commitment:** original provider receipt or immutable retention-policy evidence binding the exact object and retention-until time. Include legal hold/deletion behavior, policy version, and exceptions. State whether the receipt proves a configured term or an actually enforced lock.
4. **Key provenance and rotation:** provider observation-signing public key, algorithm and key identifier, issuer source, rotation/revocation process, validity interval, and a separately maintained SHA-256 pin. Also provide independently pinned checkpoint and custodian public-key digests.
5. **Custodian key ownership:** a signed key-custody receipt binding the retention-attestor public key digest to the named attestor/custodian, including custody method, access-review reference, scope, validity, issuer/attestor, and trust manifest. Supply the trust-manifest digest from an independently administered record.
6. **Retrieval and recovery drill:** named operator and witness, date, source backup/object identifier, restored bytes and digest, comparison result against the checkpoint, and any failures or exceptions. The drill must use the documented recovery path and an independent evidence source.
7. **Evidence inventory:** for every file, record a stable source reference, SHA-256 of exact bytes, source owner, collection time, reviewer, and access restrictions. Keep the inventory and independent digest record in separate failure domains.

## Local verification

Record the response artifacts in the strict evidence index before verification. Copy `vision/templates/external-audit-evidence-index-v1.json` into the access-controlled evidence package as `evidence-index.json`. Replace each `unknowns` entry with either an `artifacts` role mapped to an exact relative file path, or keep it as an explicit unknown with accountable owner, reason, and follow-up reference. Every required role must appear exactly once. Then build and verify the inventory:

```sh
python3 scripts/external_audit_evidence_inventory.py build \
  --package-root /secure/audit/evidence-package \
  --index /secure/audit/evidence-package/evidence-index.json \
  --output /secure/audit/evidence-package-inventory.json
python3 scripts/external_audit_evidence_inventory.py verify \
  --package-root /secure/audit/evidence-package \
  --inventory /secure/audit/evidence-package-inventory.json
```

The inventory records each file's role, relative path, byte count, and SHA-256, along with the exact source-index digest and every missing role's owner/reason. File hashing rejects symlink path components and non-regular files. A valid but incomplete inventory exits with status 3 and retains the unknowns. Record the printed `inventory_sha256` in an independent channel; the manifest digest is not signed and can be recomputed by someone who can replace the package.

After reviewing the source evidence and independently recording the pins, use [Controller Intent Ledger Retention Verification](CONTROLLER-INTENT-RETENTION.md) to verify the current local ledger, exact checkpoint coverage, retrieved checkpoint, provider readback, retention attestation, and custodian receipt together. A valid signature means the pinned key signed the bound bytes. It does not prove that the signer controls the named provider or that an advertised retention policy is enforced. The tool therefore keeps `provider_retention_independently_verified` and `external_anchor_independently_observed` false even when provider signatures validate. A complete file inventory only establishes that required files are present and match the recorded digests; it does not validate their claims or change any authorization gate.

For one command that resolves artifacts by their inventory roles, pass the external inventory digest and independent key/trust pins:

```sh
python3 scripts/verify_external_audit_evidence_package.py \
  --package-root /secure/audit/evidence-package \
  --inventory /secure/audit/evidence-package-inventory.json \
  --inventory-sha256 <independently-recorded-inventory-digest> \
  --ledger /secure/controller/intent-ledger.jsonl \
  --checkpoint-public-key-sha256 <independently-recorded-checkpoint-key-digest> \
  --provider-public-key-sha256 <independently-recorded-provider-key-digest> \
  --attestor-public-key-sha256 <independently-recorded-attestor-key-digest> \
  --custody-trust-manifest-sha256 <independently-recorded-custody-policy-digest> \
  --pin-origin-review /secure/audit/pin-origin-review.json \
  --pin-origin-review-signature /secure/audit/pin-origin-review-signature.json \
  --pin-origin-review-public-key /secure/reviewer/review-signing-key.pem.pub \
  --pin-origin-review-trust-manifest /secure/reviewer/trust-manifest.json \
  --pin-origin-review-trust-manifest-sha256 <independently-recorded-reviewer-policy-digest> \
  --pin-origin-review-registry /secure/audit/pin-origin-review-registry.jsonl \
  --pin-origin-review-registry-sha256 <independently-recorded-review-registry-digest> \
  --pin-origin-inspection-manifest /secure/audit/captures/capture-001/capture-manifest.json \
  --pin-origin-inspection-manifest-sha256 <captured-manifest-file-digest>
```

When supplying a reviewer receipt, also supply the complete registry path and its independently recorded digest, plus the captured inspection manifest and exact file digest. The package verifier checks the captured bytes against all four pins and the inventory, then requires the signed receipt and current registry head to bind that same manifest. The registry links each review sequence to the prior review and exposes reviewer key and trust-policy rotations. A superseded receipt cannot appear current; a revoke head is reported as revoked. It reports captured-byte comparison and reviewer-receipt validation separately; `pin_origin_independently_verified` remains false because source references are not authenticated here. Provider identity and retention remain independently unverified.

To include the result in the ordinary operator status report, pass the same evidence inputs to `scripts/summarize_operator_trial_status.py`, including `--external-audit-pin-origin-inspection-manifest` and `--external-audit-pin-origin-inspection-manifest-sha256` with the review and registry inputs. The report shows `pin_origin_review_status` as `verified_reviewer_receipt` or `revoked`, includes the registry head and rotation counts, and shows the captured-manifest digest, retriever, and byte comparison. It keeps `pin_origin_independently_verified`, `provider_identity_independently_verified`, and `external_retention_verified` false.

Provide the full set of package paths and digest pins together. A partial set exits with an error before the status report is written; the CLI does not create or replace the requested output file on that failure.

## Independent pin-origin review receipt

First collect a read-only export of each source under the approved source-access process. The importer accepts local files only and makes no network request. It preserves exact bytes with no-follow reads, a 2 MiB per-file cap, source locator/owner, retrieval identity supplied by the operator, time, expected digest, and observed digest. Configure `capture-input.json` with schema `aetherstack.external-audit-pin-source-capture-input/1`, the inventory digest, a capture ID, and one entry per pin with `pin_name`, `expected_sha256`, `source_reference`, `source_owner`, and a path relative to the supplied source root. Then:

```sh
python3 scripts/external_audit_pin_source_capture.py \
  --input /secure/audit/capture-input.json \
  --source-root /secure/audit/approved-source-exports \
  --output-root /secure/audit/captures \
  --retrieved-by <accountable-operator-id>
```

The command prints the capture-manifest file digest. Exit code 3 means bytes were captured but one or more source digests differ from the pins; do not sign that capture as an accepted match. A successful local comparison proves only that captured bytes equal the supplied digests. The source locator and retriever are recorded assertions, not authenticated source identity.

Have a reviewer separate from the four pin-source owners inspect the captured manifest and bytes, then record the source reference, source owner, and review time for each pin. The signed review binds the capture-manifest digest and exact evidence inventory digest. Keep the review receipt, signature, reviewer public key, reviewer trust manifest, and registry outside the inventory package; pass the trust-manifest and current registry digests through separately administered channels.

Create `pins.json` with exactly these keys: `checkpoint_public_key`, `provider_public_key`, `attestor_public_key`, and `custody_trust_manifest`. Each value is the lowercase SHA-256 pin already supplied to the package verifier. Create `sources.json` as a four-item array, one item per key, with `pin_name`, `source_reference`, `source_owner`, and timezone-qualified `reviewed_at`. Then:

```sh
python3 scripts/external_audit_pin_origin_review.py create \
  --review-id <review-id> --reviewer-id <independent-reviewer> \
  --inventory-sha256 <independently-recorded-inventory-digest> \
  --inspection-manifest-sha256 <captured-manifest-file-digest> \
  --pins-json /secure/audit/pins.json --sources-json /secure/audit/sources.json \
  --valid-for-seconds 2592000 --output /secure/audit/pin-origin-review.json
python3 scripts/external_audit_pin_origin_review.py sign \
  --review /secure/audit/pin-origin-review.json \
  --private-key /secure/reviewer/review-signing-key.pem \
  --output /secure/audit/pin-origin-review-signature.json
python3 scripts/external_audit_pin_origin_review.py register \
  --review /secure/audit/pin-origin-review.json \
  --signature /secure/audit/pin-origin-review-signature.json \
  --public-key /secure/reviewer/review-signing-key.pem.pub \
  --trust-manifest /secure/reviewer/trust-manifest.json \
  --trust-manifest-sha256 <independently-recorded-reviewer-policy-digest> \
  --inventory-sha256 <independently-recorded-inventory-digest> \
  --inspection-manifest-sha256 <captured-manifest-file-digest> \
  --checkpoint-public-key-sha256 <checkpoint-pin> \
  --provider-public-key-sha256 <provider-pin> \
  --attestor-public-key-sha256 <attestor-pin> \
  --custody-trust-manifest-sha256 <custody-trust-pin> \
  --registry /secure/audit/pin-origin-review-registry.jsonl
```

Record the registry digest returned by `register` in the independent channel. For a replacement or revocation under the same reviewer key and policy, create a receipt with the next sequence, set `--supersedes-review-sha256` to the current head digest, and set `--review-action accept` or `revoke`; then sign and register it. A changed reviewer key or policy digest requires a signed transition authorization from the current head reviewer. The old pinned trust manifest must explicitly permit `external_audit_pin_policy_rotation`; a manifest digest by itself is not authority to rotate.

Prepare `policy-rotation-bindings.json` with exactly these eight fields: prior and next policy SHA-256, prior and next reviewer key IDs (SHA-256 of DER SubjectPublicKeyInfo), prior and proposed review SHA-256, inventory SHA-256, and captured inspection-manifest SHA-256. Create and sign the authorization with the outgoing reviewer's key:

```sh
python3 scripts/external_audit_pin_policy_rotation.py create \
  --authorization-id <rotation-id> --authorizer-id <current-head-reviewer> \
  --bindings-json /secure/audit/policy-rotation-bindings.json \
  --review-sequence <next-sequence> --valid-for-seconds 3600 \
  --output /secure/audit/policy-rotation.json
python3 scripts/external_audit_pin_policy_rotation.py sign \
  --authorization /secure/audit/policy-rotation.json \
  --private-key /secure/reviewer/current-review-signing-key.pem \
  --output /secure/audit/policy-rotation-signature.json
```

Before registration, create a private portable bundle containing the authorization and signature, proposed review and signature, previous and next reviewer public keys and policies, exact inventory, and captured inspection manifest:

```sh
python3 scripts/external_audit_pin_rotation_evidence_bundle.py create \
  --output-dir /secure/audit/rotation-bundle-<id> \
  --previous-registry-sha256 <current-registry-digest> \
  --authorization /secure/audit/policy-rotation.json \
  --authorization-signature /secure/audit/policy-rotation-signature.json \
  --proposed-review /secure/audit/proposed-review.json \
  --proposed-review-signature /secure/audit/proposed-review-signature.json \
  --previous-reviewer-public-key /secure/reviewer/current-reviewer.pem.pub \
  --previous-policy /secure/reviewer/current-trust-manifest.json \
  --next-reviewer-public-key /secure/reviewer/next-reviewer.pem.pub \
  --next-policy /secure/reviewer/next-trust-manifest.json \
  --inventory /secure/audit/inventory.json \
  --inspection-manifest /secure/audit/capture/manifest.json \
  --source-reference <approved-evidence-reference>
```

Pass that bundle to `register` with `--rotation-evidence-bundle`, `--rotation-evidence-bundle-sha256` (the `bundle_sha256` returned by create), and `--rotation-evidence-bundle-reference` (the independently usable retrieval location). Also pass the matching `--inventory` and `--inspection-manifest` files. Registration checks the bundle digest, previous registry digest, all included artifact bytes, and consistency with the authorization and proposed review before append. The registry stores the bundle digest and retrieval reference at the rotated head; operator status reports both. Keep the bundle in the referenced durable location. A missing or tampered bundle blocks rotation.

Registration also verifies the transition signature under the prior policy digest already recorded in the current registry, checks the prior reviewer identity and complete proposed-review scope, then checks expiry and registry head again while appending. Keep the authorization and signature with the review evidence, and record any new policy digest independently. Missing, expired, wrong-key, or mismatched authorizations fail closed.

Operator status reports the current head's rotation authorization digest, authorizer ID, and authorizer key ID, along with key/policy rotation counts. These fields provide traceability only; they do not grant source-origin verification, production access, or deployment authority. A same-key, same-policy head reports null authorization and authorizer fields.

To record the exact current registry head under a separate checkpoint trust policy, authorize a checkpoint owner for `external_audit_pin_review_registry_checkpoint`, create and sign the checkpoint, then verify it using independently recorded checkpoint and trust-manifest digests:

```sh
python3 scripts/external_audit_pin_review_registry_checkpoint.py create \
  --registry /secure/audit/pin-origin-review-registry.jsonl \
  --owner-id <independent-checkpoint-owner> \
  --trust-manifest /secure/checkpoint/checkpoint-trust-manifest.json \
  --trust-manifest-sha256 <independently-recorded-checkpoint-policy-digest> \
  --output /secure/checkpoint/pin-review-registry-checkpoint.json
python3 scripts/external_audit_pin_review_registry_checkpoint.py sign \
  --checkpoint /secure/checkpoint/pin-review-registry-checkpoint.json \
  --private-key /secure/checkpoint/checkpoint-signing-key.pem \
  --output /secure/checkpoint/pin-review-registry-checkpoint-signature.json
python3 scripts/external_audit_pin_review_registry_checkpoint.py verify \
  --checkpoint /secure/checkpoint/pin-review-registry-checkpoint.json \
  --signature /secure/checkpoint/pin-review-registry-checkpoint-signature.json \
  --public-key /secure/checkpoint/checkpoint-signing-key.pem.pub \
  --trust-manifest /secure/checkpoint/checkpoint-trust-manifest.json \
  --trust-manifest-sha256 <independently-recorded-checkpoint-policy-digest> \
  --registry /secure/audit/pin-origin-review-registry.jsonl \
  --checkpoint-sha256 <independently-recorded-checkpoint-digest>
```

The checkpoint binds an exact registry snapshot, not a prefix; any later append requires a new checkpoint. A valid signature is only as trustworthy as the separately recorded checkpoint-policy digest and signer key. The checkpoint does not assert pin origin, provider identity, retention, or production authorization.

The status summarizer accepts the same checkpoint evidence as an all-or-none optional group: `--external-audit-pin-origin-registry-checkpoint`, `--external-audit-pin-origin-registry-checkpoint-signature`, `--external-audit-pin-origin-registry-checkpoint-public-key`, `--external-audit-pin-origin-registry-checkpoint-trust-manifest`, `--external-audit-pin-origin-registry-checkpoint-trust-manifest-sha256`, and `--external-audit-pin-origin-registry-checkpoint-sha256`. It verifies the checkpoint against the supplied current reviewer registry and reports `valid_checkpoint` only for an exact match. Without this group it reports `not_provided`. The checkpoint fields remain informational; readiness and production gates are unchanged.

After registration, re-verify a bundle against the exact independently recorded current registry digest and the reference stored in its rotated entry:

```sh
python3 scripts/verify_external_audit_pin_rotation_bundle.py \
  --registry /secure/audit/pin-origin-review-registry.jsonl \
  --registry-sha256 <independently-recorded-current-registry-digest> \
  --bundle-dir /secure/audit/rotation-bundle-<id> \
  --bundle-sha256 <recorded-bundle-digest> \
  --bundle-reference <recorded-bundle-location>
```

The command verifies the registry chain, bundle digest/reference, prior-registry prefix digest, copied artifacts, transition signature under the prior policy, and proposed-review signature under the next policy. It verifies those signatures at their recorded issue times so expired receipts remain auditable; it reports whether the registry entry is historical after later supersession or revocation. This is retrospective integrity evidence and does not restore a revoked review or grant authority.

For a read-only export, prepare a private mapping JSON from the exact registered bundle reference to one immediate child directory name under a controlled local root, for example `{"review-bundle://rotation-2":"rotation-bundle-2"}`. Then run:

```sh
python3 scripts/export_external_audit_pin_rotation_bundle.py \
  --registry /secure/audit/pin-origin-review-registry.jsonl \
  --registry-sha256 <independently-recorded-current-registry-digest> \
  --bundle-reference <recorded-bundle-location> \
  --bundle-sha256 <recorded-bundle-digest> \
  --bundle-root /secure/audit/bundles \
  --reference-mapping /secure/audit/bundle-reference-map.json \
  --output-dir /secure/audit/exports/rotation-2
```

The exporter verifies the registered bundle before and after copying only its manifest-listed files, then verifies the export itself. It requires a non-writable controlled root, refuses path traversal and symlinks, creates a new private destination, and never modifies the source bundle or registry. URL/object-store references need an operator-prepared mapping to a controlled local export; the command makes no network requests.

Verify with the reviewer's public key, trust manifest, and an independently recorded trust-manifest digest:

```sh
python3 scripts/external_audit_pin_origin_review.py verify \
  --review /secure/audit/pin-origin-review.json \
  --signature /secure/audit/pin-origin-review-signature.json \
  --public-key /secure/reviewer/review-signing-key.pem.pub \
  --trust-manifest /secure/reviewer/trust-manifest.json \
  --trust-manifest-sha256 <independently-recorded-reviewer-policy-digest> \
  --inventory-sha256 <independently-recorded-inventory-digest> \
  --inspection-manifest-sha256 <captured-manifest-file-digest> \
  --checkpoint-public-key-sha256 <checkpoint-pin> \
  --provider-public-key-sha256 <provider-pin> \
  --attestor-public-key-sha256 <attestor-pin> \
  --custody-trust-manifest-sha256 <custody-trust-pin>
```

Preserve the sidecar output and its trust-manifest digest with the review record. The package verifier and operator status report now expose signed reviewer-receipt verification separately from independent source validation; a valid receipt does not establish provider identity, key origin as an objective fact, retention enforcement, or production authorization.

Record the verification output digest, all inputs and pins, reviewer, exceptions, expiry, and evidence package reference. Responsible operators must evaluate provider identity and retention terms under their organization's audit and recovery process. Keep production, deployment, data-rights, and held-out gates false until those owners separately review and accept the relevant evidence.

## Request text to adapt

> Please provide the evidence listed in this handoff for controller ledger checkpoint `<checkpoint_sha256>` in environment `<environment>` by `<review_date>`. Include the original provider retention receipt, signed readback observation and retrieved checkpoint bytes, policy/version and retention-until terms, public-key provenance and rotation details, independently recorded key pins, custodian key-ownership receipt, and a witnessed retrieval/recovery drill. For each artifact, include its source reference, exact SHA-256, owner, and collection time. Do not include credentials, private keys, prompts, or private workload data. Please identify exceptions or evidence that cannot be provided and the accountable owner for each.

This text is a template only. It has not been sent to anyone.
