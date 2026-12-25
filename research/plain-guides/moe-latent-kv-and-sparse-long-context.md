# Why Long Chats Run Out of Chip Memory Before Compute — and How Compact Notes and Specialist Routing Fix Both

- **Pinned Source:** `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md`
- **Pinned Source SHA-256:** `2feb0cfb74be0ad74915f0196c230aa7de717a45da82c1dba14fb66e583df97e`
- **Verification Lab:** `labs/lab02_moe_latent_kv_and_sparse_long_context.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Full-Model Math and Growing Chat Notes Quickly Fill Chip Memory

Why do standard AI models run out of chip memory during long chats? Why does storing more knowledge make every single reply slower?

A standard full model (dense Transformer) hits two hard walls. First, every output short word piece multiplies through every stored learned number in the network. Doubling stored knowledge doubles the math needed for every word.

Second, standard word-matching layers save two lookup notes for every past word piece in every layer. At 128,000 to 256,000 word pieces, those saved chat notes completely fill slow main chip memory. That memory wall forces the server to handle far fewer live users at once.

---

## Everyday Words Mapped to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Full-network layer | Dense feed-forward network (FFN) | A layer where every word piece multiplies through all stored numbers ($2N$ math steps per word piece). |
| Saved chat notes | Key-Value cache (KV cache) | Stored lookup vectors from earlier word pieces kept in chip memory so new replies avoid redoing old math. |
| Standard full-head notes | Multi-Head Attention (MHA) | Word matching that saves separate lookup notes for every head and every past word piece. |
| Specialist model parts | Sparse Mixture-of-Experts (MoE) | Splits one big layer into many small specialist networks and wakes up only a few per word piece. |
| Compact shared chat notes | Multi-Head Latent Attention (MLA) | Shrinks each word piece's lookup notes into one tiny shared summary before saving to chip memory. |
| Fixed-size running summary | Hybrid Mamba-Transformer | Replaces most full word-matching layers with fixed-size summary layers and keeps only a few full-recall layers. |
| Penalty-free routing balance | Auxiliary-loss-free load balancing | Keeps specialist workloads even by nudging routing scores directly instead of penalizing the main training score. |

---

## Five Whys: Why Long Chats Collapse How Many Users One Chip Can Serve

1. **Why do standard full models stall or run out of memory on long chats and large knowledge stores?**
   Both their per-word math cost and their saved chat notes grow steadily as the model or chat grows.
2. **Why does storing more knowledge in a full model force extra math on every reply word?**
   Every word piece passes through every stored learned number in a full layer. Total stored numbers directly set the math bill per word.
3. **Why do standard word-matching layers fill chip memory at 128,000 to 256,000 word pieces?**
   Exact recall of any earlier word forces the chip to store growing lookup notes for every user. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py`, one 128,000-word-piece standard chat consumes **240.0 GiB**.
4. **Why does running low on saved-note memory slow down live replies even for short questions?**
   When saved chat notes crowd out chip memory, the server can group only a few users together. Tiny user groups leave math circuits waiting on slow memory wires.
5. **Why can no software tweak remove these ceilings on a standard full model?**
   They enforce a fundamental `boundary_constraint`. Finite chip memory size and linear note growth set hard physical caps on simultaneous users and stored numbers.

---

## Waking Only Needed Specialists Cuts Active Math While Compact Notes Fit Many Long Chats per Chip

### Three Structural Changes Separate Stored Knowledge From Per-Word Cost

- **Wake Up Only Needed Specialist Parts (Mixture-of-Experts):** Replacing one giant layer with many smaller specialists lets total stored numbers grow while active math stays tiny. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py`, a 30-billion-total, 3-billion-active model cuts active math by **10.0x**. DeepSeek-V3 prevents specialist crowding by nudging per-specialist routing scores instead of adding a competing training penalty.
- **Shrink Saved Chat Notes Into One Shared Summary (Multi-Head Latent Attention):** Compressing lookup notes before storing them slashes memory use while keeping detailed word matching. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py` at 128,000 word pieces, standard notes take **240.0 GiB**. Grouped-head notes (GQA-8) take **30.0 GiB**. Compact shared notes drop to **8.44 GiB**, a **28.4x** cut over standard notes. DeepSeek-V3 pairs compact notes with specialist parts, 8-bit numbers, and multi-word prediction. It trains 14.8 trillion word pieces in **2.664 million H800 chip-hours** (**180,000 chip-hours per trillion word pieces**).
- **Replace Most Full-Recall Layers With Fixed-Size Running Summaries (Hybrid Mamba-Transformer):** Swapping most word-matching layers for fixed-size summary layers stops memory from growing with chat length. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py`, a 128,000-word-piece chat drops from **240.0 GiB** to **3.05 GiB**. Running summaries stay fixed in size. Inside a 40 GiB note budget, simultaneous 128,000-word-piece users climb from **0** (standard) to **4** (compact notes) to **13** (mixed summary layers). NVIDIA Nemotron 3 Nano (30B total, about 3B active) handles 256,000-word-piece workflows up to **9x** faster than heavier baselines at matched responsiveness.

### What Each Memory Cut Costs in Chip Capacity, Uneven Routing, or Exact Recall

| Structural Change | Verified Gain | Concrete Cost or Production Reality |
| :--- | :--- | :--- |
| Specialist parts (30B total, 3B active) | 10.0x less active math per word piece (lab02) | All 55.9 GiB of stored numbers must still sit in chip memory; uneven routing causes 2.31x slowest-chip lag (lab02). |
| Compact shared notes (MLA) | 28.4x smaller 128,000-word-piece notes (8.44 GiB vs 240.0 GiB); 4 users in 40 GiB | Adds compression and matrix-folding steps inside word-matching programs. |
| Mixed running-summary layers (Hybrid) | 3.05 GiB notes; 13 users in 40 GiB; up to 9x speed at 256,000 word pieces | Fixed-size summaries compress old history and lose exact word-for-word recall over very long spans. |

---

## How to Prove This Explanation Wrong

Run a 30-billion to 671-billion specialist model for **1 single user at a time** on a memory-limited chip. Every specialist's stored numbers must still fit in chip memory or spill into slower host memory.

Measure per-word reply time against a full model of equal total memory size. Without many users grouped together to share loaded numbers, the specialist model should show minimal speed gain. Uneven specialist routing can even worsen slow outlier replies.

---

## Pinned Sources, Verification Scripts, and Review Limits

- **Pinned Source Path:** `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md`
- **Pinned Source SHA-256:** `2feb0cfb74be0ad74915f0196c230aa7de717a45da82c1dba14fb66e583df97e`
- **Deterministic Lab Anchor:** `labs/lab02_moe_latent_kv_and_sparse_long_context.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain closed until human Meaning Review and external held-out live-serving verification complete.
