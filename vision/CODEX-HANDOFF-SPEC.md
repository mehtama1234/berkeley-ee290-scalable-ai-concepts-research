# Codex Implementation Handoff Specification — AetherStack Full-Stack Workbench

> **Audience:** Autonomous coding agent (Codex) tasked with building the full-stack **AetherStack Research & Platform Visionary Workbench** inside `mehtama1234/berkeley-ee290-scalable-ai-concepts-research`.
>
> **Lab inventory:** The interactive simulator currently covers lab01–lab09, including a cross-plane hypothetical Horizon 3 scenario whose assumptions must remain visibly labeled.
> **Canonical Specs to Read First:**
> 1. `vision/NORTH-STAR-VISION.md` (5 Product Planes, 3 Flywheels, 3 Horizons)
> 2. `vision/BACKEND-SYSTEM-DESIGN.md` (FastAPI services, parameterized simulators, REST contracts)
> 3. `vision/FRONTEND-SYSTEM-DESIGN.md` (5 Views, component tree, tokens, responsive/a11y budgets)
> 4. `papers/catalog.json`, `vision/planes.json`, `mml/*.json`, `labs/lab01..lab09*.py`, `data/exports/lab-verification-results.json`

---

## 1. Tech Stack & Directory Layout (Fixed Decisions)
- **Backend:** Python 3.12, `FastAPI`, `Pydantic v2`, `uvicorn`, `pytest`, `httpx` (zero external DB; reads canonical git-tracked JSON/Markdown files + executes pure-Python `labs/` equations).
- **Frontend:** `Vite` + `React 18` + `TypeScript` (strict mode) + CSS custom properties (`tokens.css` — zero external CDN links, zero heavy UI bloat).
- **Dual-Mode Deployment:**
  1. **Live Full-Stack Mode:** `uvicorn app.backend.main:app --port 8000` serves `/api/v1/*` and built frontend static assets from `app/frontend/dist/`.
  2. **Static Export Mode:** `python3 app/backend/export_static.py` exports `app/frontend/public/static-data/*.json` so the frontend gracefully degrades to client-side simulation if `/api/v1` is unreachable (e.g., GitHub Pages).

```text
app/
├── backend/
│   ├── __init__.py
│   ├── main.py                  # FastAPI app + CORS + startup SHA-256 check + static mount
│   ├── schemas.py               # Pydantic v2 models
│   ├── loaders.py               # Loads papers/catalog.json, vision/planes.json, mml/*.json, findings/*.md
│   ├── simulators.py            # Parameterized Lab01..Lab08 + BreakpointAlert detector
│   ├── flywheel.py              # Cross-plane end-to-end cost/latency/reliability calculator
│   ├── export_static.py         # Pre-renders read-only JSON bundles for static fallback
│   ├── requirements.txt
│   └── tests/
│       ├── test_api.py          # Tests every /api/v1 endpoint + SHA-256 integrity
│       └── test_simulators.py   # Tests baseline parity with labs/run_all_labs.py + breakpoint triggers
└── frontend/
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    ├── index.html
    ├── src/
    │   ├── styles/tokens.css    # Light/dark tokens, 6-limit badge palette, rust accent
    │   ├── api/{client.ts,types.ts}
    │   ├── components/{TopNav,LimitBadge,FlywheelDiagram,PaperCard,TradeoffChart,BreakpointBanner,MmlCard}.tsx
    │   └── pages/{VisionaryPage,PapersAtlasPage,TradeoffLabPage,PlaneDetailPage,LearnStudioPage}.tsx
    └── tests/
        └── verify_ui.mjs        # Playwright headless check: 1280x800 & 390x844, light & dark, 0 errors/overflow
```

---

## 2. Phased Implementation Milestones (Execute & Verify in Order)

### Milestone 1 — Backend Core, Loaders & SHA-256 Integrity Gate
1. Implement `app/backend/schemas.py` and `app/backend/loaders.py`.
2. On startup, verify every `source_sha256` in `papers/catalog.json` and `mml/*.json` against the actual local files.
3. Implement `GET /api/v1/health`, `GET /api/v1/papers` (with `theme`, `lens`, `limit`, `plane`, `q` filters), `GET /api/v1/findings/summary`, `GET /api/v1/vision/planes`, and `GET /api/v1/mml` / `GET /api/v1/mml/{slug}`.
4. **Gate:** `pytest app/backend/tests/test_api.py` passes 100%, `sha256_integrity_ok == True`, and `claims_allowed == False` is preserved on all 8 draft MML packets.

### Milestone 2 — Parameterized Zero-GPU Simulators & Cross-Plane Flywheel Calculator
1. Implement `app/backend/simulators.py` covering all 9 labs (`lab01`–`lab09`) with Pydantic range validation and explicit `BreakpointAlert` triggers (matching `vision/BACKEND-SYSTEM-DESIGN.md` §3).
2. **Baseline Parity Invariant:** Calling `simulate(lab_id, default_params)` MUST reproduce the exact baseline metrics in `data/exports/lab-verification-results.json` within `0.1%` tolerance.
3. Implement `app/backend/flywheel.py` (`POST /api/v1/vision/flywheel-calc`) combining KV memory, RDMA disaggregation, RLVR rollout cost, and $p^T$ harness survival into one unified diagnosis.
4. Implement `app/backend/export_static.py`.
5. **Gate:** `pytest app/backend/tests/test_simulators.py` passes 100% including explicit tests for every breakpoint trigger (e.g., 10G Eth breaks disaggregation, cross-node TP=8 stalls, `p=0.05` triggers GRPO zero-advantage alert).

### Milestone 3 — Frontend Space (All 5 Views + Interactive SVG Flywheel & Tradeoff Lab)
1. Scaffold Vite + React + TypeScript under `app/frontend/` with `tokens.css` (light + dark themes, zero external CDN requests).
2. Build `api/client.ts` with automatic fallback to `static-data/*.json` if API is offline.
3. Implement all 5 pages:
   - `VisionaryPage.tsx` (Interactive 5-Plane Flywheel SVG + Cross-Plane What-If Bar + 6 Contradictions Strip)
   - `PapersAtlasPage.tsx` (Multi-facet filter bar + Table/Card toggle + SHA-256 provenance footer)
   - `TradeoffLabPage.tsx` (8-tab switcher + bounded sliders + Breakpoint Preset buttons + pure SVG `TradeoffChart` + `BreakpointBanner`)
   - `PlaneDetailPage.tsx` (4-Beat Engineering Arc for each of the 5 Product Planes)
   - `LearnStudioPage.tsx` (8 progressive-disclosure MML cards + transfer quiz rubrics + 24 NotebookLM kit links)
4. **Gate:** `npm run build` exits `0` with TypeScript strict mode (`tsc --noEmit`) and zero external CDN URLs in `dist/`.

### Milestone 4 — End-to-End Verification & CI Wiring
1. Run `app/frontend/tests/verify_ui.mjs` (Playwright headless Chromium) against the running FastAPI server across all 5 routes at **`1280×800` desktop** and **`390×844` mobile** in both **Light** and **Dark** themes.
   - Assert: `0` console errors, `0` uncaught page errors, `0` failed API requests, `0` horizontal scroll overflows (`document.documentElement.scrollWidth <= window.innerWidth`).
   - Assert: interactive slider change on `/lab` updates chart DOM and triggers a visible `BreakpointBanner`.
2. Add `.github/workflows/workbench-ci.yml` running `pytest`, `why_ladder.py validate`, `labs/run_all_labs.py`, `npm run build`, and Playwright UI verification on every push/PR.

---

## 3. Strict "Do Not Break" Invariants for Codex
1. **Never fabricate numbers, citations, or benchmarks.** Every metric displayed in the UI must come from `papers/catalog.json`, `labs/`, `mml/*.json`, or `vision/planes.json`.
2. **Never flip `claims_allowed` to `true`** or alter `review_status: "draft_awaiting_meaning_review"` in `mml/*.json`.
3. **Never touch `raw-material/`** or break existing `labs/run_all_labs.py` and `.github/workflows/signal-desk.yml`.
4. **Zero external CDN dependencies** (no Google Fonts, no unpkg/jsdelivr `<script>` tags) so the workbench works offline and passes strict air-gapped verification.
5. **Every simulator breakpoint must be falsifiable and reversible:** moving a slider back inside the safe operating regime must clear the `BreakpointBanner` immediately.
