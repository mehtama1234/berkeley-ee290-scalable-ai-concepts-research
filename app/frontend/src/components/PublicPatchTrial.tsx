import { useEffect, useState } from "react";
import { base } from "../api/client";
import { FollowupEvidence } from "./FollowupEvidence";
import { RepositoryEvidenceNotice } from "./shared";

const folder = base + "static-data/experiments/public-patch-trial/";
const repo =
  "https://github.com/mehtama1234/berkeley-ee290-scalable-ai-concepts-research";
const names: Record<string, string> = {
  native: "Native slot selection",
  evict: "Evict immediately",
  "30s": "Retain 30 seconds",
  "300s": "Retain 5 minutes",
};
const seconds = (n: number | null) => (n === null ? "Undefined" : n.toFixed(2));
interface Arm {
  submitted: number;
  accepted: number;
  on_time: number;
  qualified: number;
  retries: number;
  reused: number;
  prefilled: number;
  cpu_s: number;
  runner_s: number;
  cpu_per_qualified: number | null;
  runner_s_per_qualified: number | null;
}
interface Task {
  task: string;
  latency_s: number;
  accepted: boolean;
  on_time: boolean;
  scheduled_idle_s: number;
  calls: {
    slot: number;
    reused: number;
    prefilled: number;
    prefill_ms: number;
  }[];
  attempts: {
    attempt: number;
    edit: string;
    diff: string;
    feedback: string;
    passed: boolean;
    cases: number;
    passed_cases_before_stop: number | null;
  }[];
}
interface Report {
  run_id: string;
  suite_commit: string;
  cpu_model: string;
  peak_server_rss: string;
  summary: Record<string, Arm>;
  decision: Record<
    string,
    {
      paired_cpu_difference_range: number[];
      advance: boolean;
      lower_cost_by_pair: boolean[];
    }
  >;
  blocks: { policy: string; repetition: number; pair: number; tasks: Task[] }[];
}
export function PublicPatchTrial() {
  const [r, set] = useState<Report>(),
    [error, fail] = useState(false),
    [arm, choose] = useState("native");
  useEffect(() => {
    const ctrl = new AbortController();
    fetch(folder + "public-trial.json", { signal: ctrl.signal })
      .then((res) => {
        if (!res.ok) throw Error("Missing public trial");
        return res.json();
      })
      .then(set)
      .catch(() => {
        if (!ctrl.signal.aborted) fail(true);
      });
    return () => ctrl.abort();
  }, []);
  const advances = r
    ? Object.keys(r.decision).filter((k) => r.decision[k].advance)
    : [];
  return (
    <section id="public-patch-trial">
      <h2>Measured coding-task trial</h2>
      <RepositoryEvidenceNotice />
      {!r ? (
        <p role="status">
          {error
            ? "Public trial measurements could not be loaded. Refresh to retry."
            : "Loading measured results…"}
        </p>
      ) : (
        <>
          <p>
            Qwen2.5-Coder-0.5B attempted repairs on four public QuixBugs
            programs using a bounded set of one-line edits. Each policy ran the
            same task pairs twice, with two concurrent slots. Acceptance
            required a changed patch to pass every upstream case; the deadline
            was 60 seconds.
          </p>
          <div className="scroll">
            <table aria-label="Measured public task costs">
              <thead>
                <tr>
                  <th>Policy</th>
                  <th>Submitted</th>
                  <th>Accepted</th>
                  <th>On time</th>
                  <th>Accepted on time</th>
                  <th>Retries</th>
                  <th>Reused prompt tokens</th>
                  <th>Newly evaluated tokens</th>
                  <th>CPU s / qualifying patch</th>
                  <th>Runner s / qualifying patch</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(r.summary).map(([k, a]) => (
                  <tr key={k}>
                    <th>{names[k]}</th>
                    {[
                      a.submitted,
                      a.accepted,
                      a.on_time,
                      a.qualified,
                      a.retries,
                      a.reused,
                      a.prefilled,
                    ].map((n, i) => (
                      <td key={i}>{n.toLocaleString("en-US")}</td>
                    ))}
                    <td>{seconds(a.cpu_per_qualified)}</td>
                    <td>{seconds(a.runner_s_per_qualified)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {Object.values(r.summary).every(a => a.qualified === 0) && <p>
            Every policy finished within the deadline, but no generated patch passed.
            With zero qualifying completions, CPU and runner seconds per accepted on-time patch are undefined.
            The native policy remains the default pending a trial with accepted patches.
          </p>}
          <h3>Decision under the registered rule</h3>
          <p>
            The three fixed expiry policies use the same pinned slot assignment.
            Native chooses its own slots. A comparison with native combines both
            changes. The two concurrent tasks had two slots available.
          </p>
          <p>
            {advances.length
              ? "Advance to a fresh-task replication: " +
                advances.map((k) => names[k]).join(", ") +
                "."
              : "Retain native slot selection for this pilot. No alternative cleared all three gates."}{" "}
            The gates require lower CPU cost per qualifying patch overall and in
            both task pairs, with at least as many qualifying patches as native.
          </p>
          <details>
            <summary>Resource costs and uncertainty</summary>
            <p>
              The server reported actual cache reuse. CPU totals include
              inference, the trial driver and the test processes. Reserved
              runner time includes the controlled 2-second and 35-second waits
              and retries, measured once per concurrent batch. Model download
              and startup are shared setup outside the arm budgets.
            </p>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Policy</th>
                    <th>Total CPU s</th>
                    <th>Reserved runner s</th>
                    <th>Paired CPU difference from native · s per batch</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(r.summary).map(([k, a]) => (
                    <tr key={k}>
                      <th>{names[k]}</th>
                      <td>{seconds(a.cpu_s)}</td>
                      <td>{seconds(a.runner_s)}</td>
                      <td>
                        {r.decision[k]
                          ? r.decision[k].paired_cpu_difference_range
                              .map(seconds)
                              .join(" to ")
                          : "Reference"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Observed paired differences span four batches across two distinct
              task pairs. This small, single-machine experiment cannot establish
              fleet savings, long-run patch quality, or a GPU memory price. The
              public repository used a standard GitHub runner with zero marginal
              runner fee. Monetary infrastructure cost remains unmeasured.{" "}
              <a href="https://docs.github.com/en/billing/concepts/product-billing/github-actions">
                Runner billing
              </a>
            </p>
            <p>
              {r.cpu_model} · {r.peak_server_rss}
            </p>
          </details>
          <details>
            <summary>Inspect patches and server counters</summary>
            <label>
              Measured policy{" "}
              <select value={arm} onChange={(e) => choose(e.target.value)}>
                {Object.entries(names).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            {r.blocks
              .filter((b) => b.policy === arm)
              .flatMap((b) =>
                b.tasks.map((t) => (
                  <details key={b.repetition + t.task}>
                    <summary>
                      {t.task} · run {b.repetition + 1} ·{" "}
                      {t.accepted ? "accepted" : "failed"} ·{" "}
                      {seconds(t.latency_s)} s
                    </summary>
                    <p>
                      Scheduled idle {t.scheduled_idle_s} s.{" "}
                      {t.on_time ? "Within deadline." : "Deadline missed."}
                    </p>
                    {t.attempts.map((a) => (
                      <div key={a.attempt}>
                        <b>
                          Attempt {a.attempt} · {a.feedback}
                        </b>
                        <p>
                          {a.passed_cases_before_stop ?? "Unrecorded"} /{" "}
                          {a.cases} upstream cases passed before stop.
                        </p>
                        <pre className="scroll">{a.diff || a.edit}</pre>
                      </div>
                    ))}
                    <p>
                      {t.calls
                        .map(
                          (c, i) =>
                            `Call ${i + 1}: slot ${c.slot}, ${c.reused} reused, ${c.prefilled} newly evaluated`,
                        )
                        .join(" · ")}
                    </p>
                  </details>
                )),
              )}
          </details>
          <details>
            <summary>What did protecting a cache slot cost?</summary>
            <p>With two warm slots, a third task requested service while the first owner was due back in two seconds.
            In both repetitions, immediate admission kept the incoming task's wait below one millisecond.
            The returning owner then had to evaluate 101 prompt tokens. Protecting the slot for five seconds
            reduced that prefill to five tokens and made the incoming task wait five seconds.</p>
            <p>The delay was imposed by the admission rule. These measurements quantify the trade between queue time and repeated work for this arrival pattern. The experiment used a CPU runner with two slots.</p>
            <a href={folder + "pressure.json"}>Measured contention ledger</a>{" | "}
            <a href={folder + "pressure.py"}>Contention protocol and driver</a>
          </details>
          <FollowupEvidence />
          <div className="controls">
            <a href={repo + "/actions/runs/" + r.run_id}>Measurement run</a>
            <a href={folder + "protocol.md"}>Registered protocol</a>
            <a href={folder + "public-trial.json"} download>
              Measured ledger
            </a>
            <a href={folder + "trial.py"} download>
              Trial driver
            </a>
            <a
              href={
                "https://github.com/jkoppel/QuixBugs/tree/" + r.suite_commit
              }
            >
              Benchmark source
            </a>
          </div>
        </>
      )}
    </section>
  );
}
