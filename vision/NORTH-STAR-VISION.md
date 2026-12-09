# AetherStack North Star

**Help the team operating a coding agent choose the change that lowers the cost of getting an acceptable patch to its user by the promised deadline.** Explain which workloads benefit, where the choice reverses, and what measurement would change the recommendation.

## The capacity review

The afternoon queue is growing. The platform owner can add serving capacity, retain fewer idle KV caches, or ask the agent team to compact context before tool calls. The agent owner can also change verification and retry policy. They share a budget and a deadline. They need to decide what to try before committing capacity or rolling out a new harness.

The choices interact. Retaining KV through a test run can save prefill on the next turn while crowding out another session. A summary can shorten the next prompt and lose a repository constraint that takes several turns to recover. A retry can repair a patch or repeat a correlated mistake. A change can improve a request metric while more users receive late or unacceptable patches.

Start with teams that control both the harness and the serving stack, have reproducible repository snapshots, and can judge patch acceptance. The unit of analysis is the submitted task, including its failed attempts and tool waits. The decision owner signs off on the baseline policy, budget, deadline, acceptance rule, and eligible task population before comparison.

## What current tools answer

| Existing evidence | What it contributes | Question left for the decision owner |
| --- | --- | --- |
| NVIDIA AIConfigurator and Dynamo planner | Hardware-informed configuration search, traffic replay and serving-policy comparisons. The planner documents that better goodput per GPU can coincide with fewer requests meeting their SLA. | Does the serving winner deliver more acceptable patches by the deadline on our task mix? [AIConfigurator](https://developer.nvidia.com/blog/removing-the-guesswork-from-disaggregated-serving/) · [Planner configuration](https://docs.nvidia.com/dynamo/dev/reference/components/planner-configuration) |
| Production KV residency traces | Microsoft documents long intervals during which sessions retain reusable state between model calls. Its memory estimates depend on the assumed model layout. | When do our tool waits make retaining, evicting or recomputing state preferable? [KV residency study](https://arxiv.org/abs/2610.22863) |
| AGSERVE and MLPerf agentic inference | AGSERVE evaluates session cost, latency and quality together. MLCommons describes preserving inter-turn delays and evaluating outputs from the performance run. | Will the ranking transfer to a later workload with our acceptance checks, hardware and deadline? [AGSERVE](https://papers.nips.cc/paper_files/paper/2025/file/04132e28265a355456f86a1c3fec3bcd-Paper-Conference.pdf) · [MLCommons](https://mlcommons.org/2026/07/agentic-inference-for-mlperf-inference/) |

**Research hypothesis.** A recommendation calibrated on earlier coding sessions will reduce the cost of a deployment decision on held-out sessions compared with the team’s existing rule and its serving planner. Prior work motivates the experiment. It supplies no expected percentage saving for this workload.

## What counts as success

Compute **total attributable spend across the cohort divided by the count of distinct tasks that both pass acceptance and finish by their deadline**. Count each submitted task once. Charge failed attempts, retries, paid model calls, tool execution and allocated idle capacity. Use a consistent attribution window and avoid double-counting API fees and underlying GPU expense. With zero qualifying completions the ratio is undefined.

Report the numerator, denominator, all submitted tasks, acceptance rate, deadline attainment and human interventions together. A rejected patch delivered quickly counts toward deadline attainment only. A correct but late patch counts toward acceptance only. Show outcomes by task family, tool-wait duration and traffic regime. Keep the same eligibility rules across policies so dropping difficult tickets cannot manufacture an improvement.

## The experiment that could prove or kill it

1. **Reconstruct a decision.** Collect a partner’s current policy and alternatives, time-stamped arrivals and tool waits, model calls, cache events, resource use, repository snapshots, acceptance outcomes and costs. Public Copilot traces can exercise the replay pipeline. Partner outcomes connect a trace to patch quality and spend. [Azure public traces](https://github.com/Azure/AzurePublicDataset)
2. **Register the prediction.** Fit on an earlier time window. Freeze policy settings, task inclusion, acceptance checks, cost attribution, and the deadline. Before inspecting held-out outcomes, record the predicted winner, the uncertainty, the workload conditions that would reverse it, and the team’s minimum worthwhile gain and maximum acceptable quality loss.
3. **Match the test to the intervention.** Replay recorded arrivals, tool waits and prefixes to estimate capacity or cache-policy effects at fixed demand. Validate queueing and tail latency against observed runs. If the intervention changes the text, retry path, model outputs, or the user’s response to latency, rerun matched tasks from the same repository and environment snapshots. Use repeated runs to capture variability. Review sampled accepted and rejected patches alongside executable tests.
4. **Score the choice.** Compare the incumbent team rule, the serving planner’s recommendation and AetherStack’s choice on a later workload. Compare only policies satisfying the predeclared acceptance and deadline requirements. Report excess spend per qualifying task relative to the best tested feasible policy, with uncertainty across tasks or time blocks. Report an infeasible recommendation as a failure. If evidence cannot distinguish contenders, report that uncertainty and the smallest informative trial.
5. **Make a product decision.** Continue when a held-out advantage clears the team’s predeclared threshold and changes an actual deployment decision. Seek replication on a different workload before generalizing. If simpler methods reach the same decisions within uncertainty, the gain disappears under human review, or evidence collection costs more than the decision is worth, stop the production-platform expansion. Publish where the prediction failed and retain the teaching workbench.

## What the first instrumented public trial established

With four public QuixBugs programs, two repeats, and four cache policies, all 32 submissions finished within 60 seconds. None produced an accepted patch in two attempts. The upstream reference implementations passed all 25 cases in an independent check. First requests overlapped in all 16 paired batches. Native slot selection reused 3,166 prompt positions and consumed 40.89 CPU-seconds for its eight submissions. Immediate eviction reused zero and consumed 83.07 CPU-seconds. Five-minute retention matched native reuse.

**Decision:** keep native slot selection. Every policy has an undefined cost per accepted on-time patch. The experiment demonstrates avoided prefill work. It leaves open whether that work changes delivery cost on tasks an agent can solve. A fresh trial needs an independently calibrated repair agent and untouched evaluation tasks. Production validation still requires observed deployment prices, queue pressure, acceptance criteria, and a team's incumbent and planner choices. [Registered public protocol](../app/frontend/public/static-data/experiments/public-patch-trial/protocol.md) · [Measured task and call ledger](../app/frontend/public/static-data/experiments/public-patch-trial/public-trial.json)

## Held-out public cache-policy decision

We froze a 7B repair harness after it passed six of eight calibration programs, including one recovered retry. We then ran 48 fresh tasks in 12 matched four-task batches. All four policies shared a two-slot allocator. Test execution produced the inter-turn waits. Each task had a 180-second deadline, with one retry permitted.

| Policy | Accepted on time / submitted | Accepted | On time | Retries | Runner seconds per qualifying patch |
| --- | ---: | ---: | ---: | ---: | ---: |
| Shared LRU | 36 / 48 | 37 | 45 | 17 | 40.83 |
| Smallest-cache planner | 35 / 48 | 36 | 43 | 18 | 43.67 |
| Immediate eviction | 36 / 48 | 37 | 44 | 17 | 41.28 |
| 30-second protection | 36 / 48 | 37 | 43 | 17 | 40.58 |

**Decision.** Keep shared LRU for this public CPU workload. Neither fixed policy cleared the registered adoption gate.

- Immediate eviction versus Shared LRU changed reserved runner seconds per qualifying patch by +1.1% (paired 95% block-bootstrap interval -0.9% to +3.6%).
- Immediate eviction versus Smallest-cache planner changed reserved runner seconds per qualifying patch by -5.5% (paired 95% block-bootstrap interval -15.7% to +2.5%).
- 30-second protection versus Shared LRU changed reserved runner seconds per qualifying patch by -0.6% (paired 95% block-bootstrap interval -3.8% to +3.5%).
- 30-second protection versus Smallest-cache planner changed reserved runner seconds per qualifying patch by -7.1% (paired 95% block-bootstrap interval -16.9% to -0.8%).

Every buggy original failed and every reference passed its upstream tests.
The runner fee for this public CPU experiment was zero. A GPU or production decision still requires actual hardware charges, workload arrivals, deadlines and acceptance outcomes, plus the operator's incumbent and planner configurations. The public experiment uses a reproducible LRU baseline and a smallest-cache planner.

[Measurement run](https://github.com/mehtama1234/berkeley-ee290-scalable-ai-concepts-research/actions/runs/47009002798) · [Frozen protocol](../app/frontend/public/static-data/experiments/contended-repair/protocol.md) · [Scored results](../app/frontend/public/static-data/experiments/contended-repair/score.json)

## Role of the workbench and the five planes

The shipped workbench supports experiment design. The decision view routes an intervention to the appropriate test and computes a descriptive outcome from user-entered cohort totals. The eight Zero-GPU labs isolate mechanisms and reversible breakpoints. Their inputs can explain a direction of change. Production p99, acceptance, and realized spend require workload measurements. Source hashes establish provenance. Held-out predictions test validity.

Serving and harness are the first pair to investigate. Bring in the runtime when measurements identify a memory or kernel limit. Bring in training and RLVR when a partner controls those decisions and the observed workload makes them material. The architecture below maps candidate handoffs for that longer research program.

```mermaid
flowchart LR
    P4[Serving] -->|"Serving volume and context distribution"| P2[Training fabric]
    P2 -->|"Checkpoint and KV layout"| P1[Kernel runtime]
    P1 -->|"Kernel and memory behavior"| P4
    P4 -->|"Available rollout capacity"| P3[Post-training]
    P3 -->|"Updated reasoning weights"| P4
    P4 -->|"Latency and available context"| P5[Agent harness]
    P5 -->|"Reviewed verifier failures"| P3
```

The research deliverable is a public record of predictions made before measurement, outcomes observed afterward, and conditions under which an apparently convincing recommendation reversed.

## End-state: a decision-quality loop

AetherStack is successful when an operator can bring a concrete coding-agent deployment decision to the workbench and leave with a reproducible, reviewable choice. The packet names the eligible workload, incumbent and serving-planner policies, acceptance checks, deadline, resource limits, cost attribution, predicted winner, uncertainty, and the preregistered condition that would reverse the decision. Each claim links to its source ledger or stays explicitly modeled or proposed.

The loop connects six steps without collapsing research evidence into deployment authority:

1. **Register the decision.** The decision owner and data steward approve the task population, data rights, acceptance and deadline rules, cost boundary, and candidate policies before outcomes are examined.
2. **Prepare comparable evidence.** AetherStack verifies source hashes and run provenance, reconciles eligible-task denominators, and marks incompatible populations or metrics as non-comparable.
3. **Predict before testing.** The system records the expected winner, uncertainty, adoption threshold, quality and deadline floors, and reversal condition before the held-out run.
4. **Measure delivered work.** A permissioned trial records every task, attempt, human intervention, acceptance result, deadline result, and attributable cost for the incumbent, serving planner, and AetherStack policy.
5. **Make a bounded recommendation.** The workbench reports whether the preregistered gate cleared. A human operator decides whether to act; recommendation output does not deploy or change policy by itself.
6. **Learn or stop.** Replication on a different workload tests transfer. If the result is inconclusive, fails the gate, or does not change an operator decision, AetherStack reports the limit and keeps the workbench in research use.

Team use requires a second, independent completion gate: provider-backed user identity; distinct, least-privilege service identities with encrypted transport; tenant boundaries for private tasks, decision records, queues, traces, caches, and evidence visibility; and audit retention protected from application and database administrators. Public source material remains shared and immutable. Private data stays within its tenant boundary and follows explicit retention and deletion rules. Loopback networking, a shared service token, a hash-linked local audit file, or a record identifier alone does not satisfy this gate.

**Product success is not a benchmark win.** It requires a preregistered, held-out, permissioned operator comparison where acceptable patches meet the team's deadline and quality floors, attributable cost and uncertainty clear the decision rule against both the incumbent and serving planner, and the result changes a real decision. Report the reversal condition and seek replication before generalizing. Until then, label results by evidence class, make no production rollout claim, and preserve the option to stop.

The current implementation and the concrete gates still open toward this end-state are tracked in [`AETHERSTACK-END-TO-END-ROADMAP.md`](AETHERSTACK-END-TO-END-ROADMAP.md).
