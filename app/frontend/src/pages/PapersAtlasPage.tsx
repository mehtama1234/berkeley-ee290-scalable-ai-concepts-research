import { PaperCard } from "../components/PaperCard";
import { useState } from "react";
import type { Paper, Vision, Findings } from "../api/types";
import { label, Title } from "../components/shared";

export function PapersAtlasPage({
  papers,
  vision,
  findings,
}: {
  papers: Paper[];
  vision: Vision;
  findings: Findings;
}) {
  const [q, search] = useState(""),
    [table, layout] = useState(false);
  const [filters, set] = useState<Record<string, string>>({
    theme_slug: "",
    lens: "",
    fundamental_limit: "",
    product_plane: "",
  });
  const facets: Record<string, [string, string][]> = {
    theme_slug: vision.planes
      .flatMap((p) => p.theme_slugs)
      .map((s, i) => [s, "T" + (i + 1) + " · " + s.replaceAll("-", " ")]),
    lens: [...new Set(papers.map((p) => p.lens))].map((s) => [s, label(s)]),
    fundamental_limit: Object.keys(findings.by_limit).map((s) => [s, label(s)]),
    product_plane: vision.planes.map((p) => [p.id, p.name]),
  };
  const results = papers.filter(
    (p) =>
      Object.entries(filters).every(
        ([k, v]) => !v || p[k as keyof Paper] === v,
      ) && Object.values(p).join(" ").toLowerCase().includes(q.toLowerCase()),
  );
  return (
    <>
      <Title section="Research atlas" title="Papers & findings" />
      <section className="filters">
        <label>
          Search
          <input
            type="search"
            value={q}
            onChange={(e) => search(e.target.value)}
            placeholder="Title, mechanism, or evidence"
          />
        </label>
        {Object.entries(facets).map(([k, options]) => (
          <label key={k}>
            {label(k.replace("_slug", ""))}
            <select
              value={filters[k]}
              onChange={(e) => set({ ...filters, [k]: e.target.value })}
            >
              <option value="">All</option>
              {options.map(([v, n]) => (
                <option key={v} value={v}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        ))}
      </section>
      <div className="row">
        <strong>{results.length} papers</strong>
        <button onClick={() => layout(!table)}>
          Show {table ? "cards" : "comparison table"}
        </button>
      </div>
      {table ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Paper</th>
                <th>Verified delta</th>
                <th>Breakpoint</th>
                <th>Provenance</th>
              </tr>
            </thead>
            <tbody>
              {results.map((p) => (
                <tr key={p.id}>
                  <th>
                    <a href={p.url}>{p.title}</a>
                  </th>
                  <td>{p.verified_delta}</td>
                  <td>{p.breakpoint_condition}</td>
                  <td>
                    {p.pinned_local_source}
                    <code>{p.source_sha256.slice(0, 14)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid">
          {results.map((p) => (
            <PaperCard key={p.id} p={p} />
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
