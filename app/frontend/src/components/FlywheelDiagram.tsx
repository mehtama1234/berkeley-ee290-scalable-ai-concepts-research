import { useState } from "react";
import { href } from "../api/client";
import type { Vision } from "../api/types";
import { LimitBadge } from "./shared";

const centers: [number, number][] = [
  [185, 112],
  [580, 92],
  [975, 112],
  [380, 340],
  [790, 340],
];

const captions = [
  "Kernel runtime",
  "Training fabric",
  "Post-training",
  "Serving plane",
  "Agent harness",
];

interface PlaneMeta {
  services: string[];
  equations: string[];
  primaryLab: string;
}

const PLANE_META: Record<string, PlaneMeta> = {
  "plane-1-silicon-aware-runtime": {
    services: ["kernel-profiler", "kv-allocator"],
    equations: [
      "OI = FLOPs / HBM bytes (Roofline ridge)",
      "MLA KV = d_c · L · bytes (28.4× compression)",
    ],
    primaryLab: "lab01",
  },
  "plane-2-lifecycle-training-fabric": {
    services: ["lifecycle-planner", "audit_retention"],
    equations: [
      "C_life = 6·N·D_train + 2·N·D_serve",
      "PP_bubble = (p - 1) / (M + p - 1)",
    ],
    primaryLab: "lab03",
  },
  "plane-3-rollout-posttraining-studio": {
    services: ["orchestrator", "shadow_evaluator"],
    equations: [
      "GRPO zero-adv = p^G + (1 - p)^G",
      "Async speedup = T_max / T_cap",
    ],
    primaryLab: "lab05",
  },
  "plane-4-disaggregated-serving-plane": {
    services: ["router-go", "shadow_evaluator"],
    equations: [
      "t_kv = KV_bytes / BW_rdma",
      "p99 ITL isolated from prefill stalls",
    ],
    primaryLab: "lab06",
  },
  "plane-5-verified-harness-security-os": {
    services: ["guardrails", "orchestrator", "audit_retention"],
    equations: [
      "P_chain = (p + (1 - p)·r)^T vs p^T",
      "Bypass = ∏(1 - defense_i)",
    ],
    primaryLab: "lab07",
  },
};

const DEFAULT_META: PlaneMeta = {
  services: ["router-go", "guardrails", "orchestrator", "audit_retention", "shadow_evaluator"],
  equations: ["First-principles limit bound"],
  primaryLab: "lab01",
};

export function FlywheelDiagram({ vision }: { vision: Vision }) {
  const [selectedPlaneIdx, setSelectedPlaneIdx] = useState(0);
  const [edge, setEdge] = useState(0);

  const activePlane = vision.planes[selectedPlaneIdx] ?? vision.planes[0];
  const selectedLoop = vision.flywheels[edge] ?? vision.flywheels[0];
  const meta = PLANE_META[activePlane.id] ?? DEFAULT_META;

  const connectedLoops = vision.flywheels.filter(
    (f) => f.from_plane === activePlane.id || f.to_plane === activePlane.id,
  );
  const connectedHandoffs = vision.handoffs.filter(
    (h) => h.from_plane === activePlane.id || h.to_plane === activePlane.id,
  );

  function selectPlane(idx: number) {
    setSelectedPlaneIdx(idx);
    const planeId = vision.planes[idx]?.id;
    if (!planeId) return;
    const loopIdx = vision.flywheels.findIndex(
      (f) => f.from_plane === planeId || f.to_plane === planeId,
    );
    if (loopIdx >= 0) setEdge(loopIdx);
  }

  function selectLoop(idx: number) {
    setEdge(idx);
    const loop = vision.flywheels[idx];
    if (!loop) return;
    const fromIdx = vision.planes.findIndex((p) => p.id === loop.from_plane);
    if (fromIdx >= 0) setSelectedPlaneIdx(fromIdx);
  }

  return (
    <section aria-label="Interactive Plane 1 to 5 AetherStack Architecture Canvas">
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "baseline",
          justifyContent: "space-between",
          gap: "8px 16px",
          marginBottom: "12px",
        }}
      >
        <div>
          <p className="eyebrow" style={{ marginBottom: "4px" }}>
            Plane 1–5 AetherStack Architecture Canvas
          </p>
          <h2 style={{ margin: 0 }}>Cross-plane flywheel</h2>
        </div>
        <span className="muted" style={{ fontSize: "13px" }}>
          Select any plane or causal loop to inspect limits, equations, and control-plane services.
        </span>
      </div>

      {/* Plane 1-5 quick selector pills — crisp at 320px, 390px, and 1440px */}
      <div
        className="controls"
        role="group"
        aria-label="Select architecture plane"
        style={{ marginTop: "8px", marginBottom: "12px" }}
      >
        {vision.planes.map((p, i) => {
          const isSelected = i === selectedPlaneIdx;
          return (
            <button
              key={p.id}
              type="button"
              aria-pressed={isSelected}
              onClick={() => selectPlane(i)}
              style={{
                fontSize: "13px",
                padding: "6px 10px",
                borderColor: isSelected ? "var(--accent-rust)" : "var(--border-subtle)",
              }}
            >
              Plane 0{p.order}: {captions[i] ?? p.name}
            </button>
          );
        })}
      </div>

      {/* Responsive SVG canvas: minWidth: 0 prevents horizontal overflow at 320px/390px */}
      <div
        className="diagram"
        style={{
          overflow: "hidden",
          padding: "8px",
          background: "var(--bg-canvas)",
          borderColor: "var(--border-subtle)",
        }}
      >
        <svg
          viewBox="0 0 1160 460"
          role="img"
          aria-label="Interactive architecture diagram with five linked product planes"
          style={{
            display: "block",
            width: "100%",
            minWidth: 0,
            maxWidth: "100%",
            height: "auto",
          }}
        >
          <defs>
            <marker
              id="arrow-active"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto"
            >
              <path d="M0 0 L10 5 L0 10Z" fill="var(--accent-rust)" />
            </marker>
            <marker
              id="arrow-muted"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto"
            >
              <path d="M0 0 L10 5 L0 10Z" fill="var(--chart)" />
            </marker>
          </defs>

          {/* Subtle architectural grid backdrop */}
          <rect
            x="8"
            y="8"
            width="1144"
            height="444"
            rx="10"
            style={{
              fill: "var(--bg-canvas)",
              stroke: "var(--border-subtle)",
              strokeWidth: 1,
              strokeDasharray: "4 6",
            }}
          />

          {/* Structural handoff links */}
          {vision.handoffs.map((h, idx) => {
            const fromIdx = vision.planes.findIndex((p) => p.id === h.from_plane);
            const toIdx = vision.planes.findIndex((p) => p.id === h.to_plane);
            if (fromIdx < 0 || toIdx < 0) return null;
            const [x1, y1] = centers[fromIdx];
            const [x2, y2] = centers[toIdx];
            const touchesActive =
              h.from_plane === activePlane.id || h.to_plane === activePlane.id;
            return (
              <line
                key={`handoff-${idx}`}
                x1={x1}
                y1={y1}
                x2={x2}
                y2={y2}
                style={{
                  stroke: touchesActive ? "var(--tone)" : "var(--border-subtle)",
                  strokeWidth: touchesActive ? 2.5 : 1.5,
                  strokeDasharray: touchesActive ? "none" : "5 5",
                  opacity: touchesActive ? 0.9 : 0.55,
                }}
              />
            );
          })}

          {/* Causal flywheel loops */}
          {vision.flywheels.map((e, i) => {
            const fromIdx = vision.planes.findIndex((p) => p.id === e.from_plane);
            const toIdx = vision.planes.findIndex((p) => p.id === e.to_plane);
            if (fromIdx < 0 || toIdx < 0) return null;
            const [x, y] = centers[fromIdx];
            const [u, v] = centers[toIdx];
            const isSelectedLoop = i === edge;
            const touchesPlane =
              e.from_plane === activePlane.id || e.to_plane === activePlane.id;
            const midX = (x + u) / 2;
            const midY = (y + v) / 2 - (i === 0 ? 34 : i === 1 ? 12 : -26);
            return (
              <g key={e.id}>
                <path
                  className={isSelectedLoop ? "selected" : ""}
                  d={`M ${x} ${y - 48} Q ${midX} ${midY} ${u} ${v + 50}`}
                  markerEnd={
                    isSelectedLoop || touchesPlane
                      ? "url(#arrow-active)"
                      : "url(#arrow-muted)"
                  }
                  onMouseEnter={() => setEdge(i)}
                  onClick={() => selectLoop(i)}
                  style={{
                    cursor: "pointer",
                    fill: "none",
                    stroke: isSelectedLoop
                      ? "var(--accent-rust)"
                      : touchesPlane
                        ? "var(--tone)"
                        : "var(--chart)",
                    strokeWidth: isSelectedLoop ? 4.5 : touchesPlane ? 3 : 2,
                    opacity: isSelectedLoop ? 1 : touchesPlane ? 0.85 : 0.45,
                  }}
                />
              </g>
            );
          })}

          {/* 5 Interactive Plane Nodes */}
          {vision.planes.map((p, i) => {
            const [x, y] = centers[i];
            const isSelected = i === selectedPlaneIdx;
            const isInSelectedLoop =
              selectedLoop &&
              (selectedLoop.from_plane === p.id || selectedLoop.to_plane === p.id);
            const nodeMeta = PLANE_META[p.id] ?? DEFAULT_META;
            return (
              <g
                key={p.id}
                role="button"
                tabIndex={0}
                aria-label={`Plane 0${p.order}: ${p.name}`}
                aria-pressed={isSelected}
                className={isSelected || isInSelectedLoop ? "lit" : ""}
                onClick={() => selectPlane(i)}
                onKeyDown={(ev) => {
                  if (ev.key === "Enter" || ev.key === " ") {
                    ev.preventDefault();
                    selectPlane(i);
                  }
                }}
                style={{ cursor: "pointer" }}
              >
                <rect
                  x={x - 152}
                  y={y - 52}
                  width="304"
                  height="104"
                  rx="8"
                  style={{
                    fill: isSelected ? "var(--tint)" : "var(--bg-surface)",
                    stroke: isSelected
                      ? "var(--accent-rust)"
                      : isInSelectedLoop
                        ? "var(--tone)"
                        : "var(--border-subtle)",
                    strokeWidth: isSelected ? 3.5 : isInSelectedLoop ? 2.5 : 1.5,
                  }}
                />
                <text
                  x={x}
                  y={y - 24}
                  style={{
                    fill: isSelected ? "var(--accent-rust)" : "var(--tone)",
                    fontWeight: 700,
                    fontSize: "13px",
                    letterSpacing: "0.08em",
                  }}
                >
                  PLANE 0{p.order}
                </text>
                <text
                  className="node-name"
                  x={x}
                  y={y + 4}
                  style={{
                    fill: "var(--ink-primary)",
                    fontFamily: "Georgia, serif",
                    fontSize: "23px",
                    fontWeight: isSelected ? 700 : 400,
                  }}
                >
                  {captions[i] ?? p.name}
                </text>
                <text
                  x={x}
                  y={y + 26}
                  style={{
                    fill: "var(--ink-muted)",
                    fontSize: "13px",
                  }}
                >
                  {p.fundamental_limits[0]?.replaceAll("_", " ")}
                </text>
                <text
                  x={x}
                  y={y + 44}
                  style={{
                    fill: "var(--ink-muted)",
                    fontFamily: "ui-monospace, monospace",
                    fontSize: "11px",
                  }}
                >
                  {nodeMeta.services.join(" · ")}
                </text>
                <title>
                  {[p.name, ...p.fundamental_limits, ...nodeMeta.services].join(" · ")}
                </title>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Causal Loop selector buttons */}
      <div className="controls" role="group" aria-label="Highlight causal flywheel loop">
        {vision.flywheels.map((e, i) => (
          <button
            type="button"
            aria-pressed={edge === i}
            onFocus={() => selectLoop(i)}
            onMouseEnter={() => setEdge(i)}
            onClick={() => selectLoop(i)}
            key={e.id}
          >
            Loop {i + 1}: {e.name.split("->")[0].trim()}
          </button>
        ))}
      </div>

      {/* Active Causal Loop summary */}
      <div
        style={{
          padding: "12px 16px",
          borderLeft: "4px solid var(--accent-rust)",
          background: "var(--bg-canvas)",
          borderRadius: "4px",
          marginBottom: "16px",
        }}
      >
        <h3 style={{ margin: "0 0 4px" }}>{selectedLoop.name}</h3>
        <p style={{ margin: 0, color: "var(--ink-muted)", fontSize: "14px" }}>
          {selectedLoop.mechanism}
        </p>
      </div>

      {/* Selected Plane Inspector Panel */}
      <div
        aria-label={`Selected plane details: ${activePlane.name}`}
        style={{
          border: "1px solid var(--border-subtle)",
          borderRadius: "8px",
          padding: "16px",
          background: "var(--bg-canvas)",
          display: "grid",
          gap: "12px",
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
          <div>
            <span
              style={{
                fontSize: "12px",
                fontWeight: 700,
                letterSpacing: "0.1em",
                textTransform: "uppercase",
                color: "var(--tone)",
              }}
            >
              PLANE 0{activePlane.order} INSPECTOR
            </span>
            <h3 style={{ margin: "2px 0 0", fontFamily: "Georgia, serif", fontSize: "20px" }}>
              {activePlane.name}
            </h3>
          </div>
          <div>
            {activePlane.fundamental_limits.map((lim) => (
              <LimitBadge key={lim} name={lim} />
            ))}
          </div>
        </div>

        <p style={{ margin: 0, color: "var(--ink-muted)", fontSize: "14px" }}>
          <strong>North star:</strong> {activePlane.north_star}
        </p>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 220px), 1fr))",
            gap: "12px",
          }}
        >
          <div
            style={{
              background: "var(--bg-surface)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "6px",
              padding: "12px",
            }}
          >
            <div
              style={{
                fontSize: "11px",
                fontWeight: 700,
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                color: "var(--ink-muted)",
                marginBottom: "6px",
              }}
            >
              Key Equations
            </div>
            <ul style={{ margin: 0, paddingLeft: "18px", fontSize: "13px" }}>
              {meta.equations.map((eq) => (
                <li key={eq} style={{ marginBottom: "4px" }}>
                  <code>{eq}</code>
                </li>
              ))}
            </ul>
          </div>

          <div
            style={{
              background: "var(--bg-surface)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "6px",
              padding: "12px",
            }}
          >
            <div
              style={{
                fontSize: "11px",
                fontWeight: 700,
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                color: "var(--ink-muted)",
                marginBottom: "6px",
              }}
            >
              Control-Plane Services
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
              {meta.services.map((svc) => (
                <code
                  key={svc}
                  style={{
                    fontSize: "12px",
                    padding: "3px 8px",
                    borderRadius: "4px",
                    background: "var(--tint)",
                    color: "var(--ink-primary)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  {svc}
                </code>
              ))}
            </div>
          </div>

          <div
            style={{
              background: "var(--bg-surface)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "6px",
              padding: "12px",
            }}
          >
            <div
              style={{
                fontSize: "11px",
                fontWeight: 700,
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                color: "var(--ink-muted)",
                marginBottom: "6px",
              }}
            >
              Linked Loops &amp; Handoffs ({connectedLoops.length} loops · {connectedHandoffs.length} handoffs)
            </div>
            <ul style={{ margin: 0, paddingLeft: "18px", fontSize: "13px" }}>
              {connectedLoops.length > 0 ? (
                connectedLoops.map((l) => <li key={l.id}>{l.name}</li>)
              ) : (
                connectedHandoffs.slice(0, 2).map((h, idx) => (
                  <li key={idx}>{h.mechanism}</li>
                ))
              )}
            </ul>
          </div>
        </div>

        <div className="controls" style={{ margin: "4px 0 0" }}>
          <a
            className="button-primary"
            href={href("/planes/" + activePlane.id)}
            style={{ margin: 0, minHeight: "38px", fontSize: "14px" }}
          >
            Open Plane 0{activePlane.order} dossier
          </a>
          <a
            className="button-secondary"
            href={href("/lab?lab=" + meta.primaryLab)}
            style={{ margin: 0, minHeight: "38px", fontSize: "14px" }}
          >
            Run {meta.primaryLab.toUpperCase()} in Tradeoff Lab
          </a>
          <a
            href={href("/lab")}
            style={{ fontSize: "14px", padding: "6px 4px" }}
          >
            All labs →
          </a>
        </div>
      </div>
    </section>
  );
}
