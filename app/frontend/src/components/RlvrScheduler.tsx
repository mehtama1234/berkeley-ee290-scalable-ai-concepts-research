import { useEffect, useState } from "react";
import { base } from "../api/client";
import { RepositoryEvidenceNotice } from "./shared";

const folder = base + "static-data/experiments/rlvr-scheduler/";

const names: Record<string, string> = {
  sync_grpo: "Sync GRPO (incumbent)",
  capped_4k_sync: "Capped 4K sync",
  async_refill: "Async worker refill",
  async_plus_curriculum: "Async refill + curriculum (Plane 3)",
};

interface PolicyTotal {
  prompts_evaluated: number;
  rollouts_generated: number;
  effective_groups: number;
  zero_advantage_groups: number;
  zero_adv_all_fail: number;
  zero_adv_all_pass: number;
  zero_advantage_waste_pct: number;
  total_passes: number;
  mean_pass_rate: number;
  truncated_rollouts: number;
  mean_rollout_tokens: number;
  max_straggler_tokens: number;
  verifier_cpu_s: number;
  worker_busy_s: number;
  worker_idle_s: number;
  worker_idle_pct: number;
  rollout_wall_s: number;
  update_wall_s: number;
  total_wall_s: number;
  gpu_hours: number;
  effective_updates_per_gpu_hour: number | null;
}

interface Comparison {
  relative_effective_updates_gain: number | null;
  relative_gain_ci_95: [number, number] | null;
  undefined_draws: number;
  worker_idle_pp_diff: number;
  worker_idle_pp_ci_95: [number, number];
  zero_adv_waste_pp_diff: number;
  zero_adv_waste_pp_ci_95: [number, number];
  clear_positive: boolean;
}

interface Score {
  experiment_id: string;
  bootstrap_draws: number;
  execution_mode: string;
  measured_components: string[];
  modeled_components: string[];
  controls_failed: string[];
  totals: Record<string, PolicyTotal>;
  comparisons: Record<string, Record<string, Comparison>>;
  advance: string[];
  decision: string;
}

const pct = (n: number | null) =>
  n === null ? "Undefined" : (n >= 0 ? "+" : "") + (100 * n).toFixed(1) + "%";

const pp = (n: number) => (n >= 0 ? "+" : "") + n.toFixed(1) + " pp";

export function RlvrScheduler() {
  const [score, setScore] = useState<Score>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const c = new AbortController();
    fetch(folder + "score.json", { signal: c.signal })
      .then((r) => {
        if (!r.ok) throw Error("Missing RLVR scheduler measurements");
        return r.json();
      })
      .then(setScore)
      .catch(() => {
        if (!c.signal.aborted) setFailed(true);
      });
    return () => c.abort();
  }, []);

  return (
    <section aria-label="Plane 3 async RLVR scheduler benchmark">
      <h3>Which RLVR rollout scheduler maximizes effective GRPO updates per GPU-hour?</h3>
      <RepositoryEvidenceNotice />
      {!score ? (
        <p role="status">
          {failed
            ? "RLVR scheduler benchmark results could not be loaded."
            : "Loading RLVR scheduler benchmark results…"}
        </p>
      ) : (
        <>
          <p>
            Twelve matched heavy-tailed prompt blocks (192 prompts × G=8 rollouts per policy,
            6,144 real Python math and code verifications across 8 workers) compare synchronous
            barriers, 4,096-token capping, asynchronous worker refill, and Plane 3 async refill
            with mid-difficulty curriculum routing (0.2 ≤ p ≤ 0.8).
          </p>
          <div className="scroll">
            <table aria-label="RLVR rollout scheduling policy comparison">
              <thead>
                <tr>
                  <th>Policy</th>
                  <th>Effective groups</th>
                  <th>Zero-adv waste %</th>
                  <th>Straggler idle %</th>
                  <th>Max straggler tok</th>
                  <th>Truncated</th>
                  <th>Verifier CPU s</th>
                  <th>Modeled GPU-hrs</th>
                  <th>Effective updates / GPU-hr</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(score.totals).map(([policy, t]) => (
                  <tr key={policy}>
                    <th>{names[policy] ?? policy}</th>
                    <td>
                      {t.effective_groups} / {t.prompts_evaluated}
                    </td>
                    <td>{t.zero_advantage_waste_pct.toFixed(2)}%</td>
                    <td>{t.worker_idle_pct.toFixed(2)}%</td>
                    <td>{t.max_straggler_tokens.toLocaleString("en-US")}</td>
                    <td>{t.truncated_rollouts.toLocaleString("en-US")}</td>
                    <td>{t.verifier_cpu_s.toFixed(4)}</td>
                    <td>{t.gpu_hours.toFixed(2)}</td>
                    <td>{t.effective_updates_per_gpu_hour?.toFixed(2) ?? "Undefined"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>
            <strong>
              {score.advance.length
                ? "Advance to GPU replication: " +
                  score.advance.map((p) => names[p] ?? p).join(", ") +
                  "."
                : "Retain Sync GRPO incumbent."}
            </strong>{" "}
            {score.decision}{" "}
            {score.controls_failed.length
              ? "Verifier controls failed on " + score.controls_failed.join(", ") + "."
              : "All reference, broken, and truncated Python verifier controls behaved as expected."}
          </p>
          <details>
            <summary>Inspect paired 95% bootstrap intervals and evidence boundaries</summary>
            <div className="scroll">
              <table aria-label="Paired block-bootstrap comparisons">
                <thead>
                  <tr>
                    <th>Candidate</th>
                    <th>Compared with</th>
                    <th>Effective updates / GPU-hr gain</th>
                    <th>95% paired CI</th>
                    <th>Straggler idle diff</th>
                    <th>Zero-adv waste diff</th>
                    <th>Undefined / {score.bootstrap_draws.toLocaleString("en-US")}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(score.comparisons).flatMap(([cand, refs]) =>
                    Object.entries(refs).map(([ref, c]) => (
                      <tr key={cand + ref}>
                        <th>{names[cand] ?? cand}</th>
                        <td>{names[ref] ?? ref}</td>
                        <td>{pct(c.relative_effective_updates_gain)}</td>
                        <td>
                          {c.relative_gain_ci_95
                            ? c.relative_gain_ci_95.map(pct).join(" to ")
                            : "Undefined"}
                        </td>
                        <td>
                          {pp(c.worker_idle_pp_diff)} ({c.worker_idle_pp_ci_95.map(pp).join(" to ")})
                        </td>
                        <td>
                          {pp(c.zero_adv_waste_pp_diff)} (
                          {c.zero_adv_waste_pp_ci_95.map(pp).join(" to ")})
                        </td>
                        <td>{c.undefined_draws}</td>
                      </tr>
                    )),
                  )}
                </tbody>
              </table>
            </div>
            <p>
              <strong>Execution mode:</strong> <code>{score.execution_mode}</code>. Each
              bootstrap resample draws 12 complete matched blocks with replacement (seed 290).
            </p>
            <p>
              <strong>Measured components:</strong> {score.measured_components.join("; ")}.
            </p>
            <p>
              <strong>Modeled components &amp; scope limits:</strong>{" "}
              {score.modeled_components.join("; ")}.
            </p>
          </details>
          <p>
            <a href={folder + "protocol.md"}>Pre-registered protocol</a>
            {" · "}
            <a href={folder + "score.json"}>Scored results</a>
            {" · "}
            <a href={folder + "ledger.json"}>Full 12-block ledger</a>
          </p>
        </>
      )}
    </section>
  );
}
