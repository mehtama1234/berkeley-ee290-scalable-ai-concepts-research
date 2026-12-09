import { useEffect, useState } from "react";
import { apiFetch, base } from "../api/client";
import { LimitBadge } from "./LimitBadge";

interface PlaneSummary {
  plane: number;
  name: string;
  status: "healthy" | "degraded" | "critical";
  alert_count: number;
}

interface PolicyAlert {
  code: string;
  plane: number;
  plane_name: string;
  severity: "critical" | "warning" | "info";
  fundamental_limit: string;
  metric_name: string;
  observed_value: string | number | boolean;
  threshold: string;
  title: string;
  diagnosis: string;
  blocks_deploy: boolean;
}

interface PolicyAction {
  action_id: string;
  plane: number;
  priority: number;
  alert_code: string;
  title: string;
  command_or_knob: string;
  expected_effect: string;
  reversible: boolean;
}

interface ControlPlaneReport {
  snapshot: Record<string, string | number | boolean>;
  overall_health: "healthy" | "degraded" | "critical";
  deploy_allowed: boolean;
  deploy_block_reasons: string[];
  plane_summaries: PlaneSummary[];
  alerts: PolicyAlert[];
  actions: PolicyAction[];
  evaluated_at: string;
}

interface DemoScenario {
  key: string;
  label: string;
  description: string;
  prometheus_sample: string;
  report: ControlPlaneReport;
}

interface DemoBundle {
  schema_version: string;
  mode_note: string;
  default_scenario: string;
  scenarios: Record<string, DemoScenario>;
}

const demoUrl = base + "static-data/control-plane-demo.json";
const ingestUrl = base + "api/v1/control-plane/ingest/prometheus";
const evaluateUrl = base + "api/v1/control-plane/evaluate";
const flywheelStatusUrl = base + "api/v1/flywheel/status";

interface FlywheelServiceStatus {
  status: string;
  cycle_status: string;
  cycles_completed?: number;
  last_cycle_at?: string | null;
  last_error?: string | null;
  failure_traces?: { received: number; enqueued: number; deduplicated: number };
}

function LiveFlywheelStatus() {
  const [status, setStatus] = useState<FlywheelServiceStatus>();

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const response = await apiFetch(flywheelStatusUrl);
        if (!response.ok) throw new Error("Flywheel service unavailable");
        const value = (await response.json()) as FlywheelServiceStatus;
        if (active) setStatus(value);
      } catch {
        if (active) setStatus({ status: "unavailable", cycle_status: "unknown" });
      }
      if (active) timer = setTimeout(() => void poll(), 5000);
    };
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  const running = status?.status === "running";
  const cycleState = status?.cycle_status ?? "checking";

  return (
    <aside className="stats" aria-label="Persistent flywheel service status">
      <div>
        <strong>{running ? "RUNNING" : status?.status === "unavailable" ? "UNAVAILABLE" : "CHECKING"}</strong>
        Persistent orchestrator
      </div>
      <div>
        <strong>{cycleState.toUpperCase()}</strong>
        Last cycle state
      </div>
      <div>
        <strong>{status?.cycles_completed ?? "—"}</strong>
        Completed cycles
      </div>
      <div>
        <strong>{status?.failure_traces?.enqueued ?? "—"}</strong>
        Failure traces queued
      </div>
      {status?.last_error && (
        <p role="status" className="bad">
          Latest cycle error: {status.last_error}
        </p>
      )}
    </aside>
  );
}

export function ControlPlanePanel() {
  const [bundle, setBundle] = useState<DemoBundle>();
  const [selectedKey, setSelectedKey] = useState<string>("healthy_fleet");
  const [report, setReport] = useState<ControlPlaneReport>();
  const [promText, setPromText] = useState<string>("");
  const [mode, setMode] = useState<"live" | "static">("static");
  const [statusNote, setStatusNote] = useState<string>("");
  const [busy, setBusy] = useState<boolean>(false);
  const [failed, setFailed] = useState<boolean>(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch(demoUrl, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw Error("Missing control-plane demo telemetry");
        return res.json() as Promise<DemoBundle>;
      })
      .then((data) => {
        setBundle(data);
        const key = data.default_scenario in data.scenarios
          ? data.default_scenario
          : Object.keys(data.scenarios)[0];
        const first = data.scenarios[key];
        setSelectedKey(key);
        setReport(first.report);
        setPromText(first.prometheus_sample);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, []);

  async function selectScenario(key: string) {
    if (!bundle) return;
    const scenario = bundle.scenarios[key];
    if (!scenario) return;
    setSelectedKey(key);
    setPromText(scenario.prometheus_sample);
    setStatusNote("");
    setBusy(true);
    try {
      const res = await apiFetch(evaluateUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(scenario.report.snapshot),
      });
      if (
        res.ok &&
        res.headers.get("content-type")?.includes("application/json")
      ) {
        setReport((await res.json()) as ControlPlaneReport);
        setMode("live");
        return;
      }
    } catch {
      // Fall back cleanly to pre-evaluated static scenario
    } finally {
      setBusy(false);
    }
    setReport(scenario.report);
    setMode("static");
  }

  async function ingestPrometheus() {
    if (!promText.trim()) return;
    setBusy(true);
    setStatusNote("");
    try {
      const res = await apiFetch(ingestUrl, {
        method: "POST",
        headers: { "Content-Type": "text/plain; charset=utf-8" },
        body: promText,
      });
      if (
        res.ok &&
        res.headers.get("content-type")?.includes("application/json")
      ) {
        setReport((await res.json()) as ControlPlaneReport);
        setMode("live");
        setStatusNote("Ingested raw Prometheus metrics into live control plane.");
        return;
      }
      if (res.status === 422) {
        const err = (await res.json().catch(() => ({}))) as { detail?: string };
        setStatusNote(
          "Prometheus parse error: " + (err.detail ?? "Check metric syntax."),
        );
        return;
      }
    } catch {
      // Static fallback below
    } finally {
      setBusy(false);
    }
    setMode("static");
    if (bundle && selectedKey in bundle.scenarios) {
      setReport(bundle.scenarios[selectedKey].report);
    }
    setStatusNote(
      "Live control-plane API unavailable; displaying pre-evaluated static demo scenario.",
    );
  }

  const activeScenario = bundle?.scenarios[selectedKey];

  return (
    <section aria-label="Five-plane control plane and policy advisor">
      <h2>5-Plane Control Plane &amp; Policy Advisor</h2>
      <p>
        Ingest live Prometheus/OpenMetrics telemetry or inspect pre-evaluated
        demo scenarios across all five AetherStack planes. Alerts map each
        breach to its fundamental limit, recommended remediation knob, and
        production deploy gate.
      </p>
      <LiveFlywheelStatus />
      {!report || !bundle ? (
        <p role="status">
          {failed
            ? "Control-plane demo telemetry could not be loaded."
            : "Loading control-plane telemetry…"}
        </p>
      ) : (
        <>
          <div className="controls" role="group" aria-label="Telemetry scenarios">
            {Object.values(bundle.scenarios).map((sc) => (
              <button
                key={sc.key}
                type="button"
                aria-pressed={selectedKey === sc.key}
                disabled={busy}
                onClick={() => void selectScenario(sc.key)}
              >
                {sc.label}
              </button>
            ))}
          </div>

          {activeScenario && (
            <p>
              <small>
                <strong>Demo scenario:</strong> {activeScenario.description}
              </small>
            </p>
          )}

          <div className="stats">
            <div>
              <strong>
                <span
                  className={report.overall_health === "healthy" ? "ok" : "bad"}
                  aria-hidden="true"
                />{" "}
                {report.overall_health.toUpperCase()}
              </strong>
              Overall fleet health
            </div>
            <div>
              <strong>
                <span
                  className={report.deploy_allowed ? "ok" : "bad"}
                  aria-hidden="true"
                />{" "}
                {report.deploy_allowed ? "ALLOWED" : "BLOCKED"}
              </strong>
              Deploy Gate
            </div>
            <div>
              <strong>{report.alerts.length}</strong>
              Active breakpoint alerts
            </div>
            <div>
              <strong>{mode === "live" ? "Live API" : "Static Demo"}</strong>
              Evaluation mode
            </div>
          </div>

          {!report.deploy_allowed && (
            <div className="alert" role="alert">
              <h3>Deploy Gate: BLOCKED</h3>
              <ul>
                {report.deploy_block_reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </div>
          )}

          <h3>Plane Health Summary</h3>
          <div className="scroll">
            <table aria-label="Five-plane health status">
              <thead>
                <tr>
                  <th>Plane</th>
                  <th>Name</th>
                  <th>Status</th>
                  <th>Alerts</th>
                </tr>
              </thead>
              <tbody>
                {report.plane_summaries.map((p) => (
                  <tr key={p.plane}>
                    <th>Plane {p.plane}</th>
                    <td>{p.name}</td>
                    <td>
                      <span
                        className={p.status === "healthy" ? "ok" : "bad"}
                        aria-hidden="true"
                      />{" "}
                      {p.status}
                    </td>
                    <td className="numeric">{p.alert_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>Active Alerts by Plane &amp; Fundamental Limit</h3>
          {report.alerts.length === 0 ? (
            <p>
              <span className="ok" aria-hidden="true" /> All 5 planes are within
              SLO bounds. No kill criteria triggered.
            </p>
          ) : (
            <div className="scroll">
              <table aria-label="Active policy alerts">
                <thead>
                  <tr>
                    <th>Plane</th>
                    <th>Severity</th>
                    <th>Fundamental Limit</th>
                    <th>Alert &amp; Diagnosis</th>
                    <th>Observed vs Threshold</th>
                  </tr>
                </thead>
                <tbody>
                  {report.alerts.map((a) => (
                    <tr key={a.code}>
                      <th>Plane {a.plane}</th>
                      <td>
                        <span
                          className={a.severity === "info" ? "ok" : "bad"}
                          aria-hidden="true"
                        />{" "}
                        {a.severity}
                      </td>
                      <td>
                        <LimitBadge name={a.fundamental_limit} />
                      </td>
                      <td>
                        <strong>{a.title}</strong>
                        <div>{a.diagnosis}</div>
                      </td>
                      <td>
                        <code>{String(a.observed_value)}</code>
                        <small>Target: {a.threshold}</small>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {report.actions.length > 0 && (
            <>
              <h3>Recommended Policy Actions</h3>
              <div className="scroll">
                <table aria-label="Recommended remediation actions">
                  <thead>
                    <tr>
                      <th>Priority</th>
                      <th>Plane</th>
                      <th>Action</th>
                      <th>Knob / Command</th>
                      <th>Expected Effect</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.actions.map((act) => (
                      <tr key={act.action_id}>
                        <td className="numeric">P{act.priority}</td>
                        <th>Plane {act.plane}</th>
                        <td>{act.title}</td>
                        <td>
                          <code>{act.command_or_knob}</code>
                        </td>
                        <td>{act.expected_effect}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          <details>
            <summary>Ingest raw Prometheus / OpenMetrics payload</summary>
            <p>
              Paste or edit Prometheus exposition lines and post to{" "}
              <code>POST /api/v1/control-plane/ingest/prometheus</code> (falls
              back to static demo data when offline).
            </p>
            <textarea
              aria-label="Raw Prometheus metrics"
              rows={8}
              style={{
                width: "100%",
                fontFamily: "ui-monospace, monospace",
                background: "var(--bg-canvas)",
                color: "var(--ink-primary)",
                border: "1px solid var(--border-subtle)",
                borderRadius: "6px",
                padding: "10px",
              }}
              value={promText}
              onChange={(e) => setPromText(e.target.value)}
            />
            <div className="controls">
              <button
                type="button"
                disabled={busy}
                onClick={() => void ingestPrometheus()}
              >
                {busy ? "Evaluating…" : "Ingest & Evaluate Prometheus"}
              </button>
              {statusNote && <small role="status">{statusNote}</small>}
            </div>
          </details>
        </>
      )}
    </section>
  );
}
