# Measured Findings Grouped by Physical Limit

> Grouping findings across all eight UC Berkeley Scalable AI topics reveals a shared cause. Problems that look separate at the software layer obey the same six physical limits underneath.
> **Governance Notice:** `claims_allowed: false` | `production_authorized: false`. All draft synthesis requires human Meaning Review before external claims or production sign-off.

---

## Moving Data Costs More Time Than Math (`waiting_or_movement`)

**Core Rule:** Moving data across chip memory or network wires is far slower than running arithmetic. Compute hardware sits idle unless software blocks, overlaps, or isolates data movement.

| Layer | Where Stalls Appear | Verified Evidence | Engineering Fix |
|---|---|---|---|
| **On-Chip Kernel (Topic 1)** | Main memory (`HBM`) attention score writes and sparse expert (`MoE`) padding | 2.0 GiB/head at `L=32K`; single-item matrix multiply (`M=1` GEMM) hits 0.3% peak math; 43.3% padding waste | Fast on-chip scratchpad blocking (`SRAM` tiling, FlashAttention cuts main-memory traffic 28.6×); memory overlap plus block rounding (SonicMoE 1.86×) |
| **Multi-Node Cluster (Topic 3)** | Cross-server tensor splits (`TP`) and pipeline bubbles (`PP`) | `TP=8` over InfiniBand (`IB`) stalls 2.62× longer than math; `PP=8, M=8` wastes 46.7% in bubbles | Keep tensor splits inside fast local links (`NVLink`); shard weights via 64-way sharding (`FSDP-64`); raise microbatches to `M=64` (bubble drops to 9.9%) |
| **Live Serving Plane (Topic 6)** | Prompt-reading stalls during reply generation and single-core host routing | Shared-pool 99th-percentile (`p99`) per-word wait (`ITL`) hits 338 ms; Python global lock (`GIL`) router starves 62.5% of chip capacity | Split prompt reading from reply generation over 400G direct memory links (`RDMA`, `p99 ITL` drops to 18 ms); use a native multi-core router |

**Platform Design Rule:** Never buy faster math hardware before measuring where bytes wait. Every layer must track memory bandwidth, network overlap, transfer time, and host scheduler load.

---

## Fixed Chip Memory Sets a Hard Ceiling (`boundary_constraint`)

**Core Rule:** Each accelerator's main memory (`HBM`, typically 80–192 GiB) is a hard physical box. It must hold every model weight (even inactive experts) plus every active user's saved context.

| Where Space Runs Out | Verified Evidence | Engineering Fix |
|---|---|---|
| **Long-Context Memory Growth** | Standard 128K-unit full attention (`MHA`) needs 240 GiB per request (0 requests fit in a 40 GiB budget) | Low-rank context compression (`MLA`: 8.44 GiB, 28.4× smaller) or recurrent-attention hybrid (`Mamba-Transformer`: 3.05 GiB) |
| **Sparse Expert Memory Floor** | A 30B-A3B sparse expert (`MoE`) model cuts active math 10× yet still needs 55.9 GiB of chip memory (`VRAM`) for weights | Pair sparse experts with compressed context storage (`MLA` or hybrid layers) and high request batching to share weight memory |

**Platform Design Rule:** Size serving hardware from total stored weights plus peak shared context memory. Never size hardware from active parameter counts alone.

---

## Unique Clean Examples Cap What Training Can Learn (`sample_support`)

**Core Rule:** Extra compute cannot invent unique facts absent from training data. Repeating stale text gives fading gains, while training-only sizing ignores lifetime serving volume.

| Where Signal Fades | Verified Evidence | Engineering Fix |
|---|---|---|
| **Training-Only Sizing Trap** | Ignoring 20T lifetime serving units picks a 10B model over an overtrained 3B model (2.16× higher lifetime compute) | Size model parameters (`N`) and training data (`D`) jointly for `C_train + C_inf` and repeated test-time sampling (`pass@k`, $T^2$ scaling) |
| **Data Exhaustion and Repetition** | Repeating 1T unique text units for 8 passes (`epochs`) yields 6.59T effective unique units (0.82 efficiency) | Run multi-stage deduplication, quality filtering (`NeMo Curator`), and broad domain mixtures across 4–40T units |
| **Stalled Weight Updates** | Scalar gradient steps (`GD`) stall on flat directions (0.1492 loss vs 0.0083 with equalized steps) | Apply matrix orthogonalization (`Muon`), variance reduction (`MARS-M`), and matching optimizer families during full fine-tuning (`FT`) |

**Platform Design Rule:** Feed data lineage, deduplication ratios, and serving-volume forecasts directly into pre-training sizing. Treat data supply and serving demand as primary design inputs.

---

## Late Feedback Compounds Small Errors and Stalls Workers (`feedback_or_delay`)

**Core Rule:** When a system checks work only at the end of a long chain, errors multiply fast ($p^T$). Slow tail chains also leave other workers sitting idle.

| Layer | Where Delays Hurt | Verified Evidence | Engineering Fix |
|---|---|---|---|
| **Reasoning Training (Topic 5)** | Heavy-tailed generation lengths (`16K` units) and zero-signal prompt batches (`RLVR`) | 80.2% accelerator idle time; 99.2% step time in generation; 66.3% wasted groups at `p=0.05` pass rate | Run asynchronous capped generation (`3.91×` step speedup) and keep prompts near mid-difficulty (`p ≈ 0.45`) |
| **Agent Workflows (Topic 7)** | Unchecked multi-step error compounding ($p^T$) and bloated prompt history | 20 steps at `p=0.90` drop to 12.2% success; raw history hits 325K prompt units | Add step-level deterministic verifiers (success rises to 88.0%) and compact working state (40.9× fewer units per success) |

**Platform Design Rule:** Move deterministic checks as close to each individual step as possible. Cap tail runs asynchronously and feed failed traces into verifiable training sets.

---

## Static Safety Checks Diverge From Real Attack Surfaces (`incentive_or_proxy_gap`)

**Core Rule:** Defenders often grade models on static refusal tests. Real attackers target live retrieval inputs, encoding tricks, tool permissions, and direct fine-tuning on downloaded weights.

| Where Defenses Break | Verified Evidence | Engineering Fix |
|---|---|---|
| **Hosted Application Boundary** | Base preference refusal (`RLHF`) alone leaves a 37.5% average bypass rate across four attack vectors | Combine continuous offensive probing (`Garak`, 50+ modules), runtime policy checks (`NeMo Guardrails`), and tool sandboxes (1.8% bypass, 20.6× lower) |
| **Open-Weight Tampering** | Standard refusal drops to 3.6% survival after 50 fine-tuning steps. Tamper-resistant training (`TAR`) holds 64.1% at 200 steps (10.6% retain tax), yet 2026 adaptive bypasses persist. | Separate hosted security controls from open-weight release policy. Never assume weight-level refusal is permanent. |

**Platform Design Rule:** Run security as a continuous adversarial testing loop in deployment pipelines. Never treat a one-time refusal benchmark as a finished boundary.

---

## Compression Always Trades Exact Recall for Memory Space (`information`)

**Core Rule:** Every compression step trades exact word-for-word memory for smaller storage. Subword splitting (tokenization), low-rank context projections (`MLA`), fixed-size recurrent state (`Mamba`), and agent state compaction all share this tradeoff.

Every compression layer must expose a recall-versus-compression check. That check ensures exact-copy fields such as code identifiers, legal citations, and financial figures are never silently corrupted.
