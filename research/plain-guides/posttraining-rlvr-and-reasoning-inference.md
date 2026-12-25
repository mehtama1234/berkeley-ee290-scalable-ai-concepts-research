# Why One Endless Reasoning Answer Freezes an Entire Training Fleet — and How Capped Practice Fixes It

- **Pinned Source:** `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md`
- **Pinned Source SHA-256:** `3bb0ddc9140ecd29e68bf57d1f6247791a2b7f7f36a0e42a7418365bda9c9254`
- **Verification Lab:** `labs/lab05_posttraining_rlvr_and_reasoning_inference.py`
- **Plane:** Plane 3 — Training Models to Reason Without Waiting
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Waiting for One Slow Practice Answer Leaves Entire Training Clusters Sitting Idle

Why does teaching an AI model to solve hard math and coding problems leave most computing chips sitting idle?

Initial training teaches a model to predict the next word piece across web text, code, and books. Turning that base model into a careful problem solver requires practice with automatic pass-or-fail graders, such as code tests or math checkers.

On every practice round, the system writes a group of long draft answers one word piece at a time before grading them. Writing one piece at a time is slow, and a few drafts run far longer than the rest.

When all chips wait in lockstep for the single slowest draft to finish, almost every chip sits idle.

## Everyday Words to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Example-based tuning | Supervised Fine-Tuning (SFT) | Training a base model on curated chat and tool examples to teach format and style. |
| Pass-or-fail practice training | RL with Verifiable Rewards (RLVR) | Updating model weights using exact automated 0-or-1 scores from code tests, math checkers, or sandboxes. |
| Group-compared update | Group Relative Policy Optimization (GRPO) | Generating a group of answers per prompt, scoring each against the group average, and skipping a critic model. |
| Practice reasoning draft | Rollout | One full step-by-step reply written one word piece at a time until the stop marker (`<EOS>`). |
| Slowest draft in the round | Straggler | The single longest practice reply in a lockstep batch that blocks grading and updates for every chip. |
| Zero-contrast group | Zero-advantage batch | A group of practice drafts where all pass or all fail, leaving zero score gap to learn from. |
| Automatic answer checker | Verifier ($r(x, y_i) \in \{0, 1\}$) | Deterministic software (code tests, math checkers, or desktop sandboxes) that grades the finished answer. |

## Five Whys Tracing Idle Chips and Wasted Practice Back to Delayed Final Grading

1. **Why does reasoning training spend almost all its time writing practice answers instead of updating model numbers?**
   Each round writes a group of long replies, often 4,000 to 32,000 word pieces each, one piece at a time. That word-by-word writing is limited by chip memory speed rather than math speed.
2. **Why do most computing chips sit idle during those practice rounds?**
   Lockstep rounds wait for the single longest draft to hit its stop marker before grading starts and model numbers update.
3. **Why can the automatic grader not score a draft early and stop wrong paths halfway through?**
   Exact checkers only grade the finished answer after thousands of intermediate reasoning steps are already written.
4. **Why do many finished practice groups still teach the model nothing at all?**
   Every draft passes on easy prompts and every draft fails on overly hard prompts. With no pass-versus-fail contrast inside the group, the learning signal equals zero.
5. **Why is this a hard system constraint? (Fundamental Limit: `feedback_or_delay`)**
   Waiting until the end of a long draft ties slow word-by-word writing to sparse final scores. Finding rare correct paths takes heavy sampling, echoing AlphaGo's Move 37 rated 1-in-10,000 by its base model (`lecture14.txt`).

## Length Limits End Straggler Waits While Medium-Difficulty Problems Stop Zero-Signal Batches

Pinned evidence in `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md` and `labs/lab05_posttraining_rlvr_and_reasoning_inference.py` shows where time goes and what removes the stall:

- **Rising reasoning-training share:** In DeepSeek-V3, post-training used about 0.2% of initial training compute (5,000 of 2.788 million chip-hours). In DeepSeek-V3.2, post-training compute **exceeded 10% of initial training cost**.
- **Sandboxed practice gains:** NVIDIA Nemotron 3 Nano Omni pairs NeMo RL with NeMo Gym (group-compared updates). That setup raises OSWorld desktop-agent task accuracy from **11.1 to 47.4**.
- **Slowest-draft idle math (`lab05`):** A 32-draft lockstep round averages **3,172.5** word pieces with one **16,000**-piece straggler. Finished chips sit idle waiting for that heavy-tail trace, and draft writing consumes **99.2%** of step time.
- **Length limits and continuous refilling (`lab05`):** Capping practice drafts at **4,096** word pieces lifts chip use to **55.3%**. Step time then tracks typical draft lengths instead of one runaway straggler. Teams also refill rounds continuously between serving engines (vLLM or SGLang) and trainers (FSDP).
- **Picking medium-difficulty problems (`lab05`):** With 8 drafts per prompt, overly hard prompts (5% pass rate) waste **66.3%** of groups on zero contrast. Picking medium-difficulty prompts (45% pass rate) cuts zero-contrast waste to **1.0%**.

| Practice Strategy | Measured Effect (Source / `lab05`) | Concrete Tradeoff or Failure Mode |
| :--- | :--- | :--- |
| Lockstep uncapped practice | Heavy-tail stragglers stall finished chips; **99.2%** time spent writing drafts (`lab05`). | Simple to coordinate, but one 16,000-piece draft stalls the whole cluster. |
| Length-capped / continuous refill | Step time tracks typical draft length; **55.3%** chip use at 4,096 cap (`lab05`). | Needs live weight syncing between writers and trainers; caps may cut valid long proofs. |
| Medium-difficulty prompt selection | Zero-contrast waste drops from **66.3%** (5% pass) to **1.0%** (45% pass) (`lab05`). | Requires ongoing difficulty tracking as the model improves over time. |
| Automatic sandbox graders | Raises OSWorld score from **11.1 to 47.4** (`05-nemotron-nemo-rl-posttraining.md`). | Domains without fast, cheat-proof checkers fall back to noisy human-preference proxies. |

## When Short Uniform Answers or Missing Automatic Graders Break This Diagnosis

This diagnosis fails under two measurable conditions:

1. **Equal short lengths and matched speeds:** Suppose every practice draft has the same short length and word writing runs as fast as training math. Draft writing would then stop dominating step time.
2. **No automatic checker:** Without a fast pass-or-fail grader, this training loop cannot run directly. Teams must then fall back to a learned reward proxy that models can game.

## Evidence Boundaries and Review Gates

- **Pinned Source:** `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md`
- **Pinned Source SHA-256:** `3bb0ddc9140ecd29e68bf57d1f6247791a2b7f7f36a0e42a7418365bda9c9254`
- **Verification Lab:** `labs/lab05_posttraining_rlvr_and_reasoning_inference.py`
- **What the source does not prove:** `lab05` is a deterministic offline timing model with fixed writing (60 word pieces/s) and update (12,000 word pieces/s) speeds. It is not a live cluster trace.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external held-out benchmarks complete.
