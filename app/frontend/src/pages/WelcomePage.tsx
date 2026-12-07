import { href } from "../api/client";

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
  integrityVerified,
}: {
  paperCount: number;
  labCount: number;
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
      <div className="status-numbers"><div><strong>{paperCount}</strong><span>primary papers</span></div><div><strong>{labCount}</strong><span>verification labs</span></div></div>
      <div className="status-boundary"><span>Evidence boundary</span><strong>Dashboard results do not authorize held-out access or production use.</strong></div>
    </aside>
    <div className="landing-paths" aria-label="Choose a workflow">
      <a href={href("/decisions")}><span>01 · Review</span><strong>Tenant decision records</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/papers")}><span>02 · Explore</span><strong>Research and evidence</strong><i aria-hidden="true">↗</i></a>
      <a href={href("/lab")}><span>03 · Compare</span><strong>Serving tradeoff labs</strong><i aria-hidden="true">↗</i></a>
    </div>
  </section>;
}
