import { base, href, isApiLive } from "../api/client";

const FIVE_PLANE_COVERAGE = [
  {
    index: "Plane 01",
    title: "Chip Math & Memory Speed",
    detail:
      "Fast math cores wait on slower main chip memory (HBM) unless data is reused on-chip.",
  },
  {
    index: "Plane 02",
    title: "Sparse Models & Multi-Chip Training",
    detail:
      "Activate only a small slice of model weights per word and compress saved conversation history (KV cache).",
  },
  {
    index: "Plane 03",
    title: "Checkable-Answer Training",
    detail:
      "Grade model answers with automated tests (RLVR) and cap slow runs so chips do not sit idle.",
  },
  {
    index: "Plane 04",
    title: "Split-Phase Serving",
    detail:
      "Separate prompt reading from word-by-word writing onto different chip pools to stop sudden response freezes.",
  },
  {
    index: "Plane 05",
    title: "Step-Checked Harness & Safety",
    detail:
      "Verify each coding step, trim old context, and require human sign-off before rollout.",
  },
] as const;

const PLAIN_ENGLISH_BASICS = [
  {
    term: "Tokens (Word Pieces)",
    summary:
      "AI models read and write text in small word pieces called tokens.",
  },
  {
    term: "Chip Memory vs. Chip Math",
    summary:
      "Main chip memory feeds numbers much slower than math cores can multiply them.",
  },
  {
    term: "Saved Conversation Memory (KV Cache)",
    summary:
      "Storing past word math avoids recomputing the whole prompt on every new word.",
  },
  {
    term: "Sparse Experts (MoE)",
    summary:
      "Routing each word to a few specialist layers cuts math cost while keeping full model knowledge.",
  },
  {
    term: "Checkable-Answer Training (RLVR)",
    summary:
      "Training on math and code tasks lets automated tests grade each attempt objectively.",
  },
  {
    term: "Human Review Gates",
    summary:
      "Offline tests never authorize production; accountable human owners must sign off first.",
  },
] as const;

const PUBLISHING_SHOWCASE = [
  {
    index: "01 · Whitepaper",
    title: "First-Principles 5-Whys Whitepaper",
    detail:
      "Plain-English study brief covering all 5 planes, the 3–5 year future and commercial chapter, and a 14-term Word Key. Assumes zero prior background.",
    path: "/publishing/whitepaper",
    cta: "Open Whitepaper",
  },
  {
    index: "02 · Technical Keynote",
    title: "16-Slide Conference Keynote Deck",
    detail:
      "Interactive 16:9 keynote deck with Word Key (W), speaker notes, overview grid, and PDF print mode across all 5 engineering planes.",
    path: "/publishing/slides",
    cta: "Open Keynote Deck",
  },
  {
    index: "03 · Investor & Marketing Deck",
    title: "12-Slide Investor & Commercial Pitch Deck",
    detail:
      "Shows where AI budgets leak, what shifts over the next 3–5 years, how unit economics change, and which review gates stay closed.",
    path: "/publishing/investor-deck",
    cta: "Open Investor Deck",
  },
  {
    index: "04 · 3–5 Year & Commercial Atlas",
    title: "Plain-English Future Outlook & 12 Topic Guides",
    detail:
      "Maps 3–5 year hardware, model, serving, and agent shifts alongside 12 source-pinned plain-English topic guides for every team.",
    path: "/publishing/future-atlas",
    cta: "Open Future Atlas",
  },
  {
    index: "05 · Ecosystem & Patents",
    title: "14-Slide SOTA, Startup Landscape & Patent White-Space Deck",
    detail:
      "25+ verified startups, granted vs. pending patent map, 2×2 quadrant, 3 new 2.5D illustrations, 10+ inline SVGs, and Word Key (W).",
    path: "/publishing/ecosystem-deck",
    cta: "Open Ecosystem Deck",
  },
] as const;

const ENTERPRISE_PREREQUISITES = [
  "OIDC identity provider (company sign-in and role assignment)",
  "Managed Postgres 16 with row-level security (tenant isolation)",
  "External WORM audit storage and KMS signing key custody",
  "Written held-out workload and data-rights sign-off",
] as const;

const LANDING_PATH_CARD_STYLE = {
  padding: "12px 14px",
  border: "1px solid var(--border-subtle)",
  borderRadius: "8px",
  background: "var(--bg-canvas)",
  minWidth: 0,
} as const;

export function WelcomePage({ onSignIn }: { onSignIn: () => void }) {
  const apiLive = isApiLive();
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
          From chip memory limits to human-reviewed agent rollouts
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
    <section
      aria-label="New to AI Systems? Plain-English Guide"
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
          New to AI Systems? Plain-English Guide (No Background Needed)
        </span>
        <span style={{ fontSize: "13px", color: "var(--ink-muted)" }}>
          Six core terms explained in one sentence each
        </span>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 220px), 1fr))",
          gap: "12px",
        }}
      >
        {PLAIN_ENGLISH_BASICS.map((item) => (
          <article
            key={item.term}
            style={{
              minWidth: 0,
              padding: "12px 14px",
              background: "var(--bg-canvas)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "8px",
              overflowWrap: "anywhere",
            }}
          >
            <strong
              style={{
                display: "block",
                fontFamily: "var(--font-label)",
                fontSize: "14px",
                fontWeight: 600,
                color: "var(--ink-primary)",
                marginBottom: "4px",
              }}
            >
              {item.term}
            </strong>
            <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.45, color: "var(--ink-muted)" }}>
              {item.summary}
            </p>
          </article>
        ))}
      </div>
    </section>
    <section
      aria-label="Course Whitepaper and Conference Deck"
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
          Complete Publishing Suite
        </span>
        <span style={{ fontSize: "13px", color: "var(--ink-muted)" }}>
          Source-verified whitepaper, keynote deck, investor pitch, and 3–5 year atlas
        </span>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 240px), 1fr))",
          gap: "12px",
          minWidth: 0,
        }}
      >
        {PUBLISHING_SHOWCASE.map((item) => (
          <article
            key={item.path}
            style={{
              minWidth: 0,
              padding: "14px 16px",
              background: "var(--bg-canvas)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "8px",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              gap: "10px",
              overflowWrap: "anywhere",
            }}
          >
            <div>
              <div
                style={{
                  marginBottom: "4px",
                  fontFamily: "var(--font-mono)",
                  fontSize: "11px",
                  color: "var(--tone)",
                  letterSpacing: "0.06em",
                  textTransform: "uppercase",
                }}
              >
                {item.index}
              </div>
              <strong
                style={{
                  display: "block",
                  fontFamily: "var(--font-label)",
                  fontSize: "16px",
                  fontWeight: 600,
                  color: "var(--ink-primary)",
                  marginBottom: "6px",
                }}
              >
                {item.title}
              </strong>
              <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.5, color: "var(--ink-muted)" }}>
                {item.detail}
              </p>
            </div>
            <div>
              {apiLive ? (
                <a
                  href={base + item.path.replace(/^\/+/, "")}
                  target="_blank"
                  rel="noreferrer"
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "6px",
                    minHeight: "36px",
                    padding: "6px 12px",
                    borderRadius: "6px",
                    border: "1px solid var(--border-strong)",
                    background: "var(--bg-surface)",
                    color: "var(--ink-primary)",
                    fontFamily: "var(--font-label)",
                    fontWeight: 600,
                    fontSize: "13px",
                    textDecoration: "none",
                  }}
                >
                  {item.cta} <span aria-hidden="true">↗</span>
                </a>
              ) : (
                <span
                  style={{
                    display: "inline-block",
                    fontFamily: "var(--font-mono)",
                    fontSize: "12px",
                    color: "var(--ink-muted)",
                    overflowWrap: "anywhere",
                  }}
                >
                  {item.path}
                </span>
              )}
            </div>
          </article>
        ))}
      </div>
    </section>
    <section
      aria-label="Community Sandbox and Enterprise Onboarding"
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
          Community Sandbox &amp; Enterprise Onboarding
        </span>
        <span style={{ fontSize: "13px", color: "var(--ink-muted)" }}>
          Explore zero-GPU labs freely or review enterprise cutover prerequisites
        </span>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 260px), 1fr))",
          gap: "12px",
          minWidth: 0,
        }}
      >
        <article
          style={{
            minWidth: 0,
            padding: "14px 16px",
            background: "var(--bg-canvas)",
            border: "1px solid var(--border-subtle)",
            borderRadius: "8px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            gap: "12px",
            overflowWrap: "anywhere",
          }}
        >
          <div>
            <div
              style={{
                marginBottom: "4px",
                fontFamily: "var(--font-mono)",
                fontSize: "11px",
                color: "var(--tone)",
                letterSpacing: "0.06em",
                textTransform: "uppercase",
              }}
            >
              Community Sandbox · No Sign-In
            </div>
            <strong
              style={{
                display: "block",
                fontFamily: "var(--font-label)",
                fontSize: "16px",
                fontWeight: 600,
                color: "var(--ink-primary)",
                marginBottom: "6px",
              }}
            >
              Run all 13 zero-GPU labs and plain-English guides without credentials
            </strong>
            <p style={{ margin: "0 0 8px", fontSize: "13px", lineHeight: 1.5, color: "var(--ink-muted)" }}>
              Anyone can inspect the interactive tradeoff labs and plain-English study guides without OIDC credentials. You can also run all 13 deterministic Python labs locally on any laptop:
            </p>
            <code
              style={{
                display: "block",
                padding: "8px 10px",
                borderRadius: "6px",
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-surface)",
                fontFamily: "var(--font-mono)",
                fontSize: "12px",
                color: "var(--ink-primary)",
                overflowWrap: "anywhere",
              }}
            >
              python3 labs/run_all_labs.py
            </code>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
            <a
              href={href("/lab")}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "6px",
                minHeight: "36px",
                padding: "6px 12px",
                borderRadius: "6px",
                border: "1px solid var(--border-strong)",
                background: "var(--bg-surface)",
                color: "var(--ink-primary)",
                fontFamily: "var(--font-label)",
                fontWeight: 600,
                fontSize: "13px",
                textDecoration: "none",
              }}
            >
              Open Tradeoff Lab <span aria-hidden="true">→</span>
            </a>
            <a
              href={href("/learn")}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "6px",
                minHeight: "36px",
                padding: "6px 12px",
                borderRadius: "6px",
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-surface)",
                color: "var(--ink-primary)",
                fontFamily: "var(--font-label)",
                fontWeight: 600,
                fontSize: "13px",
                textDecoration: "none",
              }}
            >
              Open Learn Studio <span aria-hidden="true">→</span>
            </a>
          </div>
        </article>
        <article
          style={{
            minWidth: 0,
            padding: "14px 16px",
            background: "var(--bg-canvas)",
            border: "1px solid var(--border-subtle)",
            borderRadius: "8px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            gap: "12px",
            overflowWrap: "anywhere",
          }}
        >
          <div>
            <div
              style={{
                marginBottom: "4px",
                fontFamily: "var(--font-mono)",
                fontSize: "11px",
                color: "var(--tone)",
                letterSpacing: "0.06em",
                textTransform: "uppercase",
              }}
            >
              Enterprise Readiness · External Owner Gates
            </div>
            <strong
              style={{
                display: "block",
                fontFamily: "var(--font-label)",
                fontSize: "16px",
                fontWeight: 600,
                color: "var(--ink-primary)",
                marginBottom: "6px",
              }}
            >
              Four external prerequisites before production cutover
            </strong>
            <p style={{ margin: "0 0 8px", fontSize: "13px", lineHeight: 1.5, color: "var(--ink-muted)" }}>
              Repository checks pass locally, but production rollout stays closed until responsible owners connect four external controls:
            </p>
            <ul
              style={{
                margin: 0,
                paddingLeft: "18px",
                display: "flex",
                flexDirection: "column",
                gap: "4px",
                fontSize: "13px",
                lineHeight: 1.45,
                color: "var(--ink-muted)",
              }}
            >
              {ENTERPRISE_PREREQUISITES.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
          <div>
            <button
              type="button"
              onClick={onSignIn}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "6px",
                minHeight: "36px",
                padding: "6px 12px",
                borderRadius: "6px",
                border: "1px solid var(--border-strong)",
                background: "var(--bg-surface)",
                color: "var(--ink-primary)",
                fontFamily: "var(--font-label)",
                fontWeight: 600,
                fontSize: "13px",
                cursor: "pointer",
              }}
            >
              Inspect cutover readiness <span aria-hidden="true">→</span>
            </button>
          </div>
        </article>
      </div>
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
      <p>Compare coding-agent setups on the same tasks, count the full cost of failed attempts and retries, and inspect every limit before anyone approves a rollout.</p>
      <div className="landing-actions">
        <a className="button-primary" href={href("/decisions")}>Review tenant decisions <span aria-hidden="true">→</span></a>
        <a className="button-secondary" href={href("/lab")}>Explore tradeoff labs</a>
      </div>
    </div>
    <aside className="landing-status" aria-label="Live platform status">
      <div className="status-heading"><span className={integrityVerified ? "status-dot" : "status-dot status-dot-bad"}></span>
        <span>{integrityVerified ? "Source catalogue verified" : "Source integrity check failed"}</span>
      </div>
      <p>Verified study inventory</p>
      <div className="status-numbers" style={{ flexWrap: "wrap", gap: "16px 24px" }}>
        <div><strong>{paperCount}</strong><span>primary papers</span></div>
        <div><strong>{labCount}</strong><span>verification labs</span></div>
        {typeof mmlCount === "number" && <div><strong>{mmlCount}</strong><span>plain-English guides</span></div>}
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
      <a href={href("/lab")} style={LANDING_PATH_CARD_STYLE}><span>03 · Compare</span><strong>Speed &amp; cost tradeoff labs</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/planes")} style={LANDING_PATH_CARD_STYLE}><span>04 · Inspect</span><strong>Five system planes (1–5)</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/learn")} style={LANDING_PATH_CARD_STYLE}><span>05 · Study</span><strong>Plain-English guides (MML)</strong><i aria-hidden="true">↗</i></a>
    </div>
  </section>;
}
