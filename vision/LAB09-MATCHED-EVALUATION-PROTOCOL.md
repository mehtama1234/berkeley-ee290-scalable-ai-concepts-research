# Lab 09 Matched Evaluation Protocol

**Status: design contract only. No trial is preregistered, data rights are not verified, and held-out execution is not authorized.** This document specializes the [general Matched Operator Trial Protocol](MATCHED-OPERATOR-TRIAL-PROTOCOL.md). It does not authorize repository, tenant, or production data access.

## Decision and arms

The decision is whether the AetherStack policy should recommend the operator incumbent, the frozen serving planner, or the frozen AetherStack configuration for the declared workload. The point of comparison is **human-accepted patches delivered by the common deadline at the lowest complete attributable cost**, subject to the operator's absolute quality, safety, deadline, and capacity gates. The serving planner, all model/tool versions, budgets, and full configurations must be source-pinned before outcomes are inspected.

Treat the Lab 09 candidate strategies as alternative, fully specified configurations, not as observed results:

1. `large_single`: 70B BF16, one candidate per task.
2. `compact_sequential`: 7B W4A16, generate at most eight candidates, stop on the first registered verifier pass or at the common deadline.

The actual frozen AetherStack recommendation is one of these configurations. If the decision owner wants the trial to choose between both, preregister them as separate policies in the governing trial design; do not silently substitute one after seeing holdout outcomes. Every compared policy also includes its exact H100 SKU/partition, precision mode, verifier, sampling parameters, cache rules, concurrency, queue policy, and retry behavior.

## Calibration and confirmatory cohorts

Use a separate calibration cohort to estimate task-family variance, tune the verifier, and choose a fixed confirmatory sample size. Keep calibration tasks disjoint from the held-out confirmatory set. Freeze and hash the workload, eligibility rules, model/tool manifests, verifier, acceptance rubric, cost rates, absolute gates, block definition, analysis, seed, sample size, and stopping rule before opening the held-out labels.

The calibration cohort may estimate the single-sample success probability from the first candidate per task. To estimate the hypothetical independent `pass@k` curve, generate and independently adjudicate a fixed `k` candidates per task in calibration, including candidates after an early verifier pass. Label that result as calibration-only: it is not the operational outcome or cost of the sequential policy. Audit a preregistered sample of verifier passes and failures with reviewers blinded to policy/model identity, so false accepts and false rejects can be estimated with sampling weights and uncertainty. Do not use the scenario's 35% noise penalty as an observed verifier error rate.

In the confirmatory cohort, execute the frozen policies on the **same eligible tasks** from the same source revision and environment snapshot. Randomize arm order inside each independent task-family/repository/time block. For `compact_sequential`, record every generated attempt, verifier output, stop reason, patch digest, reviewer label, and cost; retain failed, abandoned, late, and rejected tasks in denominators. Do not expose holdout labels or change any configuration mid-run.

## Estimands and uncertainty

Primary confirmatory outcomes are task-level submitted, human-accepted, on-time, accepted-on-time, human-intervention counts, and total attributable cost for each policy. Cost per accepted-on-time patch is undefined when the denominator is zero. Count inference, tool, verification, retries, infrastructure allocation, and registered reviewer time once; distinguish metered charges from modeled allocation.

Report these separately:

- **Observed operational success:** accepted-on-time tasks / all eligible held-out tasks, with a 95% Wilson interval.
- **Comparative decision uncertainty:** paired block bootstrap 95% intervals for acceptance/deadline differences and attributable cost comparisons, resampling the frozen independent block (not individual attempts).
- **Calibration-only model mechanics:** first-candidate success, fixed-k human-acceptable pass probability, and verifier confusion rates with intervals that account for task/block clustering and audit sampling weights.
- **No extrapolation:** per-attempt pass rates do not count as independent task samples; a scenario-derived pass@k value does not become a workload result.

Use the existing source-pinned task, attempt, matched-block, cost, and outcome contracts in the general trial protocol. Human acceptance must reference the final patch and review bytes. The `automated_checks` field records verifier pass/fail; it is never itself human acceptance. If verifier audit sampling is used, record the inclusion probability and weight in a pinned supplemental audit artifact before analysis.

The source-verified outcome model now accepts an optional `verifier_audit` on each `TaskAttempt`. Every audit binds the verifier-output bytes, candidate patch bytes, adjudication bytes, registered acceptance-rubric bytes, the exact policy-configuration digest, and one common source-pinned sampling plan. It records the pass/fail sampling stratum, design, known inclusion probability, blinded reviewer status, and adjudicated acceptable/unacceptable label. The stratum must match the attempt's verifier result, and the containing decision record must include all three policy configurations with matching digests. Missing or mismatched bytes make the verifier summary unavailable.

Tenant review packets include the current sampling-plan contract checks and the expected plan hash/design in their stable review basis. Their offline verifier rejects a summary that disagrees with the source-integrity check or the error-rate analysis. This establishes internal packet consistency only; it does not prove the source's authority or validate that an operator-selected sampling plan is statistically appropriate.

For blinded audits with verified bytes, the comparison reports inverse-inclusion-probability weighted false-accept rates among verifier passes and false-reject rates among verifier failures, with effective audited sample sizes. The declared `weighted_block_cluster` design gets an independent-block percentile interval. The supported `within_block_stratified_srs` design additionally pins frame and sample counts for every policy/block/verifier-result stratum, requires the recorded inclusion probability to equal sample size divided by frame size, and resamples independent blocks followed by audited attempts within each sampled block and stratum. Both require at least two independent blocks; unsupported or unpinned designs must not be treated as calibrated variance estimates. These are descriptive bootstrap intervals under the declared design, not exact design-based confidence intervals for finite populations or arbitrary unequal-probability sampling. Unblinded audits are counted and excluded. The summary is informational only, does not set a verifier pass/fail gate, cannot make the recommendation eligible, and cannot satisfy holdout or production authorization.

Workbench preregistration v5 optionally records maximum false-accept and false-reject upper-95% bounds. The analysis reports whether each descriptive interval is below, above, overlaps, or cannot be compared with its registered bound. The status remains `pending_independent_operator_approval` with approval `not_approved`; it cannot change the policy ranking, gate result, held-out access, or production authorization. A missing threshold is reported as `not_registered`.

## Gates before any holdout access

Before execution, the responsible operators must provide and review:

- data rights for the exact repositories, patches, task statements, outputs, and retention/deletion plan;
- identity and tenant scope for the executor, reviewers, held-out custodian, and independent approver;
- an independently controlled holdout manifest and an execution authorization tied to the frozen preregistration;
- immutable model, hardware, verifier, task, environment, and rate-card references;
- complete attributable-cost and per-attempt artifacts;
- registered acceptance, deadline, safety, non-inferiority, minimum-improvement, sample-size, and reversal criteria.

The current repository status is intentionally **not ready**: `data_rights_verified: false`, `held_out_execution_authorized: false`, and `production_claims_allowed: false`. Synthetic fixtures may check parsing, byte integrity, uncertainty code paths, and review UX only. They cannot satisfy any operator gate or calibrate the scenario's success/cost assumptions.

## Scenario-default evidence boundary

The Lab 09 view lists source and status for each baseline input. The H100 SXM bandwidth and sparsity-enabled BF16 peak are source-pinned vendor specifications; dense BF16 throughput is derived from the latter and truncated down to a whole TFLOP/s. The 4x W4A16 weight-byte reduction is a mechanism-level precision comparison. The test-time scaling source supports the research direction but does not select `k=8`. Interactive batch size 64, single-sample success probabilities 62% and 28%, normalized compact-attempt cost 0.035, `k=8`, and the verifier-noise penalty 35% are illustrative scenario settings, not empirically supported default values. Their per-input status and source digest are shown in the report; inputs without a source are explicitly marked. No numeric assumption is validated for an operator workload by these references.

The Workbench can display an externally pinned calibration estimate at `GET /api/v1/lab09/runtime-pin-review-status`, configured with `AETHERSTACK_LAB09_ESTIMATE_PATH` and its exact `AETHERSTACK_LAB09_ESTIMATE_SHA256`. The endpoint validates the report schema and artifact digest and presents the checkpoint and signed deployment-policy result for review. Calibration input v10 supports deployment-policy v2 sequence and predecessor pins; input v11 additionally requires the policy to match the current head of a separately configured JSONL succession registry. Append only a deployment policy that has already passed signature and trust-policy verification:

```sh
python -m scripts.lab09_runtime_pin_review_deployment_policy_registry append \
  --registry /secure/operator-state/lab09-deployment-policy.jsonl \
  --verified-policy-report verified-policy-report.json \
  --calibration-input-sha256 INPUT_SHA256
```

Then calibrate and verify input v11 with `--runtime-pin-origin-review-deployment-policy-sequence`, `--runtime-pin-origin-review-deployment-policy-previous-sha256`, `--runtime-pin-origin-review-deployment-policy-registry`, and `--runtime-pin-origin-review-deployment-policy-registry-sha256`. The verifier checks the registry bytes, full hash chain, increasing policy sequence, predecessor link, and exact current policy head. Keep the registry outside the evidence source root and configure its expected digest separately from the calibration inputs.

The registry is a locked, append-only local file with protected file permissions; a local administrator can still replace or restore it. The expected registry digest is also caller-supplied. The Workbench summarizes the validated report and does not recompute its original evidence. Registry origin, rollback protection, held-out authorization, and production approval remain false until an accountable operator independently establishes external custody, a current signed witness, and recovery behavior.

The witness CLI can create a signed checkpoint of the full registry and a short-lived pin to that checkpoint. The checkpoint signer must be authorized by a separately configured trust manifest for `lab09_runtime_pin_review_deployment_policy_succession_checkpoint`; the verifier rejects a checkpoint signer who is also the deployment policy owner. Renew checkpoints with the prior checkpoint to form a signed predecessor chain. Create the pointer only from the verified checkpoint report, mount the pointer read-only, and verify it with its exact separately supplied digest:

```sh
python -m scripts.lab09_runtime_pin_review_deployment_policy_succession_anchor checkpoint \
  --registry /secure/operator-state/lab09-deployment-policy.jsonl \
  --owner-id "responsible succession custodian" \
  --trust-manifest-sha256 TRUST_SHA256 \
  --output /secure/operator-state/checkpoint.json
python -m scripts.lab09_runtime_pin_review_deployment_policy_succession_anchor sign \
  --checkpoint /secure/operator-state/checkpoint.json \
  --private-key /secure/operator-keys/succession-checkpoint.pem \
  --output /secure/operator-state/checkpoint.signature.json
python -m scripts.lab09_runtime_pin_review_deployment_policy_succession_anchor verify \
  --checkpoint /secure/operator-state/checkpoint.json \
  --signature /secure/operator-state/checkpoint.signature.json \
  --public-key /secure/operator-keys/succession-checkpoint.pub \
  --trust-manifest /secure/operator-state/succession-trust.json \
  --trust-manifest-sha256 TRUST_SHA256 \
  --registry /secure/operator-state/lab09-deployment-policy.jsonl \
  --checkpoint-sha256 CHECKPOINT_SHA256 > verified-checkpoint-report.json
```

Run the `pin` command with `verified-checkpoint-report.json`, then verify that pointer from a read-only mount using `verify-pin --pin-file PATH --pin-sha256 SHA256 --checkpoint-report verified-checkpoint-report.json`. These checkpoint and pointer artifacts are not consumed by the calibration runner or Workbench yet; input v12 will bind them. A signed witness establishes what the named signer attested to. Local files and caller-supplied digests do not establish that the signer is independently controlled, the pointer is the latest retained copy, or a recovery cannot restore an older pointer. Keep those claims false.

## Source-pinned calibration estimate preflight

`scripts/calibrate_lab09_scenario.py` estimates the large-model and compact-model first-sample acceptance rates and the compact-to-large first-attempt USD cost ratio from a versioned JSON bundle. The bundle pins the v6 preregistration, its selected large/compact policy-arm configurations, the calibration cohort manifest, task bytes, blinded adjudication rows, acceptance rubric, metered or registered-allocation cost rows, and cost rate card. It requires at least two matched blocks and requires the cohort manifest's calibration task IDs to be disjoint from its confirmatory task IDs. Success-rate and cost-ratio intervals resample whole matched blocks with the registered seed.

Example invocation:

```sh
python scripts/calibrate_lab09_scenario.py calibration-input.json --source-root /approved/calibration/evidence/root > lab09-calibration-estimate.json
python scripts/verify_lab09_calibration_estimate.py lab09-calibration-estimate.json calibration-input.json --source-root /approved/calibration/evidence/root
```

The verifier rereads every pinned source and recomputes the estimates. This establishes byte consistency and deterministic analysis only. The bundle's split IDs do not establish held-out custody; the source hashes do not establish data rights, reviewer identity, truthful labels, cost-meter authenticity, or independent approval. The artifact is always marked `promotion_eligible: false`; it does not update preregistration values and cannot satisfy any identity, rights, held-out, deployment, or recovery gate. Run synthetic fixtures only until accountable operators provide and accept the separate calibration and confirmatory evidence.

### Reviewer acceptance record

Create a reviewer packet only after generating the estimate. The packet binds its exact serialized estimate and input bundle, the preregistration and cohort identifiers, and every source pin; packet preflight rehashes the source material and reruns the estimate. It deliberately omits task labels and cost rows.

```sh
python scripts/lab09_calibration_review.py packet lab09-calibration-estimate.json calibration-input.json \
  --source-root /approved/calibration/evidence/root --reviewer-id REVIEWER_ID \
  --packet-id PACKET_ID --output lab09-calibration-review-packet.json
python scripts/lab09_calibration_review.py create lab09-calibration-review-packet.json \
  lab09-calibration-estimate.json calibration-input.json --source-root /approved/calibration/evidence/root \
  --reviewer-id REVIEWER_ID --disposition accepted --rationale 'Review rationale' \
  --trust-manifest-sha256 TRUST_MANIFEST_SHA256 --receipt-id RECEIPT_ID --output review-receipt.json
```

Sign and verify the receipt with `lab09_calibration_review.py sign` and `verify`, using an Ed25519 reviewer key permitted by the independently pinned trust manifest for `lab09_calibration_review_attestation`. Verification authenticates that key's owner and binds the disposition to the revalidated packet. `accepted` means only that the reviewer accepted the estimate review artifact. It is not source-rights approval, split-custody evidence, permission to inspect confirmatory labels, held-out execution authorization, promotion to Lab 09 defaults, or production approval. A subsequent slice will define a separate immutable configuration proposal; all owner-controlled gates remain closed.

After verification, append the signed receipt to the hash-chained governance index with `scripts/index_external_governance_receipt.py`, supplying `--lab09-review-packet`, `--lab09-review-estimate`, `--lab09-review-input`, and `--lab09-review-source-root` alongside its usual signature and trust-manifest arguments. Corrections must supersede the current indexed receipt for that packet/reviewer; the index records the acceptance claim as an audit event and never treats it as authorization.

### Build a non-operative configuration proposal

Only a cryptographically verified `accepted` review receipt can be used to build a proposal:

```sh
python scripts/propose_lab09_calibration.py create \
  --estimate lab09-calibration-estimate.json --input calibration-input.json \
  --source-root /approved/calibration/evidence/root --receipt review-receipt.json \
  --signature review-receipt.sig.json --reviewer-public-key reviewer-public.pem \
  --trust-manifest reviewer-trust.json --trust-manifest-sha256 TRUST_MANIFEST_SHA256 \
  --packet lab09-calibration-review-packet.json --proposal-id PROPOSAL_ID \
  --output lab09-configuration-proposal.json
python scripts/propose_lab09_calibration.py verify lab09-configuration-proposal.json
```

The proposal changes only the two single-sample success probabilities and compact-to-large attempt-cost ratio. Other explicit v6 settings stay at their preregistered values. The artifact carries matched-block 95% intervals, cohort IDs, all source pins, input/estimate/receipt digests, and the base configuration digest. Its state is `pending_explicit_operator_acceptance`; it cannot affect a recommendation or overwrite a preregistration. The separate decision record below records an operator's disposition but does not authorize recommendation changes by itself.

### Record a tenant-scoped proposal decision

After a proposal is complete, the accountable operator can sign an acceptance or changes-requested decision. The command rechecks the proposal by recreating it from the calibration estimate and its independently signed review chain. The decision's signer identity is checked against its pinned trust manifest, and the signed receipt binds the proposal digest, tenant ID, operator ID, role claim, disposition, rationale, and supersession link.

```sh
python scripts/accept_lab09_configuration_proposal.py create \
  --proposal lab09-configuration-proposal.json --estimate lab09-calibration-estimate.json \
  --input calibration-input.json --source-root /approved/calibration/evidence/root \
  --receipt calibration-review-receipt.json --signature calibration-review.sig.json \
  --reviewer-public-key calibration-reviewer.pem --reviewer-trust-manifest calibration-review-trust.json \
  --reviewer-trust-manifest-sha256 CALIBRATION_TRUST_SHA256 --reviewer-packet calibration-review-packet.json \
  --operator-public-key operator-public.pem --identity-binding operator-identity-binding.json \
  --identity-binding-signature operator-identity-binding.sig.json \
  --identity-authority-public-key identity-authority.pem --identity-trust-manifest identity-authority-trust.json \
  --identity-trust-manifest-sha256 IDENTITY_AUTHORITY_TRUST_SHA256 \
  --revocation-registry operator-revocations.json --revocation-registry-signature operator-revocations.sig.json \
  --tenant-id TENANT_ID --operator-id OPERATOR_ID --operator-role-claim decision_owner \
  --disposition accepted --rationale 'Reviewed the configuration proposal' \
  --trust-manifest-sha256 OPERATOR_TRUST_SHA256 --receipt-id ACCEPTANCE_ID \
  --output proposal-acceptance.json
python scripts/accept_lab09_configuration_proposal.py sign proposal-acceptance.json \
  --private-key operator-private.pem --output proposal-acceptance.sig.json
```

The operator signer key must match a separate identity-authority-signed `operator_key_identity_binding` and active entry in its signed revocation registry. Verification compares the bound subject, role, and SHA-256 tenant namespace with the signed acceptance, and checks the binding key equals the acceptance signer. Add the binding and revocation artifacts to `verify` and `index_external_governance_receipt.py` using the `--identity-binding*`, `--identity-authority-*`, and `--revocation-registry*` options (or their `--lab09-acceptance-*` index variants). Revisions must supersede the current receipt for the same proposal, tenant, and operator. This verifies signed identity-binding claims, but the identity source and revocation-registry head are not independently verified by this workflow. The index records the signed acceptance claim with `recommendation_activation_eligible: false`; rights, cohort custody, held-out execution, and production remain false. Connecting this receipt to a new preregistration requires separate tenant/role authority and evidence-rights and cohort-custody gates.

### Pin deployment-policy succession for calibration v12

Calibration input v12 extends v11 with a separately signed checkpoint for the append-only deployment-policy registry and a short-lived pin of that checkpoint's current head. The registry digest and policy sequence must still be independently supplied to the calibration runner. Prepare the succession checkpoint with `scripts/lab09_runtime_pin_review_deployment_policy_succession_anchor.py checkpoint`, sign it with `sign`, and verify it with `verify` using a checkpoint trust manifest owned by someone distinct from the deployment-policy owner. Create the operator's current-head pin with `pin` from the verified checkpoint report. The `verify-pin` command checks the pin's exact externally supplied digest, time window, checkpoint binding, and current read-only mount observation.

Pass both checkpoint and pin artifacts, public key, separately pinned trust-manifest SHA-256, checkpoint SHA-256, and head-pin SHA-256 to `calibrate_lab09_scenario.py` or `verify_lab09_calibration_estimate.py` using their `--runtime-pin-origin-review-deployment-policy-succession-*` options. For checkpoint sequence greater than one, also supply the signed predecessor checkpoint pair. All these witness files must live outside the calibration source root. The estimate reports signature and head matches plus the read-only mount observation. These are local verification results only: checkpoint origin, head-pin origin, and anti-rollback protection remain false, and this evidence grants no workload access, held-out execution, or production authorization.
