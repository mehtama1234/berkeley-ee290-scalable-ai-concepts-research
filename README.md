# UC Berkeley Scalable AI (EE 290 / 194, Fall 2026) — First-Principles Research Desk

> **Course:** UC Berkeley EE 290 / 194 — *Scalable AI: Bridging Theory, Understanding, and Practice* (Fall 2026, Prof. Anant Sahai & Prof. Jiantao Jiao)  
> **Official Course Page:** https://scalable-ai.eecs.berkeley.edu/F2026/  
> **Signal-Desk Standard:** SHA-256 Pinned Primary Sources · 3-Lens Frontier Triangulation (`Academia · Industrial Lab · Industry · Gap Diagnosis`) · 5-Rung Why-Ladder + 3-Layer MML (`draft_awaiting_meaning_review`, `claims_allowed: false`) · Deterministic Zero-GPU Verification Labs · NotebookLM Podcast Kits + Active Learning Workbench.

## Pinned Primary Corpus
- **Course Materials (`raw-material/auto-ingested/`):** 17 PDFs auto-ingested and SHA-256 pinned (`syllabus-f2026.pdf`, 3 project/assignment PDFs, and 13 lecture slide decks `L1`–`L14`, 774 total pages). Weekly GitHub Actions cron (`.github/workflows/signal-desk.yml`) automatically pulls newly posted `L15`–`L28` decks as they go live.
- **Frontier Primary Sources (`raw-material/frontier-sources/`):** 8 SHA-256 pinned dossiers covering SonicMoE (ICLR 2026), DeepSeek-V3/V3.2, Beyond-Chinchilla & $T^2$ Scaling Laws (Apr 2026), MARS/MARS-M & Muon, NVIDIA Nemotron 3 Nano + NeMo RL/Gym, NVIDIA Dynamo 1.0 + vLLM/SGLang benchmarks, Anthropic/Fowler/LangChain Harness Engineering, and NVIDIA Garak + NeMo Guardrails + TAR (ICLR 2025) / TamperBench (2026).

## 8 Thematic Pillars, MML Briefs & Zero-GPU Verification Labs

| # | Theme | Fundamental Limit | Deep Survey | Validated MML | Zero-GPU Lab Highlight |
|---|---|---|---|---|---|
| 1 | Roofline, FlashAttention & SonicMoE Kernel Tiling | `waiting_or_movement` | [Survey](research/deep-surveys/roofline-io-and-kernel-tiling.md) | [Brief](mml/roofline-io-and-kernel-tiling.md) | M=1 GEMM = 0.3% H100 peak; FlashAttention cuts HBM 28.6×; tile rounding cuts 43.3% padding waste |
| 2 | MoE, Multi-Head Latent KV & Sparse Long-Context | `boundary_constraint` | [Survey](research/deep-surveys/moe-latent-kv-and-sparse-long-context.md) | [Brief](mml/moe-latent-kv-and-sparse-long-context.md) | At 128K context, MLA cuts KV 28.4× (240 → 8.44 GiB); 30B-A3B still needs 55.9 GiB VRAM |
| 3 | 5D Parallelism (DP/FSDP/TP/PP/EP) & Interconnects | `waiting_or_movement` | [Survey](research/deep-surveys/multi-dimensional-parallelism-and-communication.md) | [Brief](mml/multi-dimensional-parallelism-and-communication.md) | 70B FSDP-64 cuts 1043 → 16.3 GiB/GPU; inter-node TP=8 stalls 2.62× compute; M=64 cuts PP bubble 46.7% → 9.9% |
| 4 | Pre-Training Data, Inference-Aware Scaling & Matrix Optimizers | `sample_support` | [Survey](research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md) | [Brief](mml/pretraining-data-scaling-and-matrix-optimizers.md) | At 20T serving tokens, overtraining smaller 3B model saves 2.16× lifecycle compute; 8× epochs lose 18% marginal efficiency |
| 5 | Post-Training Data, RLVR & Reasoning RL as Inference | `feedback_or_delay` | [Survey](research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md) | [Brief](mml/posttraining-rlvr-and-reasoning-inference.md) | Heavy-tailed rollouts leave GPUs 80.2% idle (99.2% step time in inference); hard prompts waste 66.3% of GRPO groups |
| 6 | Disaggregated Prefill-Decode Serving & KV Scheduling | `waiting_or_movement` | [Survey](research/deep-surveys/disaggregated-inference-and-kv-serving.md) | [Brief](mml/disaggregated-inference-and-kv-serving.md) | Disaggregation cuts p99 ITL 18.8× (338 → 18 ms) over 400G RDMA (80.5 ms); GIL router starves 62.5% GPU capacity |
| 7 | Context Engineering & Verification Harness Design | `feedback_or_delay` | [Survey](research/deep-surveys/context-engineering-and-harness-design.md) | [Brief](mml/context-engineering-and-harness-design.md) | Over 20 steps (p=0.9), verified harness lifts success 12.2% → 88.0% and cuts tokens/success 40.9× |
| 8 | Deployment Guardrails & Open-Weight Safety | `incentive_or_proxy_gap` | [Survey](research/deep-surveys/deployment-guardrails-and-open-weight-safety.md) | [Brief](mml/deployment-guardrails-and-open-weight-safety.md) | Layered rails cut hosted bypass 37.5% → 1.8% (20.6×); RLHF drops to 3.6% at 50 FT steps vs TAR 64.1% at 200 steps (10.6% retain tax) |

## Key Artifacts
- **Papers & Findings Registry:** [`papers/CATALOG.md`](papers/CATALOG.md) · [`papers/catalog.json`](papers/catalog.json) · [`findings/BY-THEME.md`](findings/BY-THEME.md) · [`findings/BY-LIMIT.md`](findings/BY-LIMIT.md) · [`findings/CONTRADICTIONS-AND-GAPS.md`](findings/CONTRADICTIONS-AND-GAPS.md)
- **Platform Visionary & System Design (Codex-Ready):** [`vision/NORTH-STAR-VISION.md`](vision/NORTH-STAR-VISION.md) · [`vision/planes.json`](vision/planes.json) · [`vision/BACKEND-SYSTEM-DESIGN.md`](vision/BACKEND-SYSTEM-DESIGN.md) · [`vision/FRONTEND-SYSTEM-DESIGN.md`](vision/FRONTEND-SYSTEM-DESIGN.md) · [`vision/CODEX-HANDOFF-SPEC.md`](vision/CODEX-HANDOFF-SPEC.md)
- **3-Lens Frontier Survey:** [`analysis/survey/themes-and-3-lens-survey.md`](analysis/survey/themes-and-3-lens-survey.md)
- **Active Learning Workbench:** [`site/learn.html`](site/learn.html)
- **NotebookLM Podcast Kits (24 files):** [`data/exports/notebooklm/INDEX.md`](data/exports/notebooklm/INDEX.md)
- **Zero-GPU Lab Results:** [`data/exports/lab-verification-results.json`](data/exports/lab-verification-results.json)

## Website

`site/index.html` is the course's start page, built from the signal-desk-ui kit: one page for each unit, a sources page
with every number, its source and where in it, and the kit's own CSS, one script and fonts in `site/sd-kit/`. It makes
no network request.

To rebuild it, with a signal-desk-ui checkout beside this one (run `npm ci` there once):

```bash
scripts/build_site_from_kit.sh ../signal-desk-ui
```

Open `site/index.html` in a browser; the folder also works from any static host. `site/site.json` records the kit
commit and the export date.
