# Why can a model with ten times fewer active weights still run out of memory?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** specialists, shelf, notes, summary, crowd

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can activating only a tiny slice of a model still hit a hard memory wall on long tasks?

Calling only a few specialists per question saves work, but every specialist still needs space on the shelf. On long conversations, saving full raw notes for every past word fills the shelf fast unless you keep a compact summary instead. If only one person asks a question at a time, a crowded shelf of dormant specialists still slows you down.

## 5-Rung Why-Ladder (Fundamental Limit: `boundary_constraint`)
1. **What changed:** DeepSeek-V3 combines sparse Mixture-of-Experts with auxiliary-loss-free load balancing and Multi-Head Latent Attention (MLA), while Nemotron 3 Nano pairs MoE with hybrid Mamba-Transformer layers.
2. **Why it helps:** MLA compresses per-token Keys and Values into a single low-rank latent vector and Mamba layers replace growing caches with fixed-size recurrent state, shrinking per-request KV memory by an order of magnitude while MoE routes each token to only a subset of weights.
3. **Why that matters:** Relaxes the boundary_constraint of finite GPU HBM capacity that otherwise caps long-context batch concurrency and forces dense parameter-compute coupling.
4. **Simple picture:** A library where you keep every reference book on the shelves, but instead of photocopying every page you read, you keep a one-line index card per chapter.
5. **What would disprove it:** If serving runs at batch size 1 on a GPU too small to hold all sparse expert weights in VRAM, MoE yields little latency advantage over a dense model of equal memory footprint and can degrade under expert routing skew.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A hospital keeping twenty specialist doctors on payroll in the building while each patient sees only two, and recording compact chart summaries instead of verbatim transcripts of every visit.
- **Where the analogy breaks:** Human specialists can leave the building when off-shift to free office space, whereas all MoE expert weights must stay resident in GPU VRAM during serving unless expensively swapped from host RAM.
- **Boundary / counterexample:** Fixed-size recurrent states compress long history into O(1) memory but lose exact arbitrary needle-in-a-haystack recall unless paired with periodic attention layers; MoE still requires VRAM for all total parameters.
- **Transfer puzzle:** A call center hires 50 niche language agents who must all sit in a 60-desk room, while every caller's full audio transcript is printed and stacked on the remaining 10 desks. *Why does the call center stop accepting new callers even though 48 agents are idle on any single call, and how does shrinking call transcripts fix concurrency?*
  - *Strong answer:* Identifies that idle agents still occupy 50 of 60 fixed desks (total footprint) while verbatim transcripts fill the remaining 10 desks; compressing transcripts into short summaries allows more concurrent callers.
  - *Common misconception:* Assumes only 2 active agents means the center only needs 2 desks total.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Mixture-of-Experts (MoE)** (routing each token to a few specialists while keeping all specialists on the shelf), **Multi-Head Latent Attention (MLA)** (saving a compact low-rank summary instead of full per-head past notes), **Auxiliary-Loss-Free Load Balancing** (steering traffic evenly across specialists via bias nudges without distorting the main goal)
- **Source:** `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md` (SHA-256: `2feb0cfb74be0ad7…`)
- **What proof does not establish:** High throughput on 256K-context hybrid or MLA models does not prove identical exact-copy recall on arbitrary needle retrieval compared to uncompressed full attention across all tasks.
