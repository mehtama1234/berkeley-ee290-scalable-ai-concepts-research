import { useEffect, useState } from "react";
import {
  exportDecisionReviewPacket,
  listDecisionRecords,
  readDecisionRecord,
  type SavedDecisionRecord,
} from "../api/client";
import { Title } from "../components/shared";

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
}

export function DecisionReviewPage() {
  const [records, setRecords] = useState<SavedDecisionRecord[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [record, setRecord] = useState<SavedDecisionRecord | null>(null);
  const [message, setMessage] = useState("Loading tenant decision records…");
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    let active = true;
    listDecisionRecords().then((result) => {
      if (!active) return;
      const next = result?.records ?? [];
      setRecords(next);
      setSelectedId(next[0]?.id ?? "");
      setMessage(result
        ? `${next.length} recent records are scoped to the authenticated tenant.`
        : "Tenant decision records require a live Workbench API.");
    }).catch((error) => {
      if (active) setMessage(error instanceof Error ? error.message : "Unable to load tenant decision records.");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selectedId) { setRecord(null); return; }
    let active = true;
    setRecord(null);
    readDecisionRecord(selectedId).then((result) => {
      if (!active) return;
      setRecord(result ?? null);
      if (!result) setMessage("The selected tenant record is unavailable from the Workbench API.");
    }).catch((error) => {
      if (active) setMessage(error instanceof Error ? error.message : "Unable to load the selected record.");
    });
    return () => { active = false; };
  }, [selectedId]);

  async function downloadPacket() {
    if (!record) return;
    setExporting(true);
    try {
      const blob = await exportDecisionReviewPacket(record.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `aetherstack-decision-review-${record.id}.json`;
      link.click();
      URL.revokeObjectURL(url);
      setMessage("Tenant review packet downloaded.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Review packet export failed.");
    } finally { setExporting(false); }
  }

  const assessment = record?.prediction_assessment;
  return <>
    <Title section="Tenant operator workflow" title="Decision review">
      <p>Inspect saved recommendations, their current evidence checks, and the feedback recorded for your tenant.</p>
    </Title>
    <section aria-label="Tenant decision record review">
      <p role="status">{message}</p>
      {records.length > 0 && <label className="parameter">
        Saved tenant decision
        <select aria-label="Saved tenant decision" value={selectedId} onChange={(event) => setSelectedId(event.target.value)}>
          {records.map((item) => <option key={item.id} value={item.id}>
            {item.workload || item.id} · {formatDate(item.created_at)}
          </option>)}
        </select>
      </label>}
      {records.length === 0 ? <p>No saved tenant decisions are available.</p> : !record ? <p>Loading selected decision…</p> : <>
        <div className="stats">
          <div><strong>{record.workload || "Unspecified workload"}</strong>Workload</div>
          <div><strong>{record.evidence_origin || "unclassified"}</strong>Evidence origin</div>
          <div><strong>{record.evidence_status || "unclassified"}</strong>Evidence status</div>
          <div><strong>{formatDate(record.created_at)}</strong>Created</div>
        </div>
        <h2>Recommendation check</h2>
        {assessment ? <>
          <p><strong>{assessment.status}</strong> · predicted {assessment.predicted_policy}; observed lowest cost feasible policy {assessment.observed_lowest_cost_feasible_policy || "not established"}.</p>
          <p>{assessment.comparison_basis}</p>
          <p>Current source integrity: {assessment.current_source_integrity?.status || "not checked"}. Prediction check eligible: {String(assessment.prediction_check_eligible)}.</p>
          {!!assessment.current_eligibility_blockers?.length && <>
            <h3>Current eligibility blockers</h3>
            <ul>{assessment.current_eligibility_blockers.map((blocker, index) => <li key={`${index}-${blocker}`}>{blocker}</li>)}</ul>
          </>}
        </> : <p>No prediction assessment has been registered for this decision.</p>}
        <h2>Operator feedback</h2>
        {record.operator_feedback?.length ? <ol>{record.operator_feedback.map((item, index) => <li key={`${item.occurred_at}-${index}`}>
          <strong>{item.action}</strong> · {item.actor_sub} · {formatDate(item.occurred_at)}
          {Object.keys(item.details).length > 0 && <pre>{JSON.stringify(item.details, null, 2)}</pre>}
          {item.current_evidence_verification && <p>Evidence check: {item.current_evidence_verification.status || "unavailable"}; source bytes verified: {String(item.current_evidence_verification.source_bytes_verified ?? false)}.</p>}
        </li>)}</ol> : <p>No operator feedback has been recorded for this decision.</p>}
        <button onClick={() => void downloadPacket()} disabled={exporting}>{exporting ? "Preparing packet…" : "Download review packet"}</button>
      </>}
    </section>
  </>;
}
