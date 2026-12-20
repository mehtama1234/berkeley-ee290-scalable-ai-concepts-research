import { scenario, flywheel } from "./equations.js";
import { bearerToken, expireSession } from "./oidc";
import type {
  Params,
  Result,
  Calculation,
  Lab,
  FederatedEvidenceReport,
  FederatedExportStatus,
  TrialReadinessReport,
} from "./types";

export const base = import.meta.env.BASE_URL;
const offline =
  !import.meta.env.DEV && !document.querySelector('meta[name="workbench-api"]');
export const isApiLive = () => !offline;
export type TrialActionPermissions = {
  can_record_operator_decision: boolean;
  can_report_outcomes: boolean;
  can_review_provider_packages: boolean;
};
export async function readAuthSession(): Promise<{ draft_scope: string; trial_action_permissions: TrialActionPermissions }> {
  const response = await apiFetch(base + "api/v1/auth/session");
  if (!response.ok) throw Error("Unable to resolve authenticated tenant scope (" + response.status + ")");
  const payload = await response.json() as {
    draft_scope?: unknown;
    trial_action_permissions?: Partial<TrialActionPermissions>;
  };
  if (typeof payload.draft_scope !== "string" || !/^[0-9a-f]{64}$/.test(payload.draft_scope)) {
    throw Error("Workbench returned an invalid draft scope");
  }
  if (typeof payload.trial_action_permissions?.can_record_operator_decision !== "boolean" ||
      typeof payload.trial_action_permissions?.can_report_outcomes !== "boolean" ||
      typeof payload.trial_action_permissions?.can_review_provider_packages !== "boolean") {
    throw Error("Workbench returned invalid trial action permissions");
  }
  return { draft_scope: payload.draft_scope, trial_action_permissions: payload.trial_action_permissions as TrialActionPermissions };
}
export const href = (path: string) =>
  offline ? base + "#" + path : base + path.slice(1);
export const doc = (file: string) =>
  base + "static-data/documents/" + encodeURIComponent(file);
export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const token = bearerToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(input, { ...init, headers });
  if (response.status === 401 && token) expireSession();
  return response;
}
async function live<T>(path: string, body?: unknown): Promise<T | undefined> {
  if (offline) return;
  let response: Response;
  try {
    response = await apiFetch(
      base + "api/v1/" + path,
      body
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : {},
    );
  } catch {
    throw Error("Unable to reach Workbench API for " + path + ". Check the service and retry.");
  }
  // A missing optional endpoint is unavailable, not a reason to treat the whole
  // Workbench as a static build or replace live data with a repository snapshot.
  if (response.status === 404) return;
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw Error("Workbench API returned a non-JSON response for " + path + " (" + response.status + ").");
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Request rejected (" + response.status + ")");
  }
  return response.json();
}
export type SavedDecisionRecord = {
  id: string;
  created_at: string;
  workload?: string;
  evidence_status?: "measured" | "modeled" | "synthetic";
  evidence_origin?: "unclassified" | "synthetic" | "public" | "operator_supplied";
  operator_feedback?: Array<{
    occurred_at: string;
    actor_sub: string;
    action: string;
    details: Record<string, unknown>;
    current_evidence_verification?: {
      status?: string;
      source_bytes_verified?: boolean;
      metrics_reconciliation?: string;
    } | null;
    current_reported_metric_comparison?: ReportedMetricComparison | null;
  }>;
  prediction_assessment?: {
    predicted_policy: string;
    frozen_trial_protocol_sha256?: string | null;
    frozen_trial_protocol_reference?: string | null;
    frozen_trial_protocol_integrity?: "verified" | "not_linked" | "invalid" | "unverified";
    policy_configurations_match_preregistration?: boolean;
    observed_lowest_cost_feasible_policy: string | null;
    status: "aligned" | "reversed" | "inconclusive";
    comparison_basis: string;
    planned_matched_blocks_complete?: boolean;
    competitor_checks: Record<string, {
      other_relative_cost_change_pct_vs_prediction?: number | null;
      paired_block_bootstrap_95_pct?: number[] | null;
      valid_resamples: number;
    }>;
    prediction_check_eligible: boolean;
    recorded_prediction_check_eligible?: boolean;
    current_eligibility_blockers?: string[];
    policy_configuration_bytes_verified?: boolean;
    complete_attributable_cost_ledger?: boolean;
    current_source_integrity?: {
      status: string;
      source_bytes_verified: boolean;
      reference_count: number;
      verified_count: number;
      mismatch_count: number;
      unverified_count: number;
      cost_evidence_checks?: Array<{
        task_id: string;
        policy: string;
        attempt_number: number;
        status: string;
        component_source_checks?: Array<{ component: string; status: string }>;
      }>;
      matched_block_metrics_verified?: boolean;
      matched_block_checks?: Array<{ block_id: string; status: string }>;
      verifier_sampling_plan_checks?: Array<{
        reference: string;
        sha256: string;
        sampling_design: "weighted_block_cluster" | "within_block_stratified_srs";
        status: "verified_contract" | "invalid_or_unverified_sampling_plan";
      }>;
    };
    current_cost_and_task_sources_verified?: boolean;
  };
  comparison?: {
    source_integrity?: {
      status: string;
      source_bytes_verified: boolean;
      reference_count: number;
      verified_count: number;
      mismatch_count: number;
      unverified_count: number;
      cost_evidence_checks?: Array<{
        task_id: string;
        policy: string;
        attempt_number: number;
        status: string;
        component_source_checks?: Array<{ component: string; status: string }>;
      }>;
      matched_block_metrics_verified?: boolean;
      matched_block_checks?: Array<{ block_id: string; status: string }>;
      verifier_sampling_plan_checks?: Array<{
        reference: string;
        sha256: string;
        sampling_design: "weighted_block_cluster" | "within_block_stratified_srs";
        status: "verified_contract" | "invalid_or_unverified_sampling_plan";
      }>;
    };
    task_audit?: {
      task_count: number;
      by_policy: Record<string, { retries: number }>;
    };
    uncertainty?: {
      verifier_audit?: {
        status: string;
        current_source_bytes_verified?: boolean;
        current_source_integrity_status?: string;
        sampling_design?: "weighted_block_cluster" | "within_block_stratified_srs" | null;
        sampling_plan_sha256?: string | null;
        quality_threshold_assessment?: {
          status: string;
          approval_status: string;
          analysis_status?: string;
          current_source_bytes_verified?: boolean;
          decision_gate_effect: "none_informational_only";
          production_claims_allowed: false;
          thresholds: {
            maximum_false_accept_upper_95_pct: number;
            maximum_false_reject_upper_95_pct: number;
          } | null;
          policies: Record<string, Record<string, {
            status: string;
            upper_95_pct: number | null;
            registered_limit_pct: number;
          }>>;
        };
      };
      comparisons?:
        | string
        | Record<string, {
            paired_block_bootstrap_95_pct?: number[] | null;
            undefined_resamples?: number;
          }>;
      pairwise_cost_comparisons?: Record<string, {
        relative_cost_change_pct?: number | null;
        paired_block_bootstrap_95_pct?: number[] | null;
        valid_resamples: number;
        undefined_resamples: number;
      }> | string;
      quality_rate_comparisons_vs_incumbent?: Record<string, {
        acceptance_noninferiority_gate_clear?: boolean | null;
        deadline_noninferiority_gate_clear?: boolean | null;
      }>;
    };
    absolute_quality_feasibility?: Record<string, {
      status: string;
      blockers: string[];
      acceptance_rate_pct?: number;
      acceptance_95_pct?: number[] | null;
      deadline_rate_pct?: number;
      deadline_95_pct?: number[] | null;
    }>;
    lowest_cost_absolute_feasible_policy?: string | null;
    registered_decision_gates?: Record<string, { clear: boolean; cost_ledger_clear?: boolean; blockers?: string[] }>;
    next_measurement?: {
      status: string;
      action: string;
      measurement: string;
      reason: string;
    };
  };
};
export function createDecisionRecord(
  body: unknown,
): Promise<SavedDecisionRecord | undefined> {
  return live<SavedDecisionRecord>("decision-records", body);
}
export function listDecisionRecords(limit = 25): Promise<{ records: SavedDecisionRecord[] } | undefined> {
  return live<{ records: SavedDecisionRecord[] }>(`decision-records?limit=${limit}`);
}
export function readDecisionRecord(recordId: string): Promise<SavedDecisionRecord | undefined> {
  return live<SavedDecisionRecord>(`decision-records/${encodeURIComponent(recordId)}`);
}
export type Lab09RuntimePinReviewStatus = {
  status: "unconfigured" | "invalid_configuration" | "digest_mismatch" | "invalid_estimate" | "externally_pinned_report";
  estimate_sha256: string | null;
  calibration_input_sha256: string | null;
  deployment_policy_sha256: string | null;
  deployment_owner_id: string | null;
  deployment_policy_signature_verified: boolean;
  checkpoint_current_registry_head_matched: boolean;
  deployment_policy_succession_pin_matched: boolean;
  deployment_policy_sequence: number | null;
  deployment_policy_previous_sha256: string | null;
  deployment_policy_registry_sha256: string | null;
  deployment_policy_registry_entry_count: number | null;
  deployment_policy_registry_head_entry_sha256: string | null;
  deployment_policy_registry_current_head_matched: boolean;
  deployment_policy_registry_origin_independently_authenticated: false;
  deployment_policy_succession_checkpoint_sha256: string | null;
  deployment_policy_succession_checkpoint_sequence: number | null;
  deployment_policy_succession_checkpoint_owner_id: string | null;
  deployment_policy_succession_checkpoint_signature_verified: boolean;
  deployment_policy_succession_checkpoint_current_head_matched: boolean;
  deployment_policy_succession_head_pin_sha256: string | null;
  deployment_policy_succession_head_pin_read_only_mount_verified: boolean;
  deployment_policy_succession_checkpoint_origin_independently_authenticated: false;
  deployment_policy_succession_head_pin_origin_independently_authenticated: false;
  trust_root_origin_independently_verified: false;
  rollback_protection_independently_verified: boolean;
  held_out_execution_authorized: false;
  production_authorization: false;
};
export function readLab09RuntimePinReviewStatus(): Promise<Lab09RuntimePinReviewStatus | undefined> {
  return live<Lab09RuntimePinReviewStatus>("lab09/runtime-pin-review-status");
}
export async function exportDecisionReviewPacket(recordId: string): Promise<Blob> {
  const response = await apiFetch(
    base + "api/v1/decision-records/" + encodeURIComponent(recordId) + "/review-packet",
  );
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Decision review packet export rejected (" + response.status + ")");
  }
  return response.blob();
}
export type RecommendationFeedbackPackageInputs = {
  package_json: string;
  trial_input_manifest_json: string;
  source_preflight_json: string;
  outcome_preflight_json: string;
  outcome_evidence_json: string;
  review_packet_before_json: string;
  review_packet_after_json: string;
  preflight_trust_manifest_json?: string;
  preflight_pin_approval_receipt_json?: string;
  preflight_pin_approval_signature_json?: string;
  preflight_pin_approval_public_key_json?: string;
  preflight_pin_approval_trust_manifest_json?: string;
  preflight_trust_manifest_rollover_packet_json?: string;
  source_preflight_signature_json?: string;
  source_preflight_signer_public_key_json?: string;
  outcome_preflight_signature_json?: string;
  outcome_preflight_signer_public_key_json?: string;
  deployment_pin_provenance_receipt_json?: string;
  deployment_pin_provenance_signature_json?: string;
  deployment_pin_provenance_public_key_json?: string;
  deployment_pin_provenance_trust_manifest_json?: string;
};
export type RecommendationFeedbackPackageReview = {
  status: "verified";
  package_sha256: string;
  source_linkages_replayed: true;
  data_rights_verified: false;
  held_out_execution_authorized: false;
  production_access_granted: false;
  causal_interpretation: false;
  record_independence_verified: false;
  policy_authorization_granted: false;
  recommendation_change_is_deployment_approval: false;
  operator_identity_independently_authenticated: false;
  record_id: string;
  tenant_scoped_review: true;
  review_is_read_only: true;
  input_artifacts_are_caller_supplied: true;
  preflight_report_signatures_verified: boolean;
  preflight_trust_manifest_pin_approval_verified: boolean;
  pin_approval_trust_root_origin_independently_verified: false;
  deployment_pin_provenance_verified: boolean;
  deployment_trust_manifest_origin_independently_verified: false;
};
export type RecommendationFeedbackPackageTrustStatus = {
  status: "not_configured" | "blocked" | "verified_read_only_runtime_pin";
  runtime_pin_file_configured: boolean;
  runtime_pin_digest_configured: boolean;
  runtime_pin_content_verified: boolean;
  trust_manifest_sha256: string | null;
  pin_origin_independently_authenticated: false;
  signed_preflight_reports_can_be_verified: boolean;
  data_rights_verified: false;
  held_out_execution_authorized: false;
  production_access_granted: false;
  reason?: string;
  runtime_pin_file_sha256?: string;
  runtime_pin_expires_at?: string;
  runtime_pin_mount_read_only?: boolean;
};
export function readRecommendationFeedbackPackageTrustStatus() {
  return live<RecommendationFeedbackPackageTrustStatus>("decision-records/recommendation-feedback-package/trust-status");
}
export function reviewRecommendationFeedbackPackage(recordId: string, inputs: RecommendationFeedbackPackageInputs) {
  return live<RecommendationFeedbackPackageReview>(
    `decision-records/${encodeURIComponent(recordId)}/recommendation-feedback-package/review`, inputs,
  );
}
export async function exportDecisionCalibrationArtifact(): Promise<Blob> {
  const response = await apiFetch(base + "api/v1/decision-records/calibration-artifact");
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Cohort calibration artifact export rejected (" + response.status + ")");
  }
  return response.blob();
}
export function registerDecisionPrediction(body: unknown): Promise<{
  id: string;
  registered_at: string;
  frozen_trial_protocol_sha256?: string | null;
  frozen_trial_protocol_reference?: string | null;
} | undefined> {
  return live("decision-preregistrations", body);
}
export type ReportedMetricComparison = {
  basis: string;
  status: string;
  cost_per_accepted_on_time_usd: Record<string, number | null>;
  lowest_reported_cost_policy: string | null;
  lowest_reported_cost_policies: string[];
  point_gates: Record<string, {
    absolute_quality_floors_clear: boolean;
    acceptance_rate_pct: number;
    deadline_rate_pct: number;
    noninferiority_clear_at_point_estimate: boolean;
    registered_cost_gates_clear_at_point_estimate: boolean;
    lowest_cost_among_point_feasible: boolean;
    clear_at_point_estimate: boolean;
  }> | null;
  matched_outcome_assessment?: {
    basis: string;
    evidence_status: "measured" | "modeled" | "synthetic" | null;
    source_bytes_verified: boolean;
    complete_task_ledger: boolean;
    frozen_trial_protocol_integrity?: "verified" | "not_linked" | "invalid" | "unverified";
    policy_configurations_match_preregistration?: boolean;
    complete_attributable_cost_ledger?: boolean;
    planned_matched_blocks_complete?: boolean;
    prediction_check_eligible: boolean;
    prediction_assessment: { status: string; diagnostic_status?: string } | null;
    lowest_cost_absolute_feasible_policy: string | null;
    next_measurement?: { status: string; action: string; measurement: string; reason: string };
    uncertainty: {
      method: string;
      block_count: number;
      resamples?: number;
      seed?: number;
      comparisons: Record<string, {
        relative_cost_change_pct_vs_incumbent?: number | null;
        paired_block_bootstrap_95_pct: [number, number] | null;
        registered_reduction_gate_clear: boolean | null;
      }>;
      pairwise_cost_comparisons: Record<string, {
        relative_cost_change_pct?: number | null;
        paired_block_bootstrap_95_pct: [number, number] | null;
      }>;
      quality_rate_comparisons_vs_incumbent?: Record<string, {
        acceptance_difference_95_pct_points: [number, number] | null;
        deadline_difference_95_pct_points: [number, number] | null;
        acceptance_noninferiority_gate_clear: boolean | null;
        deadline_noninferiority_gate_clear: boolean | null;
      }>;
      verifier_audit?: {
        status: string;
        estimator: string;
        current_source_bytes_verified?: boolean;
        current_source_integrity_status?: string;
        sampling_design?: "weighted_block_cluster" | "within_block_stratified_srs" | null;
        sampling_plan_sha256?: string | null;
        quality_threshold_assessment?: {
          status: string;
          approval_status: string;
          analysis_status?: string;
          current_source_bytes_verified?: boolean;
          decision_gate_effect: "none_informational_only";
          production_claims_allowed: false;
          thresholds: {
            maximum_false_accept_upper_95_pct: number;
            maximum_false_reject_upper_95_pct: number;
          } | null;
          policies: Record<string, Record<string, {
            status: string;
            upper_95_pct: number | null;
            registered_limit_pct: number;
          }>>;
        };
        uncertainty_method: string;
        block_count: number;
        resamples: number;
        seed: number;
        source_bytes_verified: boolean;
        decision_eligibility_effect: string;
        production_claims_allowed: false;
        policies: Record<string, {
          audit_count: number;
          blinded_audit_count: number;
          unblinded_audits_excluded: number;
          false_accept_rate_among_verifier_pass_pct: {
            estimate_pct: number | null;
            interval_95_pct: [number, number] | null;
            effective_audited_sample_size: number;
          } | null;
          false_reject_rate_among_verifier_fail_pct: {
            estimate_pct: number | null;
            interval_95_pct: [number, number] | null;
            effective_audited_sample_size: number;
          } | null;
        }>;
      };
    };
  };
};
export type DecisionFeedbackEvent = {
  record_id: string;
  action: string;
  details: {
    reported_metric_comparison?: ReportedMetricComparison;
    evidence_verification?: { status: string; source_bytes_verified: boolean; metrics_reconciliation?: string };
    [key: string]: unknown;
  };
};
export function appendDecisionFeedback(recordId: string, kind: "operator-decision" | "outcomes", body: unknown) {
  return live<DecisionFeedbackEvent>(`decision-records/${encodeURIComponent(recordId)}/${kind}`, body);
}
export type DecisionOutcomePreflight = {
  record_id: string;
  preflight_only: true;
  record_written: false;
  details: DecisionFeedbackEvent["details"];
};
export function preflightDecisionOutcome(recordId: string, body: unknown) {
  return live<DecisionOutcomePreflight>(
    `decision-records/${encodeURIComponent(recordId)}/outcomes/preflight`, body,
  );
}
export type DecisionFeedbackReport = {
  schema: "aetherstack.decision-feedback-report/1";
  schema_version: 1;
  scope: "authenticated_tenant";
  basis: string;
  decision_record_count: number;
  operator_decision_count: number;
  reported_outcome_count: number;
  evidence_origin_claims_verified: false;
  data_rights_verified: false;
  held_out_execution_authorized: false;
  held_out_outcomes_included: false;
  held_out_outcome_count: 0;
  operator_review_effects_are_causal: false;
  package_review_choice_measurements_are_causal: false;
  package_review_choice_measurements: {
    first_follow_up: number;
    changed: number;
    retained: number;
    deferred_follow_up: number;
    missing_baseline: number;
    repeated_follow_up: number;
  };
  reviewed_provider_review_bundle_current_status_counts: Record<string, number>;
  operator_review_effects_authorize_policy: false;
  feedback_changes_saved_recommendations: false;
  cohort_calibration_method: {
    unit: string;
    eligibility: string;
    estimate: string;
    interval: string;
    interval_inputs: string;
    causal_interpretation: false;
    provenance_verified: false;
    policy_authorization: false;
  };
  groups: Array<{
    workload: string;
    evidence_status: string;
    evidence_origin: string;
    evidence_origin_verified: false;
    data_rights_verified: false;
    held_out_execution_authorized: false;
    decision_record_count: number;
    operator_decisions: Record<string, number>;
    reported_outcomes: Record<string, number>;
    source_verification: Record<string, number>;
    prediction_assessments: Record<string, number>;
    prediction_check_eligible_record_count: number;
    execution_evidence_statuses: Record<string, number>;
    execution_evidence_required_record_count: number;
    execution_evidence_verified_record_count: number;
    operator_choice_vs_prediction: Record<string, number>;
    operator_choice_vs_initial_plan: Record<string, number>;
    outcomes_by_prediction_assessment: Record<string, Record<string, number>>;
    reported_metric_comparisons: Record<string, number>;
    recommendation_review_effects: Record<string, number>;
    reviewed_provider_review_bundle_counts: Record<string, number>;
    package_review_choice_measurements: {
      first_follow_up: number;
      changed: number;
      retained: number;
      deferred_follow_up: number;
      missing_baseline: number;
      repeated_follow_up: number;
    };
    reviewed_provider_review_bundle_current_status_counts: Record<string, number>;
    outcomes_by_source_class: Record<string, {
      results: Record<string, number>;
      source_checks: Record<string, number>;
      metrics_reconciliation: Record<string, number>;
    }>;
    outcomes_after_review_effect: Record<string, Record<string, Record<string, number>>>;
    cohort_calibration_by_source_class: Record<string, {
      latest_record_count: number;
      eligible_binary_outcome_count: number;
      confirmed_count: number;
      reversed_count: number;
      excluded_unverified_source_count: number;
      excluded_nonbinary_result_count: number;
      confirmed_rate: number | null;
      wilson_95: { lower: number; upper: number } | null;
    }>;
    operator_choice_after_reported_metrics: Record<string, number>;
  }>;
};
export type DecisionFeedbackExport = {
  schema: "aetherstack.decision-feedback-export/1";
  schema_version: 1;
  tenant_id: string;
  report: DecisionFeedbackReport;
  report_canonical_json: string;
  report_sha256: string;
  audit_event: {
    audit_id: number;
    occurred_at: string;
    actor_sub: string;
    tenant_id: string;
    action: "decision_record.feedback_report.export";
    record_id: null;
    previous_hash: string;
    event_hash: string;
    details: { report_sha256: string; report_schema_version: 1 };
  } | null;
  artifact_sha256: string;
};
export type DecisionFeedbackAuditProof = {
  schema: "aetherstack.decision-feedback-audit-proof/1";
  schema_version: 1;
  tenant_id: string;
  report_sha256: string;
  audit_event: NonNullable<DecisionFeedbackExport["audit_event"]>;
  predecessor: { audit_id: number; event_hash: string };
  current_chain_head: { audit_id: number; event_hash: string };
  audit_chain_event_count: number;
  local_chain_verified: true;
  issuer_authenticated: false;
  independently_anchored: false;
  anti_rollback_protection: false;
  proof_sha256: string;
};
export async function exportDecisionFeedbackReport(): Promise<DecisionFeedbackExport> {
  const response = await apiFetch(base + "api/v1/decision-records/feedback-report/export");
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Unable to export tenant feedback report (" + response.status + ")");
  }
  return response.json() as Promise<DecisionFeedbackExport>;
}
export async function readDecisionFeedbackAuditProof(
  auditId: number,
  reportSha256: string,
): Promise<DecisionFeedbackAuditProof> {
  const query = new URLSearchParams({ report_sha256: reportSha256 });
  const response = await apiFetch(
    base + `api/v1/decision-records/feedback-report/audit-proofs/${encodeURIComponent(auditId)}?${query}`,
  );
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Unable to verify tenant feedback audit proof (" + response.status + ")");
  }
  return response.json() as Promise<DecisionFeedbackAuditProof>;
}
export function readDecisionFeedbackReport(): Promise<DecisionFeedbackReport | undefined> {
  return live<DecisionFeedbackReport>("decision-records/feedback-report");
}
export async function read<T>(path: string): Promise<T> {
  if (offline) {
    const response = await fetch(
      base + "static-data/" + path.replaceAll("/", "-") + ".json",
    );
    if (!response.ok) throw Error("Unable to load offline snapshot for " + path);
    return response.json() as Promise<T>;
  }
  const value = await live<T>(path);
  if (value !== undefined) return value;
  throw Error("Workbench API route is unavailable for " + path + ".");
}
export async function readFederatedEvidenceReport(): Promise<{
  report: FederatedEvidenceReport;
  source: "live" | "snapshot";
} | undefined> {
  if (offline) {
    try {
      const response = await fetch(base + "static-data/evidence-federated-report.json");
      if (!response.ok) return undefined;
      return { report: await response.json(), source: "snapshot" };
    } catch {
      return undefined;
    }
  }
  const current = await live<FederatedEvidenceReport>("evidence/federated-report");
  if (current) return { report: current, source: "live" };
  return undefined;
}
export function readFederatedExportStatus(): Promise<FederatedExportStatus | undefined> {
  return live<FederatedExportStatus>("evidence/federated-export-status");
}
export function readTrialReadiness(): Promise<TrialReadinessReport | undefined> {
  return live<TrialReadinessReport>("trial/readiness");
}
export type SignerRotationLifecycleView = {
  available: boolean;
  reason?: string;
  snapshot_sha256?: string;
  captured_at?: string;
  lifecycle_review?: { keys?: Array<Record<string, unknown>>; generations?: unknown[]; lineage_findings?: unknown[] };
  reconciliation?: {
    current_snapshot_acknowledged: boolean;
    current_acknowledgement?: { approver_id: string; disposition: string; receipt_id: string } | null;
    stale_acknowledgements: Array<{ approver_id: string; disposition: string; receipt_id: string }>;
    unverified_indexed_acknowledgements: Array<unknown>;
  };
  feedback_anchor_transition_review?: {
    transitions?: Array<{
      transition_id: string;
      transition_sha256: string;
      sequence: number;
      previous_custodian_id: string;
      successor_custodian_id: string;
      reviewer_id_claim: string;
      effective: boolean;
    }>;
    transition_count: number;
    all_signatures_verified: boolean;
    chain_continuity_verified: boolean;
    reviewer_identity_independently_verified: false;
    anchor_key_activated: false;
    production_access_granted: false;
    authorization_changed: false;
  } | null;
  policy_activation_observed: false;
  production_access_granted: false;
  authorization_changed: false;
};
export function readSignerRotationLifecycleView(): Promise<SignerRotationLifecycleView | undefined> {
  return live<SignerRotationLifecycleView>("governance/signer-rotation-lifecycle");
}
export type TrialReadinessEvidenceReference = {
  audit_id: number;
  occurred_at: string;
  actor_sub: string;
  record_id: string;
  protocol_sha256: string;
  field_name: string;
  owner: string;
  evidence_reference: string;
  evidence_sha256: string;
  rationale: string;
  authorization_role: string;
  source_check_status: string;
  source_bytes_verified: boolean;
  data_rights_verified: false;
  held_out_execution_authorized: false;
};
export type TrialReadinessEvidenceReferenceReport = {
  protocol_sha256: string;
  references: TrialReadinessEvidenceReference[];
  coverage: Array<{
    field_name: string;
    owner: string;
    guidance: string;
    reference_count: number;
    latest_source_check_status: string;
    latest_source_bytes_verified: boolean;
    latest_audit_id: number | null;
  }>;
  coverage_summary: {
    open_owner_actions: number;
    actions_with_references: number;
    actions_without_references: number;
    latest_byte_pins_verified: number;
    latest_byte_pins_unverified: number;
    historical_references: number;
  };
  can_record_owners: string[];
  data_rights_verified: false;
  held_out_execution_authorized: false;
  note: string;
};
export type TrialReadinessHandoffAcknowledgement = {
  protocol_sha256: string;
  handoff_sha256: string;
  disposition: "reviewed";
  rationale: string;
};
export type TrialReadinessHandoffAcknowledgementReport = {
  protocol_sha256: string;
  current_handoff_sha256: string;
  can_acknowledge: boolean;
  acknowledgements: Array<TrialReadinessHandoffAcknowledgement & {
    audit_id: number;
    occurred_at: string;
    actor_sub: string;
    authorization_role: string;
    is_current: boolean;
  }>;
  data_rights_verified: false;
  held_out_execution_authorized: false;
};
export type TrialReadinessHandoffChangeSummary = {
  status: "no_acknowledgement" | "current" | "changed_since_review";
  acknowledgement: { audit_id: number; actor_sub: string; occurred_at: string; protocol_sha256: string; handoff_sha256: string; is_current: boolean } | null;
  current_protocol_sha256: string;
  current_handoff_sha256: string;
  change_count: number;
  changes: Array<{ category: string; field_name?: string; owner?: string; before?: unknown; after?: unknown; [key: string]: unknown }>;
  data_rights_verified: false;
  held_out_execution_authorized: false;
};
export function readTrialReadinessEvidenceReferences(): Promise<TrialReadinessEvidenceReferenceReport | undefined> {
  return apiFetch(base + "api/v1/trial/readiness/evidence-references").then(async (response) => {
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw Error(payload.detail || "Unable to load readiness evidence references (" + response.status + ")");
    }
    return response.json();
  });
}
export async function fetchTrialReadinessHandoff(): Promise<Blob> {
  const response = await apiFetch(base + "api/v1/trial/readiness/handoff");
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Unable to export readiness coordinator handoff (" + response.status + ")");
  }
  return response.blob();
}
export async function readTrialReadinessHandoff(): Promise<{ protocol_sha256: string; handoff_sha256: string }> {
  const response = await apiFetch(base + "api/v1/trial/readiness/handoff");
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Unable to read readiness handoff (" + response.status + ")");
  }
  return response.json();
}
export function readTrialReadinessHandoffAcknowledgements(): Promise<TrialReadinessHandoffAcknowledgementReport> {
  return apiFetch(base + "api/v1/trial/readiness/handoff/acknowledgements").then(async (response) => {
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw Error(payload.detail || "Unable to load coordinator acknowledgements (" + response.status + ")");
    }
    return response.json();
  });
}
export function readTrialReadinessHandoffChangeSummary(): Promise<TrialReadinessHandoffChangeSummary> {
  return apiFetch(base + "api/v1/trial/readiness/handoff/change-summary").then(async (response) => {
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw Error(payload.detail || "Unable to load handoff change summary (" + response.status + ")");
    }
    return response.json();
  });
}
export async function fetchTrialReadinessHandoffChangePacket(): Promise<Blob> {
  const response = await apiFetch(base + "api/v1/trial/readiness/handoff/change-packet");
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Unable to export handoff change packet (" + response.status + ")");
  }
  return response.blob();
}
export async function recordTrialReadinessHandoffAcknowledgement(input: TrialReadinessHandoffAcknowledgement) {
  const response = await apiFetch(base + "api/v1/trial/readiness/handoff/acknowledgements", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Coordinator acknowledgement rejected (" + response.status + ")");
  }
  return response.json();
}
export async function recordTrialReadinessEvidenceReference(input: {
  protocol_sha256: string;
  field_name: string;
  owner: string;
  evidence_reference: string;
  evidence_sha256: string;
  rationale: string;
}): Promise<TrialReadinessEvidenceReference> {
  const response = await apiFetch(base + "api/v1/trial/readiness/evidence-references", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Readiness evidence reference rejected (" + response.status + ")");
  }
  return response.json();
}
export type TrialReview = {
  id: string;
  title: string;
  required_role: string;
  status: "open" | "satisfied" | "accepted_exception" | "expired" | "protocol_invalid";
  recorded_status: "open" | "satisfied" | "accepted_exception";
  review_scope: string | null;
  expires_at: string | null;
  rationale: string | null;
  evidence_reference: string | null;
  evidence_sha256: string | null;
  protocol_sha256: string | null;
  protocol_integrity: "verified" | "invalid" | null;
  actor_sub: string | null;
  occurred_at: string | null;
  authorization_role: string | null;
  can_record: boolean;
  evidence_bytes_verified: false;
};
export type TrialReviewReport = {
  reviews: TrialReview[];
  data_rights_verified: false;
  held_out_execution_authorized: false;
  note: string;
};
export function readTrialReviews(): Promise<TrialReviewReport | undefined> {
  return live<TrialReviewReport>("trial/reviews");
}
export async function recordTrialReviewAttestation(
  gateId: string,
  attestation: {
    status: "satisfied" | "accepted_exception" | "open";
    rationale: string;
    review_scope?: string;
    expires_at?: string;
    evidence_reference?: string;
    evidence_sha256?: string;
    protocol_sha256?: string;
  },
): Promise<TrialReview> {
  const response = await apiFetch(base + "api/v1/trial/reviews/" + encodeURIComponent(gateId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(attestation),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Trial review rejected (" + response.status + ")");
  }
  return response.json();
}
export type EvidenceOriginMapping = {
  status: string;
  recorded_status: "attested" | "revoked";
  source_reference: string;
  source_sha256: string;
  evidence_origin: "synthetic" | "public" | "operator_supplied";
  rights_scope: "permitted_within_scope" | "restricted" | "not_permitted";
  review_scope: string;
  protocol_sha256: string;
  rationale: string;
  expires_at?: string;
  approval_reference?: string;
  approval_sha256?: string;
  actor_sub: string;
  occurred_at: string;
  authorization_role: string;
  source_bytes_verified: boolean;
  frozen_protocol_integrity: string;
  mapping_claim_attested: boolean;
  data_rights_verified: false;
};
export type EvidenceOriginMappingReport = {
  mappings: EvidenceOriginMapping[];
  can_record: boolean;
  data_rights_verified: false;
  held_out_execution_authorized: false;
  production_access_granted: false;
  note: string;
};
export function readEvidenceOriginMappings(): Promise<EvidenceOriginMappingReport | undefined> {
  return live<EvidenceOriginMappingReport>("trial/evidence-origin-mappings");
}
export async function recordEvidenceOriginMapping(body: unknown): Promise<EvidenceOriginMapping> {
  const response = await apiFetch(base + "api/v1/trial/evidence-origin-mappings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Evidence-origin mapping rejected (" + response.status + ")");
  }
  return response.json();
}
export type ProductionGate = {
  id: string;
  title: string;
  required_role: string;
  status: "open" | "satisfied" | "accepted_exception" | "expired";
  recorded_status: "open" | "satisfied" | "accepted_exception";
  review_scope: string | null;
  expires_at: string | null;
  rationale: string | null;
  evidence_reference: string | null;
  evidence_sha256: string | null;
  actor_sub: string | null;
  occurred_at: string | null;
  can_record: boolean;
  evidence_bytes_verified: false;
};
export async function readProductionGates(): Promise<{
  gates: ProductionGate[];
  production_access_granted: false;
  note: string;
} | undefined> {
  return live("production-gates");
}
export async function recordProductionGateAttestation(
  gateId: string,
  attestation: {
    status: "satisfied" | "accepted_exception" | "open";
    rationale: string;
    review_scope?: string;
    expires_at?: string;
    evidence_reference?: string;
    evidence_sha256?: string;
  },
): Promise<ProductionGate> {
  const response = await apiFetch(base + "api/v1/production-gates/" + encodeURIComponent(gateId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(attestation),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Gate review rejected (" + response.status + ")");
  }
  return response.json();
}
export type RestoreAcceptanceStageId =
  | "archive_custody"
  | "audit_checkpoint_custody"
  | "tenant_identity_mapping"
  | "isolated_service_restore"
  | "data_rights_separation"
  | "decision_owner_acceptance";
export type RestoreAcceptanceEvent = {
  audit_id: number;
  restore_id: string;
  stage: RestoreAcceptanceStageId;
  status: "accepted" | "blocked";
  rationale: string;
  review_scope: string;
  evidence_reference: string;
  evidence_sha256: string;
  authorization_role: string;
  actor_sub: string;
  occurred_at: string;
};
export type RestoreAcceptanceStage = {
  title: string;
  required_role: string;
  can_record: boolean;
  status: "open" | "accepted" | "blocked";
  authorization_role?: string;
  audit_id?: number;
  actor_sub?: string;
  occurred_at?: string;
  rationale?: string;
  review_scope?: string;
  evidence_reference?: string;
  evidence_sha256?: string;
};
export type RestoreAcceptanceReport = {
  restore_id: string;
  tenant_id: string;
  events: RestoreAcceptanceEvent[];
  stages: Record<RestoreAcceptanceStageId, RestoreAcceptanceStage>;
  owner_checklist_complete: boolean;
  production_access_granted: false;
  held_out_execution_authorized: false;
  note: string;
};
export function readRestoreAcceptance(restoreId: string): Promise<RestoreAcceptanceReport | undefined> {
  return live<RestoreAcceptanceReport>("restore-acceptances/" + encodeURIComponent(restoreId));
}
export async function exportRestoreAcceptancePacket(restoreId: string): Promise<Blob> {
  const response = await apiFetch(
    base + "api/v1/restore-acceptances/" + encodeURIComponent(restoreId) + "/packet",
  );
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Restore packet export rejected (" + response.status + ")");
  }
  return response.blob();
}
export async function recordRestoreAcceptance(
  restoreId: string,
  stage: RestoreAcceptanceStageId,
  attestation: {
    status: "accepted" | "blocked";
    rationale: string;
    review_scope: string;
    evidence_reference: string;
    evidence_sha256: string;
  },
): Promise<RestoreAcceptanceReport> {
  const response = await apiFetch(
    base + "api/v1/restore-acceptances/" + encodeURIComponent(restoreId) + "/" + encodeURIComponent(stage),
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(attestation) },
  );
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Restore acceptance rejected (" + response.status + ")");
  }
  return response.json();
}
export const defaults = (lab: Lab): Params =>
  Object.fromEntries(
    Object.entries(lab.fields).map(([k, f]) => [k, f.default]),
  );
export async function simulate(
  id: string,
  lab: Lab,
  params: Params,
): Promise<Result> {
  const result = await live<Result>("labs/" + id + "/simulate", { params });
  if (result) return result;
  if (!offline) throw Error("Workbench API route is unavailable for lab simulation " + id + ".");
  const reference = scenario(id, defaults(lab)).metrics;
  const { metrics, breakpoints } = scenario(id, params);
  return {
    series: Object.entries(metrics).map(([metric, simulated]) => ({
      metric,
      simulated,
      baseline: reference[metric],
    })),
    breakpoints,
    takeaway: lab.report.takeaway,
  };
}
export async function calculate(params: Params) {
  const result = await live<Calculation>("vision/flywheel-calc", params);
  if (result) return result;
  if (!offline) throw Error("Workbench API route is unavailable for the flywheel calculation.");
  return flywheel(params);
}

export type MiddlewareObservabilitySnapshot = {
  requests_total: number;
  errors_total: number;
  client_errors_total: number;
  rate_limited_total: number;
  traceparent_propagated_total: number;
  traceparent_generated_total: number;
  rate_limit_rps: number;
  last_trace_id: string | null;
  last_traceparent: string | null;
};

export async function getMiddlewareObservability(): Promise<MiddlewareObservabilitySnapshot | undefined> {
  if (offline) return undefined;
  let response: Response;
  try {
    response = await apiFetch(base + "api/v1/observability/middleware");
  } catch {
    throw Error("Unable to reach Workbench API for observability/middleware. Check the service and retry.");
  }
  if (response.status === 404) return undefined;
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw Error(
      "Workbench API returned a non-JSON response for observability/middleware (" + response.status + ").",
    );
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Request rejected (" + response.status + ")");
  }
  const data = (await response.json()) as Omit<
    MiddlewareObservabilitySnapshot,
    "last_trace_id" | "last_traceparent"
  >;
  return {
    ...data,
    last_trace_id: response.headers.get("x-aetherstack-trace-id"),
    last_traceparent: response.headers.get("traceparent"),
  };
}

export type EngineKind = "vllm" | "sglang" | "unknown";

export type EngineSnapshotPayload = {
  metrics_text: string;
  engine_kind?: EngineKind | null;
  label_filter?: Record<string, string> | null;
  kv_transfer_ms?: number | null;
  prefill_ms?: number | null;
  kv_pressure_threshold?: number;
  waiting_queue_threshold?: number;
  ttft_slo_ms?: number;
  max_waiting_requests?: number;
  max_kv_cache_utilization?: number;
  max_avg_ttft_ms?: number;
};

export type EngineTelemetrySnapshot = {
  running: number;
  waiting: number;
  kv_cache_utilization: number | null;
  prefix_cache_hit_rate: number | null;
  avg_ttft_ms: number | null;
  engine_kind: EngineKind;
  raw_metrics_parsed: number;
};

export type DisaggregationRecommendation = {
  mode: "colocated" | "disaggregated";
  reasons: string[];
  engine_kind: EngineKind;
};

export type RlvrPreemptionDecision = {
  preempt: boolean;
  reasons: string[];
  engine_kind: EngineKind;
};

export type EngineSnapshotResponse = {
  tenant_id: string;
  read_only: true;
  snapshot: EngineTelemetrySnapshot;
  disaggregation: DisaggregationRecommendation;
  rlvr_preemption: RlvrPreemptionDecision;
};

export function ingestEngineSnapshot(
  payload: EngineSnapshotPayload,
): Promise<EngineSnapshotResponse | undefined> {
  return live<EngineSnapshotResponse>("telemetry/engine-snapshot", payload);
}

export type ShadowTokenPricing = {
  prompt_usd_per_1m: number;
  completion_usd_per_1m: number;
  tool_call_usd?: number;
};

export type ShadowArmPricing = {
  primary: ShadowTokenPricing;
  candidate: ShadowTokenPricing;
};

export type ShadowObservationPayload = {
  status_code: number;
  prompt_tokens: number;
  completion_tokens: number;
  ttft_ms: number;
  tpot_ms: number;
  retry_count?: number;
  tool_calls?: number;
  guardrail_blocked?: boolean;
  retry_prompt_tokens?: number | null;
  retry_completion_tokens?: number | null;
  guardrail_blocked_prompt_tokens?: number;
  guardrail_blocked_completion_tokens?: number;
  pricing?: ShadowTokenPricing | null;
};

export type PairedShadowObservationPayload = {
  request_id: string;
  primary: ShadowObservationPayload;
  candidate: ShadowObservationPayload;
};

export type ShadowCircuitBreakerBudget = {
  max_p95_ttft_ms: number;
  max_cost_multiplier: number;
  max_guardrail_block_rate: number;
  max_error_rate: number;
};

export type ShadowEvaluatePayload = {
  primary_policy_id: string;
  candidate_policy_id: string;
  observations: PairedShadowObservationPayload[];
  pricing?: ShadowArmPricing | ShadowTokenPricing | null;
  budget?: ShadowCircuitBreakerBudget | null;
  experiment_id?: string | null;
  bootstrap_resamples?: number;
  bootstrap_seed?: number;
};

export type ShadowConfidenceInterval = {
  point: number;
  lower: number;
  upper: number;
  level: number;
};

export type ShadowArmSummary = {
  request_count: number;
  success_count: number;
  error_count: number;
  error_rate: number;
  guardrail_block_count: number;
  guardrail_block_rate: number;
  success_rate_wilson_95: ShadowConfidenceInterval;
  total_retries: number;
  total_tool_calls: number;
  total_tokens: number;
  wasted_tokens: number;
  base_cost_usd: number;
  retry_wasted_cost_usd: number;
  guardrail_wasted_cost_usd: number;
  wasted_cost_usd: number;
  total_cost_usd: number;
  mean_cost_per_request_usd: number;
  cost_per_successful_request_usd: number | null;
  ttft_p50_ms: number;
  ttft_p95_ms: number;
  tpot_p50_ms: number;
  tpot_p95_ms: number;
};

export type ShadowDecisionPacket = {
  schema_version: 1;
  packet_kind: "shadow_decision_comparison";
  tenant_id: string;
  tenant_namespace: string;
  experiment_id: string;
  pair_count: number;
  evidence_status: "shadow_synthetic";
  claims_allowed: false;
  data_rights_authorized: false;
  held_out_execution_authorized: false;
  production_authorized: false;
  independent_custody_verified: false;
  authorization_gates: {
    data_rights_authorized: false;
    held_out_execution_authorized: false;
    production_authorized: false;
    independent_custody_verified: false;
  };
  pricing: {
    primary: ShadowTokenPricing;
    candidate: ShadowTokenPricing;
  };
  primary: ShadowArmSummary;
  candidate: ShadowArmSummary;
  comparison: {
    total_cost_delta_usd: number;
    cost_multiplier: number | null;
    cost_delta_per_request_normal_95_usd: ShadowConfidenceInterval;
    cost_delta_per_request_bootstrap_95_usd: ShadowConfidenceInterval;
    success_rate_delta: number;
    ttft_p95_delta_ms: number;
    tpot_p95_delta_ms: number;
  };
  circuit_breaker: {
    circuit_breaker_tripped: boolean;
    rollback_recommended: boolean;
    breached_budgets: string[];
    breach_details: Record<string, { observed: number | null; threshold: number }>;
    budgets: ShadowCircuitBreakerBudget;
  };
  content_sha256: string;
};

export function evaluateShadowPolicy(
  payload: ShadowEvaluatePayload,
): Promise<ShadowDecisionPacket | undefined> {
  return live<ShadowDecisionPacket>("shadow/evaluate", payload);
}

export type PlatformStorageDiagnostics = {
  active_backend: "sqlite_local" | "postgres_rls";
  postgres_dsn_configured: boolean;
  rls_ddl_path: string;
  rls_ddl_exists: boolean;
  rls_ddl_valid: boolean;
  passed: boolean;
  checked_tables: string[];
  missing_invariants: string[];
};

export type PlatformMiddlewareDiagnostics = {
  w3c_traceparent_enabled: boolean;
  rate_limit_rps: number;
  counters: {
    requests_total: number;
    errors_total: number;
    client_errors_total: number;
    rate_limited_total: number;
    traceparent_propagated_total: number;
    traceparent_generated_total: number;
    rate_limit_rps: number;
  };
};

export type PlatformPlaneSummary = {
  plane: number;
  id: string;
  name: string;
  local_port: number | null;
  artifacts: Record<string, boolean>;
};

export type PlatformGovernanceGates = {
  production_authorized: false;
  claims_allowed: false;
  external_idp_verified: false;
  external_worm_custody_verified: false;
  held_out_workload_executed: false;
};

export type PlatformDiagnosticsResponse = {
  status: string;
  storage: PlatformStorageDiagnostics;
  middleware: PlatformMiddlewareDiagnostics;
  planes: PlatformPlaneSummary[];
  deploy_artifacts: Record<string, boolean>;
  governance_gates: PlatformGovernanceGates;
  response_traceparent: string | null;
  response_trace_id: string | null;
};

export async function getPlatformDiagnostics(): Promise<PlatformDiagnosticsResponse | undefined> {
  if (offline) return undefined;
  let response: Response;
  try {
    response = await apiFetch(base + "api/v1/platform/diagnostics");
  } catch {
    throw Error("Unable to reach Workbench API for platform/diagnostics. Check the service and retry.");
  }
  if (response.status === 404) return undefined;
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw Error(
      "Workbench API returned a non-JSON response for platform/diagnostics (" + response.status + ").",
    );
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Error(payload.detail || "Request rejected (" + response.status + ")");
  }
  const data = (await response.json()) as Omit<
    PlatformDiagnosticsResponse,
    "response_traceparent" | "response_trace_id"
  >;
  return {
    ...data,
    response_traceparent: response.headers.get("traceparent"),
    response_trace_id: response.headers.get("x-aetherstack-trace-id"),
  };
}

export type PublishingDocumentArtifact = {
  md_path: string;
  html_path: string;
  launch_url: string;
  md_sha256: string;
  html_sha256: string;
  md_bytes: number;
  html_bytes: number;
};

export type PublishingSlidesArtifact = PublishingDocumentArtifact & {
  slide_count: number;
};

export type PublishingAtlasArtifact = {
  path: string;
  sha256: string;
  bytes: number;
};

export type PublishingIllustrationArtifact = {
  filename: string;
  path: string;
  url: string;
  sha256: string;
  bytes: number;
};

export type PublishingManifestResponse = {
  status: string;
  whitepaper: PublishingDocumentArtifact;
  slides: PublishingSlidesArtifact;
  sota_atlas: PublishingAtlasArtifact;
  illustrations: PublishingIllustrationArtifact[];
  validation: {
    ok: boolean;
    error_count: number;
  };
  governance_gates: PlatformGovernanceGates;
};

export function getPublishingManifest(): Promise<PublishingManifestResponse | undefined> {
  return live<PublishingManifestResponse>("publishing/manifest");
}
