import { useEffect, useState } from "react";
import { base } from "../api/client";
import { HeldoutRepair } from "./HeldoutRepair";
import { RepositoryEvidenceNotice } from "./shared";

const folder = base + "static-data/experiments/";
type Calibration = {
  run_id: string;
  first_pass: number;
  final_pass: number;
  controls_pass: boolean;
  advance: boolean;
  tasks: { task: string; attempts: { reason: string }[]; latency_s: number }[];
};
type Queue = {
  blocks: {
    policy: string;
    owner_delay_s: number;
    calls: { queue_s: number; reply: { prefilled: number; finish_s: number } }[];
  }[];
};
type Revision = {
  first_pass: number;
  recovered: number;
  final_pass: number;
  advance: boolean;
};

export function FollowupEvidence() {
  const [data, set] = useState<[Calibration, Queue, Revision, Revision]>();
  const [failed, fail] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    async function read(path: string) {
      const response = await fetch(folder + path, { signal: controller.signal });
      if (!response.ok) throw Error("Measurement file unavailable");
      return response.json();
    }
    Promise.all([read("repair-calibration/calibration.json"), read("public-patch-trial/queue.json"), read("repair-calibration/revision.json"), read("repair-calibration/adapter.json")])
      .then(([calibration, queue, revision, adapter]) => set([calibration, queue, revision, adapter]))
      .catch(() => { if (!controller.signal.aborted) fail(true); });
    return () => controller.abort();
  }, []);
  if (!data) return <p role="status">{failed ? "Follow-up measurements could not be loaded." : "Loading follow-up measurements…"}</p>;
  const [cal, queue, revision, adapter] = data;
  return <section aria-label="Follow-up experiments">
    <RepositoryEvidenceNotice />
    <h3>Can the repair agent produce a qualifying cohort?</h3>
    <p>Qwen2.5-Coder-7B repaired {cal.first_pass} of {cal.tasks.length} HumanEvalPack programs on its first attempt.
    Retries recovered {cal.final_pass - cal.first_pass} additional programs. {cal.controls_pass
      ? "All reference solutions passed and every buggy original failed."
      : "The original and reference checks failed the control gate."}</p>
    <p>{cal.advance ? "The original retry interface cleared the capability gate." : "The original retry interface stopped at calibration. Its gate required at least one successful retry."}
    {" "}This calibration scored repair capability. A deadline and cost comparison belong to a separate policy evaluation.</p>
    <details><summary>Inspect calibration attempts</summary>
      <div className="scroll"><table aria-label="Calibration task outcomes"><thead><tr><th>Task</th><th>First attempt</th><th>Retry</th><th>Elapsed seconds</th></tr></thead>
      <tbody>{cal.tasks.map(t => <tr key={t.task}><th>{t.task}</th><td>{t.attempts[0].reason}</td><td>{t.attempts[1]?.reason ?? "Already passed"}</td><td>{t.latency_s.toFixed(2)}</td></tr>)}</tbody></table></div>
      <a href={folder+"repair-calibration/protocol.md"}>Registered capability gate</a>{" · "}
      <a href={folder+"repair-calibration/calibration.json"}>Calibration measurements</a>
    </details>
    <p>We kept the observed first attempts and changed the retry to a full function-body repair.
      It recovered {revision.recovered} of {cal.tasks.length - revision.first_pass} failures, giving
      {" "}{revision.final_pass} passing programs out of {cal.tasks.length}. {revision.advance
      ? "The revised harness cleared the gate for held-out evaluation." : "The revised harness stopped at calibration."}
      {" "}<a href={folder+"repair-calibration/revision.json"}>Retry evidence</a>
    </p>
    <p>The parser then accepted complete functions with the original signature. Re-scoring the same
      responses recovered {adapter.recovered} retry and brought the final pass count to {adapter.final_pass} of eight.
      {" "}<a href={folder+"repair-calibration/adapter.json"}>Verified wrapper outcomes</a>
    </p>
    <HeldoutRepair />
    <h3>What happens when a lease releases early?</h3>
    <p>Two warm owners share two slots. A third request enters the allocator immediately.
    The returning owner arrives after two or seven seconds. Protected slots become available on owner completion or five-second expiry.
    The allocator measures time from actual arrival to dispatch. Both policies use the same allocator.</p>
    <div className="scroll"><table aria-label="Work-conserving queue measurements"><thead><tr><th>Policy</th><th>Owner return · s</th><th>Incoming wait · s</th><th>Owner new tokens</th></tr></thead>
    <tbody>{queue.blocks.map((b,i) => <tr key={i}><th>{b.policy === "protect_5s" ? "Protect for up to 5 seconds" : "Admit on pressure"}</th><td>{b.owner_delay_s}</td><td>{b.calls[0].queue_s.toFixed(3)}</td><td>{b.calls[1].reply.prefilled}</td></tr>)}</tbody></table></div>
    <a href={folder+"public-patch-trial/queue.json"}>Arrival and dispatch measurements</a>{" · "}
    <a href={folder+"public-patch-trial/queue_probe.py"}>Shared allocator and probe</a>
  </section>;
}
