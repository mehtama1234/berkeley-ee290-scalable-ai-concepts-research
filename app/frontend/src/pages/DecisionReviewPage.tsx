import { useEffect, useRef, useState } from "react";
import {
  appendDecisionFeedback,
  exportDecisionReviewPacket,
  listDecisionRecords,
  preflightDecisionOutcome,
  readRecommendationFeedbackPackageTrustStatus,
  readDecisionRecord,
  reviewRecommendationFeedbackPackage,
  type TrialActionPermissions,
  type RecommendationFeedbackPackageInputs,
  type RecommendationFeedbackPackageReview,
  type RecommendationFeedbackPackageTrustStatus,
  type SavedDecisionRecord,
} from "../api/client";
import { Title } from "../components/shared";

const SHA256_RE = /^[0-9a-fA-F]{64}$/;

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
}

type ReviewChoice = "adopt_aetherstack" | "adopt_serving_planner" | "retain_incumbent" | "defer";
type OutcomeStatus = "implemented" | "not_implemented" | "rolled_back" | "not_run";
type OutcomeResult = "confirmed" | "reversed" | "inconclusive" | "not_measured";
type FeedbackPackageTrustReadout =
  | { state: "loading" }
  | { state: "unavailable" }
  | { state: "ready"; status: RecommendationFeedbackPackageTrustStatus };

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
  const [outcomeStatus, setOutcomeStatus] = useState<OutcomeStatus>("implemented");
  const [outcomeResult, setOutcomeResult] = useState<OutcomeResult>("not_measured");
  const [outcomeSummary, setOutcomeSummary] = useState("");
  const [outcomeEvidenceReference, setOutcomeEvidenceReference] = useState("");
  const [outcomeEvidenceSha256, setOutcomeEvidenceSha256] = useState("");
  const [outcomePreflight, setOutcomePreflight] = useState<{ status: string; source_bytes_verified: boolean; metrics_reconciliation?: string } | null>(null);
  const [outcomeAction, setOutcomeAction] = useState<"preflight" | "append" | null>(null);
  const [feedbackPackageInputs, setFeedbackPackageInputs] = useState<Partial<RecommendationFeedbackPackageInputs>>({});
  const [feedbackPackageBusy, setFeedbackPackageBusy] = useState(false);
  const [feedbackPackageReview, setFeedbackPackageReview] = useState<RecommendationFeedbackPackageReview | null>(null);
  const [feedbackPackageTrustStatus, setFeedbackPackageTrustStatus] = useState<FeedbackPackageTrustReadout>({ state: "loading" });
  const pendingLocksRef = useRef(new Set<string>());
  const selectionSequenceRef = useRef(0);
  const outcomeBusy = outcomeAction !== null;

  useEffect(() => {
    let active = true;
    readRecommendationFeedbackPackageTrustStatus().then((status) => {
      if (active) setFeedbackPackageTrustStatus(status
        ? { state: "ready", status }
        : { state: "unavailable" });
    }).catch(() => {
      if (active) setFeedbackPackageTrustStatus({ state: "unavailable" });
    });
    return () => { active = false; };
  }, []);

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
    const selectionSeq = ++selectionSequenceRef.current;
    if (!selectedId) {
      setRecord(null);
      return () => { selectionSequenceRef.current += 1; };
    }
    let active = true;
    setRecord(null);
    setReviewBasis(null);
    setReviewChoice("retain_incumbent");
    setReviewRationale("");
    setOutcomePreflight(null);
    setOutcomeStatus("implemented");
    setOutcomeResult("not_measured");
    setOutcomeSummary("");
    setOutcomeEvidenceReference("");
    setOutcomeEvidenceSha256("");
    setFeedbackPackageInputs({});
    setFeedbackPackageReview(null);
    readDecisionRecord(selectedId).then((result) => {
      if (!active || selectionSeq !== selectionSequenceRef.current) return;
      setRecord(result ?? null);
      if (!result) setMessage("The selected tenant record is unavailable from the Workbench API.");
    }).catch((error) => {
      if (active && selectionSeq === selectionSequenceRef.current) {
        setMessage(error instanceof Error ? error.message : "Unable to load the selected record.");
      }
    });
    return () => {
      active = false;
      selectionSequenceRef.current += 1;
    };
  }, [selectedId]);

  async function loadCurrentReviewBasis() {
    if (!record || pendingLocksRef.current.has("basis") || pendingLocksRef.current.has("operator_decision")) return;
    const selectionSeq = selectionSequenceRef.current;
    const targetRecordId = record.id;
    pendingLocksRef.current.add("basis");
    setLoadingBasis(true);
    try {
      const blob = await exportDecisionReviewPacket(targetRecordId);
      const packet = JSON.parse(await blob.text()) as { review_basis_sha256?: unknown; review_basis_feedback_cursor?: unknown };
      if (selectionSeq !== selectionSequenceRef.current) return;
      if (typeof packet.review_basis_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(packet.review_basis_sha256) ||
          !Number.isInteger(packet.review_basis_feedback_cursor) || Number(packet.review_basis_feedback_cursor) < 0) {
        throw Error("The Workbench returned an invalid decision-review basis.");
      }
      setReviewBasis({ sha256: packet.review_basis_sha256, feedbackCursor: Number(packet.review_basis_feedback_cursor) });
      setMessage("Current review basis loaded. A later record change will make it stale.");
    } catch (error) {
      if (selectionSeq !== selectionSequenceRef.current) return;
      setReviewBasis(null);
      setMessage(error instanceof Error ? error.message : "Unable to load the current review basis.");
    } finally {
      pendingLocksRef.current.delete("basis");
      setLoadingBasis(false);
    }
  }

  async function recordOperatorDecision() {
    if (!record || !reviewBasis || !trialActionPermissions.can_record_operator_decision) return;
    const rationale = reviewRationale.trim();
    if (!rationale) {
      setMessage("Provide a non-empty decision rationale before recording.");
      return;
    }
    if (pendingLocksRef.current.has("operator_decision") || pendingLocksRef.current.has("basis")) return;
    const selectionSeq = selectionSequenceRef.current;
    const targetRecordId = record.id;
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
    pendingLocksRef.current.add("operator_decision");
    setRecordingDecision(true);
    try {
      const event = await appendDecisionFeedback(targetRecordId, "operator-decision", {
        choice: reviewChoice,
        rationale,
        reviewed_packet_basis_sha256: reviewBasis.sha256,
        review_basis_feedback_cursor: reviewBasis.feedbackCursor,
        recommendation_effect: effect,
      });
      if (!event) throw Error("Decision record is not available through the authenticated Workbench API.");
      if (selectionSeq !== selectionSequenceRef.current) return;
      setReviewBasis(null);
      setReviewRationale("");
      const refreshed = await readDecisionRecord(targetRecordId);
      if (selectionSeq !== selectionSequenceRef.current) return;
      if (refreshed) setRecord(refreshed);
      const next = await listDecisionRecords();
      if (selectionSeq !== selectionSequenceRef.current) return;
      if (next) setRecords(next.records);
      setMessage(`Packet-linked decision recorded (${effect.replaceAll("_", " ")}). This audit entry does not authorize policy or change a saved recommendation.`);
    } catch (error) {
      if (selectionSeq !== selectionSequenceRef.current) return;
      setReviewBasis(null);
      setMessage(error instanceof Error ? error.message : "Unable to record the packet-linked decision.");
    } finally {
      pendingLocksRef.current.delete("operator_decision");
      setRecordingDecision(false);
    }
  }

  function outcomeBody() {
    const summary = outcomeSummary.trim();
    if (!summary) throw Error("Provide a non-empty outcome summary.");
    const reference = outcomeEvidenceReference.trim();
    const digest = outcomeEvidenceSha256.trim();
    if (Boolean(reference) !== Boolean(digest)) throw Error("Provide both outcome evidence fields or leave both empty.");
    if (digest && !SHA256_RE.test(digest)) throw Error("Outcome evidence SHA-256 must contain 64 hexadecimal characters.");
    return {
      status: outcomeStatus,
      result: outcomeResult,
      summary,
      ...(reference && digest ? { evidence_reference: reference, evidence_sha256: digest.toLowerCase() } : {}),
    };
  }

  async function preflightOutcome() {
    if (!record || !trialActionPermissions.can_report_outcomes || pendingLocksRef.current.has("outcome")) return;
    let body: ReturnType<typeof outcomeBody>;
    try {
      body = outcomeBody();
    } catch (error) {
      setOutcomePreflight(null);
      setMessage(error instanceof Error ? error.message : "Outcome preflight failed.");
      return;
    }
    const selectionSeq = selectionSequenceRef.current;
    const targetRecordId = record.id;
    pendingLocksRef.current.add("outcome");
    setOutcomeAction("preflight");
    setOutcomePreflight(null);
    try {
      const result = await preflightDecisionOutcome(targetRecordId, body);
      if (selectionSeq !== selectionSequenceRef.current) return;
      if (!result || result.record_written !== false) throw Error("The outcome preflight did not return a read-only result.");
      const verification = result.details.evidence_verification;
      setOutcomePreflight(verification ? {
        status: verification.status || "unavailable",
        source_bytes_verified: verification.source_bytes_verified === true,
        metrics_reconciliation: verification.metrics_reconciliation,
      } : { status: "no_evidence_reference", source_bytes_verified: false });
      setMessage("Read-only outcome preflight completed. No outcome or audit event was written.");
    } catch (error) {
      if (selectionSeq !== selectionSequenceRef.current) return;
      setMessage(error instanceof Error ? error.message : "Outcome preflight failed.");
    } finally {
      pendingLocksRef.current.delete("outcome");
      setOutcomeAction(null);
    }
  }

  async function appendOutcome() {
    if (!record || !trialActionPermissions.can_report_outcomes || pendingLocksRef.current.has("outcome")) return;
    let body: ReturnType<typeof outcomeBody>;
    try {
      body = outcomeBody();
    } catch (error) {
      setOutcomePreflight(null);
      setMessage(error instanceof Error ? error.message : "Unable to append the outcome follow-up.");
      return;
    }
    const selectionSeq = selectionSequenceRef.current;
    const targetRecordId = record.id;
    pendingLocksRef.current.add("outcome");
    setOutcomeAction("append");
    try {
      const event = await appendDecisionFeedback(targetRecordId, "outcomes", body);
      if (!event) throw Error("Decision record is not available through the authenticated Workbench API.");
      if (selectionSeq !== selectionSequenceRef.current) return;
      const refreshed = await readDecisionRecord(targetRecordId);
      if (selectionSeq !== selectionSequenceRef.current) return;
      if (refreshed) setRecord(refreshed);
      const next = await listDecisionRecords();
      if (selectionSeq !== selectionSequenceRef.current) return;
      if (next) setRecords(next.records);
      setOutcomePreflight(null);
      setOutcomeSummary("");
      setOutcomeEvidenceReference("");
      setOutcomeEvidenceSha256("");
      setMessage("Outcome follow-up appended to the tenant audit trail. Reported results do not themselves authorize policy or production use.");
    } catch (error) {
      if (selectionSeq !== selectionSequenceRef.current) return;
      setOutcomePreflight(null);
      setMessage(error instanceof Error ? error.message : "Unable to append the outcome follow-up.");
    } finally {
      pendingLocksRef.current.delete("outcome");
      setOutcomeAction(null);
    }
  }

  async function downloadPacket() {
    if (!record || pendingLocksRef.current.has("export")) return;
    const targetRecordId = record.id;
    pendingLocksRef.current.add("export");
    setExporting(true);
    try {
      const blob = await exportDecisionReviewPacket(targetRecordId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `aetherstack-decision-review-${targetRecordId}.json`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage("Tenant review packet downloaded.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Review packet export failed.");
    } finally {
      pendingLocksRef.current.delete("export");
      setExporting(false);
    }
  }

  const feedbackArtifactFields: Array<{ key: keyof RecommendationFeedbackPackageInputs; label: string; optional?: boolean; text?: boolean; provenance?: boolean }> = [
    { key: "package_json", label: "Recommendation feedback package" },
    { key: "trial_input_manifest_json", label: "Trial input manifest" },
    { key: "source_preflight_json", label: "Trial input preflight report" },
    { key: "outcome_preflight_json", label: "Decision outcome preflight report" },
    { key: "outcome_evidence_json", label: "Outcome evidence" },
    { key: "review_packet_before_json", label: "Review packet before operator feedback" },
    { key: "review_packet_after_json", label: "Review packet after operator feedback" },
    { key: "preflight_trust_manifest_json", label: "Preflight signer trust manifest", optional: true },
    { key: "preflight_pin_approval_receipt_json", label: "Pinned trust approval receipt", optional: true },
    { key: "preflight_pin_approval_signature_json", label: "Pinned trust approval signature", optional: true },
    { key: "preflight_pin_approval_public_key_json", label: "Pinned trust approver public key", optional: true, text: true },
    { key: "preflight_pin_approval_trust_manifest_json", label: "Pinned trust approver trust manifest", optional: true },
    { key: "preflight_trust_manifest_rollover_packet_json", label: "Trust manifest rollover packet", optional: true },
    { key: "source_preflight_signature_json", label: "Trial input preflight signature", optional: true },
    { key: "source_preflight_signer_public_key_json", label: "Trial input preflight signer public key", optional: true, text: true },
    { key: "outcome_preflight_signature_json", label: "Outcome preflight signature", optional: true },
    { key: "outcome_preflight_signer_public_key_json", label: "Outcome preflight signer public key", optional: true, text: true },
    { key: "deployment_pin_provenance_receipt_json", label: "Deployment pin provenance receipt", optional: true, provenance: true },
    { key: "deployment_pin_provenance_signature_json", label: "Deployment pin provenance owner signature", optional: true, provenance: true },
    { key: "deployment_pin_provenance_public_key_json", label: "Deployment pin provenance owner public key", optional: true, text: true, provenance: true },
    { key: "deployment_pin_provenance_trust_manifest_json", label: "Deployment pin provenance trust manifest", optional: true, provenance: true },
  ];

  async function loadFeedbackArtifact(key: keyof RecommendationFeedbackPackageInputs, file?: File) {
    if (pendingLocksRef.current.has("feedback_package")) return;
    const selectionSeq = selectionSequenceRef.current;
    setFeedbackPackageReview(null);
    if (!file) {
      setFeedbackPackageInputs((current) => { const next = { ...current }; delete next[key]; return next; });
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      setMessage(`${file.name} exceeds the 8 MiB per-artifact limit.`);
      return;
    }
    try {
      const content = await file.text();
      if (selectionSeq !== selectionSequenceRef.current) return;
      const field = feedbackArtifactFields.find((item) => item.key === key);
      if (field?.text) {
        if (!content.trim()) {
          setMessage(`${file.name} is empty and was not loaded.`);
          return;
        }
      } else {
        JSON.parse(content);
      }
      setFeedbackPackageInputs((current) => ({ ...current, [key]: content }));
      setMessage(`${file.name} loaded for exact-byte package replay.`);
    } catch {
      if (selectionSeq !== selectionSequenceRef.current) return;
      setMessage(`${file.name} is not valid JSON and was not loaded.`);
    }
  }

  async function verifyFeedbackPackage() {
    if (!record || !trialActionPermissions.can_record_operator_decision || pendingLocksRef.current.has("feedback_package")) return;
    const inputs = feedbackPackageInputs as RecommendationFeedbackPackageInputs;
    if (feedbackArtifactFields.some(({ key, optional }) => !optional && (typeof inputs[key] !== "string" || !inputs[key].trim()))) {
      setMessage("Load all seven JSON artifacts before reviewing the feedback package.");
      return;
    }
    const selectionSeq = selectionSequenceRef.current;
    const targetRecordId = record.id;
    pendingLocksRef.current.add("feedback_package");
    setFeedbackPackageBusy(true);
    setFeedbackPackageReview(null);
    try {
      const report = await reviewRecommendationFeedbackPackage(targetRecordId, inputs);
      if (selectionSeq !== selectionSequenceRef.current) return;
      if (!report || report.record_id !== targetRecordId || report.review_is_read_only !== true) {
        throw Error("The API did not return a tenant-scoped read-only package review.");
      }
      setFeedbackPackageReview(report);
      setMessage(`Package rebuilt for this tenant record. Signed preflight reports: ${report.preflight_report_signatures_verified ? "verified against configured trust" : "not supplied"}. Deployment pin provenance: ${report.deployment_pin_provenance_verified ? "verified against runtime identity" : "not verified"}. Authorization gates remain closed.`);
    } catch (error) {
      if (selectionSeq !== selectionSequenceRef.current) return;
      setMessage(error instanceof Error ? error.message : "Recommendation feedback package review failed.");
    } finally {
      pendingLocksRef.current.delete("feedback_package");
      setFeedbackPackageBusy(false);
    }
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
        <select aria-label="Saved tenant decision" value={selectedId} disabled={recordingDecision || outcomeBusy || loadingBasis || feedbackPackageBusy} onChange={(event) => setSelectedId(event.target.value)}>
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
        <button type="button" onClick={() => void downloadPacket()} disabled={exporting}>{exporting ? "Preparing packet…" : "Download review packet"}</button>
        <section aria-label="Recommendation feedback package review">
          <h3>Verify recommendation feedback package</h3>
          <p>Replay the package from its exact source artifacts. Review packets must match this authenticated tenant and selected decision. Signed preflight proofs are checked against the server's configured trust pin; they do not grant rights or authorize held-out work.</p>
          {feedbackArtifactFields.filter(({ optional }) => !optional).map(({ key, label }) => <label className="parameter" key={key}>{label}
            <input aria-label={label} type="file" accept="application/json,.json" disabled={feedbackPackageBusy} onChange={(event) => void loadFeedbackArtifact(key, event.currentTarget.files?.[0])} />
            <span>{feedbackPackageInputs[key] ? "Loaded" : "Required JSON artifact"}</span>
          </label>)}
          <details>
            <summary>Optional signed preflight verification (provide all ten files together)</summary>
            <p>These proofs authenticate the two preflight reports only when their trust chain matches the server's runtime pinned digest. The application does not accept a trust root supplied by these files alone.</p>
            {feedbackPackageTrustStatus.state === "loading" ? <p role="status">
              Checking server runtime trust pin status…
            </p> : feedbackPackageTrustStatus.state === "unavailable" ? <p role="status">
              Server runtime trust pin status is unavailable. Configuration and signed-report verification status could not be determined.
            </p> : feedbackPackageTrustStatus.status.status === "verified_read_only_runtime_pin" ? <p>
              Server runtime trust pin content verified: yes · manifest SHA-256 <code>{feedbackPackageTrustStatus.status.trust_manifest_sha256}</code> · expires {feedbackPackageTrustStatus.status.runtime_pin_expires_at}. Pin origin independently authenticated: no.
            </p> : feedbackPackageTrustStatus.status.status === "blocked" ? <p>
              Server runtime trust pin blocked: <code>{feedbackPackageTrustStatus.status.reason}</code>. Signed preflight reports cannot be verified on this instance.
            </p> : <p>
              Server runtime trust pin: not configured. Signed preflight reports cannot be verified on this instance.
            </p>}
            {feedbackArtifactFields.filter(({ optional, provenance }) => optional && !provenance).map(({ key, label, text }) => <label className="parameter" key={key}>{label}
              <input aria-label={label} type="file" accept={text ? ".pem,.pub,application/x-pem-file,text/plain" : "application/json,.json"} disabled={feedbackPackageBusy} onChange={(event) => void loadFeedbackArtifact(key, event.currentTarget.files?.[0])} />
              <span>{feedbackPackageInputs[key] ? "Loaded" : "Optional proof file"}</span>
            </label>)}
          </details>
          <details>
            <summary>Optional deployment pin provenance (provide all four files together)</summary>
            <p>The server verifies the deployment owner signature only when its runtime workload identity matches the supplied receipt and pin. This proof does not independently authenticate trust-manifest origin, grant data rights, or authorize held-out or production use.</p>
            {feedbackArtifactFields.filter(({ provenance }) => provenance).map(({ key, label, text }) => <label className="parameter" key={key}>{label}
              <input aria-label={label} type="file" accept={text ? ".pem,.pub,application/x-pem-file,text/plain" : "application/json,.json"} disabled={feedbackPackageBusy} onChange={(event) => void loadFeedbackArtifact(key, event.currentTarget.files?.[0])} />
              <span>{feedbackPackageInputs[key] ? "Loaded" : "Optional provenance file"}</span>
            </label>)}
          </details>
          <button type="button" onClick={() => void verifyFeedbackPackage()} disabled={!trialActionPermissions.can_record_operator_decision || feedbackPackageBusy}>
            {feedbackPackageBusy ? "Rebuilding and checking…" : "Review package"}
          </button>
          {!trialActionPermissions.can_record_operator_decision && <p>Package review requires <code>aetherstack:trial:decision-owner</code>.</p>}
          {feedbackPackageReview && <div role="status">
            <p><strong>Verified package replay</strong> · SHA-256 <code>{feedbackPackageReview.package_sha256}</code></p>
            <p>Source linkages replayed: yes. Caller-supplied artifacts: yes. Signed preflight reports verified: {String(feedbackPackageReview.preflight_report_signatures_verified)}. Deployment pin provenance verified: {String(feedbackPackageReview.deployment_pin_provenance_verified)}. Read-only tenant review: yes.</p>
            <p>Data rights, held-out authorization, production access, causal interpretation, record independence, and policy authorization remain false. Recommendation changes are not deployment approval.</p>
          </div>}
        </section>
        <section aria-label="Packet-linked operator decision">
          <h3>Record an operator decision</h3>
          <p>Load the current review basis before recording a choice. The backend rejects the decision if newer feedback or evidence changes make the basis stale.</p>
          <button type="button" onClick={() => void loadCurrentReviewBasis()} disabled={loadingBasis || recordingDecision}>
            {loadingBasis ? "Loading review basis…" : reviewBasis ? "Refresh current review basis" : "Load current review basis"}
          </button>
          {reviewBasis && <>
            <p>Review basis SHA-256 <code>{reviewBasis.sha256}</code> · feedback cursor {reviewBasis.feedbackCursor}.</p>
            <label className="parameter">Operator choice
              <select aria-label="Operator choice" value={reviewChoice} disabled={recordingDecision} onChange={(event) => setReviewChoice(event.target.value as ReviewChoice)}>
                <option value="retain_incumbent">Retain incumbent</option>
                <option value="adopt_serving_planner">Adopt serving planner</option>
                <option value="adopt_aetherstack">Adopt AetherStack</option>
                <option value="defer">Defer</option>
              </select>
            </label>
            <label className="parameter">Decision rationale
              <textarea aria-label="Decision rationale" value={reviewRationale} disabled={recordingDecision} onChange={(event) => setReviewRationale(event.target.value)} maxLength={4000} />
            </label>
            <button type="button" onClick={() => void recordOperatorDecision()} disabled={!trialActionPermissions.can_record_operator_decision || !reviewRationale.trim() || recordingDecision || loadingBasis}>
              {recordingDecision ? "Recording decision…" : "Append packet-linked operator decision"}
            </button>
            {!trialActionPermissions.can_record_operator_decision && <p>Recording requires <code>aetherstack:trial:decision-owner</code>.</p>}
            <p>This creates an attributed audit event only. It does not authorize workload execution, grant production access, or automatically change the saved recommendation.</p>
          </>}
        </section>
        <section aria-label="Decision outcome follow-up">
          <h3>Record a later outcome</h3>
          <p>Outcome reporting is append-only. A source digest checks byte identity only; it does not establish that source claims are true.</p>
          <label className="parameter">Implementation status
            <select aria-label="Implementation status" value={outcomeStatus} disabled={outcomeBusy} onChange={(event) => { setOutcomeStatus(event.target.value as OutcomeStatus); setOutcomePreflight(null); }}>
              <option value="implemented">Implemented</option>
              <option value="not_implemented">Not implemented</option>
              <option value="rolled_back">Rolled back</option>
              <option value="not_run">Not run</option>
            </select>
          </label>
          <label className="parameter">Observed outcome
            <select aria-label="Observed outcome" value={outcomeResult} disabled={outcomeBusy} onChange={(event) => { setOutcomeResult(event.target.value as OutcomeResult); setOutcomePreflight(null); }}>
              <option value="confirmed">Prediction confirmed</option>
              <option value="reversed">Prediction reversed</option>
              <option value="inconclusive">Inconclusive</option>
              <option value="not_measured">Not measured</option>
            </select>
          </label>
          <label className="parameter">Outcome summary
            <textarea aria-label="Outcome summary" value={outcomeSummary} disabled={outcomeBusy} maxLength={4000} onChange={(event) => { setOutcomeSummary(event.target.value); setOutcomePreflight(null); }} />
          </label>
          <label className="parameter">Outcome evidence reference (optional)
            <input aria-label="Outcome evidence reference" value={outcomeEvidenceReference} disabled={outcomeBusy} maxLength={2000} onChange={(event) => { setOutcomeEvidenceReference(event.target.value); setOutcomePreflight(null); }} />
          </label>
          <label className="parameter">Outcome evidence SHA-256 (optional)
            <input aria-label="Outcome evidence SHA-256 (optional)" value={outcomeEvidenceSha256} disabled={outcomeBusy} maxLength={128} pattern="[0-9a-fA-F]{64}" onChange={(event) => { setOutcomeEvidenceSha256(event.target.value); setOutcomePreflight(null); }} />
          </label>
          <p>Provide both evidence fields together. Only allowlisted local evidence is re-hashed; remote references are never fetched.</p>
          <button type="button" onClick={() => void preflightOutcome()} disabled={!trialActionPermissions.can_report_outcomes || !outcomeSummary.trim() || outcomeBusy}>
            {outcomeAction === "preflight" ? "Checking outcome…" : "Preflight outcome (no audit write)"}
          </button>
          <button type="button" onClick={() => void appendOutcome()} disabled={!trialActionPermissions.can_report_outcomes || !outcomeSummary.trim() || outcomeBusy}>
            {outcomeAction === "append" ? "Appending outcome…" : "Append outcome follow-up"}
          </button>
          {!trialActionPermissions.can_report_outcomes && <p>Reporting requires <code>aetherstack:trial:outcome-reviewer</code>.</p>}
          {outcomePreflight && <p role="status">Read-only outcome preflight: {outcomePreflight.status}; source bytes verified: {outcomePreflight.source_bytes_verified ? "yes" : "no"}; metrics match source: {outcomePreflight.metrics_reconciliation || "not checked"}. No audit event was written.</p>}
        </section>
      </>}
    </section>
  </>;
}
