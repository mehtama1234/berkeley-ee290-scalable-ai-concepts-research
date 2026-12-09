import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { apiFetch, base } from "../api/client";
import { label, LimitBadge } from "./shared";

interface FleetRepo {
  repo: string;
  mml_packets: number;
  lab_scripts: number;
  verified_lab_results: number;
  deep_surveys?: number;
  notebooklm_packs?: number;
  primary_plane: string;
  top_limit: string;
}

interface FleetIntelligence {
  generated_at: string;
  totals: {
    repos_scanned: number;
    mml_packets: number;
    lab_scripts: number;
    deep_surveys?: number;
    notebooklm_packs?: number;
    claims_allowed_true: number;
    draft_awaiting_meaning_review: number;
  };
  by_fundamental_limit: Record<string, number>;
  by_aetherstack_plane: Record<string, number>;
  repos: FleetRepo[];
}

type CoverageFilter = "all" | "mml" | "labs";

const pillGroupStyle: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  gap: "8px",
  alignItems: "center",
  minWidth: 0,
};

const pillButtonStyle: CSSProperties = {
  borderRadius: "999px",
  padding: "4px 11px",
  fontSize: "12px",
  lineHeight: 1.35,
  display: "inline-flex",
  alignItems: "center",
  gap: "6px",
  maxWidth: "100%",
  whiteSpace: "normal",
  textAlign: "left",
};

const metricPillStyle: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  padding: "2px 8px",
  borderRadius: "999px",
  fontSize: "12px",
  fontFamily: "ui-monospace, monospace",
  border: "1px solid var(--border-subtle)",
  background: "var(--bg-surface)",
  color: "var(--ink-primary)",
};

const activeMetricPillStyle: CSSProperties = {
  ...metricPillStyle,
  background: "var(--tint)",
  borderColor: "var(--tone)",
};

const mutedPillStyle: CSSProperties = {
  ...metricPillStyle,
  background: "var(--bg-canvas)",
  color: "var(--ink-muted)",
};

const planeLabelMap: Record<string, string> = {
  "foundations-theory-and-physics": "Foundations · Theory & Physics",
  "plane-1-silicon-aware-runtime": "Plane 1 · Silicon-Aware Runtime",
  "plane-2-lifecycle-training-fabric": "Plane 2 · Training Fabric",
  "plane-3-rollout-posttraining-studio": "Plane 3 · Rollout & RLVR Studio",
  "plane-4-disaggregated-serving-plane": "Plane 4 · Disaggregated Serving",
  "plane-5-verified-harness-security-os": "Plane 5 · Verified Harness & Security",
};

function formatPlane(plane: string): string {
  return planeLabelMap[plane] ?? plane.replaceAll("-", " ");
}

export function FleetIntelligencePanel() {
  const [data, setData] = useState<FleetIntelligence | null>(null);
  const [source, setSource] = useState<"live" | "snapshot">();
  const [error, setError] = useState(false);
  const [query, setQuery] = useState("");
  const [selectedPlane, setSelectedPlane] = useState("");
  const [coverageFilter, setCoverageFilter] = useState<CoverageFilter>("all");
  const [showAllRepos, setShowAllRepos] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        const res = await apiFetch(base + "api/v1/fleet/intelligence", {
          signal: ctrl.signal,
        });
        if (!res.ok) throw new Error("fallback");
        const value = (await res.json()) as FleetIntelligence;
        if (!ctrl.signal.aborted) {
          setSource("live");
          setData(value);
        }
        return;
      } catch {
        if (ctrl.signal.aborted) return;
      }

      try {
        const res = await fetch(
          base + "static-data/cross-atlas-intelligence.json",
          { signal: ctrl.signal },
        );
        if (!res.ok) throw new Error("missing");
        const value = (await res.json()) as FleetIntelligence;
        if (!ctrl.signal.aborted) {
          setSource("snapshot");
          setData(value);
        }
      } catch {
        if (!ctrl.signal.aborted) setError(true);
      }
    })();
    return () => ctrl.abort();
  }, []);

  const sortedRepos = useMemo(() => {
    if (!data) return [];
    return [...data.repos].sort(
      (a, b) =>
        b.lab_scripts - a.lab_scripts ||
        b.mml_packets - a.mml_packets ||
        a.repo.localeCompare(b.repo),
    );
  }, [data]);

  const filteredRepos = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return sortedRepos.filter((r) => {
      if (selectedPlane && r.primary_plane !== selectedPlane) return false;
      if (coverageFilter === "mml" && r.mml_packets <= 0) return false;
      if (coverageFilter === "labs" && r.lab_scripts <= 0) return false;
      if (!needle) return true;
      const haystack = [
        r.repo,
        r.primary_plane,
        formatPlane(r.primary_plane),
        r.top_limit,
        label(r.top_limit),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [sortedRepos, query, selectedPlane, coverageFilter]);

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
  const totalVerifiedLabs = data.repos.reduce(
    (sum, r) => sum + (r.verified_lab_results || 0),
    0,
  );
  const reposWithLabs = data.repos.filter((r) => r.lab_scripts > 0).length;
  const reposWithMml = data.repos.filter((r) => r.mml_packets > 0).length;
  const reportsDeepSurveys =
    typeof data.totals.deep_surveys === "number" ||
    data.repos.some((r) => typeof r.deep_surveys === "number");
  const reportsNotebookLm =
    typeof data.totals.notebooklm_packs === "number" ||
    data.repos.some((r) => typeof r.notebooklm_packs === "number");
  const planeEntries = Object.entries(data.by_aetherstack_plane);
  const limitEntries = Object.entries(data.by_fundamental_limit);
  const visibleRepos = showAllRepos ? filteredRepos : filteredRepos.slice(0, 12);
  const hasFilters = Boolean(
    query.trim() || selectedPlane || coverageFilter !== "all",
  );

  return (
    <section id="fleet-intelligence" style={{ minWidth: 0 }}>
      <p className="eyebrow">Cross-Course Signal-Desk Fleet Explorer</p>
      <h2>Cross-Atlas Fleet Intelligence</h2>

      <p
        role="status"
        style={{
          padding: "8px 12px",
          borderRadius: "6px",
          background: "var(--bg-canvas)",
          border: "1px solid var(--border-subtle)",
          fontSize: "13px",
          marginBottom: "16px",
        }}
      >
        <strong>
          {source === "live"
            ? "Live backend report"
            : "Static repository snapshot"}
        </strong>
        {" · Generated "}
        {new Date(data.generated_at).toLocaleString()}
        {source === "snapshot" &&
          " · This snapshot can be stale and is not tenant-specific."}
      </p>

      <div className="stats" aria-label="Cross-course fleet summary">
        <div>
          <strong>{data.totals.repos_scanned}</strong>
          Repositories scanned ({reposWithMml} with MML, {reposWithLabs} with
          labs)
        </div>
        <div>
          <strong>{data.totals.mml_packets}</strong>
          MML packets (<code>claims_allowed: true</code>:{" "}
          <code>{data.totals.claims_allowed_true}</code>)
        </div>
        <div>
          <strong>{data.totals.lab_scripts}</strong>
          Deterministic Zero-GPU labs ({totalVerifiedLabs} verified outputs)
        </div>
        <div>
          <strong>
            {planeEntries.length} / {limitEntries.length}
          </strong>
          Planes &amp; fundamental limits mapped (
          {data.totals.draft_awaiting_meaning_review} awaiting review)
        </div>
      </div>

      <p className="muted" style={{ fontSize: "13px", marginTop: "12px" }}>
        Unified first-principles graph across{" "}
        <strong>{data.totals.repos_scanned}</strong> mounted repositories. All
        counts come directly from the{" "}
        {source === "live" ? "live fleet scanner report" : "static fleet snapshot"}
        ; external repositories are not fetched from the network.
        {(!reportsDeepSurveys || !reportsNotebookLm) &&
          " Deep-survey and NotebookLM pack counts are shown per repository only when reported by the active fleet schema."}
      </p>

      <div className="grid" style={{ marginTop: "16px" }}>
        <div style={{ minWidth: 0 }}>
          <h3>Coverage by AetherStack Plane</h3>
          <div className="scroll" style={{ maxWidth: "100%" }}>
            <table
              aria-label="Fleet coverage by AetherStack plane"
              style={{ width: "100%" }}
            >
              <thead>
                <tr>
                  <th>Plane</th>
                  <th>MML Packets</th>
                  <th>Share</th>
                </tr>
              </thead>
              <tbody>
                {planeEntries.map(([plane, count]) => {
                  const pct = (100 * count) / totalMml;
                  return (
                    <tr key={plane}>
                      <td>
                        <div style={{ fontWeight: 600, fontSize: "13px" }}>
                          {formatPlane(plane)}
                        </div>
                        <code style={{ fontSize: "11px", color: "var(--ink-muted)" }}>
                          {plane}
                        </code>
                      </td>
                      <td className="numeric">{count}</td>
                      <td className="numeric" style={{ minWidth: "88px" }}>
                        <div>{pct.toFixed(1)}%</div>
                        <div
                          aria-hidden="true"
                          style={{
                            height: "5px",
                            borderRadius: "999px",
                            background: "var(--tint)",
                            overflow: "hidden",
                            marginTop: "4px",
                          }}
                        >
                          <div
                            style={{
                              width: `${Math.min(100, pct)}%`,
                              height: "100%",
                              background: "var(--tone)",
                            }}
                          />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        <div style={{ minWidth: 0 }}>
          <h3>Coverage by Fundamental Limit</h3>
          <div className="scroll" style={{ maxWidth: "100%" }}>
            <table
              aria-label="Fleet coverage by fundamental limit"
              style={{ width: "100%" }}
            >
              <thead>
                <tr>
                  <th>Fundamental Limit</th>
                  <th>MML Packets</th>
                  <th>Share</th>
                </tr>
              </thead>
              <tbody>
                {limitEntries.map(([limit, count]) => {
                  const pct = (100 * count) / totalMml;
                  return (
                    <tr key={limit}>
                      <td>
                        <LimitBadge name={limit} />
                      </td>
                      <td className="numeric">{count}</td>
                      <td className="numeric" style={{ minWidth: "88px" }}>
                        <div>{pct.toFixed(1)}%</div>
                        <div
                          aria-hidden="true"
                          style={{
                            height: "5px",
                            borderRadius: "999px",
                            background: "var(--tint)",
                            overflow: "hidden",
                            marginTop: "4px",
                          }}
                        >
                          <div
                            style={{
                              width: `${Math.min(100, pct)}%`,
                              height: "100%",
                              background: "var(--tone)",
                            }}
                          />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div
        style={{
          marginTop: "24px",
          paddingTop: "18px",
          borderTop: "1px solid var(--border-subtle)",
          display: "grid",
          gap: "14px",
          minWidth: 0,
        }}
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "baseline",
            justifyContent: "space-between",
            gap: "8px 14px",
          }}
        >
          <h3 style={{ margin: 0 }}>Explore Fleet Repositories</h3>
          <small role="status" aria-live="polite">
            Showing {filteredRepos.length} of {data.repos.length} fleet
            repositories
          </small>
        </div>

        <div
          style={{
            display: "grid",
            gap: "12px",
            padding: "14px",
            borderRadius: "6px",
            background: "var(--bg-canvas)",
            border: "1px solid var(--border-subtle)",
            minWidth: 0,
          }}
        >
          <label style={{ display: "grid", gap: "6px", fontSize: "13px" }}>
            <span>Search repositories by name, plane, or fundamental limit</span>
            <input
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setShowAllRepos(false);
              }}
              placeholder="e.g. stanford-cs336, mit-65940, waiting_or_movement…"
              style={{ width: "100%", maxWidth: "100%" }}
            />
          </label>

          <div
            style={pillGroupStyle}
            role="group"
            aria-label="Filter fleet repositories by coverage"
          >
            {(
              [
                ["all", `All (${data.repos.length})`],
                ["mml", `Has MML (${reposWithMml})`],
                ["labs", `Has Zero-GPU labs (${reposWithLabs})`],
              ] as [CoverageFilter, string][]
            ).map(([key, text]) => (
              <button
                key={key}
                type="button"
                style={pillButtonStyle}
                aria-pressed={coverageFilter === key}
                onClick={() => {
                  setCoverageFilter(key);
                  setShowAllRepos(false);
                }}
              >
                {text}
              </button>
            ))}
            {hasFilters && (
              <button
                type="button"
                style={pillButtonStyle}
                onClick={() => {
                  setQuery("");
                  setSelectedPlane("");
                  setCoverageFilter("all");
                  setShowAllRepos(false);
                }}
              >
                Reset
              </button>
            )}
          </div>

          <div
            style={pillGroupStyle}
            role="group"
            aria-label="Filter fleet repositories by plane"
          >
            <button
              type="button"
              style={pillButtonStyle}
              aria-pressed={selectedPlane === ""}
              onClick={() => {
                setSelectedPlane("");
                setShowAllRepos(false);
              }}
            >
              All planes
            </button>
            {planeEntries.map(([plane]) => (
              <button
                key={plane}
                type="button"
                style={pillButtonStyle}
                aria-pressed={selectedPlane === plane}
                onClick={() => {
                  setSelectedPlane(selectedPlane === plane ? "" : plane);
                  setShowAllRepos(false);
                }}
              >
                {formatPlane(plane)}
              </button>
            ))}
          </div>
        </div>

        {filteredRepos.length === 0 ? (
          <p className="muted" style={{ margin: "6px 0" }}>
            No fleet repositories match the current search and filter criteria.
          </p>
        ) : (
          <div className="grid" style={{ gap: "12px" }}>
            {visibleRepos.map((r) => (
              <div
                key={r.repo}
                style={{
                  padding: "14px",
                  borderRadius: "6px",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-canvas)",
                  display: "grid",
                  gap: "8px",
                  alignContent: "start",
                  minWidth: 0,
                }}
              >
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "6px",
                    minWidth: 0,
                  }}
                >
                  <code
                    style={{
                      fontWeight: 650,
                      fontSize: "13px",
                      color: "var(--ink-primary)",
                      overflowWrap: "anywhere",
                      wordBreak: "break-word",
                    }}
                  >
                    {r.repo}
                  </code>
                </div>

                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: "6px",
                    minWidth: 0,
                  }}
                >
                  <small style={{ color: "var(--ink-muted)" }}>
                    {formatPlane(r.primary_plane)}
                  </small>
                  {r.top_limit && r.top_limit !== "none" ? (
                    <LimitBadge name={r.top_limit} />
                  ) : (
                    <span style={mutedPillStyle}>no limit mapped</span>
                  )}
                </div>

                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    gap: "6px",
                    minWidth: 0,
                  }}
                >
                  <span
                    style={
                      r.mml_packets > 0
                        ? activeMetricPillStyle
                        : mutedPillStyle
                    }
                  >
                    {r.mml_packets} MML
                  </span>
                  <span
                    style={
                      r.lab_scripts > 0
                        ? activeMetricPillStyle
                        : mutedPillStyle
                    }
                  >
                    {r.lab_scripts} labs
                  </span>
                  <span
                    style={
                      r.verified_lab_results > 0
                        ? activeMetricPillStyle
                        : mutedPillStyle
                    }
                  >
                    {r.verified_lab_results} verified
                  </span>
                  {typeof r.deep_surveys === "number" && (
                    <span
                      style={
                        r.deep_surveys > 0
                          ? activeMetricPillStyle
                          : mutedPillStyle
                      }
                    >
                      {r.deep_surveys} surveys
                    </span>
                  )}
                  {typeof r.notebooklm_packs === "number" && (
                    <span
                      style={
                        r.notebooklm_packs > 0
                          ? activeMetricPillStyle
                          : mutedPillStyle
                      }
                    >
                      {r.notebooklm_packs} NotebookLM
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {filteredRepos.length > 12 && (
          <div>
            <button
              type="button"
              onClick={() => setShowAllRepos(!showAllRepos)}
            >
              {showAllRepos
                ? "Show top 12 repositories"
                : `Show all ${filteredRepos.length} matching repositories`}
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
