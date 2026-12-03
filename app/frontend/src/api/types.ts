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
