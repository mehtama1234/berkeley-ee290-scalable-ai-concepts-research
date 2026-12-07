import { useEffect, useState } from "react";
import { base } from "../api/client";
import { RepositoryEvidenceNotice } from "./shared";

const folder = base + "static-data/experiments/harness-compaction/";
const liveRunFolder = folder + "live-llm-run-47044203397/";
const replicationRunFolder = folder + "live-llm-run-47194727242/";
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
  cost_model?: { type?: string; llm_model?: string };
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
const pctExact = (n: number | null) =>
  n === null ? "Undefined" : (100 * n).toFixed(4) + "%";

export function HarnessCompaction() {
  const [score, setScore] = useState<HarnessScore>();
  const [liveScore, setLiveScore] = useState<HarnessScore>();
  const [replicationScore, setReplicationScore] = useState<HarnessScore>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetch(folder + "score.json", { signal: controller.signal }),
      fetch(liveRunFolder + "score.json", { signal: controller.signal }),
      fetch(replicationRunFolder + "score.json", { signal: controller.signal }),
    ])
      .then(async ([localRes, liveRes, replicationRes]) => {
        if (!localRes.ok || !liveRes.ok || !replicationRes.ok) {
          throw Error("Missing local, live, or replication harness measurements");
        }
        return Promise.all([
          localRes.json(),
          liveRes.json(),
          replicationRes.json(),
        ]) as Promise<[HarnessScore, HarnessScore, HarnessScore]>;
      })
      .then(([local, live, replication]) => {
        setScore(local);
        setLiveScore(live);
        setReplicationScore(replication);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, []);

  const pfArm = score?.totals["compact_plus_preflight"];
  const scArm = score?.totals["structured_compact"];
  const replicationStructured =
    replicationScore?.comparisons_vs_raw_append.structured_compact;
  const replicationPreflight =
    replicationScore?.comparisons_vs_raw_append.compact_plus_preflight;

  return (
    <section aria-label="Context compaction and step-verification harness trial">
      <h3>Plane 5: Compaction evidence across execution modes</h3>
      <RepositoryEvidenceNotice />
      {!score || !liveScore || !replicationScore ? (
        <p role="status">
          {failed
            ? "Harness compaction measurements could not be loaded."
            : "Loading harness compaction measurements…"}
        </p>
      ) : (
        <>
          <p>
            The deterministic local trial and live Qwen trials use different
            inference-cost models and deadlines. Compare each policy with its
            own <em>raw append</em> reference; effective seconds are not
            cross-run or production dollar costs.
          </p>
          <div className="scroll">
            <table aria-label="Deterministic and live Qwen harness results">
              <thead>
                <tr>
                  <th>Policy</th>
                  <th>Local qualified / submitted</th>
                  <th>Local effective s / qualified</th>
                  <th>Local cost delta vs. raw append (95% CI)</th>
                  <th>Local gate</th>
                  <th>Run 47044203397 qualified / submitted</th>
                  <th>Run 47044203397 effective s / qualified</th>
                  <th>Run 47044203397 cost delta vs. raw append (95% CI)</th>
                  <th>Run 47044203397 gate</th>
                  <th>Run 47194727242 qualified / submitted</th>
                  <th>Run 47194727242 effective s / qualified</th>
                  <th>Run 47194727242 cost delta vs. raw append (95% CI)</th>
                  <th>Run 47194727242 gate</th>
                </tr>
              </thead>
              <tbody>
                {armOrder.map((key) => {
                  const localTotal = score.totals[key];
                  const liveTotal = liveScore.totals[key];
                  const localComparison = score.comparisons_vs_raw_append[key];
                  const liveComparison =
                    liveScore.comparisons_vs_raw_append[key];
                  const replicationTotal = replicationScore.totals[key];
                  const replicationComparison =
                    replicationScore.comparisons_vs_raw_append[key];
                  const comparisonText = (comparison: Comparison | undefined) =>
                    comparison?.interval
                      ? `${pctExact(comparison.fraction_difference)} (${pctExact(comparison.interval[0])} to ${pctExact(comparison.interval[1])})`
                      : "Reference";
                  const gateText = (comparison: Comparison | undefined) =>
                    comparison
                      ? comparison.clear
                        ? "Clears registered gate"
                        : "Does not clear gate"
                      : "Reference arm";
                  return (
                    <tr key={key}>
                      <th>{armNames[key]}</th>
                      <td>
                        {localTotal.qualified} / {localTotal.submitted}
                      </td>
                      <td>
                        {localTotal.effective_cost_s_per_qualified?.toFixed(6) ??
                          "Undefined"}
                      </td>
                      <td>{comparisonText(localComparison)}</td>
                      <td>{gateText(localComparison)}</td>
                      <td>
                        {liveTotal.qualified} / {liveTotal.submitted}
                      </td>
                      <td>
                        {liveTotal.effective_cost_s_per_qualified?.toFixed(6) ??
                          "Undefined"}
                      </td>
                      <td>{comparisonText(liveComparison)}</td>
                      <td>{gateText(liveComparison)}</td>
                      <td>
                        {replicationTotal.qualified} / {replicationTotal.submitted}
                      </td>
                      <td>
                        {replicationTotal.effective_cost_s_per_qualified?.toFixed(6) ??
                          "Undefined"}
                      </td>
                      <td>{comparisonText(replicationComparison)}</td>
                      <td>{gateText(replicationComparison)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p>
            <strong>Decision across trials:</strong> the deterministic score
            advanced {score.advance.map((arm) => armNames[arm] ?? arm).join(", ")}
            to live endpoint evaluation. Run 47044203397 then cleared the
            registered 15% gate for structured state compaction and did not
            clear it for compaction plus AST pre-flight. Fresh run 47194727242 did not
            clear the gate for any arm: structured compaction measured{" "}
            {pctExact(replicationStructured?.fraction_difference ?? null)}{" "}
            cost delta (95% interval: [
            {pctExact(replicationStructured?.interval?.[0] ?? null)},{" "}
            {pctExact(replicationStructured?.interval?.[1] ?? null)}]).
            Compaction plus pre-flight measured{" "}
            {pctExact(replicationPreflight?.fraction_difference ?? null)}{" "}
            (95% interval: [
            {pctExact(replicationPreflight?.interval?.[0] ?? null)},{" "}
            {pctExact(replicationPreflight?.interval?.[1] ?? null)}]). The
            replication verdict retains raw append for this benchmark.
          </p>
          <details>
            <summary>
              Live run 47044203397 evidence boundary ({liveScore.execution_mode})
            </summary>
            <p>
              Model: {liveScore.cost_model?.llm_model ?? "live endpoint"};
              deadline: {liveScore.deadline_s.toFixed(1)} seconds; preregistered
              reduction threshold: {Math.abs(liveScore.advance_threshold_fraction * 100).toFixed(0)}%.
            </p>
            <p>
              This live endpoint run measured Qwen-generated patch trajectories
              and endpoint wall time for its 32-task evaluation cohort. Those
              observations apply to this run and do not establish transfer to
              another model or workload.
            </p>
            <p><strong>Measured in this run:</strong></p>
            <ul>
              {liveScore.what_is_measured.map((item, idx) => (
                <li key={`live-measured-${idx}`}>{item}</li>
              ))}
            </ul>
            <p><strong>Still not established:</strong></p>
            <ul>
              {liveScore.what_requires_live_llm_endpoint
                .filter((item) => /KV-cache|Human code-review/.test(item))
                .map((item, idx) => (
                <li key={`live-limits-${idx}`}>{item}</li>
                ))}
            </ul>
            <p>
              <a href={liveRunFolder + "provenance.json"}>Run and artifact provenance</a>
              {" · "}
              <a href={liveRunFolder + "score.json"}>Live score</a>
              {" · "}
              <a href={liveRunFolder + "ledger.json"}>Live attempt ledger</a>
            </p>
          </details>
          <details>
            <summary>
              Live replication 47194727242 evidence boundary ({replicationScore.execution_mode})
            </summary>
            <p>
              Model: {replicationScore.cost_model?.llm_model ?? "live endpoint"};
              deadline: {replicationScore.deadline_s.toFixed(1)} seconds;
              preregistered reduction threshold: {Math.abs(replicationScore.advance_threshold_fraction * 100).toFixed(0)}%.
            </p>
            <p>
              The run made fresh Qwen endpoint calls on the same fixed Eval/0–Eval/31
              task definitions as run 47044203397. It is a replication on that held-out
              task cohort, not a fresh task population. Structured compaction measured{" "}
              {pctExact(replicationStructured?.fraction_difference ?? null)} cost delta
              with a 95% block-bootstrap interval of{" "}
              [{pctExact(replicationStructured?.interval?.[0] ?? null)},{" "}
              {pctExact(replicationStructured?.interval?.[1] ?? null)}], so it did not
              meet the 15% point threshold. No arm cleared all registered gates; the
              score verdict is to retain raw append for this benchmark.
            </p>
            <p>
              This run does not establish human review acceptance, production GPU-dollar
              savings, or a matched operator-serving-planner comparison. Keep production
              expansion at no-go pending a permissioned, matched workload trial.
            </p>
            <p>
              <a href={replicationRunFolder + "provenance.json"}>Run and artifact provenance</a>
              {" · "}
              <a href={replicationRunFolder + "score.json"}>Replication score</a>
              {" · "}
              <a href={replicationRunFolder + "ledger.json"}>Replication attempt ledger</a>
            </p>
          </details>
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
