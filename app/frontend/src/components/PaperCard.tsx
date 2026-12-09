import type { CSSProperties } from "react";
import { href } from "../api/client";
import type { Paper, Plane } from "../api/types";
import { label, LimitBadge } from "./shared";

type EnrichedPaper = Paper & {
  authors_or_org?: string;
  subthemes?: string[];
};

const LENS_COPY: Record<string, { badge: string; role: string }> = {
  academia: {
    badge: "Academia",
    role: "Formal bound, scaling law, or controlled empirical boundary that sharpens what is possible.",
  },
  industrial_lab: {
    badge: "Industrial lab",
    role: "Frontier architecture, kernel, verifier, or post-training recipe moving capability and cost curves.",
  },
  industry: {
    badge: "Industry",
    role: "Production deployment reality covering tail latency, control-plane bottlenecks, and reliability.",
  },
};

const pillStyle: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: "4px",
  padding: "2px 9px",
  borderRadius: "999px",
  fontSize: "12px",
  lineHeight: 1.4,
  border: "1px solid var(--border-subtle)",
  background: "var(--bg-canvas)",
  color: "var(--ink-primary)",
  maxWidth: "100%",
  overflowWrap: "anywhere",
};

const planePillStyle: CSSProperties = {
  ...pillStyle,
  background: "var(--tint)",
  borderColor: "var(--tone)",
  color: "var(--ink-primary)",
  fontWeight: 600,
};

const lensPillStyle: CSSProperties = {
  ...pillStyle,
  textTransform: "uppercase",
  letterSpacing: "0.06em",
  fontSize: "11px",
  fontWeight: 650,
  color: "var(--ink-muted)",
};

const calloutStyle: CSSProperties = {
  margin: "12px 0",
  padding: "10px 12px",
  borderRadius: "6px",
  background: "var(--bg-canvas)",
  border: "1px solid var(--border-subtle)",
  borderLeft: "3px solid var(--tone)",
};

const breakpointStyle: CSSProperties = {
  margin: "12px 0",
  padding: "10px 12px",
  borderRadius: "6px",
  background: "var(--bg-canvas)",
  border: "1px solid var(--border-subtle)",
  borderLeft: "3px solid var(--accent-rust)",
};

const sectionHeadingStyle: CSSProperties = {
  margin: "0 0 4px",
  fontSize: "11px",
  textTransform: "uppercase",
  letterSpacing: "0.09em",
  color: "var(--ink-muted)",
};

function formatPlaneLabel(planeId: string, plane?: Plane): string {
  if (plane) return `Plane ${plane.order} · ${plane.name}`;
  return planeId.replaceAll("-", " ");
}

export function PaperCard({
  p,
  plane,
}: {
  p: Paper;
  plane?: Plane;
}) {
  const paper = p as EnrichedPaper;
  const lensInfo = LENS_COPY[paper.lens] ?? {
    badge: label(paper.lens),
    role: "Pinned research source mapped to the AetherStack architecture.",
  };
  const planeLabel = formatPlaneLabel(paper.product_plane, plane);

  return (
    <article
      style={{
        display: "flex",
        flexDirection: "column",
        gap: "10px",
        marginTop: 0,
        minWidth: 0,
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "6px 10px",
          minWidth: 0,
        }}
      >
        <small style={{ overflowWrap: "anywhere" }}>
          {paper.year} · {paper.venue}
        </small>
        <span style={lensPillStyle}>{lensInfo.badge}</span>
      </div>

      <h2 style={{ margin: "2px 0 0", fontSize: "21px", lineHeight: 1.22 }}>
        <a
          href={paper.url}
          target="_blank"
          rel="noreferrer"
          style={{ color: "var(--ink-primary)", textDecorationColor: "var(--border-subtle)" }}
        >
          {paper.title}
        </a>
      </h2>

      {paper.authors_or_org && (
        <small style={{ color: "var(--ink-muted)", overflowWrap: "anywhere" }}>
          {paper.authors_or_org}
        </small>
      )}

      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          gap: "6px",
          minWidth: 0,
        }}
      >
        <span style={planePillStyle}>{planeLabel}</span>
        <LimitBadge name={paper.fundamental_limit} />
      </div>

      <p style={{ margin: "2px 0 0" }}>{paper.what_changed}</p>

      <div style={calloutStyle}>
        <h3 style={sectionHeadingStyle}>Verified delta</h3>
        <p
          className="numeric"
          style={{ margin: 0, fontSize: "14px", lineHeight: 1.5, overflowWrap: "anywhere" }}
        >
          {paper.verified_delta}
        </p>
      </div>

      <div style={breakpointStyle}>
        <h3 style={{ ...sectionHeadingStyle, color: "var(--accent-rust)" }}>
          Breakpoint condition
        </h3>
        <p style={{ margin: 0, fontSize: "14px", lineHeight: 1.5, overflowWrap: "anywhere" }}>
          {paper.breakpoint_condition}
        </p>
      </div>

      <details
        style={{
          marginTop: "auto",
          padding: "10px 0 0",
          borderTop: "1px solid var(--border-subtle)",
        }}
      >
        <summary style={{ fontSize: "14px", color: "var(--tone)" }}>
          Evidence &amp; triangulation drawer
        </summary>
        <div
          style={{
            marginTop: "10px",
            display: "grid",
            gap: "10px",
            fontSize: "13px",
            color: "var(--ink-muted)",
            minWidth: 0,
          }}
        >
          <div>
            <strong style={{ color: "var(--ink-primary)", display: "block" }}>
              3-Lens role ({lensInfo.badge})
            </strong>
            <span>{lensInfo.role}</span>
          </div>

          <div>
            <strong style={{ color: "var(--ink-primary)", display: "block" }}>
              AetherStack plane connection
            </strong>
            <span>
              Mapped to <strong>{planeLabel}</strong> (theme:{" "}
              <code style={{ display: "inline", overflowWrap: "anywhere" }}>
                {paper.theme_slug}
              </code>
              ).
              {plane ? ` North star: ${plane.north_star}` : ""}
            </span>
          </div>

          {paper.subthemes && paper.subthemes.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
              {paper.subthemes.map((tag) => (
                <span key={tag} style={pillStyle}>
                  {tag}
                </span>
              ))}
            </div>
          )}

          <div
            style={{
              padding: "8px 10px",
              borderRadius: "5px",
              background: "var(--bg-canvas)",
              border: "1px solid var(--border-subtle)",
              display: "grid",
              gap: "4px",
              minWidth: 0,
            }}
          >
            <span>
              <strong style={{ color: "var(--ink-primary)" }}>Pinned source:</strong>{" "}
              <code style={{ display: "inline", overflowWrap: "anywhere" }}>
                {paper.pinned_local_source}
              </code>
            </span>
            <span>
              <strong style={{ color: "var(--ink-primary)" }}>SHA-256:</strong>{" "}
              <code
                title={paper.source_sha256}
                style={{ display: "inline", overflowWrap: "anywhere", wordBreak: "break-all" }}
              >
                {paper.source_sha256}
              </code>
            </span>
            <span>
              <strong style={{ color: "var(--ink-primary)" }}>Inspection scope:</strong>{" "}
              {label(paper.inspection_scope)}
            </span>
          </div>
        </div>
      </details>

      <footer
        style={{
          marginTop: "6px",
          paddingTop: "10px",
          borderTop: "1px solid var(--border-subtle)",
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "8px 12px",
          minWidth: 0,
        }}
      >
        <code
          title={paper.source_sha256}
          style={{ display: "inline", overflowWrap: "anywhere" }}
        >
          SHA-256 · {paper.source_sha256.slice(0, 14)}…
        </code>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "12px" }}>
          <a href={href("/planes/" + paper.product_plane)}>Product plane ↗</a>
          <a href={paper.url} target="_blank" rel="noreferrer">
            Source ↗
          </a>
        </div>
      </footer>
    </article>
  );
}
