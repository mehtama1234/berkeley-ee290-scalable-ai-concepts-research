# Inference-Optimal & Test-Time Scaling Laws (Beyond Chinchilla)

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** size, practice, answer, cost, budget

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why is building the biggest brain you can afford during training often the wrong choice once millions of people actually ask it questions?

A larger model costs more every single time someone asks for an answer, and even more when it tries several times. Training a smaller size with far more practice keeps each future answer cheap while still reaching high quality. Total budget should balance practice time against how many answers users will request. This changes the answer whenever serving volume or repeated tries are large compared to training.

## 5-Rung Why-Ladder (Fundamental Limit: `boundary_constraint`)
1. **What changed:** Inference-aware scaling (Sardana et al.) and T2 scaling laws jointly optimize parameter count N, training tokens D, and test-time samples k rather than minimizing training loss at fixed training FLOPs (D = 20N).
2. **Why it helps:** Each parameter in N multiplies the FLOPs and memory traffic of every served token and every repeated sample k, whereas training tokens D are paid only once.
3. **Why that matters:** Under a joint training-plus-inference budget (such as 1B requests or repeated pass@k sampling), shifting compute into overtraining a smaller N avoids the recurring per-query serving wall.
4. **Simple picture:** Hiring a huge moving truck saves one extra trip when you move once, but if you make a thousand daily deliveries, buying a smaller, fuel-saving van and training the driver well costs far less overall.
5. **What would disprove it:** If Chinchilla-optimal D = 20N models beat smaller overtrained models under fixed joint C_train + C_inf budgets across the 8 tested tasks, the explanation is false.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A restaurant buys an oversized commercial oven that bakes one cake slightly faster during setup, but burns triple the electricity on every single customer order all year.
- **Where the analogy breaks:** An oven's electricity cost scales linearly with bake time, whereas a smaller language model must also be trained on orders of magnitude more tokens (up to 10,000 tokens per parameter) to match a larger model's quality.
- **Boundary / counterexample:** If a model is trained only for a handful of internal research evaluations with negligible serving volume, or if high-quality training tokens are exhausted before extreme overtraining, D = 20N remains closer to optimal.
- **Transfer puzzle:** A tutoring app plans to serve 500 million student math checks where the AI tries 8 candidate solutions per problem. Two models have the same training cost: Model A is 10x larger and trained on 20 tokens per weight; Model B is 10x smaller and trained on 2,000 tokens per weight. *Which model fits a fixed combined training-plus-serving budget better, and what happens if the app only runs 100 checks total?*
  - *Strong answer:* Chooses Model B for 500M x 8 checks because per-check cost scales with model size and dwarfs training; notes that for only 100 checks, serving cost is tiny so Model A's training-optimal balance wins.
  - *Common misconception:* Always picks Model A because D = 20N is universally compute-optimal regardless of how many times the model is queried.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Chinchilla-Optimal Ratio (D = 20N)** (balancing size and practice for a one-time training budget only), **Inference-Aware Overtraining** (giving a smaller model far more practice to keep future answers cheap), **T2 Joint Scaling (N, D, k)** (picking size, practice, and repeated tries together under one budget)
- **Source:** `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md` (SHA-256: `146c76d0fdd8d5ba…`)
- **What proof does not establish:** Selected-sections summary does not provide exact power-law exponents for every domain or prove linear gains beyond 10,000 tokens per parameter.
