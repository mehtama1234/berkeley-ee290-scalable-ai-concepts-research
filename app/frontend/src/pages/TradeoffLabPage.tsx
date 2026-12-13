import { TradeoffChart } from "../components/TradeoffChart";
import { BreakpointBanner } from "../components/BreakpointBanner";
import { LiveTelemetryPanel } from "../components/LiveTelemetryPanel";
import { useState } from "react";
import {
  defaults,
  simulate,
  href,
  doc,
  readLab09RuntimePinReviewStatus,
} from "../api/client";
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

const stressedPresets: Record<string, Params> = {
  lab01: { batch_M: 32, seq_len: 65536 },
  lab02: { seq_len: 196608, routing_skew: 3.1, kv_budget_gib: 24 },
  lab03: { model_params_b: 175, n_gpus: 256, microbatches_M: 16 },
  lab04: { epochs: 10, serving_tokens_T: 4 },
  lab05: { prompt_pass_rate: 0.15, max_tail_tokens: 24576, cap_tokens: 8192 },
  lab06: { kv_link_gbps: 100, prefill_ms: 520, router_cores: 2 },
  lab07: { steps_T: 32, step_reliability_p: 0.84, verifier_recall: 0.8 },
  lab08: { ft_steps: 350, use_tar: true, enable_guardrails: true, enable_sandbox: false },
  lab09: { test_time_samples: 4, verifier_noise_penalty_pct: 55, compact_attempt_cost_ratio: 0.12 },
};

const assumptionNotes: Record<string, string> = {
  lab01: "Assumes batch size amortizes HBM weight reads past the Tensor Core roofline ridge.",
  lab02: "Assumes KV compression and expert load balance keep resident state inside HBM budget.",
  lab03: "Assumes intra-node NVLink tensor parallelism and enough microbatches to hide pipeline bubbles.",
  lab04: "Assumes lifetime serving volume justifies overtraining and corpus repetition stays below decay.",
  lab05: "Assumes mid-difficulty prompts and length-capped async rollouts avoid GRPO zero-advantage waste.",
  lab06: "Assumes RDMA KV transfer stays faster than prefill compute and host routing avoids GIL stalls.",
  lab07: "Assumes step-level verification and compaction arrest exponential p^T failure compounding.",
  lab08: "Assumes defense-in-depth (TAR + guardrails + sandbox) holds under adaptive fine-tuning probes.",
  lab09: "Assumes compact-model test-time scaling plus verifier signal beats single-shot large-model cost.",
};

function paramsMatch(current: Params, target: Params): boolean {
  return Object.keys(target).every((k) => current[k] === target[k]);
}

const WILSON_Z_95 = 1.959963984540054;

function wilsonScore95(successes: number, total: number): {
  point: number;
  lower: number;
  upper: number;
} {
  if (total <= 0) return { point: 0, lower: 0, upper: 1 };
  const pHat = successes / total;
  const z2 = WILSON_Z_95 * WILSON_Z_95;
  const denom = 1 + z2 / total;
  const center = (pHat + z2 / (2 * total)) / denom;
  const margin =
    (WILSON_Z_95 *
      Math.sqrt((pHat * (1 - pHat)) / total + z2 / (4 * total * total))) /
    denom;
  return {
    point: pHat,
    lower: Math.max(0, center - margin),
    upper: Math.min(1, center + margin),
  };
}

function Experiment({
  id,
  lab,
  theme,
}: {
  id: string;
  lab: Lab;
  theme?: string;
}) {
  const baselineParams = defaults(lab);
  const stressedParams = { ...baselineParams, ...stressedPresets[id] };
  const failureParams = { ...baselineParams, ...presets[id] };

  const [params, set] = useState<Params>(() => baselineParams),
    result = useResult(() => simulate(id, lab, params), [id, params]);

  const activeRegime = paramsMatch(params, baselineParams)
    ? "nominal"
    : paramsMatch(params, stressedParams)
      ? "stressed"
      : paramsMatch(params, failureParams)
        ? "failure"
        : "custom";

  return (
    <>
      <section>
        <LimitBadge name={lab.report.fundamental_limit} />
        <h2>{lab.report.topic}</h2>

        {/* "Break the Assumption" preset bar */}
        <div
          aria-label="Break the assumption preset bar"
          style={{
            background: "var(--bg-canvas)",
            border: "1px solid var(--border-subtle)",
            borderRadius: "8px",
            padding: "12px 14px",
            marginBottom: "16px",
            display: "grid",
            gap: "8px",
          }}
        >
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
            }}
          >
            <strong style={{ fontSize: "13px", letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--tone)" }}>
              Break the Assumption · Regime Presets
            </strong>
            <span className="muted" style={{ fontSize: "12px" }}>
              Active regime: <code>{activeRegime}</code>
            </span>
          </div>
          <p style={{ margin: 0, fontSize: "13px", color: "var(--ink-muted)" }}>
            {assumptionNotes[id] ?? "Jump between nominal, stressed, and boundary-failure regimes."}
          </p>
          <div className="controls" style={{ margin: 0 }}>
            <button
              type="button"
              aria-pressed={activeRegime === "nominal"}
              onClick={() => set(baselineParams)}
            >
              Nominal (baseline)
            </button>
            <button
              type="button"
              aria-pressed={activeRegime === "stressed"}
              onClick={() => set(stressedParams)}
            >
              Stressed (near-limit)
            </button>
            <button
              type="button"
              aria-pressed={activeRegime === "failure"}
              onClick={() => set(failureParams)}
              style={{
                borderColor:
                  activeRegime === "failure"
                    ? "var(--accent-rust)"
                    : "var(--border-subtle)",
              }}
            >
              Boundary failure
            </button>
          </div>
        </div>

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
              <button onClick={() => set(failureParams)}>
                Trigger breakpoint preset
              </button>
              <button onClick={() => set(baselineParams)}>
                Reset to verified baseline
              </button>
            </div>
          </div>
          <div>
            {result && (
              <TradeoffChart
                series={result.series}
                alerts={result.breakpoints}
              />
            )}
          </div>
        </div>
        {result && result.breakpoints.length > 0 && (
          <BreakpointBanner alerts={result.breakpoints} />
        )}
      </section>
      <section>
        <h2>Verified baseline takeaway</h2>
        <p>{lab.report.takeaway}</p>
        {theme ? (
          <>
            <a href={href("/learn?theme=" + theme)}>MML brief</a> ·{" "}
            <a href={doc(theme + ".md")}>Deep survey</a>
          </>
        ) : (
          <>
            <p>
              Cross-plane Horizon 3 scenario. Inputs are assumptions; this
              output is a mechanism simulation, not measured evaluation or
              deployment evidence.
            </p>
            {lab.report.evidence && (
              <div aria-label="Lab 09 evidence status">
                <h3>
                  Evidence status:{" "}
                  {lab.report.evidence.status.replaceAll("_", " ")}
                </h3>
                <p>
                  Production claims allowed:{" "}
                  {lab.report.evidence.production_claims_allowed ? "yes" : "no"}
                  .
                </p>
                <h4>Default evidence by input</h4>
                <ul>
                  {lab.report.evidence.default_evidence.map((item) => (
                    <li key={item.parameter}>
                      <strong>
                        {item.parameter}: {item.default_value}
                      </strong>{" "}
                      · {item.status.replaceAll("_", " ")}.{" "}
                      {item.source && item.sha256 ? (
                        <>
                          <code>{item.source}</code> · SHA-256{" "}
                          <code>{item.sha256}</code>.{" "}
                        </>
                      ) : (
                        <>No source pin. </>
                      )}
                      {item.scope}
                    </li>
                  ))}
                </ul>
                <h4>Source pins and scope</h4>
                <ul>
                  {lab.report.evidence.source_pins.map((pin) => (
                    <li key={pin.sha256}>
                      <code>{pin.source}</code> · SHA-256{" "}
                      <code>{pin.sha256}</code>. {pin.claim_scope}
                    </li>
                  ))}
                </ul>
                <h4>Reviewed vendor source</h4>
                <ul>
                  {lab.report.evidence.checked_sources.map((source) => (
                    <li key={source.sha256}>
                      <strong>
                        {source.status.replaceAll("_", " ")}: {source.title}
                      </strong>{" "}
                      ({source.sku}); reports{" "}
                      {source.reported_memory_bandwidth_gb_s.toLocaleString()}{" "}
                      GB/s. <a href={source.upstream}>NVIDIA source</a>.{" "}
                      <code>{source.source}</code> · SHA-256{" "}
                      <code>{source.sha256}</code>. {source.scope_note}
                    </li>
                  ))}
                </ul>
                <h4>Unverified assumptions</h4>
                <ul>
                  {lab.report.evidence.unverified_assumptions.map((item) => (
                    <li key={item.parameter}>
                      <strong>{item.parameter}</strong> ({item.values}).
                      Required next evidence: {item.required_evidence}
                    </li>
                  ))}
                </ul>
                {lab.report.evaluation_contract && (
                  <>
                    <h3>
                      Matched evaluation:{" "}
                      {lab.report.evaluation_contract.status.replaceAll(
                        "_",
                        " ",
                      )}
                    </h3>
                    <p>{lab.report.evaluation_contract.calibration_scope}</p>
                    <p>
                      <strong>Confirmatory outcome:</strong>{" "}
                      {
                        lab.report.evaluation_contract
                          .confirmatory_primary_outcome
                      }
                    </p>
                    <p>
                      <strong>Uncertainty:</strong>{" "}
                      {lab.report.evaluation_contract.uncertainty_method}
                    </p>
                    <p>
                      Data rights verified:{" "}
                      {String(
                        lab.report.evaluation_contract.data_rights_verified,
                      )}
                      . Held-out execution authorized:{" "}
                      {String(
                        lab.report.evaluation_contract
                          .held_out_execution_authorized,
                      )}
                      . Production claims allowed:{" "}
                      {String(
                        lab.report.evaluation_contract
                          .production_claims_allowed,
                      )}
                      .
                    </p>
                    <a href={doc("LAB09-MATCHED-EVALUATION-PROTOCOL.md")}>
                      Open matched evaluation protocol
                    </a>
                  </>
                )}
              </div>
            )}
          </>
        )}
      </section>
    </>
  );
}

function ShadowPolicyExplorer() {
  const [requestCount, setRequestCount] = useState(100);
  const [retryRate, setRetryRate] = useState(0.15);
  const [guardrailBlockPct, setGuardrailBlockPct] = useState(3);
  const [extraErrorPct, setExtraErrorPct] = useState(2);
  const [candidateP95TtftMs, setCandidateP95TtftMs] = useState(420);
  const [primaryPromptUsd, setPrimaryPromptUsd] = useState(3.0);
  const [primaryCompletionUsd, setPrimaryCompletionUsd] = useState(15.0);
  const [candidatePromptUsd, setCandidatePromptUsd] = useState(1.5);
  const [candidateCompletionUsd, setCandidateCompletionUsd] = useState(6.0);

  // Reversible circuit-breaker budgets matching CircuitBreakerBudget in shadow_evaluator.py
  const [maxP95TtftMs, setMaxP95TtftMs] = useState(800);
  const [maxCostMultiplier, setMaxCostMultiplier] = useState(1.25);
  const [maxGuardrailBlockPct, setMaxGuardrailBlockPct] = useState(10);
  const [maxErrorPct, setMaxErrorPct] = useState(10);
  const [rolledBack, setRolledBack] = useState(false);

  // Representative per-request workload footprint
  const promptTokens = 4000;
  const completionTokens = 1200;
  const toolCalls = 2;
  const toolCallUsd = 0.002;

  const primaryTokenCost =
    (promptTokens * primaryPromptUsd + completionTokens * primaryCompletionUsd) /
    1_000_000;
  const primaryPerReq = primaryTokenCost + toolCalls * toolCallUsd;
  const primaryTotalUsd = primaryPerReq * requestCount;

  const candTokenCost =
    (promptTokens * candidatePromptUsd +
      completionTokens * candidateCompletionUsd) /
    1_000_000;
  const candBasePerReq = candTokenCost + toolCalls * toolCallUsd;
  const candRetryWastePerReq = retryRate * candTokenCost;
  const guardrailRate = guardrailBlockPct / 100;
  const extraErrorRate = extraErrorPct / 100;

  // Matches compute_observation_cost in app/backend/shadow_evaluator.py:
  // guardrail-blocked final attempt cost is counted inside guardrail_wasted_cost without double-counting total_cost_usd.
  const candTotalPerReq = candBasePerReq + candRetryWastePerReq;
  const candTotalUsd = candTotalPerReq * requestCount;
  const candRetryWasteTotalUsd = candRetryWastePerReq * requestCount;
  const candGuardrailWasteTotalUsd = candBasePerReq * guardrailRate * requestCount;

  const costMultiplier =
    primaryTotalUsd > 0 ? candTotalUsd / primaryTotalUsd : candTotalUsd === 0 ? 1.0 : null;

  const totalErrorCount = Math.min(
    requestCount,
    Math.round(requestCount * Math.min(1, guardrailRate + extraErrorRate)),
  );
  const successCount = requestCount - totalErrorCount;
  const effectiveErrorRate = totalErrorCount / requestCount;
  const wilson = wilsonScore95(successCount, requestCount);
  const costPerSuccess = successCount > 0 ? candTotalUsd / successCount : null;

  // Circuit-breaker evaluation matching evaluate_circuit_breaker in shadow_evaluator.py
  const breaches: { budget: string; observed: string; threshold: string }[] = [];
  if (candidateP95TtftMs > maxP95TtftMs) {
    breaches.push({
      budget: "max_p95_ttft_ms",
      observed: `${candidateP95TtftMs.toFixed(0)} ms`,
      threshold: `${maxP95TtftMs.toFixed(0)} ms`,
    });
  }
  if (costMultiplier === null || costMultiplier > maxCostMultiplier) {
    breaches.push({
      budget: "max_cost_multiplier",
      observed: costMultiplier === null ? "∞" : `${costMultiplier.toFixed(3)}×`,
      threshold: `${maxCostMultiplier.toFixed(2)}×`,
    });
  }
  if (guardrailRate > maxGuardrailBlockPct / 100) {
    breaches.push({
      budget: "max_guardrail_block_rate",
      observed: `${guardrailBlockPct.toFixed(1)}%`,
      threshold: `${maxGuardrailBlockPct.toFixed(1)}%`,
    });
  }
  if (effectiveErrorRate > maxErrorPct / 100) {
    breaches.push({
      budget: "max_error_rate",
      observed: `${(effectiveErrorRate * 100).toFixed(1)}%`,
      threshold: `${maxErrorPct.toFixed(1)}%`,
    });
  }

  const tripped = breaches.length > 0;

  function applyShadowPreset(kind: "healthy" | "retry_storm" | "guardrail_ttft") {
    setRolledBack(false);
    if (kind === "healthy") {
      setRetryRate(0.15);
      setGuardrailBlockPct(3);
      setExtraErrorPct(2);
      setCandidateP95TtftMs(420);
      setCandidatePromptUsd(1.5);
      setCandidateCompletionUsd(6.0);
    } else if (kind === "retry_storm") {
      setRetryRate(1.85);
      setGuardrailBlockPct(6);
      setExtraErrorPct(9);
      setCandidateP95TtftMs(680);
      setCandidatePromptUsd(2.5);
      setCandidateCompletionUsd(12.0);
    } else {
      setRetryRate(0.6);
      setGuardrailBlockPct(16);
      setExtraErrorPct(5);
      setCandidateP95TtftMs(1350);
      setCandidatePromptUsd(1.8);
      setCandidateCompletionUsd(7.5);
    }
  }

  return (
    <section aria-label="Shadow-policy cost and circuit-breaker explorer">
      <details>
        <summary style={{ fontSize: "18px", fontFamily: "Georgia, serif", fontWeight: 600 }}>
          Shadow-Policy Cost &amp; Circuit-Breaker Explorer
        </summary>

        <div style={{ marginTop: "14px", display: "grid", gap: "14px" }}>
          {/* Required synthetic badge */}
          <div
            role="note"
            style={{
              background: "var(--tint)",
              border: "1px solid var(--border-subtle)",
              borderLeft: "4px solid var(--tone)",
              borderRadius: "6px",
              padding: "10px 14px",
              fontSize: "13px",
            }}
          >
            <strong>
              Synthetic interactive calculator — does not authorize deployment or held-out execution.
            </strong>{" "}
            Implements the retry-attributed cost, Wilson 95% CI, and reversible circuit-breaker formulas from{" "}
            <code>app/backend/shadow_evaluator.py</code>.
          </div>

          {/* Quick shadow presets */}
          <div className="controls" style={{ margin: 0 }}>
            <button type="button" onClick={() => applyShadowPreset("healthy")}>
              Healthy shadow
            </button>
            <button type="button" onClick={() => applyShadowPreset("retry_storm")}>
              Retry storm (cost multiplier breach)
            </button>
            <button type="button" onClick={() => applyShadowPreset("guardrail_ttft")}>
              Guardrail + TTFT breach
            </button>
          </div>

          <div className="split">
            {/* Interactive controls */}
            <div style={{ display: "grid", gap: "10px" }}>
              <label className="parameter" style={{ margin: 0 }}>
                Paired shadow requests (N)
                <output>{requestCount}</output>
                <input
                  type="range"
                  min={20}
                  max={500}
                  step={10}
                  value={requestCount}
                  onChange={(e) => setRequestCount(Number(e.target.value))}
                />
              </label>

              <label className="parameter" style={{ margin: 0 }}>
                Candidate mean retries / request
                <output>{retryRate.toFixed(2)}×</output>
                <input
                  type="range"
                  min={0}
                  max={2.5}
                  step={0.05}
                  value={retryRate}
                  onChange={(e) => setRetryRate(Number(e.target.value))}
                />
              </label>

              <label className="parameter" style={{ margin: 0 }}>
                Candidate guardrail block rate (%)
                <output>{guardrailBlockPct.toFixed(1)}%</output>
                <input
                  type="range"
                  min={0}
                  max={35}
                  step={0.5}
                  value={guardrailBlockPct}
                  onChange={(e) => setGuardrailBlockPct(Number(e.target.value))}
                />
              </label>

              <label className="parameter" style={{ margin: 0 }}>
                Candidate non-guardrail error rate (%)
                <output>{extraErrorPct.toFixed(1)}%</output>
                <input
                  type="range"
                  min={0}
                  max={30}
                  step={0.5}
                  value={extraErrorPct}
                  onChange={(e) => setExtraErrorPct(Number(e.target.value))}
                />
              </label>

              <label className="parameter" style={{ margin: 0 }}>
                Candidate p95 TTFT (ms)
                <output>{candidateP95TtftMs} ms</output>
                <input
                  type="range"
                  min={100}
                  max={2500}
                  step={20}
                  value={candidateP95TtftMs}
                  onChange={(e) => setCandidateP95TtftMs(Number(e.target.value))}
                />
              </label>

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 150px), 1fr))",
                  gap: "10px",
                  paddingTop: "6px",
                  borderTop: "1px solid var(--border-subtle)",
                }}
              >
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Primary prompt $/1M
                  <output>${primaryPromptUsd.toFixed(2)}</output>
                  <input
                    type="range"
                    min={0.2}
                    max={15}
                    step={0.1}
                    value={primaryPromptUsd}
                    onChange={(e) => setPrimaryPromptUsd(Number(e.target.value))}
                  />
                </label>
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Primary comp $/1M
                  <output>${primaryCompletionUsd.toFixed(2)}</output>
                  <input
                    type="range"
                    min={0.5}
                    max={60}
                    step={0.5}
                    value={primaryCompletionUsd}
                    onChange={(e) => setPrimaryCompletionUsd(Number(e.target.value))}
                  />
                </label>
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Candidate prompt $/1M
                  <output>${candidatePromptUsd.toFixed(2)}</output>
                  <input
                    type="range"
                    min={0.2}
                    max={15}
                    step={0.1}
                    value={candidatePromptUsd}
                    onChange={(e) => setCandidatePromptUsd(Number(e.target.value))}
                  />
                </label>
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Candidate comp $/1M
                  <output>${candidateCompletionUsd.toFixed(2)}</output>
                  <input
                    type="range"
                    min={0.5}
                    max={60}
                    step={0.5}
                    value={candidateCompletionUsd}
                    onChange={(e) => setCandidateCompletionUsd(Number(e.target.value))}
                  />
                </label>
              </div>

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 150px), 1fr))",
                  gap: "10px",
                  paddingTop: "6px",
                  borderTop: "1px solid var(--border-subtle)",
                }}
              >
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Budget max p95 TTFT
                  <output>{maxP95TtftMs} ms</output>
                  <input
                    type="range"
                    min={200}
                    max={2000}
                    step={50}
                    value={maxP95TtftMs}
                    onChange={(e) => setMaxP95TtftMs(Number(e.target.value))}
                  />
                </label>
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Budget max cost mult
                  <output>{maxCostMultiplier.toFixed(2)}×</output>
                  <input
                    type="range"
                    min={0.5}
                    max={3.0}
                    step={0.05}
                    value={maxCostMultiplier}
                    onChange={(e) => setMaxCostMultiplier(Number(e.target.value))}
                  />
                </label>
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Budget max guard block
                  <output>{maxGuardrailBlockPct}%</output>
                  <input
                    type="range"
                    min={1}
                    max={25}
                    step={1}
                    value={maxGuardrailBlockPct}
                    onChange={(e) => setMaxGuardrailBlockPct(Number(e.target.value))}
                  />
                </label>
                <label className="parameter" style={{ margin: 0, fontSize: "13px" }}>
                  Budget max error rate
                  <output>{maxErrorPct}%</output>
                  <input
                    type="range"
                    min={1}
                    max={25}
                    step={1}
                    value={maxErrorPct}
                    onChange={(e) => setMaxErrorPct(Number(e.target.value))}
                  />
                </label>
              </div>
            </div>

            {/* Live computed telemetry & reversible circuit-breaker status */}
            <div style={{ display: "grid", gap: "12px", alignContent: "start" }}>
              {/* Circuit-breaker state banner (intentionally NOT .alert to preserve lab01 reset test) */}
              <div
                role="status"
                style={{
                  padding: "14px 16px",
                  borderRadius: "8px",
                  border: `1px solid ${
                    rolledBack
                      ? "var(--tone)"
                      : tripped
                        ? "var(--accent-rust)"
                        : "var(--tone)"
                  }`,
                  borderLeftWidth: "5px",
                  background: "var(--bg-canvas)",
                }}
              >
                <div
                  style={{
                    fontSize: "12px",
                    fontWeight: 700,
                    letterSpacing: "0.08em",
                    textTransform: "uppercase",
                    color: rolledBack
                      ? "var(--tone)"
                      : tripped
                        ? "var(--accent-rust)"
                        : "var(--tone)",
                  }}
                >
                  {rolledBack
                    ? "REVERSIBLE ROLLBACK ACTIVE · PRIMARY RESTORED"
                    : tripped
                      ? "CIRCUIT BREAKER TRIPPED · ROLLBACK RECOMMENDED"
                      : "CIRCUIT BREAKER CLOSED · WITHIN BUDGET"}
                </div>
                <p style={{ margin: "6px 0 8px", fontSize: "14px" }}>
                  {rolledBack
                    ? "Candidate shadow traffic is paused; 100% of requests remain on the primary policy with zero irreversible state change."
                    : tripped
                      ? `${breaches.length} budget threshold${breaches.length > 1 ? "s" : ""} breached (${breaches.map((b) => b.budget).join(", ")}).`
                      : "All four shadow_evaluator.py circuit-breaker budgets (TTFT, retry-attributed cost multiplier, guardrail block rate, and error rate) are clear."}
                </p>
                {tripped && !rolledBack && (
                  <ul style={{ margin: "0 0 10px", paddingLeft: "18px", fontSize: "13px" }}>
                    {breaches.map((b) => (
                      <li key={b.budget}>
                        <code>{b.budget}</code>: observed{" "}
                        <strong>{b.observed}</strong> &gt; limit{" "}
                        <code>{b.threshold}</code>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="controls" style={{ margin: 0 }}>
                  {!rolledBack ? (
                    <button
                      type="button"
                      onClick={() => setRolledBack(true)}
                      style={{
                        borderColor: tripped ? "var(--accent-rust)" : "var(--border-subtle)",
                      }}
                    >
                      Simulate reversible rollback to primary
                    </button>
                  ) : (
                    <button type="button" onClick={() => setRolledBack(false)}>
                      Restore candidate shadow evaluation
                    </button>
                  )}
                </div>
              </div>

              {/* Key metrics grid */}
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 170px), 1fr))",
                  gap: "10px",
                }}
              >
                <div
                  style={{
                    background: "var(--bg-canvas)",
                    border: "1px solid var(--border-subtle)",
                    borderRadius: "6px",
                    padding: "12px",
                  }}
                >
                  <div className="muted" style={{ fontSize: "12px" }}>
                    Retry-attributed cost multiplier
                  </div>
                  <strong
                    style={{
                      display: "block",
                      fontSize: "24px",
                      fontFamily: "Georgia, serif",
                      color:
                        costMultiplier !== null && costMultiplier > maxCostMultiplier
                          ? "var(--accent-rust)"
                          : "var(--ink-primary)",
                    }}
                  >
                    {costMultiplier !== null ? `${costMultiplier.toFixed(3)}×` : "∞"}
                  </strong>
                  <div className="muted" style={{ fontSize: "12px" }}>
                    Cand ${candTotalUsd.toFixed(3)} vs Prim ${primaryTotalUsd.toFixed(3)}
                  </div>
                </div>

                <div
                  style={{
                    background: "var(--bg-canvas)",
                    border: "1px solid var(--border-subtle)",
                    borderRadius: "6px",
                    padding: "12px",
                  }}
                >
                  <div className="muted" style={{ fontSize: "12px" }}>
                    Candidate success (Wilson 95% CI)
                  </div>
                  <strong
                    style={{
                      display: "block",
                      fontSize: "24px",
                      fontFamily: "Georgia, serif",
                    }}
                  >
                    {(wilson.point * 100).toFixed(1)}%
                  </strong>
                  <div className="muted" style={{ fontSize: "12px" }}>
                    [{(wilson.lower * 100).toFixed(1)}%, {(wilson.upper * 100).toFixed(1)}%] ({successCount}/{requestCount})
                  </div>
                </div>

                <div
                  style={{
                    background: "var(--bg-canvas)",
                    border: "1px solid var(--border-subtle)",
                    borderRadius: "6px",
                    padding: "12px",
                  }}
                >
                  <div className="muted" style={{ fontSize: "12px" }}>
                    Wasted spend (retries + guardrails)
                  </div>
                  <strong
                    style={{
                      display: "block",
                      fontSize: "24px",
                      fontFamily: "Georgia, serif",
                    }}
                  >
                    ${(candRetryWasteTotalUsd + candGuardrailWasteTotalUsd).toFixed(3)}
                  </strong>
                  <div className="muted" style={{ fontSize: "12px" }}>
                    Retry ${candRetryWasteTotalUsd.toFixed(3)} · Guard ${candGuardrailWasteTotalUsd.toFixed(3)}
                  </div>
                </div>

                <div
                  style={{
                    background: "var(--bg-canvas)",
                    border: "1px solid var(--border-subtle)",
                    borderRadius: "6px",
                    padding: "12px",
                  }}
                >
                  <div className="muted" style={{ fontSize: "12px" }}>
                    Cost per successful request
                  </div>
                  <strong
                    style={{
                      display: "block",
                      fontSize: "24px",
                      fontFamily: "Georgia, serif",
                    }}
                  >
                    {costPerSuccess !== null ? `$${costPerSuccess.toFixed(4)}` : "Undefined"}
                  </strong>
                  <div className="muted" style={{ fontSize: "12px" }}>
                    p95 TTFT: {candidateP95TtftMs} ms (limit {maxP95TtftMs} ms)
                  </div>
                </div>
              </div>

              {/* Non-promotion gate invariants */}
              <p className="integrity" style={{ margin: 0 }}>
                Invariants: <code>evidence_status=shadow_synthetic</code> ·{" "}
                <code>claims_allowed=false</code> ·{" "}
                <code>data_rights_authorized=false</code> ·{" "}
                <code>held_out_execution_authorized=false</code> ·{" "}
                <code>production_authorized=false</code>
              </p>
            </div>
          </div>
        </div>
      </details>
    </section>
  );
}

function Lab09TrustPinStatus() {
  const status = useResult(() => readLab09RuntimePinReviewStatus(), []);
  return (
    <section aria-label="Lab 09 runtime pin review status">
      <h2>Runtime trust review · operator status</h2>
      {!status ? (
        <p role="status">
          Live backend trust status is unavailable in offline mode.
        </p>
      ) : status.status === "unconfigured" ? (
        <p role="status">
          No externally pinned calibration estimate is configured for this
          Workbench.
        </p>
      ) : status.status !== "externally_pinned_report" ? (
        <p role="status">
          The configured calibration estimate cannot be verified (
          {status.status.replaceAll("_", " ")}).
        </p>
      ) : (
        <>
          <p role="status">
            Backend confirmed the configured report bytes and its internal
            artifact digest. This page does not recompute the calibration
            inputs.
          </p>
          <dl>
            <div>
              <dt>Estimate SHA-256</dt>
              <dd>
                <code>{status.estimate_sha256}</code>
              </dd>
            </div>
            <div>
              <dt>Deployment owner</dt>
              <dd>{status.deployment_owner_id || "not recorded"}</dd>
            </div>
            <div>
              <dt>Deployment policy</dt>
              <dd>
                {status.deployment_policy_signature_verified
                  ? "signature verified"
                  : "not verified"}{" "}
                · <code>{status.deployment_policy_sha256 || "not recorded"}</code>
              </dd>
            </div>
            <div>
              <dt>Current checkpoint head</dt>
              <dd>
                {status.checkpoint_current_registry_head_matched
                  ? "matched"
                  : "not matched"}
              </dd>
            </div>
            <div>
              <dt>Policy succession</dt>
              <dd>
                {status.deployment_policy_succession_pin_matched
                  ? `sequence ${status.deployment_policy_sequence} matched`
                  : "not pinned"}{" "}
                · previous{" "}
                <code>
                  {status.deployment_policy_previous_sha256 || "none"}
                </code>
              </dd>
            </div>
            <div>
              <dt>Successor registry</dt>
              <dd>
                {status.deployment_policy_registry_current_head_matched
                  ? `current head matched, ${status.deployment_policy_registry_entry_count} entries`
                  : "not verified in this report"}{" "}
                ·{" "}
                <code>
                  {status.deployment_policy_registry_sha256 || "not pinned"}
                </code>
              </dd>
            </div>
            <div>
              <dt>Signed succession checkpoint</dt>
              <dd>
                {status.deployment_policy_succession_checkpoint_signature_verified &&
                status.deployment_policy_succession_checkpoint_current_head_matched
                  ? `sequence ${status.deployment_policy_succession_checkpoint_sequence} · ${status.deployment_policy_succession_checkpoint_owner_id}`
                  : "not included in this report"}{" "}
                ·{" "}
                <code>
                  {status.deployment_policy_succession_checkpoint_sha256 ||
                    "not pinned"}
                </code>
              </dd>
            </div>
            <div>
              <dt>Current-head pin</dt>
              <dd>
                {status.deployment_policy_succession_head_pin_read_only_mount_verified
                  ? "verified on read-only mount"
                  : "not verified on read-only mount"}{" "}
                ·{" "}
                <code>
                  {status.deployment_policy_succession_head_pin_sha256 ||
                    "not pinned"}
                </code>
              </dd>
            </div>
          </dl>
          <p>
            This is a report-integrity summary. It does not authenticate
            trust-root origin or grant workload, held-out, or production access.
          </p>
        </>
      )}
      <p>
        Trust-root origin: no · Registry origin: no · Checkpoint origin: no ·
        Head-pin origin: no · Rollback protection: not verified · Held-out: no ·
        Production: no
      </p>
    </section>
  );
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
      <ShadowPolicyExplorer />
      <LiveTelemetryPanel />
      {id === "lab09" && <Lab09TrustPinStatus />}
    </>
  );
}
