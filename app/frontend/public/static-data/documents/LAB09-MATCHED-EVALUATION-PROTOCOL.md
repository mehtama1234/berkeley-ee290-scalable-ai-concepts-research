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

## Gates before any holdout access

Before execution, the responsible operators must provide and review:

- data rights for the exact repositories, patches, task statements, outputs, and retention/deletion plan;
- identity and tenant scope for the executor, reviewers, held-out custodian, and independent approver;
- an independently controlled holdout manifest and an execution authorization tied to the frozen preregistration;
- immutable model, hardware, verifier, task, environment, and rate-card references;
- complete attributable-cost and per-attempt artifacts;
- registered acceptance, deadline, safety, non-inferiority, minimum-improvement, sample-size, and reversal criteria.

The current repository status is intentionally **not ready**: `data_rights_verified: false`, `held_out_execution_authorized: false`, and `production_claims_allowed: false`. Synthetic fixtures may check parsing, byte integrity, uncertainty code paths, and review UX only. They cannot satisfy any operator gate or calibrate the scenario's success/cost assumptions.
