import { href } from "../api/client";

const FIVE_PLANE_COVERAGE = [
  {
    index: "Plane 01",
    title: "Silicon Roofline",
    detail: "HBM bandwidth, tensor utilization, and compute-to-memory ceilings.",
  },
  {
    index: "Plane 02",
    title: "Sparse Memory & 5D Training",
    detail: "KV compression, activation footprint, and multi-axis sharding.",
  },
  {
    index: "Plane 03",
    title: "Async RLVR",
    detail: "Rollout staleness caps, verifier throughput, and policy update delay.",
  },
  {
    index: "Plane 04",
    title: "Disaggregated Serving",
    detail: "Prefill/decode separation, interconnect transfer, and tail latency.",
  },
  {
    index: "Plane 05",
    title: "Verified Harness & Safety",
    detail: "Step checks, context compaction, and tenant-scoped review gates.",
  },
] as const;

const LANDING_PATH_CARD_STYLE = {
  padding: "12px 14px",
  border: "1px solid var(--border-subtle)",
  borderRadius: "8px",
  background: "var(--bg-canvas)",
  minWidth: 0,
} as const;

export function WelcomePage({ onSignIn }: { onSignIn: () => void }) {
  return <main className="welcome-page">
    <header className="welcome-brand"><span className="brand-mark" aria-hidden="true">A</span>AetherStack</header>
    <section className="welcome-hero" aria-labelledby="welcome-title">
      <div>
        <p className="eyebrow">Evidence-led coding-agent operations</p>
        <h1 id="welcome-title">Decide what works before it reaches production.</h1>
        <p className="welcome-copy">Compare coding-agent policies on matched tasks, account for the full cost of retries, and keep every recommendation reviewable by the people responsible for the outcome.</p>
        <button className="button-primary" onClick={onSignIn}>Sign in to your workspace <span aria-hidden="true">→</span></button>
        <p className="welcome-note">Tenant-scoped operator workflows. Sign-in does not authorize held-out data access or production deployment.</p>
      </div>
      <div className="welcome-proof" aria-label="Platform principles">
        <div className="proof-index">01 <span>Measure</span></div>
        <p>Compare the incumbent, serving planner, and candidate policy on the same eligible workload.</p>
        <div className="proof-index">02 <span>Review</span></div>
        <p>Keep source integrity, uncertainty, attributable cost, and owner decisions visible.</p>
        <div className="proof-index">03 <span>Gate</span></div>
        <p>Require separate evidence and accountable approval before held-out use or production.</p>
      </div>
    </section>
    <section
      aria-label="Five-plane platform coverage"
      style={{
        marginTop: "0",
        marginBottom: "28px",
        padding: "18px 20px",
        background: "var(--bg-surface)",
        border: "1px solid var(--border-subtle)",
        borderRadius: "10px",
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "baseline",
          justifyContent: "space-between",
          gap: "6px 16px",
          marginBottom: "14px",
        }}
      >
        <span
          style={{
            fontFamily: "var(--font-label)",
            fontSize: "12px",
            fontWeight: 700,
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            color: "var(--tone)",
          }}
        >
          5-Plane Platform Coverage
        </span>
        <span style={{ fontSize: "13px", color: "var(--ink-muted)" }}>
          Silicon ceiling to verified agent execution
        </span>
      </div>
      <ol
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 175px), 1fr))",
          gap: "12px",
          listStyle: "none",
          margin: 0,
          padding: 0,
        }}
      >
        {FIVE_PLANE_COVERAGE.map((plane, idx) => (
          <li
            key={plane.index}
            style={{
              minWidth: 0,
              padding: "12px 14px",
              background: "var(--bg-canvas)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "8px",
              overflowWrap: "anywhere",
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "8px",
                marginBottom: "4px",
                fontFamily: "var(--font-mono)",
                fontSize: "11px",
                color: "var(--tone)",
                letterSpacing: "0.06em",
                textTransform: "uppercase",
              }}
            >
              <span>{plane.index}</span>
              {idx < FIVE_PLANE_COVERAGE.length - 1 && <span aria-hidden="true">→</span>}
            </div>
            <strong
              style={{
                display: "block",
                fontFamily: "var(--font-label)",
                fontSize: "15px",
                fontWeight: 600,
                color: "var(--ink-primary)",
                marginBottom: "4px",
              }}
            >
              {plane.title}
            </strong>
            <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.45, color: "var(--ink-muted)" }}>
              {plane.detail}
            </p>
          </li>
        ))}
      </ol>
    </section>
    <section className="welcome-capabilities" aria-label="AetherStack workflow">
      <article><span>01 / Evaluate</span><h2>Compare complete policies</h2><p>Matched-task analysis reports quality, deadlines, uncertainty, and cost per accepted result.</p></article>
      <article><span>02 / Govern</span><h2>Keep decisions reviewable</h2><p>Tenant-scoped records connect recommendations to evidence, feedback, and review packets.</p></article>
      <article><span>03 / Operate</span><h2>Keep safety gates explicit</h2><p>Identity, data rights, audit, deployment, and recovery remain visible operator responsibilities.</p></article>
    </section>
    <footer className="welcome-footer"><span>Research and operator workbench</span><span>Estimates are not trial results or production authorization.</span></footer>
  </main>;
}

export function LandingHero({
  paperCount,
  labCount,
  mmlCount,
  integrityVerified,
}: {
  paperCount: number;
  labCount: number;
  mmlCount?: number;
  integrityVerified: boolean;
}) {
  return <section className="landing-hero" aria-labelledby="landing-title">
    <div className="landing-copy">
      <p className="eyebrow">AetherStack · Operator workbench</p>
      <h1 id="landing-title">Make the next coding-agent decision with evidence you can review.</h1>
      <p>Evaluate policies on matched tasks, account for failed attempts and retries, then give operators a clear path to review the recommendation and its limits.</p>
      <div className="landing-actions">
        <a className="button-primary" href={href("/decisions")}>Review tenant decisions <span aria-hidden="true">→</span></a>
        <a className="button-secondary" href={href("/lab")}>Explore tradeoff labs</a>
      </div>
    </div>
    <aside className="landing-status" aria-label="Live platform status">
      <div className="status-heading"><span className={integrityVerified ? "status-dot" : "status-dot status-dot-bad"}></span>
        <span>{integrityVerified ? "Source catalogue verified" : "Source integrity check failed"}</span>
      </div>
      <p>Current research inventory</p>
      <div className="status-numbers" style={{ flexWrap: "wrap", gap: "16px 24px" }}>
        <div><strong>{paperCount}</strong><span>primary papers</span></div>
        <div><strong>{labCount}</strong><span>verification labs</span></div>
        {typeof mmlCount === "number" && <div><strong>{mmlCount}</strong><span>MML briefs</span></div>}
      </div>
      <div className="status-boundary"><span>Evidence boundary</span><strong>Dashboard results do not authorize held-out access or production use.</strong></div>
    </aside>
    <div
      className="landing-paths"
      aria-label="Choose a workflow"
      style={{
        gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 190px), 1fr))",
        gap: "12px",
        paddingTop: "18px",
        marginTop: "6px",
      }}
    >
      <a href={href("/decisions")} style={LANDING_PATH_CARD_STYLE}><span>01 · Review</span><strong>Tenant decision records</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/papers")} style={LANDING_PATH_CARD_STYLE}><span>02 · Explore</span><strong>Research and evidence</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/lab")} style={LANDING_PATH_CARD_STYLE}><span>03 · Compare</span><strong>Serving tradeoff labs</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/planes")} style={LANDING_PATH_CARD_STYLE}><span>04 · Inspect</span><strong>Product planes (1–5)</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/learn")} style={LANDING_PATH_CARD_STYLE}><span>05 · Study</span><strong>MML &amp; Why-Ladders</strong><i aria-hidden="true">↗</i></a>
    </div>
  </section>;
}
