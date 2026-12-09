export type Params = Record<string, number | boolean>;
export interface Health {
  sha256_integrity_ok: boolean;
  papers_count: number;
  labs_count: number;
  mml_count: number;
  course_pdf_count: number;
  repo_commit: string;
}
export interface Paper {
  id: string;
  title: string;
  year: number;
  venue: string;
  url: string;
  theme_slug: string;
  lens: string;
  fundamental_limit: string;
  product_plane: string;
  what_changed: string;
  verified_delta: string;
  breakpoint_condition: string;
  pinned_local_source: string;
  source_sha256: string;
  inspection_scope: string;
}
export interface Plane {
  id: string;
  order: number;
  name: string;
  north_star: string;
  fundamental_limits: string[];
  theme_slugs: string[];
  lab_ids: string[];
  sota_stack: string[];
  kpis: string[];
  kill_criterion: string;
}
export interface Edge {
  id: string;
  name: string;
  from_plane: string;
  to_plane: string;
  mechanism: string;
}
export interface Vision {
  handoffs: Pick<Edge, "from_plane" | "to_plane" | "mechanism">[];
  planes: Plane[];
  flywheels: Edge[];
  horizons: { name: string; goal: string }[];
}
export interface Contradiction {
  title: string;
  hype: string;
  reality: string;
  rule: string;
}
export interface Findings {
  contradictions: Contradiction[];
  by_limit: Record<string, { title: string; body: string }[]>;
}
export interface Field {
  type: string;
  minimum: number;
  maximum: number;
  step: number;
  default: number | boolean;
}
export interface Lab {
  fields: Record<string, Field>;
  report: {
    topic: string;
    takeaway: string;
    lab_id: string;
    fundamental_limit: string;
    metrics: Record<string, number | string | boolean>;
    evidence?: {
      status: string;
      production_claims_allowed: boolean;
      default_evidence: {
        parameter: string;
        default_value: string;
        numeric_value: number;
        field_name: string | null;
        status: string;
        source: string | null;
        sha256: string | null;
        scope: string;
      }[];
      source_pins: { claim_scope: string; source: string; sha256: string }[];
      checked_sources: { status: string; title: string; source: string; sha256: string; upstream: string; sku: string; reported_memory_bandwidth_gb_s: number; scope_note: string }[];
      unverified_assumptions: { parameter: string; values: string; required_evidence: string }[];
    };
    evaluation_contract?: {
      status: string;
      protocol_reference: string;
      shared_protocol_reference: string;
      calibration_scope: string;
      confirmatory_primary_outcome: string;
      uncertainty_method: string;
      data_rights_verified: boolean;
      held_out_execution_authorized: boolean;
      production_claims_allowed: boolean;
    };
  };
}
export interface Alert {
  code: string;
  message: string;
}
export interface Point {
  metric: string;
  baseline: number;
  simulated: number;
}
export interface Result {
  breakpoints: Alert[];
  series: Point[];
  takeaway: string;
}
export interface Calculation {
  bottleneck_plane: number;
  lifecycle_cost_index: number;
  p99_itl_ms: number;
  task_success_pct: number;
  tokens_per_success: number;
  recommendations: string[];
  assumptions: string;
}
export interface Summary {
  slug: string;
  title: string;
  review_status: string;
  claims_allowed: false;
  fundamental_limit: string;
}
export interface FederatedEvidenceReport {
  schema: string;
  generated_at: string;
  content_sha256: string;
  input_manifest: {
    schema: { path: string; sha256: string };
    builder_sources: { path: string; sha256: string }[];
    records: { path: string; sha256: string }[];
    import_receipts: { path: string; sha256: string }[];
    adapter_receipts: { path: string; sha256: string; status: string }[];
    imported_github_artifacts: {
      sha256: string;
      blob_sha256?: string;
      receipt_sha256?: string;
      status: string;
    }[];
  };
  limitations: string[];
  summary: {
    record_count: number;
    validated_count: number;
    invalid_count: number;
    source_verified_count: number;
    imported_count: number;
    draft_count: number;
    claims_allowed_true_count: number;
    comparison_count: number;
    non_comparable_count: number;
    decision_review_eligible_count: number;
    imported_github_artifact_count: number;
    imported_github_directly_referenced_count: number;
    imported_github_adapter_linked_count: number;
    imported_github_unreferenced_count: number;
    imported_github_invalid_count: number;
    imported_github_unsafe_entry_count: number;
    adapter_lineage_verified_count: number;
    adapter_lineage_invalid_count: number;
  };
  records: {
    record_id: string;
    evidence_class: string;
    status: string;
    import_status: string;
    adapter_lineage_status: string;
    adapter_lineage_sha256: string | null;
    source_check: { status: string; sha256?: string };
    import_source_check: { status: string; sha256?: string; reference: string } | null;
    review: { review_status: string; claims_allowed: boolean };
  }[];
  pairwise_comparisons: {
    left_record_id: string;
    right_record_id: string;
    dimensions_compatible: boolean;
    eligible_for_decision_review: boolean;
    mismatches: string[];
    eligibility_blockers: string[];
    limitations: string[];
  }[];
  imported_github_reconciliation: {
    summary: {
      artifact_count: number;
      directly_referenced_count: number;
      adapter_linked_count: number;
      unreferenced_count: number;
      invalid_count: number;
      unsafe_entry_count: number;
    };
    artifacts: {
      sha256?: string;
      blob_sha256?: string;
      receipt_sha256?: string;
      directly_referenced?: boolean;
      blob_status?: string;
      receipt_status?: string;
      status: string;
      path?: string;
    }[];
  };
}
export interface FederatedExportStatus {
  schema: "aetherstack.federated-export-status/1";
  status: "clear" | "attention";
  record_count: number;
  diagnostic_count: number;
  error_count: number;
  warning_count: number;
  alert_triggered: boolean;
  aggregate_status_sha256: string;
  read_only: true;
  claims_allowed_true_count: number;
  decision_review_eligible_count: number;
  data_rights_verified: false;
  held_out_execution_authorized: false;
}
export interface TrialReadinessReport {
  schema: "aetherstack.matched-trial-readiness/1";
  protocol: string;
  protocol_sha256: string;
  required_field_count: number;
  expected_required_field_count: number;
  completed_field_count: number;
  missing_or_placeholder_fields: string[];
  missing_required_fields: string[];
  next_actions: { field: string; owner: string; owners: string[]; guidance: string; status: "value_missing" | "definition_missing" }[];
  actions_by_owner: Record<string, { field: string; guidance: string; status: "value_missing" | "definition_missing" }[]>;
  duplicate_fields: string[];
  registration_fields_complete: boolean;
  data_rights_verified: false;
  held_out_execution_authorized: false;
  status: "incomplete" | "fields_complete_review_required";
}
export interface Packet extends Summary {
  everyday_words: string[];
  layer_1_plain_answer: string;
  familiar_situation: Record<string, string>;
  why_ladder: Record<string, string>;
  transfer: Record<string, string>;
  rubric: Record<string, string>;
  precise_terms: { term: string; plain_anchor: string }[];
  evidence: Record<string, string>;
  deep_survey: string;
  notebooklm: string[];
}
