import { FlywheelDiagram } from "../components/FlywheelDiagram";
import { useState } from "react";
import { calculate } from "../api/client";
import type { Health, Vision, Findings, Params } from "../api/types";
import { pretty, Title, useResult } from "../components/shared";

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
}: {
  vision: Vision;
  health: Health;
  findings: Findings;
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
      <Title
        section="Platform architecture"
        title="Why do siloed AI stacks lose 2×–40× at the seams?"
      >
        <p>
          Memory, latency and verification costs carry across every handoff.
        </p>
      </Title>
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
                [calc.lifecycle_cost_index, "Lifecycle cost index"],
                [calc.p99_itl_ms, "p99 ITL · ms"],
                [calc.task_success_pct, "Task success · %"],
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
