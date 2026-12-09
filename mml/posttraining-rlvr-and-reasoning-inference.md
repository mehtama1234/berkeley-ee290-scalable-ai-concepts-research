# Why is teaching a model to reason mostly a serving speed problem?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** drafts, checker, slowest, idle, guess

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why does training a model to think step by step spend most of its time just waiting on slow answers?

To learn reasoning, a model must write many long drafts and wait for a checker to grade the final answer. While the slowest long draft is still being written, every faster worker sits idle, and if every guess fails, the whole batch teaches nothing. This slows down far less once you cap draft length or refill idle workers with fresh prompts instead of waiting.

## 5-Rung Why-Ladder (Fundamental Limit: `feedback_or_delay`)
1. **What changed:** RL with Verifiable Rewards (RLVR / GRPO via NeMo RL + NeMo Gym) replaces learned reward models with programmatic verifiers over groups of G sampled reasoning rollouts, paired with asynchronous or length-capped rollout serving.
2. **Why it helps:** Deterministic verifiers eliminate preference-proxy hacking on math, code, and GUI tasks, while capping heavy-tailed rollout lengths and decoupling rollout workers prevents 99th-percentile long sequences from stalling the entire GPU training batch.
3. **Why that matters:** Directly confronts the feedback_or_delay limit: delayed end-of-trajectory grading requires generating long sequential chains before any learning signal arrives, and synchronous batch barriers magnify tail delay.
4. **Simple picture:** A classroom quiz where the teacher refuses to grade any paper until the slowest student finishes writing a twenty-page essay, leaving thirty faster students staring at the ceiling.
5. **What would disprove it:** If every reasoning rollout had identical short length and autoregressive decode matched training prefill throughput, rollout generation would stop dominating RL wall-clock time; and if a domain lacks an automated verifier, RLVR cannot run without reintroducing a noisy reward proxy.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A coding interview marathon where a team runs 32 candidates in parallel, waits for the single slowest candidate to finish compiling, and only awards points at the very end—so a prompt where all 32 fail yields zero comparative feedback.
- **Where the analogy breaks:** Human candidates do not share one set of weights that must be synchronized between an inference serving engine (vLLM/SGLang) and a distributed training cluster (FSDP) after every batch.
- **Boundary / counterexample:** RLVR works only where a fast, cheat-proof verifier exists and where prompt difficulty sits in the informative middle range (neither 0% nor 100% pass rate).
- **Transfer puzzle:** A drug-screening lab runs 32 robotic test tubes per tray and refuses to start the next tray until the slowest chemical reaction finishes; 31 tubes finish in 2 minutes while 1 tube takes 40 minutes, and on half the trays all 32 tubes show zero reaction. *Why is the lab's discovery rate collapsing, and what two scheduling and test-selection changes recover throughput?*
  - *Strong answer:* Identifies both the synchronous straggler stall (31 tubes idle 95% of the time) and zero-contrast batch waste; proposes independent tube refilling / timeout caps (async rollouts) and curriculum filtering to target mixed-outcome assays.
  - *Common misconception:* Assumes buying faster pipettes for the 2-minute setup phase will fix the 40-minute tray bottleneck.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **RL with Verifiable Rewards (RLVR / GRPO)** (grading groups of sampled drafts with an automated checker and reinforcing winners), **Rollout Straggler Tail** (the slowest outlier draft that forces all other GPUs to sit idle in synchronous batches), **Zero-Advantage Group Collapse** (wasted batches where every guess fails or every guess passes, giving zero learning contrast)
- **Source:** `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md` (SHA-256: `69de355e12dc3ca2…`)
- **What proof does not establish:** Strong RLVR gains on verifiable math, code, and OSWorld GUI tasks (Nemotron 3 Nano Omni 11.1 to 47.4) do not prove equivalent gains on open-ended writing or judgment tasks lacking deterministic checkers.
