# Length-Capped Async Rollouts and Mid-Difficulty Filtering Recover 80.2% Idle Reasoning Chips

- **Pinned Source:** `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md`
- **Pinned Source SHA-256:** `69de355e12dc3ca2a2dcce8a5ce42d666bfbbf9605bc5b6fd645371ca36fa83d`
- **Verification Lab:** `labs/lab05_posttraining_rlvr_and_reasoning_inference.py`
- **Plane:** Plane 3 — Training Models to Reason Without Waiting
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Lockstep Reasoning Batches Leave Training Clusters Idle Waiting on One Slow Answer

Why does teaching an AI model to solve hard math and coding problems leave most graphics chips sitting idle?

Pre-training teaches a model to predict the next word piece across web text, code, and books. Turning that base model into a step-by-step reasoner requires practice with automated pass/fail graders such as unit tests or math checkers.

On every training step, the system writes a group of long practice answers word by word before grading them. Writing one word at a time is slow, and a few answers run far longer than the rest. Every chip in the cluster sits idle waiting for that single slowest answer.

## Seven Everyday Training Terms Anchor Pass/Fail Reasoning Loops

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Example-based tuning | Supervised Fine-Tuning (SFT) | Training a base model on curated chat and tool-use examples to teach format and style. |
| Pass/fail test training | RL with Verifiable Rewards (RLVR) | Updating model weights using exact automated checks (0 or 1) from unit tests, math, or sandboxes. |
| Group-compared test update | Group Relative Policy Optimization (GRPO) | Generating $G$ answers per prompt, scoring each against the group average, and skipping a critic network. |
| Practice reasoning attempt | Rollout | One complete chain-of-thought reply generated token by token from start to end-of-sequence (`<EOS>`). |
| Slowest answer in the batch | Straggler | The single longest rollout in a synchronous batch that blocks grading and weight updates for every chip. |
| Zero-contrast group | Zero-advantage batch | A group of $G$ attempts where all pass or all fail, leaving zero score difference to learn from. |
| Automated grader | Verifier ($r(x, y_i) \in \{0, 1\}$) | Deterministic software (code tests, math checkers, or GUI sandboxes) that grades the final answer. |

## Five Whys Trace Idle Chips and Zero-Signal Groups to Delayed End-of-Answer Grading

1. **Why is reasoning post-training dominated by reply generation instead of weight-update math?**
   Because each step generates $G$ long replies (often 4,000 to 32,000 word pieces) one token at a time, which is memory-bandwidth-bound.
2. **Why do most graphics chips sit idle during those practice rollouts?**
   Because synchronous batches wait for the single longest reply to hit `<EOS>` before grading runs and weights update.
3. **Why can the grader not score an answer early and stop bad attempts?**
   Because deterministic verifiers check only the final answer after thousands of intermediate reasoning tokens finish.
4. **Why do many completed rollout groups still produce zero learning signal?**
   Because all $G$ attempts pass on easy prompts and all fail on hard prompts. The group-relative advantage $A_i = (r_i - \bar{r}) / \sigma_r$ then has zero variance.
5. **Why is this a fundamental constraint? (Fundamental Limit: `feedback_or_delay`)**
   Delayed end-of-trajectory grading couples slow token-by-token generation to sparse final scores. Discovering rare correct chains requires heavy sampling, echoing AlphaGo's Move 37 rated 1-in-10,000 by the base policy (`lecture14.txt`).

## Length Caps Deliver a 3.91x Step Speedup While Difficulty Filtering Cuts Group Waste to 1.0%

Evidence in `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md` and `labs/lab05_posttraining_rlvr_and_reasoning_inference.py` shows where time goes and what removes the stall:

- **Post-training budget shift:** In DeepSeek-V3, post-training used about 0.2% of pre-training compute (5,000 of 2.788 million GPU-hours). In DeepSeek-V3.2, post-training compute **exceeded 10% of pre-training cost**.
- **Sandboxed RLVR gains:** NVIDIA Nemotron 3 Nano Omni pairs **NeMo RL** with **NeMo Gym** (GRPO and MPO). That setup raises OSWorld GUI agent accuracy from **11.1 to 47.4**.
- **Straggler idle math (`lab05`):** In a 32-rollout synchronous batch with mean length **3,172.5** tokens and a **16,000**-token straggler, chips sit **80.2%** idle. Rollout generation consumes **99.2%** of total step wall-clock time.
- **Length capping and async syncing (`lab05`):** Capping rollouts at **4,096** tokens lifts rollout utilization to **55.3%** and speeds up step time by **3.91x**. Teams also refill batches asynchronously across serving engines (vLLM or SGLang) and trainers (FSDP).
- **Mid-difficulty prompt selection (`lab05`):** With group size $G = 8$, overly hard prompts ($p = 0.05$) waste **66.3%** of groups on zero advantage. Selecting mid-difficulty prompts ($p = 0.45$) drops zero-advantage waste to **1.0%**.

| Technique | Measured Effect (Source / `lab05`) | Tradeoff or Failure Mode |
| :--- | :--- | :--- |
| Synchronous uncapped RLVR | **80.2%** GPU idle time; **99.2%** time spent in rollouts (`lab05`). | Simple to synchronize, but one 16,000-token straggler stalls the whole cluster. |
| Length-capped / async rollouts | **3.91x** faster step time; **55.3%** utilization at 4,096 cap (`lab05`). | Needs in-flight weight sync between inference and training engines; caps may cut valid long proofs. |
| Mid-difficulty prompt filtering | Zero-advantage waste drops from **66.3%** ($p=0.05$) to **1.0%** ($p=0.45$) (`lab05`). | Requires continuous difficulty tracking as the model improves. |
| Programmatic sandbox verifiers | Raises OSWorld score from **11.1 to 47.4** (`05-nemotron-nemo-rl-posttraining.md`). | Domains without fast, cheat-proof checkers fall back to noisy preference proxies. |

## Uniform Short Rollouts or Missing Verifiers Falsify the Straggler-Dominated Model

This diagnosis fails under two concrete conditions:

1. **Zero length variance and equal speed:** Suppose every rollout has the same short length and decode matches training prefill speed. Rollout generation would then stop dominating wall-clock RL step time.
2. **Non-verifiable tasks:** If a task lacks a fast deterministic checker, RLVR cannot run directly without reintroducing a learned reward proxy that models can game.

## Pinned Source Hashes and Fixed-Speed Timing Models Gate Every RLVR Claim

- **Pinned Source:** `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md`
- **Pinned Source SHA-256:** `69de355e12dc3ca2a2dcce8a5ce42d666bfbbf9605bc5b6fd645371ca36fa83d`
- **Verification Lab:** `labs/lab05_posttraining_rlvr_and_reasoning_inference.py`
- **What the source does not prove:** `lab05` is a deterministic Zero-GPU timing model with fixed decode (60 tok/s) and update (12,000 tok/s) speeds. It is not a live cluster trace.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external held-out benchmarks complete.
