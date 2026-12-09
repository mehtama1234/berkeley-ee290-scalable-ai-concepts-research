# Frontend Space & UX System Design — AetherStack Operator Workbench

> The UI supports research discovery and tenant-scoped review of coding-agent decisions. It keeps synthetic, modeled, measured, and authorized states distinct. A dashboard or signed report does not by itself authorize held-out access or production use.

## 1. Visual language

- Use the warm editorial canvas, high-contrast ink, and light/dark custom properties in `app/frontend/src/styles/tokens.css`.
- Keep display typography serif and navigation, controls, and body text sans-serif. Use monospace for hashes and technical values. Load no external fonts or assets.
- Use the rust accent for breakpoints and material warnings. Keep data state and evidence status legible without color alone.
- Present status values from the backend or pinned source data. Label modeled results and synthetic examples at the point of use.

## 2. Entry and operator workflows

The sticky navigation offers **Overview**, **Decision review**, **Papers & findings**, **Tradeoff lab**, **Product planes**, and **MML & podcasts**, alongside theme and sign-out controls when applicable.

### Signed-out welcome page

When OIDC is configured and there is no active session, `WelcomePage` explains matched evaluation, reviewable operator decisions, and the role of external gates. Its primary action starts the configured organization sign-in flow. The page states that signing in does not authorize held-out data access or production deployment.

### Workbench overview (`/`)

The overview explains the primary decision: which coding-agent policy delivers acceptable patches on time at lower complete cost. Its connected landing status card reads catalogue integrity and paper/lab counts from the API. Links lead to tenant decision review, source-backed research, and tradeoff labs. The card explicitly says dashboard results do not authorize held-out access or production use.

The overview then exposes operator tools for capacity tradeoffs, trial readiness, evidence, production gates, recovery, and signer rotation. These sections remain separate from the research landing hero so operators can navigate directly while the broader workbench remains available below it.

The private-evidence workspace also imports bounded provider-review packages as individual artifact files, displays the resulting tenant bundle digest, and submits reconciliation against an existing tenant preregistration. It can load and page through the append-only tenant attempt history, showing whether each attempt matches the latest package policy and preregistration. Operators can download the loaded pages in a tenant-bound JSON envelope; each attempt includes a locally hash-checkable audit event and attempt digest. Run `python3 scripts/provider_review_history_export.py <export.json> [<older-page-export.json> ...] --expected-tenant-id <tenant> --expected-bundle-sha256 <digest>` to verify content and cursor links. A complete history requires pages starting at the newest cursor and continuing to the oldest page. An operator can create a custodian-signed checkpoint of a complete export with `scripts/provider_review_history_checkpoint.py`; the exact trust-manifest pin and operational limits are documented in [Provider-review history checkpoints](PROVIDER-REVIEW-HISTORY-CHECKPOINTS.md). The same tenant workspace offers a read-only retention receipt check over artifacts in a stored bundle. It requires the provider-package-reviewer OIDC role, checks the exact tenant, provider bundle, checkpoint, export, receipt, and caller-pinned service key, and writes only a hash-only access event to the audit chain. It makes no network request and does not persist the report. These checks do not authenticate the issuer or prove independent custody or latest-head/rollback protection, and they grant no evidence-use or production permission. A successful package reconciliation remains a review result: it grants neither evidence-use permission nor production access.

### Tenant decision review (`/decisions`)

The page loads recent records from tenant-scoped backend APIs, shows evidence origin/status, prediction assessment blockers, and operator feedback, and exports a review packet. A decision owner can load the current packet review-basis digest and feedback cursor, then append a choice bound to that basis. If the packet is stale, the backend rejects the write and the operator must load the new basis. Outcome reviewers can run a read-only outcome preflight before appending an implementation/outcome summary and optional local evidence digest pair. Preflight writes no audit event; submitted outcomes are append-only, tenant-scoped, and role-gated. These audit entries do not themselves change a saved recommendation or authorize execution. Frontend visibility does not grant backend permission.

The same page can replay a recommendation-feedback package from its seven exact JSON inputs. It checks that both review packets match the authenticated tenant and selected decision, then rebuilds and compares the package through the existing verifier. This review requires the decision-owner role, does not persist the uploaded artifacts or a review report, and marks all rights, held-out, production, causal, independence, and policy authorization claims false. It replays caller-supplied preflight files; it does not independently authenticate their real-world claims.

### Research and evidence atlas (`/papers`)

Search and filter papers by theme, research lens, fundamental limit, and product plane. Cards and comparison views expose results, source provenance, and what the evidence does not establish.

### Tradeoff lab (`/lab`)

The lab view provides bounded simulator controls, baseline reset, breakpoint presets, responsive visualizations, and links to supporting research. The Lab 09 status panel reports pinned estimate and witness verification fields; it does not claim to recompute calibration inputs or grant access.

### Product planes (`/planes/:planeId`)

Five architecture boards connect constraints, failure modes, backend components, KPIs, papers, and related labs.

### Active learning (`/learn`)

Eight MML cards retain the visible `draft_awaiting_meaning_review · claims_allowed: false` state and link to locally served learning and podcast-kit documents.

## 3. Connected data and trust boundaries

- `App.tsx` resolves OIDC session scope and permissions before rendering the tenant workspace. In configured mode, browser requests attach the bearer token; expired sessions return to sign-in.
- A static-only build labels its overview as an offline snapshot and reads the bundled catalogue fixtures. In API-backed mode, network errors, required-route misses, server errors, and non-JSON responses surface through the route error boundary instead of silently switching to fixture data. Optional 404s remain unavailable; they do not switch the Workbench into static mode.
- `api/client.ts` owns typed API reads, tenant decision requests, review exports, and the Lab 09 runtime-pin status call. Decision review data comes from `/api/v1/decision-records`; the landing inventory comes from `/api/v1/health` and research endpoints.
- Route-level API failures are contained by `WorkbenchErrorBoundary`, which reports the current error and retries the route subtree without losing the navigation shell or requiring a full reload.
- The frontend displays backend-authored statuses. It does not replace server authorization, independently verify source bytes, authenticate trust-root origin, prove anti-rollback, or authorize a workload.
- Local/static data is for exploration. It must not be presented as a tenant decision or a measured operator result.
- Fixed experiment panels identify repository-hosted results at the point of display; those artifacts record prior runs and are not live runs or tenant workloads. The fleet panel separately identifies its live API report versus its potentially stale static snapshot.

## 4. Source tree

```text
app/frontend/src/
├── App.tsx
├── api/
│   ├── client.ts
│   ├── oidc.ts
│   └── types.ts
├── components/
│   ├── TopNav.tsx
│   ├── CodingDecision.tsx
│   ├── TrialReadiness.tsx
│   ├── ProductionGatePanel.tsx
│   ├── TradeoffChart.tsx
│   └── MmlCard.tsx
├── pages/
│   ├── WelcomePage.tsx
│   ├── VisionaryPage.tsx
│   ├── DecisionReviewPage.tsx
│   ├── PapersAtlasPage.tsx
│   ├── TradeoffLabPage.tsx
│   ├── PlaneDetailPage.tsx
│   └── LearnStudioPage.tsx
└── styles/tokens.css
```

## 5. Verification targets

- Build with `npm run build`.
- Verify the connected desktop/mobile and light/dark page routes with `npm run verify:ui`.
- Verify configured sign-in, token attachment, and session expiry with `npm run verify:oidc`.
- Keep the visible data-rights, held-out, production, and trust-origin gates false without independently verified operator evidence.
