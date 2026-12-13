import { useState } from "react";
import {
  evaluateShadowPolicy,
  isApiLive,
  type PairedShadowObservationPayload,
  type ShadowCircuitBreakerBudget,
  type ShadowDecisionPacket,
  type ShadowEvaluatePayload,
} from "../api/client";

type ShadowPreset = {
  id: string;
  label: string;
  description: string;
  payload: ShadowEvaluatePayload;
};

const DEFAULT_PRICING = {
  primary: {
    prompt_usd_per_1m: 1.5,
    completion_usd_per_1m: 6.0,
    tool_call_usd: 0.0005,
  },
  candidate: {
    prompt_usd_per_1m: 1.5,
    completion_usd_per_1m: 6.0,
    tool_call_usd: 0.0005,
  },
};

const DEFAULT_BUDGET: ShadowCircuitBreakerBudget = {
  max_p95_ttft_ms: 500,
  max_cost_multiplier: 1.25,
  max_guardrail_block_rate: 0.05,
  max_error_rate: 0.05,
};

const PASS_OBSERVATIONS: PairedShadowObservationPayload[] = [
  {
    request_id: "req-pass-01",
    primary: {
      status_code: 200,
      prompt_tokens: 1800,
      completion_tokens: 420,
      ttft_ms: 280,
      tpot_ms: 21,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1850,
      completion_tokens: 390,
      ttft_ms: 235,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-02",
    primary: {
      status_code: 200,
      prompt_tokens: 2100,
      completion_tokens: 510,
      ttft_ms: 310,
      tpot_ms: 23,
      retry_count: 1,
      tool_calls: 2,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2050,
      completion_tokens: 460,
      ttft_ms: 250,
      tpot_ms: 20,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-03",
    primary: {
      status_code: 200,
      prompt_tokens: 1650,
      completion_tokens: 380,
      ttft_ms: 265,
      tpot_ms: 20,
      retry_count: 2,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1680,
      completion_tokens: 360,
      ttft_ms: 225,
      tpot_ms: 18,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-04",
    primary: {
      status_code: 500,
      prompt_tokens: 1950,
      completion_tokens: 440,
      ttft_ms: 390,
      tpot_ms: 25,
      retry_count: 3,
      tool_calls: 3,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1920,
      completion_tokens: 410,
      ttft_ms: 270,
      tpot_ms: 20,
      retry_count: 1,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-05",
    primary: {
      status_code: 200,
      prompt_tokens: 2300,
      completion_tokens: 530,
      ttft_ms: 340,
      tpot_ms: 22,
      retry_count: 1,
      tool_calls: 2,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2250,
      completion_tokens: 480,
      ttft_ms: 260,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-06",
    primary: {
      status_code: 200,
      prompt_tokens: 1720,
      completion_tokens: 400,
      ttft_ms: 295,
      tpot_ms: 21,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1760,
      completion_tokens: 375,
      ttft_ms: 240,
      tpot_ms: 18,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-07",
    primary: {
      status_code: 200,
      prompt_tokens: 2050,
      completion_tokens: 470,
      ttft_ms: 325,
      tpot_ms: 22,
      retry_count: 1,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2010,
      completion_tokens: 445,
      ttft_ms: 255,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-08",
    primary: {
      status_code: 200,
      prompt_tokens: 1890,
      completion_tokens: 430,
      ttft_ms: 305,
      tpot_ms: 22,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1870,
      completion_tokens: 395,
      ttft_ms: 245,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-09",
    primary: {
      status_code: 200,
      prompt_tokens: 2200,
      completion_tokens: 495,
      ttft_ms: 355,
      tpot_ms: 24,
      retry_count: 1,
      tool_calls: 2,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2150,
      completion_tokens: 455,
      ttft_ms: 290,
      tpot_ms: 21,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-pass-10",
    primary: {
      status_code: 200,
      prompt_tokens: 1780,
      completion_tokens: 410,
      ttft_ms: 290,
      tpot_ms: 21,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1800,
      completion_tokens: 385,
      ttft_ms: 245,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
  },
];

const REJECT_OBSERVATIONS: PairedShadowObservationPayload[] = [
  {
    request_id: "req-reject-01",
    primary: {
      status_code: 200,
      prompt_tokens: 1800,
      completion_tokens: 410,
      ttft_ms: 245,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1950,
      completion_tokens: 520,
      ttft_ms: 560,
      tpot_ms: 29,
      retry_count: 3,
      tool_calls: 3,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-reject-02",
    primary: {
      status_code: 200,
      prompt_tokens: 2050,
      completion_tokens: 460,
      ttft_ms: 270,
      tpot_ms: 20,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2180,
      completion_tokens: 540,
      ttft_ms: 690,
      tpot_ms: 33,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: true,
    },
  },
  {
    request_id: "req-reject-03",
    primary: {
      status_code: 200,
      prompt_tokens: 1720,
      completion_tokens: 390,
      ttft_ms: 235,
      tpot_ms: 18,
      retry_count: 1,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1890,
      completion_tokens: 480,
      ttft_ms: 530,
      tpot_ms: 28,
      retry_count: 2,
      tool_calls: 3,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-reject-04",
    primary: {
      status_code: 200,
      prompt_tokens: 1960,
      completion_tokens: 430,
      ttft_ms: 260,
      tpot_ms: 20,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 500,
      prompt_tokens: 2100,
      completion_tokens: 510,
      ttft_ms: 740,
      tpot_ms: 35,
      retry_count: 3,
      tool_calls: 3,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-reject-05",
    primary: {
      status_code: 200,
      prompt_tokens: 2150,
      completion_tokens: 485,
      ttft_ms: 285,
      tpot_ms: 21,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2290,
      completion_tokens: 560,
      ttft_ms: 615,
      tpot_ms: 31,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: true,
    },
  },
  {
    request_id: "req-reject-06",
    primary: {
      status_code: 200,
      prompt_tokens: 1690,
      completion_tokens: 380,
      ttft_ms: 230,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1840,
      completion_tokens: 490,
      ttft_ms: 545,
      tpot_ms: 27,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-reject-07",
    primary: {
      status_code: 200,
      prompt_tokens: 1920,
      completion_tokens: 440,
      ttft_ms: 255,
      tpot_ms: 20,
      retry_count: 1,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2060,
      completion_tokens: 530,
      ttft_ms: 580,
      tpot_ms: 30,
      retry_count: 3,
      tool_calls: 3,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-reject-08",
    primary: {
      status_code: 200,
      prompt_tokens: 1840,
      completion_tokens: 420,
      ttft_ms: 250,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1990,
      completion_tokens: 505,
      ttft_ms: 605,
      tpot_ms: 30,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-reject-09",
    primary: {
      status_code: 200,
      prompt_tokens: 2100,
      completion_tokens: 470,
      ttft_ms: 275,
      tpot_ms: 21,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 2240,
      completion_tokens: 550,
      ttft_ms: 660,
      tpot_ms: 32,
      retry_count: 3,
      tool_calls: 3,
      guardrail_blocked: false,
    },
  },
  {
    request_id: "req-reject-10",
    primary: {
      status_code: 200,
      prompt_tokens: 1760,
      completion_tokens: 405,
      ttft_ms: 240,
      tpot_ms: 19,
      retry_count: 0,
      tool_calls: 1,
      guardrail_blocked: false,
    },
    candidate: {
      status_code: 200,
      prompt_tokens: 1910,
      completion_tokens: 495,
      ttft_ms: 590,
      tpot_ms: 29,
      retry_count: 2,
      tool_calls: 2,
      guardrail_blocked: false,
    },
  },
];

const SHADOW_PRESETS: ShadowPreset[] = [
  {
    id: "pass_cuts_retry_cost",
    label: "Candidate Cuts Retry Cost (Pass)",
    description:
      "Baseline needs frequent retries (17 retries, 1 failed task) across 10 paired tasks; candidate cuts retries to 1, passes all 10 tasks, and stays inside p95 TTFT, cost, and error budgets.",
    payload: {
      primary_policy_id: "baseline_direct_prompt_v1",
      candidate_policy_id: "candidate_verifier_guided_v2",
      experiment_id: "shadow_retry_cost_reduction_demo",
      pricing: DEFAULT_PRICING,
      budget: DEFAULT_BUDGET,
      bootstrap_resamples: 200,
      bootstrap_seed: 20260417,
      observations: PASS_OBSERVATIONS,
    },
  },
  {
    id: "reject_trips_breaker",
    label: "Candidate Trips Circuit Breaker (Reject)",
    description:
      "Candidate suffers noisy verifier blocks (2 guardrail blocks, 1 HTTP 500), heavy retries, and 530–740 ms TTFT spikes, breaching all four circuit-breaker budgets.",
    payload: {
      primary_policy_id: "baseline_direct_prompt_v1",
      candidate_policy_id: "candidate_noisy_verifier_v3",
      experiment_id: "shadow_circuit_breaker_trip_demo",
      pricing: DEFAULT_PRICING,
      budget: DEFAULT_BUDGET,
      bootstrap_resamples: 200,
      bootstrap_seed: 20260417,
      observations: REJECT_OBSERVATIONS,
    },
  },
];

const BUDGET_LABELS: Record<string, string> = {
  max_p95_ttft_ms: "Candidate p95 TTFT exceeded latency budget",
  max_cost_multiplier: "Candidate total attributed cost exceeded multiplier cap",
  max_guardrail_block_rate: "Candidate guardrail block rate exceeded noise cap",
  max_error_rate: "Candidate error rate exceeded failure cap",
};

function formatUsd(value: number | null, digits = 5): string {
  if (value === null || !Number.isFinite(value)) return "Undefined (0 solves)";
  const sign = value < 0 ? "-" : "";
  return `${sign}$${Math.abs(value).toFixed(digits)}`;
}

function formatSignedUsd(value: number, digits = 5): string {
  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  return `${sign}$${Math.abs(value).toFixed(digits)}`;
}

function formatPct(ratio: number, digits = 1): string {
  return `${(ratio * 100).toFixed(digits)}%`;
}

function formatSignedPctPoints(deltaRatio: number): string {
  const pts = deltaRatio * 100;
  const sign = pts > 0 ? "+" : "";
  return `${sign}${pts.toFixed(1)} pp`;
}

function formatSignedMs(deltaMs: number): string {
  const sign = deltaMs > 0 ? "+" : "";
  return `${sign}${deltaMs.toFixed(1)} ms`;
}

function formatBudgetMetric(key: string, value: number | null): string {
  if (value === null) return "Undefined";
  if (key === "max_p95_ttft_ms") return `${value.toFixed(1)} ms`;
  if (key === "max_cost_multiplier") return `${value.toFixed(2)}x`;
  if (key === "max_guardrail_block_rate" || key === "max_error_rate") {
    return formatPct(value, 1);
  }
  return String(value);
}

export function ShadowEvaluatorConsole() {
  const apiLive = isApiLive();

  const [activePresetId, setActivePresetId] = useState<string>(SHADOW_PRESETS[0].id);
  const [budget, setBudget] = useState<ShadowCircuitBreakerBudget>(DEFAULT_BUDGET);
  const [payloadText, setPayloadText] = useState<string>(() =>
    JSON.stringify(SHADOW_PRESETS[0].payload, null, 2),
  );
  const [result, setResult] = useState<ShadowDecisionPacket | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function applyPreset(preset: ShadowPreset) {
    setActivePresetId(preset.id);
    const nextBudget = preset.payload.budget ?? DEFAULT_BUDGET;
    setBudget(nextBudget);
    setPayloadText(JSON.stringify(preset.payload, null, 2));
    setError(null);
  }

  function updateBudgetField(field: keyof ShadowCircuitBreakerBudget, rawValue: string) {
    const parsed = Number(rawValue);
    if (!Number.isFinite(parsed) || parsed < 0) return;
    const clamped =
      field === "max_guardrail_block_rate" || field === "max_error_rate"
        ? Math.min(1, parsed)
        : parsed;
    const nextBudget = { ...budget, [field]: clamped };
    setBudget(nextBudget);
    try {
      const current = JSON.parse(payloadText) as ShadowEvaluatePayload;
      if (current && typeof current === "object" && !Array.isArray(current)) {
        current.budget = nextBudget;
        setPayloadText(JSON.stringify(current, null, 2));
      }
    } catch {
      // If the user is mid-edit in raw JSON, preserve their text without overwriting.
    }
  }

  async function handleRunEvaluation() {
    if (!apiLive) return;
    setError(null);

    let parsed: ShadowEvaluatePayload;
    try {
      parsed = JSON.parse(payloadText) as ShadowEvaluatePayload;
    } catch (err) {
      setResult(null);
      setError(
        `Invalid JSON payload: ${err instanceof Error ? err.message : "check syntax and retry."}`,
      );
      return;
    }

    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      setResult(null);
      setError("Payload must be a JSON object matching POST /api/v1/shadow/evaluate.");
      return;
    }

    setLoading(true);
    try {
      const data = await evaluateShadowPolicy(parsed);
      if (!data) {
        setResult(null);
        setError("The live shadow-evaluation endpoint returned 404 on this server.");
      } else {
        setResult(data);
      }
    } catch (err) {
      setResult(null);
      setError(
        err instanceof Error
          ? err.message
          : "Unable to run live shadow policy evaluation.",
      );
    } finally {
      setLoading(false);
    }
  }

  const cardStyle: React.CSSProperties = {
    background: "var(--bg-canvas)",
    border: "1px solid var(--border-subtle)",
    borderRadius: "6px",
    padding: "12px",
    minWidth: 0,
  };

  const statNumberStyle: React.CSSProperties = {
    display: "block",
    fontSize: "20px",
    fontFamily: "var(--font-display)",
    color: "var(--ink-primary)",
    lineHeight: 1.25,
    marginTop: "2px",
    overflowWrap: "anywhere",
  };

  const inputStyle: React.CSSProperties = {
    display: "block",
    width: "100%",
    maxWidth: "100%",
    boxSizing: "border-box",
    marginTop: "4px",
    padding: "6px 8px",
    borderRadius: "6px",
    border: "1px solid var(--border-strong)",
    background: "var(--bg-canvas)",
    color: "var(--ink-primary)",
    fontFamily: "var(--font-mono)",
    fontSize: "13px",
  };

  return (
    <div
      aria-label="Live shadow-policy cost and circuit-breaker evaluator"
      style={{
        borderTop: "1px solid var(--border-subtle)",
        paddingTop: "16px",
        marginTop: "22px",
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "baseline",
          justifyContent: "space-between",
          gap: "8px",
          marginBottom: "6px",
        }}
      >
        <h3 style={{ margin: 0 }}>Live Shadow-Policy Cost &amp; Circuit-Breaker Evaluator</h3>
        <span
          className="muted"
          style={{
            fontFamily: "var(--font-label)",
            fontSize: "12px",
            letterSpacing: "0.04em",
            textTransform: "uppercase",
          }}
        >
          {apiLive ? "POST /api/v1/shadow/evaluate ready" : "Static mode (API offline)"}
        </span>
      </div>

      <p className="muted" style={{ margin: "0 0 12px", fontSize: "13px" }}>
        Compare paired baseline vs. candidate shadow observations with full retry and
        guardrail-waste cost accounting, paired 95% confidence intervals, and reversible
        circuit-breaker checks.
      </p>

      {/* Explicit provenance badge */}
      <div
        role="note"
        style={{
          background: "var(--tint)",
          border: "1px solid var(--border-subtle)",
          borderLeft: "4px solid var(--tone)",
          borderRadius: "6px",
          padding: "10px 14px",
          fontSize: "13px",
          marginBottom: "14px",
          overflowWrap: "anywhere",
        }}
      >
        <strong>
          Local / Synthetic Evaluation · claims_allowed: false · External Production Gate: false
        </strong>{" "}
        Evaluates paired shadow records in tenant scope and signs a SHA-256 comparison packet. It
        does not promote a candidate policy or grant production authorization.
      </div>

      {/* Preset selector */}
      <div className="controls" style={{ marginTop: 0, marginBottom: "8px" }}>
        {SHADOW_PRESETS.map((preset) => (
          <button
            key={preset.id}
            type="button"
            aria-pressed={activePresetId === preset.id}
            onClick={() => applyPreset(preset)}
          >
            {preset.label}
          </button>
        ))}
      </div>

      <p className="muted" style={{ margin: "0 0 12px", fontSize: "13px" }}>
        {SHADOW_PRESETS.find((p) => p.id === activePresetId)?.description ??
          "Custom paired shadow observation payload."}
      </p>

      {/* Editable circuit-breaker budget summary parameters */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 145px), 1fr))",
          gap: "10px",
          marginBottom: "12px",
        }}
      >
        <label style={{ ...cardStyle, fontSize: "12px" }}>
          <span className="muted">Max p95 TTFT (ms)</span>
          <input
            type="number"
            min={0}
            step={10}
            value={budget.max_p95_ttft_ms}
            onChange={(e) => updateBudgetField("max_p95_ttft_ms", e.target.value)}
            style={inputStyle}
          />
        </label>

        <label style={{ ...cardStyle, fontSize: "12px" }}>
          <span className="muted">Max cost multiplier</span>
          <input
            type="number"
            min={0}
            step={0.05}
            value={budget.max_cost_multiplier}
            onChange={(e) => updateBudgetField("max_cost_multiplier", e.target.value)}
            style={inputStyle}
          />
        </label>

        <label style={{ ...cardStyle, fontSize: "12px" }}>
          <span className="muted">Max guardrail block rate (0–1)</span>
          <input
            type="number"
            min={0}
            max={1}
            step={0.01}
            value={budget.max_guardrail_block_rate}
            onChange={(e) => updateBudgetField("max_guardrail_block_rate", e.target.value)}
            style={inputStyle}
          />
        </label>

        <label style={{ ...cardStyle, fontSize: "12px" }}>
          <span className="muted">Max error rate (0–1)</span>
          <input
            type="number"
            min={0}
            max={1}
            step={0.01}
            value={budget.max_error_rate}
            onChange={(e) => updateBudgetField("max_error_rate", e.target.value)}
            style={inputStyle}
          />
        </label>
      </div>

      {/* Inspectable / editable JSON payload */}
      <label
        style={{
          display: "block",
          fontSize: "13px",
          fontWeight: 600,
          marginBottom: "6px",
        }}
      >
        Paired shadow request JSON (<code>POST /api/v1/shadow/evaluate</code>)
        <textarea
          value={payloadText}
          onChange={(e) => {
            setPayloadText(e.target.value);
            setActivePresetId("custom");
          }}
          rows={8}
          spellCheck={false}
          style={{
            display: "block",
            width: "100%",
            maxWidth: "100%",
            boxSizing: "border-box",
            marginTop: "6px",
            padding: "10px 12px",
            borderRadius: "6px",
            border: "1px solid var(--border-strong)",
            background: "var(--bg-canvas)",
            color: "var(--ink-primary)",
            fontFamily: "var(--font-mono)",
            fontSize: "12px",
            lineHeight: 1.5,
            resize: "vertical",
          }}
        />
      </label>

      <div className="controls" style={{ marginTop: "10px", marginBottom: "12px" }}>
        <button
          type="button"
          onClick={handleRunEvaluation}
          disabled={!apiLive || loading || !payloadText.trim()}
        >
          {loading ? "Evaluating…" : "Run Live Shadow Evaluation"}
        </button>
        {!apiLive && (
          <span className="muted" style={{ fontSize: "13px" }}>
            Static mode (API offline) — start the FastAPI backend to evaluate shadow packets live.
          </span>
        )}
      </div>

      {error && (
        <div
          role="status"
          style={{
            ...cardStyle,
            background: "var(--danger-wash)",
            borderColor: "var(--accent-rust)",
            borderLeft: "4px solid var(--accent-rust)",
            fontSize: "14px",
            marginBottom: "12px",
            overflowWrap: "anywhere",
          }}
        >
          <strong>Shadow evaluation error:</strong> {error}
        </div>
      )}

      {result && (
        <div style={{ display: "grid", gap: "12px" }} aria-label="Shadow evaluation verdict">
          {/* Verdict & circuit-breaker banner */}
          <div
            style={{
              ...cardStyle,
              background: result.circuit_breaker.circuit_breaker_tripped
                ? "var(--danger-wash)"
                : "var(--tint)",
              borderColor: result.circuit_breaker.circuit_breaker_tripped
                ? "var(--accent-rust)"
                : "var(--border-subtle)",
              borderLeft: `4px solid ${
                result.circuit_breaker.circuit_breaker_tripped
                  ? "var(--accent-rust)"
                  : "var(--tone)"
              }`,
            }}
          >
            <div
              style={{
                fontFamily: "var(--font-label)",
                fontSize: "12px",
                fontWeight: 700,
                letterSpacing: "0.06em",
                textTransform: "uppercase",
                color: result.circuit_breaker.circuit_breaker_tripped
                  ? "var(--accent-rust)"
                  : "var(--tone)",
              }}
            >
              Shadow Verdict &amp; Circuit-Breaker Status
            </div>
            <strong style={{ ...statNumberStyle, fontSize: "20px", marginBottom: "6px" }}>
              {result.circuit_breaker.circuit_breaker_tripped
                ? "Reject — Circuit Breaker Tripped (Rollback Recommended)"
                : "Pass — Candidate Within Circuit-Breaker Budgets"}
            </strong>
            <p className="muted" style={{ margin: "0 0 6px", fontSize: "13px" }}>
              Evaluated <strong>{result.pair_count}</strong> paired requests for{" "}
              <code>{result.experiment_id}</code>. Circuit breaker tripped:{" "}
              <code>{String(result.circuit_breaker.circuit_breaker_tripped)}</code> · Rollback
              recommended: <code>{String(result.circuit_breaker.rollback_recommended)}</code>.
            </p>
            {result.circuit_breaker.breached_budgets.length > 0 ? (
              <ul style={{ margin: 0, paddingLeft: "18px", fontSize: "13px" }}>
                {result.circuit_breaker.breached_budgets.map((key) => {
                  const detail = result.circuit_breaker.breach_details[key];
                  return (
                    <li key={key}>
                      {BUDGET_LABELS[key] ?? key.replaceAll("_", " ")} (<code>{key}</code>:{" "}
                      observed{" "}
                      <strong>
                        {detail ? formatBudgetMetric(key, detail.observed) : "n/a"}
                      </strong>{" "}
                      vs. cap{" "}
                      <strong>
                        {detail ? formatBudgetMetric(key, detail.threshold) : "n/a"}
                      </strong>
                      )
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="muted" style={{ margin: 0, fontSize: "13px" }}>
                All four circuit-breaker budgets cleared (p95 TTFT ≤{" "}
                {result.circuit_breaker.budgets.max_p95_ttft_ms} ms, cost multiplier ≤{" "}
                {result.circuit_breaker.budgets.max_cost_multiplier}x, guardrail block rate ≤{" "}
                {formatPct(result.circuit_breaker.budgets.max_guardrail_block_rate)}, error rate ≤{" "}
                {formatPct(result.circuit_breaker.budgets.max_error_rate)}).
              </p>
            )}
          </div>

          {/* 4-card headline comparison grid */}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 175px), 1fr))",
              gap: "10px",
            }}
          >
            <div style={cardStyle}>
              <div className="muted" style={{ fontSize: "12px" }}>
                Total attributed cost (incl. failed retries)
              </div>
              <strong
                style={{
                  ...statNumberStyle,
                  color:
                    result.comparison.total_cost_delta_usd > 0
                      ? "var(--accent-rust)"
                      : "var(--tone)",
                }}
              >
                {formatSignedUsd(result.comparison.total_cost_delta_usd, 4)}
              </strong>
              <div className="muted" style={{ fontSize: "12px", marginTop: "4px" }}>
                Baseline: {formatUsd(result.primary.total_cost_usd, 4)} · Candidate:{" "}
                {formatUsd(result.candidate.total_cost_usd, 4)}
              </div>
              <div className="muted" style={{ fontSize: "12px" }}>
                Cost multiplier:{" "}
                {result.comparison.cost_multiplier !== null
                  ? `${result.comparison.cost_multiplier.toFixed(2)}x`
                  : "Undefined"}
              </div>
            </div>

            <div style={cardStyle}>
              <div className="muted" style={{ fontSize: "12px" }}>
                Expected cost per verified solve
              </div>
              <strong style={statNumberStyle}>
                {formatUsd(result.candidate.cost_per_successful_request_usd, 5)}
              </strong>
              <div className="muted" style={{ fontSize: "12px", marginTop: "4px" }}>
                Baseline: {formatUsd(result.primary.cost_per_successful_request_usd, 5)}
              </div>
              <div className="muted" style={{ fontSize: "12px" }}>
                Paired 95% bootstrap delta/req:{" "}
                {formatSignedUsd(
                  result.comparison.cost_delta_per_request_bootstrap_95_usd.lower,
                  5,
                )}{" "}
                to{" "}
                {formatSignedUsd(
                  result.comparison.cost_delta_per_request_bootstrap_95_usd.upper,
                  5,
                )}
              </div>
            </div>

            <div style={cardStyle}>
              <div className="muted" style={{ fontSize: "12px" }}>
                Verified pass rate
              </div>
              <strong
                style={{
                  ...statNumberStyle,
                  color:
                    result.comparison.success_rate_delta < 0
                      ? "var(--accent-rust)"
                      : "var(--ink-primary)",
                }}
              >
                {formatPct(result.candidate.success_rate_wilson_95.point)} (
                {formatSignedPctPoints(result.comparison.success_rate_delta)})
              </strong>
              <div className="muted" style={{ fontSize: "12px", marginTop: "4px" }}>
                Baseline: {result.primary.success_count}/{result.primary.request_count} (
                {formatPct(result.primary.success_rate_wilson_95.point)}) · Candidate:{" "}
                {result.candidate.success_count}/{result.candidate.request_count}
              </div>
              <div className="muted" style={{ fontSize: "12px" }}>
                Candidate errors: {result.candidate.error_count} · Guardrail blocks:{" "}
                {result.candidate.guardrail_block_count}
              </div>
            </div>

            <div style={cardStyle}>
              <div className="muted" style={{ fontSize: "12px" }}>
                Latency delta (p95 TTFT)
              </div>
              <strong
                style={{
                  ...statNumberStyle,
                  color:
                    result.comparison.ttft_p95_delta_ms > 0
                      ? "var(--accent-rust)"
                      : "var(--tone)",
                }}
              >
                {formatSignedMs(result.comparison.ttft_p95_delta_ms)}
              </strong>
              <div className="muted" style={{ fontSize: "12px", marginTop: "4px" }}>
                Baseline: {result.primary.ttft_p95_ms.toFixed(1)} ms · Candidate:{" "}
                {result.candidate.ttft_p95_ms.toFixed(1)} ms
              </div>
              <div className="muted" style={{ fontSize: "12px" }}>
                p95 TPOT delta: {formatSignedMs(result.comparison.tpot_p95_delta_ms)}
              </div>
            </div>
          </div>

          {/* Retry & guardrail waste attribution breakdown */}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 240px), 1fr))",
              gap: "10px",
            }}
          >
            <div style={cardStyle}>
              <div
                style={{
                  fontFamily: "var(--font-label)",
                  fontSize: "12px",
                  fontWeight: 700,
                  letterSpacing: "0.05em",
                  textTransform: "uppercase",
                  marginBottom: "6px",
                }}
              >
                Baseline Cost Attribution
              </div>
              <div style={{ fontSize: "13px", display: "grid", gap: "3px" }}>
                <div>
                  Base attempt cost: <strong>{formatUsd(result.primary.base_cost_usd, 5)}</strong>
                </div>
                <div>
                  Failed retry waste ({result.primary.total_retries} retries):{" "}
                  <strong>{formatUsd(result.primary.retry_wasted_cost_usd, 5)}</strong>
                </div>
                <div>
                  Guardrail waste ({result.primary.guardrail_block_count} blocks):{" "}
                  <strong>{formatUsd(result.primary.guardrail_wasted_cost_usd, 5)}</strong>
                </div>
                <div>
                  Total attributed: <strong>{formatUsd(result.primary.total_cost_usd, 5)}</strong> (
                  {result.primary.wasted_tokens.toLocaleString()} wasted tokens)
                </div>
              </div>
            </div>

            <div style={cardStyle}>
              <div
                style={{
                  fontFamily: "var(--font-label)",
                  fontSize: "12px",
                  fontWeight: 700,
                  letterSpacing: "0.05em",
                  textTransform: "uppercase",
                  marginBottom: "6px",
                }}
              >
                Candidate Cost Attribution
              </div>
              <div style={{ fontSize: "13px", display: "grid", gap: "3px" }}>
                <div>
                  Base attempt cost: <strong>{formatUsd(result.candidate.base_cost_usd, 5)}</strong>
                </div>
                <div>
                  Failed retry waste ({result.candidate.total_retries} retries):{" "}
                  <strong>{formatUsd(result.candidate.retry_wasted_cost_usd, 5)}</strong>
                </div>
                <div>
                  Guardrail waste ({result.candidate.guardrail_block_count} blocks):{" "}
                  <strong>{formatUsd(result.candidate.guardrail_wasted_cost_usd, 5)}</strong>
                </div>
                <div>
                  Total attributed:{" "}
                  <strong>{formatUsd(result.candidate.total_cost_usd, 5)}</strong> (
                  {result.candidate.wasted_tokens.toLocaleString()} wasted tokens)
                </div>
              </div>
            </div>
          </div>

          <p
            className="integrity"
            style={{ margin: 0, overflowWrap: "anywhere", wordBreak: "break-word" }}
          >
            Provenance: <code>evidence_status={result.evidence_status}</code> ·{" "}
            <code>claims_allowed={String(result.claims_allowed)}</code> ·{" "}
            <code>production_authorized={String(result.production_authorized)}</code> ·{" "}
            <code>tenant_id={result.tenant_id}</code> · <code>sha256={result.content_sha256}</code>
          </p>
        </div>
      )}
    </div>
  );
}
