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
import { useState } from "react";
import { calculate } from "../api/client";
import type { Health, Vision, Findings, Params } from "../api/types";
import type { TrialActionPermissions } from "../api/client";
import { pretty, useResult } from "../components/shared";
import { LandingHero } from "./WelcomePage";

const toggles = {
  use_mla: "MLA KV compression",
  use_disagg: "400G RDMA disaggregation",
  use_async: "Async RLVR cap",
  use_harness: "Step-verified harness",
};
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

  return (
    <>
      <LandingHero paperCount={health.papers_count} labCount={health.labs_count} integrityVerified={health.sha256_integrity_ok} />
      <header className="title">
        <small>Coding-agent capacity review</small>
        <h2>Which change delivers acceptable patches on time at lower cost?</h2>
        <p>
          Compare serving and harness policies on the same coding tasks,
          including the cost of failures and retries.
        </p>
      </header>
      <ControlPlanePanel />
      <FleetIntelligencePanel />
      <PublicPatchTrial />
      <HarnessCompaction />
      <RlvrScheduler />
      <CacheRetention />
      <CodingDecision draftScope={draftScope} trialActionPermissions={trialActionPermissions} />
      <FederatedEvidenceReport />
      <TrialReadiness />
      <ProductionGatePanel />
      <RestoreAcceptancePanel />
      <SignerRotationLifecyclePanel />
      <PrivateEvidenceWorkspace canVerifyRetention={trialActionPermissions.can_review_provider_packages} />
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
      <FlywheelDiagram vision={vision} />
      <section>
        <h2>Cross-plane what-if</h2>
        <p>
          This teaching model uses fixed lab assumptions. Queueing, patch
          acceptance and production tail latency require workload measurements.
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
