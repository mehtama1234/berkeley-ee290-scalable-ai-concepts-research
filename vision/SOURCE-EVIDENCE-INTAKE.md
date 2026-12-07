# Local source-evidence intake contract

`scripts/source_evidence_contract.py` records exact local source bytes with a source reference, source class, retrieval principal and time, retrieval method, inspection scope, and a separate data-rights declaration. It has no network client and never fetches a locator. Operators or synthetic fixtures supply the bytes and metadata explicitly.

The metadata JSON has exactly these fields:

```json
{
  "evidence_id": "fixture-001",
  "source_reference": "synthetic://fixture/001",
  "source_class": "synthetic",
  "retrieved_at": "2026-12-06T10:00:00Z",
  "retrieved_by": "local-test-operator",
  "retrieval_method": "synthetic_fixture",
  "inspection_scope": "complete_source_read",
  "data_rights": {
    "status": "not_applicable_synthetic",
    "authorized_uses": ["synthetic_validation"],
    "basis_reference": null,
    "decision_owner": null,
    "decided_at": null,
    "authority_sha256": null
  }
}
```

Allowed source classes are `synthetic`, `public`, `private`, and `restricted`. Inspection scope must be `complete_source_read`, `selected_sections_read`, or `metadata_only`. Synthetic inputs must use `synthetic_fixture` and can only declare `synthetic_validation`. Other sources must use `manual_export` or `authenticated_adapter`; those labels describe supplied metadata and are not independently verified.

Create and check a receipt using local files:

```sh
python3 scripts/source_evidence_contract.py create \
  --metadata /secure/evidence/source-metadata.json \
  --content /secure/evidence/source-export.bin \
  --output /secure/evidence/source-receipt.json
python3 scripts/source_evidence_contract.py verify \
  --receipt /secure/evidence/source-receipt.json \
  --content /secure/evidence/source-export.bin \
  --required-use public_evaluation
```

Verification establishes only receipt integrity and byte-digest consistency. A `permitted` rights state is a declaration: the authority digest and owner fields are not signature-checked in this contract. `data_rights_cryptographically_verified`, source authenticity, private-workload eligibility, held-out authorization, and production access therefore remain false. Do not treat this receipt as permission to use private or held-out data; a separately authenticated rights decision and the platform's remaining operator gates are required.

## Attach source evidence to trial-input preflight

`scripts/preflight_trial_inputs.py` accepts an optional receipt and exact source-content file. The report records the receipt/content verification separately from its trial role pins. A signed rights decision can be supplied with the complete independently pinned trust group:

```sh
python3 scripts/preflight_trial_inputs.py /secure/trial/inputs.json \
  --source-root /secure/trial/pins \
  --source-evidence-receipt /secure/evidence/source-receipt.json \
  --source-evidence-content /secure/evidence/source-export.bin \
  --source-evidence-use public_evaluation
```

Add `--rights-decision`, `--rights-decision-signature`, `--rights-decision-public-key`, `--rights-decision-trust-manifest`, and `--rights-decision-trust-manifest-sha256` together when verifying signed rights. The optional attachment does not add a required trial role, change `source_pins_verified`, or open `data_rights_verified`, held-out execution, or production gates. It demonstrates local evidence binding only; the files are read locally and no source connector is contacted.

## Preserve source receipts in saved decisions

Decision-record creation accepts an optional `source_evidence_bindings` array. Each entry pins the exact receipt file and content file by local reference and SHA-256 and declares the intended use. The backend rechecks both files and validates the receipt/content binding when it refreshes a saved record. Review packets retain these references and the current source-integrity report.

An entry can also include a `rights_proof` object with `decision_reference`, `decision_file_sha256`, `signature_reference`, `signature_file_sha256`, `public_key_reference`, `public_key_file_sha256`, `trust_manifest_reference`, and `trust_manifest_sha256`. The trust-manifest digest is the expected pin used by the signature verifier. Every referenced artifact is separately content-pinned and rechecked on refresh; the signed decision must match the source receipt digest, content digest, and requested use. A verified scoped permission is recorded only for that binding. A signed denial or stale/mismatched proof makes that binding fail verification.

This persisted path currently accepts only `synthetic` plus `synthetic_validation` or `public` plus `public_evaluation`; private and restricted sources fail closed. Scoped signature verification does not establish source authenticity, operator identity, or a platform-wide data-rights decision. The report keeps private workload eligibility, held-out authorization, and production access false. The trust-manifest pin is reviewable evidence; responsible operators still need to verify its origin and accept the production identity, authorization, audit, deployment, and recovery gates.

## Tenant governance pin for rights signers

When a saved binding includes a signed rights proof, its trust-manifest digest must also match the tenant's current hash-linked pin. An authenticated policy owner can inspect the current pin with `GET /api/v1/source-evidence/rights-trust-manifest-pin` and advance or revoke it with `POST` to the same endpoint. The GET revalidates the full local audit chain and current manifest and returns `audit_chain_integrity`, `audit_chain_head_sequence`, and `external_rollback_protection`. The local hash chain is reported as verified when it passes; external rollback protection remains `not_verified` until the operator anchors it in an independently protected system. The JSON body contains `action` (`approve` or `revoke`), `manifest_reference`, `manifest_sha256`, `supersedes_manifest_sha256`, and a bounded `justification`. Store the exact manifest under `data/evidence/rights-trust-manifests/`; the backend checks its digest, schema, validity window, and that it has a current key authorized for `source_evidence_rights_decision`.

### Detached anti-rollback checkpoint

After each rights-pin approval or revocation, an audit custodian can checkpoint the complete decision audit database with an operator-held, owner-only HMAC key. Write a new checkpoint file outside the repository and retain it in the independently administered audit store; the checkpoint creator refuses to overwrite an existing artifact:

```sh
python3 scripts/audit_checkpoint.py create \
  --database /var/lib/aetherstack/decision-records.sqlite3 \
  --checkpoint /approved/audit/rights-pin/checkpoint-2026-12-06-001.json \
  --key-file /run/operator-keys/aetherstack-audit-hmac.key
```

Verify that the detached checkpoint is valid and covers the tenant's current rights-pin event:

```sh
python3 scripts/verify_source_evidence_rights_pin_checkpoint.py \
  --database /var/lib/aetherstack/decision-records.sqlite3 \
  --checkpoint /approved/audit/rights-pin/checkpoint-2026-12-06-001.json \
  --key-file /run/operator-keys/aetherstack-audit-hmac.key \
  --tenant-id <tenant-id>
```

The report marks `tenant_pin_checkpoint_status: verified_current` and `checkpoint_covers_current_tenant_pin: true` only when the checkpoint HMAC and local audit prefix verify and the checkpoint includes the latest tenant pin event. An older checkpoint becomes `checkpoint_behind_current_pin` after a subsequent pin change. The report keeps `external_rollback_protection` at `not_independently_verified` until separate operator evidence establishes physical key custody, external storage durability, operator identity, and that the supplied checkpoint is the latest retained artifact. All rights, held-out, and production gates stay false.

The consolidated operator status can run the same verifier directly and include the result under `governance_gates.source_evidence_rights_pin_checkpoint`:

```sh
python3 scripts/summarize_operator_trial_status.py /approved/trial/preflight.json \
  --source-evidence-rights-pin-database /var/lib/aetherstack/decision-records.sqlite3 \
  --source-evidence-rights-pin-checkpoint /approved/audit/rights-pin/checkpoint-2026-12-06-001.json \
  --source-evidence-rights-pin-key-file /run/operator-keys/aetherstack-audit-hmac.key \
  --source-evidence-rights-pin-tenant-id <tenant-id> \
  --output /approved/trial/operator-status-with-rights-pin.json
```

All four inputs are required together. The summary reruns the verifier rather than trusting a copied verification report. It still cannot prove that the supplied checkpoint is the latest retained one or that the key is in independent custody.

### Custodian latest-head claim

To make the latest-checkpoint claim reviewable, a separate custodian can create an expiring head receipt after the fresh HMAC checkpoint is retained. The receipt binds the exact checkpoint bytes, current tenant pin sequence/action, and a pinned signer trust-manifest digest. The custodian signs it with an Ed25519 key authorized for `source_evidence_rights_pin_checkpoint_head`:

```sh
python3 scripts/source_evidence_rights_pin_latest_head.py create \
  --database /var/lib/aetherstack/decision-records.sqlite3 \
  --checkpoint /approved/audit/rights-pin/checkpoint-2026-12-06-001.json \
  --key-file /run/operator-keys/aetherstack-audit-hmac.key \
  --tenant-id <tenant-id> \
  --custodian-id <independent-audit-custodian> \
  --trust-manifest-sha256 <pinned-custodian-trust-manifest-sha256> \
  --valid-for-seconds 86400 \
  --output /approved/audit/rights-pin/latest-head.json

python3 scripts/source_evidence_rights_pin_latest_head.py sign \
  /approved/audit/rights-pin/latest-head.json \
  --private-key /run/operator-keys/audit-custodian-ed25519.pem \
  --output /approved/audit/rights-pin/latest-head.sig.json
```

Record the receipt's `receipt_sha256` in a separately maintained, access-controlled latest-head pin. Verification requires that expected digest from that separate source, along with the signature and pinned trust manifest:

```sh
python3 scripts/source_evidence_rights_pin_latest_head.py verify \
  --database /var/lib/aetherstack/decision-records.sqlite3 \
  --checkpoint /approved/audit/rights-pin/checkpoint-2026-12-06-001.json \
  --key-file /run/operator-keys/aetherstack-audit-hmac.key \
  --tenant-id <tenant-id> \
  --receipt /approved/audit/rights-pin/latest-head.json \
  --signature /approved/audit/rights-pin/latest-head.sig.json \
  --public-key /approved/audit/audit-custodian-ed25519.pub \
  --trust-manifest /approved/audit/audit-custodian-trust.json \
  --trust-manifest-sha256 <pinned-custodian-trust-manifest-sha256> \
  --expected-receipt-sha256 <independently-maintained-latest-head-digest>
```

The consolidated operator summary accepts the same head receipt, signature, public key, trust manifest and digest values through `--source-evidence-rights-pin-head-receipt`, `--source-evidence-rights-pin-head-signature`, `--source-evidence-rights-pin-head-public-key`, `--source-evidence-rights-pin-head-trust-manifest`, `--source-evidence-rights-pin-head-trust-manifest-sha256`, and `--source-evidence-rights-pin-head-expected-receipt-sha256` together with the four checkpoint arguments above. It confirms the signature and supplied digest match the current checkpoint, but it cannot establish the source of that expected digest or physical key custody; those fields remain false and external rollback protection remains `not_independently_verified` until a responsible operator independently validates the pin source and custody.

For runtime reconciliation, the custodian's separately approved latest receipt digest can be installed in a short-lived pin file and mounted read-only into the operator-status process. Create the pin in the controlled operator environment:

```sh
python3 scripts/source_evidence_rights_pin_head_runtime_pin.py create \
  --tenant-id <tenant-id> \
  --head-receipt-sha256 <latest-head-receipt-sha256> \
  --pinned-by <responsible-reviewer> \
  --approval-reference <change-or-review-reference> \
  --valid-for-seconds 86400 \
  --output /approved/governance/rights-pin/latest-head-runtime-pin.json
```

Mount that file read-only at the runtime path, then pass `--source-evidence-rights-pin-head-runtime-pin-file /run/aetherstack/governance/rights-pin/latest-head-runtime-pin.json` to the consolidated summary. The summary checks the exact tenant and receipt digest, file owner and permissions, mount read-only flags, and expiry before verifying the signed head receipt. Omit `--source-evidence-rights-pin-head-expected-receipt-sha256` when using this runtime pin. The report marks the runtime mount check as verified but still leaves pin-origin authentication and physical custodian-key custody false; a read-only mount alone does not prove who approved or supplied its contents.

### Signed approval for the runtime pin

An independent custodian can sign an approval that binds the exact pin-file bytes, tenant, head digest, review reference, trust policy, and expiry. The signer trust manifest must authorize `source_evidence_rights_pin_runtime_pin_approval`. Create the receipt from the approved pin file, then sign it in the custodian-controlled environment:

```sh
python3 scripts/source_evidence_rights_pin_runtime_pin_approval.py create \
  --pin-file /approved/governance/rights-pin/latest-head-runtime-pin.json \
  --approver-id <independent-pin-approver> \
  --approval-reference <review-or-change-reference> \
  --trust-manifest-sha256 <pinned-approver-trust-manifest-sha256> \
  --valid-for-seconds 86400 \
  --output /approved/governance/rights-pin/runtime-pin-approval.json

python3 scripts/source_evidence_rights_pin_runtime_pin_approval.py sign \
  /approved/governance/rights-pin/runtime-pin-approval.json \
  --private-key /run/operator-keys/pin-approver-ed25519.pem \
  --output /approved/governance/rights-pin/runtime-pin-approval.sig.json
```

Create a separate short-lived runtime pin for the approval receipt digest, then place it on an owner-controlled read-only mount. Its content is integrity checked, but the report still marks its origin independently unauthenticated until a responsible operator verifies the mount and pinning process:

```sh
python3 scripts/source_evidence_rights_pin_runtime_approval_pin.py create \
  --tenant-id <tenant-id> --approval-receipt-sha256 <approval-receipt-digest> \
  --pinned-by <reviewer> --approval-reference <review-reference> \
  --valid-for-seconds 86400 --output /secure/runtime/approval-digest-pin.json
python3 scripts/source_evidence_rights_pin_approval_digest_registry.py append \
  --registry /secure/registry/approval-digest-pins.jsonl \
  --pin-file /secure/runtime/approval-digest-pin.json --tenant-id <tenant-id>
```

Keep the JSONL registry in storage controlled by the responsible custodian; the append command checks the mounted pin and creates a hash-linked per-tenant succession entry. Mount both the current pin and registry read-only for status. Supply the pin and its mount table through `--source-evidence-rights-pin-head-approval-digest-pin-file` and `--source-evidence-rights-pin-head-approval-digest-pin-mountinfo`, and the registry and its mount table through `--source-evidence-rights-pin-head-approval-digest-registry` and `--source-evidence-rights-pin-head-approval-digest-registry-mountinfo`. Supply the approval receipt, signature, public key, trust manifest, and pinned trust-manifest digest through `--source-evidence-rights-pin-head-approval-receipt`, `--source-evidence-rights-pin-head-approval-signature`, `--source-evidence-rights-pin-head-approval-public-key`, `--source-evidence-rights-pin-head-approval-trust-manifest`, and `--source-evidence-rights-pin-head-approval-trust-manifest-sha256`. Status requires the digest pin to match the registry's latest tenant entry and the current signed receipt, and validates tenant, file ownership and permissions, read-only mounts, and expiry. Approval verification also rejects a changed rights-pin file, wrong tenant/head, expired receipt, or wrong signer policy. A local hash chain and read-only mount do not independently prove the registry's origin, administrator, or resistance to restoring an older registry snapshot; the report keeps those claims and physical key custody false until an operator validates their origin.

Before supplying the registry to status, ask the accountable custodian to create and sign a checkpoint whose trust manifest pins the custodian key for `decision_review_registry_checkpoint`. Keep the checkpoint, signature, registry, and current pin on read-only mounts for the verifier. The checkpoint covers the exact registry bytes and must include the current tenant entry. For each renewal, create a successor using the prior checkpoint and signature; status can verify the successor link by also supplying the predecessor files. Example for the first checkpoint:

```sh
python3 scripts/source_evidence_rights_pin_approval_digest_checkpoint.py create \
  --registry /secure/registry/approval-digest-pins.jsonl \
  --owner-id <custodian-owner> --trust-manifest /secure/trust/custodians.json \
  --trust-manifest-sha256 <trust-manifest-sha256> \
  --output /secure/checkpoints/approval-digest-registry.json
python3 scripts/source_evidence_rights_pin_approval_digest_checkpoint.py sign \
  --checkpoint /secure/checkpoints/approval-digest-registry.json \
  --private-key /secure/keys/registry-checkpoint-signer.pem \
  --output /secure/checkpoints/approval-digest-registry-signature.json
```

Pass these files through `--source-evidence-rights-pin-head-approval-digest-checkpoint`, `--source-evidence-rights-pin-head-approval-digest-checkpoint-signature`, `--source-evidence-rights-pin-head-approval-digest-checkpoint-public-key`, `--source-evidence-rights-pin-head-approval-digest-checkpoint-trust-manifest`, and `--source-evidence-rights-pin-head-approval-digest-checkpoint-trust-manifest-sha256`; use `--source-evidence-rights-pin-head-approval-digest-checkpoint-mountinfo` when status runs in a mount namespace with a separate mount table. For later checkpoints, also pass the prior checkpoint, signature, public key, and trust manifest with the `--source-evidence-rights-pin-head-approval-digest-checkpoint-previous*` options. A valid signature and pinned trust policy establish cryptographic integrity of the named checkpoint. They do not independently establish who controls that key, whether the supplied checkpoint is the latest copy, or whether all checkpoint storage resists rollback. Keep those origins, key custody, external durability, and production gates unverified until responsible operators provide independent evidence.

To make status compare that signed checkpoint to a separately retained current-head pointer, first verify the checkpoint and save the JSON report. The accountable custodian should place the short-lived pointer in a separately administered location, then mount it read-only for the status process:

```sh
python3 scripts/source_evidence_rights_pin_approval_digest_checkpoint.py verify \
  --registry /secure/registry/approval-digest-pins.jsonl \
  --checkpoint /secure/checkpoints/approval-digest-registry.json \
  --signature /secure/checkpoints/approval-digest-registry-signature.json \
  --public-key /secure/keys/registry-checkpoint-signer.pub \
  --trust-manifest /secure/trust/custodians.json \
  --trust-manifest-sha256 <trust-manifest-sha256> \
  --tenant-id <tenant-id> > /secure/checkpoints/verified-checkpoint-report.json
python3 scripts/source_evidence_rights_pin_approval_digest_checkpoint_pin.py create \
  --checkpoint-report /secure/checkpoints/verified-checkpoint-report.json \
  --tenant-id <tenant-id> --pinned-by <accountable-witness> \
  --approval-reference <witness-reference> --valid-for-seconds 86400 \
  --output /separate-witness-mount/current-approval-digest-checkpoint-pin.json
```

Supply the pointer through `--source-evidence-rights-pin-head-approval-digest-checkpoint-pin` and its mount table through `--source-evidence-rights-pin-head-approval-digest-checkpoint-pin-mountinfo`. Status verifies that its tenant, checkpoint sequence and digest, registry digest, and tenant head match the signed checkpoint. This detects a stale checkpoint when the pointer is retained separately. A read-only mount and a person-supplied pointer still do not prove who controls that source or that it cannot itself be rolled back. Keep pointer origin, root custody, and external rollback protection unverified until the organization independently validates the witness and storage controls.

Have a second accountable witness sign the exact pointer bytes with a distinct Ed25519 key. Pin that key in a trust manifest allowing `source_evidence_rights_pin_approval_digest_checkpoint_pin_witness`; the witness key must differ from the checkpoint signer. First save the JSON reports produced by the checkpoint and pointer verifiers, then create and sign the witness receipt:

```sh
python3 scripts/source_evidence_rights_pin_approval_digest_checkpoint_pin.py verify \
  --pin-file /separate-witness-mount/current-approval-digest-checkpoint-pin.json \
  --checkpoint-report /secure/checkpoints/verified-checkpoint-report.json \
  --tenant-id <tenant-id> > /secure/checkpoints/verified-pointer-report.json
python3 scripts/source_evidence_rights_pin_approval_digest_checkpoint_witness.py create \
  --pin-file /separate-witness-mount/current-approval-digest-checkpoint-pin.json \
  --pin-report /secure/checkpoints/verified-pointer-report.json \
  --checkpoint-report /secure/checkpoints/verified-checkpoint-report.json \
  --witness-id <second-witness> --witness-reference <review-reference> \
  --trust-manifest-sha256 <witness-trust-manifest-sha256> \
  --valid-for-seconds 86400 --output /secure/witness/checkpoint-pointer-receipt.json
python3 scripts/source_evidence_rights_pin_approval_digest_checkpoint_witness.py sign \
  --receipt /secure/witness/checkpoint-pointer-receipt.json \
  --private-key /secure/keys/second-witness.pem \
  --output /secure/witness/checkpoint-pointer-signature.json
```

Give operator status the receipt, signature, witness public key, trust manifest, and pinned trust-manifest digest through `--source-evidence-rights-pin-head-approval-digest-witness-receipt`, `--source-evidence-rights-pin-head-approval-digest-witness-signature`, `--source-evidence-rights-pin-head-approval-digest-witness-public-key`, `--source-evidence-rights-pin-head-approval-digest-witness-trust-manifest`, and `--source-evidence-rights-pin-head-approval-digest-witness-trust-manifest-sha256`. Verification checks the second key's signature and trust policy and binds the receipt to the exact pointer bytes and current checkpoint. It still cannot prove that the witness identity or key custody is real from local files alone; retain those claims as unverified until separately audited.

To attach a reviewed custody statement to the witness key, provide an existing signed `operator_key_custody_attestation` receipt that names the witness public key's exact bytes and key ID. Its attestor must be a different identity, have role `Independent Pin Witness`, and use custody scope `AetherStack rights-pin checkpoint pointer witness signing`. The trust manifest must pin the attestor key and allow `operator_key_custody_attestation`. Pass the custody receipt, signature, attestor public key, trust manifest, and its digest through `--source-evidence-rights-pin-head-approval-digest-witness-custody-receipt`, `--source-evidence-rights-pin-head-approval-digest-witness-custody-signature`, `--source-evidence-rights-pin-head-approval-digest-witness-custody-signer-public-key`, `--source-evidence-rights-pin-head-approval-digest-witness-custody-trust-manifest`, and `--source-evidence-rights-pin-head-approval-digest-witness-custody-trust-manifest-sha256`. Status verifies the custody statement against the same public key used for the checkpoint-pointer witness. The report labels it an authenticated signed custody claim and keeps physical custody independently observed and verified false; the stated HSM, KMS, or offline provenance method remains a claim until audited.

### Identity provenance boundary for witness and attestor

The deployment identity configuration acknowledgement is not evidence of a human witness identity. It authenticates a platform review of workload issuer/JWKS/audience settings, deployment claims, and a deployment trust-manifest digest. It does not map an operator principal to either the checkpoint-pointer witness key or the custody-attestor key. Likewise, a valid signature proves that the signer controls the signing key represented by the supplied public key; a trust-manifest owner string alone does not prove that person's real-world or directory identity. Do not use either artifact to report witness origin or independent key custody as established.

The next evidence contract must bind each role separately to a deployment-controlled identity source: exact issuer and audience, stable subject identifier, tenant or organization namespace, role, key ID and algorithm, validity interval, and revocation/status reference. It must bind the witness subject to the witness receipt key and the distinct attestor subject to the custody-receipt signing key, and be signed or otherwise verifiable against a source configured outside the receipt itself. Keep the current status fields `*_origin_independently_authenticated` and `*_key_custody_independently_verified` false until this binding is verified and an accountable operator validates the identity source and key-custody controls. Synthetic fixtures can exercise matching and rejection mechanics only; they must not be described as operator identity evidence.

### Signed operator-key identity-binding receipt

The `operator-key-identity-binding-v1` receipt now defines that binding claim for one subject and one public key. Issue separate receipts for the pointer witness and its distinct custody attestor. Each receipt carries the identity issuer and audience, policy digest, stable subject, tenant namespace, role, exact key ID/algorithm and public-key-byte digest, a revocation-registry digest and check time, and a maximum 90-day validity window. Sign it as `operator_key_identity_binding` with a key allowed for that artifact in a trust manifest whose exact SHA-256 is pinned independently.

Verify a receipt using the existing external governance verifier and the exact PEM public key named in the receipt:

```sh
python3 scripts/verify_external_governance_receipt.py /secure/identity/witness-binding.json \
  --signature /secure/identity/witness-binding.signature.json \
  --public-key /secure/identity/directory-authority.pub \
  --trust-manifest /secure/identity/directory-authority-trust.json \
  --trust-manifest-sha256 <independently-pinned-trust-manifest-sha256> \
  --subject-public-key /secure/witness/checkpoint-pointer.pub
```

Verification requires the pinned signer owner to equal `identity_authority_id`, checks exact subject-key bytes and key ID, rejects expired receipts and revocation checks older than 24 hours, and labels the result an authenticated identity-binding claim. It now also requires a fresh identity-authority-signed revocation-registry snapshot. The binding's registry digest must match that receipt, and the registry must contain the exact subject/tenant/role/key tuple with status `active`; missing or revoked entries fail closed. Registry snapshots expire within 24 hours. A valid snapshot still does not prove it is the globally latest registry head or independently validate the identity provider's policy. Status therefore keeps `identity_source_independently_verified` and `revocation_registry_latest_head_independently_verified` false.

Consolidated operator status can verify a distinct witness binding and attestor binding against the exact witness and custody-signer keys. Supply both receipt/signature pairs, the signed revocation-registry receipt/signature, and the identity-authority public key, trust manifest, and pinned trust-manifest digest with `--source-evidence-rights-pin-head-approval-digest-witness-identity-binding-receipt`, `--source-evidence-rights-pin-head-approval-digest-witness-identity-binding-signature`, `--source-evidence-rights-pin-head-approval-digest-attestor-identity-binding-receipt`, `--source-evidence-rights-pin-head-approval-digest-attestor-identity-binding-signature`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-receipt`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-signature`, `--source-evidence-rights-pin-head-approval-digest-identity-authority-public-key`, `--source-evidence-rights-pin-head-approval-digest-identity-trust-manifest`, and `--source-evidence-rights-pin-head-approval-digest-identity-trust-manifest-sha256`. Create a short-lived pin for the verified registry report with `scripts/operator_key_revocation_registry_runtime_pin.py create`, then place that pointer in separately administered read-only storage. Pass it to status as `--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-runtime-pin`; use `--source-evidence-rights-pin-head-approval-digest-identity-revocation-registry-runtime-pin-mountinfo` when status needs a non-default mount table. Status checks mount read-only state, ownership and permissions, expiry, and exact registry digest/sequence. A pointer can still be rolled back by whoever controls its storage, so the report explicitly keeps rollback protection and latest-head verification false until an independent monotonic anchor is configured. Status matches subject, role, tenant namespace, and key ID against the already verified witness and custody receipt and rejects same-subject reuse. It reports those bindings and the revocation snapshot as authenticated claims only; witness origin, independent key custody, authorization, and production gates remain false. Do not use synthetic identities to represent real operators.

### Independent registry-head succession receipt

An independent registry witness can attest the exact digest and sequence of each signed revocation snapshot using `scripts/operator_key_revocation_registry_head.py`. The head-witness key must be distinct from the identity-authority registry signer and pinned in a separately administered trust manifest allowing `operator_key_revocation_registry_head`. For sequence 1, create and sign the initial head receipt. For each later registry snapshot, supply the previous head receipt when creating the successor; verification requires contiguous registry sequence, matching previous-registry digest, and the exact predecessor head receipt digest. Verify with the current registry report and the prior receipt, signature, and registry report for sequence 2 and later:

```sh
python3 scripts/operator_key_revocation_registry_head.py verify \
  --registry-report /secure/identity/current-registry-verification.json \
  --receipt /secure/identity/current-registry-head.json \
  --signature /secure/identity/current-registry-head.signature.json \
  --public-key /secure/identity/independent-registry-witness.pub \
  --trust-manifest /secure/identity/registry-witness-trust.json \
  --trust-manifest-sha256 <independently-pinned-witness-trust-digest> \
  --previous-registry-report /secure/identity/previous-registry-verification.json \
  --previous-receipt /secure/identity/previous-registry-head.json \
  --previous-signature /secure/identity/previous-registry-head.signature.json
```

The verifier reports succession continuity while keeping `latest_head_independently_verified` and rollback protection false. A valid chain can still be replayed from an earlier head if no separately administered current-head pin is supplied. The head receipt is consumed by consolidated operator status, which can additionally compare it to a hash-linked append-only head-anchor journal. Create journal entries only from a verified head report with `scripts/operator_key_revocation_head_anchor_registry.py append`; status can read and validate the journal with `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-anchor-registry` and its optional mountinfo override. Journal verification checks exact succession, chain integrity, file owner/mode, and read-only mount. A journal administrator can still restore an earlier valid journal; journal origin and rollback protection remain false. Use synthetic evidence for mechanics until an accountable operator establishes an independently administered monotonic floor and recovery procedure.

An independently managed checkpoint signer can create a signed record over the exact anchor journal using `scripts/operator_key_revocation_head_anchor_checkpoint.py create`, `sign`, and `verify`. The checkpoint binds the journal digest, number of entries, current head receipt, checkpoint sequence, predecessor checkpoint digest, expiry, and exact signer-policy digest. Its signing key must be permitted for `operator_key_revocation_head_anchor_checkpoint` by the pinned trust manifest. For checkpoint sequence 2 and later, supply both the predecessor checkpoint and its signature to verify; status accepts these through `--source-evidence-rights-pin-head-approval-digest-identity-revocation-previous-checkpoint` and `--source-evidence-rights-pin-head-approval-digest-identity-revocation-previous-checkpoint-signature`. Status validates the predecessor signature with the same pinned key and policy. Consolidated operator status accepts the checkpoint receipt, signature, public key, trust manifest and digest, anchor journal, plus optional predecessor checkpoint through `--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-signature`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-public-key`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-trust-manifest`, and `--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-trust-manifest-sha256`. Optionally create a short-lived runtime pin and pass it with `--source-evidence-rights-pin-head-approval-digest-identity-revocation-checkpoint-runtime-pin`; use the corresponding `...-runtime-pin-mountinfo` option for a separate mount namespace. Status checks its signature and signer policy against the exact journal and reports that match. A supplied pin is checked for exact checkpoint binding, owner/mode, expiry, and read-only mount. It does not verify that the supplied checkpoint is the newest externally stored checkpoint. Keep independent origin and rollback protection false until the signing service, storage, monotonic behavior, and recovery process are independently reviewed by accountable operators.

Consolidated operator status now accepts the current head receipt, signature, public key, head-witness trust manifest, and pinned trust-manifest digest through `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-receipt`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-signature`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-public-key`, `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-trust-manifest`, and `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-trust-manifest-sha256`. For registry sequence 2 and later, also supply the predecessor head receipt and signature with `--source-evidence-rights-pin-head-approval-digest-identity-previous-revocation-head-receipt` and `--source-evidence-rights-pin-head-approval-digest-identity-previous-revocation-head-signature`. The predecessor head's signature and signed registry digest/sequence remain verifiable after its short-lived attestation expires; status sets succession verified only when the current head binds the current signed registry and exact predecessor chain.

Create a short-lived runtime pin for the verified head report with `scripts/operator_key_revocation_head_runtime_pin.py create`, place it in separately administered read-only storage, and pass it to status as `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-runtime-pin`. Use `--source-evidence-rights-pin-head-approval-digest-identity-revocation-head-runtime-pin-mountinfo` for a separate mount namespace. Status checks mount read-only state, ownership, permissions, expiry, and exact head receipt digest, registry digest, and sequence. This still proves only that the supplied pointer matches the supplied head chain: the storage administrator could restore an older valid pin, so `latest_head_independently_verified` and rollback protection remain false until the pin source and monotonic floor are independently reviewed.

The POST route works only in OIDC API mode and requires the identity role `aetherstack:trial:source-evidence-rights-owner`. The signed OIDC subject, tenant, role, action, predecessor pin, and reason enter the existing append-only hash-linked audit chain. Approvals must supersede the latest tenant pin; revocation targets the current approved digest. The current pin is tenant scoped, rechecked when saved decisions are read, and a missing, revoked, stale, or different pin makes a signed-rights binding unverified. Local mode and other roles cannot advance it. The IdP role assignment and audit database deployment remain under the responsible organization; this pin changes no data-rights, held-out, deployment, recovery, or production authorization gate.

## Separately signed rights decision

An accountable authority may issue an Ed25519 decision tied to the exact source-receipt digest, content digest, and one requested use. The authority key must be allowed for `source_evidence_rights_decision` in a trust manifest whose exact digest is recorded independently. Create and sign the decision with the authority's key, then pass the full verification group to the local source-receipt verifier:

```sh
python3 scripts/source_evidence_rights_decision.py create \
  --decision-id <decision-id> --decision-owner <accountable-owner> \
  --basis-reference <rights-basis-reference> \
  --source-evidence-receipt-sha256 <source-receipt-digest> \
  --content-sha256 <source-content-digest> \
  --requested-use private_workload --decision permitted \
  --valid-for-seconds 86400 --output /secure/evidence/rights-decision.json
python3 scripts/source_evidence_rights_decision.py sign \
  --decision /secure/evidence/rights-decision.json \
  --private-key /secure/authority/rights-decision-key.pem \
  --output /secure/evidence/rights-decision-signature.json
python3 scripts/source_evidence_contract.py verify \
  --receipt /secure/evidence/source-receipt.json \
  --content /secure/evidence/source-export.bin \
  --required-use private_workload \
  --rights-decision /secure/evidence/rights-decision.json \
  --rights-decision-signature /secure/evidence/rights-decision-signature.json \
  --rights-decision-public-key /secure/authority/rights-decision-key.pem.pub \
  --rights-decision-trust-manifest /secure/authority/rights-policy.json \
  --rights-decision-trust-manifest-sha256 <independently-recorded-policy-digest>
```

This verifies only the signed decision, its authority policy pin, expiry, and exact receipt/content/use scope. A verified denial overrides a broader unsigned declaration. Even a verified permission does not make a private workload eligible or authorize held-out execution; tenant isolation, workload authorization, deployment, recovery, and other accountable gates remain separate.

## External monotonic-floor receipt mechanics

The repository now defines `scripts/operator_key_revocation_head_anchor_floor_receipt.py` to create, sign, and verify a floor receipt over a signed head-anchor checkpoint. The trusted floor key must be allowed for `operator_key_revocation_head_anchor_floor_receipt` in its pinned trust manifest, and must be administered separately from the checkpoint signer. Receipts bind the floor sequence, checkpoint sequence/digest, journal digest, service ID, expiry, and predecessor receipt; sequence 2+ requires its predecessor signature and an advancing checkpoint sequence. This is a contract test using synthetic material, not an implemented external storage adapter. Verification explicitly leaves external monotonic behavior false. Do not report latest-head or rollback protection until the responsible operator validates the service's actual durable state, service identity, anti-rollback enforcement, outage behavior, and recovery procedure.

The verifier also rejects a floor signature that uses the checkpoint-signing key. When creating a floor receipt, provide the checkpoint signer key ID from the verified checkpoint report as `--checkpoint-signer-key-id`; the verifier compares that recorded ID with the actual checkpoint report and the floor signature key. This records separation in the signed artifact, but it does not show that different people or independent administrative domains operate the keys.

Consolidated operator status accepts this evidence through `--source-evidence-rights-pin-head-approval-digest-identity-revocation-floor-receipt`, `...-floor-signature`, `...-floor-public-key`, `...-floor-trust-manifest`, and `...-floor-trust-manifest-sha256`. For floor sequence 2 and later, also supply `...-previous-floor-receipt` and `...-previous-floor-signature`. Status verifies the signed receipt and exact verified checkpoint binding, but always reports the external monotonic behavior as unverified; no real external provider has been connected or independently reviewed.

An accountable operator can record a review of provider identity, durable persistence, anti-rollback controls, fail-closed outage behavior, and a passed recovery drill with `scripts/operator_key_revocation_head_anchor_provider_review.py create`, `sign`, and `verify`. The review binds the exact verified floor receipt, reviewer role and ID, separate reviewer trust policy, and evidence references with SHA-256 digests. Consolidated status accepts the review receipt/signature/public-key/trust-policy group through the `...-identity-revocation-provider-review*` CLI options. It reports the signed review claims but keeps `actual_provider_controls_independently_verified` false; the references still need to resolve to authorized external evidence and the reviewer identity requires independent authentication.
The reviewer's key must also have an active identity-binding receipt with role `operator_floor_provider_reviewer` in the signed identity revocation registry. Supply the binding receipt and signature through `...-identity-revocation-provider-review-identity-binding-receipt` and `...-identity-revocation-provider-review-identity-binding-signature`, together with the existing identity-authority, revocation-registry, witness, and custody inputs for consolidated status. The status report calls this an authenticated claim only; it does not independently validate the identity source or the reviewer's organizational authority.

## Provider-review evidence package integrity

Operator provider-review status can consume a manifest with one content-addressed item each for provider identity, persistence, anti-rollback, and recovery-drill evidence. The manifest is bound to the signed review receipt and the verifier checks that each package file remains within the supplied evidence root and matches the reviewed digest. This establishes local package integrity only. It does not establish evidence-source authenticity, authorization to retrieve or use the material, the truth of provider claims, or organizational authority for the reviewer. Keep semantic verification, production identity, authorization, deployment, and recovery gates closed until independently sourced evidence and responsible-operator decisions satisfy those requirements.

Each item in a provider-review evidence package now carries a source-evidence contract receipt alongside the evidence bytes. Package creation and status verification validate receipt integrity, retrieval metadata, intended-use declaration, source reference, and the exact content digest. The current provider-review bundle does not yet supply a signed rights-decision trust group for these source receipts; status therefore explicitly leaves cryptographic data-rights verification and source authenticity false. Receipt metadata such as `retrieved_by` is an assertion and is not an authenticated retrieval identity. Keep private and held-out use unauthorized until rights decisions, retrieval identity, and source authenticity are independently established.

## Per-item rights decisions for provider-review evidence

For non-synthetic evidence, the provider-review evidence manifest can now reference a signed rights decision, its signature, and the decision signer public key per item. Consolidated status verifies each decision against the exact source receipt digest, content digest, and required use, using the separately supplied source-rights trust-manifest file and pinned SHA-256. Any partial rights bundle, wrong scope, invalid signature, stale decision, or absent decision fails closed. The status reports the number of cryptographically verified decisions and the permitted/denied split separately. This verifies scoped use decisions only; it does not authenticate the evidence source or `retrieved_by` assertion, approve private or held-out workloads, or grant production access.

To create an entry with a signed rights bundle, pass the matching `--<claim>-rights-decision`, `--<claim>-rights-signature`, and `--<claim>-rights-public-key` options to the provider-review evidence-manifest creator (for example, `--persistence-rights-decision`). During status verification, pass `--rights-trust-manifest` and its independently recorded `--rights-trust-manifest-sha256`. Consolidated status exposes the corresponding source-rights trust-manifest and digest flags. A verified denial still counts as a cryptographically verified decision, but is counted separately from permission; it must not be interpreted as allowed use.

The signed operator provider-review receipt now pins the SHA-256 digest of each of its four source-evidence receipts (provider identity, persistence, anti-rollback, and recovery drill). When creating a provider review, supply `--provider-identity-source-receipt-sha256`, `--persistence-source-receipt-sha256`, `--anti-rollback-source-receipt-sha256`, and `--recovery-drill-source-receipt-sha256`. The later evidence-package verifier requires those exact receipt digests. This makes any change to receipt metadata visible against the signed review, but it does not authenticate the named retriever, source system, or capture process.

## Signed capture attestations

`scripts/source_evidence_capture_attestation.py` creates, signs, and verifies a capture claim over an existing source receipt and exact content bytes. The attestation binds the receipt digest, content digest, source reference, `retrieved_by`, retrieval method, capture-system ID, and a validity window. Verification requires an Ed25519 signature and a separately supplied trial-readiness trust manifest whose digest is checked and that authorizes `source_evidence_capture_attestation`; the key owner must match the receipt's `retrieved_by` value.

For a provider-review package, create the attestation/signature/key for each claim, provide them to the evidence-manifest creator through `--<claim>-capture-attestation`, `--<claim>-capture-signature`, and `--<claim>-capture-public-key`, then verify with `--capture-trust-manifest` and `--capture-trust-manifest-sha256`. Include each attestation digest in the signed provider review using its `--<claim>-capture-attestation-sha256` option. Consolidated status accepts the pinned capture trust manifest and reports the verified capture-attestation count. The trust policy authenticates a signed retriever claim under its configured key owner; independent identity-provider binding, source-system authenticity, and correctness of the capture adapter remain unverified. Production, private-workload, and held-out gates remain closed.

## Tenant identity binding for capture signers

When verifying a provider-review package through consolidated operator status, each signed capture attestation must also include an identity-binding receipt and signature for its capture public key. The identity authority must bind the capture signer to the receipt's `retrieved_by` subject, the requested tenant, and role `source_evidence_retriever`; the binding must match an active row in the signed identity revocation registry. Supply the package's per-item identity-binding receipt/signature and the existing identity-authority public key, trust-manifest pin, tenant ID, and signed revocation-registry receipt/signature. Status reports the verified binding count while keeping independent identity-source validation false. A signed active-registry claim is not evidence that the identity provider or its administrative controls were independently inspected.

If the signed capture attestations are included in the provider review, also provide each corresponding `--<claim>-capture-attestation-sha256` when creating the review. To create the package manifest, use `--<claim>-retriever-identity-binding` and `--<claim>-retriever-identity-binding-signature` with each capture public key. The identity-binding receipt signer and revocation registry are verified through the existing tenant identity-authority inputs to consolidated status; the identity provider's source and operational independence still require responsible-operator review.

## Pinned GitHub adapter receipt bridge

`app/backend/github_evidence.py` exposes `import_pinned_github_source_evidence` for an authenticated adapter integration. It reuses the immutable-commit importer and byte-hash check, then emits a source-evidence contract receipt bound to the imported content digest and caller-supplied adapter principal. The source class must be explicitly identified as public, private, or restricted. Every generated receipt leaves data rights `pending`; successful GitHub authentication is not a use-rights decision. When configured with a capture private-key path, a capture trust-manifest digest pin, and capture-system ID, it also creates a signed capture attestation and public key artifact. Tenant identity-binding evidence must still be supplied by the tenant identity authority and verified against its active revocation registry. The adapter cannot declare itself tenant-authorized, and production and held-out use remain closed.

Provider-review package verification now fails closed for `private` or `restricted` captured sources unless both the retriever identity-binding receipt/signature and the full identity-authority trust pin, expected tenant, and signed revocation-registry receipt/signature are supplied. It verifies that the bound subject matches `retrieved_by`, the tenant matches the requested tenant, the role is `source_evidence_retriever`, the public-key ID matches the capture signer, and the signer has an active registry row. Public-source package review retains its existing signed-rights and optional identity-binding checks; this still does not independently authenticate the external identity provider or grant production access.

The authenticated API currently has no configured GitHub credential broker or endpoint for ingesting the adapter's capture-signature and tenant-binding bundle. Do not send source credentials in API request bodies. Use the repository CLI/import flow and operator-controlled evidence package until the deployment owner defines the credential and artifact handoff interfaces; this is an integration dependency, not evidence that production private-source access is approved.

For an authenticated pre-fetched handoff, `POST /api/v1/private-evidence/bundles` accepts JSON with schema `aetherstack.private-evidence-bundle-upload/1` and an `artifacts` array of `{name, content_base64, sha256}` items. Upload bytes and decoded artifact bytes are each limited to 4 MiB, with at most 64 unique safe names. `X-AetherStack-Content-SHA256` pins the exact upload body. The API stores each artifact by digest under the verified tenant namespace and appends import/export events to the tenant audit chain. `GET /api/v1/private-evidence/bundles/{bundle_sha256}` retrieves the package only within that tenant. The API labels this as `stored_unverified_bundle`; the reference does not imply source verification, rights, identity, or authorization. A review consumer must still verify the manifest, captures, rights, and identity/revocation artifacts before use.

Save the authenticated `GET` response and restore it with `python scripts/restore_private_evidence_bundle.py --download /secure/path/download.json --output-directory /secure/path/provider-review-package`. The command validates the download shape, opaque bundle reference, canonical artifact-manifest digest, each base64 payload and SHA-256, and total size before writing any files. It only writes to an empty no-follow directory with owner-only permissions. After restoration, use the existing provider-review evidence-manifest and consolidated status verifiers with the operator-supplied capture, rights, identity-authority, tenant, and revocation inputs. A successful restore means byte integrity and safe materialization only.

The synthetic integration regression exercises the full authenticated upload, tenant download, verified restore, and provider-review manifest verification path. It confirms the four artifact and receipt digests survive the round trip and that evidence semantics, independent source authenticity, and rights authorization remain false. A restored bundle still needs operator-controlled review policy and source-class-specific rights/identity inputs.

A second end-to-end fixture uses public-class evidence, synthetic signed capture attestations, and synthetic signed `public_evaluation` rights decisions. The restored package verifies all four captures and rights decisions only when both capture-trust and rights-trust manifest pins are provided; omitting either blocks verification. This proves the package mechanics, not the authority or independence of any real trust owner.


The public bundle round trip also carries a signed identity-authority receipt and signed revocation-registry snapshot. The identity authority binds the exact capture public key to the `fixture retriever` subject, `tenant-alpha`, and `source_evidence_retriever`. An active registry entry verifies. Re-signed fixtures for another tenant and for a revoked registry row fail. These are synthetic mechanics only; external identity-source independence and proof that the supplied registry is the latest remain false.


The provider-review evidence manifest now records SHA-256 values for every included rights decision/signature/key, capture attestation/signature/key, and retriever identity-binding receipt/signature. Verification rehashes these artifacts before signature or identity checks and rejects mutations. The manifest's own canonical digest is still a package-level value; preserve and compare it through an independently controlled review handoff or tenant bundle digest. A self-consistent rebuilt manifest alone is not an independent approval.

## Signed provider-review evidence-manifest pin

Because the provider-review evidence manifest contains the signed review receipt, embedding the manifest digest inside that same receipt would create a circular hash. Pin both artifacts in a separate signed receipt instead:

```sh
REVIEW_SHA=$(python -c 'import json; print(json.load(open("path/to/provider-review.json"))["receipt_sha256"])')
MANIFEST_SHA=$(python -c 'import json; print(json.load(open("path/to/provider-review-evidence-manifest.json"))["manifest_sha256"])')
TRUST_SHA=$(sha256sum path/to/manifest-pin-trust.json | cut -d' ' -f1)

python scripts/provider_review_evidence_manifest_pin.py create \
  --review-receipt-sha256 "$REVIEW_SHA" \
  --evidence-manifest-sha256 "$MANIFEST_SHA" \
  --tenant-id TENANT \
  --pinned-by 'Named review custodian' \
  --trust-manifest-sha256 "$TRUST_SHA" \
  --pin-id provider-review-manifest-pin-001 \
  --output path/to/provider-review-manifest-pin.json

python scripts/provider_review_evidence_manifest_pin.py sign \
  --pin path/to/provider-review-manifest-pin.json \
  --private-key path/to/custodian-key.pem \
  --output path/to/provider-review-manifest-pin-signature.json
```

Consolidated operator status accepts the pin, signature, public key, and pinned trust manifest through its `--source-evidence-rights-pin-head-approval-digest-identity-revocation-provider-review-manifest-pin-*` options. It checks the receipt, manifest, and tenant digests together. The result verifies the supplied signature and policy; independently authenticating the custodian, trust owner, latest pin, and source-use rights remains a separate operator responsibility. This pin does not grant held-out or production access.

The authenticated tenant bundle round-trip regression now carries the pin artifacts through upload, tenant-scoped download, and digest-checked restoration, then verifies the restored pin against the provider-review receipt and manifest. It rejects a wrong tenant and an expired pin. The API continues to label the bundle as stored-but-unverified; run package reconciliation after restore to apply the required-pin policy and detect changed manifests.

For a restored package, run package reconciliation from the repository root:

```sh
python scripts/reconcile_provider_review_package.py \
  --package-root /secure/path/provider-review-package \
  --review /secure/path/provider-review-package/provider-review.json \
  --tenant-id TENANT \
  --package-policy-response /secure/path/provider-review-package-policy.json
```

When either `--require-manifest-pin` or an authenticated policy response says a pin is required, reconciliation requires the standard package files `provider-review-manifest-pin.json`, `provider-review-manifest-pin-signature.json`, `provider-review-manifest-pin-public-key.pem`, and `provider-review-manifest-pin-trust.json`. With no required-pin setting, a package with no pin is labeled `verified_legacy_unpinned`; this is a successful integrity review, not authorization. Pin files that are present must be complete and verify even when the requirement flag is omitted. Reconciliation rejects a rebuilt evidence manifest whose digest differs from the signed pin. Its report always keeps production, held-out, and data-rights authorization false. For public or private capture and rights artifacts, pass the same trust and tenant identity inputs documented above.

The authenticated tenant policy is available at `GET /api/v1/provider-review/package-pin-policy`. A designated OIDC owner with role `aetherstack:trial:provider-review-package-policy-owner` changes it with `POST` to the same path using `require_manifest_pin`, `supersedes_policy_sha256`, and a non-empty `justification`. The first change has a null predecessor; every later change must name the current `policy_sha256`, and a stale predecessor is rejected. Save the response from the authenticated GET as the policy-response input above. The reconciler checks its tenant binding, policy digest, and closed authorization fields, then enforces `require_manifest_pin`; operators must retrieve that response from the authenticated API for the tenant being reviewed. The database audit chain verifies local history, while independent rollback protection remains unverified. A policy setting itself does not grant source rights or production access.

For server-side tenant acceptance, first create a matched-trial preregistration with `POST /api/v1/decision-preregistrations`, then call `POST /api/v1/private-evidence/bundles/{bundle_sha256}/reconcile` with JSON containing its `preregistration_id`. The preregistration must belong to the same tenant and include a planned matched-block count. The service reads the current pin policy from its verified audit chain, retrieves the bundle only from that tenant's namespace, safely restores to a temporary directory, and runs the package reconciler. The caller needs the separate OIDC role `aetherstack:trial:provider-review-package-reviewer`. For signed public/private capture or rights artifacts, the JSON body can name their trust-manifest, identity-authority, and revocation-registry artifacts by filename and include the expected trust-manifest digests; filenames are resolved only inside the restored bundle. Every attempt records the bundle digest, exact preregistration ID and payload digest, policy sequence/digest, outcome, and a stable rejection reason or verification-report digest in the tenant audit chain. Retries for one bundle must retain the same preregistration binding. Rejected bundles stay stored. Submit corrected evidence as a new bundle digest, or retry the same digest after a policy owner records a successor policy that allows it. Attempt sequence is per bundle digest. Reconciliation confirms package consistency and its audit link to a preregistered matched evaluation; it does not claim that an outcome has been run or that this evidence changes a recommendation. It never grants evidence use, held-out execution, or production access. The API's local audit chain still requires independent anti-rollback protection.

When recording a decision outcome, a reviewer may include `provider_review_bundle_sha256`. Preflight and append then recheck that the bundle is still present in that tenant and that its latest reconciliation attempt is accepted for the decision record's exact preregistration payload. Outcome reads and review-packet exports repeat this check and expose `accepted_for_record_preregistration` only while those bindings and bundle bytes still verify. A mismatch, rejection, superseding attempt, or missing bundle is explicitly reported as unverified. This binding does not establish evidence rights, held-out permission, or production authorization.

Exported review packets include the acceptance audit-event proof and the preregistration payload digest used for the current check. Verify the packet with `python scripts/verify_decision_review_packet.py <packet.json>`; the verifier checks those fields against the outcome bundle digest and record preregistration, along with event hashes and closed authorization flags. The packet digest detects edits after export but does not authenticate the exporter or independently protect the local audit chain from rollback.

When a decision owner submits an operator choice against the current review-packet digest and feedback cursor, the API adds the currently accepted provider-review bundle digests from that packet to the hash-linked decision event. The store recomputes that set before append, and the offline packet verifier confirms it matches the preceding accepted outcome references. The tenant feedback report counts packet-linked decisions by bundle digest. These counts establish traceability only; they do not show that reviewing a package caused a choice or changed a recommendation's quality.

For a descriptive baseline/follow-up measurement, set `initial_operator_choice` in the matched preregistration before package review. The first packet-linked decision after an accepted package review records that preregistered baseline choice, the follow-up choice, the exact preregistration digest, and reviewed package digests. Later reviews are counted as repeats. Missing baselines and deferred choices receive separate statuses; a changed or rejected later package reconciliation appears in current package-status counts while the decision event keeps its original accepted-package proof. The feedback report provides tenant-wide totals and per-workload breakdowns, and the operator view shows those states beside rights and authorization limits. The result is descriptive, not causal, and never grants policy authorization.

The authenticated tenant feedback export uses the versioned contract in `vision/schemas/decision-feedback-report-v1.schema.json`. Its response identifies `aetherstack.decision-feedback-report/1`; API regressions validate both the response structure and the explicit noncausal, rights, held-out, and policy-authorization closures. Consumers should reject unknown schema versions and continue to treat the report as descriptive tenant telemetry rather than an authorization artifact.

For a tenant-bound saved copy, fetch `GET /api/v1/decision-records/feedback-report/export` with the same authenticated tenant session. This returns `aetherstack.decision-feedback-export/1`, binding the server-selected tenant ID to the report and canonical SHA-256 digests for both the report and envelope. The API also appends a `decision_record.feedback_report.export` event to the local tenant audit chain; its details contain the exact report digest, and the full event plus event hash is carried in the export. Save the JSON response as the export artifact. Verify an API-created artifact offline with:

```sh
python scripts/decision_feedback_export.py verify saved-feedback-export.json \
  --expected-tenant-id TENANT
```

The verifier checks the embedded export event hash and confirms its detail digest matches the report. A separately authenticated request to `GET /api/v1/decision-records/feedback-report/audit-proofs/{audit_id}?report_sha256={report_sha256}` checks that event against its immediate predecessor and the currently verified local chain head. This returns a proof in `vision/schemas/decision-feedback-audit-proof-v1.schema.json`; pass it with `--audit-proof audit-proof.json` to the offline verifier. Its `proof_consistent` result checks the proof digest and all stated references. `local_chain_verified_at_proof_creation` records the service's full-chain check at retrieval time; offline verification does not authenticate that service claim. Issuer authentication, independent anchoring, and anti-rollback protection remain false. The verifier result reports `freshness: not_checked` unless a second, current response from the same authenticated export endpoint is supplied with `--current-report current-feedback-export.json`. It then reports `current` when the report digest matches or `stale` when it differs. `scripts/decision_feedback_export.py export --tenant-id TENANT --report saved-feedback-report.json --output saved-feedback-export.json` can wrap a separately saved response from `GET /decision-records/feedback-report`; that locally wrapped artifact has no audit event and verification reports `audit_event_digest_matches: false`. Its tenant binding is caller supplied. The API-created envelope binds its tenant ID, while issuer authenticity remains false.

In the **Coding-agent decisions → Tenant feedback summary** panel, **Download tenant feedback report and audit proof** downloads both API artifacts. To verify files later, choose the downloaded files under **Saved tenant feedback report JSON** and **Saved audit proof JSON**, then select **Verify saved report and audit proof**. The browser rejects duplicate JSON properties and checks the server-provided canonical report bytes, report and envelope hashes, audit event and proof hashes, and their tenant, event, predecessor, and chain-head bindings. When the tenant report endpoint is reachable it also labels the saved report `current` or `stale`; offline it reports `not checked`. Invalid or inconsistent files are labeled `Unverified`. These checks establish internal consistency only: they do not authenticate the API issuer or provide independent chain anchoring or rollback protection. The proof's local-chain flag is an API-reported result at proof creation, not independently verified by the browser.

## Create a detached signed feedback audit anchor

For controlled evaluation, `scripts/decision_feedback_audit_anchor.py` can bind a validated audit proof's tenant, report digest, export event, and current chain head into a separate Ed25519-signed checkpoint. The private key must belong to an independently operated custodian, be owner-only, and remain outside the repository and application service. Create sequence 1 with:

```sh
python scripts/decision_feedback_audit_anchor.py create \
  --proof audit-proof.json --custodian-id CUSTODIAN \
  --sequence 1 --private-key /secure/custodian-private.pem \
  --output /secure/feedback-anchor-1.json
```

For the next checkpoint, provide the prior anchor and increment its sequence. Verification requires the operator-controlled public-key file and its independently conveyed SHA-256 pin, plus an independently retained expected latest-anchor digest. For sequence 1:

```sh
python scripts/decision_feedback_audit_anchor.py verify /secure/feedback-anchor-1.json \
  --public-key /secure/custodian-public.pem --public-key-sha256 PUBLIC_KEY_FILE_SHA256 \
  --expected-anchor-sha256 EXPECTED_LATEST_ANCHOR_SHA256
```

For later sequences also pass `--previous-anchor` with the authenticated previous anchor. Verification checks the Ed25519 signature, public-key pin, anchor digest, sequential link, nonregressing audit head, and expected latest digest. The expected latest digest must come from independently controlled retained state; downloading both it and the anchor from the same application does not prevent rollback. This tool does not prove external storage or custody, authenticate the API issuer, establish data rights, authorize held-out execution, or grant production access. Rotation of the custodian identity/key requires a separately reviewed transition process; the current chain intentionally rejects an unreviewed key change.

The signed feedback anchor can also be supplied as the checkpoint input to `scripts/external_audit_retention.py create` and `verify`. That path binds the pinned anchor signature to a provider-signed readback receipt, exact retrieved anchor bytes, and a separate signed retention attestation. Its result reports `feedback_audit_anchor_verified` when the checkpoint signature/key pin checks, but continues to report provider retention as not independently verified. A production adapter must authenticate the real provider's transport and native receipt; a synthetic adapter or signed JSON assertion is only a mechanics test.

The browser panel **Verify detached audit anchor and retention evidence** checks the same anchor, provider-observation, and retention-attestation signatures using the three PEM keys and key-file digests supplied by the operator. It requires the expected latest-anchor digest; sequence 2 or later also requires the previous signed anchor. Upload the provider receipt-evidence file to check its exact byte digest against the retention attestation. The browser does not verify provider-native receipt semantics or an authenticated provider transport, and a supplied latest digest prevents rollback only when independently retained. A successful status means the supplied bytes and signatures are internally consistent under the supplied pins; it does not establish custody, durable storage, rights, issuer identity, or production authorization.

## Prepare a reviewed feedback-anchor key transition

`scripts/feedback_anchor_key_transition.py prepare` creates a transition signed by three distinct Ed25519 keys: the previous custodian, the successor custodian (proof of possession), and an independent reviewer. All private keys must be owner-only and outside the repository. The transition binds the exact previous anchor digest and sequence, successor key ID and custodian claim, effective time, reviewer claim, and reason. For example:

```sh
python scripts/feedback_anchor_key_transition.py prepare \
  --previous-anchor /secure/feedback-anchor-current.json \
  --previous-private-key /secure/old-custodian-private.pem \
  --successor-private-key /secure/new-custodian-private.pem \
  --successor-custodian-id NEXT-CUSTODIAN \
  --reviewer-id REVIEWER --reviewer-private-key /secure/reviewer-private.pem \
  --reason "planned key rollover" --output /secure/feedback-key-transition.json
```

Verify it with all three public keys, their independently conveyed PEM-file hashes, and the expected transition digest using the corresponding `verify` command. The result is a signed review artifact only: it does not activate the successor key, establish reviewer identity or independence, or grant production access. Successor anchor creation now accepts a changed key only with this verified receipt, the previous signed anchor, and separately pinned previous, successor, and reviewer public keys. The new anchor binds the transition digest. The browser panel accepts that transition JSON and the previous/reviewer PEM pins and verifies the same continuity. This provides artifact integrity under supplied pins; it does not establish real-world identity, reviewer independence, or authorization. Synthetic rotation fixtures verify mechanics only.

To inspect several custodian changes as one read-only history, use `scripts/review_feedback_anchor_transition_chain.py` with one `--transition` argument group for each receipt, in sequence order. Each group takes the receipt, its signed previous anchor, the previous/successor/reviewer PEM files and their independently conveyed file SHA-256 pins, then the expected transition digest. The report verifies each receipt, checks that every later entry begins from the prior successor's signed anchor, and rejects duplicate transitions. It reports signature and continuity checks separately from reviewer identity; activation, authorization changes, and production access remain false. See `vision/OPERATOR-TRIAL-START-HERE.md` for the CLI argument order.

The tenant signer-lifecycle Workbench bundle can include these inputs using repeated `--feedback-anchor-transition` groups when publishing. The publisher and runtime mount verifier both recompute the chain from the bundled receipts, predecessor anchors, and pinned public keys. The authenticated tenant governance endpoint returns the recomputed report, and the Workbench presents each transition digest and claimed custodian/reviewer. It explicitly identifies reviewer identity as unverified; the report is an audit view and cannot change gates.

## Reconcile adapter source changes without changing evidence bytes

Federated adapter lineage receipts pin both their exact input bytes and the adapter source files. A source edit intentionally makes the old lineage status invalid until reconciled. Before refreshing a receipt, rerun the same adapter against the same pinned inputs into a temporary location and compare the generated record bytes with the existing record. Refresh only the lineage receipt when the output bytes and all input references match exactly. If output bytes differ, preserve the old record and publish/review the changed output as a new content-addressed record instead. This procedure updates the recorded producer source hash; it does not authenticate the code author, grant data rights, or authorize held-out use.

The current `invalid_adapter_sidecar` diagnostics were resolved this way for three exports: each existing record reproduced byte-for-byte from its pinned inputs, and only its lineage receipt was regenerated to pin the current adapter code. The consolidated report now verifies all four adapter lineages and the export diagnostic reports zero errors and warnings. The public static federation report was regenerated from the same verified inputs and passed the stale-snapshot verifier. No `raw-material/` or `mml/` files changed.
