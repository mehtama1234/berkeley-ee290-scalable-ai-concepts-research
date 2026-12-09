# Backend System Design Specification — AetherStack Research & Platform Workbench

> **Purpose:** Complete backend architecture for both (a) the **AetherStack Workbench & Simulation Engine** that Codex will build immediately on top of this repository's verified artifacts, and (b) the **Production 5-Plane Control/Data Plane Architecture** it models.

> **Inventory note:** The parameterized API simulator registry covers nine labs. Lab 09 is a cross-plane hypothetical co-design scenario with explicit assumption controls; it is not measured evaluation evidence.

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
4. `app/backend/simulators.py` — **Parameterized Zero-GPU Simulation Engine**: wraps the scenario equations from `labs/lab01`–`labs/lab09` with bounded user inputs and returns baseline metrics, user-scenario metrics, chart series, and triggered **`BreakpointAlert`** objects.
5. `app/backend/flywheel.py` — **Cross-Plane End-to-End Calculator**: connects user inputs across all 5 planes (e.g., *context length `L` + target daily requests + multi-step agent depth `T` + cluster interconnect*) to compute unified lifecycle cost, p99 latency, and bottleneck plane diagnosis.

---

## 3. Exact REST API Contracts (`/api/v1`)

| Method & Endpoint | Query / Body Parameters | Response Contract |
|---|---|---|
| `GET /api/v1/health` | — | `{ status, repo_commit, papers_count, mml_count, labs_count, sha256_integrity_ok }` |
| `GET /api/v1/flywheel/status` | — | Live orchestrator status or a bounded `503` unavailable state |
| `POST /api/v1/chat/completions` | OpenAI-compatible text `messages`, model/options, `stream` | Requires API write role; Guardrails checks the text before a tenant-assertion-authenticated Go Router call; streams the worker response with no-store headers. Tool calls and multimodal message parts are rejected. |
| `GET /api/v1/papers` | `?theme=&lens=&limit=&plane=&q=` | `{ total, filters_applied, papers: PaperEntry[] }` |
| `GET /api/v1/findings/summary` | — | `{ by_limit: Record<Limit, Finding[]>, contradictions: Contradiction[] }` |
| `GET /api/v1/vision/planes` | — | `{ planes: ProductPlane[5], flywheels: FlywheelEdge[3], horizons: Horizon[3] }` |
| `POST /api/v1/labs/{lab_id}/simulate` | `{ params: Record<string, number \| string> }` | `{ lab_id, fundamental_limit, baseline, simulated, series, breakpoints: BreakpointAlert[], takeaway }` |
| `POST /api/v1/vision/flywheel-calc` | `{ seq_len, daily_requests, agent_steps, interconnect_gbps, use_mla, use_disagg, use_harness }` | `{ bottleneck_plane, lifecycle_cost_index, p99_itl_ms, task_success_pct, tokens_per_success, recommendations[] }` |
| `GET /api/v1/mml` | `?limit=&theme=` | `{ packets: MMLPacketSummary[] }` *(explicitly exposes `review_status` & `claims_allowed: false`)* |
| `GET /api/v1/mml/{slug}` | — | Full validated MML packet + linked Deep Survey Markdown + NotebookLM kit paths |
| `GET /api/v1/evidence/federated-report` | — | Fresh local validation/comparability report; never fetches sources |
| `GET /api/v1/trial/readiness` | — | Preregistration field completeness, protocol SHA-256, owner/source guidance for each missing field, and explicit non-authorization status |
| `POST /api/v1/decision-preregistrations` | Frozen workload, rules, reversal condition, eligible count, all decision gates, bootstrap seed, planned independent matched-block count, three source-pinned policy configuration files, predicted policy and rationale, operator's initial plan, optional frozen trial protocol SHA-256 | Tenant-scoped registration ID and server timestamp; full preregistration details enter the hash-linked audit chain. When supplied, the API derives an opaque tenant namespace from the authenticated claim, re-hashes `protocol.md` under `AETHERSTACK_TRIAL_REGISTRATIONS_ROOT`, checks the tenant-bound content-addressed manifest and mirrored gate consistency, then carries the verified reference into the decision record. |
| `POST /api/v1/decision-records` | Versioned matched cohort, optional preregistration ID, three policy outcome totals, optional source-hashed matched blocks and task ledger, six-part per-attempt cost breakdowns with cost-source hashes, evidence status, acceptance/deadline floors, non-inferiority margins, minimum cost reductions, reversal rule, bootstrap seed | SQLite record ID, cost per accepted on-time task, descriptive point ranking, absolute feasibility status, paired rate/cost intervals, cost-attribution completeness, registered decision-gate status, linked prediction assessment when preregistered, and an actionable next-measurement instruction; feedback eligibility requires schema-v3 source-pinned policy configuration references, while linked frozen protocol bytes are reverified before storage |
| `GET /api/v1/decision-records?limit=` | 1–100 (default 25) | Recent local decision records |
| `GET /api/v1/decision-records/feedback-report` | — | Tenant-scoped counts by workload, measured/modeled status, and self-declared evidence origin; separate outcome-source classes cross-tabbed with source/metric reconciliation and prior packet-linked review effect. Origin claims, data rights, held-out authorization, and execution eligibility remain unverified/false; no free-text rationale or outcome summary |
| `GET /api/v1/decision-records/calibration-artifact` | — | Downloads versioned tenant JSON. Contributors must remain currently prediction-check eligible against a verified tenant-bound frozen protocol, with a current verified outcome source and latest binary result. Includes per-record protocol/outcome commitments, current source-origin mapping qualification, source-class-separated denominators, Wilson intervals, and false authorization gates; digest is not issuer authentication |
| `GET /api/v1/decision-records/{id}/review-packet` | — | Exports frozen source pins, uncertainty, prediction eligibility, audit-linked operator decisions/outcomes, and task-ledger commitment. Includes current Data Steward mapping state for exact source/digest pairs in the stable review basis; changed mappings stale a prior packet-linked decision. Mapping claims remain unverified and all rights/access gates remain false |
| `GET /api/v1/trial/evidence-origin-mappings` | — | Tenant-scoped latest Data Steward statements with source/protocol/approval byte checks, expiry and revocation state. `data_rights_verified`, held-out execution and production access remain false |
| `POST /api/v1/trial/evidence-origin-mappings` | `aetherstack:trial:data-steward` | Appends or revokes an exact source-digest mapping bound to a verified tenant frozen protocol and approval evidence bytes. Does not grant legal rights, data access, production access, or held-out execution |
| `GET /api/v1/decision-records/{id}` | Record ID | One immutable local record |
| `POST /api/v1/decision-records/{id}/operator-decision` | Choice among AetherStack, serving planner, incumbent, or defer; rationale | Append-only tenant-attributed operator decision in the decision audit chain |
| `POST /api/v1/decision-records/{id}/outcomes` | Implementation status, result versus prediction, summary, optional locally verifiable evidence reference and SHA-256, and optional complete three-policy observed metrics with eligible-task count | Append-only follow-up linked to the saved record; local source bytes are re-hashed under the evidence allowlist. When metrics and a source reference are supplied, a bounded JSON document following [`decision-outcome-evidence-v1.schema.json`](schemas/decision-outcome-evidence-v1.schema.json) must match the reported cohort and policy totals to receive `verified_matches_source`. Optional matched blocks add paired bootstrap intervals and compare the follow-up with the frozen prediction. A follow-up can update the forecast only when its sources verify, evidence is labeled measured, the complete eligible-task ledger reconciles, and any linked frozen protocol bundle still verifies. Aggregate-only, modeled, synthetic, or incomplete evidence remains descriptive or inconclusive. No source check establishes claim truth or causality. |
| `GET /api/v1/private-evidence/bundles/{sha256}/reconciliations?limit=&before_audit_id=` | 1–100 attempts (default 25) and an optional older-page cursor, caller's verified tenant | Verifies the tenant audit chain and returns append-only provider-review attempts with current-policy and preregistration freshness checks plus each stored audit event. Offline exports can recompute local event/attempt hashes and connect descending pages by cursor. This content consistency check is not issuer authentication, independent custody, anti-rollback, or authorization; the endpoint never grants evidence-use, held-out, or production access. |

When a preregistration ID is supplied, the outcome record must match its frozen workload, rules, cohort size, thresholds, margins, bootstrap seed, and planned independent matched-block count. New registrations require a count from 2 to 1000. The freezer inserts that count and (for schema v3) the three-arm configuration-manifest digest into dedicated protocol fields and binds the complete protocol and Workbench JSON by SHA-256. Schema v3 verifies all three local configuration files at registration; linked records must repeat the exact source-reference/hash map. The result cannot clear decision gates or update a forecast until exactly that number of blocks is present; an overrun requires a new confirmatory registration. The saved assessment compares the registered policy with the observed lowest point-cost policy meeting the absolute quality floors and evaluates every feasible alternative using paired block-bootstrap cost intervals. It stays inconclusive when an interval is missing or overlaps zero. A preregistered defer is checked against the complete set of decision gates. It marks the comparison eligible for a prediction check only when evidence is labeled measured, all source bytes verify, the registered block count is complete, and a complete per-task ledger exists; this is not a calibration or causal claim.
When a preregistration ID is supplied, the outcome record must match its frozen workload, rules, cohort size, thresholds, margins, bootstrap seed, and planned independent matched-block count. New registrations require a count from 2 to 1000. The freezer inserts that count and (for schema v3) the three-arm configuration-manifest digest into dedicated protocol fields and binds the complete protocol and Workbench JSON by SHA-256. Schema v3 verifies all three local configuration files at registration; linked records must repeat the exact source-reference/hash map. Each cost-source file follows the pinned attempt-cost manifest schema and has exactly one matching task/policy/attempt entry; its six components (inference, tools, evaluation, human review, infrastructure, other) must sum to attempt spend and match the record. Forecast checks and decision gates require this semantic source reconciliation alongside the complete per-task patch and review ledger. The result cannot clear decision gates or update a forecast until exactly the preregistered block count is present; an overrun requires a new confirmatory registration. The saved assessment compares the registered policy with the observed lowest point-cost policy meeting the absolute quality floors and evaluates every feasible alternative using paired block-bootstrap cost intervals. It stays inconclusive when an interval is missing or overlaps zero. A preregistered defer is checked against the complete set of decision gates. This is not a calibration or causal claim.

For a local export-to-Workbench path, [`COST-LEDGER-OPERATIONS.md`](COST-LEDGER-OPERATIONS.md) documents the attempt manifest and the non-overwriting `scripts/attach_attempt_cost_manifest.py` helper. It verifies exact task/policy/attempt coverage and emits a new export with the manifest reference and digest attached to every attempt.

### API OIDC authentication mode

`AETHERSTACK_AUTH_MODE=local` is the default and remains unauthenticated when service tokens are unset. `AETHERSTACK_AUTH_MODE=oidc_api` requires `AETHERSTACK_OIDC_ISSUER`, `AETHERSTACK_OIDC_AUDIENCE`, `AETHERSTACK_OIDC_JWKS_URL`, `AETHERSTACK_OIDC_CLIENT_ID`, `AETHERSTACK_OIDC_REDIRECT_URI`, and an explicit `AETHERSTACK_CORS_ORIGINS` list. CORS entries are exact origins; wildcards, paths, credentials, and non-local HTTP origins are rejected. Local mode defaults to the localhost Vite origins. Issuer and JWKS endpoints must use HTTPS. Each non-health `/api/v1` request (except CORS preflight) requires a signed RS256 or ES256 bearer token with matching issuer and audience. Validation requires `exp`, `iat`, and `sub`; validates `nbf` when present; and requires `tenant_id` and a `roles` array. GET/HEAD requests require `aetherstack:read`; other methods require `aetherstack:write`; `aetherstack:admin` grants both. Decision-record operations use the signed `tenant_id`, never a client-supplied tenant header. The API caches the JWKS response for at most 60 seconds and disables PyJWT's per-key cache, which has no time-based expiry; an unknown `kid` forces a JWKS refresh so rotated keys are discovered and removed keys are no longer trusted after the current set refreshes. Existing keys may continue to be checked against the cached set until its 60-second lifetime ends; a required fetch that fails returns unavailable and never authenticates without a key. Local tests cover rotation, removed-key rejection, and outage behavior; live-provider behavior remains unverified. API responses, including authorization failures, set `Cache-Control: private, no-store` to prevent shared caches from reusing tenant data. Decision-record create/list/read, preregistration, and operator-feedback operations append actor, tenant, action, and record ID to a local SHA-256 hash-linked SQLite audit chain. Preregistration and feedback event details are included in the event hash and can contain user-entered workload and rationale text; no bearer token is stored. The database remains owner-only. A matching local evidence hash confirms byte identity only, not the truth of the source claims; remote sources are never fetched. The SQLite main database and active WAL/SHM sidecars are owner-only (`0600`); queue and trace files also use owner-only permissions in owner-only state directories. `DecisionRecordStore.verify_audit_chain()` and the admin-only `/api/v1/audit/verify` route check the chain for local corruption; writes fail closed on a broken chain. The SQLite owner can still rewrite every event and recompute the unkeyed chain. `scripts/audit_checkpoint.py` creates non-overwritable HMAC checkpoints that bind an event count and tail hash; when the key and each checkpoint are retained separately from the database in independently controlled stores, verification detects a rewritten or truncated history through that checkpoint. This is a local custody workflow, not a configured external audit service. Destination-scoped tokens protect router, guardrails, orchestrator, and Workbench telemetry ingestion. In OIDC mode the orchestrator requires separate `AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN` and `AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN` credentials; it grants Workbench status-read scope and Guardrails failure-intake scope, rejecting cross-use with 403. The Workbench telemetry-ingestion token remains a separate credential. The Workbench-to-Router chat path uses `AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN` plus a short-lived Router-audience tenant assertion; the Router checks both in team mode and strips the bearer token, caller token, X-Tenant-ID, and assertion before forwarding to a worker. Provision random high-entropy values; code enforces a 32-character minimum and rejects whitespace. The caller-scoped credentials are static secrets, not short-lived workload identities, and do not encrypt HTTP transport; manage them in an external secret store and add TLS/mTLS before deployment outside a trusted private network. The browser now uses authorization-code flow with PKCE, state/nonce checks, RS256 ID-token verification, in-memory access tokens, and reauthentication after API token expiry; `npm run verify:oidc` exercises success, failure, and bearer attachment against a mocked provider. No actual provider, team origin, or external audit sink is configured here. See [`OIDC-TEAM-SETUP.md`](OIDC-TEAM-SETUP.md) for required provider values and remaining gates. Keep team deployment disabled until a real provider, protected audit retention, and private-resource boundaries are configured and verified.

Decision records are tenant-scoped by the SQLite store. Legacy rows migrate into the fixed `local` tenant, and store methods require the caller to supply a tenant ID explicitly. Each registered feasibility gate requires a fixed eligible-task denominator; omitted submissions remain in that denominator. Matched blocks carry source references and SHA-256 values; per-task attempt, patch, review, retry, and intervention traces must reconcile with cohort aggregates (spend within 1e-6 USD). Aggregate-only records remain useful for exploration but cannot clear a registered recommendation gate; the task ledger must cover every eligible task. Local files are re-hashed only under `data/evidence/`, `data/exports/`, `app/frontend/public/static-data/experiments/`, and `app/backend/tests/fixtures/`; remote sources are never fetched by the decision API. Path escape, symlink escape, missing files, oversized files, and hash mismatches remain explicitly unverified or failed. The API resamples paired blocks 10,000 times using the preregistered seed directly and reports percentile intervals for cost, acceptance, and deadline outcomes only when at least 95% of resamples have defined denominators. Fewer than two independent blocks produce no bootstrap interval because resampling one block cannot estimate between-block variability. Each saved comparison carries a next-measurement instruction based on the first unresolved gate: source integrity, fixed cohort, task ledger, block count, uncertainty inputs, or operator review. It does not suggest adding samples to chase a favorable threshold; a new cohort must follow a preregistered fixed sample-size and stopping rule. Registered decision gates require absolute acceptance/deadline floors, non-inferiority to the incumbent, minimum cost improvement, and the lowest point cost among policies meeting the absolute floors; AetherStack must also clear its cost gate against a feasible serving planner. Missing or inconclusive gates block a decision. A gate does not authorize deployment.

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
