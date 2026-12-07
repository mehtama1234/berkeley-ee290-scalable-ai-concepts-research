import { TradeoffChart } from "../components/TradeoffChart";
import { BreakpointBanner } from "../components/BreakpointBanner";
import { useState } from "react";
import { defaults, simulate, href, doc, readLab09RuntimePinReviewStatus } from "../api/client";
import type { Params, Lab, Vision } from "../api/types";
import {
  Title,
  LimitBadge,
  label,
  pretty,
  useResult,
} from "../components/shared";

const presets: Record<string, Params> = {
  lab01: { batch_M: 1 },
  lab02: { seq_len: 262144, routing_skew: 4 },
  lab03: { tp_crosses_node: true, microbatches_M: 8 },
  lab04: { epochs: 16, serving_tokens_T: 0.1 },
  lab05: { prompt_pass_rate: 0.05, max_tail_tokens: 32768 },
  lab06: { kv_link_gbps: 10, router_cores: 1 },
  lab07: { steps_T: 50, step_reliability_p: 0.7 },
  lab08: { use_tar: false, enable_guardrails: false, enable_sandbox: false },
  lab09: { test_time_samples: 1, verifier_noise_penalty_pct: 75 },
};
function Experiment({
  id,
  lab,
  theme,
}: {
  id: string;
  lab: Lab;
  theme?: string;
}) {
  const [params, set] = useState<Params>(() => defaults(lab)),
    result = useResult(() => simulate(id, lab, params), [id, params]);
  return (
    <>
      <section>
        <LimitBadge name={lab.report.fundamental_limit} />
        <h2>{lab.report.topic}</h2>
        <div className="split">
          <div>
            {Object.entries(lab.fields).map(([k, f]) => (
              <label className="parameter" key={k}>
                {label(k)}
                {f.type === "boolean" ? (
                  <input
                    type="checkbox"
                    checked={!!params[k]}
                    onChange={(e) => set({ ...params, [k]: e.target.checked })}
                  />
                ) : (
                  <>
                    <output>{pretty(Number(params[k]))}</output>
                    <input
                      aria-label={k}
                      type="range"
                      min={f.minimum}
                      max={f.maximum}
                      step={f.step}
                      value={Number(params[k])}
                      onChange={(e) =>
                        set({ ...params, [k]: Number(e.target.value) })
                      }
                    />
                  </>
                )}
              </label>
            ))}
            <div className="controls">
              <button onClick={() => set({ ...defaults(lab), ...presets[id] })}>
                Trigger breakpoint preset
              </button>
              <button onClick={() => set(defaults(lab))}>
                Reset to verified baseline
              </button>
            </div>
          </div>
          <div>{result && <TradeoffChart series={result.series} />}</div>
        </div>
        {result && result.breakpoints.length > 0 && (
          <BreakpointBanner alerts={result.breakpoints} />
        )}
      </section>
      <section>
        <h2>Verified baseline takeaway</h2>
        <p>{lab.report.takeaway}</p>
        {theme ? <><a href={href("/learn?theme=" + theme)}>MML brief</a> ·{" "}
        <a href={doc(theme + ".md")}>Deep survey</a></> : <>
          <p>Cross-plane Horizon 3 scenario. Inputs are assumptions; this output is a mechanism simulation, not measured evaluation or deployment evidence.</p>
          {lab.report.evidence && <div aria-label="Lab 09 evidence status">
            <h3>Evidence status: {lab.report.evidence.status.replaceAll("_", " ")}</h3>
            <p>Production claims allowed: {lab.report.evidence.production_claims_allowed ? "yes" : "no"}.</p>
            <h4>Default evidence by input</h4>
            <ul>{lab.report.evidence.default_evidence.map((item) => <li key={item.parameter}>
              <strong>{item.parameter}: {item.default_value}</strong> · {item.status.replaceAll("_", " ")}. {item.source && item.sha256
                ? <><code>{item.source}</code> · SHA-256 <code>{item.sha256}</code>. </>
                : <>No source pin. </>}{item.scope}
            </li>)}</ul>
            <h4>Source pins and scope</h4>
            <ul>{lab.report.evidence.source_pins.map((pin) => <li key={pin.sha256}>
              <code>{pin.source}</code> · SHA-256 <code>{pin.sha256}</code>. {pin.claim_scope}
            </li>)}</ul>
            <h4>Reviewed vendor source</h4>
            <ul>{lab.report.evidence.checked_sources.map((source) => <li key={source.sha256}>
              <strong>{source.status.replaceAll("_", " ")}: {source.title}</strong> ({source.sku}); reports {source.reported_memory_bandwidth_gb_s.toLocaleString()} GB/s. <a href={source.upstream}>NVIDIA source</a>. <code>{source.source}</code> · SHA-256 <code>{source.sha256}</code>. {source.scope_note}
            </li>)}</ul>
            <h4>Unverified assumptions</h4>
            <ul>{lab.report.evidence.unverified_assumptions.map((item) => <li key={item.parameter}>
              <strong>{item.parameter}</strong> ({item.values}). Required next evidence: {item.required_evidence}
            </li>)}</ul>
            {lab.report.evaluation_contract && <>
              <h3>Matched evaluation: {lab.report.evaluation_contract.status.replaceAll("_", " ")}</h3>
              <p>{lab.report.evaluation_contract.calibration_scope}</p>
              <p><strong>Confirmatory outcome:</strong> {lab.report.evaluation_contract.confirmatory_primary_outcome}</p>
              <p><strong>Uncertainty:</strong> {lab.report.evaluation_contract.uncertainty_method}</p>
              <p>Data rights verified: {String(lab.report.evaluation_contract.data_rights_verified)}. Held-out execution authorized: {String(lab.report.evaluation_contract.held_out_execution_authorized)}. Production claims allowed: {String(lab.report.evaluation_contract.production_claims_allowed)}.</p>
              <a href={doc("LAB09-MATCHED-EVALUATION-PROTOCOL.md")}>Open matched evaluation protocol</a>
            </>}
          </div>}
        </>}
      </section>
    </>
  );
}

function Lab09TrustPinStatus() {
  const status = useResult(() => readLab09RuntimePinReviewStatus(), []);
  return <section aria-label="Lab 09 runtime pin review status">
    <h2>Runtime trust review · operator status</h2>
    {!status ? <p role="status">Live backend trust status is unavailable in offline mode.</p> :
      status.status === "unconfigured" ? <p role="status">No externally pinned calibration estimate is configured for this Workbench.</p> :
      status.status !== "externally_pinned_report" ? <p role="status">The configured calibration estimate cannot be verified ({status.status.replaceAll("_", " ")}).</p> : <>
        <p role="status">Backend confirmed the configured report bytes and its internal artifact digest. This page does not recompute the calibration inputs.</p>
        <dl>
          <div><dt>Estimate SHA-256</dt><dd><code>{status.estimate_sha256}</code></dd></div>
          <div><dt>Deployment owner</dt><dd>{status.deployment_owner_id || "not recorded"}</dd></div>
          <div><dt>Deployment policy</dt><dd>{status.deployment_policy_signature_verified ? "signature verified" : "not verified"} · <code>{status.deployment_policy_sha256 || "not recorded"}</code></dd></div>
          <div><dt>Current checkpoint head</dt><dd>{status.checkpoint_current_registry_head_matched ? "matched" : "not matched"}</dd></div>
          <div><dt>Policy succession</dt><dd>{status.deployment_policy_succession_pin_matched ? `sequence ${status.deployment_policy_sequence} matched` : "not pinned"} · previous <code>{status.deployment_policy_previous_sha256 || "none"}</code></dd></div>
          <div><dt>Successor registry</dt><dd>{status.deployment_policy_registry_current_head_matched ? `current head matched, ${status.deployment_policy_registry_entry_count} entries` : "not verified in this report"} · <code>{status.deployment_policy_registry_sha256 || "not pinned"}</code></dd></div>
          <div><dt>Signed succession checkpoint</dt><dd>{status.deployment_policy_succession_checkpoint_signature_verified && status.deployment_policy_succession_checkpoint_current_head_matched ? `sequence ${status.deployment_policy_succession_checkpoint_sequence} · ${status.deployment_policy_succession_checkpoint_owner_id}` : "not included in this report"} · <code>{status.deployment_policy_succession_checkpoint_sha256 || "not pinned"}</code></dd></div>
          <div><dt>Current-head pin</dt><dd>{status.deployment_policy_succession_head_pin_read_only_mount_verified ? "verified on read-only mount" : "not verified on read-only mount"} · <code>{status.deployment_policy_succession_head_pin_sha256 || "not pinned"}</code></dd></div>
        </dl>
        <p>This is a report-integrity summary. It does not authenticate trust-root origin or grant workload, held-out, or production access.</p>
      </>}
    <p>Trust-root origin: no · Registry origin: no · Checkpoint origin: no · Head-pin origin: no · Rollback protection: not verified · Held-out: no · Production: no</p>
  </section>;
}
export function TradeoffLabPage({
  labs,
  vision,
  initial,
}: {
  labs: Record<string, Lab>;
  vision: Vision;
  initial: string | null;
}) {
  const [id, set] = useState(initial && initial in labs ? initial : "lab01");
  const plane = vision.planes.find((p) =>
    p.lab_ids.some((l) => l.startsWith(id)),
  );
  const theme = plane
    ? plane.theme_slugs[plane.lab_ids.findIndex((l) => l.startsWith(id))]
    : undefined;
  return (
    <>
      <Title section="Simulation workspace" title="Zero-GPU tradeoff lab" />
      <div className="controls">
        {Object.keys(labs).map((k) => (
          <button key={k} aria-pressed={k === id} onClick={() => set(k)}>
            Lab {k.slice(3)}
          </button>
        ))}
      </div>
      <Experiment key={id} id={id} lab={labs[id]} theme={theme} />
      {id === "lab09" && <Lab09TrustPinStatus />}
    </>
  );
}
