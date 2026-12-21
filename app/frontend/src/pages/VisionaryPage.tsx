import { FlywheelDiagram } from "../components/FlywheelDiagram";
import { CodingDecision } from "../components/CodingDecision";
import { FederatedEvidenceReport } from "../components/FederatedEvidenceReport";
import { TrialReadiness } from "../components/TrialReadiness";
import { ProductionGatePanel } from "../components/ProductionGatePanel";
import { RestoreAcceptancePanel } from "../components/RestoreAcceptancePanel";
import { SignerRotationLifecyclePanel } from "../components/SignerRotationLifecyclePanel";
import { PrivateEvidenceWorkspace } from "../components/PrivateEvidenceWorkspace";
import { CacheRetention } from "../components/CacheRetention";
import { PublicPatchTrial } from "../components/PublicPatchTrial";
import { HarnessCompaction } from "../components/HarnessCompaction";
import { RlvrScheduler } from "../components/RlvrScheduler";
import { ControlPlanePanel } from "../components/ControlPlanePanel";
import { FleetIntelligencePanel } from "../components/FleetIntelligencePanel";
import { PlatformDiagnosticsPanel } from "../components/PlatformDiagnosticsPanel";
import { useEffect, useState } from "react";
import { calculate } from "../api/client";
import type { Health, Vision, Findings, Params } from "../api/types";
import type { TrialActionPermissions } from "../api/client";
import { pretty, useResult } from "../components/shared";
import { LandingHero } from "./WelcomePage";

const toggles = {
  use_mla: "Compress saved conversation history (MLA KV compression)",
  use_disagg: "Split prompt reading and word writing over fast links (400G RDMA)",
  use_async: "Cap slow reasoning runs during training (Async RLVR)",
  use_harness: "Check each coding step and trim old context (Step-verified harness)",
};

const WORKSPACE_JUMP_TARGETS = [
  { id: "section-control-plane", label: "Control Plane" },
  { id: "section-fleet-atlas", label: "Fleet Atlas" },
  { id: "section-decision-review", label: "Decision Review" },
  { id: "section-production-gates", label: "Production Gates" },
  { id: "section-restore-acceptance", label: "Restore Acceptance" },
  { id: "section-private-evidence", label: "Private Evidence" },
  { id: "section-diagnostics", label: "Diagnostics & Publishing" },
  { id: "section-five-plane-flywheel", label: "5-Plane Flywheel" },
] as const;

const ANCHOR_WRAPPER_STYLE = {
  scrollMarginTop: "76px",
  minWidth: 0,
} as const;

export function VisionaryPage({
  vision,
  health,
  findings,
  draftScope,
  trialActionPermissions,
}: {
  vision: Vision;
  health: Health;
  findings: Findings;
  draftScope: string;
  trialActionPermissions: TrialActionPermissions;
}) {
  const [params, setParams] = useState<Params>({
    seq_len: 16384,
    daily_requests: 1,
    agent_steps: 20,
    interconnect_gbps: 400,
    use_mla: false,
    use_disagg: false,
    use_async: false,
    use_harness: false,
  });
  const calc = useResult(() => calculate(params), [params]);
  const jumpToSection = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  useEffect(() => {
    const hashQuery = window.location.hash.includes("?")
      ? window.location.hash.slice(window.location.hash.indexOf("?"))
      : "";
    const paramsFromUrl = new URLSearchParams(hashQuery || window.location.search);
    const targetSection = paramsFromUrl.get("section");
    if (targetSection) {
      window.requestAnimationFrame(() => {
        document.getElementById(targetSection)?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      });
    }
  }, []);

  return (
    <>
      <LandingHero
        paperCount={health.papers_count}
        labCount={health.labs_count}
        mmlCount={health.mml_count}
        integrityVerified={health.sha256_integrity_ok}
      />
      <nav
        aria-label="Platform jump bar"
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          gap: "8px",
          minWidth: 0,
          margin: "-16px 0 24px",
          padding: "12px 16px",
          background: "var(--bg-surface)",
          border: "1px solid var(--border-subtle)",
          borderRadius: "10px",
        }}
      >
        <span
          style={{
            fontFamily: "var(--font-label)",
            fontSize: "12px",
            fontWeight: 700,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
            color: "var(--ink-muted)",
            marginRight: "4px",
          }}
        >
          Jump to
        </span>
        {WORKSPACE_JUMP_TARGETS.map((item) => (
          <button
            key={item.id}
            type="button"
            className="sd-chip"
            onClick={() => jumpToSection(item.id)}
            style={{
              minWidth: 0,
              minHeight: "36px",
              padding: "5px 12px",
              fontSize: "13px",
              background: "var(--bg-canvas)",
            }}
          >
            {item.label}
          </button>
        ))}
      </nav>
      <header className="title">
        <small>Coding-agent capacity review</small>
        <h2>Which change delivers acceptable patches on time at lower cost?</h2>
        <p>
          Compare serving and harness policies on the same coding tasks,
          including the cost of failures and retries.
        </p>
        <p style={{ fontSize: "13px", color: "var(--ink-muted)", marginTop: "6px" }}>
          Plain-English guide: a policy is a fixed rule set for running the model,
          a patch is a proposed code fix, and total cost includes every failed attempt.
        </p>
      </header>
      <div id="section-control-plane" style={ANCHOR_WRAPPER_STYLE}>
        <ControlPlanePanel />
      </div>
      <div id="section-fleet-atlas" style={ANCHOR_WRAPPER_STYLE}>
        <FleetIntelligencePanel />
      </div>
      <PublicPatchTrial />
      <HarnessCompaction />
      <RlvrScheduler />
      <CacheRetention />
      <div id="section-decision-review" style={ANCHOR_WRAPPER_STYLE}>
        <CodingDecision draftScope={draftScope} trialActionPermissions={trialActionPermissions} />
      </div>
      <FederatedEvidenceReport />
      <TrialReadiness />
      <div id="section-production-gates" style={ANCHOR_WRAPPER_STYLE}>
        <ProductionGatePanel />
      </div>
      <div id="section-restore-acceptance" style={ANCHOR_WRAPPER_STYLE}>
        <RestoreAcceptancePanel />
      </div>
      <SignerRotationLifecyclePanel />
      <div id="section-private-evidence" style={ANCHOR_WRAPPER_STYLE}>
        <PrivateEvidenceWorkspace canVerifyRetention={trialActionPermissions.can_review_provider_packages} />
      </div>
      <section
        id="section-diagnostics"
        aria-label="Platform diagnostics and publishing hub"
        style={ANCHOR_WRAPPER_STYLE}
      >
        <PlatformDiagnosticsPanel />
      </section>
      <section>
        <h2>Where existing tools help</h2>
        <p>
          Dynamo can compare serving configurations. Bring its winning
          configuration into the task-level comparison and check how many
          accepted patches arrive by the deadline.{" "}
          <a href="https://docs.nvidia.com/dynamo/dev/reference/components/planner-configuration">
            Planner documentation
          </a>
        </p>
        <p>
          Session-aware serving and agentic benchmarks already evaluate
          multi-turn behavior. The research question is whether a policy ranking
          transfers to a later workload under your costs and acceptance rules.{" "}
          <a href="https://papers.nips.cc/paper_files/paper/2025/file/04132e28265a355456f86a1c3fec3bcd-Paper-Conference.pdf">
            AGSERVE
          </a>{" "}
          ·{" "}
          <a href="https://mlcommons.org/2026/07/agentic-inference-for-mlperf-inference/">
            MLCommons agentic inference
          </a>
        </p>
      </section>
      <div className="stats">
        {[
          [health.course_pdf_count, "Pinned course PDFs"],
          [health.papers_count, "Primary papers"],
          [vision.planes.length, "Product planes"],
          [health.labs_count, "Zero-GPU labs"],
        ].map(([v, k]) => (
          <div key={k}>
            <strong>{v}</strong>
            {k}
          </div>
        ))}
      </div>
      <div id="section-five-plane-flywheel" style={ANCHOR_WRAPPER_STYLE}>
        <FlywheelDiagram vision={vision} />
      </div>
      <section>
        <h2>Cross-plane what-if</h2>
        <p>
          This teaching model uses fixed lab assumptions. Queueing, patch
          acceptance and production tail latency require workload measurements.
        </p>
        <p style={{ fontSize: "13px", color: "var(--ink-muted)", marginTop: "-4px" }}>
          Toggle any option below to see which system layer limits speed (bottleneck plane),
          total modeled cost (lifecycle cost index), time between written words (decode interval in ms),
          and modeled task pass rate.
        </p>
        <div className="controls">
          {Object.entries(toggles).map(([k, v]) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={!!params[k]}
                onChange={(e) =>
                  setParams({ ...params, [k]: e.target.checked })
                }
              />
              {v}
            </label>
          ))}
        </div>
        {calc && (
          <>
            <div className="stats">
              {[
                [calc.bottleneck_plane, "Bottleneck plane"],
                [calc.lifecycle_cost_index, "Lifecycle cost index · modeled"],
                [calc.p99_itl_ms, "Lab decode interval · ms"],
                [calc.task_success_pct, "Modeled task success · %"],
              ].map(([v, k]) => (
                <div key={k}>
                  <strong>{pretty(Number(v))}</strong>
                  {k}
                </div>
              ))}
            </div>
            <p>{calc.recommendations[0]}</p>
            <details>
              <summary>Calculation assumptions</summary>
              {calc.assumptions}
            </details>
          </>
        )}
      </section>
      <section>
        <h2>Contradictions and tradeoffs</h2>
        {findings.contradictions.map((c) => (
          <details key={c.title}>
            <summary>{c.title}</summary>
            <h3>The hype</h3>
            {c.hype}
            <h3>Verified reality</h3>
            {c.reality}
            <h3>Platform rule</h3>
            {c.rule}
          </details>
        ))}
      </section>
      <section>
        <h2>Execution horizons</h2>
        {vision.horizons.map((h) => (
          <details key={h.name}>
            <summary>{h.name}</summary>
            {h.goal}
          </details>
        ))}
      </section>
    </>
  );
}
