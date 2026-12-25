# Why Reasoning Training Runs Into Serving Bottlenecks and the Boundary Between Sharpening and Discovery

## Evidence Pinning and Review Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture14.txt` (`https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture14.pdf`, 49 slides, Fall 2026)
- **Pinned Source SHA-256:** `e6781d21e230f10e54842626d9bb53e37ff061c567a11f8eb9d9fb6c93943f3a`
- **Inspection Scope:** `complete_source_read`
- **Review Status:** `draft_awaiting_meaning_review`
- **Claims Allowed:** `false`
- **Production Authorized:** `false`

---

## Why Frontier Reasoning Recipes Moved From Sequential Stages to Merged Specialists

In 2016, AlphaGo played Move 37 even though its human-trained policy gave that move a 1-in-10,000 chance. Tree search paired with a value network uncovered that move. Lecture 14 asks whether reinforcement training on a language model can discover genuinely new ideas or mainly sharpens existing habits.

Frontier training recipes shifted rapidly between 2025 and 2026. DeepSeek-R1 ran sequential stages: cold-start imitation, reasoning reinforcement, rejection sampling with imitation, and general reinforcement. Running stages in sequence risked later stages eroding earlier skills.

In 2026, recipes such as DeepSeek-V4, Kimi K3, and GLM-5.2 run separate reinforcement jobs per domain and effort level in parallel. Teams then distill all of those specialists on-policy into one unified release model.

DeepSeek-R1-Zero showed that reinforcement alone against rule-based correctness and format checkers produced long self-checking chains. After roughly 8,000 steps, it began writing "wait", rechecking steps, and fixing mistakes without ever seeing human demonstrations of self-checking.

---

## Why Five Targeted Fixes Replaced Raw Policy Updates

A raw policy gradient gives every text piece in a 10,000-piece answer the exact same credit from a single final 0-or-1 score. Each piece adds random variance, making the raw gradient far too noisy for long chains of thought.

Subtracting a baseline that does not depend on the sampled answer reduces variance without biasing the expected update. Instead of training a second full-size value network, group-relative updates average the scores of a group of samples drawn for the same prompt. Reusing a slow rollout batch for multiple weight updates also requires probability ratios and clipping so no single batch moves probabilities too far.

Across 2025, open recipes converged on five targeted fixes to that clipped group objective. In DAPO on Qwen2.5-32B, stacking these fixes raised AIME 2024 average accuracy across 32 tries from 30 to 50:

1. **Difficulty filtering and dynamic sampling:** Prompts where every sample passes or every sample fails produce zero advantage and waste rollout compute. Recipes filter those groups out and refill batches with partially solved prompts.
2. **Equal per-piece loss averaging:** Dividing each answer's loss by its own length spreads penalties thinly across long wrong answers. Under standard group averaging, wrong answers grew to roughly 2,000 pieces; removing length division cut wrong answers to about 950 pieces at the same reward.
3. **Higher upper clip bound:** A symmetric 0.2 clip lets a 0.5-probability piece reach 0.6 in one batch, while a rare 0.01-probability piece can only reach 0.012. Raising the upper clip to 0.28 prevented entropy collapse and kept exploration alive.
4. **Sequence-level ratios and kept gradients:** Clipping one geometric-mean ratio per whole response stabilized mixture-of-experts runs without routing replay. Capping importance weights without zeroing gradients kept rare reflective words such as "Wait", "However", and "Recheck" active, matching DAPO in half the steps.
5. **Bringing a value model back for slow agents:** Waiting for a full group of slow multi-step agent runs stalls training. GLM-5.2 returned to one rollout per prompt with a value network, beating standard group updates that collapsed near step 160.

---

## Why Large-Scale Reasoning Training Is Mostly a Serving Problem

Reinforcement compute now rivals or exceeds pre-training compute at several labs. DeepSeek-R1 spent roughly 5 percent of pre-training compute on reinforcement, DeepSeek-V3.2 exceeded 10 percent, Grok 4 reached pre-training scale, and Composer 1.5 surpassed pre-training.

In Moonshot's production runs including Kimi K2, generating rollouts consumed 63 percent to 87 percent of every training step. One reinforcement step must run a serving engine, a verifier or sandbox, and a trainer in a tight loop. Four serving bottlenecks dominate that loop:

- **Long-tail stragglers:** Answer lengths in one batch vary by over ten times. The slowest 10 percent of requests took up to half of rollout time. Kimi k1.5 and DeepSeek-V4 cap generation per step and resume unfinished answers in the next step.
- **Weight staleness and pool layout:** Sharing chips between serving and training wastes time swapping memory. Separate pools run concurrently, but produce samples from slightly older weights. Kimi's checkpoint engine updates 1 trillion parameters in under 30 seconds. Asynchronous systems such as AReaL stay near synchronous accuracy up to about 8 weight versions old only by bounding staleness and correcting the update objective.
- **Two engines that disagree:** Fast serving engines use 8-bit or 4-bit precision, different math kernels, and different batch shapes than 16-bit trainers. MiniMax-M1 traced its mismatch to the final output layer. Computing that layer in 32-bit precision raised correlation from 0.987 to 0.997 and enabled reward growth. ScaleRL jumped from 0.52 to 0.61 with the same fix. Nondeterministic top-k selection in sparse attention collapsed GLM-5 entropy until made deterministic, and DeepSeek-V4 built batch-invariant bitwise-identical kernels. Labs cap or zero out remaining disagreed pieces in the loss.
- **Idle agent sandboxes:** Kimi K3 launched 51 million sandboxes from 1.5 million images. Those sandboxes spent up to 98 percent of their lifetime waiting on model generation. Fast startup, memory overcommit, and pause-resume checkpoints become essential serving requirements.

---

## Why Current Evidence Points to Both Sharpening and Bounded Discovery

Open language-model reinforcement dropped both tree search and step-level process graders. Step graders proved easy to game, and the space of text sequences is too vast for tree search. Removing tree search removed the exact mechanism that found AlphaGo's Move 37, leaving exploration limited to what the model itself samples.

Researchers separate sharpening from discovery using multi-try solve rates. Sharpening raises single-try accuracy while large-try accuracy was already near 100 percent. Discovery raises accuracy even when the starting model was given hundreds of tries and never solved the task.

Strong controlled evidence shows substantial sharpening on math benchmarks:

- **Base model wins at many tries:** On AIME 2024 with Qwen-2.5-32B, reinforcement lifted single-try accuracy from 9 percent to 27 percent. Yet at 1,024 tries, the base model solved 90 percent against 83 percent after reinforcement.
- **Pre-existing self-checking:** DeepSeek-V3-Base already wrote "wait" and self-corrected before reinforcement. On a number game, Qwen-2.5-3B already backtracked and reached 50 percent fast, while Llama-3.2-3B lagged until primed with backtracking examples, then jumped to 73 percent.
- **Spurious rewards and opening cues:** On Qwen2.5-Math-7B, random rewards raised MATH-500 by 21.4 points versus 29.1 for true rewards by amplifying code-reasoning habits. Random rewards failed on Llama, OLMo, and uncontaminated synthetic tasks. Simply forcing the opening cue ".\n\nOkay" on OLMo-3-7B lifted MATH-500 from 42 percent to 78 percent, matching reinforcement at 75 percent.
- **Training-free recovery and shrinking diversity:** Power sampling from the base model hit 74.8 percent on MATH-500 versus 78.5 percent for reinforcement. Across runs, accuracy followed an exponential curve in policy entropy and plateaued as entropy fell toward zero. ProRL-1.5B lost 163 reachable correct answers while gaining 36. Because on-policy updates sample from the model itself, reinforcement forgets less than imitation on prior tasks, which also pulls it back from distant exploration.

Counter-evidence shows genuine discovery under long runs and skill composition:

- **Solving previously unsolvable puzzles:** After 2,000 reinforcement steps, ProRL-1.5B moved from 0 percent at every try count to 100 percent at 256 tries. That jump occurred on an unseen planning puzzle.
- **Frontier proof and agent results:** Gemini Deep Think and an OpenAI experimental model both reached 35 of 42 on IMO 2025. DeepSeekMath-V2 scored 118 of 120 on Putnam 2024 against a trained proof verifier. However, none of those frontier announcements published base-model multi-try baselines, leaving the exact split between selection and discovery open.

---

## Five-Whys Causal Chain Down to the Fundamental Limit

1. **Why do many short reasoning reinforcement runs raise single-try accuracy while losing to the base model at 1,024 tries and shrinking answer diversity?**
   Because without tree search, policy-gradient updates can only amplify solution paths that the model already samples with nonzero probability and receives a positive checker score on.
2. **Why does amplifying sampled winning paths shrink diversity and hit an accuracy plateau as training continues?**
   Because repeated updates concentrate probability mass onto a narrow set of high-reward habits, driving generation entropy toward zero until the model stops trying alternative paths.
3. **Why can a prompt that the model never solves produce zero learning signal under group-relative updates?**
   Because if every sampled rollout fails the checker, every sample gets the same zero score, making all group advantages exactly zero and producing no gradient.
4. **Why did labs drop tree search and step-by-step process graders that might have explored low-probability paths?**
   Because the branching factor of text sequences makes tree search intractable, and step-level graders proved easy for the optimizer to game compared with end-of-trajectory checkers.
5. **Why does removing external search leave reasoning reinforcement bound by what the base model can reach within its rollout budget?**
   Because gradient updates cannot reinforce a path that never appears in the sample batch. Discovery therefore depends on nonzero sample support at the edge of current competence.

- **Fundamental Limit:** `sample_support` (coupled with `waiting_or_movement` during rollout generation, where long tails and engine mismatches limit clean samples per step).

---

## Concrete Disproof Test

Take a decontaminated base model whose multi-try pass rate at 1,024 samples is strictly 0 percent on a held-out family of multi-step tasks. Run standard group-relative reinforcement with zero imitation warm-start, zero curriculum stepping stones, and zero external search for 1,000 steps.

If the model achieves non-zero pass rate on those tasks despite starting with strictly zero successful samples in every batch, this causal explanation is wrong. The explanation predicts zero gradient and zero improvement unless either the base model already solves some samples or an intermediate curriculum supplies nonzero sample support.

---

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name |
| --- | --- |
| Text piece | Token |
| Raw policy gradient with no baseline | REINFORCE |
| Group-relative baseline update | Group Relative Policy Optimization (GRPO) |
| Clipped trust-region update | Proximal Policy Optimization (PPO) |
| Raising only the upper probability clip | Clip-Higher (from DAPO) |
| Equal per-piece loss averaging | Token-Level Loss / Dr. GRPO |
| One probability ratio per whole answer | Group Sequence Policy Optimization (GSPO) |
| Capped weight keeping every piece's gradient | Clipped Importance Sampling Policy Optimization (CISPO) |
| Single rollout per prompt with a value network | Single-Rollout Asynchronous Optimization (SAO) |
| Probability mismatch between serving and training | Inference-Training Mismatch / Off-Policy Drift (fixed via FP32 LM head, TIS, IcePop, batch-invariant kernels) |
| Multi-try solve rate | `pass@k` (and single-try `pass@1`) |
| Generation randomness across possible continuations | Policy Entropy (`H`) |
| Staying close to base weights to avoid forgetting | RL's Razor (low KL divergence from base policy) |
