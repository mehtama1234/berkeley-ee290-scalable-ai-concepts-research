# Backend System Design Specification — AetherStack Research & Platform Workbench

> **Purpose:** Complete backend architecture for both (a) the **AetherStack Workbench & Simulation Engine** that Codex will build immediately on top of this repository's verified artifacts, and (b) the **Production 5-Plane Control/Data Plane Architecture** it models.

---

## 1. High-Level Architecture: Control Plane vs. Data Plane

```mermaid
flowchart TD
    subgraph Frontend["Frontend Space (React + TS / Static Fallback)"]
        UI["North-Star Flywheel · Papers Atlas · Tradeoff Lab · Plane Boards · MML Studio"]
    end

    subgraph API["API Gateway & Control Plane (FastAPI / Python 3.12 + Pydantic v2)"]
        R1["/api/v1/papers (SHA-256 Catalog & Facet Filter)"]
        R2["/api/v1/findings (By-Theme, By-Limit, Contradictions)"]
        R3["/api/v1/vision (5 Planes, Flywheels, Kill Criteria)"]
        R4["/api/v1/labs/simulate (Parameterized Zero-GPU Physics Engine)"]
        R5["/api/v1/mml (Validated 5-Rung Why-Ladder + Quiz Grader)"]
    end

    subgraph Core["Core Domain Services & Repositories"]
        S1["ArtifactLoader (Reads JSON/MD + verifies SHA-256 on startup)"]
        S2["SimulationEngine (Parameterized Lab01..Lab08 + Breakpoint Detector)"]
        S3["FlywheelCalculator (Cross-Plane End-to-End Cost/Latency Rollup)"]
        S4["ProvenanceGuard (Enforces claims_allowed & inspection_scope)"]
    end

    subgraph Storage["Git-Backed Canonical Store (Zero External DB Required for v1)"]
        D1["papers/catalog.json"]
        D2["findings/*.md & analysis/survey/*.md"]
        D3["mml/*.json & data/exports/lab-verification-results.json"]
        D4["raw-material/*/index.json (SHA-256 Registry)"]
    end

    UI <--> API
    API --> Core
    Core --> Storage
```

### Production 5-Plane Extension (Horizon 2 Scale-Out)
When promoted from the local/hosted Workbench to live GPU fleet orchestration:
- **Serving Router (Plane 4):** Must run in **Rust/C++/Go** (zero Python GIL) to avoid the 127% single-core host CPU saturation proven in `sglang#21061`.
- **Prefill ↔ Decode Handoff (Plane 4):** Dedicated **400G+ RDMA (InfiniBand/RoCE)** KV transfer fabric with automatic fallback to colocation if RDMA latency exceeds 25% of prefill compute time.
- **Async RLVR Queue (Plane 3):** Kafka/NATS-backed rollout queue decoupling inference workers from FSDP/NeMo AutoModel gradient workers, with per-prompt pass-rate tracking in PostgreSQL + Redis.
- **Security & Harness Rail (Plane 5):** Sidecar NeMo Guardrails policy engine + sandboxed execution containers (Firecracker/gVisor) + scheduled Garak CI/CD probe runner writing structured hit logs to ClickHouse/OpenTelemetry.

---

## 2. Backend Service Modules (Codex Build Target)

All backend code lives under `app/backend/`:
1. `app/backend/main.py` — FastAPI app, CORS, healthcheck, static-file serving for built frontend (`site/app/`), startup SHA-256 integrity verification.
2. `app/backend/schemas.py` — Strict Pydantic v2 models (`PaperEntry`, `ProductPlane`, `FlywheelEdge`, `SimulationRequest`, `SimulationResponse`, `BreakpointAlert`, `MMLPacketSummary`).
3. `app/backend/loaders.py` — Loads `papers/catalog.json`, `mml/*.json`, `data/exports/lab-verification-results.json`, `raw-material/*/index.json`, and `vision/planes.json` with in-memory caching and SHA-256 validation.
4. `app/backend/simulators.py` — **Parameterized Zero-GPU Simulation Engine**: wraps the exact physics/economics equations from `labs/lab01`–`labs/lab08` with bounded user inputs and returns both baseline metrics, user-scenario metrics, chart series, and triggered **`BreakpointAlert`** objects.
5. `app/backend/flywheel.py` — **Cross-Plane End-to-End Calculator**: connects user inputs across all 5 planes (e.g., *context length `L` + target daily requests + multi-step agent depth `T` + cluster interconnect*) to compute unified lifecycle cost, p99 latency, and bottleneck plane diagnosis.

---

## 3. Exact REST API Contracts (`/api/v1`)

| Method & Endpoint | Query / Body Parameters | Response Contract |
|---|---|---|
| `GET /api/v1/health` | — | `{ status, repo_commit, papers_count, mml_count, labs_count, sha256_integrity_ok }` |
| `GET /api/v1/papers` | `?theme=&lens=&limit=&plane=&q=` | `{ total, filters_applied, papers: PaperEntry[] }` |
| `GET /api/v1/findings/summary` | — | `{ by_limit: Record<Limit, Finding[]>, contradictions: Contradiction[] }` |
| `GET /api/v1/vision/planes` | — | `{ planes: ProductPlane[5], flywheels: FlywheelEdge[3], horizons: Horizon[3] }` |
| `POST /api/v1/labs/{lab_id}/simulate` | `{ params: Record<string, number \| string> }` | `{ lab_id, fundamental_limit, baseline, simulated, series, breakpoints: BreakpointAlert[], takeaway }` |
| `POST /api/v1/vision/flywheel-calc` | `{ seq_len, daily_requests, agent_steps, interconnect_gbps, use_mla, use_disagg, use_harness }` | `{ bottleneck_plane, lifecycle_cost_index, p99_itl_ms, task_success_pct, tokens_per_success, recommendations[] }` |
| `GET /api/v1/mml` | `?limit=&theme=` | `{ packets: MMLPacketSummary[] }` *(explicitly exposes `review_status` & `claims_allowed: false`)* |
| `GET /api/v1/mml/{slug}` | — | Full validated MML packet + linked Deep Survey Markdown + NotebookLM kit paths |

### Parameterized Simulator Bounds (`simulators.py`)
Every simulator MUST validate input ranges and emit structured `BreakpointAlert` warnings when physical limits trip:
- **`lab01` (Roofline & SonicMoE):** `batch_M` (`1..8192`), `seq_len` (`1024..131072`), `tile_size` (`32..256`) → alerts when `arithmetic_intensity < 295.2` (memory-bound).
- **`lab02` (MoE & KV):** `seq_len` (`4096..262144`), `kv_budget_gib` (`10..160`), `routing_skew` (`1.0..4.0`) → alerts when `mha_max_batch == 0` or `skew > 2.0`.
- **`lab03` (5D Parallelism):** `model_params_b` (`7..405`), `n_gpus` (`8..2048`), `tp_crosses_node` (`bool`), `microbatches_M` (`4..128`) → alerts when `tp_crosses_node == True` (`2.62×` IB stall) or `bubble_pct > 20%`.
- **`lab04` (Scaling & Repetition):** `serving_tokens_T` (`0.1..100`), `epochs` (`1..16`) → alerts when `epochs > 4` (repetition decay) or `serving_tokens_T < 0.5` (Chinchilla beats overtraining).
- **`lab05` (RLVR Stragglers):** `max_tail_tokens` (`2048..32768`), `cap_tokens` (`1024..16384`), `prompt_pass_rate` (`0.01..0.99`) → alerts when `idle_pct > 50%` or `zero_adv_waste_pct > 40%`.
- **`lab06` (Disaggregated Serving):** `kv_link_gbps` (`10..800`), `prefill_ms` (`20..1000`), `router_cores` (`1..8`) → alerts when `transfer_ms > prefill_ms` (10G Eth breaks disaggregation) or `router_cores == 1` (GIL starvation).
- **`lab07` (Agent Harness):** `steps_T` (`1..50`), `step_reliability_p` (`0.70..0.99`), `verifier_recall` (`0.0..0.99`), `compact_context` (`bool`) → alerts when `open_loop_success < 50%` or `steps_T == 1` (harness overhead unneeded).
- **`lab08` (Guardrails & Open-Weight):** `ft_steps` (`0..500`), `enable_guardrails` (`bool`), `enable_sandbox` (`bool`), `use_tar` (`bool`) → alerts when open-weight survival `< 20%` or hosted bypass `> 10%`.

---

## 4. Non-Functional Requirements & Guardrails
- **Zero Invented Numbers:** Startup loader verifies every `source_sha256` in `papers/catalog.json` and `mml/*.json`; any missing/mismatched file sets `sha256_integrity_ok: false` and fails CI.
- **Deterministic & Fast:** Every `/simulate` call runs in pure Python in `< 5 ms` with zero GPU and zero external network calls.
- **Static Export Mode:** `python3 app/backend/export_static.py` pre-renders all read-only JSON bundles into `site/app/data/` so the frontend can also deploy to GitHub Pages with client-side JS fallback for all 8 simulators.
- **Strict Review Gate:** API responses preserve `review_status: "draft_awaiting_meaning_review"` and `claims_allowed: false` on all unreviewed MML packets so UI badges remain honest.
