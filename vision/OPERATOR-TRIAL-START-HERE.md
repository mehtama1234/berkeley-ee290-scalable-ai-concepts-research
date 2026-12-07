# Operator Trial: Start Here

For the identity administrator's evidence collection and live controller-token check, use the [Controller Fetch Identity Administrator Handoff](CONTROLLER-FETCH-IDENTITY-ADMIN-HANDOFF.md).

For the signed controller intent ledger, checkpoint, and provider-retention readback verification path, use [Controller Intent Ledger Retention Verification](CONTROLLER-INTENT-RETENTION.md).

Use [External Audit Owner Evidence Handoff](EXTERNAL-AUDIT-OWNER-HANDOFF.md) to collect provider, custodian, independent pin, and recovery evidence before making any external-retention claim.

**Status: coordinator handoff.** This guide makes the local preparation path repeatable. It does not grant access to private data, certify data rights, authorize a held-out run, or approve deployment. Use only synthetic or public evidence until the responsible operator confirms those permissions.

## 1. Assign the people who can approve the decision

Before importing private tasks or traces, identify:

- the **decision owner and approver**, who owns the workload decision and signs the adoption or stop result;
- the **policy owner**, who can reproduce the incumbent and serving planner configurations;
- the **data steward**, who approves sources, permitted uses, held-out custody, reviewer access, retention, and deletion;
- the **reviewers**, who apply the registered human acceptance rubric and resolve disagreements.

The decision owner and data steward must confirm that the source data, repository snapshots, model/provider use, reviewer access, and retention plan are permitted for this trial. Record the approval reference in the protocol. Do not infer permission from public availability, repository access, or a successful hash check.

For OIDC deployments, map `aetherstack:trial:decision-owner` only to the person authorized to record the decision owner's choice, and `aetherstack:trial:outcome-reviewer` only to the reviewer authorized to submit outcome evidence. General write access and `aetherstack:admin` do not satisfy these route-specific checks. These claims attribute the action; they do not independently verify rights or evidence.

Map `aetherstack:trial:data-steward` to the person who can append a scoped rights-review statement and `aetherstack:trial:custodian` to the held-out custodian. The Workbench register stores the scope, frozen protocol SHA-256, expiry, evidence reference/digest, reviewer, and role in the hash-linked audit chain. Before accepting and whenever displaying a satisfied or exception review, the API verifies the tenant-bound frozen bundle, its protocol/preregistration consistency, and its match to the latest Workbench preregistration. A newer registration, missing bundle, or changed bundle marks the review `protocol_invalid` and preserves the original audit record. This verifies the named artifact, not the review's truth or referenced evidence. The review record does not set protocol readiness, validate evidence bytes, establish legal permission by itself, or authorize access to held-out data. Keep the explicit rights approval in the separately frozen protocol and use the organization's access-approval process.

## 2. Complete one frozen decision protocol

Copy [`MATCHED-OPERATOR-TRIAL-PROTOCOL.md`](MATCHED-OPERATOR-TRIAL-PROTOCOL.md) to the approved trial workspace. Fill its required table from operator-owned sources. In particular, define:

- the fixed eligible cohort, held-out custodian, repositories and environment snapshots;
- the incumbent, serving-planner, and AetherStack policy configurations and their immutable references;
- the acceptance rubric, deadline clock, safety/resource limits, and stop conditions;
- task-level attempt and cost records, rate sources, allocation rules, and excluded costs;
- the minimum worthwhile cost gain, quality/deadline margins, matched blocks, sample size, stopping rule, and reversal condition;
- reviewer identities, retained fields, retention period, and deletion path.

Do not copy placeholder values into a live protocol. Keep the held-out labels and outcomes unavailable to policy authors until the decision is frozen.

## 3. Register and freeze the exact gates

In the Workbench, register the three source-pinned arm configurations and decision gates, then export the preregistration JSON. Keep the protocol's freezer-generated digest and block-count fields as placeholders. Run the checker on the completed protocol copy:

```sh
python3 scripts/check_matched_trial_readiness.py /approved/trial/protocol.md --json
```

The checker must report all fields syntactically complete with no duplicates. It does not verify approvals. Freeze the protocol and exported Workbench gates together under the authorized tenant namespace:

```sh
python3 scripts/check_matched_trial_readiness.py /approved/trial/protocol.md \
  --freeze-to "$AETHERSTACK_TRIAL_REGISTRATIONS_ROOT" \
  --tenant-id "$WORKBENCH_TENANT_ID" \
  --workbench-preregistration-json /approved/trial/workbench-preregistration.json
```

Retain the returned protocol SHA-256 and the `protocol.md`, `workbench-preregistration.json`, and `manifest.json` bundle. The manifest intentionally records `data_rights_verified: false` and `execution_authorized: false`; a local freezer cannot promote either value. Enter the returned digest in the matching Workbench preregistration. The API verifies the frozen bundle and exact gate match before it accepts the link.

For the source-pinned trial-input manifest, export the Workbench preregistration again after entering the returned protocol digest. Use this digest-bound export as the `frozen_workbench_preregistration` source and recompute that role's SHA-256 in the trial-input manifest. Keep the original content-addressed freeze bundle unchanged: the freezer binds its canonical preregistration gates while the later export adds the protocol link. Preflight verifies the bound export against the frozen protocol and policy sources, but the export and a clean preflight still assert no rights or execution authority.

Before any held-out access, assemble a separate source inventory using [`trial-input-manifest-v1.schema.json`](schemas/trial-input-manifest-v1.schema.json). Include the exact frozen protocol and Workbench preregistration plus the workload definition, eligible task manifest, held-out split manifest, all three policy configurations, acceptance rubric, deadline policy, safety/resource policy, cost rate card, environment snapshot, and model/toolchain manifest. Each entry contains a role, a reference relative to the pinned source root, and the expected SHA-256. The workload, eligible-task, and held-out split sources use [`trial-workload-definition-v1.schema.json`](schemas/trial-workload-definition-v1.schema.json), [`eligible-task-manifest-v1.schema.json`](schemas/eligible-task-manifest-v1.schema.json), and [`held-out-split-manifest-v1.schema.json`](schemas/held-out-split-manifest-v1.schema.json). The three policy sources use [`policy-config-source-v1.schema.json`](schemas/policy-config-source-v1.schema.json); each source declares its arm, policy ID, version, and canonical configuration digest. Its `source_reference` and the manifest's relative reference must both exactly match that arm's frozen Workbench source reference. The other gate sources use [`acceptance-rubric-v1.schema.json`](schemas/acceptance-rubric-v1.schema.json), [`deadline-policy-v1.schema.json`](schemas/deadline-policy-v1.schema.json), [`safety-resource-policy-v1.schema.json`](schemas/safety-resource-policy-v1.schema.json), [`cost-rate-card-v1.schema.json`](schemas/cost-rate-card-v1.schema.json), [`environment-snapshot-v1.schema.json`](schemas/environment-snapshot-v1.schema.json), and [`model-toolchain-manifest-v1.schema.json`](schemas/model-toolchain-manifest-v1.schema.json). The preflight checks that task IDs are unique, eligible tasks belong to the declared workload and match the registered count, and held-out task IDs belong to the eligible set. It checks that rubric and deadline rules match the Workbench preregistration; cost rates are finite, non-negative USD values; environment and toolchain components have unique names and valid revision digests; and the model/toolchain pins at least a model, harness, and tool. Put each source digest in the matching protocol table field before freezing it. Run `python3 scripts/preflight_trial_inputs.py /approved/trial/trial-input-manifest.json --source-root /approved/trial/pinned-sources`. It reads each file through a no-follow descriptor, reports only roles and hashes, and prints no references, task IDs, or source bytes. It also checks that the preregistration's frozen protocol digest, the protocol's canonical preregistration and three-policy manifest digests, and the three policy file digests agree. New preregistrations can use schema v4 to freeze an explicit `policy_id` and `version` for each arm; schema v5 adds verifier quality bounds and accepts those optional identities when all three are supplied. For v4 and v5 with identities, the protocol configuration row must include each arm as `arm: policy_id version=version source_reference SHA-256 digest`. Existing v3 preregistrations retain their original two-field policy configuration shape and continue to verify. V5 must explicitly register both verifier upper-95% thresholds or explicitly set `verifier_quality_thresholds` to null; values must match the two protocol fields and remain pending independent approval. V6 adds `lab09_scenario_configuration` with all six values explicitly selected; the freezer writes its canonical JSON into the protocol table and preflight rejects any drift. Empty v6 values are invalid, and the UI does not seed this object from the illustrative Lab 09 baseline. A clean result confirms the pinned sources, supported content shapes, and declared protocol/configuration bindings only. The preflight always keeps `data_rights_verified`, `held_out_execution_authorized`, and `eligible_for_held_out_execution` false; the decision owner and data steward still need to authorize use through their separate process.

For one-command verification of both the source roles and the original tenant-scoped freeze bundle, add `--frozen-registration-root "$AETHERSTACK_TRIAL_REGISTRATIONS_ROOT" --tenant-id "$WORKBENCH_TENANT_ID"` to the preflight command above. The combined mode checks the immutable content-addressed bundle against the digest-bound v4 export and each pinned role. Its report includes only roles, hashes, and issue codes; all rights and execution-authorization values remain false.

To avoid manually copying 14 hashes, copy the [`trial-input-role-map.template.json`](templates/trial-input-role-map.template.json) and fill in the approved trial ID and exactly one operator-selected source-root-relative reference for each required role. The contract is [`trial-input-role-map-v1.schema.json`](schemas/trial-input-role-map-v1.schema.json); it also accepts the optional `executor_key_rotation_approval` role when a trial changes executor keys. The included `pins/...` references are examples and must be replaced to match the reviewed source tree. Build the manifest, then run the combined preflight:

The role-map `/1` contract is separate from the Workbench preregistration schema. Current preflight accepts preregistration v3 (source references and hashes), v4 (also explicit policy IDs and versions), v5 (explicit verifier quality thresholds or null), and v6 (also requires six explicitly selected Lab 09 scenario values; see [`decision-preregistration-v6.schema.json`](schemas/decision-preregistration-v6.schema.json)). Keep existing bundles unchanged; a future required-role change must use a versioned role-map/schema migration and retain a tested path for supported preregistration versions.

```sh
python3 scripts/build_trial_input_manifest.py /approved/trial/trial-input-role-map.json \
  --source-root /approved/trial/pinned-sources \
  --output /approved/trial/trial-input-manifest.json
python3 scripts/preflight_trial_inputs.py /approved/trial/trial-input-manifest.json \
  --source-root /approved/trial/pinned-sources \
  --frozen-registration-root "$AETHERSTACK_TRIAL_REGISTRATIONS_ROOT" \
  --tenant-id "$WORKBENCH_TENANT_ID"
```

The builder hashes the exact selected files through no-follow reads and creates a new mode-0600 manifest; it refuses to replace an existing output. Review the generated role references before preflight. The builder does not check source schemas, protocol consistency, rights, or authorization. A clean combined preflight confirms bundle and source integrity only and keeps all authorization flags false.

## Record what the runner observed

Before freezing the trial, add an `executor_signing_key` component and an `executor_custody_trust_manifest` component to the model/toolchain manifest. Their `artifact_sha256` values pin the executor's Ed25519 public PEM and the independent attestor trust manifest. Have the Trust Policy Approver or Independent Pin Witness attest to the executor key with scope `AetherStack matched-trial execution-observation signing`; the custody receipt must be valid and independently signed under the pinned trust manifest. After the run, export one `task-runtime-evidence-v2` receipt per eligible task and an [`execution-observations-v2`](schemas/execution-observations-v2.schema.json) manifest that pins those receipts. Each receipt records the run ID, task ID, source-pinned task content digest, and observed environment/toolchain digests. The signed run manifest repeats each task content digest; preflight requires both layers to match the outcome row and frozen workload definition. Sign the manifest with the executor-held private key using `scripts/sign_execution_observations.py`. Bundle and pin the signed custody receipt, signature, signer key, executor public key, and trust manifest using [`executor-key-custody-proof-v1`](schemas/executor-key-custody-proof-v1.schema.json). The decision outcome must pin the signed observation and custody-proof manifests and carry the same execution-context digest on every task record. Run `preflight_decision_outcome.py` with `--trial-input-manifest`, `--trial-input-source-root`, `--execution-observation`, `--executor-public-key`, and `--executor-custody-proof`; the preflight checks task coverage, manifest linkage, source hashes, custody-attestation signature and scope, runner signature, and environment/toolchain agreement against the registered input pins.

The preflight also compares the outcome's full task-ID set with the source-pinned eligible-task manifest and checks every task content digest against the workload definition. Matching the registered count alone no longer establishes a usable cohort; substituted IDs and task bytes keep prediction checks ineligible. The report contains counts and digests without disclosing task IDs.

The two signatures authenticate claims under preregistered keys: the runner key signed the run observation, and an independent key custodian attested that runner key. This does not prove physical key custody, that the runner actually executed those tasks, or that source claims are truthful. The verifier reports the key ID, custody attestor, and signature results while keeping physical-custody, data-rights, held-out access, and production authorization gates closed. If either key pin is missing, a receipt is expired, a signature is invalid, or the key digest differs, measured prediction eligibility stays blocked. A changed executor key needs a new preregistered key/trust pin and a fresh custody attestation; it does not silently replace an earlier key for a frozen trial. Old-key revocation and overlapping rotation review remain a separate operator process.

### Read the combined operator status

After input and outcome preflights, combine their compact JSON reports for a review-ready status summary:

```sh
python3 scripts/summarize_operator_trial_status.py \
  /approved/trial/trial-input-preflight.json \
  --decision-outcome-preflight /approved/trial/decision-outcome-preflight.json \
  --output /approved/trial/operator-status.json
```

The report keeps source integrity, decision outcome checks, data-rights review, held-out authorization, and production gates in separate sections. `workflow_state` is advisory; the `execution_control` object confirms that next actions are not run automatically and no held-out execution or deployment is triggered. Identity acknowledgment states describe freshness and binding checks only; `identity_acknowledgement_semantics` fixes production access and policy activation to false. Even if source pins and registered outcome gates are clear, it fixes `ready_for_held_out_execution`, rights, held-out authorization, and production access to false; production status is `not_evaluated_by_trial_preflight`. It includes only report hashes, counts, and issue codes, never source references or task IDs. Treat it as a preflight summary; the responsible owners still make the separate rights, access, identity, audit, deployment, and recovery decisions.

To include signer lifecycle human-review freshness, pass the exact latest lifecycle snapshot and append-only governance index. Repeat the six-path `--signer-rotation-acknowledgement RECEIPT SIGNATURE PUBLIC_KEY TRUST_MANIFEST TRUST_PIN BOUND_SNAPSHOT` option for every indexed acknowledgement proof. Status reports `accepted_current`, `revoked`, `expired`, `stale_snapshot`, or an unavailable/unreviewed state. This verifies reviewer evidence against the exact snapshot; it does not activate policy, change authorization, or grant production access.

If a recommendation-feedback package is available, the summary can verify it and add its digest as a separate finding. Provide the same inputs used to build the package:

```sh
python3 scripts/summarize_operator_trial_status.py \
  /approved/trial/trial-input-preflight.json \
  --decision-outcome-preflight /approved/trial/decision-outcome-preflight.json \
  --recommendation-feedback-package /approved/trial/recommendation-feedback-package.json \
  --trial-input-manifest /approved/trial/trial-input-manifest.json \
  --outcome-evidence /approved/trial/decision-outcome-evidence.json \
  --review-packet-before /approved/trial/decision-review-before.json \
  --review-packet-after /approved/trial/decision-review-after.json \
  --output /approved/trial/operator-status-with-feedback.json
```

The summary replays package digest and source linkage verification before reporting `recommendation_effect: changed_recommendation`. Its `assessment` carries the preregistered policy, observed lowest-cost feasible policy, prediction status, and matched uncertainty projection with its digest. It omits actor identity, rationale, task identifiers, and source paths. That review finding does not change workflow state or open rights, held-out, production, evidence-origin, or identity gates.

### Package a recommendation-changing operator review

After a measured decision-outcome preflight and a tenant-scoped decision review, export the decision packet immediately before the decision-owner action and again afterward. Keep those exact JSON exports, the raw trial-input manifest, the outcome evidence, and both preflight reports in the approved review workspace. Build a digest-linked summary:

```sh
python3 scripts/build_recommendation_feedback_package.py \
  --trial-input-manifest /approved/trial/trial-input-manifest.json \
  --trial-input-preflight /approved/trial/trial-input-preflight.json \
  --decision-outcome-preflight /approved/trial/decision-outcome-preflight.json \
  --outcome-evidence /approved/trial/decision-outcome-evidence.json \
  --review-packet-before /approved/trial/decision-review-before.json \
  --review-packet-after /approved/trial/decision-review-after.json \
  --output /approved/trial/recommendation-feedback-package.json
```

The builder accepts either a fully eligible measured preflight or an explicitly synthetic `mechanics_only` preflight. For measured evidence, it requires the raw manifest digest binding, complete registered matched-block plan, measured prediction eligibility, runner authenticity, pinned rate-card reconciliation, uncertainty/prediction agreement, packet tenant/record and feedback-history continuity, and the operator event's exact reviewed-packet digest/cursor. It also requires Ed25519 signatures over the exact bytes of both preflight reports. Two distinct signers must be listed in the same trust manifest, authorized for their respective report kinds, and valid under the exact manifest bytes. A signed [`trust-manifest-pin-approval-receipt-v1`](schemas/trust-manifest-pin-approval-receipt-v1.schema.json) must bind that manifest as the proposed rollover candidate, verified under the current policy's externally pinned digest. Synthetic mode requires the real preflight to label the outcome `synthetic` and `mechanics_only`; it records manifest binding, runner authenticity, rate-card reconciliation, report signatures, and pin approval false and never represents the sample as measured. In both modes, a feedback choice must differ from the registered recommendation. The mode-0600 no-overwrite output contains hashes and a rationale digest rather than the rationale text. Treat `actor_sub` and role as audit claims from the packet, not independently authenticated identity. The package records whether the report signatures and pin-approval receipt verified, but `pin_approval_trust_root_origin_independently_verified` remains false until the current policy digest is obtained through an independent operator-controlled channel. Operator identity, data rights, held-out permission, evidence origin, and production access also remain unverified/false. A responsible data steward and decision owner must supply real permissioned workload evidence and independently review identity, audit, deployment, and recovery gates before the North Star acceptance condition can be met.

For measured packaging, each report owner signs their exact report bytes in the controlled signing environment. The trust manifest must contain distinct keys/owners and authorize `trial_input_preflight_report` or `decision_outcome_preflight_report` for the corresponding signer:

```sh
python3 scripts/sign_preflight_report.py /approved/trial/trial-input-preflight.json \
  --artifact-kind trial_input_preflight_report \
  --private-key /secure/signers/source-reviewer-ed25519.pem \
  --output /approved/trial/trial-input-preflight.signature.json
python3 scripts/sign_preflight_report.py /approved/trial/decision-outcome-preflight.json \
  --artifact-kind decision_outcome_preflight_report \
  --private-key /secure/signers/outcome-reviewer-ed25519.pem \
  --output /approved/trial/decision-outcome-preflight.signature.json
```

The current-policy digest is not a package/verifier CLI argument. Provision it to the runtime through the deployment's protected configuration or secret manager as `AETHERSTACK_PREFLIGHT_PIN_APPROVAL_TRUST_MANIFEST_SHA256`. Separately provision `AETHERSTACK_PREFLIGHT_TRUST_ROOT_PIN_FILE` to an absolute path inside an operator-managed read-only mount. The mounted JSON must follow [`operator-preflight-trust-root-pin-v1`](schemas/operator-preflight-trust-root-pin-v1.schema.json), name the current policy manifest and exact SHA-256, and include an approval claim, reference, and validity window. Keep the file and its parent directory restricted to root or the service identity; the verifier checks the file owner, restrictive write permissions, covering mount's `ro` option, and kernel read-only flag. Check the active runtime mount with:

```sh
python3 scripts/verify_operator_preflight_trust_root_pin.py \
  --expected-trust-manifest-sha256 "$AETHERSTACK_PREFLIGHT_PIN_APPROVAL_TRUST_MANIFEST_SHA256"
```

Then pass the proposed preflight trust-manifest file, its signed pin-approval receipt/signature/public key, the current policy trust-manifest path, the rollover packet, both report signature envelopes, and both report signer public keys to the package builder, verifier, and status summary using `--preflight-trust-manifest`, `--preflight-pin-approval-receipt`, `--preflight-pin-approval-signature`, `--preflight-pin-approval-public-key`, `--preflight-pin-approval-trust-manifest`, `--preflight-trust-manifest-rollover-packet`, `--trial-input-preflight-signature`, `--trial-input-preflight-signer-public-key`, `--decision-outcome-preflight-signature`, and `--decision-outcome-preflight-signer-public-key`. Measured packaging fails closed if either runtime value is absent or the digest does not match the current policy bytes. The package records the pin file digest, mountpoint, owner UID, and expiry. These checks establish content integrity and read-only runtime presentation only: they do not prove who provisioned the mount or authored its approval fields, so `pin_approval_trust_root_origin_independently_verified` stays false pending deployment-owner evidence. The signing CLI reports `trust_verified: false`; it does not endorse or pin its own trust root.

For deployment provenance, obtain a deployment-owner signed receipt following [`preflight-pin-deployment-provenance-v1`](schemas/preflight-pin-deployment-provenance-v1.schema.json). It binds the exact mounted pin-file digest and mountpoint to the service workload identity and deployment revision. The deployment trust manifest must authorize `preflight_pin_deployment_provenance`. Its exact SHA-256 must be included as the signed `deployment_trust_manifest_sha256` claim in the platform-issued runtime token; the verifier compares that claim with the trust-manifest bytes and does not accept a caller-supplied digest. Configure `AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_TOKEN_FILE` as an absolute path to the platform's projected short-lived OIDC token, and set `AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_ISSUER`, `AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_AUDIENCE`, and `AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_JWKS_URL` from the platform identity configuration. The token must be signed by that issuer and carry matching `sub`/`workload_identity`, a `deployment_revision` claim, the `deployment_trust_manifest_sha256` claim, `runtime_source_configuration_trust_manifest_sha256` (the separate source-configuration authority pin), and `runtime_identity_acceptance_receipt_sha256` (the current signed platform-owner acceptance receipt digest). Create and sign the acceptance receipt before the platform issuer emits a token containing its exact digest. The verifier derives expected policy digests from the verified token; callers cannot supply them as CLI claims. Run it in the service's runtime namespace:

```sh
python3 scripts/verify_preflight_pin_deployment_provenance.py \
  --receipt /approved/deployment/preflight-pin-provenance.json \
  --signature /approved/deployment/preflight-pin-provenance.signature.json \
  --public-key /approved/deployment/deployment-owner-ed25519.pub \
  --trust-manifest /approved/deployment/deployment-owner-trust.json
```

This verifier checks the signature, exact trust-manifest digest, validity window, live pin digest and mountpoint, workload identity, and revision. Its synthetic tests establish mechanics only. The verifier reports `deployment_trust_manifest_digest_attested_by_runtime_identity: true` when the signed token claim matches the exact manifest bytes, while `deployment_trust_manifest_origin_independently_verified` stays false: a responsible deployment owner must establish the manifest digest's source and confirm the signed receipt before production provenance can be accepted.

The recommendation-feedback package builder, package verifier, and status summary can also replay the same deployment provenance check and preserve its result. Supply `--deployment-pin-provenance-receipt`, `--deployment-pin-provenance-signature`, `--deployment-pin-provenance-public-key`, and `--deployment-pin-provenance-trust-manifest` to all three commands, and provide the runtime OIDC settings and token file above. Set the existing preflight pin environment values in the runtime. The signed identity token now supplies the deployment trust-manifest digest pin. If these inputs are omitted, the package records provenance as absent and the operator summary reports `not_provided`; a verified signature still does not independently prove the deployment trust-manifest digest's origin.

The platform identity owner can record an expiring acknowledgment with [`deployment-identity-configuration-acknowledgement-v1`](schemas/deployment-identity-configuration-acknowledgement-v1.schema.json). Create and sign it in the controlled review environment. Use the environment ID, issuer, JWKS URL, audience, and manifest digest actually configured by the platform; use a short expiry aligned with the platform's review policy:

```sh
python3 scripts/deployment_identity_configuration_acknowledgement.py create \
  --receipt-id "$REVIEW_RECEIPT_ID" --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --reviewer-id "$PLATFORM_IDENTITY_OWNER" \
  --issuer "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_ISSUER" \
  --jwks-url "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_JWKS_URL" \
  --audience "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_AUDIENCE" \
  --deployment-trust-manifest-sha256 "$DEPLOYMENT_TRUST_MANIFEST_SHA256" \
  --trust-manifest-sha256 "$DEPLOYMENT_TRUST_MANIFEST_SHA256" \
  --runtime-identity-acceptance-receipt-sha256 "$RUNTIME_IDENTITY_ACCEPTANCE_RECEIPT_SHA256" \
  --expires-at "$REVIEW_EXPIRY" --rationale "Reviewed platform issuer, JWKS, claims, and trust pin" \
  --output /approved/deployment/identity-config-ack.json
python3 scripts/deployment_identity_configuration_acknowledgement.py sign \
  /approved/deployment/identity-config-ack.json \
  --private-key /secure/platform-owner-ed25519.pem \
  --output /approved/deployment/identity-config-ack.signature.json
```

Pass the receipt, detached signature, reviewer public key, and deployment trust manifest to `scripts/index_deployment_identity_configuration_acknowledgement.py` to verify and append it to a private hash-chained JSONL registry. For a renewal, set `--supersedes-receipt-sha256` to the current head receipt digest when creating the new acknowledgment. The registry rejects duplicate receipts, stale supersession, forks, and records that do not extend the current environment head. Create and sign a checkpoint with an independently controlled checkpoint key authorized by the pinned trust manifest (that manifest must allow `decision_review_registry_checkpoint`):

```sh
python3 scripts/create_decision_review_registry_checkpoint.py /approved/audit/deployment-identity-acks.jsonl \
  --checkpoint-owner-id "$CHECKPOINT_OWNER_ID" --trust-manifest /approved/trust/deployment.json \
  --trust-manifest-sha256 "$DEPLOYMENT_TRUST_MANIFEST_SHA256" \
  --output /approved/audit/deployment-identity-acks.checkpoint.json
python3 scripts/sign_decision_review_registry_checkpoint.py \
  /approved/audit/deployment-identity-acks.checkpoint.json \
  --private-key /secure/checkpoint-owner-ed25519.pem \
  --output /approved/audit/deployment-identity-acks.checkpoint.signature.json
```

Pass the same signed receipt inputs plus `--deployment-identity-acknowledgement-registry`, and the checkpoint, signature, and public key using `--deployment-identity-acknowledgement-checkpoint`, `--deployment-identity-acknowledgement-checkpoint-signature`, and `--deployment-identity-acknowledgement-checkpoint-public-key` to `scripts/summarize_operator_trial_status.py`. To verify succession, also pass the immediately preceding checkpoint, its signature and public key, and the applicable trust manifest with `--deployment-identity-acknowledgement-previous-checkpoint`, `--deployment-identity-acknowledgement-previous-checkpoint-signature`, `--deployment-identity-acknowledgement-previous-checkpoint-public-key`, and `--deployment-identity-acknowledgement-previous-trust-manifest`. Set `--deployment-identity-acknowledgement-previous-trust-manifest-sha256` if the predecessor used a different independently pinned trust manifest. The summary verifies the sequence increment, previous-checkpoint digest link, non-shrinking registry prefix, and timestamp order; it reports `verified_successor` only when all checks pass. Without predecessor artifacts, succession remains `not_provided`. It also reports whether the exact acknowledgment is covered by the signed prefix and flags entries appended after that prefix. A designated audit custodian can make an explicit latest-checkpoint claim with an expiry of at most seven days. The custodian policy must authorize `decision_review_checkpoint_latest_anchor`; pin that policy through the separately reviewed channel. Create the exact checkpoint-bound claim and have the custodian sign it in their controlled environment:

```sh
python3 scripts/deployment_identity_checkpoint_latest_anchor.py create \
  /approved/audit/deployment-identity-acks.checkpoint.json \
  --anchor-id "$LATEST_ANCHOR_ID" --custodian-id "$AUDIT_CUSTODIAN_ID" \
  --anchor-reference "$AUDIT_ARCHIVE_REFERENCE" --valid-for-seconds 86400 \
  --output /approved/audit/deployment-identity-acks.latest-anchor.json
python3 scripts/deployment_identity_checkpoint_latest_anchor.py sign \
  /approved/audit/deployment-identity-acks.latest-anchor.json \
  --private-key /secure/audit-custodian-ed25519.pem \
  --output /approved/audit/deployment-identity-acks.latest-anchor.signature.json
```

Pass the receipt, signature, custodian public key, custodian trust manifest, and its independently pinned digest to `scripts/summarize_operator_trial_status.py` using `--deployment-identity-checkpoint-latest-anchor-receipt`, `--deployment-identity-checkpoint-latest-anchor-signature`, `--deployment-identity-checkpoint-latest-anchor-public-key`, `--deployment-identity-checkpoint-latest-anchor-trust-manifest`, and `--deployment-identity-checkpoint-latest-anchor-trust-manifest-sha256`. The status becomes `verified_current` only when the signed latest claim binds the exact supplied checkpoint and its validity window is current; it becomes `verified_expired` after expiry. For an anchor renewal, create the next receipt with `--previous-anchor /approved/audit/deployment-identity-acks.latest-anchor.json`, then supply the previous receipt, signature, public key, and trust manifest to the summary using `--deployment-identity-checkpoint-previous-latest-anchor-receipt`, `--deployment-identity-checkpoint-previous-latest-anchor-signature`, `--deployment-identity-checkpoint-previous-latest-anchor-public-key`, and `--deployment-identity-checkpoint-previous-latest-anchor-trust-manifest`; supply the previous trust pin when it differs. The summary checks the anchor sequence increment, exact previous-receipt digest, signature, signer policy, and matching predecessor checkpoint, and reports `verified_successor`. When a latest anchor is supplied, the summary also requires an operator-maintained anti-rollback pin in a protected read-only runtime mount. Create a pin for the approved anchor in the controlled operator environment:

```sh
python3 scripts/create_latest_checkpoint_anchor_runtime_pin.py \
  --anchor-sequence "$LATEST_ANCHOR_SEQUENCE" \
  --anchor-receipt-sha256 "$LATEST_ANCHOR_RECEIPT_SHA256" \
  --pinned-by "$APPROVING_OPERATOR" --approval-reference "$CHANGE_CONTROL_REFERENCE" \
  --valid-for-seconds 86400 \
  --output /approved/runtime-pins/deployment-identity-latest-anchor.json
```

Provision that exact file from the approved deployment configuration into a read-only mount and set `AETHERSTACK_DEPLOYMENT_IDENTITY_CHECKPOINT_LATEST_PIN_FILE` to its absolute path in the workload. The verifier checks symlink-free path traversal, owner/mode, mount read-only state, expiry, anchor sequence, and exact receipt digest. Missing or mismatched pins fail closed. Bind the pin to its deployment revision with a deployment-owner review attestation. Use the observed runtime pin digest and mountpoint, workload identity and revision from the verified OIDC runtime, and the deployment trust-manifest digest carried in that token:

```sh
python3 scripts/deployment_identity_checkpoint_pin_provenance.py create \
  --attestation-id "$PIN_REVIEW_ID" --reviewer-id "$PLATFORM_IDENTITY_OWNER" \
  --deployment-system "$DEPLOYMENT_SYSTEM" \
  --anchor-sequence "$LATEST_ANCHOR_SEQUENCE" --anchor-receipt-sha256 "$LATEST_ANCHOR_RECEIPT_SHA256" \
  --pin-file-sha256 "$LATEST_PIN_FILE_SHA256" --mountpoint "$LATEST_PIN_MOUNTPOINT" \
  --workload-identity "$AETHERSTACK_WORKLOAD_IDENTITY" \
  --deployment-revision "$AETHERSTACK_DEPLOYMENT_REVISION" \
  --deployment-trust-manifest-sha256 "$DEPLOYMENT_TRUST_MANIFEST_SHA256" \
  --valid-for-seconds 86400 \
  --output /approved/deployment/latest-anchor-pin-provenance.json
python3 scripts/deployment_identity_checkpoint_pin_provenance.py sign \
  /approved/deployment/latest-anchor-pin-provenance.json \
  --private-key /secure/platform-owner-ed25519.pem \
  --output /approved/deployment/latest-anchor-pin-provenance.signature.json
```

The trust manifest must authorize `deployment_identity_checkpoint_pin_provenance` for the responsible deployment owner. Pass the receipt, signature, public key, and that exact trust manifest to the status command with `--deployment-identity-checkpoint-pin-provenance-receipt`, `--deployment-identity-checkpoint-pin-provenance-signature`, `--deployment-identity-checkpoint-pin-provenance-public-key`, and `--deployment-identity-checkpoint-pin-provenance-trust-manifest`. Verification binds the signed review to the live read-only pin, runtime token workload identity/revision, and token-pinned trust-manifest digest. The pin's origin and custodian policy's origin remain independently unverified, and the custodian's signed latest claim does not prove external storage was observed. Continuity checks use supplied predecessors; the trusted deployment channel must prevent replacing the pin itself with an older one.

For the current checkpoint, optional retention inputs are `--deployment-identity-acknowledgement-retention-receipt`, `--deployment-identity-acknowledgement-retention-signature`, `--deployment-identity-acknowledgement-retention-public-key`, and `--deployment-identity-acknowledgement-retention-trust-manifest`; pin a separate custodian trust policy with `--deployment-identity-acknowledgement-retention-trust-manifest-sha256` when needed. To reconcile a renewal, provide the matching retention receipt, signature, public key, and trust manifest for the predecessor checkpoint using `--deployment-identity-acknowledgement-previous-retention-receipt`, `--deployment-identity-acknowledgement-previous-retention-signature`, `--deployment-identity-acknowledgement-previous-retention-public-key`, and `--deployment-identity-acknowledgement-previous-retention-trust-manifest`; pin its trust policy with `--deployment-identity-acknowledgement-previous-retention-trust-manifest-sha256` when needed. A prior receipt without a receipt for the current checkpoint reports `renewal_needed`; verified receipts for both checkpoints report `renewed_current`, `renewed_expired`, or `renewal_window_regressed`. A current-checkpoint receipt without predecessor proof reports `current_checkpoint_only`. These receipts authenticate custodian claims and expiry, but do not prove external storage was observed. The hash chain detects accidental or partial edits; the signed checkpoint detects changes to its covered prefix. A current signed acknowledgment records accountable review; it does not independently establish trust-root origin because the reviewer key is still checked under the deployment trust manifest being reviewed. External platform-owner confirmation of the root and issuer provenance remains required, and all production gates stay closed.

Run the full local synthetic mechanics path with `python3 scripts/e2e_recommendation_feedback_smoke.py`. It runs the actual trial-input and decision-outcome preflight functions, then builds and verifies the package and emits the operator summary from those artifacts. The command creates only temporary fixtures, performs no provider calls, and reports `mechanics_only: true`; it does not authorize held-out access.

The digest-bound feedback package records the operator's changed choice and the current recommendation, but explicitly fixes causal interpretation, record-independence verification, policy authorization, and recommendation-change-as-deployment-approval to false. Passing trial or package eligibility checks means the evidence is internally reviewable under the stated protocol; it is not permission to run held-out data or deploy a policy. Responsible owners retain those decisions.

The package CLI reports `review_package_created`, not a rollout state. The operator status summary repeats false causal, independence, policy-authorization, and recommendation-change-as-deployment-approval fields; even a `verified` feedback-package status means its source linkages were replayed, while the overall report keeps held-out execution and production access closed.

To verify later, provide the same source files and both review packet exports to `scripts/verify_recommendation_feedback_package.py` with the package path:

```sh
python3 scripts/verify_recommendation_feedback_package.py \
  --package /approved/trial/recommendation-feedback-package.json \
  --trial-input-manifest /approved/trial/trial-input-manifest.json \
  --trial-input-preflight /approved/trial/trial-input-preflight.json \
  --decision-outcome-preflight /approved/trial/decision-outcome-preflight.json \
  --outcome-evidence /approved/trial/decision-outcome-evidence.json \
  --review-packet-before /approved/trial/decision-review-before.json \
  --review-packet-after /approved/trial/decision-review-after.json
```

The verifier checks the package's canonical digest, rebuilds it from the supplied source evidence, and requires an exact match. It prints only the status and package digest; a successful result replays local source and packet linkages but does not promote any authorization or identity claim.

### Executor-key rotation evidence boundary

The lifecycle-review CLI currently models signer keys found in trust-manifest generations. Its signed lifecycle acknowledgement binds those generations and their snapshot digest; it does not by itself bind the executor's prior and successor public-key digests or the next trial inputs. The release controller's one-time intent is for deployment candidates and is not an executor-key rotation approval. Do not treat either artifact as dual-control approval for an executor-key change.

[`executor-key-rotation-approval-v1.schema.json`](schemas/executor-key-rotation-approval-v1.schema.json) defines the binding: prior/successor key IDs and PEM digests, the trial-input manifest digest with the proof itself omitted, the exact trust-manifest pin, effective time, old-key disposition, and two signatures. Each signer must be authorized for `executor_key_rotation_approval`; the pinned trust-manifest key entry must also explicitly authorize that signer's `executor_key_owner` or `independent_security_approver` role. `revoked` is accepted only when the same pinned manifest marks the old executor key revoked. `overlap_approved` requires both signatures. The verifier rejects duplicate identities or keys, invalid signatures, substituted keys or trust policy, future effective times, and a mismatched trial binding.

For a replacement, add the old public-key digest as `executor_previous_signing_key` in the model/toolchain manifest and pin the rotation trust-manifest digest as `executor_custody_trust_manifest`. Copy [`executor-key-rotation-draft.template.json`](templates/executor-key-rotation-draft.template.json), replace every placeholder, and stage the old/successor public PEMs, trust manifest, and two approver public PEMs under the pinned source root. The trust manifest must allow `executor_key_rotation_approval` and list each approver's `authorized_roles` entry.

Build the ordinary 14-role trial-input manifest first; leave the optional rotation-proof role out. The assembler adds that role and pins the final proof digest in a new manifest.

Prepare the exact message for external signers:

```sh
python3 scripts/build_executor_key_rotation_approval.py prepare \
  /approved/trial/executor-key-rotation-draft.json \
  /approved/trial/trial-input-manifest.json \
  --output /approved/trial/executor-key-rotation-prepared.json
```

Each approver signs the decoded `signing_message_base64` bytes in the organization's controlled signing process. Save the two detached signatures as `{"signatures":[{"approver_id":"...","signature_base64":"..."}, ...]}`. The builder never accepts private keys. Assemble and verify the proof, then write a new trial manifest with the proof's digest:

```sh
python3 scripts/build_executor_key_rotation_approval.py assemble \
  /approved/trial/executor-key-rotation-prepared.json \
  /approved/trial/executor-key-rotation-signatures.json \
  /approved/trial/trial-input-manifest.json \
  --source-root /approved/trial/pinned-sources \
  --approval-output /approved/trial/pinned-sources/data/evidence/executor-key-rotation.json \
  --manifest-output /approved/trial/trial-input-manifest-rotated.json
python3 scripts/preflight_trial_inputs.py /approved/trial/trial-input-manifest-rotated.json \
  --source-root /approved/trial/pinned-sources
```

The assembler refuses an output outside the pinned root or a proof path that conflicts with an existing manifest entry. It verifies the detached signatures before writing; both outputs are private, new, and no-overwrite. The verifier runs again during trial-input preflight. Without the proof, or if any bound evidence fails, preflight reports a rotation issue and measured eligibility stays blocked. Its signature and revocation checks authenticate the recorded statements under the pinned policy; they do not prove physical custody or the claimed people/roles. Historical outcomes remain verifiable with their original key. Production identity and authorization remain false. Decision-outcome preflight carries the verified state as `executor_key_rotation_status`; the digest-bound recommendation feedback package and operator status preserve it so a reviewer can distinguish `verified`, `same_key_no_rotation`, `not_declared`, and blocked approval states. A `verified` value records signed approval under the supplied policy, not independent key custody or production authorization.

To preview without writing, use `--dry-run` to print the exact proposed manifest, or use `--diff-to /approved/trial/existing-trial-input-manifest.json` to compare against an existing manifest. These previews contain source references and hashes, but no source file contents; keep terminal output within the approved trial workspace. Preview modes cannot be combined with `--output` and never alter the compared file.

CI runs `python3 scripts/e2e_trial_input_preflight_smoke.py` against isolated synthetic fixtures. It exercises the role-map builder, freeze, and combined preflight for v3 and v4 and prints a compact readiness summary. It is a local mechanics check; it does not validate a real trial's source rights, evidence, or approval.

## 4. Authorize, run, and preserve every eligible task

The decision owner and data steward must use their approval process to authorize the held-out execution before the custodian releases tasks. The run must follow the frozen randomization, pairing, cache/reset, deadline, reviewer-blinding, and stopping rules. Keep every eligible task in the denominator, including tasks with no submission, failed attempts, retries, late patches, cancellations, and human interventions.

Record all three policies on the same cohort. Preserve each task's environment reference, attempts, verifier results, acceptance review, timestamps, interventions, deviations, and six-part attributable cost ledger. Source-pin the task, configuration, cost, patch, review, and matched-block files. Every preregistered matched-block source must conform to [`matched-block-metrics-v1.schema.json`](schemas/matched-block-metrics-v1.schema.json), and its JSON Pointer must resolve to the exact block ID, eligible denominator, and all three policy metric objects. A hash-only block source does not qualify the recommendation. The metrics preflight checks impossible accepted/on-time overlaps and intervention counts as well as upper bounds; the backend also reconciles each block to its task ledger. For a preregistered recommendation check, use cost manifest v4 with the frozen rate-card digest: every component amount and usage quantity must resolve to source-pinned usage evidence and the registered rate card. V1-v3 remain exploratory or historical. The cost owner should review provider usage and rate inputs, and the trial analyst should confirm the allocation basis. Use the cost-ledger workflow in [`COST-LEDGER-OPERATIONS.md`](COST-LEDGER-OPERATIONS.md). Never place private trial artifacts in public static data or commit them to this repository.

Preflight each metrics source and retain the JSON report with the trial materials:

```sh
python3 scripts/check_matched_block_metrics.py /approved/trial/matched-block-metrics.json
```

The report gives the source SHA-256 and exact per-block pointers to copy into the Workbench. A successful report checks format and count relationships only; it does not validate data rights, source authenticity, or authorization.

## 5. Review the result and record the operator action

Import only evidence that the responsible operator permits the Workbench to retain. Link the preregistered protocol and source-pinned task/cost/review evidence to the decision record. The Workbench checks source bytes, cohort consistency, all registered feasibility gates, the per-task ledger, and paired-block uncertainty. An incomplete or unverifiable result stays ineligible to update the frozen forecast.

Report the predicted and observed policies, the uncertainty interval, every failed gate, the reversal condition, and the exact operator choice. A product-success observation requires measured held-out evidence that changes a real operator decision under the registered criteria. Synthetic fixtures and public replay results verify the workflow only; they do not satisfy this requirement.

## 6. Keep production acceptance separate

A successful research trial is not deployment authorization. Before team exposure or production use, responsible operators must configure and verify the real identity provider and role mapping, workload identity and encrypted service transport, tenant/worker/network isolation, protected audit retention, approved encrypted backup custody, recovery objectives, and restore/cutover procedure. Use [`OIDC-TEAM-SETUP.md`](OIDC-TEAM-SETUP.md), [`WORKBENCH-STATE-RECOVERY.md`](WORKBENCH-STATE-RECOVERY.md), and [`CLOUD-PRODUCTION-ARCHITECTURE.md`](CLOUD-PRODUCTION-ARCHITECTURE.md) for the respective setup and review boundaries.

The Workbench's production gate register can capture each responsible operator's tenant-scoped review, exact environment/configuration scope, evidence reference/digest, rationale, actor, server timestamp, and UTC expiry. Satisfied or accepted-exception reviews expire automatically in the displayed status; their recorded status remains available for history. It requires an OIDC role assigned for that specific gate and appends each review to the local hash-linked audit history. A register entry is an auditable statement, not independent proof: the Workbench does not retrieve or validate the cited evidence, configure the control, or grant access. Preserve an external audit checkpoint and require the normal deployment approval process.

## Current repository readiness

The checked-in protocol is a template. The readiness checker currently reports 0 of 36 required fields complete; data rights are unverified and held-out execution is unauthorized. Those values must come from the responsible operators. Local implementation and synthetic verification can continue without changing them.

The Workbench readiness panel lists each blank field with the role responsible and the source or decision needed to fill it. It groups the same per-field actions by accountable role as the readiness report's `actions_by_owner`; the JSON also retains the flat `next_actions` list, and the human-readable command groups missing work by role. Use those groups to route the protocol to the correct approvers and analysts. A complete syntactic checklist still does not attest that a source is permitted or that a run is authorized. Rights, held-out, and production gates remain false until the accountable operators separately approve them.

In OIDC mode, an assigned owner can attach a source reference, claimed SHA-256, and rationale to an open field-owner action in **Readiness evidence references**. The request shape is [`trial-readiness-evidence-reference-v1.schema.json`](schemas/trial-readiness-evidence-reference-v1.schema.json). These tenant-scoped citations are appended to the audit chain and displayed with the actor and timestamp. The API binds each citation to the current protocol digest and checks that the submitting role owns that field action; a changed protocol or closed action requires refreshing the checklist. On load and when the reviewer selects **Recheck cited sources**, the Workbench re-hashes each reference through bounded no-follow reads under the approved public evidence roots or the signed tenant's private evidence store. Remote and outside-root references are never fetched. `source_bytes_verified` means only that the currently accessible bytes match the claimed SHA-256; it does not establish content truth, approval, or permission. References do not fill protocol values or authorize access. Local mode is read-only for this register. Configure the readiness-specific owner claims in [`OIDC-TEAM-SETUP.md`](OIDC-TEAM-SETUP.md).

The coordinator coverage table counts each currently open field-owner action, its append-only citation count, and the latest citation's current byte-check result. Actions with no citation are shown separately from citations whose sources are missing, changed, unsafe, remote, or outside approved roots. Older citations remain in history, while coverage reports the latest citation per open action. This is a handoff aid, not a readiness approval; data rights and held-out execution remain unauthorized.

Select **Export coordinator handoff (JSON)** to download the tenant-scoped snapshot. It includes the protocol digest and completeness, open fields, exact required owner OIDC roles and guidance, citation metadata and current source checks, false authorization gates, and a `handoff_sha256` over the canonical JSON object with that digest property omitted. The snapshot does not include cited source bytes. Validate the shape with [`trial-readiness-coordinator-handoff-v1.schema.json`](schemas/trial-readiness-coordinator-handoff-v1.schema.json); because source checks can change, a later export can have a different handoff digest.

After downloading and reviewing the current snapshot, the assigned `aetherstack:trial:readiness:coordinator` may record **Acknowledge reviewed handoff** with a rationale. The API recomputes the handoff at submission and returns a conflict if its protocol or citation/source-check state changed since the export. The append-only record binds the actor's authenticated OIDC subject, role, protocol digest, and handoff digest; later reads identify whether it still matches the current snapshot. The request is defined by [`trial-readiness-handoff-acknowledgement-v1.schema.json`](schemas/trial-readiness-handoff-acknowledgement-v1.schema.json). This records review only: it cannot approve rights, grant held-out access, or authorize production.

**Changes since coordinator review** compares the latest acknowledgement's compact baseline with current protocol completeness, open owner actions, citation counts and fingerprints, and source-check states. It identifies new or changed citations and changed source checks without exposing reference strings from the stored baseline. Use **Refresh change summary** after new evidence is attached or rechecked. The API response shape is [`trial-readiness-handoff-change-summary-v1.schema.json`](schemas/trial-readiness-handoff-change-summary-v1.schema.json). A changed status requires exporting and reviewing the current handoff again; no change summary or acknowledgement sets any authorization gate.

Use **Download digest-pinned change packet (JSON)** to archive the delta between the acknowledged snapshot and current readiness. The packet binds the coordinator identity and acknowledged digests to the current protocol/handoff digests, sanitized change list, and explicit false authorization gates. Its `change_packet_sha256` covers the canonical JSON object with that property omitted. The packet contains no evidence bytes or private reference strings and is validated against [`trial-readiness-handoff-change-packet-v1.schema.json`](schemas/trial-readiness-handoff-change-packet-v1.schema.json). An acknowledgement is required to export a packet.

After saving either export, run `python3 scripts/verify_trial_readiness_export.py <export.json>`. The verifier checks the matching local JSON Schema, duplicate-property-free JSON, the canonical SHA-256 digest, internal count/status relationships, and false authorization gates. It does not fetch source evidence or recheck cited bytes. A valid digest proves content consistency only.

Organizations may separately sign the already-verified export digest with an operator-held Ed25519 private key and provide a detached signature envelope plus the corresponding trusted public key PEM to the verifier: `python3 scripts/verify_trial_readiness_export.py <export.json> --signature <signature.json> --public-key <trusted-public-key.pem>`. The envelope format is [`trial-readiness-export-signature-v1.schema.json`](schemas/trial-readiness-export-signature-v1.schema.json). It binds the export kind and digest, the SHA-256 fingerprint of the public key's DER SubjectPublicKeyInfo, and an Ed25519 signature over the ASCII bytes `aetherstack-trial-readiness-export-signature-v1\0<artifact_kind>\0<artifact_sha256>`. The verifier reports signature validity under the supplied key; the organization must establish that key's owner, trust-root, and rotation status out of band. A signature does not validate cited evidence, establish rights, or change any authorization gate. The Workbench neither receives nor stores private signing keys.

For an organization-managed signer allowlist, add `--trust-manifest <org-trust.json> --trust-manifest-sha256 <independently-supplied-lowercase-hex>`. The manifest schema is [`trial-readiness-export-trust-manifest-v1.schema.json`](schemas/trial-readiness-export-trust-manifest-v1.schema.json). The verifier checks the exact manifest bytes against the supplied SHA-256 pin, then enforces signer owner, artifact scope, manifest/key validity windows, and revocation. The manifest does not authenticate itself: establish its pin through an independent trusted channel. Without both flags, signature trust remains externally undetermined. Even a trusted signature only establishes who signed this export under the pinned policy; it does not validate cited evidence, establish rights, or change any authorization gate.

To publish an organization-reviewed inventory, prepare a draft that conforms to the trust-manifest schema and run `python3 scripts/publish_trial_readiness_trust_manifest.py <reviewed-draft.json> --output <new-manifest.json>`. The publisher strictly parses and validates the schema and time windows, rejects duplicate key IDs, sorts entries deterministically, writes a mode-0600 file without replacing an existing path, and prints the digest of the exact published bytes. The printed digest is a candidate pin, not approval; an authorized trust owner must review the draft and distribute/approve that digest through the organization's independent trust channel before verifiers use it. The tool handles only public key fingerprints and policy metadata, never signing private keys.

For rotation, publish a new manifest ID. Add the new public key fingerprint with its named owner, exact artifact scope, and validity interval; keep the old key temporarily active only for a documented overlap window if policy permits. Review the canonical output and independently approve its digest before distributing it. Once operators have moved to the new key, publish another manifest that marks the old key revoked (or lets its validity end), approve that new digest independently, and stop distributing the prior pin. Keep old signed packets and their historical manifest pins as audit material; do not reinterpret them under a later manifest. No generator step changes readiness, data-rights, held-out, or production authorization.

Before requesting independent approval, compare a known approved snapshot with the proposed file using `python3 scripts/review_trial_readiness_trust_transition.py <current-manifest.json> <proposed-manifest.json>`. This read-only report shows exact file digests, manifest metadata edits, added/removed signer fingerprints, and per-field owner/scope/window/revocation changes. Advisory policy findings flag reused IDs, non-advancing or future issue times, expired/shortened manifest validity, removed or revoked active signers, reactivated revoked keys, shortened active-key windows, and proposals with no currently valid signer. These are review prompts, not automatic approval or policy overrides. The report always marks review required and the candidate inactive/unapproved; it cannot change an active pin or authorization state. Use the digest from the exact candidate bytes submitted for approval, then publish and distribute only after the organization's trust owner completes its separate review.

## Export a tenant decision review packet

When provided with the decision record, the packet also carries the trial-input manifest and execution-context pins, the v2 execution-observation pin, and an optional custody-proof pin. These references support reviewer traceability; packet verification does not replace source-level runner, custody, or trial-input preflight.

For a record that declares this execution chain, both initial and refreshed prediction eligibility rerun the trial-input, exact cohort, per-task runtime, runner signature, and custody checks. Missing, changed, or unattested execution evidence keeps the assessment inconclusive and ineligible. Legacy records without execution pins are labeled separately and do not establish that v2 chain.

After opening a saved record in **Review saved tenant decision records**, download its decision review packet. The API reopens the record and rechecks linked source bytes at export time. The packet carries the frozen decision inputs, matched-block source pins, cost/quality comparison and uncertainty result, prediction assessment, task-ledger count and digest, and append-only operator choice/outcome events with their audit hashes. For each outcome event it preserves both the verification recorded at append time and the current source verification, so a later byte change remains visible. It also includes the current Data Steward mapping qualification for each exact source/digest pair: unmapped, attested, revoked, expired, or byte/protocol/approval-invalid. These qualifications are part of the packet's stable review basis, so a changed mapping makes an earlier packet stale before a packet-linked decision can be appended.

Workbench matched-trial preregistration v5 can record both maximum false-accept and false-reject upper 95% limits, or explicitly record that neither is registered. When values are present, the result compares each blinded, source-verified audit interval against those limits. It labels the comparison advisory and approval `not_approved`; no local reviewer field or synthetic result clears a verifier gate or authorizes deployment. To freeze this contract, preserve the same values (or `[not registered]`) in the two verifier-threshold fields of the matched-trial protocol.

When verifier audits are present, the packet also records the expected sampling-plan digest and design next to the current sampling-plan contract checks. A verified file hash and a passing design contract are separate facts: confirm the check says `verified_contract` and that its digest/design match the expected pins. If checks are absent, mismatched, or invalid, treat the verifier error-rate summary as unverified; these diagnostics remain informational and do not clear a verifier-quality, rights, held-out, or production gate. Run `python scripts/verify_decision_review_packet.py <packet.json>` to check the packet digest, audit-event proofs, and consistency of the included sampling-plan summary. The offline verifier checks packet consistency, not external identity or source authenticity.

The packet explicitly reports that record independence and causal interpretation are unverified, review feedback does not change the saved recommendation, and the packet grants no policy authorization. The offline verifier rejects a packet whose interpretation-limit flags do not remain false. A review choice and outcomes grouped after a review are audit history only; they are not deployment approval or proof that the review caused an outcome.

Treat the packet as tenant-sensitive: it contains workload definitions, source references, reviewer identities, feedback text, and task or block references in source-check summaries. Raw task-record rows are omitted and represented by a count and digest. Verify its packet and event hashes before sharing:

```sh
python3 scripts/verify_decision_review_packet.py /approved/review/decision-review-<record-id>.json
python3 scripts/replay_decision_review_uncertainty.py /approved/review/decision-review-<record-id>.json
python3 scripts/replay_decision_review_uncertainty.py /approved/review/decision-review-<record-id>.json --write-repeatability-manifest /approved/review/repeatability-<record-id>.json
python3 scripts/replay_decision_review_uncertainty.py /approved/review/repeatability-<record-id>.json
```

Each replay report names the calculation implementation version, bootstrap method/resample count, Python and Pydantic versions, and SHA-256 fingerprints of the replay and decision-calculation source files. Keep these values with archived replay reports. Matching fingerprints identify the same source files, but do not authenticate the packet issuer or prove that the runtime environment is trustworthy. If a later replay has different fingerprints or versions, the CLI reports projection-hash agreement separately from implementation agreement and marks overall repeatability false. Review the code change before comparing numbers; a version change can legitimately change outputs, and matching output digests across different implementations are not assumed equivalent.

The optional `--write-repeatability-manifest` creates a mode-0600, no-overwrite v2 bundle with sanitized aggregate policy totals, eligible counts, matched-block metrics, thresholds, bootstrap seeds, implementation fingerprints, expected projection digests, and the corresponding aggregate projection values. It omits block IDs, source references/hashes, policy-configuration references, and raw task rows. New calculations use the preregistered bootstrap seed directly; the manifest records that same PRNG seed to allow replay without tenant identifiers. Older manifests retain their explicit historical PRNG seed and are reported as a different calculation version. Creation is refused if any block lacks an explicit eligible-task count, because the omitted task ledger cannot safely reconstruct that denominator. The manifest is a repeatability aid, not evidence authentication; its copied source-integrity status remains an unverified claim, and all rights/held-out/production gates remain false.

For side-by-side review, run `python3 scripts/compare_decision_review_repeatability.py <left-manifest.json> <right-manifest.json> --compatibility-disposition comparable --reviewer-id <reviewer> --rationale <reason>` (or select `not_comparable`). The command requires a disposition and reports each side's implementation identity, projection hashes, and frozen aggregate values. A `comparable` disposition is the first reviewer's assertion; the CLI does not authenticate the reviewer or independently prove cross-version compatibility. If implementation identities differ, the report keeps `comparison_interpretable` false and sets `second_person_approval_required` true. Do not interpret cross-version values until the separate approval is created, signed by a distinct reviewer, and verified under the pinned organization policy.

Add `--output /approved/review/comparison.json` to create a durable mode-0600, no-overwrite report validated against [`decision-review-repeatability-comparison-v1.schema.json`](schemas/decision-review-repeatability-comparison-v1.schema.json). Sign it with an operator-held Ed25519 key using `python3 scripts/sign_decision_review_comparison.py /approved/review/comparison.json --private-key /approved/keys/reviewer-private.pem --output /approved/review/comparison.signature.json`. Verify the report and signature with `python3 scripts/verify_decision_review_comparison.py /approved/review/comparison.json --signature /approved/review/comparison.signature.json --public-key /approved/keys/reviewer-public.pem`. For authenticated organization identity, add the key to an organization trust manifest with `allowed_artifacts` containing `decision_review_repeatability_comparison`, then also supply `--trust-manifest /approved/trust/reviewers.json --trust-manifest-sha256 <independently-approved-exact-file-digest>`. Verification requires the pinned manifest owner to exactly match the report's `reviewer_id`; it checks key scope, revocation, and validity windows.

For a cross-version report marked comparable, create the second-person review with `python3 scripts/create_decision_review_compatibility_approval.py /approved/review/comparison.json --second-reviewer-id <second-reviewer> --rationale <independent-review-reason> --output /approved/review/comparison-second-review.json`. The artifact enumerates the left/right source fingerprints and whether each changed, bound to the exact comparison digest. Sign it with a distinct operator-held key using `python3 scripts/sign_decision_review_compatibility_approval.py /approved/review/comparison-second-review.json --private-key /approved/keys/second-reviewer-private.pem --output /approved/review/comparison-second-review.signature.json`. Verify both identities and the exact report/implementation binding with `python3 scripts/verify_decision_review_compatibility_approval.py /approved/review/comparison.json /approved/review/comparison-second-review.json --primary-signature /approved/review/comparison.signature.json --primary-public-key /approved/keys/reviewer-public.pem --second-signature /approved/review/comparison-second-review.signature.json --second-public-key /approved/keys/second-reviewer-public.pem --trust-manifest /approved/trust/reviewers.json --trust-manifest-sha256 <independently-approved-exact-file-digest>`. The pinned policy must authorize each artifact kind for its signer, use distinct owners/keys, and match each report reviewer ID. Only successful second-person verification makes cross-version comparison interpretable. Evidence, rights, held-out, and production authorization remain false.

Append verified approvals and receipts to the same private JSONL stream, for example `/approved/review/governance-events.jsonl`. A compatibility approval uses `python3 scripts/decision_review_approval_registry.py /approved/review/comparison.json /approved/review/comparison-second-review.json /approved/review/governance-events.jsonl` plus the signature, key, and trust-manifest flags used by its verifier. A checkpoint receipt uses `python3 scripts/index_decision_review_checkpoint_receipt.py /approved/review/custodian-receipt.json /approved/review/governance-events.jsonl` plus the signature, checkpoint, registry, custodian-policy, and checkpoint-time-policy flags used by its verifier. Pin-approval and retention receipts use `python3 scripts/index_external_governance_receipt.py <receipt.json> /approved/review/governance-events.jsonl` plus the signature, key, current trust policy, and subject manifest/checkpoint flags. Each command revalidates the signed artifact and refuses duplicate digests before appending to the shared sequence. Check the combined hash chain with `python3 scripts/verify_decision_review_approval_registry.py /approved/review/governance-events.jsonl`.

Export a signed registry checkpoint with `python3 scripts/create_decision_review_registry_checkpoint.py /approved/review/governance-events.jsonl --checkpoint-owner-id <audit-owner> --trust-manifest /approved/trust/reviewers.json --trust-manifest-sha256 <independently-approved-exact-file-digest> --output /approved/review/checkpoint-0001.json`, then sign it using `python3 scripts/sign_decision_review_registry_checkpoint.py /approved/review/checkpoint-0001.json --private-key /approved/keys/audit-owner-private.pem --output /approved/review/checkpoint-0001.signature.json`. Verify it with `python3 scripts/verify_decision_review_registry_checkpoint.py /approved/review/checkpoint-0001.json /approved/review/governance-events.jsonl --signature /approved/review/checkpoint-0001.signature.json --public-key /approved/keys/audit-owner-public.pem --trust-manifest /approved/trust/reviewers.json --trust-manifest-sha256 <independently-approved-exact-file-digest>`. The checkpoint records the exact trust-manifest digest that the signature must verify under; verification with later or different policy bytes is rejected. The pinned policy must authorize `decision_review_registry_checkpoint` and name the exact checkpoint owner. Export the checkpoint, signature, trust-manifest bytes, independently approved pin, and a byte-for-byte registry snapshot through the organization's external audit channel; the checkpoint and receipts alone cannot reconstruct deleted registry records.

When carrying the registry forward, create the next checkpoint with the prior checkpoint, signature, public key, and checkpoint-time trust manifest supplied through `--previous-checkpoint`, `--previous-signature`, `--previous-public-key`, `--previous-trust-manifest`, and `--previous-trust-manifest-sha256`; supply the new checkpoint's policy separately through required `--trust-manifest` and `--trust-manifest-sha256`. Creation verifies the older signed checkpoint matches its registry prefix and increments its sequence. Later verification confirms the old checkpoint remains a prefix even when more entries have been appended. Keep each checkpoint's exact trust-manifest bytes and independently approved pin when rotating signers; publish and independently pin a new manifest with the replacement key's owner, artifact scope, and validity window, then revoke or expire the old key only after the overlap interval. Retain approval records and checkpoints until the organization supplies an approved retention schedule; do not truncate or rewrite the local JSONL history. The hash chain detects accidental or partial edits relative to retained entries but is not immutable against a local administrator. Keep private trial materials out of the repository.

After an external audit custodian accepts the checkpoint bundle, import their receipt with `python3 scripts/import_decision_review_checkpoint_receipt.py /approved/review/custodian-receipt.json --receipt-signature /approved/review/custodian-receipt.signature.json --custodian-public-key /approved/keys/custodian-public.pem --checkpoint /approved/review/checkpoint-0001.json --checkpoint-signature /approved/review/checkpoint-0001.signature.json --checkpoint-public-key /approved/keys/audit-owner-public.pem --registry /approved/review/governance-events.jsonl --checkpoint-trust-manifest /approved/trust/checkpoint-time-policy.json --checkpoint-trust-manifest-sha256 <checkpoint-policy-pin> --trust-manifest /approved/trust/current-custodians.json --trust-manifest-sha256 <independently-approved-current-custodian-policy-pin>`. The receipt schema binds the external receipt ID/reference and accepted time to the checkpoint, its signature bytes, and registry digest. Verification requires the custodian to have a distinct trusted identity/key from the checkpoint owner. It verifies the signed receipt claim, not access to or persistence in the external storage system; keep the independently obtained receipt and export-side audit evidence.

Add a verified receipt to the same governance stream with `python3 scripts/index_decision_review_checkpoint_receipt.py /approved/review/custodian-receipt.json /approved/review/governance-events.jsonl` and the same signature, checkpoint, registry, custodian-policy and checkpoint-time-policy flags used for import. It verifies the receipt again, stores only its digest and bounded identity/reference fields, and refuses duplicate receipt digests. The JSONL chain is a private discovery aid and remains tamper-evident only; preserve the original signed receipts and checkpoint exports in the external audit store.

For signer-policy rollover, build a review packet with `python3 scripts/build_trust_manifest_rollover_packet.py <current-manifest.json> <proposed-manifest.json> --current-manifest-sha256 <current-approved-pin> --proposed-manifest-sha256 <candidate-pin> --output <new-rollover-review.json>`. The builder checks both exact file digests and includes the existing advisory transition review. The candidate digest is ready to take to the organization trust owner; this packet cannot establish that the new pin has been approved or activate the proposal. Obtain and retain approval of the exact candidate bytes through an independent channel, then use that pin for verifiers. Preserve both old and new manifest bytes/pins through the overlap and audit-retention period.

For a multi-generation review, repeat `--generation <manifest-path> <exact-file-sha256>` for each manifest in issue-time order when running `python3 scripts/review_trust_manifest_lineage.py`. The report binds every supplied pin to the exact input bytes, reviews each adjacent transition, and flags key IDs removed or revoked in one generation and later reintroduced. Supplied hashes do not prove who approved those pins; the report keeps pin provenance unauthenticated and the proposed manifest inactive. Preserve independently approved pins and signed approval records for every generation.

To verify the organization trust owner's approval of a proposed pin, require a signed receipt conforming to [`trust-manifest-pin-approval-receipt-v1.schema.json`](schemas/trust-manifest-pin-approval-receipt-v1.schema.json), then run `python3 scripts/verify_external_governance_receipt.py /approved/review/pin-approval-receipt.json --signature /approved/review/pin-approval-receipt.signature.json --public-key /approved/keys/trust-owner-public.pem --trust-manifest /approved/trust/current-policy.json --trust-manifest-sha256 <current-policy-pin> --manifest /approved/trust/proposed-policy.json --rollover-packet /approved/review/rollover-review.json`. The verifier binds the receipt to both the exact candidate manifest and the exact rollover packet, and checks the approver under the currently pinned policy. A valid receipt authenticates that approval statement; it does not activate the candidate automatically. For checkpoint retention, use a custodian-signed [`decision-review-checkpoint-retention-receipt-v1.schema.json`](schemas/decision-review-checkpoint-retention-receipt-v1.schema.json) with the same verifier's checkpoint, registry, checkpoint-time policy, and current custodian-policy arguments. A verified receipt authenticates the custodian's retention claim, not physical storage availability.

For repeatable handoff, collect the registry snapshot, checkpoint, checkpoint signature and public key, checkpoint-time trust manifest, retention receipt and signature, custodian public key, and current custodian trust manifest under one package root. Create an inventory with `python3 scripts/create_decision_review_recovery_package_manifest.py --package-root /external/audit/recovery-package --output /external/audit/recovery-package/recovery-manifest.json --registry-snapshot /external/audit/recovery-package/registry-snapshot.jsonl --checkpoint /external/audit/recovery-package/checkpoint.json --checkpoint-signature /external/audit/recovery-package/checkpoint.signature.json --checkpoint-public-key /external/audit/recovery-package/checkpoint-owner-public.pem --checkpoint-trust-manifest /external/audit/recovery-package/checkpoint-trust-manifest.json --retention-receipt /external/audit/recovery-package/retention-receipt.json --retention-signature /external/audit/recovery-package/retention-receipt.signature.json --custodian-public-key /external/audit/recovery-package/custodian-public.pem --custodian-trust-manifest /external/audit/recovery-package/custodian-trust-manifest.json --checkpoint-trust-manifest-sha256 <checkpoint-policy-pin> --custodian-trust-manifest-sha256 <custodian-policy-pin>`. It writes a mode-0600 no-overwrite inventory of relative paths, sizes, and exact file hashes. Verify every inventory entry and restore in one step with `python3 scripts/verify_decision_review_recovery_package.py /external/audit/recovery-package/recovery-manifest.json --checkpoint-trust-manifest-sha256 <checkpoint-policy-pin> --custodian-trust-manifest-sha256 <custodian-policy-pin> --restore-to /approved/recovery/governance-events.jsonl`. The package manifest is an inventory, not a trust root; the command still checks the signed checkpoint, trust pins, and custodian receipt.

If no package inventory is available, restore only from the externally retained registry snapshot plus its checkpoint, signature, checkpoint-time trust-manifest pin, and signed retention receipt using `scripts/restore_decision_review_registry.py` with the same artifact inputs. Restore is no-overwrite and mode 0600. It requires the snapshot bytes to exactly match the checkpoint and verifies the retention statement first. A checkpoint or receipt by itself contains digests, not the registry entries, so it cannot recover a missing snapshot.

Recovery inventories contain tenant-sensitive audit material. Before transferring one, encrypt the package directory to every intended recovery recipient's X25519 public key: `python3 scripts/encrypt_decision_review_recovery_package.py /external/audit/recovery-package --recipient-public-key /approved/keys/audit-recovery-recipient.pem --recipient-public-key /approved/keys/continuity-recipient.pem --output /external/audit/recovery-package.enc`. The encrypted envelope uses a random data key, X25519 plus HKDF-SHA256 to wrap that key separately for each recipient, and AES-256-GCM for authenticated package encryption. The envelope exposes recipient key IDs and ciphertext only. Preserve private recipient keys separately; they are not included in the package. On recovery, decrypt to a new private directory with `python3 scripts/decrypt_decision_review_recovery_package.py /external/audit/recovery-package.enc --private-key /approved/keys/audit-recovery-recipient-private.pem --output-directory /approved/recovery/decrypted-package`, then run the normal recovery-package verifier against the extracted manifest and externally supplied trust pins. Decryption authenticates confidentiality and integrity for the package bytes; the existing signature, pin, and receipt verification still establishes artifact provenance. Both commands refuse existing output paths, and extracted files are mode 0600. Synthetic local tests verify authorized-recipient decryption, rejection of an unlisted recipient, and tamper rejection.

For checkpoint signer rotation, publish and independently pin a new trust manifest that revokes the expired signer and authorizes the successor for `decision_review_registry_checkpoint`. Create the next checkpoint with the new owner and policy pin, supplying the immediately previous checkpoint, signature, signer public key, old checkpoint-time trust manifest, and old pin through the `--previous-*` arguments to `scripts/create_decision_review_registry_checkpoint.py`. Sign the new checkpoint with the successor key. Verify the new checkpoint under the new policy and continue verifying historical checkpoints under each checkpoint's original exact trust-manifest bytes and pin. A rotated policy does not retroactively reauthorize an old signature. The local rotation test confirms the new chain advances, the old signature remains valid against its original policy, and old checkpoint verification fails when substituted with the new policy pin. New policy activation and key custody remain operator-owned; local fixture keys are not production trust evidence.

The second command independently recalculates aggregate cost per accepted on-time task, the lowest observed cost arm, acceptance/deadline rates, deterministic paired-block uncertainty, absolute quality-floor feasibility, cost-reduction threshold components, and acceptance/deadline non-inferiority threshold components from the packet's aggregates, eligible denominator, thresholds, matched blocks, and seed. It compares each projection group separately with the archived results and exits nonzero on a mismatch. These are numeric comparisons against recorded thresholds, not complete decision gates. The feasibility check uses the packet's source-verification status; this is replay of recorded inputs, not fresh evidence authentication or decision authorization. The command does not rehash source bytes, includes no task rows, and explicitly leaves source-integrity and task-/cost-ledger gate satisfaction false because they cannot be independently checked from the packet. It does not replay the full decision gates or recommendation. The packet digest detects edits; included event hashes bind feedback to audit inputs. Neither command authenticates the issuer or proves source claims true. The packet and API preserve `production_access_granted: false`, `data_rights_verified: false`, `held_out_execution_authorized: false`, and `execution_eligible: false`; a packet is not trial approval.

After reviewing the packet, the decision owner can use **Record your decision after reviewing this packet** to record the final choice and rationale. The action is bound to the packet's stable review-basis SHA-256 and feedback cursor; if another operator adds a decision/outcome or source verification changes before submission, the API rejects the stale basis and requires a fresh export. The audit event records whether the owner retained the frozen recommendation, changed it, deferred, or had no preregistered recommendation. This is attributable decision feedback only and grants no data rights, production access, or held-out execution authority.

After export, the saved-record page displays the packet's current mapping qualifiers beside the decision form. Reviewers can inspect each exact source reference and digest, status, claimed origin and rights scope, Data Steward role/identity, expiry, and byte/protocol check before recording their choice. Treat these as current, scoped statements for review: the page explicitly keeps data rights and held-out execution unauthorized. Re-export if the packet is stale; the API checks the packet basis again when the decision is appended.

## Read the tenant cohort calibration summary

The Workbench feedback summary groups saved comparisons by workload, measured/modeled status, and a separate self-declared origin (`synthetic`, `public`, `operator_supplied`, or `unclassified`). The origin label is not evidence of provenance or rights. Operator-origin claims and data rights remain unverified until the responsible role records and supports the separate review; the report always states data rights, held-out authorization, and execution eligibility as false.

Reported outcomes use a separate source class read from the current hash-checked outcome evidence (`synthetic`, `modeled`, or `measured`). The report shows source-check and metric-reconciliation counts within each class, then cross-tabs later results by the prior packet-linked review effect. If linked bytes no longer verify, the event is counted under `unreconciled_source`; unsupported and older records remain unclassified. These are operator reports and temporal associations, not causal calibration or a basis for mixing synthetic results into measured/held-out evidence.

For descriptive outcome calibration, the report uses one latest outcome per saved decision record within each outcome source class. The eligible denominator includes only currently source-verified `confirmed` or `reversed` outcomes with a verified v2 execution chain and an attested exact-source mapping for measured operator-supplied evidence. Synthetic, modeled, unclassified, unmapped, or execution-unverified outcomes are excluded. The report shows the confirmed share, deterministic two-sided 95% Wilson interval, and execution-chain status counts. This interval assumes independent binary decision-record outcomes, an assumption the platform does not verify; it is not causal, does not establish legal rights, and cannot authorize held-out execution.

For an export bound to preregistered cohorts, use **Download frozen-cohort calibration artifact**. A contributor must remain currently eligible against the tenant-bound frozen protocol, pass the current v2 trial-input and runner/custody checks, have a latest source-verified binary outcome, and carry an attested exact-source operator-origin mapping. Synthetic, modeled, measured, and unclassified source classes remain separate, and only measured operator-supplied contributors can enter the eligible binary denominator. Missing or inactive mappings and execution evidence are excluded. The artifact still leaves rights and authorization gates false. Verify the export before sharing:

```sh
python3 scripts/verify_calibration_artifact.py /approved/review/aetherstack-cohort-calibration-v1.json
```

The verifier checks the schema, artifact and contributor digests, denominator counts, and Wilson interval arithmetic. The export is tenant-sensitive and its digest does not authenticate the issuer. Frozen cohort eligibility does not establish origin truth or data rights; production and held-out gates remain false.

The **Evidence origin and rights-scope mappings** register is the tenant-scoped Data Steward handoff. The OIDC role `aetherstack:trial:data-steward` can map an exact source reference and SHA-256 to `synthetic`, `public`, or `operator_supplied`, record a bounded rights conclusion and review scope, attach SHA-256-pinned approval evidence, and set an expiry. Revoke the same source mapping when its bytes, approval, scope, or basis is no longer valid. A source or approval hash mismatch and an expired/invalid frozen protocol make an active entry non-current; revocation remains append-only. These are accountable operator statements whose claims still require organizational/legal acceptance. `data_rights_verified`, production access, and held-out authorization remain false regardless of the mapping.

## Key custody and rotation handoff

Create an operator-owned checklist with `python3 scripts/create_operator_key_custody_handoff.py --handoff-id <change-or-review-id> --output /approved/review/key-custody-handoff.json`. The six controls assign exact evidence responsibilities to the Organization Key Custodian, Trust Policy Approver, Independent Pin Witness, and Audit Recovery Custodian. They request current and successor signer provenance, exact current policy bytes and pin approval, rollover review and independent pin witness, old-key revocation and validity review, plus encrypted recovery-recipient coverage and a successful restore-drill receipt. Complete each `provided` reference and SHA-256 only after placing the supporting artifact under a controlled evidence root, then run `python3 scripts/verify_operator_key_custody_handoff.py /approved/review/key-custody-handoff.json --evidence-root /approved/review/key-custody-evidence`.

The verifier checks the fixed role-to-control mapping, required evidence list, safe relative references, and exact file digests. `evidence_inventory_complete` means only that every listed file matches its submitted digest. It does not authenticate the actor or source, establish physical custody, approve the proposed pin, or perform runtime authorization. This handoff intentionally keeps `production_key_custody_ready` and `production_access_granted` false even when the digest inventory is complete; independently authenticated external approval and production gate review remain necessary. The generated starter handoff contains no operator evidence and therefore reports all six controls missing.

When the handoff references the current policy, proposed successor policy, and signed rotation receipt under the current-policy, successor-signer, and rotation-approval controls, authenticate that approval with `python3 scripts/verify_operator_key_custody_pin_approval.py /approved/review/key-custody-handoff.json --evidence-root /approved/review/key-custody-evidence --receipt pin-approval-receipt.json --signature pin-approval-receipt.signature.json --approver-public-key trust-approver-public.pem --current-policy current-trust-manifest.json --current-policy-sha256 <independently-pinned-current-policy-sha256> --proposed-policy proposed-trust-manifest.json --rollover-packet rollover-packet.json`. This calls the external-governance receipt verifier, checks that the receipt signer is authorized by the exact current policy pin, and binds the approval to the exact proposed policy and rollover packet. The report identifies the authenticated approval statement and approver; it does not activate the proposed manifest or prove custody/recovery controls. A wrong policy pin or a mismatch with any referenced handoff digest fails closed. Keep the returned readiness and access fields false until the separately accountable production gates are reviewed.

## Signed key-custody and recovery-drill attestations

The external Key Custodian and Audit Recovery Custodian issue detached signed statements using [`operator-key-custody-attestation-v1.schema.json`](schemas/operator-key-custody-attestation-v1.schema.json) and [`recovery-recipient-restore-drill-receipt-v1.schema.json`](schemas/recovery-recipient-restore-drill-receipt-v1.schema.json). Each signing key must be authorized for its exact artifact kind in the independently pinned signer trust manifest. The key-custody receipt binds the signer statement to the exact subject public-key bytes and fingerprint, key owner, provenance method, scope, access review, and validity end. The restore receipt binds the signed drill claim to the exact encrypted package digest, a recipient key ID present in that package, and checkpoint/registry digests.

Verify a custody receipt with `python3 scripts/verify_external_governance_receipt.py /approved/review/key-custody-receipt.json --signature /approved/review/key-custody-receipt.signature.json --public-key /approved/keys/independent-attestor.pem --trust-manifest /approved/trust/key-custody-policy.json --trust-manifest-sha256 <independently-pinned-policy-sha256> --subject-public-key /approved/keys/successor-recipient-public.pem`. Verify a recovery drill receipt with the same command and `--encrypted-package /approved/recovery/recovery-package.enc`. To check both against the key-custody handoff at once, use `scripts/verify_operator_key_custody_attestations.py` with the handoff's evidence root, both receipt/signature/signer-key/policy inputs and pins, the exact attested key and encrypted package paths, and the control ID `successor_signer_provenance` or `current_signer_provenance`. It fails if those paths do not match the handoff references or if either signature/pin/package binding fails. `scripts/index_external_governance_receipt.py` can append each successfully verified receipt to the unified governance event stream.

These signatures authenticate the named signer's statements against the pinned policy. A signer identity's organizational role still depends on the organization's independently maintained identity-to-role mapping. The verifier does not observe HSM/KMS state or the restore operation, and explicitly reports those claims as not independently observed. A valid receipt never activates the trust manifest or grants production access; key custody readiness and production access remain false.

## Review signer rotation lifecycle across generations

Use `python3 scripts/review_signer_rotation_lifecycle.py --generation /approved/trust/policy-v1.json <pin-v1> --generation /approved/trust/policy-v2.json <pin-v2> --generation /approved/trust/policy-v3.json <pin-v3>` to compare exact manifest generations. Add `--custody-attestation <receipt> <signature> <signer-public-key> <signer-policy> <signer-policy-pin> <subject-public-key>` for each signed custody statement and `--restore-drill <receipt> <signature> <custodian-public-key> <custodian-policy> <custodian-policy-pin> <encrypted-package>` for each signed recovery drill. The report classifies keys as current, successor, revoked, expired, removed, or external recovery recipient, and separately marks custody-attested and recovery-covered keys. Add `--executor-rotation-trial /approved/trial/trial-input-manifest.json /approved/trial/pinned-sources` for each approved executor-key transition. The command reruns trial-input preflight, verifies the dual-control proof, requires the proof’s exact trust-manifest digest among the reviewed generations, and checks the previous key disposition against that policy. Multiple approvals must form one predecessor-to-successor chain. Rotation approval entries are retained unchanged in successive lifecycle snapshots; removals or edits are rejected. This confirms signatures under the supplied trust policy; it does not establish that policy’s independent origin or that a candidate was activated. `rotation_approval_authenticated` and production access/readiness stay false.

For detached feedback-anchor custodians, use `python3 scripts/review_feedback_anchor_transition_chain.py --transition <receipt-1> <previous-anchor-1> <previous-pem-1> <previous-pem-sha256-1> <successor-pem-1> <successor-pem-sha256-1> <reviewer-pem-1> <reviewer-pem-sha256-1> <transition-sha256-1> [--transition ...]`. Repeat entries in anchor sequence order for every key change. For each entry, obtain the transition digest and all public-key file hashes independently of the files being reviewed. The read-only report verifies each three-signature receipt against its signed previous anchor and checks that the next entry starts from the prior successor's signed anchor. It rejects duplicate transitions and successor-anchor forks. It does not verify a reviewer's real identity or independence, prove activation, change authorization, or grant production access.


## Publish and compare lifecycle review snapshots

To retain a new lifecycle review, add `--output /approved/review/signer-lifecycle-v3.json` to the lifecycle CLI. To record its changes from the last reviewed snapshot, also supply `--previous-review /approved/review/signer-lifecycle-v2.json`. Publication is atomic, mode 0600, and no-overwrite; each new file carries a canonical `snapshot_sha256` and the previous snapshot digest. Verify an archived file with `python3 scripts/verify_signer_rotation_lifecycle_snapshot.py /approved/review/signer-lifecycle-v3.json`. The comparison reports added or removed manifest generations, signer keys and changed lifecycle fields, and always requires human review. It cannot prove who published or independently approved a snapshot: retain it in the organization's separately controlled archive and record any reviewer decision against its exact digest. Policy activation and production access remain false.

## Acknowledge a lifecycle review without activating policy

The independent reviewer first publishes the lifecycle snapshot to the controlled review archive. Create an acknowledgement bound to that exact file and to the reviewer's independently governed trust-policy pin. New acknowledgements expire within 90 days and carry a review sequence, an `accept` or `revoke` decision, and the digest they supersede:

```sh
python3 scripts/create_signer_rotation_review_acknowledgement.py /approved/review/signer-lifecycle-v3.json \
  --receipt-id rotation-review-2026-12-001 \
  --approver-id 'Named Trust Reviewer' \
  --disposition changes_requested \
  --decision accept \
  --sequence 1 \
  --expires-at '<UTC timestamp within 90 days>' \
  --rationale 'Record the concrete follow-up or review outcome.' \
  --trust-manifest-sha256 <independently-pinned-reviewer-policy-sha256> \
  --output /approved/review/signer-lifecycle-v3.acknowledgement.json
python3 scripts/sign_signer_rotation_review_acknowledgement.py /approved/review/signer-lifecycle-v3.acknowledgement.json \
  --private-key /secure/approver/signing-key.pem \
  --output /approved/review/signer-lifecycle-v3.acknowledgement.signature.json
```

The reviewer trust manifest must authorize `signer_rotation_review_acknowledgement`; its exact bytes still need an independent pin. Verify the signature, approver identity, policy pin and exact current/previous snapshot digests with `python3 scripts/verify_external_governance_receipt.py /approved/review/signer-lifecycle-v3.acknowledgement.json --signature /approved/review/signer-lifecycle-v3.acknowledgement.signature.json --public-key /approved/keys/trust-reviewer-public.pem --trust-manifest /approved/trust/reviewer-policy.json --trust-manifest-sha256 <independently-pinned-reviewer-policy-sha256> --lifecycle-snapshot /approved/review/signer-lifecycle-v3.json`. Append the verified statement using `scripts/index_external_governance_receipt.py` with the same signature, key, trust-manifest, pin, and lifecycle-snapshot arguments. Renewal or revocation uses the next `--sequence`, the current head digest in `--supersedes-receipt-sha256`, a new receipt ID, and an exact snapshot digest. Indexing rejects stale predecessors and forks. The reconciliation report exposes `current_acknowledgement_status` as `accepted_current`, `revoked`, `expired`, `stale_snapshot`, or `latest_proof_unavailable`; only a verified, unexpired `accept` decision for the exact latest snapshot counts as current. Receipt creation and signing produce mode-0600 no-overwrite files. The acknowledgement is a signed audit statement only: it cannot activate a manifest, establish production readiness, or grant access.

## Reconcile lifecycle acknowledgements to the latest snapshot

Run `python3 scripts/reconcile_signer_rotation_review_acknowledgements.py /approved/review/signer-lifecycle-v4.json /approved/audit/governance-events.jsonl` and repeat `--acknowledgement <receipt> <signature> <approver-public-key> <reviewer-policy> <independently-pinned-policy-sha256> <snapshot-bound-by-receipt>` for each indexed lifecycle acknowledgement whose signed artifacts and source snapshot are available. The tool validates the complete JSONL hash chain, verifies each supplied receipt against its pinned reviewer policy and exact source snapshot, then confirms it matches the indexed event. It reports the most recent verified acknowledgement for the current snapshot, all verified older acknowledgements as stale, and indexed acknowledgements without supplied proofs separately. Missing proof never counts as current approval; an unindexed receipt is rejected. The report is read-only, carries the latest snapshot and governance-index digests, and cannot activate policy or change access.

### Publish the lifecycle review to the Workbench

For a team-mode Workbench, set `AETHERSTACK_OPERATOR_GOVERNANCE_ROOT` to a protected local directory mounted read-only into the API. Under that directory, create a tenant folder named as the lowercase SHA-256 hex digest of the exact authenticated tenant ID. Put the latest snapshot, complete governance JSONL index, and every available acknowledgement proof and bound snapshot below that folder. Add a `view-index.json` with schema `aetherstack.signer-rotation-workbench-bundle/1`, relative paths `snapshot` and `governance_index`, plus an `acknowledgements` array. Each acknowledgement entry names relative `receipt`, `signature`, `public_key`, `trust_manifest`, `trust_manifest_sha256`, and `bound_snapshot` paths. Optionally add `feedback_anchor_transitions`; each entry contains relative paths `receipt`, `previous_anchor`, `previous_public_key`, `successor_public_key`, and `reviewer_public_key`, plus their three independent PEM-file SHA-256 pins and `expected_transition_sha256`. The API recomputes the signature and predecessor/successor continuity checks on every request. Paths must remain inside the tenant folder; symlinks are rejected. Map `aetherstack:governance:reviewer` only to authorized lifecycle reviewers. A missing tenant folder produces an explicit unavailable result; an invalid configured bundle fails closed with 503. The Workbench shows only recomputed review and lifecycle fields. It is read-only and does not activate a policy, grant runtime access, or establish production readiness. Do not populate it with synthetic fixtures in an operator deployment.

Use `scripts/publish_signer_rotation_workbench_bundle.py` to build and preflight this directory from the exact approved artifacts. Repeat `--acknowledgement` once for **every** lifecycle acknowledgement event in the governance index, with arguments `<receipt> <signature> <public-key> <trust-manifest> <independently-pinned-trust-manifest-sha256> <bound-snapshot>`. For example:

```sh
python3 scripts/publish_signer_rotation_workbench_bundle.py \
  --tenant-id "$WORKBENCH_TENANT_ID" \
  --snapshot /approved/review/signer-lifecycle-v4.json \
  --governance-index /approved/audit/governance-events.jsonl \
  --acknowledgement /approved/review/signer-lifecycle-v3.acknowledgement.json /approved/review/signer-lifecycle-v3.acknowledgement.signature.json /approved/keys/trust-reviewer-public.pem /approved/trust/reviewer-policy.json <reviewer-policy-sha256> /approved/review/signer-lifecycle-v3.json \
  --acknowledgement /approved/review/signer-lifecycle-v4.acknowledgement.json /approved/review/signer-lifecycle-v4.acknowledgement.signature.json /approved/keys/trust-reviewer-public.pem /approved/trust/reviewer-policy.json <reviewer-policy-sha256> /approved/review/signer-lifecycle-v4.json \
  --output-root "$AETHERSTACK_OPERATOR_GOVERNANCE_ROOT"
```

The publisher uses bounded no-follow reads, verifies the snapshot, full event chain, and every supplied receipt against an independent trust pin, then checks that supplied verified proof count equals the indexed lifecycle acknowledgement count. Missing, unindexed, invalid, or extra proofs fail before the tenant directory is exposed. For each feedback-anchor transition, pass `--feedback-anchor-transition <receipt> <previous-anchor> <previous-pem> <previous-pem-sha256> <successor-pem> <successor-pem-sha256> <reviewer-pem> <reviewer-pem-sha256> <transition-sha256>`; repeat the option in sequence order. The publisher stages the exact source bytes, re-verifies the full transition chain, and adds a transition-reviewer confirmation item to the checklist. The runtime mount verifier recomputes that chain and checks the checklist count against it. It creates a new lowercase tenant-hash directory with mode-0700 directories and mode-0600 artifacts, refuses overwrite, and includes an operator checklist for identity mapping, custody, tenant isolation, audit, deployment, and recovery reviews. It does not accept private-key arguments and leaves all activation, access, authorization, and readiness fields false. Copying/mounting the completed directory into the API's configured root is a separate deployment action; mount it read-only and follow the environment's change-control process. A successful local preflight is mechanics evidence only.

After deployment, run `scripts/verify_signer_rotation_workbench_mount.py` inside the Workbench API container (or the exact service runtime mount namespace), using the same exact tenant ID claim and the configured mount root:

```sh
python3 scripts/verify_signer_rotation_workbench_mount.py \
  --root "$AETHERSTACK_OPERATOR_GOVERNANCE_ROOT" \
  --tenant-id "$WORKBENCH_TENANT_ID" > /approved/audit/governance-mount-preflight.json
```

The verifier checks the active mount's per-mount `ro` option and the kernel read-only filesystem flag without attempting any writes. It validates the bundle index, checklist, path containment, permissions, full event chain, snapshot and acknowledgement proofs, rejects any symlink or unreferenced file, and emits each included relative path, SHA-256 digest, byte count, and mode together with the snapshot and index digests. The report is unsigned diagnostic output: keep it with deployment records and obtain the platform/security owner's separate review. A successful check establishes only that this verifier observed the bundle mounted read-only in its own namespace; it does not prove role mapping, independent deployment approval, real key custody, access authorization, or production readiness. If the service runs under a different UID, configure ownership/ACLs as part of deployment review while preserving private access to the bundle.

### Assemble the release handoff for the deployment reviewer

Resolve the deployment Compose configuration and build/publish the Workbench API under an immutable registry digest. Then assemble the image, mount declaration and exact runtime verification report into a new mode-0600 handoff packet:

```sh
docker compose config --format json > /approved/release/compose-config.json
python3 scripts/create_signer_rotation_deployment_handoff.py \
  --compose-config-json /approved/release/compose-config.json \
  --runtime-verification /approved/audit/governance-mount-preflight.json \
  --tenant-id "$WORKBENCH_TENANT_ID" \
  --environment-scope "production cluster=prod-west config=sha256:<approved-config-digest>" \
  --output /approved/release/deployment-handoff.json
```

The tool requires the Workbench API image to use `name@sha256:<digest>`, requires the resolved Compose configuration to declare exactly one matching read-only bind mount, and checks the runtime report's tenant namespace, read-only observation, snapshot/index digests and file manifest. The packet carries hashes of the exact resolved config and runtime report, embeds the full runtime verification report, and records the image reference, mount source/target, tenant namespace, lifecycle snapshot/index and verified file digests. It always sets `release_eligible: false` and records deployment acceptance as pending for `aetherstack:gate:deployment`; this local packet is not a signature or approval. Preserve the packet and its SHA-256 in the deployment review. The Platform Security Owner must inspect the exact target environment, monitoring, rollback and mount report, then record satisfied or accepted-exception status in the tenant Workbench deployment gate with the packet reference and digest. An accepted gate is still an attributable operator statement; the deployment pipeline must retain its own independent approval and release controls.

Before the external release controller evaluates approval, fetch `GET /api/v1/production-gates` over authenticated TLS using the same tenant identity and save the response without editing it. Fetch it immediately before verification; exports older than five minutes or timestamped in the future fail. Then run `scripts/verify_signer_rotation_deployment_gate.py --handoff /approved/release/deployment-handoff.json --gate-export /approved/release/production-gates.json --tenant-id "$WORKBENCH_TENANT_ID" --output /approved/release/deployment-gate-verification.json`. This verifier requires the tenant namespace, stored gate-specific role, exact packet digest, exact environment scope, named actor, rationale, and unexpired satisfied/accepted-exception status to match. New API gate events retain the role that was enforced at write time; older gate events without that role fail this verifier. The output records hashes of both input files and always leaves `external_release_authorized` false. It is a consistency check over the authenticated API export, not a cryptographic signature or independent deployment approval; the external controller must make and retain its own decision.

For a direct release-controller evaluation, inject a short-lived bearer token with `aetherstack:read` through the controller's secret manager as `AETHERSTACK_RELEASE_CONTROLLER_BEARER_TOKEN`, then run:

```sh
python3 scripts/evaluate_signer_rotation_release_candidate.py \
  --handoff /approved/release/deployment-handoff.json \
  --api-url "https://workbench.example" \
  --tenant-id "$WORKBENCH_TENANT_ID" \
  --output /approved/release/candidate-evaluation.json
```

The adapter makes a direct TLS-validated GET with redirects disabled, reads the current gate state, and requires the deployment gate to bind the exact handoff digest. Identity, tenant isolation, audit retention, deployment, and recovery gates must each have a current role-attributed review for the exact same environment scope. It denies missing, stale, expired, mismatched, or unverified records. `candidate_decision: allow` means the prerequisites match and may be evaluated by the external controller; it never means deploy now. Accepted exceptions are listed for that controller's policy. Every report keeps `external_release_authorized`, `deployment_triggered`, production access, and production readiness false. Supply `--signing-key /secure/evaluator-ed25519.pem`; its public key PEM digest must be pinned in `candidate_evaluator_public_key_sha256` in the independently controlled controller policy. The mode-0600 report is no-overwrite; exit code 3 means deny, and 2 means the report could not be written. Network tests use synthetic responses; no production token or external deployment system was exercised here. The signature proves which evaluator key signed these report bytes; it does not establish that the gate assertions are true, that Workbench signed the export, or that the evaluator host is independently trusted.

### Signer rotation release controller prototype

#### Read-only controller fetch identity

Issue the controller a distinct OIDC token whose `iss` and `aud` exactly match the Workbench's `AETHERSTACK_OIDC_ISSUER` and `AETHERSTACK_OIDC_AUDIENCE`. Its signed `tenant_id` must equal the exact `--tenant-id`; its roles claim needs `aetherstack:read` for the GET route. Do not grant `aetherstack:write`, `aetherstack:admin`, or any gate-review role to this fetch identity. The API verifier rejects tokens with a lifetime over 15 minutes; set the issuer's controller token TTL to five minutes or less and keep the bearer in the controller secret manager. The Workbench caches its JWKS set for 60 seconds, so removal of a signing key may take up to one minute to reject cached-key tokens; disable the controller subject/client at the issuer for urgent revocation and rotate/remove the key as a second action. Every `/production-gates` read appends a tenant- and subject-attributed `production_gate.export_read` event to Workbench's hash-linked audit chain without recording the bearer token. Operators must export/checkpoint that chain using the existing audit-retention process. These are local mechanics; the responsible identity administrator still needs to attest issuer, audience, client, TTL, role assignment, and revocation procedure before the identity is accepted for production.

Create an identity-owner acceptance from the exact configuration and revocation procedure: `python3 scripts/controller_fetch_identity_acceptance.py create --receipt-id <id> --environment-id <environment> --reviewer-id <identity-owner> --issuer <https-issuer> --jwks-url <https-jwks-url> --audience <workbench-audience> --service-subject <oidc-sub> --tenant-namespace <sha256-of-tenant-id> --revocation-runbook-version <version> --revocation-runbook <runbook-file> --trust-manifest-sha256 <independently-pinned-trust-manifest-digest> --expires-at <utc-time-within-90-days> --rationale <review-summary> --output <receipt.json>`. The schema fixes roles to `aetherstack:read` and max token lifetime to 300 seconds. Sign with the identity owner's Ed25519 key and verify using `scripts/verify_controller_fetch_identity_acceptance.py`, supplying the receipt, signature, public key, trust manifest and its independent digest, the same runbook/version, issuer, JWKS URL, audience, service subject, environment ID, and `--tenant-id`. The verifier hashes the tenant ID into the receipt's tenant namespace and hashes the exact runbook bytes. Its `controller_fetch_identity_accepted` result means only that the signed configuration review is current and matches those supplied values; production access and deployment remain false. A changed service identity or revocation procedure requires a successor receipt and new review.

The repository now includes `scripts/signer_rotation_controller.py` as a local governance-mechanics prototype. The controller policy v2 pins the evaluator public PEM digest in `candidate_evaluator_public_key_sha256` as well as setting maximum candidate age, intent TTL, and whether listed accepted exceptions can be allowed. Candidate reports use evaluation schema v2; unsigned v1 reports are rejected. Pass that evaluator public key with `--evaluator-public-key` to both `create` and `consume`; separately pin the exact policy bytes with `--policy-sha256`. Both commands also require the exact handoff, Workbench API URL, tenant ID, and a short-lived bearer token in the configured environment variable. The controller itself fetches the tenant-scoped gate endpoint over validated HTTPS on both intent creation and consumption, recomputes all gate checks, and rejects any report whose contents differ from that live recomputation. It also verifies the candidate Ed25519 signature, full five-gate summaries, common review scope, evidence expiry, and provenance. Keep evaluator signing keys, controller signing keys, and Workbench API credentials separate. For planned key rotation, publish a reviewed new controller policy with the successor evaluator PEM digest and policy version, then issue reports signed by that key; old policy bytes remain independently identifiable. A valid signature authenticates only the key over report bytes; Workbench still returns an unsigned JSON export and reports that evidence bytes are not independently verified. The consumer records a one-time intent only. It never calls a deployment system and always reports `external_release_authorized:false` and `deployment_triggered:false`. The local ledger is not a durable external audit service and the test keys are synthetic; configure external identity, retention, recovery and deployment controls with responsible operators before any real release integration.

To audit a locally consumed signer-rotation intent ledger without consuming anything, run `python scripts/signer_rotation_controller.py verify-ledger /secure/path/intent-ledger.jsonl`. The offline verifier checks the private regular-file mode, every entry's exact fields, strict sequence numbers, unique intent IDs, timestamps, and the complete hash chain. A passing result is a local integrity check only; an owner able to replace the whole ledger can recompute its unkeyed chain. Retain an independently signed checkpoint in the operator-selected external audit system before treating the history as durable evidence.

#### Controller acceptance is required for every intent

Controller `create` and `consume` require the signed identity-acceptance receipt, signature, reviewer public key, trust manifest and independent trust-manifest digest, exact revocation-runbook bytes/version, environment ID, issuer, JWKS URL, audience, service subject, and tenant ID. The controller reruns the acceptance verifier at each transition, binds the receipt digest and service subject into decision schema v2, and compares the live GET's authenticated subject, tenant namespace, issuer, audience, exact role list, and token lifetime to that accepted receipt. A missing, stale, revoked, re-scoped, or mismatched receipt blocks intent creation and consumption. The Workbench API returns those validated request identity attributes for this comparison and records the read in its audit chain. `scripts/summarize_operator_trial_status.py` exposes `governance_gates.controller_fetch_identity_acceptance`; it remains `not_provided` unless the signed receipt and every matching identity/runbook input are supplied and verified. The resulting verified status only means this read-only identity was reviewed; it grants no production permission and does not authorize deployment.

### Signed intent-ledger checkpoints

Create a ledger snapshot with a separate Ed25519 audit key: `python scripts/signer_rotation_controller.py checkpoint-ledger /secure/path/intent-ledger.jsonl --custodian-id <custodian> --private-key /secure/audit-private.pem --output /secure/out/intent-ledger-checkpoint.json`. Keep this key separate from the controller decision key. The checkpoint binds the exact ledger prefix digest, verified entry count and tail hash, and includes a signature. Verify it with `python scripts/signer_rotation_controller.py verify-checkpoint /secure/out/intent-ledger-checkpoint.json --ledger /secure/path/intent-ledger.jsonl --public-key /secure/audit-public.pem --public-key-sha256 <independently-pinned-PEM-SHA256>`. Later valid appends are allowed and reported; truncation, a rewritten prefix, or a forked chain fails. Store the signed checkpoint and its verified digest in an independently administered audit system. Local verification confirms signature and prefix correspondence only; it does not prove who controlled the signing key or that an external system retained the checkpoint.

### Provider-neutral retention attestation contract

After a retention service returns its receipt and an operator retrieves the stored checkpoint, a distinct custodian can bind those exact bytes into an attestation with `scripts/external_audit_retention.py attest`. Supply the source signed checkpoint, byte-for-byte retrieved checkpoint, raw provider receipt evidence, normalized provider-signed readback observation (`--provider-observation`), exact PEM-byte pins for the checkpoint signer and provider receipt signer (`--checkpoint-public-key` and `--provider-public-key` plus their SHA-256 values), provider and external receipt IDs, custodian ID, non-secret retrieval reference, retrieval timestamp, retention expiry, and a separate custodian signing key. The normalized receipt uses a domain-separated Ed25519 signature; the provider public key must match the exact PEM-byte digest in the reviewed intake. The attestation's exact schema is `vision/schemas/external-audit-retention-attestation-v1.schema.json`. Verify the attestation with `scripts/external_audit_retention.py verify`, passing both checkpoint copies, receipt evidence, the same normalized observation, and the same checkpoint, provider, and custodian public-key pins. Verification checks the provider signature, its key ID, and that provider ID, receipt ID, checkpoint digest and bytes, object identity, retrieval reference, retrieval timestamp, and retention expiry agree across the normalized observation and custodian-signed statement. It binds the raw provider receipt evidence and normalized observation bytes to the custodian signature. This generic contract does not call a provider API or validate a provider's native receipt semantics, authenticate its transport or identity, verify custodian key custody unless the optional custody proof is supplied, or prove future retention. Keep the provider account/service choice, key pins, raw provider receipt, normalized observation, retrieved bytes, and verified attestation together in the operator-controlled audit store; continue to leave production gates closed until independent review.

To bind the custodian signing key to an attributed operator key owner, pass all five optional `verify` inputs: `--custody-receipt`, `--custody-signature`, `--custody-signer-public-key`, `--custody-trust-manifest`, and `--custody-trust-manifest-sha256`. The existing custody verifier requires an independent trust-manifest signer, exact subject public-key bytes, an unexpired custody statement, and a key owner matching the retention attestation's custodian ID. This authenticates an organizational custody statement, not physical key custody, the provider's identity, or the truth of the provider-retention claim. Without these proofs, the report states `custodian_key_owner_independently_pinned:false`.

### Read-only provider adapter boundary

`services/audit_retention/provider_adapter.py` defines the minimal adapter protocol: look up one exact external receipt ID and retrieve the checkpoint bytes for one exact object identity. The observer first verifies the exact checkpoint artifact's Ed25519 signature and signed prefix against the current valid ledger using the supplied pinned public key; only then does it call the provider adapter. The generic normalized receipt signature verifier checks Ed25519 under a domain-separated message and requires the exact PEM bytes to match the reviewed intake's signer-key digest. Implementations must still be read-only and perform provider-specific TLS/workload authentication and native receipt validation in the adapter. The normalized observation binds provider ID, receipt ID, object identity, signed checkpoint digest and artifact digest, retention expiry, observation time, and retrieval reference. The generic contract checks intake completeness, response freshness, minimum retention, and exact checkpoint readback bytes. `SyntheticRetentionProvider` is an in-memory test double only. Its passing observation reports matching mechanics while provider identity, transport authentication, external retention, the audit gate, production access, and deployment all stay false. Do not connect real provider credentials until the intake is reviewed and a provider adapter's native API and receipt verification are implemented and assessed.

### Selecting an external audit-retention provider

Start from `vision/templates/external-audit-provider-intake-v1.json`, fill it with the service, account, endpoint, identity method, receipt signature/pin source, authenticated readback method, retention/deletion controls, recovery objective and drill evidence, and named owners. Set `status` to `operator_reviewed` only after the responsible security and identity reviewers record their decision reference and IDs. Keep credential values out of the file: `credential_reference` must point to a workload identity, managed secret, KMS, or certificate reference. The strict schema rejects extra fields, and the preflight rejects credential-bearing endpoint URLs and requires distinct service/audit and service/security owners.

Run `python scripts/check_external_audit_provider_intake.py vision/templates/external-audit-provider-intake-v1.json`. Exit 0 means the intake fields are structurally complete; exit 3 means operator choices or evidence references are still missing; exit 2 means the input could not be read. Even a complete report keeps provider identity, external retention, the audit-retention gate, production access, and deployment false. It is an implementation specification and operator selection record, not a provider verification or approval.

### Provider-specific adapter acceptance

Before implementing a provider-specific adapter, copy `vision/templates/external-audit-provider-adapter-acceptance-v1.json` and bind it to the exact reviewed intake bytes with `intake_sha256`. Capture the API version and documentation digest; document TLS certificate validation, workload identity or mTLS audience and read role; map and verify the provider's native receipt signature and key rotation/revocation source; enumerate the two allowed GET operations; specify bounded retries and timeouts; and record fail-closed behavior for authorization, not-found, throttling, server errors, timeouts, expired receipts, identity mismatches and digest mismatches. Attach fixture, live identity, failure-matrix and read-only audit evidence references, then obtain distinct service, security, identity and audit owner review.

Check the package with `python scripts/check_external_audit_provider_adapter_acceptance.py CHECKLIST.json --intake REVIEWED-INTAKE.json`. A complete report means only that the submitted review package is structurally complete and bound to the intake. It does not implement an adapter or independently verify its evidence. The checker keeps provider identity, external retention, production access and deployment false. Do not mark `native_signature_verified` true based solely on the generic normalized receipt signature.

The reusable adapter conformance cases live in `app/backend/tests/test_audit_retention_provider_adapter.py`. They exercise exact receipt/object arguments, signed receipt and checkpoint source binding, exact readback bytes, each normalized authorization/not-found/rate-limit/server/timeout failure for both reads, and unexpected exception sanitization. Lookup failures must prevent object retrieval. Adapters should map provider responses to `ProviderAdapterError` with one of the documented safe categories; the observer converts unknown exceptions to stage-specific generic failures. These local synthetic cases do not test a provider's network transport or native API.

`services/audit_retention/registry.py` provides the disabled-by-default integration seam. A caller must explicitly instantiate `ProviderAdapterRegistry(enabled=True, acceptance_sha256=<trusted configured digest>)`, register an adapter against the exact acceptance and intake files, then call `observe` for a signed ledger checkpoint or `observe_feedback_anchor` for a detached feedback anchor. Anchor observations require its independently supplied latest-anchor digest and custodian PEM pin; later sequences also require the signed predecessor, and key changes require the reviewed transition plus previous, successor, and reviewer pins. Before provider I/O, the registry verifies anchor signature and history; it then checks the provider-signed normalized receipt and exact readback bytes. The acceptance digest must come from a reviewed, independently controlled deployment configuration; passing an adapter's own digest back as its pin defeats the binding. Registration and observation recheck the intake binding, verify the provider ID, and reject changed checklist/intake bytes. The normalized receipt signature does not authenticate provider transport or prove native receipt semantics. Even with a valid pin and an adapter claiming `synthetic_evidence:false`, every provider identity, retention, audit, production and deployment gate remains false.

The authenticated feedback-anchor route is `POST /api/v1/provider-audit/feedback-anchor-observation`. It requires OIDC mode, an issuer-backed identity, and the `aetherstack:gate:audit` role. `app/backend/provider_adapter_runtime.py` validates `vision/schemas/provider-feedback-anchor-observer-config-v1.schema.json`; its whole-file SHA-256 must be supplied independently from the deployment's protected configuration. At deployment startup, the integration must construct and register its reviewed adapters, then call `configure_feedback_anchor_observers(app, config_path, independently_pinned_config_sha256, provider_registries)`. The config maps hashed tenant namespaces to one provider and pins the acceptance bytes, custodian public key, latest anchor, and provider receipt key. Private keys and credentials do not belong in this file. Startup remains empty by default; missing config returns 503, and the request cannot supply config, pins, tenant namespace, or adapter objects. The authenticated subject is recorded as the actor label in local observation events. This label still does not make the local hash chain externally durable or administrator-resistant. No provider implementation or deployment config is supplied by this repository, so this route has not enabled live provider access.

Enabling the registry also requires a private `audit_log_path`, `actor_id`, and `configuration_id`. Successful registration writes an `accepted` event before the adapter becomes available. Each enabled observation writes `started` before validation/provider I/O and then `complete` or `failed`; if the start event cannot be appended, the provider is not called. Complete observation events also bind the exact source artifact SHA-256 (checkpoint, export, or feedback anchor). Events never include receipt contents, credentials, response bodies, or raw exception text. Verify the local chain with `python scripts/verify_provider_adapter_audit_log.py /secure/audit/provider-adapter.jsonl`. The verifier detects broken/edited entries, but an administrator able to replace the whole file can recompute this unkeyed chain. Actor/config identifiers are labels, not authenticated identities; the log is not an external sink or durable retention proof. Older entries without the optional source digest remain valid. Keep external audit and production gates false until the responsible operators review independent identity and retention evidence.

### External audit sink write acknowledgement contract

The archive service must be selected and reviewed before implementation. Start from `vision/templates/external-audit-sink-intake-v1.json`, complete the owner, identity, write/idempotency window, receipt, retention/deletion, recovery and review sections, then run `python scripts/check_external_audit_sink_intake.py SINK-INTAKE.json`. Exit 0 means the packet is structurally complete and the required ownership/review fields are present; exit 3 lists missing or inconsistent choices; exit 2 means the input could not be read. The checker also requires the documented idempotency window to cover the recovery RTO. It reports completeness only: it does not verify that the endpoint, owners, identity, receipt key, lock, or recovery drill are real, and it never activates a sink or opens a gate. Keep credential values out of the packet; use an approved workload identity or managed-secret reference.

`services/audit_retention/external_sink.py` defines the integration boundary for an operator-selected archive. Before invoking an adapter, `write_provider_audit_export` verifies the exact signed checkpoint export using the independently pinned checkpoint key. It generates a fresh random write challenge and asks the injected adapter to store those exact bytes. The adapter must return the signed receipt schema at `vision/schemas/external-audit-sink-write-receipt-v1.schema.json`; the verifier checks the sink claim, one-use challenge, export and checkpoint digests, byte-for-byte stored artifact digest, Ed25519 signature under a separately pinned receipt public key, acknowledgement freshness, and minimum claimed retention interval. It then calls the adapter's separate `readback(object_identity)` method and compares the returned bytes exactly with the export. Reusing a prior receipt for a new call fails because the challenge changes. Adapter exceptions are reduced to a fixed error and the receipt contents are not logged. The generic boundary cannot establish that the readback used an independent identity or service path, so `readback_identity_independently_verified` remains false until provider-specific evidence is reviewed.

For operations that must survive a lost network response or process restart, use `prepare_sink_write_intent` and `submit_sink_write_intent` instead of generating a new direct write. The prepare step verifies the export and atomically creates a private intent file containing the exact export and one stable idempotency challenge **before** the adapter is called. If a write may have committed but its response was lost, retry with that same intent: the adapter must deduplicate by challenge and return the same signed receipt. The verified receipt is saved create-only as mode 0600. A repeat after receipt publication refuses to call the sink. A delayed retry may verify a signed but stale acknowledgement; `receipt_acknowledgement_fresh_at_verification` will then be false. `submit_sink_write_intent` requires a configured maximum retry age and refuses network I/O once the intent exceeds that age. Set it no greater than the service's reviewed idempotency window; the intake checker requires that the documented window cover the recovery RTO. This protocol depends on the selected service actually honoring that window. Protect pending intents as audit artifacts and never mint a new intent to resolve an uncertain write until the old challenge's state has been reconciled.

This is a protocol check only. The adapter still needs provider-specific transport authentication, write-once/overwrite behavior, native receipt semantics, object retrieval, retention and deletion controls, and an operator-owned recovery drill. A signed receipt claim alone does not prove those things. No real sink adapter or receipt key is configured in this repository; transport identity, external durability, the audit-retention gate, and production access remain false. Exercise only with synthetic artifacts until the responsible service, security, identity, and audit owners have reviewed the implementation and trust pins.

Create a custodian-signed snapshot bundle with `python scripts/provider_adapter_audit_checkpoint.py export --audit-log /secure/audit/provider-adapter.jsonl --custodian-id <custodian> --private-key /secure/custodian-private.pem --output /secure/out/provider-audit-export.zip`. The bundle contains the exact checkpoint JSON, the exact event-log prefix it signs and a digest manifest. Verify with `python scripts/provider_adapter_audit_checkpoint.py verify /secure/out/provider-audit-export.zip --public-key /secure/custodian-public.pem --public-key-sha256 <exact-PEM-SHA256>`. Extract the checkpoint for the retention statement using `extract-checkpoint` with the same public-key pin.

The read-only audit-export observer verifies the bundle and checkpointed event prefix before provider calls, then checks a provider-signed receipt and exact bundle readback. Its normalized observation binds `checkpoint_sha256` to the signed checkpoint and `stored_artifact_sha256` to the ZIP digest. The existing `scripts/external_audit_retention.py attest` and `verify` flow accepts the extracted checkpoint as `--checkpoint` and the provider-retrieved ZIP as `--retrieved-checkpoint`; it verifies the checkpoint, embedded event prefix, archive digests and byte-bound readback before custodian signing. The ZIP is a portable evidence bundle, not proof that an external service retained it. Provider-native receipt semantics, transport identity, actual retention, external sink and production gates remain independently reviewed and false until responsible operators provide that evidence.

For a recovery drill, export a checkpointed log, copy the signed ZIP and the checkpoint public key/pin to approved recovery storage, and restore into a **new** path after a simulated local loss:

```sh
python scripts/provider_adapter_audit_checkpoint.py restore-log /recovery/provider-audit-export.zip \
  --public-key /approved/keys/audit-checkpoint-custodian.pub \
  --public-key-sha256 "$CHECKPOINT_PUBLIC_KEY_SHA256" \
  --output /secure/audit/provider-adapter.recovered.jsonl
python scripts/verify_provider_adapter_audit_log.py /secure/audit/provider-adapter.recovered.jsonl
```

`restore-log` verifies the complete signed export and creates a mode-0600 file only if the destination does not already exist. It restores exactly the checkpointed prefix; later local events that were not in that export cannot be recovered from it. Compare the checkpoint digest, restored event count, and resulting chain head with the incident record before redirecting any service to the recovered path. This command is local recovery mechanics: it does not establish that recovery storage was independent, durable, complete, or controlled by the named custodian, and all retention/production gates remain false. Never use a stale checkpoint to replace a newer live log.

Run `python scripts/e2e_provider_audit_retention_smoke.py` for a synthetic command-level walk through export, verify, checkpoint extraction, checkpointed-log restoration into a new path, chain re-verification, custodian attestation creation/verification, and rejection of an observation missing its provider signature. It uses temporary Ed25519 keys and files, makes no network calls, and expects every production gate to remain false. The matching test runs this full CLI journey as part of the focused backend suite.

### Assemble a provider-audit operator review packet

Use `vision/templates/provider-audit-operator-review-packet-v1.json` as the inventory shape and keep every referenced artifact under one evidence directory. Fill each `{reference, sha256}` with a safe relative path and the SHA-256 of the exact file bytes. Include the reviewed provider intake and its digest-bound adapter acceptance checklist, signed ZIP export and extracted checkpoint, raw provider receipt evidence and signed normalized observation, exact checkpoint/provider/custodian public-key files, signed retention attestation, and the independent key-custody receipt, signature, signer key, trust manifest and trust-manifest digest. Assign distinct named decision, security, identity, audit-custodian and data-steward reviewers; the first four must match the intake owner map.

Run `python scripts/check_provider_audit_operator_review_packet.py PACKET.json --evidence-root /secure/provider-audit-evidence`. Exit 0 means all declared byte digests, source bindings, signatures, custody proof and retention checks are ready for a human review. Exit 3 means the packet or evidence is incomplete or invalid. The output always leaves `operator_review_completed:false` and `review_status:"pending_operator_review"`; it does not record human approval. Provider-native receipt semantics, authenticated transport/provider identity, external retention truth, data rights, audit-retention readiness, production access and deployment remain false even when preflight passes. Keep credentials out of the packet and artifacts; use an access-controlled evidence directory.

Each of the five assigned reviewers can create a role-specific statement with `python scripts/provider_audit_operator_review.py create PACKET.json --evidence-root /secure/provider-audit-evidence --reviewer-role security_reviewer --reviewer-id "Named Reviewer" --disposition reviewed --rationale "Reviewed the evidence and limits." --trust-manifest-sha256 <independently-pinned-manifest-sha256> --receipt-id <unique-id> --output REVIEW.json`, then sign that receipt with `python scripts/provider_audit_operator_review.py sign REVIEW.json --private-key /secure/reviewer-private.pem --output REVIEW.signature.json`. The trust manifest must map the Ed25519 key to the named reviewer and allow `provider_audit_operator_review_attestation`; obtain its digest through a separately controlled channel. A file and digest supplied by the same reviewer do not independently establish identity.

If a reviewer needs to correct or change a submitted disposition, preserve the original files and create a new receipt for the same packet, role and reviewer, with a new receipt ID and `--supersedes-receipt-sha256 <previous-receipt-sha256>`. Sign and append it using the same flow. The append operation requires the predecessor to be the current indexed receipt for that role, so it rejects missing predecessors, forks and attempts to supersede a receipt twice. Reconciliation reports the current receipt and its predecessor digest, rejects stale receipts as current evidence, and leaves both entries in the index. Never edit an earlier receipt or rewrite the index to “correct” it.

Verify and append each signed role statement to the governance hash chain with `python scripts/index_external_governance_receipt.py REVIEW.json /secure/audit/governance.jsonl --signature REVIEW.signature.json --public-key /secure/reviewer-public.pem --trust-manifest /secure/reviewer-trust.json --trust-manifest-sha256 <independently-pinned-manifest-sha256> --operator-review-packet PACKET.json --operator-review-evidence-root /secure/provider-audit-evidence`. After all five role statements are indexed, reconcile them with `python scripts/reconcile_provider_audit_operator_reviews.py PACKET.json --evidence-root /secure/provider-audit-evidence --index /secure/audit/governance.jsonl --attestation REVIEW-1.json REVIEW-1.signature.json REVIEWER-1.pub REVIEW-1-trust.json PIN-1 ...` and repeat `--attestation` for each reviewer. Only five distinct, authenticated reviewers using five distinct signing keys whose dispositions are all `reviewed` produce `operator_review_completed:true`. This local hash chain detects edits but cannot prevent an administrator from replacing and recomputing the whole file, and it is not external retention. This is an audit record of review, not production approval; all authorization, data-rights, audit-retention and deployment gates remain false.

### Renewing latest-anchor pin provenance

Deployment-owner pin-provenance reviews are signed attestations with a monotonically increasing `sequence` and a `supersedes_attestation_sha256` link. Verify the signed attestation against the deployment trust manifest, then index it in the protected append-only registry:

```sh
python3 scripts/index_deployment_identity_checkpoint_pin_provenance.py \
  /approved/audit/latest-anchor-pin-provenance.jsonl \
  /approved/deployment/latest-anchor-pin-provenance.json \
  --signature /approved/deployment/latest-anchor-pin-provenance.signature.json \
  --public-key /approved/keys/deployment-owner.pem \
  --trust-manifest /approved/trust/deployment.json \
  --trust-manifest-sha256 "$DEPLOYMENT_TRUST_MANIFEST_SHA256" \
  --configuration-signature /approved/deployment/latest-anchor-pin-provenance.configuration-signature.json \
  --configuration-public-key /approved/keys/runtime-config-authority.pem \
  --configuration-trust-manifest /approved/trust/runtime-source-configuration.json \
  --configuration-trust-manifest-sha256 "$RUNTIME_SOURCE_CONFIGURATION_TRUST_MANIFEST_SHA256"
```

A renewal must use the next sequence and name the current attestation digest in `--supersedes-attestation-sha256`; the indexer rejects stale attestations, forks, duplicate IDs, invalid signatures, and trust-pin mismatches. After indexing, create a fresh head pin for the exact registry bytes and current attestation:

```sh
python3 scripts/deployment_identity_checkpoint_pin_provenance_head_pin.py create \
  /approved/audit/latest-anchor-pin-provenance.jsonl \
  --pinned-by 'Platform Runtime Operator' \
  --approval-reference 'change://approved-deployment-change' \
  --valid-for-seconds 86400 \
  --output /approved/runtime/latest-anchor-pin-provenance-head-pin.json
```

Mount both the registry and head-pin source through the deployment's approved protected channel, with the head pin read-only in the runtime, and set `AETHERSTACK_DEPLOYMENT_IDENTITY_CHECKPOINT_PIN_PROVENANCE_HEAD_PIN_FILE` to its absolute path. Pass `--deployment-identity-checkpoint-pin-provenance-registry` and the signed provenance receipt/signature/key/trust-manifest options to `summarize_operator_trial_status.py`. Verification requires the supplied signed attestation to be the registry head and the read-only head pin to match the exact current registry digest and attestation. Updating either requires an explicit operator renewal and repinning. The head-pin origin and deployment trust-manifest origin remain independently unverified until reviewed through a separate responsible channel; this workflow does not grant production access or authorization.

### Runtime source mount checks

The trial status verifier now requires both the provenance JSONL registry and its head-pin file to be regular files reached through absolute, symlink-free paths on read-only mounts. It checks owner and writable permission bits on each file and parent directory, then reports the exact supplied registry path and the observed mountpoints for the registry and head pin. The runtime checks establish that these files were read from read-only mounts in that process's mount namespace; they do not authenticate who configured the mounts or prove that the mounts came from an approved deployment. Keep the corresponding origin fields false until an independent deployment authority verifies that source configuration.

For every initial or renewed pin-provenance attestation, also bind the normalized absolute configuration paths and mountpoints in the signed receipt with `--provenance-registry-path`, `--provenance-registry-mountpoint`, `--provenance-head-pin-path`, and `--provenance-head-pin-mountpoint`. The runtime compares these signed deployment-owner expectations to the exact registry/head-pin paths supplied to the process and the mountpoints observed inside its mount namespace. A mismatch fails closed and the status summary sets `latest_checkpoint_pin_provenance_source_configuration_verified` only after all comparisons pass. This is accountable owner-signed configuration under the configured deployment trust policy; it does not independently authenticate that trust policy or prove who installed the mounts. That authority-origin review remains a separate operator gate.


### Separate source-configuration authority signature

The current deployment-owner provenance receipt must be co-signed by a separate configuration authority. After creating and signing the owner receipt, create the second envelope with `python3 scripts/deployment_identity_checkpoint_pin_provenance.py sign-configuration RECEIPT.json --private-key /approved/keys/runtime-config-authority.pem --output RECEIPT.configuration-signature.json`. Use the `deployment_identity_runtime_source_configuration` artifact kind in a dedicated trust manifest, and provide that manifest through the runtime configuration path. Its exact digest must arrive in the platform-signed OIDC claim `runtime_source_configuration_trust_manifest_sha256`; a command-line hash is not accepted. The configuration authority key ID and owner must differ from the deployment-owner signer. Status requires the co-signature and reports its authority owner, while `latest_checkpoint_pin_provenance_configuration_authority_origin_independently_verified` remains false until the platform issuer, claim provenance, and authority policy source are independently accepted by responsible operators. Renewal follows the current signed owner-attestation sequence and exact receipt digest, so a co-signature for a prior renewal cannot authorize a newer receipt.

For configuration-authority rotation, preserve the prior trust manifest and exact digest. Publish a successor policy with a distinct active key and the prior key marked revoked; run `scripts/review_trust_manifest_lineage.py` with `--generation <path> <sha256>` for both generations. The review report checks the supplied byte pins and flags removed or revoked keys that later reappear, but it does not authenticate who approved either pin. The platform identity owner must update the signed `runtime_source_configuration_trust_manifest_sha256` claim through its controlled issuer process. Then issue a new deployment pin-provenance attestation with the next sequence and prior attestation digest, sign it under the deployment-owner policy, co-sign that exact receipt using `sign-configuration` with the successor configuration key, and append it through the existing pin-provenance indexer. The runtime rejects a revoked configuration key and accepts a current successor key only when its trust-manifest digest matches the verified platform claim. Preserve all generations and receipts; production trust remains closed until operators independently accept the issuer and policy transition.


The append-only pin-provenance registry records the configuration authority key ID, owner, and exact trust-manifest digest for each superseding attestation. Its reconciliation result exposes the current authority and counts policy digest transitions. Thus each renewal makes authority rotation visible alongside the existing owner-attestation predecessor chain; operators still need exact-byte policy-lineage review and independent approval before treating a transition as trusted.

### Issuer and runtime-claim acceptance packet

Before changing any production identity gate, collect the provider's exact OIDC discovery document and JWKS response. Have the platform identity owner review the issuer, `jwks_uri`, audience, signing-key set, workload subject/revision, deployment trust digest, and `runtime_source_configuration_trust_manifest_sha256` mapping. Create a receipt against the exact discovery and JWKS bytes and sign it with a key authorized for `runtime_identity_acceptance` by the deployment trust manifest. The platform issuer then emits the projected short-lived runtime token with `runtime_identity_acceptance_receipt_sha256` set to that exact signed receipt digest. Verify the projected token and the exact signed inputs:

```sh
python3 scripts/verify_runtime_identity_acceptance.py verify \
  --discovery /approved/identity/.well-known-openid-configuration.json \
  --jwks /approved/identity/jwks.json \
  --token /approved/runtime/projected-identity.jwt \
  --receipt /approved/identity/runtime-identity-acceptance.json \
  --signature /approved/identity/runtime-identity-acceptance.signature.json \
  --public-key /approved/keys/platform-identity-owner.pem \
  --trust-manifest /approved/trust/deployment.json \
  --issuer "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_ISSUER" \
  --jwks-url "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_JWKS_URL" \
  --audience "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_AUDIENCE" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID"
```

Create the receipt using the platform's reviewed deployment and configuration policy digests, then sign it with the platform-owner key. For a renewal, set `--sequence` to the next value and `--supersedes-receipt-sha256` to the current indexed receipt digest:

```sh
python3 scripts/verify_runtime_identity_acceptance.py create \
  --acceptance-id runtime-identity-prod-eu-2026-12 \
  --reviewer-id 'Platform Identity Owner' \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --issuer "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_ISSUER" \
  --jwks-url "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_JWKS_URL" \
  --audience "$AETHERSTACK_RUNTIME_WORKLOAD_IDENTITY_AUDIENCE" \
  --discovery /approved/identity/.well-known-openid-configuration.json \
  --jwks /approved/identity/jwks.json \
  --deployment-trust-manifest-sha256 "$DEPLOYMENT_TRUST_MANIFEST_SHA256" \
  --runtime-source-configuration-trust-manifest-sha256 "$RUNTIME_SOURCE_CONFIGURATION_TRUST_MANIFEST_SHA256" \
  --sequence 1 \
  --decision accept --rationale 'Reviewed issuer, key set, and runtime claim source.' \
  --expires-at 2027-01-05T00:00:00Z \
  --output /approved/identity/runtime-identity-acceptance.json
python3 scripts/verify_runtime_identity_acceptance.py sign \
  /approved/identity/runtime-identity-acceptance.json \
  --private-key /approved/keys/platform-identity-owner.pem \
  --output /approved/identity/runtime-identity-acceptance.signature.json
```

The verifier checks the signed review receipt, exact discovery/JWKS digests, discovery issuer/JWKS URI, projected token signature against the pinned JWKS bytes, issuer and audience, and all six required identity/policy claims, including that the platform token carries the exact acceptance receipt digest. The report contains token and source digests and expires with the review receipt. Build it only from approved operator evidence: synthetic tests prove verifier mechanics and must not be used for production acceptance. The report always keeps issuer origin, configuration-authority origin, production access, and authorization-change fields false until separately accepted evidence establishes those facts.


Index each verified acceptance with `python3 scripts/index_runtime_identity_acceptance.py` using the same discovery, JWKS, token, receipt, signature, reviewer key, trust manifest and expected issuer/JWKS/audience/environment inputs accepted by the verifier, plus `--registry /approved/audit/runtime-identity-acceptances.jsonl`. The indexer checks the next sequence and current supersession target; stale receipts and forks fail. When issuing or renewing the deployment identity acknowledgment, pass the current acceptance receipt digest with `--runtime-identity-acceptance-receipt-sha256 "$RUNTIME_IDENTITY_ACCEPTANCE_RECEIPT_SHA256"`. That field is covered by the platform-owner signature, copied into the acknowledgment registry event, and therefore covered by the signed acknowledgment checkpoint prefix.

Include `--runtime-identity-acceptance-registry /approved/audit/runtime-identity-acceptances.jsonl` when running `scripts/summarize_operator_trial_status.py`. The report compares the signed acknowledgment's receipt digest with the current acceptance-registry head for that environment and reports `current` or `stale`, the registry digest/sequence, and both receipt pins. A stale result means the platform token and deployment acknowledgment must be renewed against the current platform-owner acceptance before the checkpoint can describe the active identity configuration. This comparison does not establish independent registry custody or production authorization.

For each identity renewal, append the newly verified acceptance first, then issue a platform token carrying that exact receipt digest, create and verify a deployment acknowledgment for the new token, append the acknowledgment, and sign a successor acknowledgment-registry checkpoint. Run status with both registries and the successor checkpoint plus its predecessor. Mixed generations fail verification: a token carrying the prior acceptance digest does not verify against the successor receipt, and an acknowledgment pinned to the previous receipt no longer matches the acceptance-registry head.

Create an independent signed acceptance-registry checkpoint after indexing each accepted renewal. Use the dedicated wrapper, which checkpoints the full append-only registry bytes and verifies the checkpoint sequence and predecessor link:

```sh
python3 scripts/runtime_identity_acceptance_registry_checkpoint.py create \
  /approved/audit/runtime-identity-acceptances.jsonl 'Independent Registry Custodian' \
  --trust-manifest /approved/trust/registry-checkpoint.json \
  --trust-manifest-sha256 "$REGISTRY_CHECKPOINT_TRUST_SHA256" \
  --output /approved/audit/runtime-identity-acceptances.checkpoint.json
python3 scripts/runtime_identity_acceptance_registry_checkpoint.py sign \
  /approved/audit/runtime-identity-acceptances.checkpoint.json \
  --private-key /approved/keys/registry-custodian.pem \
  --output /approved/audit/runtime-identity-acceptances.checkpoint.signature.json
```

For later checkpoints, include `--previous-checkpoint`, `--previous-signature`, `--previous-public-key`, and `--previous-trust-manifest`; set `--previous-trust-manifest-sha256` if the predecessor used a different trust policy. Verification requires the checkpoint to cover current registry bytes and the acceptance head. Create a seven-day-or-shorter runtime pin only after verifying the signed checkpoint:

```sh
python3 scripts/runtime_identity_acceptance_registry_checkpoint.py pin-create \
  --registry /approved/audit/runtime-identity-acceptances.jsonl \
  --checkpoint /approved/audit/runtime-identity-acceptances.checkpoint.json \
  --signature /approved/audit/runtime-identity-acceptances.checkpoint.signature.json \
  --public-key /approved/keys/registry-custodian.pub \
  --trust-manifest /approved/trust/registry-checkpoint.json \
  --trust-manifest-sha256 "$REGISTRY_CHECKPOINT_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --pinned-by 'Deployment Operator' --approval-reference 'change-1234' \
  --valid-for-seconds 86400 \
  --output /approved/runtime/identity-acceptance-registry.pin.json
```

Mount the pin and registry read-only in the runtime namespace. Supply `--runtime-identity-acceptance-registry`, the `--runtime-identity-acceptance-checkpoint`, `--runtime-identity-acceptance-checkpoint-signature`, `--runtime-identity-acceptance-checkpoint-public-key`, and `--runtime-identity-acceptance-checkpoint-trust-manifest` inputs, plus `--runtime-identity-acceptance-registry-pin`, to `scripts/summarize_operator_trial_status.py`. The status verifier validates the signed checkpoint against the current registry, checks the pin against that checkpoint and the exact current head, and records pin expiry and read-only mount evidence. A pin does not authenticate who provisioned it; independently held checkpoint and policy acceptance are still required.

### Acceptance-registry pin recovery

Recover only from the current signed acceptance-registry checkpoint. A reviewer authorized for `runtime_identity_acceptance_pin_recovery` must be distinct from every indexed acceptance reviewer and the checkpoint owner, and must use a signing key distinct from the checkpoint signer. For a lost pin, omit `--previous-pin`; for an expired pin, supply its exact file with `--previous-pin`. The expired path is checked against the current checkpoint and its recorded expiry. Create and sign the short-lived review receipt under a separate recovery trust manifest:

```sh
python3 scripts/runtime_identity_acceptance_pin_recovery.py create \
  --registry /approved/audit/runtime-identity-acceptances.jsonl \
  --checkpoint /approved/audit/runtime-identity-acceptances.checkpoint.json \
  --signature /approved/audit/runtime-identity-acceptances.checkpoint.signature.json \
  --public-key /approved/keys/registry-custodian.pub \
  --trust-manifest /approved/trust/registry-checkpoint.json \
  --trust-manifest-sha256 "$REGISTRY_CHECKPOINT_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --receipt-id acceptance-pin-recovery-2026-12-06 \
  --reviewer-id 'Recovery Custodian' --reason lost \
  --rationale 'Approved replacement pin after confirming the prior pin is unavailable.' \
  --recovery-trust-manifest-sha256 "$RECOVERY_TRUST_SHA256" \
  --expires-at 2026-12-07T00:00:00Z \
  --output /approved/audit/acceptance-pin-recovery.json
python3 scripts/runtime_identity_acceptance_pin_recovery.py sign \
  /approved/audit/acceptance-pin-recovery.json \
  --private-key /approved/keys/recovery-custodian.pem \
  --output /approved/audit/acceptance-pin-recovery.signature.json
```

Verify the recovery receipt against the current acceptance checkpoint using the `verify` subcommand and its `--recovery-signature`, `--recovery-public-key`, `--recovery-trust-manifest`, and `--recovery-trust-manifest-sha256` inputs. Save the verified report to a private file with `--output`, then pass it as `--recovery-report` when creating the replacement runtime pin. Operator status requires the recovery receipt/signature/public-key/trust-manifest inputs, `--runtime-identity-acceptance-recovery-trust-manifest-sha256`, the recovery registry, and its signed current checkpoint (checkpoint, signature, public key, and trust manifest). It compares the receipt digest to the checkpointed registry head and the pin. A stale, expired, revoked, missing, or uncheckpointed review fails closed. Status reports the recovery reviewer and expiry both from the receipt and the checkpointed head, the head current/expired/revoked state, `lost`/`expired` reason, recovery registry head, checkpoint, and pin expiry. It rejects receipt/head reviewer or expiry mismatches. This recovery review authorizes pin replacement only; it does not restore production access or accept identity, data-rights, audit, deployment, or recovery gates.

Index every verified recovery review through the `index` subcommand; it verifies the receipt signature, trust-manifest pin, acceptance checkpoint binding, expiry, and reviewer separation before append. The registry append API also rejects caller-built dictionaries and accepts only the in-process verified report from the recovery verifier. Each later review must supersede the current review and use a different reviewer identity; a `revoke` decision changes the current registry head to unauthorized:

```sh
python3 scripts/runtime_identity_acceptance_pin_recovery.py index \
  --registry /approved/audit/runtime-identity-acceptances.jsonl \
  --checkpoint /approved/audit/runtime-identity-acceptances.checkpoint.json \
  --signature /approved/audit/runtime-identity-acceptances.checkpoint.signature.json \
  --public-key /approved/keys/registry-custodian.pub \
  --trust-manifest /approved/trust/registry-checkpoint.json \
  --trust-manifest-sha256 "$REGISTRY_CHECKPOINT_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --receipt /approved/audit/acceptance-pin-recovery.json \
  --recovery-signature /approved/audit/acceptance-pin-recovery.signature.json \
  --recovery-public-key /approved/keys/recovery-custodian.pub \
  --recovery-trust-manifest /approved/trust/recovery-custodian.json \
  --recovery-trust-manifest-sha256 "$RECOVERY_TRUST_SHA256" \
  --recovery-registry /approved/audit/acceptance-pin-recovery-reviews.jsonl
```

Checkpoint the recovery registry with `scripts/runtime_identity_acceptance_pin_recovery_registry_checkpoint.py create`, then `sign`, and verify each successor with `verify` plus its predecessor checkpoint inputs. Create the anti-rollback runtime pin only after verifying the current authorized checkpoint:

```sh
python3 scripts/runtime_identity_acceptance_pin_recovery_registry_checkpoint.py pin-create \
  --registry /approved/audit/acceptance-pin-recovery-reviews.jsonl \
  --checkpoint /approved/audit/acceptance-pin-recovery.checkpoint.json \
  --signature /approved/audit/acceptance-pin-recovery.checkpoint.signature.json \
  --public-key /approved/keys/registry-custodian.pub \
  --trust-manifest /approved/trust/registry-checkpoint.json \
  --trust-manifest-sha256 "$REGISTRY_CHECKPOINT_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --pinned-by "Recovery Registry Custodian" \
  --approval-reference "<operator review reference>" \
  --output /run/aetherstack/acceptance-pin-recovery-registry.pin.json
```

Mount the recovery registry, checkpoint, signature, and pin at absolute symlink-free paths on read-only filesystems with safe ownership and permissions. Set `AETHERSTACK_RUNTIME_IDENTITY_ACCEPTANCE_RECOVERY_REGISTRY_PIN_FILE` or pass `--runtime-identity-acceptance-recovery-registry-pin` to operator status. The expiring pin binds the registry digest, checkpoint sequence/digest, and authorized review head; a changed or stale registry requires a newly reviewed checkpoint and pin. Keep the recovery registry, checkpoint, signature, pin, and checkpoint key under separate audit-custodian control. Operator status verifies the signed recovery receipt and pin binding against the current signed recovery-registry checkpoint. It requires the receipt digest to match the registry head, and that head to be an unexpired `authorize` decision; revoked, stale, missing, or uncheckpointed reviews fail closed. This verifies supplied local artifacts only and does not open any production gate.


### Recovery registry pin deployment provenance

The recovery registry runtime pin provenance contract is defined in `scripts/runtime_identity_acceptance_recovery_registry_pin_provenance.py`. It binds the exact runtime pin, registry, checkpoint and signature files and their observed mountpoints to the current OIDC workload/deployment revision and configuration-policy digest. It requires separate deployment-owner and configuration-authority signatures under exact pinned trust manifests. Operator status requires the owner receipt/signature/public-key/trust-manifest inputs and the distinct configuration co-signature/public-key/trust-manifest inputs whenever a recovery pin is supplied. It reports the verified reviewer, expiry, configuration authority owner, and whether each signature matched the current workload and mount evidence. Use the provenance CLI to create the receipt from the verifier-observed runtime pin, sign it under the deployment-owner key, and co-sign it under the separately pinned configuration-authority key:

```sh
python3 scripts/runtime_identity_acceptance_recovery_registry_pin_provenance.py create \
  --registry /run/aetherstack/acceptance-pin-recovery-reviews.jsonl \
  --pin /run/aetherstack/acceptance-pin-recovery-registry.pin.json \
  --checkpoint /run/aetherstack/acceptance-pin-recovery.checkpoint.json \
  --checkpoint-signature /run/aetherstack/acceptance-pin-recovery.checkpoint.signature.json \
  --checkpoint-public-key /approved/keys/recovery-registry-checkpoint.pub \
  --checkpoint-trust-manifest /approved/trust/recovery-registry-checkpoint.json \
  --checkpoint-trust-manifest-sha256 "$RECOVERY_REGISTRY_CHECKPOINT_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --receipt-id "recovery-pin-deployment-review-<change-id>" \
  --reviewer-id "<deployment owner>" --deployment-system "<deployment system>" \
  --output /approved/audit/recovery-registry-pin-provenance.json
python3 scripts/runtime_identity_acceptance_recovery_registry_pin_provenance.py sign \
  /approved/audit/recovery-registry-pin-provenance.json \
  --private-key /approved/keys/deployment-owner.pem \
  --output /approved/audit/recovery-registry-pin-provenance.signature.json
python3 scripts/runtime_identity_acceptance_recovery_registry_pin_provenance.py sign-configuration \
  /approved/audit/recovery-registry-pin-provenance.json \
  --private-key /approved/keys/runtime-configuration-authority.pem \
  --output /approved/audit/recovery-registry-pin-provenance.configuration.signature.json
```

Run `verify` with the same checkpoint/pin inputs plus `--receipt`, `--signature`, `--public-key`, `--trust-manifest`, `--configuration-signature`, `--configuration-public-key`, and `--configuration-trust-manifest`. The CLI obtains the live workload identity from the configured runtime identity provider; it does not take workload or deployment claims as user-supplied values. Operator status accepts the same receipt and signature set.

Provenance reviews are append-only. The first `create` uses sequence 1; each renewal or revocation uses the current index head as its predecessor. Include `--provenance-registry /approved/audit/recovery-registry-pin-provenance.jsonl` and `--decision authorize` (the default) or `--decision revoke` on `create`. Sign both the deployment-owner receipt and its distinct configuration-authority co-signature, then `verify` and `index` the exact signed receipt using the same `--provenance-registry` path. A revocation must be a newly signed successor review; the predecessor receipt is retained for audit. After every indexed change, create and sign a checkpoint with `scripts/runtime_identity_acceptance_recovery_registry_pin_provenance_checkpoint.py`. For the first checkpoint:

```sh
python3 scripts/runtime_identity_acceptance_recovery_registry_pin_provenance_checkpoint.py create \
  /run/aetherstack/recovery-registry-pin-provenance.jsonl "Platform Identity Owner" \
  --trust-manifest /approved/trust/platform-owner.json \
  --trust-manifest-sha256 "$PLATFORM_OWNER_TRUST_SHA256" \
  --output /approved/audit/recovery-registry-pin-provenance.checkpoint.json
python3 scripts/runtime_identity_acceptance_recovery_registry_pin_provenance_checkpoint.py sign \
  /approved/audit/recovery-registry-pin-provenance.checkpoint.json \
  --private-key /approved/keys/platform-owner.pem \
  --output /approved/audit/recovery-registry-pin-provenance.checkpoint.signature.json
```

For each successor, pass the prior checkpoint, signature, public key, and trust manifest to `create` using `--previous-checkpoint`, `--previous-signature`, `--previous-public-key`, and `--previous-trust-manifest`; then sign the new checkpoint. Use `verify` with the same registry, checkpoint, signature, public key, manifest, and exact manifest digest, plus the prior checkpoint inputs for succession verification. Operator status accepts only a nonexpired `authorize` receipt that is the checkpointed current registry head; stale receipts, uncheckpointed changes, and a `revoke` head fail closed. The receipt records the provenance review sequence separately from the recovery registry review sequence it binds.

After signing and verifying the current checkpoint, create a short-lived runtime pin:

```sh
python3 scripts/runtime_identity_acceptance_recovery_registry_pin_provenance_checkpoint.py pin-create \
  --registry /run/aetherstack/recovery-registry-pin-provenance.jsonl \
  --checkpoint /approved/audit/recovery-registry-pin-provenance.checkpoint.json \
  --signature /approved/audit/recovery-registry-pin-provenance.checkpoint.signature.json \
  --public-key /approved/keys/platform-owner.pub \
  --trust-manifest /approved/trust/platform-owner.json \
  --trust-manifest-sha256 "$PLATFORM_OWNER_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --pinned-by "<runtime operator>" --approval-reference "<change reference>" \
  --valid-for-seconds 86400 \
  --output /approved/audit/recovery-registry-pin-provenance.runtime-pin.json
```

Deploy the registry, checkpoint, signature, and pin at absolute symlink-free paths on read-only mounts with safe ownership and permissions. Configure status with `--runtime-identity-acceptance-recovery-provenance-runtime-pin` pointing to the pin. The pin is bound to the environment, exact registry digest, signed checkpoint sequence/digest, and authorized head receipt. Status checks it alongside the signed checkpoint and fails closed on expiry, mismatch, unsafe paths, or writable mounts. Pin origin remains independently unauthenticated, so this is anti-rollback evidence under the locally supplied mount and custody assumptions, not production authorization.

To check the runtime mount before generating the status report, run `pin-verify` with `--registry`, `--checkpoint`, `--signature`, `--public-key`, `--trust-manifest`, `--trust-manifest-sha256`, `--environment-id`, and `--pin`, using the same mounted files. This command performs the same safe-path, ownership, read-only mount, checkpoint, head, and expiry checks.

These local signatures do not establish independent origin; registry custody, checkpoint key custody, and the actual workload evidence still require responsible operator review. No production trust or authorization decision follows from synthetic signatures.


### Platform-owner evidence packet

Use `scripts/build_platform_owner_evidence_packet.py` to assemble a digest-pinned inventory for the responsible platform owner. The builder records file names, absolute source paths, byte counts, and SHA-256 digests; it does not mark evidence semantically reviewed. Required categories are `issuer_jwks_control`, `runtime_policy_claim_issuance`, `checkpoint_key_custody`, `provenance_registry_custody`, `deployment_mount_observation`, `recovery_procedure_and_drill`, and `signer_lifecycle_review`. For the last category, supply the reconciliation report plus its exact snapshot, governance index, and every indexed acknowledgement proof. Packet creation and verification rerun reconciliation against those inputs and require an `accepted_current` decision for that exact latest snapshot with complete indexed proof coverage. This verifies signatures and digest bindings under the supplied reviewer policies; it does not independently authenticate the policies' origins or replace owner review of the underlying artifacts. The packet records these source paths, so protect it. The signed operator acceptance is separate because placing it inside the packet it signs would create a circular digest.
Use the [platform-owner evidence handoff checklist](PLATFORM-OWNER-EVIDENCE-HANDOFF.md) to assign source evidence to responsible identity, runtime, key-custody, registry, deployment, recovery, and trust-policy owners before building the packet.

```sh
python3 scripts/build_platform_owner_evidence_packet.py build \
  --packet-id "platform-owner-review-<change-id>" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --prepared-by "<packet preparer>" \
  --evidence issuer_jwks_control=/approved/evidence/identity-provider-control.json \
  --evidence runtime_policy_claim_issuance=/approved/evidence/runtime-policy-claim-issuance.json \
  --evidence checkpoint_key_custody=/approved/evidence/checkpoint-key-custody.json \
  --evidence provenance_registry_custody=/approved/evidence/provenance-registry-custody.json \
  --evidence deployment_mount_observation=/approved/evidence/deployment-mount-observation.json \
  --evidence recovery_procedure_and_drill=/approved/evidence/recovery-drill-report.json \
  --evidence signer_lifecycle_review=/approved/evidence/signer-lifecycle-reconciliation.json \
  --signer-lifecycle-snapshot /approved/trust/signer-lifecycle.snapshot.json \
  --signer-lifecycle-governance-index /approved/audit/signer-lifecycle-governance.jsonl \
  --signer-lifecycle-acknowledgement /approved/audit/lifecycle-review.json /approved/audit/lifecycle-review.signature.json /approved/trust/reviewer-public.pem /approved/trust/reviewer-policy.json <reviewer-policy-sha256> /approved/trust/signer-lifecycle.snapshot.json \
  --output /approved/audit/platform-owner-evidence-packet.json
python3 scripts/build_platform_owner_evidence_packet.py verify \
  /approved/audit/platform-owner-evidence-packet.json
```

Repeat `--signer-lifecycle-acknowledgement` once for every event in the append-only index, including older acknowledgements. The builder hashes the supplied bytes and the verifier re-reads and re-verifies them; a changed index, omitted proof, stale report, or missing source fails closed. Protect the packet because it includes source paths. Use approved attestations or redacted evidence summaries instead of private keys, bearer tokens, or other secrets. A packet with missing categories is `awaiting_evidence`; one with all categories remains `awaiting_operator_review`. A responsible owner must review the source contents and create an acceptance receipt tied to the exact packet digest:

```sh
python3 scripts/platform_owner_evidence_acceptance.py create \
  --packet /approved/audit/platform-owner-evidence-packet.json \
  --acceptance-id "platform-owner-acceptance-<change-id>" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --reviewer-id "<responsible platform owner>" \
  --decision accept --rationale "<review scope and conclusion>" \
  --expires-at "<UTC timestamp within 90 days>" \
  --output /approved/audit/platform-owner-acceptance.json
python3 scripts/platform_owner_evidence_acceptance.py sign \
  /approved/audit/platform-owner-acceptance.json \
  --private-key /approved/keys/platform-owner.pem \
  --output /approved/audit/platform-owner-acceptance.signature.json
python3 scripts/platform_owner_evidence_acceptance.py index \
  --packet /approved/audit/platform-owner-evidence-packet.json \
  --receipt /approved/audit/platform-owner-acceptance.json \
  --signature /approved/audit/platform-owner-acceptance.signature.json \
  --public-key /approved/keys/platform-owner.pub \
  --trust-manifest /approved/trust/platform-owner.json \
  --trust-manifest-sha256 "$PLATFORM_OWNER_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --registry /approved/audit/platform-owner-acceptance.jsonl
```

Renew or revoke with a new signed receipt using the next `--sequence` and the current head's `--supersedes-receipt-sha256`; choose `--decision revoke` to withdraw a prior acceptance. After every indexed change, checkpoint the entire registry with a separate custody key authorized for `decision_review_registry_checkpoint`:

```sh
python3 scripts/platform_owner_evidence_acceptance_checkpoint.py create \
  /approved/audit/platform-owner-acceptance.jsonl "<registry custodian>" \
  --trust-manifest /approved/trust/registry-custodian.json \
  --trust-manifest-sha256 "$REGISTRY_CUSTODIAN_TRUST_SHA256" \
  --output /approved/audit/platform-owner-acceptance.checkpoint.json
python3 scripts/platform_owner_evidence_acceptance_checkpoint.py sign \
  /approved/audit/platform-owner-acceptance.checkpoint.json \
  --private-key /approved/keys/registry-custodian.pem \
  --output /approved/audit/platform-owner-acceptance.checkpoint.signature.json
python3 scripts/platform_owner_evidence_acceptance_checkpoint.py pin-create \
  --registry /run/aetherstack/platform-owner-acceptance.jsonl \
  --checkpoint /approved/audit/platform-owner-acceptance.checkpoint.json \
  --signature /approved/audit/platform-owner-acceptance.checkpoint.signature.json \
  --public-key /approved/keys/registry-custodian.pub \
  --trust-manifest /approved/trust/registry-custodian.json \
  --trust-manifest-sha256 "$REGISTRY_CUSTODIAN_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --pinned-by "<runtime operator>" --approval-reference "<change reference>" \
  --valid-for-seconds 86400 \
  --output /run/aetherstack/platform-owner-acceptance.pin.json
```

For a checkpoint successor, supply the predecessor checkpoint, signature, public key, and trust manifest to `create` with the `--previous-*` options before signing the new checkpoint. The checkpoint custody key must be distinct from the current acceptance review signing key. Mount the registry, checkpoint, signature, and pin through the controlled deployment channel as absolute symlink-free paths on read-only mounts with safe ownership and permissions. Pass `--platform-owner-evidence-acceptance-checkpoint`, `--platform-owner-evidence-acceptance-checkpoint-signature`, `--platform-owner-evidence-acceptance-checkpoint-public-key`, `--platform-owner-evidence-acceptance-checkpoint-trust-manifest`, `--platform-owner-evidence-acceptance-checkpoint-trust-manifest-sha256`, and `--platform-owner-evidence-acceptance-runtime-pin` to operator status alongside the packet, receipt, signature, owner key/trust inputs, and registry. Status reports `accepted_current`, `revoked_current`, or `stale` only after exact checkpoint and pin verification. Checkpoint/runtime-pin origin and owner trust origin remain independently unauthenticated, and every production gate stays false.

### Deployment provenance for the acceptance checkpoint

The deployment custodian can record an expiring signed binding across the exact acceptance registry, checkpoint, checkpoint signature, runtime pin, checkpoint trust-manifest bytes, absolute paths, and observed read-only mountpoints. Use a separate trust manifest for the provenance signer; obtain its exact SHA-256 from the responsible deployment owner’s approved channel. Generate and sign the receipt on the workload host:

```sh
python3 scripts/platform_owner_acceptance_deployment_provenance.py create \
  --reviewer-id "$DEPLOYMENT_CUSTODIAN" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --workload-identity "$WORKLOAD_IDENTITY" \
  --deployment-revision "$DEPLOYMENT_REVISION" \
  --checkpoint-trust-manifest-sha256 "$ACCEPTANCE_CHECKPOINT_TRUST_SHA256" \
  --registry /approved/audit/platform-owner-acceptance.jsonl \
  --checkpoint /approved/audit/platform-owner-acceptance.checkpoint.json \
  --checkpoint-signature /approved/audit/platform-owner-acceptance.checkpoint.signature.json \
  --runtime-pin /approved/audit/platform-owner-acceptance.runtime-pin.json \
  --checkpoint-trust-manifest /approved/trust/acceptance-checkpoint.json \
  --output /approved/audit/platform-owner-acceptance.deployment-provenance.json
python3 scripts/platform_owner_acceptance_deployment_provenance.py sign \
  --receipt /approved/audit/platform-owner-acceptance.deployment-provenance.json \
  --private-key /approved/keys/deployment-custodian.private.pem \
  --output /approved/audit/platform-owner-acceptance.deployment-provenance.signature.json
```

Index each signed receipt only after verifying its source bindings. The first review uses the default sequence 1; each renewal or revocation uses the next sequence and `--supersedes-attestation-sha256` set to the current receipt digest. Use `--decision revoke` to withdraw a prior authorization. The `index` command requires the exact source paths, workload/revision, checkpoint trust digest, and the separate custodian trust manifest just like `verify`; it refuses a fork or stale predecessor. After indexing, mount the append-only provenance registry read-only. `pin-create`, `verify`, and `pin-verify` require `--provenance-registry` and accept only its current hash-chain head. A new custodian may sign a successor under a successor trust-manifest generation; revocation is enforced by the exact manifest supplied to status.

Use these inputs for `index` and then `pin-create` (the pin command also requires `--pinned-by`, `--approval-reference`, and `--output`):

```sh
python3 scripts/platform_owner_acceptance_deployment_provenance.py index \
  --receipt /approved/audit/platform-owner-acceptance.deployment-provenance.json \
  --signature /approved/audit/platform-owner-acceptance.deployment-provenance.signature.json \
  --public-key /approved/keys/deployment-custodian.pub.pem \
  --trust-manifest /approved/trust/deployment-custodian.json \
  --trust-manifest-sha256 "$DEPLOYMENT_CUSTODIAN_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --workload-identity "$WORKLOAD_IDENTITY" --deployment-revision "$DEPLOYMENT_REVISION" \
  --checkpoint-trust-manifest-sha256 "$ACCEPTANCE_CHECKPOINT_TRUST_SHA256" \
  --registry /approved/audit/platform-owner-acceptance.jsonl \
  --provenance-registry /approved/audit/platform-owner-acceptance.deployment-provenance.jsonl \
  --checkpoint /approved/audit/platform-owner-acceptance.checkpoint.json \
  --checkpoint-signature /approved/audit/platform-owner-acceptance.checkpoint.signature.json \
  --runtime-pin /approved/audit/platform-owner-acceptance.runtime-pin.json \
  --checkpoint-trust-manifest /approved/trust/acceptance-checkpoint.json
```

For `pin-create`, pass the same verification inputs with the `pin-create` command, then add `--pinned-by "<runtime operator>" --approval-reference "<change reference>" --output /run/aetherstack/platform-owner-acceptance.deployment-origin-pin.json`.

Operator status accepts the receipt, signature, public key, separate provenance trust manifest and digest, deployment provenance registry, its signed checkpoint, checkpoint signature/public key/trust manifest/digest, and origin pin through `--platform-owner-acceptance-deployment-provenance-*` plus `--platform-owner-acceptance-deployment-origin-pin`. The checkpoint signer must be distinct from the provenance signer. Create and sign a new checkpoint after every registry change, and mount the registry, checkpoint, signature, trust manifest, and pin read-only at their configured paths. It reports the current sequence, decision, registry digest, checkpoint sequence, and read-only mount observation. Any source digest, path, mountpoint, policy digest, workload, revision, registry head, or signer trust drift fails closed. This records deployment-owner evidence but does not independently authenticate the trust root or mount channel; the independent-origin and production gates stay false until operators review and accept those roots and recovery procedures.

### Recovering the deployment provenance registry and pin

Retain a registry snapshot, its exact signed checkpoint, the checkpoint public key and trust manifest, the current provenance receipt/signature, and the source artifacts the provenance receipt binds on approved recovery storage. Before relying on a snapshot, create a checkpoint with a checkpoint-custodian trust manifest that authorizes `decision_review_registry_checkpoint`, then sign it with a key distinct from the deployment-provenance signer:

```sh
python3 scripts/create_decision_review_registry_checkpoint.py \
  /approved/audit/platform-owner-acceptance.deployment-provenance.jsonl \
  --checkpoint-owner-id "<checkpoint custodian>" \
  --trust-manifest /approved/trust/deployment-provenance-checkpoint.json \
  --trust-manifest-sha256 "$DEPLOYMENT_PROVENANCE_CHECKPOINT_TRUST_SHA256" \
  --output /approved/recovery/deployment-provenance.checkpoint.json
python3 scripts/sign_decision_review_registry_checkpoint.py \
  /approved/recovery/deployment-provenance.checkpoint.json \
  --private-key /approved/keys/deployment-provenance-checkpoint.private.pem \
  --output /approved/recovery/deployment-provenance.checkpoint.signature.json
```

For a lost or expired origin pin, a recovery custodian distinct from both the checkpoint and provenance reviewers issues a short-lived recovery receipt under the separate `platform_owner_acceptance_deployment_provenance_recovery` trust role. `create` binds the exact registry snapshot, checkpoint, current head, recovery reason, and (for `expired`) the prior expired pin digest. Sign the receipt with the recovery custodian key:

```sh
python3 scripts/platform_owner_acceptance_deployment_provenance_recovery.py create \
  --snapshot /approved/recovery/platform-owner-acceptance.deployment-provenance.jsonl \
  --checkpoint /approved/recovery/deployment-provenance.checkpoint.json \
  --checkpoint-signature /approved/recovery/deployment-provenance.checkpoint.signature.json \
  --checkpoint-public-key /approved/keys/deployment-provenance-checkpoint.pub.pem \
  --checkpoint-trust-manifest /approved/trust/deployment-provenance-checkpoint.json \
  --checkpoint-trust-manifest-sha256 "$DEPLOYMENT_PROVENANCE_CHECKPOINT_TRUST_SHA256" \
  --environment-id "$AETHERSTACK_ENVIRONMENT_ID" \
  --receipt-id "deployment-provenance-recovery-<change-id>" \
  --reviewer-id "<independent recovery custodian>" --recovery-reason lost \
  --recovery-trust-manifest-sha256 "$DEPLOYMENT_PROVENANCE_RECOVERY_TRUST_SHA256" \
  --expires-at "<UTC timestamp within 7 days>" \
  --output /approved/recovery/deployment-provenance.recovery.json
python3 scripts/platform_owner_acceptance_deployment_provenance_recovery.py sign \
  --receipt /approved/recovery/deployment-provenance.recovery.json \
  --private-key /approved/keys/deployment-provenance-recovery.private.pem \
  --output /approved/recovery/deployment-provenance.recovery.signature.json
```

Run `restore` with the same snapshot/checkpoint/recovery receipt and signatures, plus their public keys and exact-digest trust manifests; include the existing provenance receipt/signature/key/trust inputs, the platform-owner acceptance registry/checkpoint/signature/runtime pin/trust manifest, current workload identity and revision, and new `--output-registry` and `--origin-pin-output` paths. The command verifies the snapshot byte-for-byte against the checkpoint, re-verifies the signed current provenance head and recovery receipt, refuses to overwrite existing destinations, restores the registry, and writes a fresh short-lived origin pin bound to that checkpoint. For an expired pin, also pass `--previous-pin` to both `create` and `restore`; the receipt verifier checks its digest, checkpoint/head bindings, expiry, and different pin operator. Mount the restored registry and origin pin through the deployment channel as read-only files before resuming status checks. Restoration changes no authorization, and production identity, rights, independent-origin, and recovery gates remain false until responsible operators accept the actual trust roots and recovery drill.
## Release candidate controller boundary

Signer-rotation controller intents are available only when the candidate report contains all five verified gate summaries, their role/status/evidence bindings, and the report's handoff, handoff-file, and gate-export digests. The controller rechecks this structure when creating and consuming an intent. This check catches incomplete or altered reports; it does not independently authenticate Workbench evidence. The intent is an external controller decision record, not deployment authorization or a deployment trigger. Keep the external release decision and production access gates closed until the responsible release operator reviews and authorizes them in the external system.


## Lab 09 scenario values in v6 review packets

A v6 registration records the six selected Lab 09 values explicitly. Each saved decision review packet carries those values plus a `lab09_scenario_evidence_basis`: configuration digest, evidence-register digest, per-value evidence status, selected and illustrative values, and either a repository source reference with SHA-256 or an explicit no-source assumption. The packet verifier recomputes the basis and checks cited local source bytes; changed, missing, symlinked, or out-of-repository sources fail verification.

A successful byte check establishes source identity only. It does not validate the source's meaning, rights, independent review, or calibration quality. The current success probabilities, relative cost, batch size, and verifier-noise proxy remain illustrative unless replaced through a permissioned matched cohort. Keep all identity, authorization, held-out execution, and production gates closed until their responsible operators provide and accept the required evidence.

## Lab 09 calibration estimate preflight

For a mechanics-only estimate from a separate calibration cohort, use input v1 for legacy structural/hash checks, v2 with a signed rights decision, v3 when split-custody evidence is available, v4 with signed rollover approvals for both policy manifests, v5 with an operator-managed runtime pin file for the predecessor approval policy, v6 with signed custodian approval and a verified read-only mount, v7 with an additional signed reviewer receipt over the exact trust-material digests, v8 with a hash-linked review registry and signed current-head checkpoint, or v9 with a separate signed deployment-owner policy bound to that exact checkpoint and signer policy. V2 pins a source-evidence receipt to exact cohort-manifest bytes and requires a signed `internal_evaluation` decision. V3 adds a signed assertion over the exact manifest and sorted split commitments. V4 verifies separate signed approvals against exact rollover packets for the rights and custody trust manifests, using a caller-pinned predecessor trust policy. V5 requires a runtime pin outside the source bundle plus its externally configured exact file SHA-256, and checks that the pin names the same predecessor policy used for the approvals. V6 also requires a short-lived receipt signed by a custodian whose key is permitted by a separately supplied trust manifest pinned by an external SHA-256; the pin's containing filesystem must report read-only in both mountinfo and the kernel. V7 requires a reviewer to sign a digest binding the predecessor policy, runtime pin, custodian receipt, custodian trust policy, and custodian key, with source references, source owners, and review times. V8 additionally requires the review to be the last entry in a hash-linked registry covered by a signed checkpoint whose exact digest is supplied separately. V9 also requires a deployment owner distinct from the checkpoint owner to sign a policy that binds the calibration input, checkpoint bytes, registry head, and checkpoint signer-policy digest, with the deployment policy digest and signer trust-manifest digest supplied separately to both calibration and recomputation. The estimator and recomputing verifier rehash every referenced local source and compute the two first-sample success rates and compact-to-large first-attempt cost ratio with matched-block bootstrap intervals.

The output is explicitly blocked pending responsible operator review. Even when v9 verifies the signed rights decision, split-custody assertion, approvals of both exact trust-manifest digests, externally pinned runtime bytes, signed custodian receipt, read-only mount, separate review receipt, current checkpointed registry head, and deployment-owner policy binding, it reports global `source_rights_verified`, `split_custody_verified`, operator identity, held-out execution, production authorization, and value promotion as false. The review signature confirms the key signed the binding; the checkpoint confirms the supplied digest covers the current presented registry bytes; the deployment policy confirms a distinct configured owner signed those checkpoint bindings. These checks still do not establish the origin of the trust roots or prevent a caller from pinning an older deployment policy/checkpoint. Trust-policy origins, runtime pin origin, rollback protection, and the truth of custody and rights claims still need external evidence. Do not copy estimate values into a confirmatory registration until the data steward, custodian, trust-policy approver, deployment owner, decision owner, and reviewer have supplied and accepted their evidence through the separate authorization workflow.

Create and sign a v1 split-custody assertion with `scripts/lab09_split_custody.py create` and `sign`, then include its exact files and SHA-256 pins in a v3 through v7 input bundle. For v4 through v7, include separate signed pin-approval receipts and rollover packets for both policy manifests. For v5 through v7, create an operator-managed policy pin with `scripts/lab09_runtime_trust_pin.py` and pass its exact file digest separately to both calibration and estimate verification using `--approval-trust-runtime-pin` and `--approval-trust-runtime-pin-sha256`. Keep that digest in protected operator configuration outside the input bundle. For v6 and v7, put the pin on the target read-only mount, then have the custodian create and sign a short-lived receipt with:

```sh
python3 scripts/lab09_runtime_trust_pin.py \\
  --custody-approval-for-pin /approved/runtime/lab09-policy-pin.json \\
  --approver-id "<custodian identity>" \\
  --approval-reference "<review record>" \\
  --trust-manifest-sha256 "$LAB09_CUSTODY_TRUST_SHA256" \\
  --sign-private-key /approved/keys/lab09-custodian.private.pem \\
  --output /approved/runtime/lab09-policy-pin.custody.json \\
  --signature-output /approved/runtime/lab09-policy-pin.custody.signature.json
```

Pass the resulting receipt, signature, custodian public key, trust manifest, the externally configured trust-manifest SHA-256, and the receipt's canonical `receipt_sha256` to both calibration and verification with the corresponding `--runtime-pin-custody-*` options. The command observes the mount from its own namespace, so run it where the deployment mount is present. For v7 through v9, prepare a JSON map of the five exact pin digests and a JSON list of five source records (`pin_name`, `source_reference`, `source_owner`, and UTC `reviewed_at`). Have a reviewer who is not named as any source owner create and sign the review with `scripts/lab09_runtime_pin_origin_review.py create` and `sign`. For v8 and v9, register each verified review with `scripts/lab09_runtime_pin_origin_review_registry.py append`; create and sign a checkpoint using `checkpoint` and `sign-checkpoint` under a distinct checkpoint-owner trust policy. Mount the registry and checkpoint read-only in the runtime namespace and keep the checkpoint SHA-256 in protected operator configuration. For v9, have a separate deployment owner create a policy binding the calibration-input digest and exact checkpoint, registry head, and checkpoint signer-policy digest with `scripts/lab09_runtime_pin_review_deployment_policy.py create`; sign it with `sign` under a separately configured deployment-policy trust manifest. Pin the policy digest and deployment trust-manifest digest in protected operator configuration. Pass the review, registry, checkpoint, policy, signature, public keys and trust manifests to calibration and verification using the `--runtime-pin-origin-review*`, `--runtime-pin-origin-review-checkpoint*`, and `--runtime-pin-origin-review-deployment-policy*` options. These signatures verify scoped declarations and byte bindings only: source-origin authentication, trust-root origin, checkpoint origin, and rollback protection remain false until the responsible owners establish those controls through an independent deployment channel. All rights, split-custody, held-out, and production gates remain false.
