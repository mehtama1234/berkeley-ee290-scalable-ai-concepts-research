# Partner trial for coding-agent cache retention

**Status: awaiting partner inputs.** Complete this record before opening the evaluation window. Keep the completed record and row-level observations in the partner's authorized environment. Only release approved aggregates. The public replay establishes comparison policies and break-even hypotheses; it supplies no observed partner costs or patch outcomes.

## Decisions to record before scoring

| Field | Partner entry |
| --- | --- |
| Decision owner, approved workload and permissible reporting scope | |
| Repository/task eligibility, arrival mix, model, hardware and serving version | |
| Earlier calibration window and untouched evaluation window (UTC) | |
| Actual incumbent configuration and serving planner's recommended configuration | |
| AetherStack recommendation, predicted ranking and expected reversal condition, frozen after calibration | |
| Acceptance test suite/version, human review rubric, treatment of abandoned and unresolved tasks | |
| Deadline from submission, minimum acceptance and deadline rates, maximum acceptable quality loss | |
| Minimum worthwhile saving per accepted on-time task, cost unit and charging window | |
| Randomization/blocking unit, sample-size rationale, uncertainty level, exclusions and stopping rule | |

## Evidence to collect

| Grain | Required joins and measurements |
| --- | --- |
| Submitted task × policy | Pseudonymous matched task ID, assigned arm, task family, repository/environment snapshot, submission and completion times, deadline, acceptance result, time and reason for abandonment, human intervention and review result |
| Attempt and tool call | Parent task/attempt ID, model/version, request ID, cache pool, enqueue/start/finish times, input/output token counts, tool wait, retries and their outcomes |
| Cache event | Pool, timestamp, request ID, opaque block ID and generation, allocation size, fill/reuse/eviction event, cached token count, shared references, and residency tier |
| Pool × accounting interval | Load and queue depth, active/idle provisioned GPU time, measured prefill time, actual charged costs, tool costs, and chosen idle-cost allocation rule |

Use identifiers local to the trial. Shared blocks must have a consistent identity across overlapping calls within their pool. Deduplicate physical residency by block and generation. A cache-hit counter without a reusable block identity can support bounds but cannot resolve which overlapping request reused the held state.

## Run the comparison

1. Calibrate the idle-memory price by load regime. Estimate the incremental cost of retaining state during a controlled idle interval, including displaced capacity, and separately measure the marginal cost of recomputing a prefill token on that stack. Divide cost per 1,000 idle KV token-seconds by cost per prefill token. Show the measurements, units and uncertainty. Avoid charging the same GPU interval twice.
2. Freeze a prediction and both baselines. If two recommendations choose the same physical configuration, record the agreement and reuse that arm. Compare identical eligible arrivals across matched environments. Isolate cache pools across concurrent arms or randomize by pool/time block with a defined warm-up and carryover rule. Preserve queueing, tool waits and overlapping requests.
3. Use offline replay for conditional serving comparisons. Run the full agent on matched repository snapshots if latency changes deadlines, cancellation, retries, or generated work. Keep acceptance checks identical across arms. Review a sampled set of accepted and rejected patches without exposing policy assignment to reviewers.
4. Count every eligible submission, including work that fails, times out, or is abandoned. Record unobserved outcomes explicitly. Reconcile spend to the accounting window and report missing joins by arm. If missing outcomes could change the choice, carry bounds into the decision.

## Score and decide

For each arm report submitted, accepted, on-time, accepted **and** on-time, interventions, total attributable spend, and spend divided by accepted-and-on-time tasks. Count a task once regardless of retries. A zero denominator makes that arm's cost per qualifying task undefined.

Compare the candidate against each baseline using matched task or time-block resampling consistent with assignment. Recompute the ratio of totals in each resample. Report the difference in cost per qualifying task, acceptance and deadline differences, uncertainty, and reversals by predeclared load regime. Report undefined resamples separately.

Recommend adoption only if the comparison clears the agreed saving and quality gates against the relevant feasible alternatives. Recommend a bounded follow-up trial when uncertainty spans the decision threshold and an additional measurement could resolve it. Stop expansion if the simpler policy performs equivalently within the predeclared margin or the value of the decision falls below its measurement cost. Record the actual deployment decision and the owner's reasoning.
