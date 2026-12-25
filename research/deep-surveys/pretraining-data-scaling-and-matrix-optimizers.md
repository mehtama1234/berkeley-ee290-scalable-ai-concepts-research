# Finite Unique Data and Matrix-Aware Updates Redefine Pre-Training Compute Budgets

- **Theme Slug:** `pretraining-data-scaling-and-matrix-optimizers`
- **Fundamental Limit:** `sample_support`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture8.txt` (UC Berkeley EE 290/194 Fall 2026, L8: *Introduction to Pre-Training — Objective, compute budgets, and training stability*, 49 pages)
  - `raw-material/auto-ingested/lecture9.txt` (L9: *Data for Pre-Training — Sources, filtering, repetition, synthetic data, mixtures, and curation at scale*, 51 pages)
  - `raw-material/auto-ingested/lecture10.txt` (L10: *Modern Optimizers and Architectures — Muon at scale, stable optimizers, evaluating optimizer claims*, 55 pages)
  - `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md` (Sardana et al. 2024/2025; $T^2$ Scaling Laws, arXiv:2604.01411, Apr 2026)
  - `raw-material/frontier-sources/04-mars-muon-optimizers.md` (MARS arXiv:2411.10438; MARS-M arXiv:2510.21800)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why does training a smaller model far past Chinchilla's 20-to-1 ratio cut total lifecycle cost, and why do repeated low-diversity samples and scalar optimizers hit diminishing returns?**

## 1. First-Principles Derivation: Scaling Beyond Training-Only FLOPs
For a fixed pre-training compute budget $C_{\text{train}} \approx 6ND$, Chinchilla scaling laws (Hoffmann et al., 2022) model cross-entropy loss as:
$$L(N, D) = E + \frac{A}{N^\alpha} + \frac{B}{D^\beta}$$
yielding a training-compute-optimal ratio of roughly **$D \approx 20N$** (20 word pieces per parameter). However, two physical realities break this training-only optimum (`lecture8.txt`, `03-beyond-chinchilla-t2-scaling.md`):
1. **Serving Amortization & Test-Time Scaling:** Total lifecycle compute is $C_{\text{total}} = 6ND + 2N \cdot D_{\text{inf}}$. When a model serves billions of requests (Sardana et al.) or uses repeated test-time sampling ($k$ attempts for `pass@k` in $T^2$ Scaling Laws, Apr 2026), inference cost scales linearly with $N$. Training a **smaller model on far more word pieces** ($D/N \gg 20$, up to $100\times$–$10{,}000\times$) strictly lowers total cost for a target quality.
2. **Finite Unique Sample Support & Repetition Decay:** Modern pre-training consumes **4–40 trillion word pieces** (`lecture9.txt`), mixing web text, code, papers, books, and math, followed by higher-quality mid-training/annealing stages. Repeating identical low-diversity word pieces yields rapidly diminishing returns compared to fresh, deduplicated, domain-balanced samples.

## 2. Modern Optimizers: Matrix Geometry & Variance Reduction
Standard AdamW maintains scalar per-coordinate second moments, ignoring the 2D matrix structure of linear-layer weights (`lecture10.txt`). Two recent advances reshape pre-training optimization (`04-mars-muon-optimizers.md`):
- **Muon (Matrix Orthogonalization):** Preconditions 2D weight gradients using approximate orthogonalization (Newton-Schulz iterations), equalizing singular values so updates make uniform progress across matrix directions rather than collapsing onto top singular vectors. Scaling Muon across GPUs requires carefully handling weight matrices sharded by FSDP/TP (`lecture10.txt`).
- **MARS & MARS-M (Variance Reduction):** MARS reduces random-batch gradient variance during momentum updates; **MARS-M** (Oct 2025) combines MARS variance reduction with Muon matrix preconditioning, proving a tighter convergence rate to first-order stationary points and achieving lower language-modeling loss.

## 3. Three-Lens Frontier Triangulation
- **Academia:** $T^2$ Scaling Laws (Apr 2026) validate across >100 models and 12 compute levels that Chinchilla-optimal checkpoints exhibit non-monotonic scaling once test-time compute is counted, whereas smaller overtrained models improve monotonically across all 8 tested tasks. Meanwhile, `arXiv:2605.06654` (May 2026) shows full weight adaptation with the *same* optimizer family used in pre-training forgets less.
- **Industrial Lab:** Frontier labs routinely train compact models far past Chinchilla (e.g., 1T–15T+ word pieces on 7B–30B active-parameter models) using multi-stage curation pipelines (deduplication, quality classifiers, synthetic textbooks/math via NeMo Curator) and constant-LR-plus-cooldown schedules instead of fixed-horizon cosine decay.
- **Industry Production Reality:** Optimizer benchmark claims frequently collapse when learning rates, batch sizes, and weight decay are fairly tuned for the AdamW baseline (`lecture10.txt`). Worse, garbage or duplicated data cannot be rescued by a clever optimizer—data curation and mixture weighting consistently move downstream quality more than optimizer swaps.
- **Gap Diagnosis:** Compute-only scaling laws treat every word piece as an i.i.d. fresh sample from an infinite pool; in reality, unique high-signal data is finite, so overtraining without strict deduplication and mixture curation hits a sample-support ceiling.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If a model will only ever be queried a tiny number of times ($D_{\text{inf}} \ll D_{\text{train}}$, e.g., a one-off research ablation), overtraining past $D \approx 20N$ wastes training compute rather than saving total cost; similarly, if a dataset has zero duplicates and infinite unique samples, repetition decay disappears.
- **Verification Lab Anchor:** `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py` computes training-only Chinchilla vs. inference-aware total-lifecycle optimal $(N^*, D^*)$ across serving demand levels, simulates effective unique-sample decay under data repetition, and compares scalar Adam-style vs. orthogonalized matrix updates on an ill-conditioned 2D linear problem.
