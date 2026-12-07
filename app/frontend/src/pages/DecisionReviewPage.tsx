import { useEffect, useState } from "react";
import {
  appendDecisionFeedback,
  exportDecisionReviewPacket,
  listDecisionRecords,
  readDecisionRecord,
  type TrialActionPermissions,
  type SavedDecisionRecord,
} from "../api/client";
import { Title } from "../components/shared";

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
}

type ReviewChoice = "adopt_aetherstack" | "adopt_serving_planner" | "retain_incumbent" | "defer";

export function DecisionReviewPage({ trialActionPermissions }: { trialActionPermissions: TrialActionPermissions }) {
  const [records, setRecords] = useState<SavedDecisionRecord[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [record, setRecord] = useState<SavedDecisionRecord | null>(null);
  const [message, setMessage] = useState("Loading tenant decision records…");
  const [exporting, setExporting] = useState(false);
  const [loadingBasis, setLoadingBasis] = useState(false);
  const [recordingDecision, setRecordingDecision] = useState(false);
  const [reviewBasis, setReviewBasis] = useState<{ sha256: string; feedbackCursor: number } | null>(null);
  const [reviewChoice, setReviewChoice] = useState<ReviewChoice>("retain_incumbent");
  const [reviewRationale, setReviewRationale] = useState("");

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
    setReviewBasis(null);
    readDecisionRecord(selectedId).then((result) => {
      if (!active) return;
      setRecord(result ?? null);
      if (!result) setMessage("The selected tenant record is unavailable from the Workbench API.");
    }).catch((error) => {
      if (active) setMessage(error instanceof Error ? error.message : "Unable to load the selected record.");
    });
    return () => { active = false; };
  }, [selectedId]);

  async function loadCurrentReviewBasis() {
    if (!record) return;
    setLoadingBasis(true);
    try {
      const blob = await exportDecisionReviewPacket(record.id);
      const packet = JSON.parse(await blob.text()) as { review_basis_sha256?: unknown; review_basis_feedback_cursor?: unknown };
      if (typeof packet.review_basis_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(packet.review_basis_sha256) ||
          !Number.isInteger(packet.review_basis_feedback_cursor) || Number(packet.review_basis_feedback_cursor) < 0) {
        throw Error("The Workbench returned an invalid decision-review basis.");
      }
      setReviewBasis({ sha256: packet.review_basis_sha256, feedbackCursor: Number(packet.review_basis_feedback_cursor) });
      setMessage("Current review basis loaded. A later record change will make it stale.");
    } catch (error) {
      setReviewBasis(null);
      setMessage(error instanceof Error ? error.message : "Unable to load the current review basis.");
    } finally { setLoadingBasis(false); }
  }

  async function recordOperatorDecision() {
    if (!record || !reviewBasis || !reviewRationale.trim() || !trialActionPermissions.can_record_operator_decision) return;
    const predicted = record.prediction_assessment?.predicted_policy;
    const selectedPolicy = {
      adopt_aetherstack: "aetherstack",
      adopt_serving_planner: "servingPlanner",
      retain_incumbent: "incumbent",
      defer: null,
    }[reviewChoice];
    const effect = reviewChoice === "defer" ? "deferred" : !predicted
      ? "no_registered_recommendation"
      : selectedPolicy === predicted ? "retained_recommendation" : "changed_recommendation";
    setRecordingDecision(true);
    try {
      const event = await appendDecisionFeedback(record.id, "operator-decision", {
        choice: reviewChoice,
        rationale: reviewRationale.trim(),
        reviewed_packet_basis_sha256: reviewBasis.sha256,
        review_basis_feedback_cursor: reviewBasis.feedbackCursor,
        recommendation_effect: effect,
      });
      if (!event) throw Error("Decision record is not available through the authenticated Workbench API.");
      setReviewBasis(null);
      setReviewRationale("");
      const refreshed = await readDecisionRecord(record.id);
      if (refreshed) setRecord(refreshed);
      const next = await listDecisionRecords();
      if (next) setRecords(next.records);
      setMessage(`Packet-linked decision recorded (${effect.replaceAll("_", " ")}). This audit entry does not authorize policy or change a saved recommendation.`);
    } catch (error) {
      setReviewBasis(null);
      setMessage(error instanceof Error ? error.message : "Unable to record the packet-linked decision.");
    } finally { setRecordingDecision(false); }
  }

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
        <section aria-label="Packet-linked operator decision">
          <h3>Record an operator decision</h3>
          <p>Load the current review basis before recording a choice. The backend rejects the decision if newer feedback or evidence changes make the basis stale.</p>
          <button type="button" onClick={() => void loadCurrentReviewBasis()} disabled={loadingBasis || recordingDecision}>
            {loadingBasis ? "Loading review basis…" : reviewBasis ? "Refresh current review basis" : "Load current review basis"}
          </button>
          {reviewBasis && <>
            <p>Review basis SHA-256 <code>{reviewBasis.sha256}</code> · feedback cursor {reviewBasis.feedbackCursor}.</p>
            <label className="parameter">Operator choice
              <select aria-label="Operator choice" value={reviewChoice} onChange={(event) => setReviewChoice(event.target.value as ReviewChoice)}>
                <option value="retain_incumbent">Retain incumbent</option>
                <option value="adopt_serving_planner">Adopt serving planner</option>
                <option value="adopt_aetherstack">Adopt AetherStack</option>
                <option value="defer">Defer</option>
              </select>
            </label>
            <label className="parameter">Decision rationale
              <textarea aria-label="Decision rationale" value={reviewRationale} onChange={(event) => setReviewRationale(event.target.value)} maxLength={4000} />
            </label>
            <button type="button" onClick={() => void recordOperatorDecision()} disabled={!trialActionPermissions.can_record_operator_decision || !reviewRationale.trim() || recordingDecision}>
              {recordingDecision ? "Recording decision…" : "Append packet-linked operator decision"}
            </button>
            {!trialActionPermissions.can_record_operator_decision && <p>Recording requires <code>aetherstack:trial:decision-owner</code>.</p>}
            <p>This creates an attributed audit event only. It does not authorize workload execution, grant production access, or automatically change the saved recommendation.</p>
          </>}
        </section>
      </>}
    </section>
  </>;
}
