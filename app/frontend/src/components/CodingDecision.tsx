import { useEffect, useMemo, useState } from "react";
import { appendDecisionFeedback, createDecisionRecord, exportDecisionCalibrationArtifact, exportDecisionFeedbackReport, exportDecisionReviewPacket, href, listDecisionRecords, preflightDecisionOutcome, readDecisionRecord, readDecisionFeedbackAuditProof, readDecisionFeedbackReport, registerDecisionPrediction, type DecisionFeedbackReport, type ReportedMetricComparison, type SavedDecisionRecord } from "../api/client";
import type { TrialActionPermissions } from "../api/client";
import { verifySavedFeedbackExport } from "../utils/feedbackExportVerifier";
import { verifySavedFeedbackRetention } from "../utils/feedbackAnchorVerifier";

const interventions = [
  { name: "Retain or evict idle KV", method: "Replay the serving trace", lab: "lab02", evidence: "Preserve arrivals, tool waits and reused prefixes. Compare memory residency, recomputation and deadline misses against observed behavior. A fixed trace assumes the agent follows the same path." },
  { name: "Add serving capacity", method: "Replay the serving trace", lab: "lab06", evidence: "Replay the same arrival stream and queueing policy on the candidate capacity. Calibrate tail latency against measured runs and charge idle capacity. Confirm the prediction on a limited live workload." },
  { name: "Compact context", method: "Rerun matched coding tasks", lab: "lab07", evidence: "Start from identical repository snapshots. A shorter prompt can change the patch or later tool calls. Collect fresh trajectories, executable acceptance checks and sampled human review." },
  { name: "Change verification and retries", method: "Rerun matched coding tasks", lab: "lab07", evidence: "Record every attempt, rejected patch and human intervention. Repeat tasks to expose correlated failures and charge the time spent on retries." },
];
const measures = [
  ["spend", "Total attributable spend (USD)"],
  ["submitted", "Submitted tasks"],
  ["accepted", "Accepted tasks"],
  ["onTime", "Tasks finished by deadline"],
  ["both", "Accepted and on time"],
  ["human", "Tasks needing human intervention"],
] as const;
type Measure = (typeof measures)[number][0];
type Totals = Record<Measure, string>;
type ReviewPacketOriginMapping = {
  source_reference: string;
  source_sha256: string;
  status: string;
  recorded_status: string | null;
  evidence_origin: string | null;
  rights_scope: string | null;
  review_scope: string | null;
  protocol_sha256: string | null;
  expires_at: string | null;
  approval_reference: string | null;
  approval_sha256: string | null;
  actor_sub: string | null;
  authorization_role: string | null;
  source_bytes_verified: boolean;
  frozen_protocol_integrity: string | null;
  mapping_claim_attested: boolean;
  data_rights_verified: false;
};
type Trial = {
  workload: string;
  acceptance: string;
  deadline: string;
  reversal: string;
  predictedPolicy: "incumbent" | "servingPlanner" | "aetherstack" | "defer";
  predictionRationale: string;
  initialOperatorChoice: "adopt_aetherstack" | "adopt_serving_planner" | "retain_incumbent" | "defer" | "";
  frozenTrialProtocolSha256: string;
  preregistrationId: string;
  evidence: "measured" | "modeled" | "synthetic";
  evidenceOrigin: "unclassified" | "synthetic" | "public" | "operator_supplied";
  minimumReductionPct: string;
  eligibleTaskCount: string;
  minimumAcceptanceRatePct: string;
  minimumDeadlineRatePct: string;
  acceptanceNoninferiorityMarginPct: string;
  deadlineNoninferiorityMarginPct: string;
  maximumFalseAcceptUpper95Pct: string;
  maximumFalseRejectUpper95Pct: string;
  lab09ScenarioConfigurationJson: string;
  bootstrapSeed: string;
  plannedMatchedBlockCount: string;
  policyConfigurationsJson: string;
  matchedBlocksJson: string;
  taskRecordsJson: string;
  policies: Record<string, Totals>;
};
type SavedRetentionFiles = {
  anchor: File | null; attestation: File | null; observation: File | null; providerReceipt: File | null;
  custodianKey: File | null; attestorKey: File | null; providerKey: File | null; previousAnchor: File | null;
  transition: File | null; previousCustodianKey: File | null; reviewerKey: File | null;
  custodianPin: string; latestAnchorPin: string; attestorPin: string; providerPin: string;
  previousCustodianPin: string; reviewerPin: string;
};
const blank = (): Totals => ({ spend: "", submitted: "", accepted: "", onTime: "", both: "", human: "" });
const defaultTrial = (): Trial => ({
  workload: "", acceptance: "", deadline: "", reversal: "",
  predictedPolicy: "defer", predictionRationale: "", initialOperatorChoice: "", frozenTrialProtocolSha256: "", preregistrationId: "",
  evidence: "measured", evidenceOrigin: "unclassified", minimumReductionPct: "", eligibleTaskCount: "",
  minimumAcceptanceRatePct: "", minimumDeadlineRatePct: "",
  acceptanceNoninferiorityMarginPct: "", deadlineNoninferiorityMarginPct: "",
  maximumFalseAcceptUpper95Pct: "", maximumFalseRejectUpper95Pct: "",
  lab09ScenarioConfigurationJson: "",
  bootstrapSeed: "290", plannedMatchedBlockCount: "2", policyConfigurationsJson: "", matchedBlocksJson: "", taskRecordsJson: "",
  policies: { incumbent: blank(), servingPlanner: blank(), aetherstack: blank() },
});
const storageKeyFor = (draftScope: string) => `aetherstack-matched-policy-decision-v1:${draftScope}`;
const policyNames: Record<string, string> = { incumbent: "Operator incumbent", servingPlanner: "Serving planner", aetherstack: "AetherStack recommendation" };
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 });
const signedPct = (value: number | null | undefined) =>
  value === null || value === undefined || !Number.isFinite(value) ? "not estimated" : `${value >= 0 ? "+" : ""}${value.toFixed(2)}%`;
const intervalPct = (interval: [number, number] | null | undefined) =>
  interval ? `${signedPct(interval[0])} to ${signedPct(interval[1])}` : "not estimated";
const signedPp = (value: number | null | undefined) =>
  value === null || value === undefined || !Number.isFinite(value) ? "not estimated" : `${value >= 0 ? "+" : ""}${value.toFixed(2)} pp`;
const intervalPp = (interval: [number, number] | null | undefined) =>
  interval ? `${signedPp(interval[0])} to ${signedPp(interval[1])}` : "not estimated";
const stableJson = (value: unknown): string => {
  if (Array.isArray(value)) return `[${value.map(stableJson).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.entries(value).sort(([a], [b]) => a.localeCompare(b))
      .map(([key, item]) => `${JSON.stringify(key)}:${stableJson(item)}`).join(",")}}`;
  }
  return JSON.stringify(value) ?? "null";
};
function parseLab09ScenarioConfiguration(raw: string): Record<string, number> | null {
  if (!raw.trim()) return null;
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw Error("Lab 09 scenario values must be a JSON object.");
  const value = parsed as Record<string, unknown>;
  const limits: Record<string, [number, number, boolean]> = {
    interactive_batch_size: [1, 512, true],
    large_model_single_sample_success_pct: [1, 99, false],
    compact_model_single_sample_success_pct: [1, 99, false],
    compact_attempt_cost_ratio: [0.001, 2, false],
    test_time_samples: [1, 32, true],
    verifier_noise_penalty_pct: [0, 99, false],
  };
  if (Object.keys(value).length !== Object.keys(limits).length || Object.keys(value).some(key => !(key in limits))) {
    throw Error("Lab 09 scenario JSON must contain exactly the six named inputs.");
  }
  for (const [key, [min, max, integer]] of Object.entries(limits)) {
    const item = value[key];
    if (typeof item !== "number" || !Number.isFinite(item) || item < min || item > max || (integer && !Number.isInteger(item))) {
      throw Error(`Lab 09 scenario value ${key} must be ${integer ? "an integer" : "a number"} from ${min} to ${max}.`);
    }
  }
  return Object.fromEntries(Object.keys(limits).map(key => [key, value[key] as number]));
}
function downloadJsonArtifact(value: unknown, filename: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function OutcomeComparisonView({ comparison }: { comparison: ReportedMetricComparison }) {
  return <section aria-label="Reported outcome comparison">
    <h5>Operator-reported point-gate comparison</h5>
    <p>Result: <strong>{comparison.status}</strong>. This descriptive point comparison does not include uncertainty or independently verify the reported metrics.</p>
    <p>Cost per accepted, on-time task: {Object.entries(comparison.cost_per_accepted_on_time_usd).map(([policy, cost]) => `${policy} ${cost === null ? "undefined" : money.format(cost)}`).join(" · ")}.</p>
    {comparison.point_gates && <ul>{Object.entries(comparison.point_gates).map(([policy, gates]) => <li key={policy}>{policy}: quality floors {gates.absolute_quality_floors_clear ? "pass" : "fail"}; non-inferiority {gates.noninferiority_clear_at_point_estimate ? "pass" : "fail"}; cost gates {gates.registered_cost_gates_clear_at_point_estimate ? "pass" : "fail"}; lowest qualifying cost {gates.lowest_cost_among_point_feasible ? "yes" : "no"}.</li>)}</ul>}
    {comparison.matched_outcome_assessment && <section aria-label="Uncertainty-aware matched outcome assessment">
      <h5>Matched outcome assessment</h5>
      <p>Frozen forecast check: {comparison.matched_outcome_assessment.prediction_assessment?.status ?? "no preregistered forecast"}; eligible for a decision update: {comparison.matched_outcome_assessment.prediction_check_eligible ? "yes" : "no"}. Frozen protocol integrity: {comparison.matched_outcome_assessment.frozen_trial_protocol_integrity ?? "not checked"}; all three configurations match the preregistration: {comparison.matched_outcome_assessment.policy_configurations_match_preregistration === undefined ? "not checked" : comparison.matched_outcome_assessment.policy_configurations_match_preregistration ? "yes" : "no"}; source bytes verified: {comparison.matched_outcome_assessment.source_bytes_verified ? "yes" : "no"}; complete task ledger: {comparison.matched_outcome_assessment.complete_task_ledger ? "yes" : "no"}; source-pinned cost breakdown complete: {comparison.matched_outcome_assessment.complete_attributable_cost_ledger === undefined ? "not checked" : comparison.matched_outcome_assessment.complete_attributable_cost_ledger ? "yes" : "no"}; preregistered block count complete: {comparison.matched_outcome_assessment.planned_matched_blocks_complete === undefined ? "not registered" : comparison.matched_outcome_assessment.planned_matched_blocks_complete ? "yes" : "no"}.</p>
      <details className="matched-outcome-uncertainty">
        <summary>Paired outcome intervals ({comparison.matched_outcome_assessment.uncertainty.block_count} blocks)</summary>
        <p>{comparison.matched_outcome_assessment.uncertainty.method}; {comparison.matched_outcome_assessment.uncertainty.resamples ?? "unknown number of"} resamples; seed {comparison.matched_outcome_assessment.uncertainty.seed ?? "not recorded"}. Cost changes are relative to the comparator named in each row; positive values mean the compared policy cost more.</p>
        <h6>Cost change against incumbent</h6>
        <ul>{Object.entries(comparison.matched_outcome_assessment.uncertainty.comparisons).map(([policy, result]) => <li key={`incumbent:${policy}`}>
          {policy}: {signedPct(result.relative_cost_change_pct_vs_incumbent)}; 95% interval {intervalPct(result.paired_block_bootstrap_95_pct)}; registered cost gate {result.registered_reduction_gate_clear === null ? "not evaluated" : result.registered_reduction_gate_clear ? "clear" : "blocked"}.
        </li>)}</ul>
        <h6>Pairwise policy cost change</h6>
        <ul>{Object.entries(comparison.matched_outcome_assessment.uncertainty.pairwise_cost_comparisons).map(([pair, result]) => <li key={pair}>
          {pair}: {signedPct(result.relative_cost_change_pct)}; 95% interval {intervalPct(result.paired_block_bootstrap_95_pct)}.
        </li>)}</ul>
        {comparison.matched_outcome_assessment.uncertainty.quality_rate_comparisons_vs_incumbent && <>
          <h6>Quality-rate difference against incumbent (percentage points)</h6>
          <ul>{Object.entries(comparison.matched_outcome_assessment.uncertainty.quality_rate_comparisons_vs_incumbent).map(([policy, result]) => <li key={`quality:${policy}`}>
            {policy}: acceptance 95% interval {intervalPp(result.acceptance_difference_95_pct_points)} ({result.acceptance_noninferiority_gate_clear === null ? "not evaluated" : result.acceptance_noninferiority_gate_clear ? "gate clear" : "gate blocked"}); deadline 95% interval {intervalPp(result.deadline_difference_95_pct_points)} ({result.deadline_noninferiority_gate_clear === null ? "not evaluated" : result.deadline_noninferiority_gate_clear ? "gate clear" : "gate blocked"}).
          </li>)}</ul>
        </>}
        {comparison.matched_outcome_assessment.uncertainty.verifier_audit && <section aria-label="Verifier audit uncertainty">
          <h6>Verifier audit (informational only)</h6>
          <p>Status: {comparison.matched_outcome_assessment.uncertainty.verifier_audit.status}; sampling design: {comparison.matched_outcome_assessment.uncertainty.verifier_audit.sampling_design || "unspecified"}; uncertainty method: {comparison.matched_outcome_assessment.uncertainty.verifier_audit.uncertainty_method}; bytes verified during analysis: {String(comparison.matched_outcome_assessment.uncertainty.verifier_audit.source_bytes_verified)}; current byte check: {comparison.matched_outcome_assessment.uncertainty.verifier_audit.current_source_bytes_verified === undefined ? "not rechecked" : String(comparison.matched_outcome_assessment.uncertainty.verifier_audit.current_source_bytes_verified)}. This report does not change decision gates or authorize production claims.</p>
          {comparison.matched_outcome_assessment.uncertainty.verifier_audit.quality_threshold_assessment && <>
            <p>Verifier quality bounds: {comparison.matched_outcome_assessment.uncertainty.verifier_audit.quality_threshold_assessment.status}; approval: {comparison.matched_outcome_assessment.uncertainty.verifier_audit.quality_threshold_assessment.approval_status}; current bytes verified: {comparison.matched_outcome_assessment.uncertainty.verifier_audit.quality_threshold_assessment.current_source_bytes_verified === undefined ? "not rechecked" : String(comparison.matched_outcome_assessment.uncertainty.verifier_audit.quality_threshold_assessment.current_source_bytes_verified)}; decision-gate effect: none. A passing descriptive interval remains advisory until independent operator approval.</p>
            {!!Object.keys(comparison.matched_outcome_assessment.uncertainty.verifier_audit.quality_threshold_assessment.policies).length && <ul>
              {Object.entries(comparison.matched_outcome_assessment.uncertainty.verifier_audit.quality_threshold_assessment.policies).map(([policy, metrics]) => <li key={`verifier-bound:${policy}`}>
                {policyNames[policy] ?? policy}: {Object.entries(metrics).map(([metric, check]) => `${metric} ${check.status} (95% upper ${check.upper_95_pct === null ? "not estimated" : `${check.upper_95_pct.toFixed(2)}%`} / registered limit ${check.registered_limit_pct.toFixed(2)}%)`).join("; ")}.
              </li>)}
            </ul>}
          </>}
          <ul>{Object.entries(comparison.matched_outcome_assessment.uncertainty.verifier_audit.policies).map(([policy, audit]) => <li key={`verifier:${policy}`}>
            {policyNames[policy] ?? policy}: {audit.blinded_audit_count}/{audit.audit_count} blinded audits ({audit.unblinded_audits_excluded} excluded); false-accept among verifier passes {audit.false_accept_rate_among_verifier_pass_pct ? `${signedPct(audit.false_accept_rate_among_verifier_pass_pct.estimate_pct)} [95% ${intervalPct(audit.false_accept_rate_among_verifier_pass_pct.interval_95_pct)}]` : "not estimated"}; false-reject among verifier failures {audit.false_reject_rate_among_verifier_fail_pct ? `${signedPct(audit.false_reject_rate_among_verifier_fail_pct.estimate_pct)} [95% ${intervalPct(audit.false_reject_rate_among_verifier_fail_pct.interval_95_pct)}]` : "not estimated"}.
          </li>)}</ul>
        </section>}
      </details>
      {comparison.matched_outcome_assessment.next_measurement && <p><strong>Next measurement ({comparison.matched_outcome_assessment.next_measurement.status}; {comparison.matched_outcome_assessment.next_measurement.action}):</strong> {comparison.matched_outcome_assessment.next_measurement.measurement}</p>}
    </section>}
  </section>;
}

function readSaved(storageKey: string): Trial {
  try {
    const saved = localStorage.getItem(storageKey);
    return saved ? { ...defaultTrial(), ...JSON.parse(saved), policies: { ...defaultTrial().policies, ...JSON.parse(saved).policies } } : defaultTrial();
  } catch { return defaultTrial(); }
}

export function CodingDecision({ draftScope, trialActionPermissions }: { draftScope: string; trialActionPermissions: TrialActionPermissions }) {
  const storageKey = storageKeyFor(draftScope);
  const [choice, setChoice] = useState(0);
  const [trial, setTrial] = useState<Trial>(() => readSaved(storageKey));
  const [saved, setSaved] = useState(false);
  const [remoteId, setRemoteId] = useState("");
  const [remoteMessage, setRemoteMessage] = useState("");
  const [operatorChoice, setOperatorChoice] = useState("defer");
  const [operatorRationale, setOperatorRationale] = useState("");
  const [outcomeStatus, setOutcomeStatus] = useState("not_run");
  const [outcomeResult, setOutcomeResult] = useState("not_measured");
  const [outcomeSummary, setOutcomeSummary] = useState("");
  const [outcomeMetricsJson, setOutcomeMetricsJson] = useState("");
  const [outcomeEvidenceReference, setOutcomeEvidenceReference] = useState("");
  const [outcomeEvidenceSha256, setOutcomeEvidenceSha256] = useState("");
  const [latestOutcomeComparison, setLatestOutcomeComparison] = useState<ReportedMetricComparison | null>(null);
  const [latestOutcomeEvidenceVerification, setLatestOutcomeEvidenceVerification] = useState<{ status: string; source_bytes_verified: boolean; metrics_reconciliation?: string } | null>(null);
  const [outcomeWasPreflight, setOutcomeWasPreflight] = useState(false);
  const [savedRecords, setSavedRecords] = useState<SavedDecisionRecord[]>([]);
  const [selectedReviewId, setSelectedReviewId] = useState("");
  const [reviewedRecord, setReviewedRecord] = useState<SavedDecisionRecord | null>(null);
  const [reviewedPacketBasis, setReviewedPacketBasis] = useState<{ sha256: string; cursor: number } | null>(null);
  const [reviewedPacketMappings, setReviewedPacketMappings] = useState<ReviewPacketOriginMapping[]>([]);
  const [reviewChoice, setReviewChoice] = useState("retain_incumbent");
  const [reviewRationale, setReviewRationale] = useState("");
  const [reviewMessage, setReviewMessage] = useState("Loading saved tenant records…");
  const [feedbackReport, setFeedbackReport] = useState<DecisionFeedbackReport | null>(null);
  const [feedbackReportMessage, setFeedbackReportMessage] = useState("Loading tenant feedback summary…");
  const [feedbackExportMessage, setFeedbackExportMessage] = useState("");
  const [feedbackExporting, setFeedbackExporting] = useState(false);
  const [savedFeedbackExportFile, setSavedFeedbackExportFile] = useState<File | null>(null);
  const [savedFeedbackProofFile, setSavedFeedbackProofFile] = useState<File | null>(null);
  const [savedFeedbackVerification, setSavedFeedbackVerification] = useState("");
  const [savedFeedbackVerifying, setSavedFeedbackVerifying] = useState(false);
  const [savedRetentionFiles, setSavedRetentionFiles] = useState<SavedRetentionFiles>({
    anchor: null, attestation: null, observation: null, providerReceipt: null,
    custodianKey: null, attestorKey: null, providerKey: null, previousAnchor: null,
    transition: null, previousCustodianKey: null, reviewerKey: null,
    custodianPin: "", latestAnchorPin: "", attestorPin: "", providerPin: "",
    previousCustodianPin: "", reviewerPin: "",
  });
  const [savedRetentionMessage, setSavedRetentionMessage] = useState("");
  const [savedRetentionVerifying, setSavedRetentionVerifying] = useState(false);
  const [calibrationArtifactMessage, setCalibrationArtifactMessage] = useState("");
  const policy = interventions[choice];
  const hasOutcomeEvidenceReference = Boolean(outcomeEvidenceReference.trim());
  const hasOutcomeEvidenceSha256 = Boolean(outcomeEvidenceSha256.trim());
  const outcomeEvidencePairValid = hasOutcomeEvidenceReference === hasOutcomeEvidenceSha256 &&
    (!hasOutcomeEvidenceSha256 || /^[0-9a-fA-F]{64}$/.test(outcomeEvidenceSha256.trim()));
  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify(trial)); setSaved(true); }
    catch { setSaved(false); }
  }, [trial, storageKey]);
  useEffect(() => {
    let active = true;
    readDecisionFeedbackReport().then(report => {
      if (!active) return;
      setFeedbackReport(report ?? null);
      setFeedbackReportMessage(report ? "Counts are scoped to the authenticated tenant." : "Workbench API unavailable; saved tenant feedback cannot be loaded.");
    }).catch(error => {
      if (!active) return;
      setFeedbackReportMessage(error instanceof Error ? error.message : "Unable to load tenant feedback.");
    });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    let active = true;
    listDecisionRecords().then(result => {
      if (!active) return;
      const records = result?.records ?? [];
      setSavedRecords(records);
      setSelectedReviewId(records[0]?.id ?? "");
      setReviewMessage(result ? `${records.length} recent records are scoped to the authenticated tenant.` : "Saved records are unavailable from the Workbench API.");
    }).catch(error => {
      if (!active) return;
      setReviewMessage(error instanceof Error ? error.message : "Unable to load saved records.");
    });
    return () => { active = false; };
  }, []);

  const rows = useMemo(() => Object.entries(trial.policies).map(([id, input]) => {
    const n = Object.fromEntries(measures.map(([key]) => [key, Number(input[key])])) as Record<Measure, number>;
    const complete = measures.every(([key]) => input[key] !== "");
    const valid = complete && measures.every(([key]) => Number.isFinite(n[key]) && n[key] >= 0 && (key === "spend" || Number.isInteger(n[key]))) && n.submitted > 0 && Math.max(n.accepted, n.onTime, n.human) <= n.submitted && n.both <= Math.min(n.accepted, n.onTime) && n.both >= n.accepted + n.onTime - n.submitted;
    return {
      id, input, n, valid,
      acceptanceRatePct: valid && Number(trial.eligibleTaskCount) > 0 ? n.accepted / Number(trial.eligibleTaskCount) * 100 : null,
      deadlineRatePct: valid && Number(trial.eligibleTaskCount) > 0 ? n.onTime / Number(trial.eligibleTaskCount) * 100 : null,
      cost: valid && n.both > 0 ? n.spend / n.both : null,
    };
  }), [trial.policies, trial.eligibleTaskCount]);
  const feasibilityFields = [trial.eligibleTaskCount, trial.minimumAcceptanceRatePct, trial.minimumDeadlineRatePct,
    trial.acceptanceNoninferiorityMarginPct, trial.deadlineNoninferiorityMarginPct,
    trial.minimumReductionPct];
  const eligibleCountValid = Number.isInteger(Number(trial.eligibleTaskCount)) && Number(trial.eligibleTaskCount) > 0;
  const blockPlanValid = Number.isInteger(Number(trial.plannedMatchedBlockCount)) && Number(trial.plannedMatchedBlockCount) >= 2 && Number(trial.plannedMatchedBlockCount) <= 1000;
  let policyConfigurations: Record<string, {source_reference: string; source_sha256: string; policy_id?: string; version?: string}> = {};
  try { policyConfigurations = JSON.parse(trial.policyConfigurationsJson); } catch { /* require a complete source map */ }
  const configArms = ["incumbent", "servingPlanner", "aetherstack"];
  const policyConfigurationSourcesValid = policyConfigurations && typeof policyConfigurations === "object" &&
    Object.keys(policyConfigurations).sort().join(",") === configArms.slice().sort().join(",") &&
    configArms.every(arm => typeof policyConfigurations[arm]?.source_reference === "string" && Boolean(policyConfigurations[arm].source_reference.trim()) && /^[a-fA-F0-9]{64}$/.test(policyConfigurations[arm]?.source_sha256 ?? ""));
  const policyMetadataPresent = policyConfigurationSourcesValid && configArms.every(arm =>
    typeof policyConfigurations[arm]?.policy_id === "string" && Boolean(policyConfigurations[arm].policy_id?.trim()) &&
    typeof policyConfigurations[arm]?.version === "string" && Boolean(policyConfigurations[arm].version?.trim()) &&
    !/[|\r\n]/.test(policyConfigurations[arm].policy_id ?? "") &&
    !/[|\r\n]/.test(policyConfigurations[arm].version ?? ""));
  const policyMetadataAbsent = policyConfigurationSourcesValid && configArms.every(arm =>
    policyConfigurations[arm]?.policy_id === undefined && policyConfigurations[arm]?.version === undefined);
  const policyConfigurationsValid = policyConfigurationSourcesValid && (policyMetadataPresent || policyMetadataAbsent);
  const verifierThresholdsBothBlank = trial.maximumFalseAcceptUpper95Pct === "" && trial.maximumFalseRejectUpper95Pct === "";
  const verifierThresholdsValid = verifierThresholdsBothBlank || [trial.maximumFalseAcceptUpper95Pct, trial.maximumFalseRejectUpper95Pct]
    .every(value => value !== "" && Number.isFinite(Number(value)) && Number(value) >= 0 && Number(value) <= 100);
  const verifierQualityThresholds = verifierThresholdsBothBlank ? null : {
    maximum_false_accept_upper_95_pct: Number(trial.maximumFalseAcceptUpper95Pct),
    maximum_false_reject_upper_95_pct: Number(trial.maximumFalseRejectUpper95Pct),
  };
  let lab09ScenarioConfiguration: Record<string, number> | null = null;
  let lab09ScenarioConfigurationValid = true;
  try { lab09ScenarioConfiguration = parseLab09ScenarioConfiguration(trial.lab09ScenarioConfigurationJson); }
  catch { lab09ScenarioConfigurationValid = false; }
  const preregistrationSchemaVersion = lab09ScenarioConfiguration ? 6 : 5;
  const submissionsFitEligible = eligibleCountValid && rows.every(row => row.n.submitted <= Number(trial.eligibleTaskCount));
  const gatesRegistered = eligibleCountValid &&
    feasibilityFields.slice(1).every(value => value !== "" && Number.isFinite(Number(value)) && Number(value) >= 0 && Number(value) <= 100);
  const ranked = gatesRegistered && submissionsFitEligible
    ? rows.filter(row => row.valid && row.cost !== null && row.acceptanceRatePct !== null && row.deadlineRatePct !== null &&
        row.acceptanceRatePct! >= Number(trial.minimumAcceptanceRatePct) &&
        row.deadlineRatePct! >= Number(trial.minimumDeadlineRatePct))
        .sort((a, b) => a.cost! - b.cost!)
    : [];

  function update(patch: Partial<Trial>) {
    setRemoteId(""); setRemoteMessage(""); setLatestOutcomeComparison(null); setLatestOutcomeEvidenceVerification(null);
    setOutcomeWasPreflight(false);
    const predictionChanged = ["workload", "acceptance", "deadline", "reversal", "predictedPolicy", "predictionRationale", "initialOperatorChoice",
      "frozenTrialProtocolSha256", "eligibleTaskCount", "minimumReductionPct", "minimumAcceptanceRatePct", "minimumDeadlineRatePct",
      "acceptanceNoninferiorityMarginPct", "deadlineNoninferiorityMarginPct", "maximumFalseAcceptUpper95Pct",
      "maximumFalseRejectUpper95Pct", "lab09ScenarioConfigurationJson", "bootstrapSeed", "plannedMatchedBlockCount", "policyConfigurationsJson"]
      .some(key => Object.hasOwn(patch, key));
    setTrial(current => ({ ...current, ...patch, ...(predictionChanged ? { preregistrationId: "" } : {}) }));
  }
  function updatePolicy(id: string, key: Measure, value: string) {
    setRemoteId(""); setRemoteMessage(""); setLatestOutcomeComparison(null); setLatestOutcomeEvidenceVerification(null); setOutcomeWasPreflight(false);
    setTrial(current => ({ ...current, policies: { ...current.policies, [id]: { ...current.policies[id], [key]: value } } }));
  }
  function clearOutcomePreview() {
    setRemoteMessage("");
    setLatestOutcomeComparison(null);
    setLatestOutcomeEvidenceVerification(null);
    setOutcomeWasPreflight(false);
  }
  async function saveToWorkbench() {
    setRemoteMessage("Saving decision record…");
    const ids = { incumbent: "incumbent", servingPlanner: "servingPlanner", aetherstack: "aetherstack" } as const;
    const policies = Object.fromEntries(Object.entries(ids).map(([id, source]) => {
      const values = trial.policies[source];
      return [id, {
        total_spend_usd: Number(values.spend), submitted: Number(values.submitted),
        accepted: Number(values.accepted), on_time: Number(values.onTime),
        accepted_on_time: Number(values.both), human_interventions: Number(values.human),
      }];
    }));
    let matchedBlocks: unknown[] = [];
    let taskRecords: unknown[] = [];
    try {
      matchedBlocks = trial.matchedBlocksJson.trim() ? JSON.parse(trial.matchedBlocksJson) : [];
      if (!Array.isArray(matchedBlocks)) throw Error("Matched block evidence must be a JSON array.");
      taskRecords = trial.taskRecordsJson.trim() ? JSON.parse(trial.taskRecordsJson) : [];
      if (!Array.isArray(taskRecords)) throw Error("Task records must be a JSON array.");
      if (!policyConfigurationsValid) throw Error("Provide all three policy configuration source references and SHA-256 hashes.");
    } catch {
      setRemoteMessage("Matched block evidence must be valid JSON with an array at the top level.");
      return;
    }
    try {
      const result = await createDecisionRecord({
        schema_version: 1, preregistration_id: trial.preregistrationId,
        evidence_status: trial.evidence, evidence_origin: trial.evidenceOrigin, workload: trial.workload,
        acceptance_rule: trial.acceptance, deadline_rule: trial.deadline,
        reversal_condition: trial.reversal, policies, matched_blocks: matchedBlocks,
        task_records: taskRecords,
        minimum_reduction_pct: trial.minimumReductionPct === "" ? null : Number(trial.minimumReductionPct),
        eligible_task_count: trial.eligibleTaskCount === "" ? null : Number(trial.eligibleTaskCount),
        minimum_acceptance_rate_pct: trial.minimumAcceptanceRatePct === "" ? null : Number(trial.minimumAcceptanceRatePct),
        minimum_deadline_rate_pct: trial.minimumDeadlineRatePct === "" ? null : Number(trial.minimumDeadlineRatePct),
        acceptance_noninferiority_margin_pct: trial.acceptanceNoninferiorityMarginPct === "" ? null : Number(trial.acceptanceNoninferiorityMarginPct),
        deadline_noninferiority_margin_pct: trial.deadlineNoninferiorityMarginPct === "" ? null : Number(trial.deadlineNoninferiorityMarginPct),
        verifier_quality_thresholds: verifierQualityThresholds,
        ...(lab09ScenarioConfiguration ? { lab09_scenario_configuration: lab09ScenarioConfiguration } : {}),
        bootstrap_seed: Number(trial.bootstrapSeed),
        planned_matched_block_count: Number(trial.plannedMatchedBlockCount),
        policy_configurations: policyConfigurations,
      });
      if (!result) { setRemoteMessage("Workbench API unavailable; this draft remains saved in this browser."); return; }
      setRemoteId(result.id);
      setSelectedReviewId(result.id);
      setSavedRecords(current => [{ ...result, workload: trial.workload, evidence_status: trial.evidence, evidence_origin: trial.evidenceOrigin }, ...current.filter(record => record.id !== result.id)].slice(0, 25));
      const savedForReview = await readDecisionRecord(result.id);
      if (savedForReview) setReviewedRecord(savedForReview);
      const feedbackSnapshot = await readDecisionFeedbackReport();
      if (feedbackSnapshot) {
        setFeedbackReport(feedbackSnapshot);
        setFeedbackReportMessage("Counts are scoped to the authenticated tenant.");
      }
      const comparisons = result.comparison?.uncertainty?.comparisons;
      const aetherstack = comparisons && typeof comparisons !== "string"
        ? comparisons.aetherstack
        : undefined;
      const interval = aetherstack?.paired_block_bootstrap_95_pct;
      const uncertaintyText = interval
        ? ` ${trial.evidence === "measured" ? "Measured" : "Modeled"} AetherStack paired 95% block-bootstrap interval: ${interval[0].toFixed(2)}% to ${interval[1].toFixed(2)}% versus incumbent.`
        : typeof comparisons === "string"
          ? " No uncertainty estimate: source-linked matched blocks were not supplied."
          : ` No interval reported; ${aetherstack?.undefined_resamples ?? 0} resamples had undefined denominators or the valid-sample threshold was not met.`;
      const audit = result.comparison?.task_audit;
      const auditText = audit?.task_count
        ? ` Stored ${audit.task_count} task records (${audit.by_policy.aetherstack.retries} AetherStack retries).`
        : " Per-task patch and review records were not supplied.";
      const source = result.comparison?.source_integrity;
      const sourceText = source
        ? ` Source check: ${source.status}; ${source.verified_count}/${source.reference_count} references verified, ${source.mismatch_count} mismatched, ${source.unverified_count} unverified.`
        : " Source check result unavailable.";
      const feasibility = result.comparison?.absolute_quality_feasibility?.aetherstack;
      const formatInterval = (interval?: number[] | null) =>
        interval ? `${interval[0].toFixed(1)}% to ${interval[1].toFixed(1)}%` : "not estimated";
      const qualityText = feasibility
        ? ` AetherStack rate feasibility: ${feasibility.status}; acceptance ${feasibility.acceptance_rate_pct?.toFixed(1)}% (95% interval ${formatInterval(feasibility.acceptance_95_pct)}); deadline ${feasibility.deadline_rate_pct?.toFixed(1)}% (95% interval ${formatInterval(feasibility.deadline_95_pct)}).`
        : " Quality feasibility result unavailable.";
      const decisionGate = result.comparison?.registered_decision_gates?.aetherstack;
      const decisionGateText = decisionGate?.clear
        ? " AetherStack clears the registered local decision gates."
        : ` The registered decision gate remains blocked or inconclusive.${decisionGate?.blockers?.length ? " " + decisionGate.blockers.join("; ") + "." : ""}`;
      const prediction = result.prediction_assessment;
      const predictionText = prediction
        ? ` Preregistered prediction: ${prediction.predicted_policy}; assessment ${prediction.status} (${prediction.comparison_basis}). Prediction check eligible: ${prediction.prediction_check_eligible ? "yes" : "no"}.`
          + Object.entries(prediction.competitor_checks).map(([name, check]) => {
            const interval = check.paired_block_bootstrap_95_pct;
            return ` ${name} versus prediction: paired 95% cost interval ${interval ? `${interval[0].toFixed(2)}% to ${interval[1].toFixed(2)}%` : "not estimated"}.`;
          }).join("")
        : " No preregistered prediction was linked to this result.";
      const nextMeasurement = result.comparison?.next_measurement;
      const nextMeasurementText = nextMeasurement
        ? ` Next measurement (${nextMeasurement.status}): ${nextMeasurement.measurement}`
        : "";
      setRemoteMessage(`Saved to the Workbench as ${result.id}.${uncertaintyText}${auditText}${sourceText}${qualityText}${decisionGateText}${predictionText}${nextMeasurementText}`);
    } catch (error) {
      setRemoteMessage(error instanceof Error ? error.message : "Unable to save to the Workbench API.");
    }
  }
  const canSave = Boolean(trial.workload.trim() && trial.acceptance.trim() && trial.deadline.trim() && trial.reversal.trim()) && gatesRegistered && submissionsFitEligible && rows.every(row => row.valid);
  const canRegisterPrediction = Boolean(trial.workload.trim() && trial.acceptance.trim() && trial.deadline.trim() && trial.reversal.trim() && trial.predictionRationale.trim() && trial.initialOperatorChoice) && gatesRegistered && blockPlanValid && policyConfigurationsValid && verifierThresholdsValid && lab09ScenarioConfigurationValid;
  async function registerPrediction() {
    if (!canRegisterPrediction) return;
    try {
      const result = await registerDecisionPrediction({
        schema_version: preregistrationSchemaVersion, workload: trial.workload, acceptance_rule: trial.acceptance,
        deadline_rule: trial.deadline, reversal_condition: trial.reversal,
        eligible_task_count: Number(trial.eligibleTaskCount),
        minimum_reduction_pct: Number(trial.minimumReductionPct),
        minimum_acceptance_rate_pct: Number(trial.minimumAcceptanceRatePct),
        minimum_deadline_rate_pct: Number(trial.minimumDeadlineRatePct),
        acceptance_noninferiority_margin_pct: Number(trial.acceptanceNoninferiorityMarginPct),
        deadline_noninferiority_margin_pct: Number(trial.deadlineNoninferiorityMarginPct),
        verifier_quality_thresholds: verifierQualityThresholds,
        ...(lab09ScenarioConfiguration ? { lab09_scenario_configuration: lab09ScenarioConfiguration } : {}),
        bootstrap_seed: Number(trial.bootstrapSeed),
        planned_matched_block_count: Number(trial.plannedMatchedBlockCount),
        policy_configurations: policyConfigurations,
        predicted_policy: trial.predictedPolicy, prediction_rationale: trial.predictionRationale,
        initial_operator_choice: trial.initialOperatorChoice,
        ...(trial.frozenTrialProtocolSha256.trim()
          ? { frozen_trial_protocol_sha256: trial.frozenTrialProtocolSha256.trim() }
          : {}),
      });
      if (!result) { setRemoteMessage("Workbench API unavailable; prediction was not registered."); return; }
      setTrial(current => ({ ...current, preregistrationId: result.id }));
      setRemoteMessage(`Prediction registered before result submission (${result.id}).${result.frozen_trial_protocol_reference ? ` Frozen trial protocol linked: ${result.frozen_trial_protocol_reference} (SHA-256 ${result.frozen_trial_protocol_sha256}).` : " No separate frozen trial protocol was linked."} Verifier quality thresholds: ${verifierQualityThresholds ? "registered, pending independent operator approval, advisory only" : "not registered"}. This does not verify data rights or authorize held-out execution. Enter outcomes and link them to this registration.`);
    } catch (error) {
      setRemoteMessage(error instanceof Error ? error.message : "Unable to register prediction.");
    }
  }
  function downloadPreregistration() {
    const payload = {
      schema_version: preregistrationSchemaVersion, workload: trial.workload, acceptance_rule: trial.acceptance,
      deadline_rule: trial.deadline, reversal_condition: trial.reversal,
      eligible_task_count: Number(trial.eligibleTaskCount),
      minimum_reduction_pct: Number(trial.minimumReductionPct),
      minimum_acceptance_rate_pct: Number(trial.minimumAcceptanceRatePct),
      minimum_deadline_rate_pct: Number(trial.minimumDeadlineRatePct),
      acceptance_noninferiority_margin_pct: Number(trial.acceptanceNoninferiorityMarginPct),
      deadline_noninferiority_margin_pct: Number(trial.deadlineNoninferiorityMarginPct),
      verifier_quality_thresholds: verifierQualityThresholds,
      ...(lab09ScenarioConfiguration ? { lab09_scenario_configuration: lab09ScenarioConfiguration } : {}),
      bootstrap_seed: Number(trial.bootstrapSeed),
      planned_matched_block_count: Number(trial.plannedMatchedBlockCount),
      policy_configurations: policyConfigurations,
      predicted_policy: trial.predictedPolicy, prediction_rationale: trial.predictionRationale,
      initial_operator_choice: trial.initialOperatorChoice,
      ...(trial.frozenTrialProtocolSha256.trim()
        ? { frozen_trial_protocol_sha256: trial.frozenTrialProtocolSha256.trim() }
        : {}),
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = url; link.download = "aetherstack-preregistration.json"; link.click(); URL.revokeObjectURL(url);
  }
  function outcomeFeedbackBody() {
    return {
      status: outcomeStatus, result: outcomeResult, summary: outcomeSummary,
      ...(outcomeEvidencePairValid && hasOutcomeEvidenceReference ? {
        evidence_reference: outcomeEvidenceReference.trim(),
        evidence_sha256: outcomeEvidenceSha256.trim(),
      } : {}),
      ...(outcomeMetricsJson.trim() ? {
        observed_eligible_task_count: Number(trial.eligibleTaskCount),
        observed_policy_metrics: JSON.parse(outcomeMetricsJson),
      } : {}),
    };
  }
  async function preflightOutcome() {
    if (!remoteId) return;
    try {
      setRemoteMessage("Preflighting outcome against the saved tenant record…");
      const result = await preflightDecisionOutcome(remoteId, outcomeFeedbackBody());
      if (!result) { setRemoteMessage("Workbench API unavailable; outcome preflight did not run."); return; }
      setLatestOutcomeComparison((result.details.reported_metric_comparison as ReportedMetricComparison | undefined) ?? null);
      setLatestOutcomeEvidenceVerification(
        (result.details.evidence_verification as { status: string; source_bytes_verified: boolean; metrics_reconciliation?: string } | undefined) ?? null,
      );
      setOutcomeWasPreflight(true);
      setRemoteMessage("Read-only preflight complete. No outcome or audit event was written.");
    } catch (error) {
      setRemoteMessage(error instanceof Error ? error.message : "Unable to preflight outcome.");
    }
  }
  async function saveFeedback(kind: "operator-decision" | "outcomes") {
    if (!remoteId) return;
    try {
      const body = kind === "operator-decision"
        ? { choice: operatorChoice, rationale: operatorRationale }
        : outcomeFeedbackBody();
      const event = await appendDecisionFeedback(remoteId, kind, body);
      setRemoteMessage(event ? `${kind === "operator-decision" ? "Operator decision" : "Outcome follow-up"} appended to the tenant audit trail for ${remoteId}.` : "Workbench API unavailable; feedback was not recorded.");
      if (event) {
        if (kind === "outcomes") {
          setLatestOutcomeComparison(event.details.reported_metric_comparison ?? null);
          setLatestOutcomeEvidenceVerification(event.details.evidence_verification ?? null);
          setOutcomeWasPreflight(false);
        }
        const updatedRecord = await readDecisionRecord(remoteId);
        if (updatedRecord) setReviewedRecord(updatedRecord);
        const report = await readDecisionFeedbackReport();
        if (report) { setFeedbackReport(report); setFeedbackReportMessage("Counts are scoped to the authenticated tenant."); }
      }
    } catch (error) {
      setRemoteMessage(error instanceof Error ? error.message : "Unable to save operator feedback.");
    }
  }
  async function openSavedRecord() {
    if (!selectedReviewId) return;
    setReviewMessage("Loading saved record and append-only feedback…");
    try {
      const record = await readDecisionRecord(selectedReviewId);
      setReviewedRecord(record ?? null);
      setReviewedPacketBasis(null);
      setReviewedPacketMappings([]);
      setReviewMessage(record ? "Saved record and tenant-scoped feedback loaded." : "Record not found in the authenticated tenant.");
    } catch (error) {
      setReviewMessage(error instanceof Error ? error.message : "Unable to open saved record.");
    }
  }
  async function downloadReviewPacket() {
    if (!reviewedRecord) return;
    setReviewedPacketBasis(null);
    setReviewedPacketMappings([]);
    try {
      const blob = await exportDecisionReviewPacket(reviewedRecord.id);
      const packet = JSON.parse(await blob.text()) as {
        review_basis_sha256?: string; review_basis_feedback_cursor?: number;
        evidence_origin_mappings_verified?: false; evidence_origin_mappings?: ReviewPacketOriginMapping[];
        interpretation_limits?: {
          record_independence_verified?: false; causal_interpretation?: false;
          policy_authorization_granted?: false; feedback_changes_saved_recommendation?: false;
        };
      };
      if (!packet.review_basis_sha256 || typeof packet.review_basis_feedback_cursor !== "number" ||
          packet.evidence_origin_mappings_verified !== false || !Array.isArray(packet.evidence_origin_mappings) ||
          packet.interpretation_limits?.record_independence_verified !== false ||
          packet.interpretation_limits?.causal_interpretation !== false ||
          packet.interpretation_limits?.policy_authorization_granted !== false ||
          packet.interpretation_limits?.feedback_changes_saved_recommendation !== false) {
        throw Error("Review packet is missing its valid cursor, provenance qualifications, or interpretation limits.");
      }
      setReviewedPacketBasis({ sha256: packet.review_basis_sha256, cursor: packet.review_basis_feedback_cursor });
      setReviewedPacketMappings(packet.evidence_origin_mappings);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `decision-review-${reviewedRecord.id}.json`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setReviewMessage("Tenant-scoped review packet downloaded. It is noncausal and nonauthorizing; verify its SHA-256 before sharing.");
    } catch (error) {
      setReviewMessage(error instanceof Error ? error.message : "Unable to export decision review packet.");
    }
  }
  async function downloadCalibrationArtifact() {
    try {
      const blob = await exportDecisionCalibrationArtifact();
      const artifact = JSON.parse(await blob.text()) as {
        artifact_type?: string; artifact_sha256?: string; authorization?: { held_out_execution_authorized?: boolean };
      };
      if (artifact.artifact_type !== "aetherstack.cohort_calibration" || !artifact.artifact_sha256 ||
          artifact.authorization?.held_out_execution_authorized !== false) {
        throw Error("Calibration export failed its basic version or authorization checks.");
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "aetherstack-cohort-calibration-v1.json";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setCalibrationArtifactMessage("Tenant-scoped calibration artifact downloaded. Verify its digest and denominators offline before sharing.");
    } catch (error) {
      setCalibrationArtifactMessage(error instanceof Error ? error.message : "Unable to export calibration artifact.");
    }
  }
  async function downloadFeedbackExportAndProof() {
    setFeedbackExporting(true);
    setFeedbackExportMessage("Preparing tenant feedback export and checking its audit proof…");
    try {
      const artifact = await exportDecisionFeedbackReport();
      if (artifact.schema !== "aetherstack.decision-feedback-export/1" ||
          !/^[0-9a-f]{64}$/.test(artifact.report_sha256) ||
          !/^[0-9a-f]{64}$/.test(artifact.artifact_sha256) || !artifact.audit_event ||
          artifact.audit_event.details.report_sha256 !== artifact.report_sha256) {
        throw Error("Feedback export is missing its tenant binding, digest, or audit event.");
      }
      const latest = await readDecisionFeedbackReport();
      const freshness = latest ?
        (stableJson(latest) === stableJson(artifact.report) ? "current" : "stale") : "not checked";
      const proof = await readDecisionFeedbackAuditProof(
        artifact.audit_event.audit_id, artifact.report_sha256,
      );
      if (proof.schema !== "aetherstack.decision-feedback-audit-proof/1" ||
          proof.tenant_id !== artifact.tenant_id || proof.report_sha256 !== artifact.report_sha256 ||
          proof.audit_event.event_hash !== artifact.audit_event.event_hash ||
          proof.audit_event.audit_id !== artifact.audit_event.audit_id ||
          proof.predecessor.audit_id !== proof.audit_event.audit_id - 1 ||
          proof.predecessor.event_hash !== proof.audit_event.previous_hash ||
          proof.current_chain_head.audit_id < proof.audit_event.audit_id ||
          proof.local_chain_verified !== true || proof.issuer_authenticated !== false ||
          proof.independently_anchored !== false || proof.anti_rollback_protection !== false) {
        throw Error("Feedback export audit proof did not match its tenant, report, predecessor, and chain-head references.");
      }
      downloadJsonArtifact(artifact, "aetherstack-decision-feedback-v1.json");
      downloadJsonArtifact(proof, "aetherstack-decision-feedback-audit-proof-v1.json");
      setFeedbackExportMessage(
        `Tenant report and audit proof downloaded. Report freshness: ${freshness}. The API reported its local audit chain verified at proof retrieval; issuer authentication and independent anti-rollback remain unavailable. Rights and held-out authorization remain closed.`,
      );
    } catch (error) {
      setFeedbackExportMessage(error instanceof Error ? error.message : "Unable to download tenant feedback export and proof.");
    } finally {
      setFeedbackExporting(false);
    }
  }
  async function verifySavedFeedbackFiles() {
    if (!savedFeedbackExportFile || !savedFeedbackProofFile) return;
    setSavedFeedbackVerifying(true);
    setSavedFeedbackVerification("Checking saved report and audit proof…");
    try {
      let latest: DecisionFeedbackReport | undefined;
      try { latest = (await readDecisionFeedbackReport()) ?? undefined; } catch { /* Offline verification remains useful. */ }
      const result = await verifySavedFeedbackExport(
        await savedFeedbackExportFile.text(), await savedFeedbackProofFile.text(), latest,
      );
      const freshness = result.freshness === "not_checked" ? "not checked" : result.freshness;
      setSavedFeedbackVerification(
        `Saved files verified; freshness ${freshness}. File digests and cross-file audit references are consistent. This does not authenticate the issuer or prevent rollback; the proof only reports local-chain verification at creation.`,
      );
    } catch (error) {
      setSavedFeedbackVerification(`Unverified: ${error instanceof Error ? error.message : "Saved files could not be verified."}`);
    } finally { setSavedFeedbackVerifying(false); }
  }
  async function verifySavedRetentionFiles() {
    const files = savedRetentionFiles;
    if (!files.anchor || !files.attestation || !files.observation || !files.providerReceipt ||
        !files.custodianKey || !files.attestorKey || !files.providerKey ||
        !files.custodianPin.trim() || !files.latestAnchorPin.trim() || !files.attestorPin.trim() || !files.providerPin.trim()) return;
    setSavedRetentionVerifying(true);
    setSavedRetentionMessage("Verifying signed anchor and retention evidence…");
    try {
      const result = await verifySavedFeedbackRetention({
        anchorText: await files.anchor.text(), retentionAttestationText: await files.attestation.text(),
        providerObservationText: await files.observation.text(), providerReceiptBytes: new Uint8Array(await files.providerReceipt.arrayBuffer()),
        custodianPublicKeyPem: await files.custodianKey.text(), expectedCustodianPemSha256: files.custodianPin.trim(),
        expectedLatestAnchorSha256: files.latestAnchorPin.trim(), attestorPublicKeyPem: await files.attestorKey.text(),
        expectedAttestorPemSha256: files.attestorPin.trim(), providerPublicKeyPem: await files.providerKey.text(),
        expectedProviderPemSha256: files.providerPin.trim(),
        previousAnchorText: files.previousAnchor ? await files.previousAnchor.text() : undefined,
        keyTransitionText: files.transition ? await files.transition.text() : undefined,
        previousCustodianPublicKeyPem: files.previousCustodianKey ? await files.previousCustodianKey.text() : undefined,
        expectedPreviousCustodianPemSha256: files.previousCustodianPin.trim() || undefined,
        reviewerPublicKeyPem: files.reviewerKey ? await files.reviewerKey.text() : undefined,
        expectedReviewerPemSha256: files.reviewerPin.trim() || undefined,
      });
      setSavedRetentionMessage(
        `Signatures and file bindings verified for anchor sequence ${result.sequence} (${result.anchorSha256})${result.keyTransitionVerified ? "; custodian key transition verified" : ""}. Provider identity, native receipt authenticity, independent storage durability, key custody, and production authorization remain unverified. The latest-anchor comparison only checks rollback against an independently retained pin if you obtained it independently.`,
      );
    } catch (error) {
      setSavedRetentionMessage(`Unverified: ${error instanceof Error ? error.message : "Saved retention evidence could not be verified."}`);
    } finally { setSavedRetentionVerifying(false); }
  }
  async function recordPacketReviewDecision() {
    if (!reviewedRecord || !reviewedPacketBasis || !reviewRationale.trim()) return;
    const predicted = reviewedRecord.prediction_assessment?.predicted_policy;
    const choicePolicy = {
      adopt_aetherstack: "aetherstack",
      adopt_serving_planner: "servingPlanner",
      retain_incumbent: "incumbent",
    }[reviewChoice as "adopt_aetherstack" | "adopt_serving_planner" | "retain_incumbent"];
    const effect = reviewChoice === "defer" ? "deferred" : !predicted
      ? "no_registered_recommendation"
      : choicePolicy === predicted ? "retained_recommendation" : "changed_recommendation";
    try {
      const event = await appendDecisionFeedback(reviewedRecord.id, "operator-decision", {
        choice: reviewChoice,
        rationale: reviewRationale.trim(),
        reviewed_packet_basis_sha256: reviewedPacketBasis.sha256,
        review_basis_feedback_cursor: reviewedPacketBasis.cursor,
        recommendation_effect: effect,
      });
      if (!event) throw Error("Decision record is not available in the authenticated tenant.");
      setReviewRationale("");
      setReviewedPacketBasis(null);
      setReviewedPacketMappings([]);
      setReviewMessage(`Packet review recorded as ${effect.replaceAll("_", " ")}; the choice is audit history, not authorization.`);
      const refreshed = await readDecisionRecord(reviewedRecord.id);
      if (refreshed) setReviewedRecord(refreshed);
      const report = await readDecisionFeedbackReport();
      if (report) setFeedbackReport(report);
    } catch (error) {
      setReviewMessage(error instanceof Error ? error.message : "Unable to record the packet review decision.");
    }
  }
  function download() {
    try {
      if (!canSave) throw Error("Complete the trial definition and all policy totals first.");
      const matchedBlocks = trial.matchedBlocksJson.trim() ? JSON.parse(trial.matchedBlocksJson) : [];
      const taskRecords = trial.taskRecordsJson.trim() ? JSON.parse(trial.taskRecordsJson) : [];
      if (!Array.isArray(matchedBlocks) || !Array.isArray(taskRecords)) throw Error("Evidence entries must be JSON arrays.");
      const policies = Object.fromEntries(rows.map(({ id, n }) => [id, {
        total_spend_usd: n.spend, submitted: n.submitted, accepted: n.accepted,
        on_time: n.onTime, accepted_on_time: n.both, human_interventions: n.human,
      }]));
      const payload = {
        schema_version: 1,
        preregistration_id: trial.preregistrationId || null,
        evidence_status: trial.evidence,
        evidence_origin: trial.evidenceOrigin,
        workload: trial.workload,
        acceptance_rule: trial.acceptance,
        deadline_rule: trial.deadline,
        reversal_condition: trial.reversal,
        minimum_reduction_pct: trial.minimumReductionPct === "" ? null : Number(trial.minimumReductionPct),
        eligible_task_count: trial.eligibleTaskCount === "" ? null : Number(trial.eligibleTaskCount),
        minimum_acceptance_rate_pct: trial.minimumAcceptanceRatePct === "" ? null : Number(trial.minimumAcceptanceRatePct),
        minimum_deadline_rate_pct: trial.minimumDeadlineRatePct === "" ? null : Number(trial.minimumDeadlineRatePct),
        acceptance_noninferiority_margin_pct: trial.acceptanceNoninferiorityMarginPct === "" ? null : Number(trial.acceptanceNoninferiorityMarginPct),
        deadline_noninferiority_margin_pct: trial.deadlineNoninferiorityMarginPct === "" ? null : Number(trial.deadlineNoninferiorityMarginPct),
        bootstrap_seed: Number(trial.bootstrapSeed),
        planned_matched_block_count: Number(trial.plannedMatchedBlockCount),
        policy_configurations: policyConfigurations,
        policies,
        matched_blocks: matchedBlocks,
        task_records: taskRecords,
      };
      const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }));
      const link = document.createElement("a"); link.href = url; link.download = "aetherstack-matched-policy-decision.json"; link.click(); URL.revokeObjectURL(url);
    } catch (error) {
      setRemoteMessage(error instanceof Error ? error.message : "Unable to export this decision record.");
    }
  }

  return <>
    <section>
      <h2>Design a policy comparison</h2>
      <p>The north-star outcome is the lowest attributable cost per acceptable patch delivered by its deadline. Freeze the workload and rules before comparing policies.</p>
      <label>Candidate intervention <select value={choice} onChange={e => setChoice(Number(e.target.value))}>{interventions.map((item, i) => <option value={i} key={item.name}>{item.name}</option>)}</select></label>
      <h3>{policy.method}</h3><p>{policy.evidence}</p><a href={href("/lab?id=" + policy.lab)}>Explore the underlying mechanism in {policy.lab}</a>
      <details><summary>What would prove or kill the prediction?</summary><ol>
        <li>Freeze the incumbent rule, serving planner, workload, acceptance criteria, deadline and minimum worthwhile gain.</li>
        <li>Record the predicted winner, uncertainty and reversal condition before inspecting held-out outcomes.</li>
        <li>Compare matched policies; count rejected, late and abandoned tasks, retries, attributable costs and human review acceptance.</li>
        <li>Advance only when the preregistered gate clears and changes an operator decision. Otherwise keep the incumbent and collect the smallest useful next measurement.</li>
      </ol></details>
    </section>
    <section aria-label="Matched three-policy decision record">
      <h2>Matched policy decision record</h2>
      <p aria-label="Trial feedback permissions">
        Decision-owner action: {trialActionPermissions.can_record_operator_decision ? "available" : "requires aetherstack:trial:decision-owner"}; outcome review: {trialActionPermissions.can_report_outcomes ? "available" : "requires aetherstack:trial:outcome-reviewer"}.
      </p>
      <p>Register the predicted policy and reversal rule before submitting outcome totals. Then enter the same eligible task cohort, deadline, acceptance definition and accounting window for all three policies. This draft is saved in this browser; export JSON to preserve or share the record.</p>
      <p role="status">{saved ? "Draft saved in this browser." : "Browser storage unavailable; export the record to keep it."}</p>
      <div className="grid">
        <label>Workload / cohort<input value={trial.workload} onChange={e => update({ workload: e.target.value })} placeholder="Repository, task set, time window" /></label>
        <label>Acceptance rule<input value={trial.acceptance} onChange={e => update({ acceptance: e.target.value })} placeholder="Tests plus human review criteria" /></label>
        <label>Deadline rule<input value={trial.deadline} onChange={e => update({ deadline: e.target.value })} placeholder="Per-task cutoff and clock start" /></label>
        <label>Predeclared reversal condition<input value={trial.reversal} onChange={e => update({ reversal: e.target.value })} placeholder="Evidence that would change the recommendation" /></label>
        <label>Predicted policy<select value={trial.predictedPolicy} onChange={e => update({ predictedPolicy: e.target.value as Trial["predictedPolicy"] })}><option value="defer">Defer / gather evidence</option><option value="incumbent">Operator incumbent</option><option value="servingPlanner">Serving planner</option><option value="aetherstack">AetherStack</option></select></label>
        <label>Initial operator plan before seeing held-out results<select value={trial.initialOperatorChoice} onChange={e => update({ initialOperatorChoice: e.target.value as Trial["initialOperatorChoice"] })}><option value="">Choose initial plan</option><option value="retain_incumbent">Retain incumbent</option><option value="adopt_serving_planner">Adopt serving planner</option><option value="adopt_aetherstack">Adopt AetherStack</option><option value="defer">Defer / gather evidence</option></select></label>
        <label>Why this policy is predicted<textarea value={trial.predictionRationale} onChange={e => update({ predictionRationale: e.target.value })} maxLength={4000} /></label>
        <label>Frozen trial protocol SHA-256 (optional)<input aria-label="Frozen trial protocol SHA-256 (optional)" value={trial.frozenTrialProtocolSha256} onChange={e => update({ frozenTrialProtocolSha256: e.target.value })} maxLength={64} placeholder="Freeze a completed protocol first" /></label>
      </div>
      <p>When supplied, the Workbench verifies the source-pinned frozen protocol under its configured registration root and links its content hash to this preregistration. This does not establish data rights or authorize held-out access.</p>
      <div className="grid" aria-label="Registered quality and deadline feasibility gates">
        <label>Eligible tasks in frozen cohort<input aria-label="Eligible tasks in frozen cohort" type="number" min="1" step="1" value={trial.eligibleTaskCount} onChange={e => update({ eligibleTaskCount: e.target.value })} /></label>
      <label>Planned independent matched blocks<input aria-label="Planned independent matched blocks" type="number" min="2" max="1000" step="1" value={trial.plannedMatchedBlockCount} onChange={e => update({ plannedMatchedBlockCount: e.target.value })} /></label>
      <label>Lab 09 scenario configuration JSON (explicit choices; required for v6)<textarea rows={5} value={trial.lab09ScenarioConfigurationJson} onChange={e => update({ lab09ScenarioConfigurationJson: e.target.value })} placeholder='{"interactive_batch_size": <chosen integer>, "large_model_single_sample_success_pct": <chosen percent>, "compact_model_single_sample_success_pct": <chosen percent>, "compact_attempt_cost_ratio": <chosen ratio>, "test_time_samples": <chosen integer>, "verifier_noise_penalty_pct": <chosen percent>}' /></label>
      <p>Leave this empty for a general v5 preregistration. Supplying all six selected values produces preregistration v6 and binds the exact canonical JSON into the frozen protocol. The scenario defaults are illustrative and are never copied into this field automatically.</p>
      <label>Three-arm policy configuration sources JSON<textarea rows={5} value={trial.policyConfigurationsJson} onChange={e => update({ policyConfigurationsJson: e.target.value })} placeholder='{"incumbent":{"source_reference":"data/evidence/incumbent.json","source_sha256":"64 hex characters","policy_id":"incumbent-policy","version":"v1"},"servingPlanner":{"source_reference":"data/evidence/serving-planner.json","source_sha256":"64 hex characters","policy_id":"planner-policy","version":"v2"},"aetherstack":{"source_reference":"data/evidence/aetherstack.json","source_sha256":"64 hex characters","policy_id":"aetherstack-policy","version":"v1"}}' /></label>
      <p>Pin the exact model, harness, and policy configuration bytes for each arm. References must resolve to locally verifiable evidence files.</p>
        <label>Minimum patch acceptance rate (%)<input aria-label="Minimum patch acceptance rate (%)" type="number" min="0" max="100" step="any" value={trial.minimumAcceptanceRatePct} onChange={e => update({ minimumAcceptanceRatePct: e.target.value })} /></label>
        <label>Minimum deadline attainment rate (%)<input aria-label="Minimum deadline attainment rate (%)" type="number" min="0" max="100" step="any" value={trial.minimumDeadlineRatePct} onChange={e => update({ minimumDeadlineRatePct: e.target.value })} /></label>
        <label>Maximum acceptance decline vs incumbent (percentage points)<input aria-label="Maximum acceptance decline vs incumbent (percentage points)" type="number" min="0" max="100" step="any" value={trial.acceptanceNoninferiorityMarginPct} onChange={e => update({ acceptanceNoninferiorityMarginPct: e.target.value })} /></label>
        <label>Maximum deadline decline vs incumbent (percentage points)<input aria-label="Maximum deadline decline vs incumbent (percentage points)" type="number" min="0" max="100" step="any" value={trial.deadlineNoninferiorityMarginPct} onChange={e => update({ deadlineNoninferiorityMarginPct: e.target.value })} /></label>
        <label>Maximum verifier false-accept upper 95% (%)<input aria-label="Maximum verifier false-accept upper 95% (%)" type="number" min="0" max="100" step="any" value={trial.maximumFalseAcceptUpper95Pct} onChange={e => update({ maximumFalseAcceptUpper95Pct: e.target.value })} /></label>
        <label>Maximum verifier false-reject upper 95% (%)<input aria-label="Maximum verifier false-reject upper 95% (%)" type="number" min="0" max="100" step="any" value={trial.maximumFalseRejectUpper95Pct} onChange={e => update({ maximumFalseRejectUpper95Pct: e.target.value })} /></label>
      </div>
      <p>Set the eligible cohort size, four quality and deadline gates, and a minimum worthwhile cost reduction before export or save. Minimum rates are absolute floors; decline margins are evaluated against the incumbent with paired block uncertainty.</p>
      <p>Verifier upper-95% bounds are optional preregistered advisory thresholds. Enter both or leave both blank. Registered thresholds remain pending independent operator approval and never clear a decision or production gate.</p>
      <label>Minimum worthwhile cost reduction (%)<input aria-label="Minimum worthwhile cost reduction (%)" type="number" min="0" max="100" step="any" value={trial.minimumReductionPct} onChange={e => update({ minimumReductionPct: e.target.value })} /></label>
      <button type="button" onClick={() => void registerPrediction()} disabled={!canRegisterPrediction || Boolean(trial.preregistrationId)}>{trial.preregistrationId ? "Prediction registered" : "Register prediction before outcomes"}</button>
      <button type="button" onClick={downloadPreregistration} disabled={!canRegisterPrediction}>Export preregistration JSON</button>
      {trial.preregistrationId && <p>Preregistration ID: {trial.preregistrationId}. Changing the workload, rules, predicted policy, or gates requires a new registration.</p>}
      <fieldset disabled={!trial.preregistrationId}>
        <legend>Outcome data (unlocks after preregistration)</legend>
      <label>Evidence status <select value={trial.evidence} onChange={e => update({ evidence: e.target.value as Trial["evidence"] })}><option value="measured">Measured outcomes</option><option value="modeled">Modeled estimates</option><option value="synthetic">Synthetic mechanics only</option></select></label>
      <label>Evidence origin (self-declared) <select aria-label="Evidence origin (self-declared)" value={trial.evidenceOrigin} onChange={e => update({ evidenceOrigin: e.target.value as Trial["evidenceOrigin"] })}><option value="unclassified">Unclassified</option><option value="synthetic">Synthetic mechanics/test data</option><option value="public">Public-source evidence</option><option value="operator_supplied">Operator-supplied evidence</option></select></label>
      <p>Origin labels only separate report populations; they are not verified. Operator-supplied evidence remains subject to the separate data-rights and held-out gates.</p>
      <details>
        <summary>Add source-linked matched blocks for uncertainty</summary>
        <p>Paste a JSON array of paired blocks. Each block needs a unique block_id, source_reference, source_sha256, and the same three policy outcome objects used below. Block outcomes must sum to the aggregate totals. The API resamples whole blocks 10,000 times; zero-qualifier resamples are reported as undefined. Local files are re-hashed under the public evidence roots and, for an authenticated caller, only that caller's private evidence directory. In Private evidence, copy a source reference and hash to attach uploaded bytes. Remote references are not fetched; other tenants' private paths are disallowed.</p>
        <label>Paired bootstrap seed<input type="number" min="0" max="4294967295" step="1" value={trial.bootstrapSeed} onChange={e => update({ bootstrapSeed: e.target.value })} /></label>
        <label>Matched block evidence JSON<textarea rows={8} value={trial.matchedBlocksJson} onChange={e => update({ matchedBlocksJson: e.target.value })} placeholder='[{"block_id":"week-1","source_reference":"evidence/block.json","source_sha256":"64 hex characters","policies":{"incumbent":{"total_spend_usd":0,"submitted":1,"accepted":0,"on_time":0,"accepted_on_time":0,"human_interventions":0},"servingPlanner":{},"aetherstack":{}}}]' /></label>
        <label>Per-task attempt, cost, patch and review ledger JSON<textarea rows={8} value={trial.taskRecordsJson} onChange={e => update({ taskRecordsJson: e.target.value })} placeholder='[{"task_id":"task-1","block_id":"week-1","task_reference":"tasks/task-1.json","task_sha256":"64 hex characters","policies":{"incumbent":{"submitted":true,"accepted":true,"on_time":true,"review_required":true,"human_interventions":0,"attempts":[{"attempt_number":1,"spend_usd":1,"cost_breakdown":{"model_inference_usd":0.7,"tool_execution_usd":0.1,"evaluation_usd":0.05,"human_review_usd":0.1,"infrastructure_usd":0.05,"other_usd":0.0},"cost_source_reference":"costs/attempt-cost-manifest.json","cost_source_sha256":"64 hex characters","automated_checks":"passed","human_review":"accepted","patch_reference":"patches/task-1.diff","patch_sha256":"64 hex characters","review_reference":"reviews/task-1.json","review_sha256":"64 hex characters"}]},"servingPlanner":{},"aetherstack":{}}}]' /></label>
        <p>Every attempt's six cost components must sum to its spend and match a unique task, policy, and attempt entry in the source-hashed cost manifest. The manifest follows the pinned attempt-cost-evidence schema. Forecast checks stay ineligible when any attempt is missing or conflicts with that evidence.</p>
      </details>
      <div className="grid">{Object.entries(policyNames).map(([id, name]) => { const row = rows.find(item => item.id === id); return <fieldset key={id}><legend>{name}</legend>{measures.map(([key, title]) => <label className="cohort-field" key={key}>{title}<input aria-label={`${name}: ${title}`} type="number" min={key === "submitted" ? 1 : 0} step={key === "spend" ? "any" : 1} value={trial.policies[id][key]} onChange={e => updatePolicy(id, key, e.target.value)} /></label>)}<p>{!row?.valid ? "Enter valid cohort totals." : row.cost === null ? "Undefined cost per qualifying task: zero accepted, on-time tasks." : <><strong>{money.format(row.cost)} per accepted, on-time task</strong><br />Acceptance {row.acceptanceRatePct?.toFixed(1)}%; deadline attainment {row.deadlineRatePct?.toFixed(1)}%.</>}</p></fieldset>; })}</div>
      {ranked.length > 0 ? <p aria-live="polite"><strong>Lowest point cost among policies meeting the registered rate floors: {policyNames[ranked[0].id]} ({money.format(ranked[0].cost!)} per accepted, on-time task).</strong> {trial.evidence === "measured" ? "This descriptive ranking does not clear uncertainty, non-inferiority, source, or minimum-cost gates; submit matched blocks before changing policy." : "This is a modeled ranking, not measured evidence."}</p> : !gatesRegistered ? <p aria-live="polite">Register the eligible cohort, acceptance, deadline, non-inferiority, and minimum-cost gates before ranking policies.</p> : !submissionsFitEligible ? <p aria-live="polite">Eligible task count must be at least every policy's submitted task count.</p> : <p aria-live="polite">No policy meets both registered rate floors with a defined cost per accepted, on-time task.</p>}
      </fieldset>
      <button type="button" onClick={download} disabled={!canSave || !trial.preregistrationId}>Export decision record (JSON)</button>
      <button type="button" onClick={saveToWorkbench} disabled={!canSave || !trial.preregistrationId}>Save durable record to Workbench</button>
      <p role="status">{remoteMessage}{remoteId && <> <a href={href(`/api/v1/decision-records/${remoteId}`)}>Open saved API record</a></>}</p>
      <details open><summary>Tenant feedback summary</summary>
        <p>{feedbackReportMessage} Counts show recorded choices and reports, not a validation or causal estimate. Only eligible forecasts are counted as followed or rejected; ineligible forecasts are tracked separately. Initial plans and final choices are operator-reported. A policy prediction stays unresolved when the paired 95% cost interval overlaps zero; a defer prediction is checked against the complete registered decision gates.</p>
        {feedbackReport && <>
          <p>{feedbackReport.decision_record_count} records · {feedbackReport.operator_decision_count} operator choices · {feedbackReport.reported_outcome_count} reported outcomes</p>
          <p>Across workloads, provider-review follow-ups (descriptive, not causal): {feedbackReport.package_review_choice_measurements.first_follow_up} first; {feedbackReport.package_review_choice_measurements.changed} changed; {feedbackReport.package_review_choice_measurements.retained} retained; {feedbackReport.package_review_choice_measurements.deferred_follow_up} deferred; {feedbackReport.package_review_choice_measurements.missing_baseline} missing a preregistered baseline; {feedbackReport.package_review_choice_measurements.repeated_follow_up} repeated. Current package statuses: {Object.entries(feedbackReport.reviewed_provider_review_bundle_current_status_counts).map(([status, count]) => `${status} ${count}`).join(", ") || "none"}.</p>
          <button type="button" onClick={() => void downloadFeedbackExportAndProof()} disabled={feedbackExporting}>
            {feedbackExporting ? "Preparing tenant report and audit proof…" : "Download tenant feedback report and audit proof"}
          </button>
          {feedbackExportMessage && <p role="status">{feedbackExportMessage}</p>}
          <div aria-label="Verify saved tenant feedback files">
            <label>Saved tenant feedback report JSON<input type="file" accept="application/json,.json" onChange={event => { setSavedFeedbackExportFile(event.target.files?.[0] ?? null); setSavedFeedbackVerification(""); }} /></label>
            <label>Saved audit proof JSON<input type="file" accept="application/json,.json" onChange={event => { setSavedFeedbackProofFile(event.target.files?.[0] ?? null); setSavedFeedbackVerification(""); }} /></label>
            <button type="button" onClick={() => void verifySavedFeedbackFiles()} disabled={!savedFeedbackExportFile || !savedFeedbackProofFile || savedFeedbackVerifying}>
              {savedFeedbackVerifying ? "Verifying saved files…" : "Verify saved report and audit proof"}
            </button>
            {savedFeedbackVerification && <p role="status">{savedFeedbackVerification}</p>}
          </div>
          <details>
            <summary>Verify detached audit anchor and retention evidence</summary>
            <p>Supply the PEM public keys and their independently conveyed file SHA-256 pins, plus an independently retained latest anchor digest. For sequence 2 or later, include the preceding anchor.</p>
            <div className="grid" aria-label="Saved feedback retention verification inputs">
              <label>Feedback audit anchor JSON<input type="file" accept="application/json,.json" onChange={e => setSavedRetentionFiles(v => ({ ...v, anchor: e.target.files?.[0] ?? null }))} /></label>
              <label>Prior feedback anchor JSON (sequence 2+)<input type="file" accept="application/json,.json" onChange={e => setSavedRetentionFiles(v => ({ ...v, previousAnchor: e.target.files?.[0] ?? null }))} /></label>
              <label>Custodian key-transition receipt JSON (key change only)<input type="file" accept="application/json,.json" onChange={e => setSavedRetentionFiles(v => ({ ...v, transition: e.target.files?.[0] ?? null }))} /></label>
              <label>Previous custodian public key PEM (key change only)<input type="file" accept=".pem,.pub,text/plain" onChange={e => setSavedRetentionFiles(v => ({ ...v, previousCustodianKey: e.target.files?.[0] ?? null }))} /></label>
              <label>Previous custodian PEM SHA-256<input value={savedRetentionFiles.previousCustodianPin} onChange={e => setSavedRetentionFiles(v => ({ ...v, previousCustodianPin: e.target.value }))} /></label>
              <label>Transition reviewer public key PEM<input type="file" accept=".pem,.pub,text/plain" onChange={e => setSavedRetentionFiles(v => ({ ...v, reviewerKey: e.target.files?.[0] ?? null }))} /></label>
              <label>Reviewer PEM SHA-256<input value={savedRetentionFiles.reviewerPin} onChange={e => setSavedRetentionFiles(v => ({ ...v, reviewerPin: e.target.value }))} /></label>
              <label>Retention attestation JSON<input type="file" accept="application/json,.json" onChange={e => setSavedRetentionFiles(v => ({ ...v, attestation: e.target.files?.[0] ?? null }))} /></label>
              <label>Provider readback observation JSON<input type="file" accept="application/json,.json" onChange={e => setSavedRetentionFiles(v => ({ ...v, observation: e.target.files?.[0] ?? null }))} /></label>
              <label>Provider receipt evidence file<input type="file" onChange={e => setSavedRetentionFiles(v => ({ ...v, providerReceipt: e.target.files?.[0] ?? null }))} /></label>
              <label>Anchor custodian public key PEM<input type="file" accept=".pem,.pub,text/plain" onChange={e => setSavedRetentionFiles(v => ({ ...v, custodianKey: e.target.files?.[0] ?? null }))} /></label>
              <label>Anchor custodian PEM SHA-256<input value={savedRetentionFiles.custodianPin} onChange={e => setSavedRetentionFiles(v => ({ ...v, custodianPin: e.target.value }))} /></label>
              <label>Expected latest anchor SHA-256<input value={savedRetentionFiles.latestAnchorPin} onChange={e => setSavedRetentionFiles(v => ({ ...v, latestAnchorPin: e.target.value }))} /></label>
              <label>Retention attestor public key PEM<input type="file" accept=".pem,.pub,text/plain" onChange={e => setSavedRetentionFiles(v => ({ ...v, attestorKey: e.target.files?.[0] ?? null }))} /></label>
              <label>Attestor PEM SHA-256<input value={savedRetentionFiles.attestorPin} onChange={e => setSavedRetentionFiles(v => ({ ...v, attestorPin: e.target.value }))} /></label>
              <label>Provider public key PEM<input type="file" accept=".pem,.pub,text/plain" onChange={e => setSavedRetentionFiles(v => ({ ...v, providerKey: e.target.files?.[0] ?? null }))} /></label>
              <label>Provider PEM SHA-256<input value={savedRetentionFiles.providerPin} onChange={e => setSavedRetentionFiles(v => ({ ...v, providerPin: e.target.value }))} /></label>
            </div>
            <button type="button" onClick={() => void verifySavedRetentionFiles()} disabled={savedRetentionVerifying ||
              !savedRetentionFiles.anchor || !savedRetentionFiles.attestation || !savedRetentionFiles.observation ||
              !savedRetentionFiles.providerReceipt || !savedRetentionFiles.custodianKey || !savedRetentionFiles.attestorKey ||
              !savedRetentionFiles.providerKey || !savedRetentionFiles.custodianPin.trim() || !savedRetentionFiles.latestAnchorPin.trim() ||
              !savedRetentionFiles.attestorPin.trim() || !savedRetentionFiles.providerPin.trim()}>
              {savedRetentionVerifying ? "Verifying signed retention files…" : "Verify anchor and retention files"}
            </button>
            {savedRetentionMessage && <p role="status">{savedRetentionMessage}</p>}
          </details>
          <button type="button" onClick={() => void downloadCalibrationArtifact()}>Download frozen-cohort calibration artifact</button>
          {calibrationArtifactMessage && <p role="status">{calibrationArtifactMessage}</p>}
          <p>Evidence origin claims are unverified. Held-out outcomes included: no; data rights verified: no; held-out execution authorized: no. Source-classed outcome counts are separated from the decision record's measured/modeled status. Review effects are observational only (causal interpretation: no); they do not authorize policy or change saved recommendations.</p>
          {feedbackReport.groups.map(group => <article key={`${group.workload}:${group.evidence_status}:${group.evidence_origin}`}>
            <h4>{group.workload} <small>({group.evidence_status} · declared origin: {group.evidence_origin})</small></h4>
            <p>Origin verified: no. Data rights verified: no. Held-out execution authorized: no.</p>
            <p>Records: {group.decision_record_count}. Choices: {Object.entries(group.operator_decisions).map(([key, count]) => `${key} ${count}`).join(", ") || "none"}.</p>
            <p>Provider review follow-ups (descriptive, not causal): {group.package_review_choice_measurements.first_follow_up} first follow-ups; {group.package_review_choice_measurements.changed} changed the preregistered initial choice; {group.package_review_choice_measurements.retained} retained it; {group.package_review_choice_measurements.deferred_follow_up} deferred; {group.package_review_choice_measurements.missing_baseline} had no preregistered baseline; {group.package_review_choice_measurements.repeated_follow_up} were repeated follow-ups. Current reviewed package statuses: {Object.entries(group.reviewed_provider_review_bundle_current_status_counts).map(([status, count]) => `${status} ${count}`).join(", ") || "none"}.</p>
            <p>Saved prediction assessments: {Object.entries(group.prediction_assessments).map(([key, count]) => `${key} ${count}`).join(", ") || "none"}; records eligible for prediction check: {group.prediction_check_eligible_record_count}.</p>
            <p>Execution evidence: {group.execution_evidence_required_record_count} records require the v2 execution chain; {group.execution_evidence_verified_record_count} currently verify it. Statuses: {Object.entries(group.execution_evidence_statuses).map(([key, count]) => `${key} ${count}`).join(", ") || "none"}.</p>
            <p>Operator choice versus prediction: followed an eligible prediction {group.operator_choice_vs_prediction.followed_prediction}, chose differently from an eligible prediction {group.operator_choice_vs_prediction.chose_other}, prediction ineligible {group.operator_choice_vs_prediction.prediction_ineligible}, without preregistration {group.operator_choice_vs_prediction.no_preregistration}.</p>
            <p>Initial plan to final choice: changed to predicted policy {group.operator_choice_vs_initial_plan.changed_to_prediction}, changed elsewhere {group.operator_choice_vs_initial_plan.changed_elsewhere}, retained plan {group.operator_choice_vs_initial_plan.retained_initial_plan}, no initial plan {group.operator_choice_vs_initial_plan.no_initial_plan}.</p>
            <p>Outcome metrics across {group.operator_choice_after_reported_metrics.records_with_metrics} records: {group.operator_choice_after_reported_metrics.chose_reported_point_policy} matched the source-reconciled point-gate policy, {group.operator_choice_after_reported_metrics.chose_other_policy} chose another policy, {group.operator_choice_after_reported_metrics.no_decision_after_metrics} had no later choice, {group.operator_choice_after_reported_metrics.no_unique_point_policy} had no unique point policy, and {group.operator_choice_after_reported_metrics.metrics_not_reconciled} did not reconcile to source. This is temporal operator feedback, not evidence of causation.</p>
            <p>Reported outcomes by prediction assessment: {Object.entries(group.outcomes_by_prediction_assessment).map(([assessment, outcomes]) => `${assessment}: ${Object.entries(outcomes).map(([result, count]) => `${result} ${count}`).join(", ")}`).join("; ") || "none"}.</p>
            <p>Reported outcomes: {Object.entries(group.reported_outcomes).map(([key, count]) => `${key} ${count}`).join(", ") || "none"}.</p>
            <p>Operator reported metric comparisons: {Object.entries(group.reported_metric_comparisons).map(([key, count]) => `${key} ${count}`).join(", ") || "none"}.</p>
            <p>Source checks: {Object.entries(group.source_verification).map(([key, count]) => `${key} ${count}`).join(", ") || "none"}.</p>
            <p>Outcome source classes and reconciliations: {Object.entries(group.outcomes_by_source_class).map(([sourceClass, summary]) => `${sourceClass}: ${Object.entries(summary.results).map(([result, count]) => `${result} ${count}`).join(", ")}; checks ${Object.entries(summary.source_checks).map(([status, count]) => `${status} ${count}`).join(", ")}; metrics ${Object.entries(summary.metrics_reconciliation).map(([status, count]) => `${status} ${count}`).join(", ")}`).join(" · ") || "none"}.</p>
            <p>Observational outcomes after packet-linked review effect by outcome source class: {Object.entries(group.outcomes_after_review_effect).map(([sourceClass, effects]) => `${sourceClass}: ${Object.entries(effects).map(([effect, results]) => `${effect} (${Object.entries(results).map(([result, count]) => `${result} ${count}`).join(", ")})`).join("; ")}`).join(" · ") || "none"}. These temporal counts do not establish causation, change a recommendation, or authorize policy.</p>
            <p>Latest-record calibration (one outcome per decision record): {Object.entries(group.cohort_calibration_by_source_class).map(([sourceClass, summary]) => `${sourceClass}: eligible ${summary.eligible_binary_outcome_count}/${summary.latest_record_count}, confirmed ${summary.confirmed_count}, reversed ${summary.reversed_count}, excluded unverified ${summary.excluded_unverified_source_count}, excluded other results ${summary.excluded_nonbinary_result_count}, ${summary.confirmed_rate === null ? "rate unavailable" : `confirmed ${(summary.confirmed_rate * 100).toFixed(1)}%`}${summary.wilson_95 ? ` (95% Wilson ${(summary.wilson_95.lower * 100).toFixed(1)}–${(summary.wilson_95.upper * 100).toFixed(1)}%)` : ""}`).join(" · ") || "none"}. Only confirmed/reversed outcomes with verified source bytes, the required verified v2 execution chain, measured operator-supplied classification, and a current attested source-origin mapping contribute. Synthetic, modeled, unclassified, unmapped, and execution-unverified outcomes are excluded. Descriptive interval only; record independence is unverified.</p>
          </article>)}
        </>}
      </details>
      {remoteId && <details open><summary>Record operator decision and later outcome</summary>
        <p>These entries are append-only and attributed to the authenticated tenant user. In OIDC mode, appending the decision requires <code>aetherstack:trial:decision-owner</code>, and submitting outcome evidence requires <code>aetherstack:trial:outcome-reviewer</code>; ask the provider administrator to map the approved role if the API rejects the action. Outcome sources are re-hashed at append and when a record is opened, under the local evidence allowlist; a matching hash does not validate the source's claims, and remote sources are never fetched. The audit event keeps its original check, while the record view reports a current check separately.</p>
        <label>Operator decision<select value={operatorChoice} onChange={e => setOperatorChoice(e.target.value)}><option value="adopt_aetherstack">Adopt AetherStack</option><option value="adopt_serving_planner">Adopt serving planner</option><option value="retain_incumbent">Retain incumbent</option><option value="defer">Defer</option></select></label>
        <label>Decision rationale<textarea value={operatorRationale} onChange={e => setOperatorRationale(e.target.value)} maxLength={4000} /></label>
        <button type="button" disabled={!trialActionPermissions.can_record_operator_decision || !operatorRationale.trim()} onClick={() => void saveFeedback("operator-decision")}>Append operator decision</button>
        <label>Implementation status<select value={outcomeStatus} onChange={e => { clearOutcomePreview(); setOutcomeStatus(e.target.value); }}><option value="implemented">Implemented</option><option value="not_implemented">Not implemented</option><option value="rolled_back">Rolled back</option><option value="not_run">Not run</option></select></label>
        <label>Observed result<select value={outcomeResult} onChange={e => { clearOutcomePreview(); setOutcomeResult(e.target.value); }}><option value="confirmed">Prediction confirmed</option><option value="reversed">Prediction reversed</option><option value="inconclusive">Inconclusive</option><option value="not_measured">Not measured</option></select></label>
        <label>Outcome summary<textarea value={outcomeSummary} onChange={e => { clearOutcomePreview(); setOutcomeSummary(e.target.value); }} maxLength={4000} /></label>
        <label>Outcome evidence reference (optional)<input value={outcomeEvidenceReference} onChange={e => { clearOutcomePreview(); setOutcomeEvidenceReference(e.target.value); }} maxLength={2000} placeholder="data/evidence/outcome.json" /></label>
        <label>Outcome evidence SHA-256 (optional)<input value={outcomeEvidenceSha256} onChange={e => { clearOutcomePreview(); setOutcomeEvidenceSha256(e.target.value); }} maxLength={64} pattern="[0-9a-fA-F]{64}" placeholder="64 hexadecimal characters" /></label>
        <p>Provide both fields together. Only allowlisted local evidence is re-hashed; remote references are never fetched. A matching hash confirms byte identity, not the truth of the source claims.</p>
        <label>Observed metrics by policy (optional JSON)<textarea value={outcomeMetricsJson} onChange={e => { clearOutcomePreview(); setOutcomeMetricsJson(e.target.value); }} placeholder={'{"incumbent":{"total_spend_usd":0,"submitted":0,"accepted":0,"on_time":0,"accepted_on_time":0,"human_interventions":0},"servingPlanner":{...},"aetherstack":{...}}'} /></label>
        <p>Enter all three policies using spend, submitted, accepted, on_time, accepted_on_time, and human_interventions. The eligible-task count must match the preregistered cohort ({trial.eligibleTaskCount || "not set"}). Point costs use operator-reported values and are not independently verified or an uncertainty estimate.</p>
        <button type="button" disabled={!trialActionPermissions.can_report_outcomes || !remoteId || !outcomeSummary.trim() || !outcomeEvidencePairValid} onClick={() => void preflightOutcome()}>Preflight outcome (no audit write)</button>
        <button type="button" disabled={!trialActionPermissions.can_report_outcomes || !outcomeSummary.trim() || !outcomeEvidencePairValid} onClick={() => void saveFeedback("outcomes")}>Append outcome follow-up</button>
        {latestOutcomeEvidenceVerification && <p>{outcomeWasPreflight ? "Read-only outcome preflight" : "Latest appended outcome source check"}: {latestOutcomeEvidenceVerification.status}; source bytes verified: {latestOutcomeEvidenceVerification.source_bytes_verified ? "yes" : "no"}; metrics match source: {latestOutcomeEvidenceVerification.metrics_reconciliation || "not checked"}{outcomeWasPreflight ? "; no audit event was written" : ""}.</p>}
        {latestOutcomeComparison && <div aria-live="polite"><OutcomeComparisonView comparison={latestOutcomeComparison} /></div>}
      </details>}
      <details>
        <summary>Review saved tenant decision records</summary>
        <p>{reviewMessage} The list and complete operator feedback are scoped to your authenticated tenant.</p>
        <label>Saved decision record<select aria-label="Saved decision record" value={selectedReviewId} onChange={e => setSelectedReviewId(e.target.value)}>
          <option value="">Choose a saved record</option>
          {savedRecords.map(record => <option key={record.id} value={record.id}>{record.workload || "Unspecified workload"} · {record.evidence_status || "unknown"}/{record.evidence_origin || "unclassified"} · {new Date(record.created_at).toLocaleString()} · {record.id.slice(0, 8)}</option>)}
        </select></label>
        <button type="button" disabled={!selectedReviewId} onClick={() => void openSavedRecord()}>Open saved record</button>
        {reviewedRecord && <article aria-label="Opened saved decision record">
          <h4>{reviewedRecord.workload || "Unspecified workload"}</h4>
          <p>{reviewedRecord.evidence_status || "unknown"} evidence · declared origin {reviewedRecord.evidence_origin || "unclassified"} (unverified) · saved {new Date(reviewedRecord.created_at).toLocaleString()} · {reviewedRecord.id}</p>
          <button type="button" onClick={() => void downloadReviewPacket()}>Download decision review packet</button>
          {reviewedPacketBasis && <section aria-label="Record decision after packet review">
            <section aria-label="Evidence origin and rights mapping qualifiers">
              <h5>Evidence origin and rights mapping qualifiers</h5>
              <p>Current mapping status is included in the packet basis. A Data Steward statement is not independent proof of provenance or legal rights. Data rights verified: no; held-out execution authorized: no.</p>
              {!reviewedPacketMappings.length ? <p>No source references with digest pairs were found in this packet.</p> : <ul>
                {reviewedPacketMappings.map(mapping => <li key={`${mapping.source_reference}:${mapping.source_sha256}`}>
                  <strong>{mapping.status}</strong> · <code>{mapping.source_reference}</code> · SHA-256 <code>{mapping.source_sha256}</code>
                  {mapping.evidence_origin && ` · Data Steward origin statement: ${mapping.evidence_origin}`}
                  {mapping.rights_scope && ` · rights scope statement: ${mapping.rights_scope}`}
                  {mapping.review_scope && ` · reviewed scope: ${mapping.review_scope}`}
                  {mapping.actor_sub && ` · recorded by ${mapping.actor_sub} (${mapping.authorization_role || "role not recorded"})`}
                  {mapping.expires_at && ` · expires ${mapping.expires_at}`}
                  {` · source bytes ${mapping.source_bytes_verified ? "verified" : "not verified"}; protocol ${mapping.frozen_protocol_integrity || "not checked"}; data rights verified: no`}
                </li>)}
              </ul>}
            </section>
            <h5>Record your decision after reviewing this packet</h5>
            <p>Packet basis SHA-256 {reviewedPacketBasis.sha256}. New feedback or changed source verification will make this basis stale; export the current packet again if rejected.</p>
            <label>Operator decision<select value={reviewChoice} onChange={event => setReviewChoice(event.target.value)}>
              <option value="retain_incumbent">Retain incumbent</option>
              <option value="adopt_serving_planner">Adopt serving planner</option>
              <option value="adopt_aetherstack">Adopt AetherStack</option>
              <option value="defer">Defer pending more evidence</option>
            </select></label>
            <label>Reason for this decision<textarea value={reviewRationale} onChange={event => setReviewRationale(event.target.value)} maxLength={4000} /></label>
            <button type="button" disabled={!trialActionPermissions.can_record_operator_decision || !reviewRationale.trim()} onClick={() => void recordPacketReviewDecision()}>Append packet-linked operator decision</button>
            {!trialActionPermissions.can_record_operator_decision && <p>Recording requires <code>aetherstack:trial:decision-owner</code>.</p>}
          </section>}
          {reviewedRecord.comparison?.source_integrity && <section aria-label="Saved record source integrity">
            <h5>Source integrity</h5>
            <p>Source check: {reviewedRecord.comparison.source_integrity.status}; source bytes verified: {reviewedRecord.comparison.source_integrity.source_bytes_verified ? "yes" : "no"}; {reviewedRecord.comparison.source_integrity.verified_count}/{reviewedRecord.comparison.source_integrity.reference_count} references verified; {reviewedRecord.comparison.source_integrity.mismatch_count} mismatches; {reviewedRecord.comparison.source_integrity.unverified_count} unresolved.</p>
            {!!reviewedRecord.comparison.source_integrity.verifier_sampling_plan_checks?.length && <details aria-label="Verifier sampling plan contract checks">
              <summary>Verifier sampling-plan contracts ({reviewedRecord.comparison.source_integrity.verifier_sampling_plan_checks.length})</summary>
              <p>A matching file hash is separate from passing the declared sampling-design contract. These checks do not change gates or authorize production claims.</p>
              <ul>{reviewedRecord.comparison.source_integrity.verifier_sampling_plan_checks.map((check) => <li key={`${check.reference}:${check.sha256}`}>
                {check.status}: {check.sampling_design} · <code>{check.reference}</code> · SHA-256 <code>{check.sha256}</code>.
              </li>)}</ul>
            </details>}
          </section>}
          {reviewedRecord.comparison?.uncertainty?.verifier_audit?.quality_threshold_assessment && <section aria-label="Saved verifier quality thresholds">
            <h5>Verifier quality thresholds</h5>
            <p>{reviewedRecord.comparison.uncertainty.verifier_audit.quality_threshold_assessment.status}; approval {reviewedRecord.comparison.uncertainty.verifier_audit.quality_threshold_assessment.approval_status}; current bytes verified {reviewedRecord.comparison.uncertainty.verifier_audit.quality_threshold_assessment.current_source_bytes_verified === undefined ? "not rechecked" : String(reviewedRecord.comparison.uncertainty.verifier_audit.quality_threshold_assessment.current_source_bytes_verified)}; decision-gate effect none; production claims allowed no.</p>
          </section>}
          {reviewedRecord.comparison?.absolute_quality_feasibility && <section aria-label="Saved record policy feasibility">
            <h5>Policy feasibility</h5>
            <ul>{Object.entries(reviewedRecord.comparison.absolute_quality_feasibility).map(([policyName, result]) => <li key={policyName}>
              {policyName}: {result.status}; acceptance {result.acceptance_rate_pct?.toFixed(1) ?? "not estimated"}% (95% interval {result.acceptance_95_pct ? `${result.acceptance_95_pct[0].toFixed(1)}–${result.acceptance_95_pct[1].toFixed(1)}%` : "not estimated"}); deadline {result.deadline_rate_pct?.toFixed(1) ?? "not estimated"}% (95% interval {result.deadline_95_pct ? `${result.deadline_95_pct[0].toFixed(1)}–${result.deadline_95_pct[1].toFixed(1)}%` : "not estimated"}){result.blockers.length ? `; blockers: ${result.blockers.join("; ")}` : ""}.
            </li>)}</ul>
            <p>Lowest cost among verified feasible policies: {reviewedRecord.comparison.lowest_cost_absolute_feasible_policy || "none"}.</p>
          </section>}
          {reviewedRecord.comparison?.registered_decision_gates && <section aria-label="Saved record decision gates">
            <h5>Registered decision gates</h5>
            <ul>{Object.entries(reviewedRecord.comparison.registered_decision_gates).map(([policyName, gate]) => <li key={policyName}>
              {policyName}: {gate.clear ? "clear" : "blocked"}{gate.blockers?.length ? `; ${gate.blockers.join("; ")}` : ""}.
            </li>)}</ul>
          </section>}
          {reviewedRecord.comparison?.next_measurement && <p><strong>Next measurement ({reviewedRecord.comparison.next_measurement.status}):</strong> {reviewedRecord.comparison.next_measurement.measurement}</p>}
          {reviewedRecord.prediction_assessment && <>
            <p>Frozen forecast: {reviewedRecord.prediction_assessment.predicted_policy}; uncertainty-aware assessment: {reviewedRecord.prediction_assessment.status}; eligible when recorded: {reviewedRecord.prediction_assessment.recorded_prediction_check_eligible === undefined ? "not preserved in this version" : reviewedRecord.prediction_assessment.recorded_prediction_check_eligible ? "yes" : "no"}; currently eligible for prediction feedback: {reviewedRecord.prediction_assessment.prediction_check_eligible ? "yes" : "no"}; frozen protocol integrity: {reviewedRecord.prediction_assessment.frozen_trial_protocol_integrity ?? "not checked"}; all three policy configurations match the preregistration: {reviewedRecord.prediction_assessment.policy_configurations_match_preregistration === undefined ? "not checked" : reviewedRecord.prediction_assessment.policy_configurations_match_preregistration ? "yes" : "no"}; current configuration bytes verified: {reviewedRecord.prediction_assessment.policy_configuration_bytes_verified === undefined ? "not checked" : reviewedRecord.prediction_assessment.policy_configuration_bytes_verified ? "yes" : "no"}; current cost and task source bytes verified: {reviewedRecord.prediction_assessment.current_cost_and_task_sources_verified === undefined ? "not checked" : reviewedRecord.prediction_assessment.current_cost_and_task_sources_verified ? "yes" : "no"}; current matched-block metric values verified: {reviewedRecord.prediction_assessment.current_source_integrity?.matched_block_metrics_verified === undefined ? "not checked" : reviewedRecord.prediction_assessment.current_source_integrity.matched_block_metrics_verified ? "yes" : "no"}{reviewedRecord.prediction_assessment.current_source_integrity && ` (${reviewedRecord.prediction_assessment.current_source_integrity.status}, ${reviewedRecord.prediction_assessment.current_source_integrity.verified_count}/${reviewedRecord.prediction_assessment.current_source_integrity.reference_count} references verified)`}; registered block count complete: {reviewedRecord.prediction_assessment.planned_matched_blocks_complete === undefined ? "not registered" : reviewedRecord.prediction_assessment.planned_matched_blocks_complete ? "yes" : "no"}; source-pinned cost breakdown complete: {reviewedRecord.prediction_assessment.complete_attributable_cost_ledger === undefined ? "not checked" : reviewedRecord.prediction_assessment.complete_attributable_cost_ledger ? "yes" : "no"}{reviewedRecord.prediction_assessment.current_eligibility_blockers?.length ? `; current blockers: ${reviewedRecord.prediction_assessment.current_eligibility_blockers.join(", ")}` : ""}.</p>
            {!!reviewedRecord.prediction_assessment.current_source_integrity?.matched_block_checks?.length && <details className="matched-block-checks">
              <summary>Current matched-block checks ({reviewedRecord.prediction_assessment.current_source_integrity.matched_block_checks.length} blocks)</summary>
              <ul>{reviewedRecord.prediction_assessment.current_source_integrity.matched_block_checks.map((check) => <li key={check.block_id}>
                {check.block_id}: {check.status}.
              </li>)}</ul>
            </details>}
            {!!reviewedRecord.prediction_assessment.current_source_integrity?.cost_evidence_checks?.length && <details className="cost-evidence-checks">
              <summary>Current cost component checks ({reviewedRecord.prediction_assessment.current_source_integrity.cost_evidence_checks.length} attempts)</summary>
              <ul>{reviewedRecord.prediction_assessment.current_source_integrity.cost_evidence_checks.map((check) => <li key={`${check.task_id}:${check.policy}:${check.attempt_number}`}>
                {check.task_id} · {check.policy} · attempt {check.attempt_number}: {check.status}{check.component_source_checks?.length ? `; components: ${check.component_source_checks.map((component) => `${component.component} ${component.status}`).join(", ")}` : ""}.
              </li>)}</ul>
            </details>}
            {reviewedRecord.prediction_assessment.frozen_trial_protocol_sha256 && <p>Frozen trial protocol: {reviewedRecord.prediction_assessment.frozen_trial_protocol_reference} · SHA-256 {reviewedRecord.prediction_assessment.frozen_trial_protocol_sha256}. This link does not verify data rights or authorize held-out execution.</p>}
          </>}
          <h5>Append-only operator feedback</h5>
          {!reviewedRecord.operator_feedback?.length ? <p>No operator feedback has been appended.</p> : reviewedRecord.operator_feedback.map((entry, index) => {
            const hasCurrentEvidenceCheck = entry.current_evidence_verification != null;
            const comparison = (hasCurrentEvidenceCheck ? entry.current_reported_metric_comparison : entry.details.reported_metric_comparison) as ReportedMetricComparison | undefined;
            const recordedEvidenceVerification = entry.details.evidence_verification as { status?: string; source_bytes_verified?: boolean; metrics_reconciliation?: string } | undefined;
            const evidenceVerification = entry.current_evidence_verification ?? recordedEvidenceVerification;
            const note = typeof entry.details.summary === "string" ? entry.details.summary :
              typeof entry.details.rationale === "string" ? entry.details.rationale : null;
            const authorizationRole = typeof entry.details.authorization_role === "string"
              ? entry.details.authorization_role : "not preserved in this event";
            return <div key={`${entry.occurred_at}:${index}`}>
              <p>{entry.action} · {new Date(entry.occurred_at).toLocaleString()} · {entry.actor_sub} · authorized as {authorizationRole}</p>
              {note && <p>{note}</p>}
              {evidenceVerification && <p>Outcome source check {hasCurrentEvidenceCheck ? "now" : "at recording"}: {evidenceVerification.status}; source bytes verified: {evidenceVerification.source_bytes_verified ? "yes" : "no"}; metrics match source: {evidenceVerification.metrics_reconciliation || "not checked"}{hasCurrentEvidenceCheck && recordedEvidenceVerification?.status !== evidenceVerification.status ? ` (recorded as ${recordedEvidenceVerification?.status || "unknown"})` : ""}{typeof entry.details.evidence_reference === "string" ? ` · ${entry.details.evidence_reference}` : ""}.</p>}
              {comparison && <OutcomeComparisonView comparison={comparison} />}
            </div>;
          })}
        </article>}
      </details>
      <p>Each total covers the same cohort. Cost is spend divided by accepted, on-time tasks; it is undefined when none qualify. This calculator does not compute uncertainty or authorize production changes.</p>
    </section>
  </>;
}
