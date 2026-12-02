# berkeley-ee290-scalable-ai-concepts-research — Why is teaching a model to reason mostly a serving speed problem?

# Deep Survey 05: Post-Training Data, RLVR & Why Reasoning RL Is an Inference Problem

- **Theme Slug:** `posttraining-rlvr-and-reasoning-inference`
- **Fundamental Limit:** `feedback_or_delay`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture13.txt` (UC Berkeley EE 290/194 Fall 2026, L13: *Introduction to Post-Training — Structured data, chat templates, tool use, preference tuning, RL with verifiable rewards, and evaluation*, 54 pages)
  - `raw-material/auto-ingested/lecture14.txt` (L14: *Reasoning Models — How reasoning RL is run today, why it is an inference problem, and what it changes in the model*, 49 pages)
  - `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (DeepSeek-V3.2 post-training budget exceeding 10% of pre-training cost)
  - `raw-material/frontier-sources/05-nemotron-nemo-rl-posttraining.md` (NVIDIA Nemotron 3 Nano, NeMo RL, NeMo Gym GRPO/MPO, OSWorld 11.1 -> 47.4)

---

## 1. First-Principles Derivation: Turning a Base Model into a Reasoner
Pre-training teaches next-token prediction over web text, code, and books; post-training specializes that base distribution into an interactive, tool-using, reasoning assistant (`lecture13.txt`). The pipeline splits into two distinct phases:
1. **Supervised Fine-Tuning (SFT) & Preference Tuning (DPO/RLHF):** Teaches chat templates, tool-call schemas, and response style via curated or rejection-sampled synthetic data.
2. **RL with Verifiable Rewards (RLVR / GRPO):** Samples a group of $G$ candidate reasoning trajectories $\{y_1, \dots, y_G\}$ for each prompt $x$, grades each trajectory with a deterministic verifier $r(x, y_i) \in \{0, 1\}$ (unit tests, math equivalence, sandboxed GUI checks in NeMo Gym), computes group-relative advantages $A_i = (r_i - \bar{r}) / \sigma_r$, and updates the policy without needing a learned critic network.

## 2. Why Reasoning RL Is Fundamentally an Inference Problem
As highlighted in `lecture14.txt` (Page 2), modern reasoning RL is dominated not by backpropagation, but by **autoregressive rollout generation**:
- Each training step must generate $G$ long chain-of-thought completions (often 4K–32K tokens each) sequentially, token-by-token—a memory-bandwidth-bound decode workload.
- **The Straggler Tail-Latency Trap:** In synchronous RL batches, the entire GPU cluster must wait for the **single longest rollout** in the batch to hit `<EOS>` before the verifier runs and the gradient step executes. If median rollout length is 1,500 tokens but the 99th-percentile rollout hits 16,000 tokens, GPUs sit mostly idle waiting for stragglers.
- **Delayed Credit Assignment:** Because the verifier scores only the final answer after thousands of reasoning tokens, noisy or sparse rewards (e.g., all $G$ rollouts fail or all pass, yielding zero advantage variance) waste entire rollout batches.

## 3. Three-Lens Frontier Triangulation
- **Academia:** RLVR replaces reward-model hacking with exact programmatic checks on math/code/logic, but formalizes a new bottleneck: delayed end-of-trajectory feedback requires many samples to discover rare high-reward chains (echoing AlphaGo's Move 37 rated 1-in-10,000 by the base policy, `lecture14.txt` Page 3).
- **Industrial Lab:** Post-training compute has shifted from ~0.2% of pre-training in DeepSeek-V3 (5K of 2.788M GPU-hours) to **exceeding 10% of pre-training cost** in DeepSeek-V3.2 (`02-deepseek-v3-mla-moe-fp8.md`). NVIDIA's **Nemotron 3 Nano Omni** uses **NeMo RL + NeMo Gym** (GRPO/MPO) to jump OSWorld GUI agent accuracy from **11.1 to 47.4** (`05-nemotron-nemo-rl-posttraining.md`).
- **Industry Production Reality:** Teams building RL post-training pipelines spend most engineering effort on asynchronous/in-flight weight syncing between inference engines (vLLM/SGLang) and training engines (FSDP/NeMo AutoModel), rollout length capping, and building reliable sandboxed verifiers that cannot be gamed by reward-hacking code.
- **Gap Diagnosis:** Treating RLVR as a pure loss-function tweak misses the systems reality: throughput is bounded by inference rollout stragglers, and capability is bounded by verifier coverage—domains without fast, cheat-proof verifiers still fall back to noisy preference proxies.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If all rollouts in a batch had identical short lengths (zero length variance) and inference decode speed matched training prefill throughput, rollout generation would no longer dominate wall-clock RL step time; likewise, if a task lacks a verifiable checker, RLVR cannot be applied directly without introducing a learned reward proxy.
- **Zero-GPU Lab Anchor:** `labs/lab05_posttraining_rlvr_and_reasoning_inference.py` simulates synchronous vs. async/capped RLVR rollout batches under heavy-tailed reasoning lengths, measures GPU idle fraction from stragglers, and quantifies zero-advantage batch waste when pass rates are too low or too high.

---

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
