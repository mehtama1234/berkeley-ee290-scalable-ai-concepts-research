# Twelve Plain-Language Guides Trace Every AI Bottleneck to Physical Limits

- **Repository:** `berkeley-ee290-scalable-ai-concepts-research`
- **Scope:** 12 plain-language guides across 5 engineering planes. Each guide pins an untouched local survey in `research/deep-surveys/` and an offline lab in `labs/`.
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Every Guide Starts in Everyday Words and Drills Through Five Whys to a Physical Limit

Every guide assumes zero prior background in AI, math, or computer hardware. Each guide explains every mechanism in simple everyday words first, then drills through 5 Whys to a hard physical limit. Every number pins a local survey and a repeatable offline script.

The 12 guides cover **Plane 1** through **Plane 5** of scalable AI systems:

- **Plane 1 — Chip Memory & Small Workblocks:** Fast math circuits sit idle waiting on slow main chip memory and half-empty workblocks.
- **Plane 2 — Chat Notes, Cables, Lifetime Cost & Learning Updates:** Long chats fill chip memory, and slow cables stall layer splitting. Smaller models trained on more text cut lifetime math, while smoother update rules learn faster.
- **Plane 3 — Practice-Based Reasoning Without Waiting:** Pass-or-fail reasoning practice stalls on slow outlier replies and ties where every draft scores the same.
- **Plane 4 — Split Serving & Multi-Core Routing:** Reading long questions stalls live reply streaming, and single-core routers starve fast math chips.
- **Plane 5 — Checked Tool Loops & Layered Safety:** Unchecked 20-step tool chains compound small mistakes. Single-layer refusal also fails against live tricks and direct weight edits.

---

## Twelve Source-Pinned Guides Across Five Engineering Planes and Thirteen Offline Labs

| # | Plane | Plain Guide | Pinned Source Survey | Verification Lab(s) |
| :--- | :--- | :--- | :--- | :--- |
| 01 | Plane 1: Chip Memory & Small Workblocks | [roofline-io-and-kernel-tiling.md](roofline-io-and-kernel-tiling.md) | `research/deep-surveys/roofline-io-and-kernel-tiling.md` | `labs/lab01_roofline_io_and_kernel_tiling.py` |
| 02 | Plane 1: Chip Memory & Small Workblocks | [sonicmoe-io-tile-roofline.md](sonicmoe-io-tile-roofline.md) | `research/deep-surveys/sonicmoe-io-tile-roofline.md` | `labs/lab10_sonicmoe_io_tile_roofline.py` |
| 03 | Plane 2A: Compact Notes & Specialist Models | [moe-latent-kv-and-sparse-long-context.md](moe-latent-kv-and-sparse-long-context.md) | `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md` | `labs/lab02_moe_latent_kv_and_sparse_long_context.py` |
| 04 | Plane 2A: Compact Notes & Specialist Models | [deepseek-v3-mla-moe-fp8.md](deepseek-v3-mla-moe-fp8.md) | `research/deep-surveys/deepseek-v3-mla-moe-fp8.md` | `labs/lab11_deepseek_v3_mla_moe_fp8.py` |
| 05 | Plane 2B: Multi-Chip Splitting & Cables | [multi-dimensional-parallelism-and-communication.md](multi-dimensional-parallelism-and-communication.md) | `research/deep-surveys/multi-dimensional-parallelism-and-communication.md` | `labs/lab03_multi_dimensional_parallelism_and_communication.py` |
| 06 | Plane 2C: Lifetime Cost, Data Limits & Updates | [pretraining-data-scaling-and-matrix-optimizers.md](pretraining-data-scaling-and-matrix-optimizers.md) | `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md` | `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, `labs/lab09_horizon3_hardware_testtime_codesign.py` |
| 07 | Plane 2C: Lifetime Cost, Data Limits & Updates | [beyond-chinchilla-t2-scaling.md](beyond-chinchilla-t2-scaling.md) | `research/deep-surveys/beyond-chinchilla-t2-scaling.md` | `labs/lab12_beyond_chinchilla_t2_scaling.py` |
| 08 | Plane 2C: Lifetime Cost, Data Limits & Updates | [mars-muon-optimizers.md](mars-muon-optimizers.md) | `research/deep-surveys/mars-muon-optimizers.md` | `labs/lab13_mars_muon_optimizers.py` |
| 09 | Plane 3: Practice-Based Reasoning Without Waiting | [posttraining-rlvr-and-reasoning-inference.md](posttraining-rlvr-and-reasoning-inference.md) | `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md` | `labs/lab05_posttraining_rlvr_and_reasoning_inference.py` |
| 10 | Plane 4: Split Serving & Multi-Core Routing | [disaggregated-inference-and-kv-serving.md](disaggregated-inference-and-kv-serving.md) | `research/deep-surveys/disaggregated-inference-and-kv-serving.md` | `labs/lab06_disaggregated_inference_and_kv_serving.py` |
| 11 | Plane 5A: Checked Tool Loops & Log Trimming | [context-engineering-and-harness-design.md](context-engineering-and-harness-design.md) | `research/deep-surveys/context-engineering-and-harness-design.md` | `labs/lab07_context_engineering_and_harness_design.py` |
| 12 | Plane 5B: Layered Safety, Hardened Weights & Records | [deployment-guardrails-and-open-weight-safety.md](deployment-guardrails-and-open-weight-safety.md) | `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md` | `labs/lab08_deployment_guardrails_and_open_weight_safety.py` |

---

## Pinned Source Fingerprints and Offline Labs Keep All Twelve Guides Strictly Gated

- All 12 pinned source files in `research/deep-surveys/` stay untouched and verified by exact SHA-256 fingerprint.
- All 13 repeatable offline lab scripts run without special hardware via `python3 labs/run_all_labs.py`.
- All plain guides carry `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. Those gates stay closed until human Meaning Review completes.
