# Why do teams train smaller models for way longer than classic scaling rules say?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** size, practice, repeats, serving, direction

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why does training a smaller model on far more clean text beat the classic training-only recipe?

Classic rules balance model size and practice only for the one-time training bill, ignoring the huge cost of serving billions of future users. Training a smaller model with far more practice lowers lifetime cost, as long as you feed fresh text instead of stale repeats. Better updates also push every weight direction evenly, but no update rule can rescue a small pool of noisy repeats.

## 5-Rung Why-Ladder (Fundamental Limit: `sample_support`)
1. **What changed:** Inference-aware and test-time (T2) scaling laws shift compute toward smaller models overtrained past 20 tokens/param on multi-stage curated corpora (4-40T tokens), paired with matrix-orthogonalized (Muon) and variance-reduced (MARS/MARS-M) optimizers.
2. **Why it helps:** Overtraining shrinks parameter count N so every future serving query and repeated test-time sample costs proportionally fewer FLOPs, while deduplication preserves unique information per token and matrix orthogonalization equalizes update progress across ill-conditioned singular directions.
3. **Why that matters:** Confronts the sample_support limit: unique high-signal data is finite, and repeating stale tokens hits diminishing returns even when extra compute is available.
4. **Simple picture:** Memorizing the same ten flash cards twenty times gives far less exam skill than studying two hundred distinct practice problems.
5. **What would disprove it:** If a model is trained for a one-off offline run with near-zero serving volume (D_inf << D_train), overtraining past Chinchilla's D=20N wastes total compute; likewise, if a corpus had infinite unique clean tokens, repetition decay would vanish.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A bakery investing extra recipe-testing hours up front to perfect a compact oven that uses half the electricity per loaf across ten million future loaves, instead of buying a giant oven to save one day of testing.
- **Where the analogy breaks:** A baker can always buy more identical flour to keep testing, whereas language models run out of unique human-written text and suffer diminishing returns when repeating the same documents.
- **Boundary / counterexample:** Overtraining only saves total compute when cumulative inference or test-time sampling demand is large relative to training tokens, and degrades once unique data support is exhausted.
- **Transfer puzzle:** An airline builds a new commuter plane that will fly 50,000 trips over 20 years, and engineers debate spending 2x more wind-tunnel design hours to cut fuel burn per flight by 30%, using only 5 recycled flight logs. *Why does extra design time pay off over 50,000 flights, and what fails if those extra design hours only re-run the same 5 flight logs?*
  - *Strong answer:* Shows that 50,000 flights amortize extra design cost (serving beats one-time training), while recycling 5 logs hits a sample-support ceiling with diminishing marginal insight.
  - *Common misconception:* Assumes minimizing upfront design cost minimizes lifetime airline cost, or that re-running 5 logs 100 times equals 500 fresh flights.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Inference-Aware & T2 Scaling Laws** (choosing smaller size and longer practice to minimize combined training plus serving cost), **Repetition Decay** (shrinking value of repeated tokens compared to fresh unique practice), **Muon / MARS-M Matrix Preconditioning** (orthogonalizing 2D weight updates and reducing batch noise so every direction moves steadily)
- **Source:** `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md` (SHA-256: `4d3ffa9f7443367c…`)
- **What proof does not establish:** T2 scaling validations below 1B parameters and optimizer benchmarks on academic budgets do not automatically guarantee identical optimal overtraining ratios at 100B+ scale without accounting for data exhaustion.
