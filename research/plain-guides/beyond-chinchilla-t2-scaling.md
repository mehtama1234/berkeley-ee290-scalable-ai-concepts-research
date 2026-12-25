# Why Training Smaller Models on More Text Cuts Lifetime Math When Live Replies Dwarf Training

- **Pinned Source:** `research/deep-surveys/beyond-chinchilla-t2-scaling.md`
- **Pinned Source SHA-256:** `07ebe9b3fe1b884450539e73ed0078f22ba01c805cebe097f29214ea4a5af6ce`
- **Verification Lab:** `labs/lab12_beyond_chinchilla_t2_scaling.py` (also cross-checked by `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`)
- **Plane:** Plane 2C — Lifetime Cost, Data Limits & Updates
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Sizing Only for One-Time Training Ignores Billions of Live Replies

How large should an AI model be when millions of people will ask it questions every day?

An older sizing rule minimizes only the one-time bill to build the model. It picks a large model with many stored learned numbers and feeds it a moderate pile of reading text.

That rule breaks once the model goes live. Every single user reply forces the chips to read and multiply all of those stored numbers again. When a live service handles a billion requests, or tests several draft answers per question, that recurring serving bill swamps the one-time training bill.

Training a smaller model on far more text costs more up front. Yet that smaller model costs far less to run on every future user question.

---

## Everyday Words Mapped to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Stored learned numbers | Parameters ($N$) | The billions of learned weights stored in memory that the chip multiplies during every text step. |
| Short word pieces | Tokens ($D$) | Short chunks of text turned into numbers for reading during training or writing during live replies. |
| One-time training math | Training FLOPs ($C_{\text{train}}$) | Total multiply-add steps spent building the model, approximated as $6 \times N \times D$. |
| Per-reply serving math | Inference FLOPs ($C_{\text{inf}}$) | Total multiply-add steps spent answering live users, approximated as $2 \times N$ per generated word piece. |
| 20-to-1 training rule | Chinchilla scaling ($D = 20N$) | The 2022 rule (Hoffmann et al.) that reads 20 word pieces per stored number to minimize training alone. |
| Heavy training on small models | Overtraining | Feeding a smaller model far more than 20 word pieces per stored number to shrink future serving cost. |
| Extra draft tries per question | Test-time scaling (`pass@k`, T2) | Writing $k$ draft replies for one prompt and picking the best one, sized jointly with $N$ and $D$. |

---

## Five Whys: Why a Training-Optimal Model Wastes Lifetime Math in Real Use

1. **Why does a model sized for the cheapest training run waste total math once deployed?**
   Because it chooses a large count of stored learned numbers to cut one-time training cost while ignoring how many times users will run it.
2. **Why does answering live users with a larger model cost so much more over its lifetime?**
   Because writing every single output word piece multiplies through every active stored number, costing about twice the stored number count per word piece.
3. **Why does trying several draft answers per question make a large model even costlier?**
   Because writing multiple candidate drafts multiplies live serving math by the number of drafts on every single user prompt.
4. **Why can a smaller model keep strong answer quality without carrying that huge serving bill?**
   Because feeding the smaller model far more reading text shifts math into the one-time training phase while shrinking per-reply math.
5. **Why does this tradeoff hit a hard wall at the bottom?**
   It hits a fundamental `boundary_constraint`. One fixed lifetime math budget bounds training, live replies, and draft retries together until fresh text quality or model capacity tops out.

---

## Why Spending Extra Training Time on a Smaller Model Pays Off Every Time Users Ask a Question

### Three Verified Findings Replace One-Time Training Rules With Lifetime Math

- **Live-Traffic Sizing (Sardana et al., arXiv:2401.00448):** At 1 billion live requests, smaller models trained past 20 word pieces per stored number cut total math. Across **47 validation runs**, answer quality kept climbing up to **10,000 word pieces per stored number**.
- **Joint Multi-Try Sizing (T2, arXiv:2604.01411v1):** This study sizes model size, text volume, and draft tries across **100+ models** and **12 compute levels**. Under fixed budgets (2.56e19 training steps and 2e9 reply steps), 20-to-1 models stop scaling smoothly once live replies count. Smaller heavily-trained models beat them across all **8 tested tasks**, and that lead held after final tuning.
- **Offline Lab (`labs/lab12_beyond_chinchilla_t2_scaling.py`):** Consider 1 billion requests of 500 word pieces each with 4 tries (2 trillion served pieces). A 70-billion-number model at 20-to-1 spends **32.26%** of its total math on live replies. An 8-billion-number model trained on 15 trillion word pieces (1,875 per stored number) spends only **4.26%** on live replies. It cuts total lifetime math by **1.15x** at a nearly matched proxy error (**1.9485** vs. **1.9366**).

### What Each Sizing Choice Spends Up Front Versus Over Its Lifetime

| Sizing Choice | One-Time Training Math | Live Serving Math (2T Word Pieces) | Serving Share of Total | Key Tradeoff |
| :--- | :--- | :--- | :--- | :--- |
| 20-to-1 70B model ($1.4\text{T}$ word pieces) | $5.880 \times 10^{23}$ steps | $2.800 \times 10^{23}$ steps | **32.26%** | Lower upfront training bill, but heavy recurring live serving bill (`lab12`). |
| Heavily trained 8B model ($15\text{T}$ word pieces) | $7.200 \times 10^{23}$ steps | $3.200 \times 10^{22}$ steps | **4.26%** | Higher upfront training bill, **1.15x** lower total lifetime math (`lab12`). |
| Extreme heavy training ($>10{,}000$ per number) | Very high upfront bill | Lowest per-reply math | Very low | Simple formulas from small ratios overestimate gains past extreme training lengths. |

---

## How to Prove This Explanation Wrong

This lifetime sizing rule fails under two measurable conditions:

1. **Very low live traffic:** Suppose a model answers very few real questions, so live serving math stays tiny compared to training math. Extra upfront training then wastes compute without paying itself back.
2. **Fresh reading text runs out:** Suppose unique high-quality text runs dry past 10,000 word pieces per stored number. Test error would flatten out, and extra training would stop closing the gap with a larger model.

---

## Pinned Sources, Verification Scripts, and Review Limits

- **Pinned Source:** `research/deep-surveys/beyond-chinchilla-t2-scaling.md`
- **Pinned Source SHA-256:** `07ebe9b3fe1b884450539e73ed0078f22ba01c805cebe097f29214ea4a5af6ce`
- **Verification Lab:** `labs/lab12_beyond_chinchilla_t2_scaling.py`
- **What the source does not prove:** The source summarizes selected sections of arXiv:2401.00448 and arXiv:2604.01411v1. It omits exact task scaling curves and does not prove steady gains past 10,000 word pieces per stored number.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human Meaning Review and external held-out tests complete.
