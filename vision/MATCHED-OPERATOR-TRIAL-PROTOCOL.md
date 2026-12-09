# Matched Operator Trial Protocol

**Status: preregistration template, not an active trial.** Complete, review, hash, and freeze this protocol before opening held-out outcomes. Blank fields are blockers; do not replace them with defaults after seeing results. This protocol does not itself authorize access to operator data or a production rollout.

## Decision to make

Choose the policy with the lowest attributable cost per acceptable coding patch delivered by its deadline, subject to the operator's quality, deadline, safety, and capacity constraints. Compare exactly these arms:

1. **Operator incumbent:** the current policy and its full configuration.
2. **Serving planner:** the named planner version and the configuration it recommends under the frozen workload and constraints.
3. **AetherStack:** the frozen recommendation and configuration produced before held-out outcomes are inspected.

The decision owner, policy owner, and reviewers must be named before trial start. The serving planner's recommendation must be generated from the same declared inputs available to the other arms. Preserve planner output and all three policy configurations by immutable reference and SHA-256.

## Preregistered fields

Fill every field and preserve this file as part of the trial's immutable registration artifact.

For Workbench preregistration schema v5, copy both verifier upper-95% limits exactly, or retain `[not registered]` when the explicit `verifier_quality_thresholds` value is null. These are operator-selected advisory bounds; the Workbench marks them pending independent approval and never uses them to clear a decision or production gate.

| Field | Required value |
|---|---|
| Decision owner and approver | `[name, role]` |
| Policy owner | `[name, role]` |
| Data steward and reviewer(s) | `[name, role]` |
| Data rights and access authorization | `[approved data sources, permitted uses, approval reference]` |
| Trial ID and registration timestamp | `[unique ID, UTC timestamp]` |
| Workload and task population | `[exact Workbench workload label plus repositories, task source, inclusion/exclusion rules, period]` |
| Workload definition SHA-256 | `[digest of the source-pinned workload-definition JSON]` |
| Eligible task manifest SHA-256 | `[digest of the source-pinned eligible-task manifest JSON]` |
| Held-out split manifest SHA-256 | `[digest of the source-pinned held-out split manifest JSON]` |
| Eligible task count | `[same fixed integer as the Workbench preregistration; count every eligible task even if an arm submits no attempt]` |
| Held-out split and custodian | `[split identity, access controls, custodian]` |
| Repository/environment snapshot | `[full revision or image digest per task]` |
| Model, harness, tools, and policy versions | `[immutable versions and configuration hashes]` |
| Three arm policy configurations | `[incumbent, serving planner, AetherStack refs and SHA-256 values; copy exact source references and digests from the Workbench preregistration; include policy IDs and versions when registered]` |
| Three-arm configuration manifest SHA-256 | [computed by freezer from exported JSON] |
| Acceptance rule | `[copy the exact registered Workbench acceptance rule, then add rubric, reviewers, and disagreement handling]` |
| Acceptance rubric SHA-256 | `[digest of the source-pinned acceptance rubric JSON]` |
| Deadline rule | `[copy the exact registered Workbench deadline rule, then define clock start and treatment of abandoned/late tasks]` |
| Deadline policy SHA-256 | `[digest of the source-pinned deadline policy JSON]` |
| Resource and safety constraints | `[limits common to all arms, allowed tools, stop conditions]` |
| Safety/resource policy SHA-256 | `[digest of the source-pinned safety and resource policy JSON]` |
| Attributable cost ledger | `[manifest refs and hashes; unique task/policy/attempt entries; inference, tool, evaluation, human review, infrastructure, other; allocation rules; exclusions]` |
| Cost rate card SHA-256 | `[digest of the source-pinned cost rate card JSON]` |
| Environment snapshot SHA-256 | `[digest of the source-pinned environment snapshot JSON]` |
| Model/toolchain manifest SHA-256 | `[digest of the source-pinned model/toolchain manifest JSON]` |
| Matched-block source records | `[JSON evidence reference and SHA-256 conforming to schemas/matched-block-metrics-v1.schema.json; one JSON Pointer per block resolving to its exact block_id, eligible_tasks, and all three policies' spend, submitted, accepted, on-time, accepted-on-time, and human-intervention metrics]` |
| Minimum worthwhile cost improvement | `[operator-set numeric percent matching the Workbench preregistration, e.g. 15%]` |
| Acceptance non-inferiority margin | `[operator-set numeric percent matching the Workbench preregistration]` |
| Deadline non-inferiority margin | `[operator-set numeric percent matching the Workbench preregistration]` |
| Verifier maximum false-accept upper 95% | `[not registered]` |
| Verifier maximum false-reject upper 95% | `[not registered]` |
| Lab 09 scenario configuration | `[inserted by freezer from explicit Workbench v6 values]` |
| Analysis block and pairing unit | `[task family/repository/time block, rationale]` |
| Sample size and stopping rule | `[blinded variance estimate, power/precision target, fixed count]` |
| Planned independent matched-block count | [computed by freezer from exported JSON] |
| Bootstrap method and seed | `[resampling unit, resample count, seed=<same integer as Workbench preregistration>]` |
| Reversal condition | `[copy the exact registered Workbench reversal condition]` |
| Data retention and deletion | `[approved fields, access list, retention period, deletion path]` |
| Workbench preregistration SHA-256 | `[computed by the freezer from the exported Workbench preregistration JSON]` |

## Trial setup and execution

Workbench preregistration v6 requires the explicit `lab09_scenario_configuration` object. The freezer writes its canonical sorted JSON into the **Lab 09 scenario configuration** field above and binds it through the frozen protocol digest. Do not copy Lab 09's illustrative baseline automatically. Schemas v1-v5 freeze `[not registered]` for this field; they cannot be used as a Lab 09 scenario-specific registration.

1. Verify data rights, repository access, secret handling, reviewer access, retention, and deletion before ingesting any private task or trace. Keep credentials out of artifacts and logs. Do not use trial data for model training without separate explicit authorization.
2. Freeze the task list, repository and environment snapshots, tool permissions, model versions, cost rates, acceptance rubric, deadlines, and the three policy configurations. Hash all registration inputs. Keep the held-out labels and results unavailable to policy authors until the trial is closed.
3. Run calibration tasks separately from the held-out set. Use a blinded pilot only to estimate variance and choose the fixed sample size and resampling block. Freeze that choice before unblinding; do not stop early based on a favorable result.
4. Run each eligible task under all three policies from the same initial repository and environment snapshot. Randomize execution order within the registered block. Isolate or reset caches and mutable state according to one predeclared rule. If cache warmth or queue contention is part of the policy, record and pair it explicitly rather than silently resetting it.
5. Apply the same hard deadline and safety constraints to each arm. Preserve every attempt, retry, tool wait, verifier result, failure, human intervention, cancellation, and final patch. A failed, abandoned, rejected, or late task remains in the denominator accounting; it is not dropped as an outlier.
6. Blind reviewers to policy identity where practical. Record the review rubric, reviewer identity, decision, timestamp, and hashed review artifact. Resolve disagreements using the registered adjudication rule. Automated tests alone do not substitute for human acceptance when the operator requires human review.
7. Do not alter policy, task eligibility, accounting, acceptance, or deadline rules after held-out execution begins. Log unavoidable deviations with timestamps and report the affected tasks; analyze them under the preregistered rule.

## Outcomes and accounting

For each arm, report all of the following on the same eligible task population:

- submitted, completed, accepted, on-time, and accepted-on-time task counts;
- task-level human acceptance, automated verifier outcomes, failures, retries, interventions, and deadline misses;
- total attributable cost and its components, including model/provider charges, allocated accelerator capacity, tool execution, verification, retries, and reviewer time when included by the registered accounting rule;
- cost per accepted-on-time task, defined as total attributable cost divided by accepted-on-time tasks; if no task qualifies, report it as **undefined**, not zero or infinity;
- policy version, workload version, data integrity status, source hashes, and any deviations.

Count each cost once. Never add a provider invoice and the underlying GPU allocation for the same consumption. State whether costs are measured invoices, metered resource use, or modeled allocations. Report all excluded costs. Do not mix dollar cost, effective seconds, runner seconds, and simulator units in one ranking without a justified, preregistered conversion.

## Analysis and decision rule

1. Evaluate absolute acceptance, deadline, safety, and resource feasibility gates first. A policy that fails an absolute gate is infeasible regardless of lower cost.
2. Compute paired cost differences or ratios between policies on the registered matched blocks. Estimate uncertainty by resampling the predeclared block, not individual correlated tasks. Publish the exact resampling method, seed, number of resamples, undefined-denominator handling, and interval.
3. Compare each feasible candidate with both the incumbent and serving planner. AetherStack may advance only if it meets all absolute gates, clears the preregistered minimum worthwhile cost improvement against the relevant feasible comparators, satisfies acceptance and deadline non-inferiority margins, and the registered uncertainty criteria pass.
4. If the serving planner is the lowest-cost feasible policy and AetherStack does not clear the gate, recommend the planner only if its own registered comparison and uncertainty criteria pass. Otherwise retain the incumbent. If the evidence cannot distinguish feasible options, report **inconclusive** and keep the operator's current choice.
5. State a reversal condition in exact terms before the run. It must say which observed acceptance, deadline, safety, cost, or uncertainty result restores the incumbent or changes the recommendation. Do not invent a universal improvement threshold; the decision owner sets it for this workload.

## Required deliverables

- frozen preregistration file and SHA-256;
- immutable task, repository, environment, model, harness, planner, and policy references and hashes;
- raw task-level attempt ledger, six-part per-attempt cost ledger with pinned sources, source-backed matched-block metrics, review records, and deviation log with access controls;
- reproducible analysis script, environment lock, seed, and generated summary;
- AetherStack matched decision record with all three arms, matched blocks, per-task references, uncertainty, source checks, and reversal condition;
- signed decision memo stating the winner or inconclusive result, evidence class, uncertainty, gate outcome, limitations, and whether the result changes an operator action.

## Current evidence boundary

The preserved Qwen compaction trials compare `raw_append` with two compaction variants on a fixed 32-task evaluation set. The replication missed its registered 15% effective-seconds threshold. These trials do not include the operator's serving-planner arm, human patch acceptance, attributable production dollar cost, or a new independent task population. They cannot fill this protocol or justify a production recommendation. The current local evidence report also contains only draft conceptual records and marks every pair non-comparable.

## Trial readiness gate

Run `python3 scripts/check_matched_trial_readiness.py --json` to list blank or placeholder fields and record the protocol SHA-256. Exit code `0` means only that the registration table has no syntactic blanks or duplicate fields; it does not verify data rights, approvals, signatures, or authorization to execute.

After the decision owner and data steward complete and review a separate protocol copy, export the matching Workbench preregistration JSON before entering a protocol hash into the UI. Keep the table's Workbench hash value as the freezer placeholder. Freeze both together with `python3 scripts/check_matched_trial_readiness.py path/to/completed-protocol.md --freeze-to "$AETHERSTACK_TRIAL_REGISTRATIONS_ROOT" --tenant-id "$WORKBENCH_TENANT_ID" --workbench-preregistration-json path/to/aetherstack-preregistration.json`. The freezer cross-checks the shared workload label, eligible-task denominator, exact acceptance/deadline/reversal rules, registered percentage thresholds and margins, bootstrap seed, planned block count, and (when present) all three arm references/digests against the exported Workbench gates. A mismatch stops the freeze. The command canonicalizes and pins the exported gate values, fills their SHA-256 into a copy of the protocol, and writes `protocol.md`, `workbench-preregistration.json`, and `manifest.json` beneath `tenant-<tenant-sha256>/<protocol-sha256>/`. Repeating the command verifies and reuses the same artifact, while changed bytes under that hash path are rejected. The manifest records `data_rights_verified: false` and `execution_authorized: false` because a local hash cannot establish either. Freezing is a custody aid; obtain approvals and execution authorization through the responsible operators' process before any held-out access.

The Workbench UI then accepts the frozen protocol SHA-256. On preregistration, the API checks the tenant namespace, hashes all three files, confirms that the protocol embeds the pinned Workbench JSON digest, and compares the frozen JSON gates to the submitted gates. It stores the verified references and digests with the preregistration audit event and any later decision record. The link is optional for local experimentation; it does not replace the frozen Workbench gates or establish rights, approval, or execution authorization.

Before appending a completed outcome package to the tenant decision history, run the read-only preflight against the unchanged preregistration export and the exact freeze hash: `python3 scripts/preflight_decision_outcome.py --preregistration path/to/aetherstack-preregistration.json --outcome path/to/decision-outcome-evidence.json --tenant-id "$WORKBENCH_TENANT_ID" --trial-registration-root "$AETHERSTACK_TRIAL_REGISTRATIONS_ROOT" --protocol-sha256 "$TRIAL_PROTOCOL_SHA256"`. Keep the outcome file under the source root's `data/evidence/`, `data/exports/`, experiment static-data directory, or an imported tenant-private evidence path so the API can reference the same bytes; an arbitrary `/tmp` file is blocked as not appendable. The preflight now calls the same backend evidence verifier used by the append-only API, confirming that the outcome file's own digest and metrics reconcile to the package that will later be recorded. The report checks that the frozen bundle belongs to this tenant and matches the exported gates, then reconciles outcome sources, matched blocks, ledgers, feasibility, registered decision gates, forecast alignment, and uncertainty. It shows the prediction diagnostic separately from eligibility: only measured evidence with verified sources, complete task/cost ledgers, the planned block count, and source-pinned arm configurations can update the forecast. `frozen_protocol_integrity: verified` is only a custody/hash result: the report explicitly keeps `data_rights_verified` and `held_out_execution_authorized` false. `mechanics_only` is synthetic evidence; `blocked` indicates an input/hash/source mismatch; `gates_not_clear` is not an adoption recommendation. The command never writes a decision record or authorizes held-out execution. Its role-specific handoff names the decision owner, data steward/custodian, policy owner, and identity/platform operator, with the evidence and next action each owns.

The browser's **Preflight outcome (no audit write)** action calls `POST /api/v1/decision-records/{record_id}/outcomes/preflight` with the same outcome fields that will be appended. It checks the authenticated tenant's saved record and audit-chain integrity using a read-only database connection, then runs the same verifier as the append route. The preview shows the source/metric result and uncertainty-aware comparison without adding an operator feedback event; appending after review must produce the same comparison for unchanged inputs. The caller needs `aetherstack:trial:outcome-reviewer`, just like the append route.

Do not start held-out execution until all registration fields are completed, data rights and reviewer access are confirmed, three immutable arm configurations exist, the acceptance and cost rules are approved, the sample size and uncertainty method are frozen, and the reversal condition is signed. No operator workload or identity provider is currently configured in this repository environment; this document is a ready-to-complete protocol, not evidence that those external conditions are met.
