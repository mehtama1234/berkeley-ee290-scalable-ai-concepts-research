# berkeley-ee290-scalable-ai-concepts-research — Collection: research

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-21`) | Files: 1

## Source: `research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`

# Scalable AI Systems: Plain-Language Research & Problem-Solution Atlas

> **Evidence and governance boundary:** Every topic, equation, and number below is pinned to local files in this repository. Those files are `research/deep-surveys/`, `mml/`, `labs/lab01`–`lab13`, `site/unit-1.html`–`unit-8.html`, and `data/exports/lab-verification-results.json`. All 12 plain-language concept packets (`mml/`) remain `draft_awaiting_meaning_review` with `claims_allowed: false`. All lab numbers come from fixed-input Zero-GPU math scripts, not live multi-server runs. All external identity, data-rights, custody, held-out test, and production approval gates remain `false`.

---

## Start Here: How an AI Text System Works (No Background Needed)

An AI text system predicts the next piece of text from the text it already read. Four plain physical facts explain almost every problem in this field.

1. **Word pieces (tokens):** The system splits text into short chunks of characters or whole words. Every input prompt and every output reply is a list of these word pieces.
2. **Stored learned numbers (weights):** During training, the system adjusts billions of numbers stored in chip memory. To predict one word piece, the chip multiplies your input numbers by those stored numbers.
3. **Reading a prompt vs. writing a reply:** Reading your input prompt happens all at once. The chip multiplies many word pieces together and stays busy. Writing a reply happens one word piece at a time. Each new word piece reads billions of stored numbers from main chip memory. It also reads a saved summary of every earlier word piece (the key-value or `KV` cache).
4. **Six physical and design limits govern every trade-off:**
   - **Waiting or data movement (`waiting_or_movement`):** Chips finish math far faster than memory wires and cables deliver bytes.
   - **Fixed memory or capacity walls (`boundary_constraint`):** Chip memory fills up with stored weights, training state, or saved chat history.
   - **Limited fresh examples (`sample_support`):** Repeating the same training text loses value. Prompts that always fail teach nothing.
   - **Missing or blurred signal (`information`):** Long raw logs bury useful facts. Plain update steps miss flat directions in the math.
   - **Delayed or missing checks (`feedback_or_delay`):** Unchecked multi-step jobs multiply errors. Slow workers delay learning updates.
   - **Proxy checks that diverge from the real goal (`incentive_or_proxy_gap`):** A single refusal rule or noisy grader can be tricked while real risk stays.

---

## 1. Master Map: 5 Planes, 8 Course Units, 12 Surveys, 13 Verified Labs

| Plane | Illustrated Course Unit | Core Question ("Why?") | Plain-Language Topics (Engineering Names) | Fundamental Limit | Pinned Surveys (`sha256` prefix) & Labs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Plane 1: Chip Memory Movement & Block-by-Block Math** | `site/unit-1.html` — *Why does a fast chip sit waiting?* | Why do fast chips use under 1% of their math speed on small batches, and why do fused block calculations cut memory traffic without changing the answer? | Math-to-byte balance point (roofline ridge point), main chip memory (`HBM`) vs. fast on-chip memory (`SRAM`), block-by-block attention (FlashAttention), wasted zero-padding in grouped matrix multiplies (`GEMM`), tile-aligned rounding and overlap (SonicMoE) | `waiting_or_movement` | `roofline-io-and-kernel-tiling.md` (`af0f6422`), `sonicmoe-io-tile-roofline.md` (`41b515df`); `lab01`, `lab10` |
| **Plane 2A: Shrinking Saved History & Sparse Experts** | `site/unit-2.html` — *Why can a smaller model still fill the memory?* | Why does long conversation history fill chip memory faster than stored weights, and how do compressed history and selective sub-networks separate math from memory? | Standard vs. grouped vs. compressed shared history (`MHA`, `GQA`, `MLA`), mixed short-window and summary attention (hybrid attention), selective sub-networks (fine-grained `MoE`), bias-only load balancing, 8-bit floating-point training (`FP8`) | `boundary_constraint`, `waiting_or_movement` | `moe-latent-kv-and-sparse-long-context.md` (`2feb0cfb`), `deepseek-v3-mla-moe-fp8.md` (`8517f0f9`); `lab02`, `lab11` |
| **Plane 2B: Multi-Machine Splitting & Network Links** | `site/unit-3.html` — *Why can more machines make training slower?* | Why does splitting one layer across servers stall on cable delay, and how do memory splitting and small batch pipelines trade memory against idle g
