# Training Smaller Models Longer Cuts Lifetime Compute When Serving Dwarfs Training

- **Pinned Source:** `research/deep-surveys/beyond-chinchilla-t2-scaling.md`
- **Pinned Source SHA-256:** `bdc0830fb886cb80a0cc6b76c307dfe91119daaf86c71be0a7048a01ea23cf41`
- **Verification Lab:** `labs/lab12_beyond_chinchilla_t2_scaling.py` (also cross-checked by `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`)
- **Plane:** Plane 2C — Lifetime Cost, Data Limits & Updates
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Training-Only Sizing Ignores Billions of Live Replies and Inflates Total Compute

How big should an AI model be when millions of people will use it every day?

An older rule tries to minimize only the one-time bill to build the model. It picks a large model with many stored learned numbers (parameters) and feeds it a moderate amount of text.

That rule breaks once the model goes live. Every user question forces the computer chips to read and multiply all of those stored numbers again. When a system serves a billion requests, or tries multiple draft answers per question, that repeated serving bill overwhelms the one-time training bill.

Training a smaller model on far more text costs more up front. Yet the smaller model costs much less to run on every future user request.

## Seven Everyday Quantities Anchor Lifecycle Scaling Math

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Stored learned numbers | Parameters ($N$) | The billions of numbers stored in memory that the model multiplies during every text step. |
| Word pieces | Tokens ($D$) | Short chunks of text converted into integer IDs for reading during training or writing during serving. |
| One-time training math | Training FLOPs ($C_{\text{train}}$) | Total multiply-add steps spent building the model, approximated as $6 \times N \times D$. |
| Per-reply serving math | Inference FLOPs ($C_{\text{inf}}$) | Total multiply-add steps spent answering live user requests, approximated as $2 \times N$ per generated word piece. |
| 20-to-1 training rule | Chinchilla scaling ($D = 20N$) | The 2022 rule (Hoffmann et al.) that trains on 20 word pieces per stored number to minimize training cost alone. |
| Extra training on small models | Overtraining | Feeding a smaller model far more than 20 word pieces per stored number to lower future serving cost. |
| Multiple tries at answer time | Test-time scaling (`pass@k`, T2) | Generating $k$ candidate replies for one prompt and picking the best one, optimized jointly with $N$ and $D$. |

## Five Whys Trace Lifecycle Sizing to a Fixed Compute Boundary

1. **Why does a training-optimal model waste total compute in production?**
   Because it picks a large parameter count $N$ that minimizes one-time training cost while ignoring how many times users will run it.
2. **Why does serving a larger model cost so much more over its lifetime?**
   Because generating each output word piece multiplies the active weights, costing about $2 \times N$ math steps per word piece served.
3. **Why does test-time sampling make a large model even more expensive?**
   Because drawing $k$ candidate answers (`pass@k`) multiplies serving math by $k$ on every single user prompt.
4. **Why can a smaller model match quality without keeping that huge serving bill?**
   Because training the smaller model on far more text shifts work into the one-time training phase while shrinking per-request math.
5. **Why does this shift hit a hard ceiling at the bottom? (Fundamental Limit: `boundary_constraint`)**
   A fixed total lifecycle compute budget bounds training, live serving, and test-time sampling together. Moving word pieces into a smaller parameter budget relaxes the recurring per-request math wall until data quality or model capacity saturates.

## Overtraining an 8B Model Drops Serving Share From 32.26% to 4.26%

Two verified studies cited in `research/deep-surveys/beyond-chinchilla-t2-scaling.md` replace training-only rules with lifecycle math:

- **Inference-aware overtraining (Sardana et al., arXiv:2401.00448):** At about 1 billion requests, smaller models trained past 20 word pieces per parameter cut total compute. Across **47 validation runs**, quality kept rising up to **10,000 word pieces per parameter**.
- **Joint test-time optimization (T2 Scaling Laws, arXiv:2604.01411v1, Apr 2026):** This study optimizes parameter count $N$, training text $D$, and test-time samples $k$ together. It spans **more than 100 models** across **12 compute levels**. Under fixed budgets ($C_{\text{train}} = 2.56 \times 10^{19}$, $C_{\text{inf}} = 2 \times 10^9$ FLOPs), Chinchilla models scale non-monotonically once inference counts. Smaller overtrained models beat them across all **8 tested tasks**, and that lead held after post-training.
- **Zero-GPU lab (`labs/lab12_beyond_chinchilla_t2_scaling.py`):** Consider 1 billion requests of 500 word pieces each, with $k = 4$ samples (2 trillion served word pieces). A 70B model at $D = 20N$ spends **32.26%** of total compute on inference. An 8B model trained on 15 trillion word pieces (1,875 per parameter) spends only **4.26%** on inference. It cuts total lifecycle compute by **1.15x** at a nearby proxy loss (**1.9485** vs. **1.9366**).

| Design Choice | Training Math ($C_{\text{train}}$) | Serving Math ($C_{\text{inf}}$, 2T tokens) | Inference Share of Total | Key Tradeoff |
| :--- | :--- | :--- | :--- | :--- |
| Chinchilla 70B ($D = 20N = 1.4\text{T}$) | $5.880 \times 10^{23}$ FLOPs | $2.800 \times 10^{23}$ FLOPs | **32.26%** | Lower upfront training bill, but heavy recurring serving bill (`lab12`). |
| Overtrained 8B ($D = 15\text{T}$, $1875N$) | $7.200 \times 10^{23}$ FLOPs | $3.200 \times 10^{22}$ FLOPs | **4.26%** | Higher upfront training bill, **1.15x** lower total lifecycle compute (`lab12`). |
| Extreme overtraining ($>10{,}000N$) | Very high upfront cost | Lowest per-request math | Very low | Naive extrapolation from small ratios overestimates gains at extreme overtraining. |

## Low Serving Volume or Data Saturation Falsifies Overtraining Gains

This lifecycle rule fails under two measurable conditions:

1. **Tiny serving traffic:** Suppose a model answers very few requests, so inference FLOPs stay far below training FLOPs. Overtraining then wastes upfront compute without paying itself back.
2. **Data-quality saturation:** Suppose unique high-quality text runs out past 10,000 word pieces per parameter. Validation loss would then flatten, and extra training would stop closing the gap with a larger model.

## Pinned Source Hashes and Zero-GPU Lab Bounds Gate Every Claim

- **Pinned Source:** `research/deep-surveys/beyond-chinchilla-t2-scaling.md`
- **Pinned Source SHA-256:** `bdc0830fb886cb80a0cc6b76c307dfe91119daaf86c71be0a7048a01ea23cf41`
- **Verification Lab:** `labs/lab12_beyond_chinchilla_t2_scaling.py`
- **What the source does not prove:** The source summarizes selected sections of arXiv:2401.00448 and arXiv:2604.01411v1. It omits exact task power-law exponents and does not prove linear gains past 10,000 word pieces per parameter.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external held-out tests complete.
