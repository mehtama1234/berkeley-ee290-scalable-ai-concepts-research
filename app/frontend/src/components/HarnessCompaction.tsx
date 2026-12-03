import { useEffect, useState } from "react";
import { base } from "../api/client";

const folder = base + "static-data/experiments/harness-compaction/";
const armNames: Record<string, string> = {
  raw_append: "Raw append (incumbent)",
  window_last1: "Sliding window (last 1 turn)",
  structured_compact: "Structured state compaction",
  compact_plus_preflight: "Structured compaction + AST pre-flight",
};
const armOrder = [
  "raw_append",
  "window_last1",
  "structured_compact",
  "compact_plus_preflight",
] as const;

interface ArmTotal {
  submitted: number;
  accepted: number;
  on_time: number;
  qualified: number;
  total_attempts: number;
  failed_attempts: number;
  preflight_catches: number;
  preflight_catch_rate: number;
  cyclic_regressions: number;
  prompt_tokens: number;
  completion_tokens: number;
  inference_s: number;
  preflight_wall_s: number;
  test_wall_s: number;
  test_cpu_s: number;
  effective_cost_s: number;
  effective_cost_s_per_qualified: number | null;
}

interface Comparison {
  fraction_difference: number | null;
  interval: [number, number] | null;
  qualified_delta: number;
  qualified_delta_interval: [number, number];
  undefined: number;
  clear: boolean;
}

interface HarnessScore {
  schema_version: string;
  execution_mode: string;
  max_attempts: number;
  deadline_s: number;
  bootstrap_draws: number;
  bootstrap_seed: number;
  advance_threshold_fraction: number;
  controls_failed: string[];
  what_is_measured: string[];
  what_requires_live_llm_endpoint: string[];
  totals: Record<string, ArmTotal>;
  comparisons_vs_raw_append: Record<string, Comparison>;
  preflight_vs_structured_compact: Comparison;
  advance: string[];
  decision_verdict: string;
}

const pct = (n: number | null) =>
  n === null ? "Undefined" : (100 * n).toFixed(1) + "%";

export function HarnessCompaction() {
  const [score, setScore] = useState<HarnessScore>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch(folder + "score.json", { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw Error("Missing harness compaction measurements");
        return res.json();
      })
      .then(setScore)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, []);

  const pfArm = score?.totals["compact_plus_preflight"];
  const scArm = score?.totals["structured_compact"];

  return (
    <section aria-label="Context compaction and step-verification harness trial">
      <h3>Plane 5: Does structured compaction + AST pre-flight beat raw append?</h3>
      {!score ? (
        <p role="status">
          {failed
            ? "Harness compaction measurements could not be loaded."
            : "Loading harness compaction measurements…"}
        </p>
      ) : (
        <>
          <p>
            Thirty-two held-out Python bug-repair tasks ran in eight disjoint
            four-task blocks after an eight-task calibration split. Every arm
            shared the same isolated subprocess test runner,{" "}
            {score.max_attempts}-attempt cap, and {score.deadline_s.toFixed(1)}s
            deadline. Every failed attempt and AST pre-flight rejection was
            charged to total tokens and elapsed cost.
          </p>
          <div className="scroll">
            <table aria-label="Four-arm compaction and pre-flight results">
              <thead>
                <tr>
                  <th>Arm</th>
                  <th>Submitted</th>
                  <th>Accepted</th>
                  <th>On time</th>
                  <th>Qualified</th>
                  <th>Attempts (failed)</th>
                  <th>Pre-flight catches</th>
                  <th>Prompt tokens</th>
                  <th>Test wall (s)</th>
                  <th>Effective s / qualified</th>
                </tr>
              </thead>
              <tbody>
                {armOrder.map((key) => {
                  const t = score.totals[key];
                  return (
                    <tr key={key}>
                      <th>{armNames[key]}</th>
                      <td>{t.submitted}</td>
                      <td>{t.accepted}</td>
                      <td>{t.on_time}</td>
                      <td>{t.qualified}</td>
                      <td>
                        {t.total_attempts} ({t.failed_attempts})
                      </td>
                      <td>
                        {t.preflight_catches} ({pct(t.preflight_catch_rate)})
                      </td>
                      <td>{t.prompt_tokens.toLocaleString("en-US")}</td>
                      <td>{t.test_wall_s.toFixed(2)}</td>
                      <td>
                        {t.effective_cost_s_per_qualified?.toFixed(2) ??
                          "Undefined"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p>
            <strong>Decision:</strong> {score.decision_verdict}{" "}
            {score.controls_failed.length
              ? `Controls failed on ${score.controls_failed.join(", ")}, blocking advancement.`
              : "All 40 original-fail and reference-pass subprocess controls behaved as expected."}
          </p>
          {pfArm && scArm && (
            <p>
              <strong>Pre-flight step verification:</strong> Caught{" "}
              {pfArm.preflight_catches} of {pfArm.failed_attempts} failed
              attempts ({pct(pfArm.preflight_catch_rate)}) in{" "}
              {pfArm.preflight_wall_s.toFixed(3)}s total AST time, cutting
              measured subprocess test wall time from{" "}
              {scArm.test_wall_s.toFixed(2)}s to {pfArm.test_wall_s.toFixed(2)}s
              ({pct((pfArm.test_wall_s - scArm.test_wall_s) / scArm.test_wall_s)}
              ). Dropping prior failure history in{" "}
              <em>{armNames.window_last1}</em> caused{" "}
              {score.totals.window_last1.cyclic_regressions} cyclic regressions.
            </p>
          )}
          <details>
            <summary>
              Inspect paired 95% block-bootstrap intervals ({score.bootstrap_draws.toLocaleString("en-US")} draws)
            </summary>
            <div className="scroll">
              <table aria-label="Paired bootstrap comparisons against raw append">
                <thead>
                  <tr>
                    <th>Candidate</th>
                    <th>Reference</th>
                    <th>Relative unit cost</th>
                    <th>95% paired bootstrap CI</th>
                    <th>Qualifying delta</th>
                    <th>Undefined draws</th>
                    <th>Clears gate</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(score.comparisons_vs_raw_append).map(
                    ([cand, cmp]) => (
                      <tr key={cand}>
                        <th>{armNames[cand]}</th>
                        <td>{armNames.raw_append}</td>
                        <td>{pct(cmp.fraction_difference)}</td>
                        <td>
                          {cmp.interval?.map(pct).join(" to ") ?? "Undefined"}
                        </td>
                        <td>
                          {cmp.qualified_delta >= 0 ? "+" : ""}
                          {cmp.qualified_delta} (
                          {cmp.qualified_delta_interval.join(" to ")})
                        </td>
                        <td>{cmp.undefined}</td>
                        <td>{cmp.clear ? "Yes" : "No"}</td>
                      </tr>
                    ),
                  )}
                  <tr>
                    <th>{armNames.compact_plus_preflight}</th>
                    <td>{armNames.structured_compact}</td>
                    <td>
                      {pct(
                        score.preflight_vs_structured_compact
                          .fraction_difference,
                      )}
                    </td>
                    <td>
                      {score.preflight_vs_structured_compact.interval
                        ?.map(pct)
                        .join(" to ") ?? "Undefined"}
                    </td>
                    <td>
                      {score.preflight_vs_structured_compact.qualified_delta >=
                      0
                        ? "+"
                        : ""}
                      {score.preflight_vs_structured_compact.qualified_delta}
                    </td>
                    <td>{score.preflight_vs_structured_compact.undefined}</td>
                    <td>
                      {score.preflight_vs_structured_compact.clear
                        ? "Yes"
                        : "No"}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p>
              Pre-registered advance gate vs. raw append: zero failed controls,
              at least as many qualifying patches, at least{" "}
              {Math.abs(score.advance_threshold_fraction * 100).toFixed(0)}%
              lower effective cost per qualifying patch, zero undefined draws,
              and paired 95% CI upper bound strictly below 0%.
            </p>
          </details>
          <details>
            <summary>
              Evidence boundary (execution mode: {score.execution_mode})
            </summary>
            <p>
              <strong>Measured directly in this run:</strong>
            </p>
            <ul>
              {score.what_is_measured.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
            <p>
              <strong>Requires live LLM endpoint replication:</strong>
            </p>
            <ul>
              {score.what_requires_live_llm_endpoint.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </details>
          <p>
            <a href={folder + "protocol.md"}>Frozen protocol</a>
            {" · "}
            <a href={folder + "score.json"}>Scored measurements</a>
            {" · "}
            <a href={folder + "ledger.json"}>Full attempt ledger</a>
          </p>
        </>
      )}
    </section>
  );
}
