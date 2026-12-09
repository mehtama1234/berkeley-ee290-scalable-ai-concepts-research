# UC Berkeley Scalable AI (EE 290 / 194, Fall 2026) — First-Principles Research Desk

> **Course:** UC Berkeley EE 290 / 194 — *Scalable AI: Bridging Theory, Understanding, and Practice* (Fall 2026, Prof. Anant Sahai & Prof. Jiantao Jiao)  
> **Official Course Page:** https://scalable-ai.eecs.berkeley.edu/F2026/  
> **Signal-Desk Standard:** SHA-256 Pinned Primary Sources · 3-Lens Frontier Triangulation (`Academia · Industrial Lab · Industry · Gap Diagnosis`) · 5-Rung Why-Ladder + 3-Layer MML (`draft_awaiting_meaning_review`, `claims_allowed: false`) · Deterministic Zero-GPU Verification Labs · NotebookLM Podcast Kits + Active Learning Workbench.

## Pinned Primary Corpus
- **Course Materials (`raw-material/auto-ingested/`):** 17 PDFs auto-ingested and SHA-256 pinned (`syllabus-f2026.pdf`, 3 project/assignment PDFs, and 13 lecture slide decks `L1`–`L14`, 774 total pages). Weekly GitHub Actions cron (`.github/workflows/signal-desk.yml`) automatically pulls newly posted `L15`–`L28` decks as they go live.
- **Frontier Primary Sources (`raw-material/frontier-sources/`):** 8 SHA-256 pinned dossiers covering SonicMoE (ICLR 2026), DeepSeek-V3/V3.2, Beyond-Chinchilla & $T^2$ Scaling Laws (Apr 2026), MARS/MARS-M & Muon, NVIDIA Nemotron 3 Nano + NeMo RL/Gym, NVIDIA Dynamo 1.0 + vLLM/SGLang benchmarks, Anthropic/Fowler/LangChain Harness Engineering, and NVIDIA Garak + NeMo Guardrails + TAR (ICLR 2025) / TamperBench (2026).

## 8 Thematic Pillars, MML Briefs & Zero-GPU Verification Labs

The lab inventory contains nine standalone verification scripts. The interactive FastAPI simulator registry and Lab view expose lab01–lab08; lab09 is a separate Horizon 3 co-design lab and is not currently an API simulator.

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
- **AetherStack End-to-End Direction:** [`vision/AETHERSTACK-END-TO-END-ROADMAP.md`](vision/AETHERSTACK-END-TO-END-ROADMAP.md) · [`vision/CLOUD-PRODUCTION-ARCHITECTURE.md`](vision/CLOUD-PRODUCTION-ARCHITECTURE.md) · [`vision/schemas/evidence-record-v1.schema.json`](vision/schemas/evidence-record-v1.schema.json)
- **OIDC team setup handoff:** [`vision/OIDC-TEAM-SETUP.md`](vision/OIDC-TEAM-SETUP.md) lists the provider claims, redirect/CORS values, caller-scoped orchestrator credentials, service-token destinations, and external gates required before team mode.
- **Production gate review:** the Workbench records tenant-scoped operator review statements for identity, isolation, audit, deployment, and recovery in the hash-linked audit chain. Accepted reviews name the environment/configuration scope and a timezone-aware expiry; expired reviews no longer count as current. Gate-specific OIDC roles are required; these statements do not verify evidence or grant access or deployment permission. See [`vision/OIDC-TEAM-SETUP.md`](vision/OIDC-TEAM-SETUP.md) for the role mapping contract.
- **Operator trial protocol:** [`vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md`](vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md) is a preregistration template for the incumbent, serving planner, and AetherStack comparison. The readiness checker and home-page panel report missing fields and the protocol hash; syntactic completeness does not verify data rights or authorize execution. Blank fields are explicit external inputs; it is not an active trial or production approval.
- **Operator trial handoff:** [`vision/OPERATOR-TRIAL-START-HERE.md`](vision/OPERATOR-TRIAL-START-HERE.md) gives the coordinator the step-by-step path from assigning decision/data owners through freezing matched gates, approved held-out execution, source-pinned outcome review, and separate production acceptance.
- **Optional API and service authentication:** `AETHERSTACK_AUTH_MODE=oidc_api` enables signed bearer validation through configured issuer, audience, and HTTPS JWKS and scopes decision records by verified tenant claim. The browser uses OIDC authorization-code flow with PKCE, state, nonce, and RS256 ID-token signature validation when `AETHERSTACK_OIDC_CLIENT_ID` and `AETHERSTACK_OIDC_REDIRECT_URI` are configured; register a public client with no client secret and permit the Workbench origin for token exchange. Access tokens stay in memory, and expired sessions require a fresh sign-in. `npm run verify:oidc` exercises the flow against a mocked provider, checks bearer attachment and session expiry, and rejects tampered state/ID-token signatures; it does not verify a real provider configuration. Team mode requires an explicit HTTPS origin allowlist in `AETHERSTACK_CORS_ORIGINS` plus high-entropy service credentials injected as secrets. The Workbench now exposes `POST /api/v1/chat/completions`: it checks bounded text messages with Guardrails before inference, then forwards to the Go router with a dedicated Workbench token and short-lived Router-audience tenant assertion. The Router rejects missing, invalid, expired, wrong-audience, or replayed assertions and strips bearer, service-token, tenant-ID, and assertion headers before forwarding to a worker; Workbench streams the response with `no-store` headers. Tool calls and multimodal messages are rejected on this route. In `oidc_api` mode, guardrails omits prompt text from failure forwarding and the orchestrator stores traces and curriculum queues in opaque tenant namespaces with owner-only permissions. Decision databases and private evidence are tenant scoped too. Static service secrets and the shared assertion key still do not provide encrypted transport or workload identity; real providers and representative workers remain unconfigured. Decision-record create/list/read actions append actor and tenant metadata to a local hash-linked SQLite audit chain; raw task content and tokens are excluded. `/api/v1/audit/verify` is admin-gated and a corrupt chain blocks further record operations. The chain is locally verifiable, not a protected external audit sink. Default `local` mode remains unauthenticated when tokens are unset. Provider/client setup, encrypted service identity, protected external audit, and isolation inside shared model workers still require deployment configuration or implementation; this local path is not a team-deployment approval.
- **Runtime data protection:** `.gitignore` excludes the default SQLite decision database, its journal/WAL sidecars, and `data/state/private-evidence/`. CI runs `scripts/check_private_state_gitignore.py` to prevent removal of these exclusions or hiding of public evidence/workflow state. Keep private trial artifacts and operator data out of version control; backups are managed separately through [`WORKBENCH-STATE-RECOVERY.md`](vision/WORKBENCH-STATE-RECOVERY.md).
- **Matched policy decision path:** Workbench comparison, SQLite decision-record API, absolute acceptance/deadline floors, paired non-inferiority and cost uncertainty, and per-task patch/review ledger validation in [`CodingDecision.tsx`](app/frontend/src/components/CodingDecision.tsx) and [`decision_records.py`](app/backend/decision_records.py). Fewer than two independent matched blocks produce no bootstrap interval. Each saved result names the next evidence step from its first unresolved gate and avoids repeated sampling to chase a threshold. Eligible-task denominators include tasks not submitted by an arm. The store scopes records by tenant ID and migrates legacy rows into `local`, but the unauthenticated API still fixes callers to that namespace. Source bytes are re-hashed under allowlisted evidence roots, while remote references remain unverified.
- **Federated evidence prototype:** Explicit pinned GitHub import, Berkeley, Google DeepMind, and MLSys MML plus Signal Desk v1 exporters, strict local evidence-record import, pairwise comparability checks, and a consolidated validation report in [`vision/FEDERATED-EVIDENCE-CONTRACT.md`](vision/FEDERATED-EVIDENCE-CONTRACT.md). The home page displays the live report or a timestamped static snapshot, including draft gates and pairwise mismatches. `GET /api/v1/evidence/federated-report` serves a fresh, read-only local report; all Compose-published service ports bind to loopback, and standard API authentication applies: OIDC mode requires a bearer token with `aetherstack:read`, while default local mode is unauthenticated and must remain loopback-only. Draft claims stay disabled; the prototype does not provide cross-repository service or production approval.
- **Persistent service development:** [`services/orchestrator/README.md`](services/orchestrator/README.md) · [`services/router-go/README.md`](services/router-go/README.md)
- **Tenant-aware inference smoke:** `python scripts/e2e_tenant_inference_smoke.py` runs a mocked Workbench identity through Guardrails and the real Go router into a fake OpenAI-compatible worker; it verifies guardrail denial, response streaming, and removal of internal credentials.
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

## Local End-to-End Workbench Check

After installing backend dependencies, frontend npm dependencies, and Playwright Chromium, build the frontend and run all browser journeys from `app/frontend/`:

```sh
npm ci
npm run build
npx playwright install chromium
npm run verify:e2e
```

`verify:e2e` starts a local API and status-only orchestrator on available loopback ports, uses disposable database and queue state under `/tmp` plus a unique temporary private-evidence path, and runs the desktop/mobile light/dark UI sweep, mocked OIDC flow, and private-evidence-to-decision journey. It cleans the services and state when finished and does not assume port 8000 or use the repository's persistent decision/evidence stores. CI uses the same runner. `npm run verify:ui` runs only the route/viewport/theme sweep through that same isolated setup.
