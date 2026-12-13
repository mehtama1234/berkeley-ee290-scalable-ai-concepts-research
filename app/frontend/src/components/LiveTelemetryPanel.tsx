import { useCallback, useEffect, useState } from "react";
import {
  getMiddlewareObservability,
  ingestEngineSnapshot,
  isApiLive,
  type EngineSnapshotResponse,
  type MiddlewareObservabilitySnapshot,
} from "../api/client";
import { ShadowEvaluatorConsole } from "./ShadowEvaluatorConsole";

type ScrapePreset = {
  id: string;
  label: string;
  description: string;
  metricsText: string;
};

const PROMETHEUS_PRESETS: ScrapePreset[] = [
  {
    id: "vllm_healthy",
    label: "Healthy Prefill/Decode",
    description:
      "vLLM serving with zero waiting queue, moderate KV-cache usage (38%), strong prefix reuse (86%), and 180 ms average time to first token.",
    metricsText: [
      "# HELP vllm:num_requests_running Number of requests currently running on GPU.",
      "# TYPE vllm:num_requests_running gauge",
      'vllm:num_requests_running{model_name="qwen2.5-72b"} 12',
      "# HELP vllm:num_requests_waiting Number of requests waiting to be processed.",
      "# TYPE vllm:num_requests_waiting gauge",
      'vllm:num_requests_waiting{model_name="qwen2.5-72b"} 0',
      "# HELP vllm:gpu_cache_usage_perc GPU KV-cache usage. 1 means 100 percent usage.",
      "# TYPE vllm:gpu_cache_usage_perc gauge",
      'vllm:gpu_cache_usage_perc{model_name="qwen2.5-72b"} 0.38',
      "# HELP vllm:prefix_cache_hit_rate Prefix cache hit rate.",
      "# TYPE vllm:prefix_cache_hit_rate gauge",
      'vllm:prefix_cache_hit_rate{model_name="qwen2.5-72b"} 0.86',
      "# TYPE vllm:time_to_first_token_seconds histogram",
      'vllm:time_to_first_token_seconds_sum{model_name="qwen2.5-72b"} 18.0',
      'vllm:time_to_first_token_seconds_count{model_name="qwen2.5-72b"} 100',
    ].join("\n"),
  },
  {
    id: "vllm_kv_pressure",
    label: "KV-Cache Pressure & RLVR Preemption Trigger",
    description:
      "vLLM under burst load: 9 waiting requests, 84% KV-cache usage, and 640 ms average time to first token.",
    metricsText: [
      "# HELP vllm:num_requests_running Number of requests currently running on GPU.",
      "# TYPE vllm:num_requests_running gauge",
      'vllm:num_requests_running{model_name="qwen2.5-72b"} 36',
      "# HELP vllm:num_requests_waiting Number of requests waiting to be processed.",
      "# TYPE vllm:num_requests_waiting gauge",
      'vllm:num_requests_waiting{model_name="qwen2.5-72b"} 9',
      "# HELP vllm:gpu_cache_usage_perc GPU KV-cache usage. 1 means 100 percent usage.",
      "# TYPE vllm:gpu_cache_usage_perc gauge",
      'vllm:gpu_cache_usage_perc{model_name="qwen2.5-72b"} 0.84',
      "# HELP vllm:prefix_cache_hit_rate Prefix cache hit rate.",
      "# TYPE vllm:prefix_cache_hit_rate gauge",
      'vllm:prefix_cache_hit_rate{model_name="qwen2.5-72b"} 0.41',
      "# TYPE vllm:time_to_first_token_seconds histogram",
      'vllm:time_to_first_token_seconds_sum{model_name="qwen2.5-72b"} 64.0',
      'vllm:time_to_first_token_seconds_count{model_name="qwen2.5-72b"} 100',
    ].join("\n"),
  },
  {
    id: "sglang_queue_pressure",
    label: "SGLang Queue & Token Pressure",
    description:
      "SGLang worker with 6 queued requests, 79% token cache occupancy, and 520 ms average time to first token.",
    metricsText: [
      "# HELP sglang:num_running_reqs Running requests in SGLang batch.",
      "# TYPE sglang:num_running_reqs gauge",
      'sglang:num_running_reqs{model_name="llama3-70b"} 28',
      "# HELP sglang:num_queue_reqs Queued requests waiting for memory.",
      "# TYPE sglang:num_queue_reqs gauge",
      'sglang:num_queue_reqs{model_name="llama3-70b"} 6',
      "# HELP sglang:token_usage Fraction of KV token pool in use.",
      "# TYPE sglang:token_usage gauge",
      'sglang:token_usage{model_name="llama3-70b"} 0.79',
      "# HELP sglang:cache_hit_rate RadixAttention prefix cache hit rate.",
      "# TYPE sglang:cache_hit_rate gauge",
      'sglang:cache_hit_rate{model_name="llama3-70b"} 0.62',
      "# TYPE sglang:time_to_first_token_seconds histogram",
      'sglang:time_to_first_token_seconds_sum{model_name="llama3-70b"} 26.0',
      'sglang:time_to_first_token_seconds_count{model_name="llama3-70b"} 50',
    ].join("\n"),
  },
];

const REASON_LABELS: Record<string, string> = {
  waiting_queue_pressure: "Waiting queue reached the split threshold",
  kv_cache_pressure: "KV-cache occupancy reached the memory pressure limit",
  ttft_slo_exceeded: "Average time to first token exceeded the target limit",
  kv_transfer_exceeds_prefill: "KV transfer time is slower than prefill compute",
  high_prefix_cache_locality: "High prefix reuse favors keeping prefill and decode together",
  within_colocated_envelope: "Queue, memory, and first-token time are within colocated limits",
  unknown_engine_telemetry: "Engine metrics could not be recognized (fail-closed)",
  interactive_waiting_queue: "Interactive requests are waiting in the queue",
  ttft_slo_breach: "Average time to first token crossed the preemption limit",
  running_request_saturation: "Running requests exceeded the concurrency cap",
};

function formatReason(reason: string): string {
  return REASON_LABELS[reason] ?? reason.replaceAll("_", " ");
}

function formatPercent(ratio: number | null): string {
  if (ratio === null) return "Not reported";
  return `${(ratio * 100).toFixed(1)}%`;
}

export function LiveTelemetryPanel() {
  const apiLive = isApiLive();

  // Section A: Middleware & W3C Trace Readout state
  const [middleware, setMiddleware] = useState<MiddlewareObservabilitySnapshot | null>(null);
  const [middlewareLoading, setMiddlewareLoading] = useState(false);
  const [middlewareError, setMiddlewareError] = useState<string | null>(null);
  const [middlewareUnavailable, setMiddlewareUnavailable] = useState(false);

  // Section B: Live vLLM/SGLang Prometheus Snapshot Analyzer state
  const [activePresetId, setActivePresetId] = useState<string>(PROMETHEUS_PRESETS[0].id);
  const [metricsText, setMetricsText] = useState<string>(PROMETHEUS_PRESETS[0].metricsText);
  const [snapshotResult, setSnapshotResult] = useState<EngineSnapshotResponse | null>(null);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotError, setSnapshotError] = useState<string | null>(null);

  const loadMiddleware = useCallback(async () => {
    if (!apiLive) return;
    setMiddlewareLoading(true);
    setMiddlewareError(null);
    setMiddlewareUnavailable(false);
    try {
      const data = await getMiddlewareObservability();
      if (!data) {
        setMiddleware(null);
        setMiddlewareUnavailable(true);
      } else {
        setMiddleware(data);
      }
    } catch (err) {
      setMiddlewareError(err instanceof Error ? err.message : "Unable to load middleware telemetry.");
    } finally {
      setMiddlewareLoading(false);
    }
  }, [apiLive]);

  useEffect(() => {
    if (!apiLive) return;
    let cancelled = false;
    setMiddlewareLoading(true);
    setMiddlewareError(null);
    setMiddlewareUnavailable(false);
    getMiddlewareObservability()
      .then((data) => {
        if (cancelled) return;
        if (!data) {
          setMiddleware(null);
          setMiddlewareUnavailable(true);
        } else {
          setMiddleware(data);
        }
      })
      .catch((err) => {
        if (cancelled) return;
        setMiddlewareError(
          err instanceof Error ? err.message : "Unable to load middleware telemetry.",
        );
      })
      .finally(() => {
        if (!cancelled) setMiddlewareLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [apiLive]);

  async function handleAnalyzeSnapshot() {
    if (!apiLive) return;
    setSnapshotLoading(true);
    setSnapshotError(null);
    try {
      const data = await ingestEngineSnapshot({ metrics_text: metricsText });
      if (!data) {
        setSnapshotResult(null);
        setSnapshotError("The live engine-snapshot endpoint is unavailable on this server.");
      } else {
        setSnapshotResult(data);
      }
    } catch (err) {
      setSnapshotResult(null);
      setSnapshotError(
        err instanceof Error ? err.message : "Unable to analyze Prometheus snapshot.",
      );
    } finally {
      setSnapshotLoading(false);
    }
  }

  function applyPreset(preset: ScrapePreset) {
    setActivePresetId(preset.id);
    setMetricsText(preset.metricsText);
    setSnapshotError(null);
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
    fontSize: "22px",
    fontFamily: "var(--font-display)",
    color: "var(--ink-primary)",
    lineHeight: 1.2,
    marginTop: "2px",
  };

  return (
    <section aria-label="Live backend telemetry and engine snapshot analyzer">
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "baseline",
          justifyContent: "space-between",
          gap: "8px",
          marginBottom: "10px",
        }}
      >
        <h2 style={{ margin: 0 }}>Live Backend Telemetry &amp; Engine Snapshot</h2>
        <span
          className="muted"
          style={{
            fontFamily: "var(--font-label)",
            fontSize: "12px",
            letterSpacing: "0.04em",
            textTransform: "uppercase",
          }}
        >
          {apiLive ? "FastAPI backend connected" : "Static mode (API offline)"}
        </span>
      </div>

      {/* Explicit provenance notice */}
      <div
        role="note"
        style={{
          background: "var(--tint)",
          border: "1px solid var(--border-subtle)",
          borderLeft: "4px solid var(--tone)",
          borderRadius: "6px",
          padding: "10px 14px",
          fontSize: "13px",
          marginBottom: "18px",
          overflowWrap: "anywhere",
        }}
      >
        <strong>
          Local / Synthetic Telemetry · claims_allowed: false · External Production Gate: false
        </strong>{" "}
        Read-only diagnostic view of local middleware counters and pasted Prometheus scrape text.
        It does not change cluster routing or authorize production deployment.
      </div>

      {/* Section A: Middleware & W3C Trace Readout */}
      <div
        style={{
          borderTop: "1px solid var(--border-subtle)",
          paddingTop: "16px",
          marginBottom: "22px",
        }}
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "10px",
            marginBottom: "10px",
          }}
        >
          <div style={{ minWidth: 0 }}>
            <h3 style={{ margin: "0 0 2px" }}>Middleware &amp; W3C Trace Readout</h3>
            <p className="muted" style={{ margin: 0, fontSize: "13px" }}>
              Live request counts, throttling, error totals, and W3C trace IDs echoed by{" "}
              <code>GET /api/v1/observability/middleware</code>.
            </p>
          </div>
          {apiLive && (
            <button
              type="button"
              onClick={loadMiddleware}
              disabled={middlewareLoading}
            >
              {middlewareLoading ? "Refreshing…" : "Refresh middleware readout"}
            </button>
          )}
        </div>

        {!apiLive ? (
          <div
            role="status"
            style={{
              ...cardStyle,
              borderLeft: "4px solid var(--border-strong)",
              fontSize: "14px",
            }}
          >
            Live middleware telemetry requires the running FastAPI backend. In this offline static
            snapshot, request counters and echoed W3C trace headers are not available.
          </div>
        ) : middlewareError ? (
          <div
            role="status"
            style={{
              ...cardStyle,
              background: "var(--danger-wash)",
              borderColor: "var(--accent-rust)",
              borderLeft: "4px solid var(--accent-rust)",
              fontSize: "14px",
            }}
          >
            <strong>Middleware readout error:</strong> {middlewareError}
          </div>
        ) : middlewareUnavailable ? (
          <div role="status" style={cardStyle}>
            The middleware observability route returned 404 on this backend instance.
          </div>
        ) : middleware ? (
          <div style={{ display: "grid", gap: "12px" }}>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 150px), 1fr))",
                gap: "10px",
              }}
            >
              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Total requests
                </div>
                <strong style={statNumberStyle}>{middleware.requests_total}</strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Since backend start
                </div>
              </div>

              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Throttled (HTTP 429)
                </div>
                <strong
                  style={{
                    ...statNumberStyle,
                    color:
                      middleware.rate_limited_total > 0
                        ? "var(--accent-rust)"
                        : "var(--ink-primary)",
                  }}
                >
                  {middleware.rate_limited_total}
                </strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Rate-limit cap:{" "}
                  {middleware.rate_limit_rps > 0
                    ? `${middleware.rate_limit_rps} req/s`
                    : "Off (0 req/s)"}
                </div>
              </div>

              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Errors (5xx / 4xx)
                </div>
                <strong
                  style={{
                    ...statNumberStyle,
                    color:
                      middleware.errors_total > 0
                        ? "var(--accent-rust)"
                        : "var(--ink-primary)",
                  }}
                >
                  {middleware.errors_total} / {middleware.client_errors_total}
                </strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Server 5xx · Client 4xx
                </div>
              </div>

              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  W3C trace headers
                </div>
                <strong style={statNumberStyle}>
                  {middleware.traceparent_propagated_total} / {middleware.traceparent_generated_total}
                </strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Propagated · Minted
                </div>
              </div>
            </div>

            <div style={{ ...cardStyle, fontSize: "13px" }}>
              <div className="muted" style={{ fontSize: "12px", marginBottom: "4px" }}>
                Last echoed W3C Trace ID (<code>X-AetherStack-Trace-Id</code>)
              </div>
              <code
                style={{
                  display: "block",
                  fontFamily: "var(--font-mono)",
                  overflowWrap: "anywhere",
                  wordBreak: "break-word",
                }}
              >
                {middleware.last_trace_id ?? "Not returned in response headers"}
              </code>
              {middleware.last_traceparent && (
                <div className="muted" style={{ fontSize: "12px", marginTop: "4px" }}>
                  <code>traceparent</code>:{" "}
                  <code style={{ overflowWrap: "anywhere", wordBreak: "break-word" }}>
                    {middleware.last_traceparent}
                  </code>
                </div>
              )}
            </div>
          </div>
        ) : (
          <div role="status" style={cardStyle}>
            {middlewareLoading
              ? "Loading middleware counters from FastAPI…"
              : "Click Refresh middleware readout to query the running backend."}
          </div>
        )}
      </div>

      {/* Section B: Live vLLM/SGLang Prometheus Snapshot Analyzer */}
      <div
        style={{
          borderTop: "1px solid var(--border-subtle)",
          paddingTop: "16px",
        }}
      >
        <h3 style={{ margin: "0 0 4px" }}>Live vLLM/SGLang Prometheus Snapshot Analyzer</h3>
        <p className="muted" style={{ margin: "0 0 12px", fontSize: "13px" }}>
          Pick a sample scrape or paste raw Prometheus <code>/metrics</code> text from vLLM or
          SGLang. The backend parses queue depth, KV-cache memory pressure, and first-token wait
          time via <code>POST /api/v1/telemetry/engine-snapshot</code>.
        </p>

        <div className="controls" style={{ marginTop: 0, marginBottom: "10px" }}>
          {PROMETHEUS_PRESETS.map((preset) => (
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

        <p className="muted" style={{ margin: "0 0 10px", fontSize: "13px" }}>
          {PROMETHEUS_PRESETS.find((p) => p.id === activePresetId)?.description ??
            "Custom Prometheus scrape payload."}
        </p>

        <label
          style={{
            display: "block",
            fontSize: "13px",
            fontWeight: 600,
            marginBottom: "6px",
          }}
        >
          Prometheus <code>/metrics</code> text
          <textarea
            value={metricsText}
            onChange={(e) => {
              setMetricsText(e.target.value);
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
            onClick={handleAnalyzeSnapshot}
            disabled={!apiLive || snapshotLoading || !metricsText.trim()}
          >
            {snapshotLoading ? "Analyzing…" : "Analyze Snapshot"}
          </button>
          {!apiLive && (
            <span className="muted" style={{ fontSize: "13px" }}>
              Requires the running FastAPI backend (unavailable in offline static mode).
            </span>
          )}
        </div>

        {snapshotError && (
          <div
            role="status"
            style={{
              ...cardStyle,
              background: "var(--danger-wash)",
              borderColor: "var(--accent-rust)",
              borderLeft: "4px solid var(--accent-rust)",
              fontSize: "14px",
              marginBottom: "12px",
            }}
          >
            <strong>Snapshot analysis error:</strong> {snapshotError}
          </div>
        )}

        {snapshotResult && (
          <div style={{ display: "grid", gap: "12px" }} aria-label="Engine snapshot analysis result">
            {/* Parsed metrics grid */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 145px), 1fr))",
                gap: "10px",
              }}
            >
              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Detected engine
                </div>
                <strong style={statNumberStyle}>{snapshotResult.snapshot.engine_kind}</strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  {snapshotResult.snapshot.raw_metrics_parsed} samples parsed
                </div>
              </div>

              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Waiting / Running queue
                </div>
                <strong
                  style={{
                    ...statNumberStyle,
                    color:
                      snapshotResult.snapshot.waiting > 0
                        ? "var(--accent-rust)"
                        : "var(--ink-primary)",
                  }}
                >
                  {snapshotResult.snapshot.waiting} / {snapshotResult.snapshot.running}
                </strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Waiting · Active on GPU
                </div>
              </div>

              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  KV-cache utilization
                </div>
                <strong
                  style={{
                    ...statNumberStyle,
                    color:
                      snapshotResult.snapshot.kv_cache_utilization !== null &&
                      snapshotResult.snapshot.kv_cache_utilization >= 0.75
                        ? "var(--accent-rust)"
                        : "var(--ink-primary)",
                  }}
                >
                  {formatPercent(snapshotResult.snapshot.kv_cache_utilization)}
                </strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Prefix hit: {formatPercent(snapshotResult.snapshot.prefix_cache_hit_rate)}
                </div>
              </div>

              <div style={cardStyle}>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Average TTFT
                </div>
                <strong
                  style={{
                    ...statNumberStyle,
                    color:
                      snapshotResult.snapshot.avg_ttft_ms !== null &&
                      snapshotResult.snapshot.avg_ttft_ms > 500
                        ? "var(--accent-rust)"
                        : "var(--ink-primary)",
                  }}
                >
                  {snapshotResult.snapshot.avg_ttft_ms !== null
                    ? `${snapshotResult.snapshot.avg_ttft_ms.toFixed(1)} ms`
                    : "Not reported"}
                </strong>
                <div className="muted" style={{ fontSize: "12px" }}>
                  Time to first token
                </div>
              </div>
            </div>

            {/* Recommendations grid */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 240px), 1fr))",
                gap: "12px",
              }}
            >
              <div
                style={{
                  ...cardStyle,
                  borderLeft: `4px solid ${
                    snapshotResult.disaggregation.mode === "disaggregated"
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
                    color:
                      snapshotResult.disaggregation.mode === "disaggregated"
                        ? "var(--accent-rust)"
                        : "var(--tone)",
                  }}
                >
                  Prefill / Decode Topology Recommendation
                </div>
                <strong style={{ ...statNumberStyle, fontSize: "20px", marginBottom: "6px" }}>
                  {snapshotResult.disaggregation.mode === "disaggregated"
                    ? "Disaggregated (split prefill and decode)"
                    : "Colocated (keep prefill and decode together)"}
                </strong>
                <ul style={{ margin: 0, paddingLeft: "18px", fontSize: "13px" }}>
                  {snapshotResult.disaggregation.reasons.map((reason) => (
                    <li key={reason}>
                      {formatReason(reason)} (<code>{reason}</code>)
                    </li>
                  ))}
                </ul>
              </div>

              <div
                style={{
                  ...cardStyle,
                  borderLeft: `4px solid ${
                    snapshotResult.rlvr_preemption.preempt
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
                    color: snapshotResult.rlvr_preemption.preempt
                      ? "var(--accent-rust)"
                      : "var(--tone)",
                  }}
                >
                  Off-Peak RLVR Preemption Check
                </div>
                <strong style={{ ...statNumberStyle, fontSize: "20px", marginBottom: "6px" }}>
                  {snapshotResult.rlvr_preemption.preempt
                    ? "Preempt or defer background RLVR"
                    : "Safe to run off-peak RLVR"}
                </strong>
                {snapshotResult.rlvr_preemption.reasons.length > 0 ? (
                  <ul style={{ margin: 0, paddingLeft: "18px", fontSize: "13px" }}>
                    {snapshotResult.rlvr_preemption.reasons.map((reason) => (
                      <li key={reason}>
                        {formatReason(reason)} (<code>{reason}</code>)
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="muted" style={{ margin: 0, fontSize: "13px" }}>
                    No waiting requests, KV-cache usage is below 70%, and average first-token wait
                    is below 400 ms.
                  </p>
                )}
              </div>
            </div>

            <p className="integrity" style={{ margin: 0 }}>
              Scope: <code>tenant_id={snapshotResult.tenant_id}</code> ·{" "}
              <code>read_only={String(snapshotResult.read_only)}</code> ·{" "}
              <code>claims_allowed=false</code> · <code>External Production Gate=false</code>
            </p>
          </div>
        )}
      </div>

      {/* Section C: Live Shadow-Policy Cost & Circuit-Breaker Evaluator */}
      <ShadowEvaluatorConsole />
    </section>
  );
}
