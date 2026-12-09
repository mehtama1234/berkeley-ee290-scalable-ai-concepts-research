import { useMemo, useState, type CSSProperties } from "react";
import { PaperCard } from "../components/PaperCard";
import type { Findings, Paper, Plane, Vision } from "../api/types";
import { label, LimitBadge, Title } from "../components/shared";

type EnrichedPaper = Paper & {
  authors_or_org?: string;
  subthemes?: string[];
};

const LENS_LABELS: Record<string, string> = {
  academia: "Academia",
  industrial_lab: "Industrial lab",
  industry: "Industry",
};

const pillGroupStyle: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  gap: "8px",
  alignItems: "center",
  minWidth: 0,
};

const pillButtonStyle: CSSProperties = {
  borderRadius: "999px",
  padding: "5px 12px",
  fontSize: "13px",
  lineHeight: 1.35,
  display: "inline-flex",
  alignItems: "center",
  gap: "6px",
  maxWidth: "100%",
  whiteSpace: "normal",
  textAlign: "left",
};

const pillCountStyle: CSSProperties = {
  fontSize: "11px",
  opacity: 0.8,
  fontFamily: "ui-monospace, monospace",
};

const filterLabelStyle: CSSProperties = {
  margin: "0 0 6px",
  fontSize: "11px",
  fontWeight: 700,
  letterSpacing: "0.1em",
  textTransform: "uppercase",
  color: "var(--ink-muted)",
};

export function PapersAtlasPage({
  papers,
  vision,
  findings,
}: {
  papers: Paper[];
  vision: Vision;
  findings: Findings;
}) {
  const [query, setQuery] = useState("");
  const [selectedPlane, setSelectedPlane] = useState("");
  const [selectedLimit, setSelectedLimit] = useState("");
  const [selectedLens, setSelectedLens] = useState("");
  const [tableView, setTableView] = useState(false);

  const planeById = useMemo(() => {
    const map = new Map<string, Plane>();
    for (const plane of vision.planes) {
      map.set(plane.id, plane);
    }
    return map;
  }, [vision.planes]);

  const lenses = useMemo(
    () => [...new Set(papers.map((p) => p.lens))],
    [papers],
  );

  const limits = useMemo(() => {
    const keys = Object.keys(findings.by_limit);
    const seen = new Set(keys);
    for (const p of papers) {
      if (!seen.has(p.fundamental_limit)) {
        seen.add(p.fundamental_limit);
        keys.push(p.fundamental_limit);
      }
    }
    return keys;
  }, [findings.by_limit, papers]);

  const matchesQuery = (p: Paper, rawQuery: string): boolean => {
    const needle = rawQuery.trim().toLowerCase();
    if (!needle) return true;
    const enriched = p as EnrichedPaper;
    const plane = planeById.get(p.product_plane);
    const haystack = [
      p.title,
      enriched.authors_or_org ?? "",
      p.venue,
      String(p.year),
      p.product_plane,
      plane ? `Plane ${plane.order} ${plane.name}` : "",
      p.theme_slug.replaceAll("-", " "),
      p.fundamental_limit.replaceAll("_", " "),
      p.lens.replaceAll("_", " "),
      p.what_changed,
      p.verified_delta,
      p.breakpoint_condition,
      p.pinned_local_source,
      ...(enriched.subthemes ?? []),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(needle);
  };

  const results = useMemo(
    () =>
      papers.filter(
        (p) =>
          (!selectedPlane || p.product_plane === selectedPlane) &&
          (!selectedLimit || p.fundamental_limit === selectedLimit) &&
          (!selectedLens || p.lens === selectedLens) &&
          matchesQuery(p, query),
      ),
    [papers, selectedPlane, selectedLimit, selectedLens, query, planeById],
  );

  const planeCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const p of papers) {
      if (
        (!selectedLimit || p.fundamental_limit === selectedLimit) &&
        (!selectedLens || p.lens === selectedLens) &&
        matchesQuery(p, query)
      ) {
        counts.set(p.product_plane, (counts.get(p.product_plane) ?? 0) + 1);
      }
    }
    return counts;
  }, [papers, selectedLimit, selectedLens, query, planeById]);

  const limitCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const p of papers) {
      if (
        (!selectedPlane || p.product_plane === selectedPlane) &&
        (!selectedLens || p.lens === selectedLens) &&
        matchesQuery(p, query)
      ) {
        counts.set(
          p.fundamental_limit,
          (counts.get(p.fundamental_limit) ?? 0) + 1,
        );
      }
    }
    return counts;
  }, [papers, selectedPlane, selectedLens, query, planeById]);

  const lensCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const p of papers) {
      if (
        (!selectedPlane || p.product_plane === selectedPlane) &&
        (!selectedLimit || p.fundamental_limit === selectedLimit) &&
        matchesQuery(p, query)
      ) {
        counts.set(p.lens, (counts.get(p.lens) ?? 0) + 1);
      }
    }
    return counts;
  }, [papers, selectedPlane, selectedLimit, query, planeById]);

  const hasActiveFilters = Boolean(
    query.trim() || selectedPlane || selectedLimit || selectedLens,
  );

  const clearFilters = () => {
    setQuery("");
    setSelectedPlane("");
    setSelectedLimit("");
    setSelectedLens("");
  };

  return (
    <>
      <Title section="3-Lens Research Atlas" title="Papers & findings">
        <p>
          Source-pinned literature triangulated across Academia, Industrial Labs,
          and Industry production reality—mapped to AetherStack planes and the 6
          fundamental limits.
        </p>
      </Title>

      <section
        aria-label="Filter pinned research sources"
        style={{ display: "grid", gap: "18px", minWidth: 0 }}
      >
        <div style={{ minWidth: 0 }}>
          <label
            htmlFor="papers-atlas-search"
            style={{ ...filterLabelStyle, display: "block" }}
          >
            Instant search
          </label>
          <input
            id="papers-atlas-search"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by title, author/venue, plane, mechanism, or verified delta…"
            style={{ width: "100%", maxWidth: "100%" }}
          />
        </div>

        <div style={{ minWidth: 0 }}>
          <p style={filterLabelStyle}>AetherStack plane</p>
          <div style={pillGroupStyle} role="group" aria-label="Filter by AetherStack plane">
            <button
              type="button"
              style={pillButtonStyle}
              aria-pressed={selectedPlane === ""}
              onClick={() => setSelectedPlane("")}
            >
              All planes
              <span style={pillCountStyle}>
                {Array.from(planeCounts.values()).reduce((sum, n) => sum + n, 0)}
              </span>
            </button>
            {vision.planes.map((plane) => {
              const count = planeCounts.get(plane.id) ?? 0;
              return (
                <button
                  key={plane.id}
                  type="button"
                  style={pillButtonStyle}
                  aria-pressed={selectedPlane === plane.id}
                  onClick={() =>
                    setSelectedPlane(selectedPlane === plane.id ? "" : plane.id)
                  }
                >
                  P{plane.order} · {plane.name}
                  <span style={pillCountStyle}>{count}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div style={{ minWidth: 0 }}>
          <p style={filterLabelStyle}>Fundamental limit</p>
          <div style={pillGroupStyle} role="group" aria-label="Filter by fundamental limit">
            <button
              type="button"
              style={pillButtonStyle}
              aria-pressed={selectedLimit === ""}
              onClick={() => setSelectedLimit("")}
            >
              All limits
              <span style={pillCountStyle}>
                {Array.from(limitCounts.values()).reduce((sum, n) => sum + n, 0)}
              </span>
            </button>
            {limits.map((limitKey) => {
              const count = limitCounts.get(limitKey) ?? 0;
              return (
                <button
                  key={limitKey}
                  type="button"
                  style={pillButtonStyle}
                  aria-pressed={selectedLimit === limitKey}
                  onClick={() =>
                    setSelectedLimit(selectedLimit === limitKey ? "" : limitKey)
                  }
                >
                  {label(limitKey)}
                  <span style={pillCountStyle}>{count}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div style={{ minWidth: 0 }}>
          <p style={filterLabelStyle}>3-Lens triangulation</p>
          <div style={pillGroupStyle} role="group" aria-label="Filter by research lens">
            <button
              type="button"
              style={pillButtonStyle}
              aria-pressed={selectedLens === ""}
              onClick={() => setSelectedLens("")}
            >
              All lenses
              <span style={pillCountStyle}>
                {Array.from(lensCounts.values()).reduce((sum, n) => sum + n, 0)}
              </span>
            </button>
            {lenses.map((lensKey) => {
              const count = lensCounts.get(lensKey) ?? 0;
              return (
                <button
                  key={lensKey}
                  type="button"
                  style={pillButtonStyle}
                  aria-pressed={selectedLens === lensKey}
                  onClick={() =>
                    setSelectedLens(selectedLens === lensKey ? "" : lensKey)
                  }
                >
                  {LENS_LABELS[lensKey] ?? label(lensKey)}
                  <span style={pillCountStyle}>{count}</span>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      <div className="row" style={{ marginTop: "18px" }}>
        <strong role="status" aria-live="polite">
          Showing {results.length} of {papers.length} pinned sources
        </strong>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
          {hasActiveFilters && (
            <button type="button" onClick={clearFilters}>
              Clear filters
            </button>
          )}
          <button type="button" onClick={() => setTableView(!tableView)}>
            Show {tableView ? "cards" : "comparison table"}
          </button>
        </div>
      </div>

      {results.length === 0 ? (
        <section style={{ textAlign: "center", padding: "32px 20px" }}>
          <h2 style={{ fontSize: "22px", marginBottom: "8px" }}>
            No pinned sources match the current filters
          </h2>
          <p className="muted" style={{ marginBottom: "16px" }}>
            Try clearing one of the plane, limit, or lens pills, or broaden your
            search query.
          </p>
          <button type="button" onClick={clearFilters}>
            Reset all filters
          </button>
        </section>
      ) : tableView ? (
        <div className="scroll" style={{ maxWidth: "100%" }}>
          <table style={{ width: "100%" }}>
            <thead>
              <tr>
                <th>Paper</th>
                <th>Plane &amp; Limit</th>
                <th>Verified delta</th>
                <th>Breakpoint</th>
                <th>Provenance</th>
              </tr>
            </thead>
            <tbody>
              {results.map((p) => {
                const plane = planeById.get(p.product_plane);
                return (
                  <tr key={p.id}>
                    <th>
                      <a href={p.url} target="_blank" rel="noreferrer">
                        {p.title}
                      </a>
                      <small style={{ display: "block", marginTop: "4px" }}>
                        {p.year} · {p.venue} · {LENS_LABELS[p.lens] ?? label(p.lens)}
                      </small>
                    </th>
                    <td>
                      <div style={{ display: "grid", gap: "6px" }}>
                        <small style={{ color: "var(--ink-primary)", fontWeight: 600 }}>
                          {plane ? `P${plane.order} · ${plane.name}` : p.product_plane}
                        </small>
                        <LimitBadge name={p.fundamental_limit} />
                      </div>
                    </td>
                    <td className="numeric">{p.verified_delta}</td>
                    <td>{p.breakpoint_condition}</td>
                    <td>
                      {p.pinned_local_source}
                      <code title={p.source_sha256}>
                        {p.source_sha256.slice(0, 14)}
                      </code>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid" style={{ marginTop: "16px" }}>
          {results.map((p) => (
            <PaperCard
              key={p.id}
              p={p}
              plane={planeById.get(p.product_plane)}
            />
          ))}
        </div>
      )}

      <section>
        <h2>Findings by fundamental limit</h2>
        {Object.entries(findings.by_limit).map(([k, v]) => (
          <details key={k}>
            <summary>{label(k)}</summary>
            <div className="source">{v[0].body}</div>
          </details>
        ))}
      </section>
    </>
  );
}
