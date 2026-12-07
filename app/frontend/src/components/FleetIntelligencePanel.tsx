import { useEffect, useState } from "react";
import { apiFetch, base } from "../api/client";
import { LimitBadge } from "./shared";

interface FleetRepo {
  repo: string;
  mml_packets: number;
  lab_scripts: number;
  verified_lab_results: number;
  primary_plane: string;
  top_limit: string;
}

interface FleetIntelligence {
  generated_at: string;
  totals: {
    repos_scanned: number;
    mml_packets: number;
    lab_scripts: number;
    claims_allowed_true: number;
    draft_awaiting_meaning_review: number;
  };
  by_fundamental_limit: Record<string, number>;
  by_aetherstack_plane: Record<string, number>;
  repos: FleetRepo[];
}

export function FleetIntelligencePanel() {
  const [data, setData] = useState<FleetIntelligence | null>(null);
  const [source, setSource] = useState<"live" | "snapshot">();
  const [error, setError] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    apiFetch(base + "api/v1/fleet/intelligence", { signal: ctrl.signal })
      .then((res) => {
        if (!res.ok) throw new Error("fallback");
        return res.json();
      })
      .then((value) => {
        if (!ctrl.signal.aborted) {
          setSource("live");
          setData(value);
        }
      })
      .catch(() =>
        fetch(base + "static-data/cross-atlas-intelligence.json", {
          signal: ctrl.signal,
        }).then((res) => {
          if (!res.ok) throw new Error("missing");
          return res.json();
        }),
      )
      .then((value) => {
        if (value && !ctrl.signal.aborted) {
          setSource("snapshot");
          setData(value);
        }
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setError(true);
      });
    return () => ctrl.abort();
  }, []);

  if (error) return null;
  if (!data) {
    return (
      <section id="fleet-intelligence">
        <h2>Cross-Atlas Fleet Intelligence</h2>
        <p role="status">Loading cross-repository fleet graph…</p>
      </section>
    );
  }

  const totalMml = Math.max(1, data.totals.mml_packets);
  const topRepos = [...data.repos]
    .sort(
      (a, b) =>
        b.lab_scripts - a.lab_scripts ||
        b.mml_packets - a.mml_packets ||
        a.repo.localeCompare(b.repo),
    )
    .slice(0, 8);

  return (
    <section id="fleet-intelligence">
      <h2>Cross-Atlas Fleet Intelligence</h2>
      <p role="status">
        <strong>{source === "live" ? "Live backend report" : "Static repository snapshot"}</strong>
        {" · Generated "}{new Date(data.generated_at).toLocaleString()}
        {source === "snapshot" && " · This snapshot can be stale and is not tenant-specific."}
      </p>
      <p>
        Unified first-principles graph across{" "}
        <strong>{data.totals.repos_scanned}</strong> mounted repositories,{" "}
        <strong>{data.totals.mml_packets}</strong> MML packets (
        <code>claims_allowed: true</code> count:{" "}
        <code>{data.totals.claims_allowed_true}</code>), and{" "}
        <strong>{data.totals.lab_scripts}</strong> deterministic Zero-GPU labs.
      </p>
      <div className="grid">
        <div>
          <h3>Coverage by AetherStack Plane</h3>
          <div className="scroll">
            <table aria-label="Fleet coverage by AetherStack plane">
              <thead>
                <tr>
                  <th>Plane</th>
                  <th>MML Packets</th>
                  <th>Share</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(data.by_aetherstack_plane).map(
                  ([plane, count]) => (
                    <tr key={plane}>
                      <td>
                        <code>{plane}</code>
                      </td>
                      <td>{count}</td>
                      <td>{((100 * count) / totalMml).toFixed(1)}%</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
        </div>
        <div>
          <h3>Coverage by Fundamental Limit</h3>
          <div className="scroll">
            <table aria-label="Fleet coverage by fundamental limit">
              <thead>
                <tr>
                  <th>Fundamental Limit</th>
                  <th>MML Packets</th>
                  <th>Share</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(data.by_fundamental_limit).map(
                  ([limit, count]) => (
                    <tr key={limit}>
                      <td>
                        <LimitBadge name={limit} />
                      </td>
                      <td>{count}</td>
                      <td>{((100 * count) / totalMml).toFixed(1)}%</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <details>
        <summary>Top repositories by Zero-GPU lab & MML density</summary>
        <div className="scroll">
          <table aria-label="Top repositories in fleet">
            <thead>
              <tr>
                <th>Repository</th>
                <th>MML</th>
                <th>Labs</th>
                <th>Primary Plane</th>
                <th>Dominant Limit</th>
              </tr>
            </thead>
            <tbody>
              {topRepos.map((r) => (
                <tr key={r.repo}>
                  <td>
                    <code>{r.repo}</code>
                  </td>
                  <td>{r.mml_packets}</td>
                  <td>{r.lab_scripts}</td>
                  <td>
                    <code>{r.primary_plane}</code>
                  </td>
                  <td>
                    <LimitBadge name={r.top_limit} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
