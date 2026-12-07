# Frontend Space & UX System Design — AetherStack Visionary Workbench

> **Lab inventory:** The interactive Lab view covers nine API schemas. Lab 09 is a cross-plane Horizon 3 scenario and displays its assumptions and evidence limitations directly in the view; it does not claim measured evaluation results.

> **Design Philosophy:** An editorial-meets-systems-engineering workspace—zero hype, zero cluttered marketing cards, zero external CDN dependencies. Every visualization is driven directly by verified data from `papers/catalog.json`, `vision/planes.json`, `mml/*.json`, and `/api/v1/labs/*/simulate`.

---

## 1. Visual Language & Design Tokens
- **Palette (Light + Dark Theme via CSS custom properties, no hardcoded overrides):**
  - Warm editorial canvas (`--bg-canvas`, `--bg-surface`, `--border-subtle`) with high-contrast ink (`--ink-primary`, `--ink-muted`)
  - **One primary accent color** (`--accent-rust`: `#B84A27` light / `#E06D47` dark) reserved strictly for **active bottlenecks, triggered breakpoints, and the mandatory cross-plane catch loops**
  - Semantic badges for the **6 Fundamental Limits** (consistent pill colors across every view so users immediately spot `waiting_or_movement` vs. `feedback_or_delay` vs. `incentive_or_proxy_gap`)
- **Typography:** Clean editorial display serif for North-Star questions + crisp sans-serif for navigation/UI + monospace for metrics, SHA-256 hashes, FLOP/byte ratios, and latencies. (Zero external Google Fonts CDN calls; system fallback stack or vendored local fonts.)

---

## 2. Information Architecture — 5 Core Views

Sticky top bar: **`Visionary Flywheel` · `Papers & Findings` · `Tradeoff Lab` · `Product Planes` · `MML & Podcasts`** + Light/Dark toggle + live **Provenance Integrity Badge** (`SHA-256 Verified · 13 Papers · 8 Labs · Draft MML`).

### View 1: North-Star Command View (`/` — Visionary Flywheel)
- **Hero Band:** One concrete architectural question (*"Why do siloed AI stacks lose 2×–40× at the seams?"*) + italic first-principles answer + 4 live-counted KPI tiles (`17 Pinned Course PDFs`, `13 Primary Papers`, `5 Unified Product Planes`, `8 Zero-GPU Labs`).
- **Interactive 5-Plane Flywheel SVG (`1160×440`, responsive):**
  - Displays all 5 Product Planes as clickable nodes with their Fundamental Limit pills and North-Star KPIs.
  - Displays the **3 Compounding Flywheel Loops** as animated/highlightable directed edges (hovering a loop highlights the source plane, target plane, and exact verified mechanism).
  - **Live Cross-Plane What-If Bar** directly underneath: 4 quick toggles (`MLA KV Compression`, `400G RDMA Disaggregation`, `Async RLVR Cap`, `Step-Verified Harness`) calling `POST /api/v1/vision/flywheel-calc` to update the **Bottleneck Plane Indicator**, **Lifecycle Cost Index**, **p99 ITL**, and **20-Step Task Success %** in real time.
- **6 Contradictions Strip:** Compact expandable drawer cards from `findings/CONTRADICTIONS-AND-GAPS.md` (*The Hype* vs. *Verified Reality* vs. *Platform Rule*).

### View 2: Papers & Empirical Signal Atlas (`/papers`)
- **Multi-Facet Filter Bar (<50 ms client/API filter):**
  - Search input (`q`)
  - Filter chips: **Theme (T1–T8)**, **3-Lens (`Academia` · `Industrial Lab` · `Industry`)**, **Fundamental Limit (6)**, **Product Plane (P1–P5)**
- **Toggleable Layout:** Dense **Comparison Table** OR **Paper Signal Cards** grid.
- **Each Paper Signal Card displays:**
  - Title + Year + Venue + external link
  - Lens badge + Fundamental Limit badge + Product Plane link
  - **What Changed** + **Verified Quantitative Delta** (highlighted monospace)
  - **Breakpoint / What It Does Not Prove** (amber/rust callout box)
  - **Provenance Footer:** `pinned_local_source`, truncated `source_sha256`, `inspection_scope`

### View 3: Interactive Zero-GPU Tradeoff Lab (`/lab`)
- **8-Tab Lab Switcher** (`Lab 01`–`Lab 08`) corresponding 1-to-1 with the 8 themes.
- **Split-Pane Workspace:**
  - **Left Pane (Controls):** Bounded sliders/toggles matching `simulators.py` parameters + "Reset to Verified Baseline" button + "Trigger Breakpoint Preset" button (e.g., *Switch 400G RDMA → 10G Ethernet*, *Cross-Node TP=8*, *20-Step Open Loop*).
  - **Right Pane (Live Visualization):**
    - Deterministic SVG bar/line chart comparing **Baseline vs. Simulated** metrics (zero heavy chart-library bloat; pure SVG or lightweight Recharts/uPlot).
    - **Breakpoint Alert Banner** (rust accent) whenever a physical limit trips (e.g., *"BREAKPOINT TRIPPED: 10G Ethernet KV transfer (3,221 ms) exceeds prefill compute (320 ms) — disaggregation loses to colocation!"*).
    - Plain-language **Takeaway Strip** + link to the corresponding MML Brief & Deep Survey.

### View 4: Product Plane Deep-Dive Boards (`/planes/:planeId`)
Dedicated architectural board for each of the 5 Product Planes following a strict **4-Beat Engineering Arc**:
1. **`01 · The Physical Wall`** — Which fundamental limit(s) this plane attacks + measured failure numbers.
2. **`02 · Why Naive Shortcuts Fail`** — Linked contradictions & breakpoints from `findings/CONTRADICTIONS-AND-GAPS.md`.
3. **`03 · SOTA Mechanism & Backend Topology`** — Exact SOTA stack, component diagram, and cross-plane API contracts.
4. **`04 · North-Star KPIs & Kill Criteria`** — Measurable target thresholds, explicit disproof/fallback rules, linked Papers, and linked Zero-GPU Lab.

### View 5: Active Learning & NotebookLM Studio (`/learn`)
- **8 Validated 5-Rung Why-Ladder + 3-Layer MML Cards:**
  - Always displays honest status pill (`draft_awaiting_meaning_review · claims_allowed: false`).
  - Progressive disclosure: **Layer 1 (Everyday Words)** → **Layer 2 (Analogy + Where It Breaks + Transfer Quiz with Revealable Rubric)** → **Layer 3 (Precise Technical Terms + Evidence Boundaries)**.
- **NotebookLM Podcast Kit Drawer:** Direct links to all 24 generated files (`source.md`, `clean-writeup.md`, `podcast-prompt.txt`) + Google Drive synced folder link.

---

## 3. Component Tree & TypeScript Contracts (`app/frontend/src/`)

```text
app/frontend/src/
├── main.tsx
├── App.tsx                       # Router + ThemeProvider + IntegrityStatusBanner
├── api/
│   ├── client.ts                 # Typed fetch wrapper with automatic static-JSON fallback
│   └── types.ts                  # Mirror of backend Pydantic schemas
├── components/
│   ├── TopNav.tsx
│   ├── LimitBadge.tsx            # Canonical badge for the 6 fundamental limits
│   ├── FlywheelDiagram.tsx       # Interactive 5-Plane SVG with 3 clickable loops
│   ├── PaperCard.tsx             # Paper Signal Card with SHA-256 provenance footer
│   ├── TradeoffChart.tsx         # Pure SVG responsive bar/comparison chart
│   ├── BreakpointBanner.tsx      # Rust-accent alert for physical limit violations
│   └── MmlCard.tsx               # 3-Layer progressive disclosure + transfer quiz
└── pages/
    ├── VisionaryPage.tsx         # /
    ├── PapersAtlasPage.tsx       # /papers
    ├── TradeoffLabPage.tsx       # /lab
    ├── PlaneDetailPage.tsx       # /planes/:planeId
    └── LearnStudioPage.tsx       # /learn
```

---

## 4. Responsive, Accessibility & Performance Budgets
- **Breakpoints Verified:** `1280×800` desktop and `390×844` mobile in both **Light** and **Dark** themes with **0 horizontal overflow** and **0 console errors**.
- **Performance:** Initial JS bundle `< 250 KB` gzipped; filter/search `< 50 ms`; slider-to-chart simulation round-trip `< 30 ms` locally.
- **Accessibility:** Full keyboard navigation across tabs, sliders, and `<details>` rubrics; WCAG AA contrast (`>= 4.5:1`) in both themes; `aria-label` on all SVG diagrams and range inputs.
