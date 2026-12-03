import type { Point } from "../api/types";
import { label, pretty } from "./shared";
export function TradeoffChart({ series }: { series: Point[] }) {
  return (
    <div className="chart">
      <p>
        <i /> Baseline <i /> Scenario
      </p>
      {series.map((p) => {
        const max = Math.max(p.simulated, p.baseline, Number.EPSILON);
        return (
          <div key={p.metric}>
            <div className="row">
              <span>{label(p.metric)}</span>
              <code>
                {pretty(p.baseline)} / {pretty(p.simulated)}
              </code>
            </div>
            <svg
              viewBox="0 0 500 18"
              preserveAspectRatio="none"
              role="img"
              aria-label={
                label(p.metric) +
                " baseline " +
                p.baseline +
                " scenario " +
                p.simulated
              }
            >
              <rect width={(500 * p.baseline) / max} height="6" />
              <rect width={(500 * p.simulated) / max} y="10" height="6" />
            </svg>
          </div>
        );
      })}
    </div>
  );
}
