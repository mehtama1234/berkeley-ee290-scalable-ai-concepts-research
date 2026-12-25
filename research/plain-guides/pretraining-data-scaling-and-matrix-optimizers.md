# Sizing Models for Lifetime Use, Cleaning Text, and Balancing Weight Grids

- **Pinned Source:** `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md`
- **Pinned Source SHA-256:** `52d1a1398756683940183b0a45cdc4bbea3cde48397ead25870ea450354f3ae9`
- **Verification Lab:** `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, `labs/lab12_beyond_chinchilla_t2_scaling.py`, `labs/lab13_mars_muon_optimizers.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Heavy Daily Use Breaks Training-Only Sizing While Limited Fresh Text Caps Every Update Rule

Why do AI labs train smaller models on trillions of extra word pieces instead of following the classic training-only sizing rule? And when does cleaner text beat a better update rule?

The classic sizing rule (Chinchilla scaling) minimizes training math alone. It recommends roughly 20 training word pieces for every stored model number.

That rule breaks in real service for two reasons. First, answering billions of user requests makes daily serving math grow directly with model size.

Second, high-value unique text is finite. Repeating identical web pages brings shrinking gains that no update rule can rescue.

---

## Everyday Words to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Training-only size rule | Chinchilla scaling law ($D \approx 20N$) | Minimizes upfront training math $C_{\text{train}} \approx 6ND$ using $L(N,D) = E + A/N^\alpha + B/D^\beta$. |
| Full-life math budget | Inference-aware / $T^2$ scaling | Counts training plus daily serving and test-time math: $C_{\text{total}} = 6ND + 2N \cdot D_{\text{inf}}$. |
| Shrinking value of repeats | Repetition decay | Error drop per word piece shrinks when the same low-variety text is shown over and over. |
| One-by-one update rule | AdamW optimizer | Adjusts each stored number individually using moving averages of past error slopes. |
| Balanced table update | Muon optimizer (Newton-Schulz) | Reshapes two-dimensional weight-update tables so all independent directions move evenly. |
| Noise-canceling table update | MARS / MARS-M optimizer | Combines sample-jitter cancellation (MARS) with balanced table updates (MARS-M). |
| Multi-stage text cleaning | Deduplication & annealing | Removing duplicate text, filtering weak pages, and finishing training on curated high-signal blends. |

---

## Five Whys Tracing Learning Ceilings Back to Limited Fresh Examples

1. **Why do labs train medium-sized models on 1 trillion to 15 trillion word pieces, far past the classic 20-to-1 rule?**
   Answering billions of user requests or checking multiple draft answers makes daily serving math scale directly with how many numbers the model stores.
2. **Why does shrinking model size and training longer on more text lower full-life cost?**
   A smaller model pays extra training math once, then saves math on every single word it writes for future users.
3. **Why can labs not simply replay the same 1 trillion word pieces forever to keep improving a small model?**
   Modern training consumes **4 to 40 trillion** word pieces. Replaying identical low-variety text supplies far less new evidence than fresh, deduplicated writing.
4. **Why do stronger update rules fail to rescue weak or heavily repeated text collections?**
   An update rule only changes how stored numbers follow error slopes down a hill. It cannot invent missing facts or patterns absent from the text.
5. **Why does learning eventually stall even with balanced table updates and huge chip clusters? (Fundamental Limit: `sample_support`)**
   Limited unique high-signal text caps how much real statistical evidence exists for the model to learn from.

---

## Lifetime Sizing Cuts Total Serving Math While Balanced Grid Updates Speed Learning in Steep Valleys

### Three Verified Levers Align Model Size, Fresh Text, and Balanced Weight Grids

- **Full-life sizing ($T^2$ Scaling Laws, April 2026):** Researchers tested over 100 models across 12 math budgets. When extra answering math is counted, classic training-only checkpoints wobble instead of improving smoothly. Smaller models trained on far more text improve smoothly across all 8 tested tasks.
- **Offline lifetime-sizing checks (`lab04` and `lab12`):** In `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, training-only optimal size is **10.0 billion** numbers (ratio 69.9). At 20 trillion served word pieces, lifetime-optimal size drops to **3.0 billion** numbers so every served reply reads far fewer weights. In `labs/lab12_beyond_chinchilla_t2_scaling.py`, daily serving takes **32.26%** of total math for a 70-billion classic model. For an 8-billion model trained on 15 trillion word pieces, serving takes only **4.26%**. That yields a **1.15x** full-life math savings at nearly matched proxy error (**1.9366** vs **1.9485**).
- **Text cleaning and late-stage refinement:** Leading pipelines blend web text, code, papers, books, and math. They strip duplicates, add synthetic math and textbooks (such as NeMo Curator), and finish on curated high-signal blends. In `lab04`, running 8 passes over 1 trillion unique word pieces yields only **6.59 trillion** effective word pieces (**0.82** repeat yield).
- **Balanced table updates (`lab04` and `lab13`):** One-by-one update rules ignore two-dimensional table shape. Balanced table updates equalize steep and shallow directions, while noise-canceling table updates also strip sample jitter. In `lab04`, balanced table updates reach **0.0083** error on a steep valley problem versus **0.1492** for one-by-one updates (18x lower). In `lab13`, noise-canceling balanced updates reach **0.5361** error versus **0.5494** for plain noisy steps (**1.02x** ratio). Also, `arXiv:2605.06654` (May 2026) finds full follow-up tuning forgets less when it reuses the initial update family.

### Every Learning Lever Trades Upfront Effort Against Daily Serving Cost and Quality

| Design Choice | Verified Measurement | Concrete Cost or Failure Mode |
| :--- | :--- | :--- |
| Training smaller models longer | Shifts 20T serving life from 10B to 3B weights (`lab04`); 1.15x full-life savings in `lab12` | Wastes upfront training math if the model answers very few requests. |
| Duplicate removal + curated finish | Avoids repeat decay (0.82 repeat yield at 8 passes in `lab04`) | Needs heavy offline cleaning pipelines and careful domain-mix tuning. |
| Balanced table updates (Muon / MARS-M) | 0.0083 vs 0.1492 error on steep 2D valley (`lab04`); 0.5361 vs 0.5494 (`lab13`) | Must handle tables split across chips carefully; gains vanish if baseline rules are under-tuned. |

---

## When Rare Use or Endless Fresh Text Breaks Overtraining and Repeat-Decay Claims

Run two controlled tests to check where these rules break:

1. **Rare-use test:** Deploy a model that answers very few requests, such as a one-off internal experiment. Training past 20 word pieces per stored number then wastes total math instead of saving it.
2. **Endless-fresh-text test:** Train on a synthetic stream with zero duplicates and unlimited unique examples. Under that condition, repeat decay disappears completely.

---

## Evidence Boundaries and Review Gates

- **Pinned Source Path:** `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md`
- **Pinned Source SHA-256:** `52d1a1398756683940183b0a45cdc4bbea3cde48397ead25870ea450354f3ae9`
- **Deterministic Lab Anchors:** `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, `labs/lab12_beyond_chinchilla_t2_scaling.py`, `labs/lab13_mars_muon_optimizers.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain false until human Meaning Review and external held-out training runs confirm all sizing and update claims.
