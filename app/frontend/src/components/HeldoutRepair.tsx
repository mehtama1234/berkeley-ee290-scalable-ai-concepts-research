import { useEffect, useState } from "react";
import { base } from "../api/client";
import { RepositoryEvidenceNotice } from "./shared";

const folder = base + "static-data/experiments/contended-repair/";
const names: Record<string, string> = {
  lru: "Shared LRU", planner: "Reclaim the smallest idle cache",
  evict: "Evict immediately", protect30: "Protect for up to 30 seconds",
};
interface Total {
  submitted: number; accepted: number; on_time: number; qualified: number; retries: number;
  runner_s: number; server_cpu_s: number; reused: number; prefilled: number; runner_s_per_qualified: number | null;
}
interface Effect {fraction_difference: number | null; interval: [number,number] | null; undefined: number; clear: boolean}
interface Score {
  run_id: string; controls_failed: string[]; totals: Record<string,Total>;
  comparisons: Record<string,Record<string,Effect>>; advance: string[];
}
const percent = (n: number | null) => n === null ? "Undefined" : (100*n).toFixed(1)+"%";
export function HeldoutRepair() {
  const [score,set] = useState<Score>();
  const [failed,fail] = useState(false);
  useEffect(() => {
    const c = new AbortController();
    fetch(folder+"score.json",{signal:c.signal}).then(r => {
      if (!r.ok) throw Error("Missing held-out measurements");
      return r.json();
    }).then(set).catch(() => {if (!c.signal.aborted) fail(true);});
    return () => c.abort();
  }, []);
  return <section aria-label="Held-out contended repairs">
    <h3>Which policy delivered accepted patches by deadline?</h3>
    <RepositoryEvidenceNotice />
    {!score ? <p role="status">{failed ? "Held-out measurements could not be loaded." : "Loading held-out measurements…"}</p> : <>
      <p>Forty-eight fresh public repairs arrived in twelve matched batches. Four tasks shared two CPU slots per batch.
      Each policy used the same allocator, repair agent, tests, and 180-second deadline. Every failed test and retry
      occupied the runner until the batch finished.</p>
      <div className="scroll"><table aria-label="Held-out repair policy costs">
        <thead><tr><th>Policy</th><th>Submitted</th><th>Accepted</th><th>On time</th><th>Accepted on time</th><th>Retries</th>
        <th>Reused tokens</th><th>Newly evaluated tokens</th><th>Runner seconds</th><th>Runner s / accepted on time</th></tr></thead>
        <tbody>{Object.entries(score.totals).map(([p,t])=><tr key={p}><th>{names[p]}</th>
          {[t.submitted,t.accepted,t.on_time,t.qualified,t.retries,t.reused,t.prefilled].map((v,i)=><td key={i}>{v.toLocaleString("en-US")}</td>)}
          <td>{t.runner_s.toFixed(2)}</td><td>{t.runner_s_per_qualified?.toFixed(2) ?? "Undefined"}</td></tr>)}</tbody>
      </table></div>
      <p><strong>{score.advance.length ? "Advance to replication: "+score.advance.map(p=>names[p]).join(", ")+"."
        : "Keep shared LRU for this public workload."}</strong> Advancement required at least 10% lower cost
        and as many qualifying patches against both comparators, with each paired interval below zero.
        {score.controls_failed.length ? " The benchmark controls failed on "+score.controls_failed.join(", ")+". This prevents advancement." : " All original and reference controls behaved as expected."}</p>
      <details><summary>Inspect paired uncertainty and batch evidence</summary>
      <div className="scroll"><table><thead><tr><th>Candidate</th><th>Compared with</th><th>Relative unit cost</th>
      <th>95% paired bootstrap interval</th><th>Undefined draws / 10,000</th></tr></thead>
      <tbody>{Object.entries(score.comparisons).flatMap(([p,refs])=>Object.entries(refs).map(([ref,v])=>
        <tr key={p+ref}><th>{names[p]}</th><td>{names[ref]}</td><td>{percent(v.fraction_difference)}</td>
        <td>{v.interval?.map(percent).join(" to ") ?? "Undefined"}</td><td>{v.undefined}</td></tr>))}</tbody></table></div>
      <p>Each resample draws whole four-task batches and recomputes the ratio of totals.
      Twelve batches give limited precision. The standard public runner had zero marginal fee.
      Production GPU prices, workload mix and human acceptance remain open.</p>
      <p>{Array.from({length:12},(_,i)=><span key={i}><a href={folder+"block-"+i+".json"}>Batch {i+1}</a>{" "}</span>)}</p>
      </details>
      <p><a href={folder+"protocol.md"}>Frozen protocol</a>{" · "}<a href={folder+"score.json"}>Scored measurements</a>{" · "}
      <a href={"https://github.com/mehtama1234/berkeley-ee290-scalable-ai-concepts-research/actions/runs/"+score.run_id}>Measurement run</a></p>
    </>}
  </section>;
}
