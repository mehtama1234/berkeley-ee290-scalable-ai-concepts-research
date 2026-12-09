import { useState } from "react";
import type { Alert, Point } from "../api/types";
import { label, pretty } from "./shared";

function formatDelta(baseline: number, simulated: number): string {
  const diff = simulated - baseline;
  const sign = diff > 0 ? "+" : "";
  if (Math.abs(baseline) > Number.EPSILON) {
    const pct = (diff / Math.abs(baseline)) * 100;
    const ratio = simulated / baseline;
    return `${sign}${pretty(diff)} (${sign}${pct.toFixed(1)}% · ${ratio.toFixed(2)}×)`;
  }
  return `${sign}${pretty(diff)}`;
}

export function TradeoffChart({
  series,
  alerts = [],
}: {
  series: Point[];
  alerts?: Alert[];
}) {
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const [hoveredRole, setHoveredRole] = useState<"baseline" | "scenario">("scenario");

  const hasBreakpoint = alerts.length > 0;
  const inspected =
    activeIndex !== null && series[activeIndex] ? series[activeIndex] : null;

  return (
    <div
      className="chart"
      style={{
        display: "grid",
        gap: "12px",
        background: "var(--bg-canvas)",
        border: "1px solid var(--border-subtle)",
        borderRadius: "8px",
        padding: "14px",
        minWidth: 0,
      }}
    >
      {/* Legend & Breakpoint Header */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "8px 14px",
          borderBottom: "1px solid var(--border-subtle)",
          paddingBottom: "8px",
          fontSize: "13px",
        }}
      >
        <p
          style={{
            margin: 0,
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            gap: "12px",
          }}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
            <i style={{ background: "var(--chart)", borderRadius: "2px" }} />
            <span>Baseline</span>
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
            <i
              style={{
                background: hasBreakpoint ? "var(--accent-rust)" : "var(--tone)",
                borderRadius: "2px",
              }}
            />
            <span>Scenario</span>
          </span>
          {hasBreakpoint && (
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "5px",
                color: "var(--accent-rust)",
                fontWeight: 600,
              }}
            >
              <span
                aria-hidden="true"
                style={{
                  display: "inline-block",
                  width: "8px",
                  height: "8px",
                  borderRadius: "50%",
                  background: "var(--accent-rust)",
                }}
              />
              Breakpoint active ({alerts.length})
            </span>
          )}
        </p>
        <span className="muted" style={{ fontSize: "12px" }}>
          Hover or Tab/Arrow keys to inspect exact points
        </span>
      </div>

      {/* Per-metric Signal-Desk SVG charts (1 SVG per series point to preserve exact index mapping) */}
      {series.map((p, idx) => {
        const maxVal = Math.max(Math.abs(p.simulated), Math.abs(p.baseline), Number.EPSILON);
        const niceMax = maxVal * 1.12;
        const leftPad = 68;
        const rightPad = 20;
        const plotW = 500 - leftPad - rightPad;
        const baseX = leftPad + (Math.max(0, p.baseline) / niceMax) * plotW;
        const simX = leftPad + (Math.max(0, p.simulated) / niceMax) * plotW;
        const isActive = activeIndex === idx;
        const diverged =
          Math.abs(p.baseline) > Number.EPSILON &&
          Math.abs(p.simulated - p.baseline) / Math.abs(p.baseline) >= 0.25;
        const showMarker = hasBreakpoint && diverged;
        const scenarioColor = hasBreakpoint ? "var(--accent-rust)" : "var(--tone)";
        const ticks = [0, 0.25, 0.5, 0.75, 1];

        return (
          <div
            key={p.metric}
            tabIndex={0}
            role="group"
            aria-label={`Inspect ${label(p.metric)}`}
            onMouseEnter={() => {
              setActiveIndex(idx);
              setHoveredRole("scenario");
            }}
            onMouseLeave={() => setActiveIndex(null)}
            onFocus={() => setActiveIndex(idx)}
            onBlur={() => setActiveIndex(null)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown" && idx < series.length - 1) {
                e.preventDefault();
                setActiveIndex(idx + 1);
              } else if (e.key === "ArrowUp" && idx > 0) {
                e.preventDefault();
                setActiveIndex(idx - 1);
              } else if (e.key === "Escape") {
                setActiveIndex(null);
              } else if (e.key === "ArrowLeft") {
                e.preventDefault();
                setHoveredRole("baseline");
              } else if (e.key === "ArrowRight") {
                e.preventDefault();
                setHoveredRole("scenario");
              }
            }}
            style={{
              background: isActive ? "var(--tint)" : "var(--bg-surface)",
              border: `1px solid ${isActive ? scenarioColor : "var(--border-subtle)"}`,
              borderRadius: "6px",
              padding: "10px 12px 8px",
              transition: "border-color 120ms ease, background-color 120ms ease",
              minWidth: 0,
            }}
          >
            <div
              className="row"
              style={{
                margin: "0 0 6px",
                fontSize: "13px",
                gap: "6px 12px",
              }}
            >
              <span style={{ fontWeight: 600, color: "var(--ink-primary)" }}>
                {label(p.metric)}
              </span>
              <code
                style={{
                  fontSize: "12px",
                  color: "var(--ink-muted)",
                  whiteSpace: "nowrap",
                }}
              >
                {pretty(p.baseline)} →{" "}
                <strong style={{ color: scenarioColor }}>
                  {pretty(p.simulated)}
                </strong>
              </code>
            </div>

            <svg
              viewBox="0 0 500 84"
              preserveAspectRatio="xMidYMid meet"
              role="img"
              aria-label={
                label(p.metric) +
                " baseline " +
                p.baseline +
                " scenario " +
                p.simulated
              }
              style={{
                width: "100%",
                height: "auto",
                display: "block",
                minWidth: 0,
              }}
            >
              {/* Vertical gridlines & axis ticks */}
              {ticks.map((t) => {
                const tx = leftPad + t * plotW;
                const val = t * niceMax;
                return (
                  <g key={t}>
                    <line
                      x1={tx}
                      y1={8}
                      x2={tx}
                      y2={62}
                      style={{
                        stroke: "var(--border-subtle)",
                        strokeWidth: t === 0 ? 1.5 : 1,
                        strokeDasharray: t === 0 ? "none" : "3 3",
                        opacity: t === 0 ? 0.95 : 0.65,
                      }}
                    />
                    <text
                      x={tx}
                      y={77}
                      textAnchor={t === 0 ? "start" : t === 1 ? "end" : "middle"}
                      style={{
                        fill: "var(--ink-muted)",
                        fontSize: "10px",
                        fontFamily: "ui-monospace, monospace",
                      }}
                    >
                      {pretty(val)}
                    </text>
                  </g>
                );
              })}

              {/* X-axis spine */}
              <line
                x1={leftPad}
                y1={62}
                x2={leftPad + plotW}
                y2={62}
                style={{ stroke: "var(--ink-muted)", strokeWidth: 1.2 }}
              />

              {/* Y-axis row labels */}
              <text
                x={leftPad - 8}
                y={26}
                textAnchor="end"
                style={{
                  fill: "var(--ink-muted)",
                  fontSize: "11px",
                  fontFamily: "system-ui, sans-serif",
                }}
              >
                Baseline
              </text>
              <text
                x={leftPad - 8}
                y={50}
                textAnchor="end"
                style={{
                  fill: "var(--ink-primary)",
                  fontSize: "11px",
                  fontWeight: 600,
                  fontFamily: "system-ui, sans-serif",
                }}
              >
                Scenario
              </text>

              {/* Baseline bar */}
              <rect
                x={leftPad}
                y={15}
                width={Math.max(2, baseX - leftPad)}
                height={14}
                rx={2}
                style={{ fill: "var(--chart)" }}
                onMouseEnter={() => {
                  setActiveIndex(idx);
                  setHoveredRole("baseline");
                }}
              />

              {/* Scenario bar */}
              <rect
                x={leftPad}
                y={39}
                width={Math.max(2, simX - leftPad)}
                height={14}
                rx={2}
                style={{ fill: scenarioColor }}
                onMouseEnter={() => {
                  setActiveIndex(idx);
                  setHoveredRole("scenario");
                }}
              />

              {/* Baseline reference vertical hairline across scenario bar */}
              <line
                x1={baseX}
                y1={12}
                x2={baseX}
                y2={58}
                style={{
                  stroke: "var(--ink-muted)",
                  strokeWidth: 1.2,
                  strokeDasharray: "2 2",
                }}
              />

              {/* Breakpoint / threshold callout marker */}
              {showMarker && (
                <g>
                  <line
                    x1={simX}
                    y1={8}
                    x2={simX}
                    y2={62}
                    style={{
                      stroke: "var(--accent-rust)",
                      strokeWidth: 1.5,
                      strokeDasharray: "3 2",
                    }}
                  />
                  <polygon
                    points={`${simX},4 ${simX - 4.5},11 ${simX + 4.5},11`}
                    style={{ fill: "var(--accent-rust)" }}
                  />
                </g>
              )}

              {/* Interactive inspection point markers */}
              <circle
                cx={baseX}
                cy={22}
                r={isActive && hoveredRole === "baseline" ? 5 : 3.5}
                style={{
                  fill: "var(--bg-surface)",
                  stroke: "var(--chart)",
                  strokeWidth: 2,
                }}
              />
              <circle
                cx={simX}
                cy={46}
                r={isActive && hoveredRole === "scenario" ? 5.5 : 4}
                style={{
                  fill: "var(--bg-surface)",
                  stroke: scenarioColor,
                  strokeWidth: 2.2,
                }}
              />
            </svg>
          </div>
        );
      })}

      {/* Viewport-safe interactive point inspection tooltip / readout (never overflows at 320px/390px) */}
      <div
        role="status"
        aria-live="polite"
        style={{
          background: "var(--bg-surface)",
          border: `1px solid ${inspected ? (hasBreakpoint ? "var(--accent-rust)" : "var(--tone)") : "var(--border-subtle)"}`,
          borderRadius: "6px",
          padding: "10px 12px",
          fontSize: "13px",
          display: "grid",
          gap: "4px",
        }}
      >
        {inspected ? (
          <>
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                gap: "6px",
              }}
            >
              <strong>{label(inspected.metric)}</strong>
              <span className="muted" style={{ fontSize: "12px" }}>
                Active focus: {hoveredRole === "baseline" ? "Baseline" : "Scenario"}
              </span>
            </div>
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: "8px 16px",
                fontFamily: "ui-monospace, monospace",
                fontSize: "12px",
              }}
            >
              <span>Baseline X: {inspected.baseline}</span>
              <span>Scenario Y: {inspected.simulated}</span>
              <span>Delta: {formatDelta(inspected.baseline, inspected.simulated)}</span>
            </div>
            {hasBreakpoint && (
              <div style={{ color: "var(--accent-rust)", fontSize: "12px" }}>
                Threshold callout: {alerts[0].code} — {alerts[0].message}
              </div>
            )}
          </>
        ) : (
          <span className="muted" style={{ fontSize: "12px" }}>
            Point inspector ready — hover or focus any metric row above to view exact baseline/scenario coordinates and delta.
          </span>
        )}
      </div>
    </div>
  );
}
