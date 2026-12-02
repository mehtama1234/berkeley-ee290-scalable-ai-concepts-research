import { useState } from "react";
import { href } from "../api/client";
import type { Vision } from "../api/types";
const centers = [
  [185, 100],
  [580, 82],
  [975, 100],
  [380, 325],
  [800, 325],
];
const captions = [
  "Kernel runtime",
  "Training fabric",
  "Post-training",
  "Serving plane",
  "Agent harness",
];
export function FlywheelDiagram({ vision }: { vision: Vision }) {
  const [edge, setEdge] = useState(0);
  const selected = vision.flywheels[edge];
  return (
    <section>
      <h2>Cross-plane flywheel</h2>
      <div className="diagram">
        <svg
          viewBox="0 0 1160 440"
          aria-label="Interactive architecture diagram with five linked product planes"
        >
          <defs>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto"
            >
              <path d="M0 0 L10 5 L0 10Z" fill="currentColor" />
            </marker>
          </defs>
          {[
            [1, 0],
            [0, 3],
            [2, 3],
            [3, 4],
          ].map(([a, b]) => (
            <line
              key={a + "-" + b}
              x1={centers[a][0]}
              y1={centers[a][1]}
              x2={centers[b][0]}
              y2={centers[b][1]}
              stroke="var(--border-subtle)"
              strokeWidth="3"
            />
          ))}
          {vision.flywheels.map((e, i) => {
            const [x, y] =
                centers[vision.planes.findIndex((p) => p.id === e.from_plane)],
              [u, v] =
                centers[vision.planes.findIndex((p) => p.id === e.to_plane)];
            return (
              <path
                key={e.id}
                className={i === edge ? "selected" : ""}
                d={`M ${x} ${y - 47} Q ${(x + u) / 2} ${(y + v) / 2} ${u} ${v + 48}`}
                markerEnd="url(#arrow)"
                onMouseEnter={() => setEdge(i)}
              />
            );
          })}
          {vision.planes.map((p, i) => {
            const [x, y] = centers[i];
            return (
              <a href={href("/planes/" + p.id)} key={p.id} aria-label={p.name}>
                <g
                  className={
                    [selected.from_plane, selected.to_plane].includes(p.id)
                      ? "lit"
                      : ""
                  }
                >
                  <rect x={x - 146} y={y - 46} width="292" height="92" rx="8" />
                  <text x={x} y={y - 14}>
                    PLANE 0{p.order}
                  </text>
                  <text className="node-name" x={x} y={y + 15}>
                    {captions[i]}
                  </text>
                  <title>
                    {[p.name, ...p.fundamental_limits, ...p.kpis].join(" · ")}
                  </title>
                  <text x={x} y={y + 35}>
                    {p.fundamental_limits[0].replaceAll("_", " ")}
                  </text>
                </g>
              </a>
            );
          })}
        </svg>
      </div>
      <div className="controls">
        {vision.flywheels.map((e, i) => (
          <button
            aria-pressed={edge === i}
            onFocus={() => setEdge(i)}
            onMouseEnter={() => setEdge(i)}
            onClick={() => setEdge(i)}
            key={e.id}
          >
            Loop {i + 1}
          </button>
        ))}
      </div>
      <h3>{selected.name}</h3>
      <p>{selected.mechanism}</p>
    </section>
  );
}
