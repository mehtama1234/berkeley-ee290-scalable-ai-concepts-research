# Serving-Aware Overtraining, Fresh Data Curation, and Matrix Optimizers Govern Pre-Training Scale

- **Pinned Source:** `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md`
- **Pinned Source SHA-256:** `4d3ffa9f7443367c8799388b20b8b77d8d266a79ce5c1d48ba1b84113035e52a`
- **Verification Lab:** `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, `labs/lab12_beyond_chinchilla_t2_scaling.py`, `labs/lab13_mars_muon_optimizers.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Serving Traffic Breaks Training-Only Sizing While Finite Unique Text Limits Every Optimizer

Why do AI labs train smaller models on trillions of extra word pieces (tokens) instead of following the classic training-only size rule? When does a new optimizer beat data cleaning?

Classic scaling laws (Chinchilla) minimize training math alone. They recommend training on about 20 tokens per model weight ($D \approx 20N$).

That rule breaks in real deployments for two reasons. First, serving billions of queries or running multiple test-time attempts makes serving math grow linearly with model size. Second, high-signal unique text is finite, so repeating identical web text yields shrinking gains that no optimizer swap can fix.

---

## Seven Everyday Pre-Training Terms Anchor Scaling Budgets, Data Decay, and Matrix Updates

| Everyday Phrase | Technical Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Training-only size rule | Chinchilla scaling law ($D \approx 20N$) | Minimizes pre-training compute $C_{\text{train}} \approx 6ND$ using $L(N,D) = E + A/N^\alpha + B/D^\beta$. |
| Full-life compute budget | Inference-aware / $T^2$ scaling | Counts training plus serving and test-time compute: $C_{\text{total}} = 6ND + 2N \cdot D_{\text{inf}}$. |
| Shrinking value of repeats | Repetition decay | Loss improvement per token drops when the same low-diversity samples are repeated across epochs. |
| Per-weight update rule | AdamW optimizer | Adjusts each individual weight using scalar averages of its past gradients and squared gradients. |
| Matrix-shape update rule | Muon optimizer (Newton-Schulz) | Orthogonalizes 2D weight-gradient matrices so updates make even progress across all matrix directions. |
| Noise-reduced matrix update | MARS / MARS-M optimizer | Combines minibatch gradient variance reduction (MARS) with Muon matrix orthogonalization (MARS-M). |
| Multi-stage data cleaning | Deduplication & annealing | Removing duplicate text, filtering quality, and finishing training on high-signal curated mixtures. |

---

## Five Whys Trace Pre-Training Ceilings to Finite Unique Data Support

1. **Why do frontier labs train 7B-to-30B models on 1 trillion to 15+ trillion tokens—far past the 20-tokens-per-parameter rule?**
   Serving billions of queries or running multiple test-time attempts (`pass@k`) makes inference compute scale linearly with parameter count $N$.
2. **Why does shrinking model size $N$ and training longer on more tokens $D$ lower total cost?**
   A smaller overtrained model pays extra training math once, then saves $2N$ math steps on every single future served token.
3. **Why can labs not simply repeat the same 1 trillion tokens indefinitely to keep improving a small model?**
   Modern pre-training consumes **4 to 40 trillion tokens**. Repeating identical low-diversity samples provides far less new information than fresh, deduplicated samples.
4. **Why do optimizer swaps fail to rescue weak or duplicated training datasets?**
   An optimizer only changes how weight updates move down the loss surface. It cannot create new facts or patterns missing from the training corpus.
5. **Why does scaling eventually stall even with better matrix optimizers and larger GPU clusters?**
   It hits the fundamental limit of `sample_support`: finite unique high-signal data bounds how much statistical evidence exists for the model to learn.

---

## Lifecycle Sizing Saves 2.16x Compute While Matrix Optimizers Cut Ill-Conditioned Loss 18x

### Three Verified Levers Align Model Size, Data Freshness, and Matrix Geometry

- **Inference-Aware & $T^2$ Scaling:** $T^2$ Scaling Laws (April 2026) tested over 100 models across 12 compute levels. When test-time compute is counted, Chinchilla checkpoints scale non-monotonically. Smaller overtrained models improve monotonically across all 8 tested tasks. In `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, training-only optimal size is **10.0B** parameters ($D/N = 69.9$). At 20 trillion serving tokens, lifecycle-optimal size drops to **3.0B** parameters ($D/N = 1560.2$), saving **2.16x** total compute. In `labs/lab12_beyond_chinchilla_t2_scaling.py`, inference takes **32.26%** of total compute for a 70B Chinchilla model. For an 8B model trained on 15T tokens, inference takes only **4.26%**. That yields a **1.15x** lifecycle compute advantage at nearly matched proxy loss (**1.9366** vs **1.9485**).
- **Data Curation, Deduplication & Annealing:** Frontier pipelines mix web text, code, papers, books, and math. They remove duplicates, add synthetic math and textbooks (e.g., NeMo Curator), and finish with high-quality annealing and cooldown schedules. In `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, running 8 epochs over 1T unique tokens yields only **6.59T** effective tokens (**0.82** repetition efficiency).
- **Matrix-Aware Optimizers (Muon & MARS-M):** Standard AdamW ignores 2D matrix geometry. Muon equalizes singular values of 2D gradients via Newton-Schulz iterations; MARS-M combines gradient variance reduction with Muon preconditioning. In `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, matrix updates reach **0.0083** loss on a tough 2D problem versus **0.1492** for scalar Adam. In `labs/lab13_mars_muon_optimizers.py`, MARS-M reaches **0.5361** loss versus **0.5494** for noisy SGD (**1.02x** ratio). Also, `arXiv:2605.06654` (May 2026) finds full fine-tuning forgets less when it uses the same optimizer family used in pre-training.

### Every Pre-Training Lever Trades Upfront Compute or Pipeline Cost Against Serving and Quality Gains

| Design Choice | Verified Measurement | Concrete Cost or Failure Mode |
| :--- | :--- | :--- |
| Overtraining smaller models ($D/N \gg 20$) | Saves 2.16x lifecycle compute at 20T serving tokens (lab04); 1.15x in lab12 | Wastes upfront training compute if the model is queried rarely ($D_{\text{inf}} \ll D_{\text{train}}$). |
| Deduplication + multi-stage curation | Avoids repetition decay (0.82 efficiency at 8 epochs in lab04) | Requires heavy offline data pipelines and domain mixture tuning. |
| Matrix optimizers (Muon / MARS-M) | 0.0083 vs 0.1492 loss on ill-conditioned 2D problem (lab04); 0.5361 vs 0.5494 (lab13) | Must handle FSDP/TP sharded matrices carefully; claims vanish if AdamW baselines are under-tuned. |

---

## Rare Queries or Infinite Unique Streams Falsify Overtraining and Repetition-Decay Claims

Run two controlled tests:

1. Deploy a model that is queried only a tiny number of times ($D_{\text{inf}} \ll D_{\text{train}}$, such as a one-off research ablation). Under this condition, overtraining past $D \approx 20N$ should waste total compute rather than reduce it.
2. Train on a synthetic stream with zero duplicates and infinite unique samples. Under this condition, repetition decay should disappear completely.

---

## Pinned Source Hashes and Three Offline Labs Gate Every Pre-Training Claim

- **Pinned Source Path:** `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md`
- **Pinned Source SHA-256:** `4d3ffa9f7443367c8799388b20b8b77d8d266a79ce5c1d48ba1b84113035e52a`
- **Deterministic Lab Anchors:** `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, `labs/lab12_beyond_chinchilla_t2_scaling.py`, `labs/lab13_mars_muon_optimizers.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain false until human Meaning Review and external held-out training runs verify all scaling and optimizer claims.
