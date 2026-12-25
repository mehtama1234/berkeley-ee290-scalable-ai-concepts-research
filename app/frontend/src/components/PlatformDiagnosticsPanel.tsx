import { useCallback, useEffect, useState, type CSSProperties } from "react";
import {
  base,
  getPlatformDiagnostics,
  getPublishingManifest,
  isApiLive,
  type PlatformDiagnosticsResponse,
  type PlatformGovernanceGates,
  type PublishingManifestResponse,
} from "../api/client";
import { bearerToken } from "../api/oidc";

type EndpointState<T> =
  | { status: "static" }
  | { status: "loading" }
  | { status: "unavailable" }
  | { status: "error"; message: string }
  | { status: "ready"; data: T };

type CutoverRepoCheck = {
  ok: boolean;
  error_count?: number;
  summary?: string;
};

type CutoverExternalPrerequisites = {
  oidc_idp_configured: boolean;
  postgres_dsn_configured: boolean;
  worm_bucket_configured: boolean;
  kms_key_configured: boolean;
  held_out_workload_authorized: boolean;
};

type CutoverReadinessResponse = {
  repo_checks_all_passed: boolean;
  repo_checks: Record<string, CutoverRepoCheck>;
  external_owner_prerequisites: CutoverExternalPrerequisites;
  external_prerequisites_satisfied: boolean;
  governance_gates?: PlatformGovernanceGates;
};

const GOVERNANCE_GATE_ORDER: Array<keyof PlatformGovernanceGates> = [
  "production_authorized",
  "claims_allowed",
  "external_idp_verified",
  "external_worm_custody_verified",
  "held_out_workload_executed",
];

const DEPLOY_ARTIFACT_ORDER = [
  "deploy/k8s/",
  "deploy/docker/",
  "deploy/docker-compose.yml",
  "deploy/db/001_aetherstack_rls_schema.sql",
] as const;

const CUTOVER_REPO_CHECK_ORDER = [
  "postgres_rls_ddl",
  "deploy_artifacts",
  "observability_pack",
  "course_publishing",
  "k8s_manifests",
] as const;

type PublishingInvestorDeckArtifact = {
  html_path: string;
  md_path: string;
  url: string;
  launch_url?: string;
  exists: boolean;
  html_sha256?: string | null;
  md_sha256?: string | null;
  html_bytes?: number;
  md_bytes?: number;
};

type PublishingFutureAtlasArtifact = {
  md_path: string;
  url: string;
  launch_url?: string;
  exists: boolean;
  sha256?: string | null;
  bytes?: number;
};

type PublishingPlainGuideArtifact = {
  slug: string;
  filename: string;
  url: string;
};

type ExtendedPublishingManifestResponse = PublishingManifestResponse & {
  investor_deck?: PublishingInvestorDeckArtifact;
  future_atlas?: PublishingFutureAtlasArtifact;
  ecosystem_deck?: PublishingInvestorDeckArtifact;
  startup_patent_survey?: PublishingFutureAtlasArtifact;
  plain_guides?: PublishingPlainGuideArtifact[];
};

const EXTERNAL_PREREQ_ORDER: Array<keyof CutoverExternalPrerequisites> = [
  "oidc_idp_configured",
  "postgres_dsn_configured",
  "worm_bucket_configured",
  "kms_key_configured",
  "held_out_workload_authorized",
];

const ENTERPRISE_ONBOARDING_STEPS: Record<
  keyof CutoverExternalPrerequisites,
  { title: string; action: string }
> = {
  oidc_idp_configured: {
    title: "Company Sign-In (OIDC IdP)",
    action:
      "Connect your identity provider (Okta, Entra ID, or Auth0) and assign operator and reviewer roles.",
  },
  postgres_dsn_configured: {
    title: "Managed Postgres 16 Database",
    action:
      "Provision a managed Postgres 16 instance, apply the row-level security schema, and set the connection string.",
  },
  worm_bucket_configured: {
    title: "Tamper-Evident Audit Bucket (WORM)",
    action:
      "Create an external write-once object-lock bucket to store immutable decision and feedback audit logs.",
  },
  kms_key_configured: {
    title: "Hardware-Backed Signing Key (KMS)",
    action:
      "Configure an external KMS signing key owned by security operations to sign and rotate audit checkpoints.",
  },
  held_out_workload_authorized: {
    title: "Held-Out Workload Sign-Off",
    action:
      "Record written legal and data-rights approval before running real private repositories through the workbench.",
  },
};

function formatGuideTitle(slug: string): string {
  return slug
    .split("-")
    .map((part) => (part ? part[0].toUpperCase() + part.slice(1) : ""))
    .join(" ");
}

const cardStyle: CSSProperties = {
  minWidth: 0,
  marginTop: 0,
  padding: "16px",
  borderRadius: "10px",
  border: "1px solid var(--border-subtle)",
  background: "var(--bg-surface)",
  display: "flex",
  flexDirection: "column",
  gap: "10px",
  overflowWrap: "anywhere",
};

const gridStyle: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 240px), 1fr))",
  gap: "14px",
  minWidth: 0,
};

const pillRowStyle: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  gap: "8px",
  alignItems: "center",
  minWidth: 0,
};

const monoStyle: CSSProperties = {
  fontFamily: "var(--font-mono)",
  fontSize: "12px",
  overflowWrap: "anywhere",
};

const labelStyle: CSSProperties = {
  fontFamily: "var(--font-label)",
  fontSize: "11px",
  fontWeight: 700,
  letterSpacing: "0.08em",
  textTransform: "uppercase",
  color: "var(--ink-muted)",
};

const badgeBaseStyle: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: "6px",
  padding: "3px 10px",
  borderRadius: "999px",
  fontFamily: "var(--font-mono)",
  fontSize: "12px",
  lineHeight: 1.35,
  border: "1px solid var(--border-subtle)",
  background: "var(--bg-canvas)",
  color: "var(--ink-primary)",
  maxWidth: "100%",
  overflowWrap: "anywhere",
};

const passBadgeStyle: CSSProperties = {
  ...badgeBaseStyle,
  background: "var(--selected-fill)",
  borderColor: "var(--selected-line)",
  color: "var(--ink-primary)",
  fontWeight: 600,
};

const warnBadgeStyle: CSSProperties = {
  ...badgeBaseStyle,
  background: "var(--danger-wash)",
  borderColor: "var(--danger)",
  color: "var(--danger)",
  fontWeight: 600,
};

const noticeStyle: CSSProperties = {
  padding: "12px 14px",
  borderRadius: "8px",
  border: "1px solid var(--border-subtle)",
  background: "var(--bg-canvas)",
  color: "var(--ink-muted)",
  fontSize: "14px",
  overflowWrap: "anywhere",
};

const errorNoticeStyle: CSSProperties = {
  ...noticeStyle,
  borderColor: "var(--danger)",
  background: "var(--danger-wash)",
  color: "var(--danger)",
};

const actionLinkStyle: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  minHeight: "36px",
  padding: "6px 12px",
  borderRadius: "6px",
  border: "1px solid var(--border-strong)",
  background: "var(--bg-canvas)",
  color: "var(--ink-primary)",
  fontFamily: "var(--font-label)",
  fontWeight: 600,
  fontSize: "13px",
  textDecoration: "none",
  alignSelf: "flex-start",
};

function shortSha(sha: string | undefined | null): string {
  if (!sha) return "—";
  return sha.length > 16 ? `${sha.slice(0, 12)}…` : sha;
}

function formatBytes(bytes: number | undefined): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "—";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

function resolveLaunchUrl(launchUrl: string | undefined, fallbackPath: string): string {
  const path = launchUrl && launchUrl.startsWith("/") ? launchUrl : fallbackPath;
  return base + path.replace(/^\/+/, "");
}

async function fetchCutoverReadiness(): Promise<CutoverReadinessResponse | undefined> {
  if (!isApiLive()) return undefined;
  const token = bearerToken();
  const headers: HeadersInit | undefined = token
    ? { Authorization: `Bearer ${token}` }
    : undefined;
  let response: Response;
  try {
    response = await window.fetch(
      base + "api/v1/platform/cutover-readiness",
      headers ? { headers } : undefined,
    );
  } catch {
    throw Error(
      "Unable to reach Workbench API for platform/cutover-readiness. Check the service and retry.",
    );
  }
  if (response.status === 404) return undefined;
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw Error(
      `Workbench API returned a non-JSON response for platform/cutover-readiness (${response.status}).`,
    );
  }
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: string };
    throw Error(payload.detail || `Request rejected (${response.status})`);
  }
  return (await response.json()) as CutoverReadinessResponse;
}

export function PlatformDiagnosticsPanel() {
  const apiLive = isApiLive();
  const [diagState, setDiagState] = useState<EndpointState<PlatformDiagnosticsResponse>>(
    () => (apiLive ? { status: "loading" } : { status: "static" }),
  );
  const [pubState, setPubState] = useState<EndpointState<ExtendedPublishingManifestResponse>>(
    () => (apiLive ? { status: "loading" } : { status: "static" }),
  );
  const [cutoverState, setCutoverState] = useState<EndpointState<CutoverReadinessResponse>>(
    () => (apiLive ? { status: "loading" } : { status: "static" }),
  );
  const [refreshing, setRefreshing] = useState(false);

  const loadAll = useCallback(async () => {
    if (!isApiLive()) {
      setDiagState({ status: "static" });
      setPubState({ status: "static" });
      setCutoverState({ status: "static" });
      return;
    }
    setRefreshing(true);
    const [diagResult, pubResult, cutoverResult] = await Promise.allSettled([
      getPlatformDiagnostics(),
      getPublishingManifest(),
      fetchCutoverReadiness(),
    ]);

    if (diagResult.status === "fulfilled") {
      if (diagResult.value) {
        setDiagState({ status: "ready", data: diagResult.value });
      } else {
        setDiagState({ status: "unavailable" });
      }
    } else {
      const msg =
        diagResult.reason instanceof Error
          ? diagResult.reason.message
          : "Unable to load platform diagnostics.";
      setDiagState({ status: "error", message: msg });
    }

    if (pubResult.status === "fulfilled") {
      if (pubResult.value) {
        setPubState({ status: "ready", data: pubResult.value });
      } else {
        setPubState({ status: "unavailable" });
      }
    } else {
      const msg =
        pubResult.reason instanceof Error
          ? pubResult.reason.message
          : "Unable to load publishing manifest.";
      setPubState({ status: "error", message: msg });
    }

    if (cutoverResult.status === "fulfilled") {
      if (cutoverResult.value) {
        setCutoverState({ status: "ready", data: cutoverResult.value });
      } else {
        setCutoverState({ status: "unavailable" });
      }
    } else {
      const msg =
        cutoverResult.reason instanceof Error
          ? cutoverResult.reason.message
          : "Unable to load cutover readiness.";
      setCutoverState({ status: "error", message: msg });
    }
    setRefreshing(false);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const artifactKeys =
    diagState.status === "ready"
      ? Array.from(
          new Set([
            ...DEPLOY_ARTIFACT_ORDER,
            ...Object.keys(diagState.data.deploy_artifacts),
          ]),
        )
      : [...DEPLOY_ARTIFACT_ORDER];

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: "24px",
        minWidth: 0,
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "flex-end",
          justifyContent: "space-between",
          gap: "12px",
          minWidth: 0,
        }}
      >
        <div style={{ minWidth: 0, flex: "1 1 260px" }}>
          <div style={labelStyle}>Read-only runtime check</div>
          <h2 style={{ margin: "4px 0 6px" }}>
            Platform Diagnostics &amp; Publishing Hub
          </h2>
          <p style={{ margin: 0, color: "var(--ink-muted)", maxWidth: "68ch" }}>
            Inspect local storage readiness, request tracing middleware, Plane 1–5
            deployment files, governance gates, and SHA-256 pinned publishing outputs.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          disabled={refreshing || !apiLive}
          style={{
            minHeight: "36px",
            flexShrink: 0,
          }}
        >
          {refreshing ? "Refreshing…" : "Refresh diagnostics"}
        </button>
      </div>

      {/* Part 1 — Platform Diagnostics & Storage Readiness */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: "14px",
          minWidth: 0,
        }}
      >
        <h3 style={{ margin: 0 }}>
          1. Platform Diagnostics &amp; Storage Readiness
        </h3>

        {diagState.status === "static" && (
          <div style={noticeStyle} role="status">
            <strong>Static mode (API offline).</strong> Live storage, middleware, and
            deployment checks run only when the Workbench backend is active.
          </div>
        )}

        {diagState.status === "loading" && (
          <div style={noticeStyle} role="status">
            Loading platform diagnostics…
          </div>
        )}

        {diagState.status === "unavailable" && (
          <div style={noticeStyle} role="status">
            Platform diagnostics endpoint unavailable on this backend.
          </div>
        )}

        {diagState.status === "error" && (
          <div style={errorNoticeStyle} role="alert">
            <strong>Live diagnostics request failed:</strong> {diagState.message}
          </div>
        )}

        {diagState.status === "ready" && (
          <>
            <div style={gridStyle}>
              {/* Storage Readiness Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Storage backend</div>
                <div style={pillRowStyle}>
                  <span style={badgeBaseStyle}>
                    {diagState.data.storage.active_backend}
                  </span>
                  <span
                    style={
                      diagState.data.storage.passed
                        ? passBadgeStyle
                        : warnBadgeStyle
                    }
                  >
                    RLS DDL: {diagState.data.storage.passed ? "PASSED" : "FAILED"}
                  </span>
                </div>
                <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                  {diagState.data.storage.active_backend === "postgres_rls"
                    ? "PostgreSQL DSN is configured for row-level tenant isolation."
                    : "Running on local SQLite; PostgreSQL 16 RLS schema invariants are verified on disk."}
                </p>
                <div style={monoStyle}>
                  DDL: {diagState.data.storage.rls_ddl_path} (
                  {diagState.data.storage.checked_tables.length} tables checked)
                </div>
                {diagState.data.storage.missing_invariants.length > 0 && (
                  <div style={{ ...monoStyle, color: "var(--danger)" }}>
                    Missing invariants:{" "}
                    {diagState.data.storage.missing_invariants.join(", ")}
                  </div>
                )}
              </article>

              {/* Middleware Readout Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Tracing &amp; rate-limit middleware</div>
                <div style={pillRowStyle}>
                  <span
                    style={
                      diagState.data.middleware.w3c_traceparent_enabled
                        ? passBadgeStyle
                        : warnBadgeStyle
                    }
                  >
                    W3C traceparent:{" "}
                    {diagState.data.middleware.w3c_traceparent_enabled
                      ? "ENABLED"
                      : "OFF"}
                  </span>
                  <span style={badgeBaseStyle}>
                    Rate limit: {diagState.data.middleware.rate_limit_rps} RPS
                  </span>
                </div>
                <div style={monoStyle}>
                  Requests: {diagState.data.middleware.counters.requests_total} ·
                  Propagated:{" "}
                  {diagState.data.middleware.counters.traceparent_propagated_total} ·
                  Generated:{" "}
                  {diagState.data.middleware.counters.traceparent_generated_total} ·
                  Rate-limited:{" "}
                  {diagState.data.middleware.counters.rate_limited_total}
                </div>
                {diagState.data.response_traceparent && (
                  <div style={monoStyle}>
                    traceparent: {diagState.data.response_traceparent}
                  </div>
                )}
              </article>
            </div>

            {/* Plane 1-5 Deployment Artifact Checklist */}
            <article style={cardStyle}>
              <div style={labelStyle}>Plane 1–5 deployment artifact checklist</div>
              <div style={gridStyle}>
                {artifactKeys.map((artifactPath) => {
                  const present = Boolean(
                    diagState.data.deploy_artifacts[artifactPath],
                  );
                  return (
                    <div
                      key={artifactPath}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "8px",
                        padding: "8px 10px",
                        borderRadius: "6px",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-canvas)",
                        minWidth: 0,
                      }}
                    >
                      <span style={monoStyle}>{artifactPath}</span>
                      <span style={present ? passBadgeStyle : warnBadgeStyle}>
                        {present ? "PRESENT" : "MISSING"}
                      </span>
                    </div>
                  );
                })}
              </div>

              {diagState.data.planes.length > 0 && (
                <div style={gridStyle}>
                  {diagState.data.planes.map((plane) => {
                    const allPresent = Object.values(plane.artifacts).every(Boolean);
                    return (
                      <div
                        key={plane.id}
                        style={{
                          padding: "10px 12px",
                          borderRadius: "6px",
                          border: "1px solid var(--border-subtle)",
                          background: "var(--bg-canvas)",
                          display: "flex",
                          flexDirection: "column",
                          gap: "4px",
                          minWidth: 0,
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            gap: "8px",
                            flexWrap: "wrap",
                          }}
                        >
                          <strong style={{ fontSize: "13px" }}>
                            Plane {plane.plane}
                          </strong>
                          <span style={allPresent ? passBadgeStyle : warnBadgeStyle}>
                            {plane.local_port ? `:${plane.local_port}` : "cluster"}
                          </span>
                        </div>
                        <span style={{ fontSize: "13px", color: "var(--ink-muted)" }}>
                          {plane.name}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </article>

            {/* Governance Gates */}
            <article style={cardStyle}>
              <div style={labelStyle}>Governance gates (read-only status)</div>
              <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                All five authorization gates remain closed until independent review,
                external identity, external WORM custody, and held-out workload
                evidence are verified.
              </p>
              <div style={pillRowStyle}>
                {GOVERNANCE_GATE_ORDER.map((gate) => (
                  <span key={gate} style={warnBadgeStyle}>
                    {gate}: {String(diagState.data.governance_gates[gate])}
                  </span>
                ))}
              </div>
            </article>
          </>
        )}
      </div>

      {/* Part 2 — Conference & Course Publishing Hub */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: "14px",
          minWidth: 0,
        }}
      >
        <h3 style={{ margin: 0 }}>
          2. Conference &amp; Course Publishing Hub
        </h3>

        {pubState.status === "static" && (
          <div style={noticeStyle} role="status">
            <strong>Static mode (API offline).</strong> Live publishing links
            (Whitepaper, Keynote Deck, Investor Pitch Deck, 3–5 Year Future Atlas,
            and all 12 Plain-English Topic Guides) and SHA-256 verification
            metadata require the Workbench backend.
          </div>
        )}

        {pubState.status === "loading" && (
          <div style={noticeStyle} role="status">
            Loading publishing manifest…
          </div>
        )}

        {pubState.status === "unavailable" && (
          <div style={noticeStyle} role="status">
            Publishing manifest endpoint unavailable on this backend.
          </div>
        )}

        {pubState.status === "error" && (
          <div style={errorNoticeStyle} role="alert">
            <strong>Live publishing manifest request failed:</strong>{" "}
            {pubState.message}
          </div>
        )}

        {pubState.status === "ready" && (
          <>
            <div style={gridStyle}>
              {/* Whitepaper Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Long-form study brief</div>
                <h4 style={{ margin: 0, fontSize: "17px" }}>
                  First-Principles 5-Whys Whitepaper
                </h4>
                <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                  Plain-language synthesis tracing system choices down to physical,
                  memory, and feedback limits.
                </p>
                <div style={monoStyle}>
                  HTML SHA-256: {shortSha(pubState.data.whitepaper.html_sha256)} (
                  {formatBytes(pubState.data.whitepaper.html_bytes)})
                </div>
                <div style={monoStyle}>
                  MD SHA-256: {shortSha(pubState.data.whitepaper.md_sha256)} (
                  {formatBytes(pubState.data.whitepaper.md_bytes)})
                </div>
                <a
                  href={resolveLaunchUrl(
                    pubState.data.whitepaper.launch_url,
                    "/publishing/whitepaper",
                  )}
                  style={actionLinkStyle}
                >
                  Open Whitepaper
                </a>
              </article>

              {/* Slides Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Keynote presentation</div>
                <h4 style={{ margin: 0, fontSize: "17px" }}>
                  {pubState.data.slides.slide_count}-Slide Conference Keynote Deck
                </h4>
                <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                  Structured walkthrough of bottlenecks, tradeoffs, and verification
                  gates for course and conference talks.
                </p>
                <div style={monoStyle}>
                  HTML SHA-256: {shortSha(pubState.data.slides.html_sha256)} (
                  {formatBytes(pubState.data.slides.html_bytes)})
                </div>
                <div style={monoStyle}>
                  MD SHA-256: {shortSha(pubState.data.slides.md_sha256)} (
                  {formatBytes(pubState.data.slides.md_bytes)})
                </div>
                <a
                  href={resolveLaunchUrl(
                    pubState.data.slides.launch_url,
                    "/publishing/slides",
                  )}
                  style={actionLinkStyle}
                >
                  Open Slide Deck
                </a>
              </article>

              {/* Investor & Marketing Pitch Deck Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Investor &amp; marketing pitch</div>
                <h4 style={{ margin: 0, fontSize: "17px" }}>
                  Investor &amp; Marketing Pitch Deck
                </h4>
                <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                  12-slide commercial deck covering AI budget leaks, 3–5 year
                  shifts, unit economics, and closed production gates.
                </p>
                <div style={pillRowStyle}>
                  <span
                    style={
                      pubState.data.investor_deck?.exists
                        ? passBadgeStyle
                        : warnBadgeStyle
                    }
                  >
                    {pubState.data.investor_deck?.exists
                      ? "AVAILABLE"
                      : "NOT BUILT YET"}
                  </span>
                </div>
                <div style={monoStyle}>
                  HTML: {pubState.data.investor_deck?.html_path ?? "slides/investor-deck.html"}
                  {pubState.data.investor_deck?.html_sha256
                    ? ` · ${shortSha(pubState.data.investor_deck.html_sha256)} (${formatBytes(pubState.data.investor_deck.html_bytes)})`
                    : ""}
                </div>
                <a
                  href={resolveLaunchUrl(
                    pubState.data.investor_deck?.url,
                    "/api/v1/publishing/investor-deck",
                  )}
                  target="_blank"
                  rel="noreferrer"
                  style={actionLinkStyle}
                >
                  Open Investor Deck
                </a>
              </article>

              {/* 3-5 Year Future & Commercial Atlas Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>3–5 year outlook &amp; market map</div>
                <h4 style={{ margin: 0, fontSize: "17px" }}>
                  3–5 Year Future &amp; Commercial Atlas
                </h4>
                <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                  Plain-English commercial roadmap across Planes 1–5 with explicit
                  falsifiable shifts and governance boundaries.
                </p>
                <div style={pillRowStyle}>
                  <span
                    style={
                      pubState.data.future_atlas?.exists
                        ? passBadgeStyle
                        : warnBadgeStyle
                    }
                  >
                    {pubState.data.future_atlas?.exists
                      ? "AVAILABLE"
                      : "NOT BUILT YET"}
                  </span>
                </div>
                <div style={monoStyle}>
                  MD: {pubState.data.future_atlas?.md_path ?? "research/FUTURE-OUTLOOK-AND-COMMERCIAL-OPPORTUNITIES.md"}
                  {pubState.data.future_atlas?.sha256
                    ? ` · ${shortSha(pubState.data.future_atlas.sha256)} (${formatBytes(pubState.data.future_atlas.bytes)})`
                    : ""}
                </div>
                <a
                  href={resolveLaunchUrl(
                    pubState.data.future_atlas?.url,
                    "/api/v1/publishing/future-atlas",
                  )}
                  target="_blank"
                  rel="noreferrer"
                  style={actionLinkStyle}
                >
                  Open Future Atlas
                </a>
              </article>

              {/* 14-Slide Ecosystem, Startup & Patent Deck Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Ecosystem, startups &amp; patents</div>
                <h4 style={{ margin: 0, fontSize: "17px" }}>
                  14-Slide Ecosystem, Startup &amp; Patent Deck
                </h4>
                <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                  Maps 25+ verified startups, granted vs. pending patent clusters,
                  2×2 quadrants, and 3 new 2.5D illustrations across Planes 1–5.
                </p>
                <div style={pillRowStyle}>
                  <span
                    style={
                      pubState.data.ecosystem_deck?.exists
                        ? passBadgeStyle
                        : warnBadgeStyle
                    }
                  >
                    {pubState.data.ecosystem_deck?.exists
                      ? "AVAILABLE"
                      : "NOT BUILT YET"}
                  </span>
                </div>
                <div style={monoStyle}>
                  HTML: {pubState.data.ecosystem_deck?.html_path ?? "slides/ecosystem-landscape-deck.html"}
                  {pubState.data.ecosystem_deck?.html_sha256
                    ? ` · ${shortSha(pubState.data.ecosystem_deck.html_sha256)} (${formatBytes(pubState.data.ecosystem_deck.html_bytes)})`
                    : ""}
                </div>
                <a
                  href={resolveLaunchUrl(
                    pubState.data.ecosystem_deck?.url,
                    "/api/v1/publishing/ecosystem-deck",
                  )}
                  target="_blank"
                  rel="noreferrer"
                  style={actionLinkStyle}
                >
                  Open Ecosystem Deck
                </a>
              </article>

              {/* Startup & Patent White-Space Survey Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Startup &amp; IP survey</div>
                <h4 style={{ margin: 0, fontSize: "17px" }}>
                  Startup &amp; Patent White-Space Survey
                </h4>
                <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                  Evidence-pinned plain-English survey of startup moats, patent
                  white space, and closed governance gates across all 5 planes.
                </p>
                <div style={pillRowStyle}>
                  <span
                    style={
                      pubState.data.startup_patent_survey?.exists
                        ? passBadgeStyle
                        : warnBadgeStyle
                    }
                  >
                    {pubState.data.startup_patent_survey?.exists
                      ? "AVAILABLE"
                      : "NOT BUILT YET"}
                  </span>
                </div>
                <div style={monoStyle}>
                  MD: {pubState.data.startup_patent_survey?.md_path ?? "research/STARTUP-LANDSCAPE-AND-PATENT-WHITESPACE-SURVEY.md"}
                  {pubState.data.startup_patent_survey?.sha256
                    ? ` · ${shortSha(pubState.data.startup_patent_survey.sha256)} (${formatBytes(pubState.data.startup_patent_survey.bytes)})`
                    : ""}
                </div>
                <a
                  href={resolveLaunchUrl(
                    pubState.data.startup_patent_survey?.url,
                    "/api/v1/publishing/startup-patent-survey",
                  )}
                  target="_blank"
                  rel="noreferrer"
                  style={actionLinkStyle}
                >
                  Open Startup &amp; Patent Survey
                </a>
              </article>

              {/* Illustrations & Validation Card */}
              <article style={cardStyle}>
                <div style={labelStyle}>Visual plates &amp; validation</div>
                <h4 style={{ margin: 0, fontSize: "17px" }}>
                  {pubState.data.illustrations.length} Custom 2.5D Isometric
                  Illustrations
                </h4>
                <div style={pillRowStyle}>
                  <span
                    style={
                      pubState.data.validation.ok ? passBadgeStyle : warnBadgeStyle
                    }
                  >
                    Validation:{" "}
                    {pubState.data.validation.ok
                      ? "PASSED"
                      : `FAILED (${pubState.data.validation.error_count})`}
                  </span>
                  <span style={badgeBaseStyle}>
                    {pubState.data.illustrations.length} plates pinned
                  </span>
                </div>
                <div style={monoStyle}>
                  SOTA Atlas SHA-256: {shortSha(pubState.data.sota_atlas.sha256)} (
                  {formatBytes(pubState.data.sota_atlas.bytes)})
                </div>
                {pubState.data.illustrations.length > 0 && (
                  <details>
                    <summary style={{ fontSize: "13px" }}>
                      Inspect {pubState.data.illustrations.length} pinned illustration
                      hashes
                    </summary>
                    <ul
                      style={{
                        margin: "8px 0 0",
                        paddingLeft: "18px",
                        display: "flex",
                        flexDirection: "column",
                        gap: "4px",
                      }}
                    >
                      {pubState.data.illustrations.map((item) => (
                        <li key={item.filename} style={monoStyle}>
                          {item.filename} · {shortSha(item.sha256)} (
                          {formatBytes(item.bytes)})
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </article>
            </div>

            {/* 12 Plain-English Topic Guides */}
            <article style={cardStyle}>
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "8px",
                }}
              >
                <div style={labelStyle}>Plain-English Topic Guides</div>
                <span style={badgeBaseStyle}>
                  {(pubState.data.plain_guides ?? []).length} guides available
                </span>
              </div>
              <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                Each topic guide translates a SHA-256 pinned deep survey into short,
                plain-English sentences with an explicit 5-Whys chain.
              </p>
              {(pubState.data.plain_guides ?? []).length > 0 ? (
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns:
                      "repeat(auto-fit, minmax(min(100%, 220px), 1fr))",
                    gap: "8px",
                    minWidth: 0,
                  }}
                >
                  {(pubState.data.plain_guides ?? []).map((guide) => (
                    <a
                      key={guide.slug}
                      href={resolveLaunchUrl(
                        guide.url,
                        `/api/v1/publishing/plain-guides/${guide.slug}`,
                      )}
                      target="_blank"
                      rel="noreferrer"
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "8px",
                        padding: "8px 10px",
                        borderRadius: "6px",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-canvas)",
                        color: "var(--ink-primary)",
                        fontSize: "13px",
                        textDecoration: "none",
                        minWidth: 0,
                        overflowWrap: "anywhere",
                      }}
                    >
                      <span>{formatGuideTitle(guide.slug)}</span>
                      <span aria-hidden="true" style={{ flexShrink: 0 }}>
                        ↗
                      </span>
                    </a>
                  ))}
                </div>
              ) : (
                <div style={noticeStyle} role="status">
                  No plain-English topic guides reported by the backend manifest.
                </div>
              )}
            </article>
          </>
        )}
      </div>

      {/* Part 3 — Production Cutover Preflight Matrix */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: "14px",
          minWidth: 0,
        }}
      >
        <h3 style={{ margin: 0 }}>
          3. Production Cutover Preflight Matrix
        </h3>

        {cutoverState.status === "static" && (
          <div style={noticeStyle} role="status">
            <strong>Static mode (API offline).</strong> Live production cutover
            preflight checks run only when the Workbench backend is active.
          </div>
        )}

        {cutoverState.status === "loading" && (
          <div style={noticeStyle} role="status">
            Loading production cutover readiness…
          </div>
        )}

        {cutoverState.status === "unavailable" && (
          <div style={noticeStyle} role="status">
            Cutover readiness endpoint unavailable on this backend.
          </div>
        )}

        {cutoverState.status === "error" && (
          <div style={errorNoticeStyle} role="alert">
            <strong>Live cutover readiness request failed:</strong>{" "}
            {cutoverState.message}
          </div>
        )}

        {cutoverState.status === "ready" && (
          <div style={gridStyle}>
            {/* Repo-side Automated Checks */}
            <article style={cardStyle}>
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "8px",
                }}
              >
                <div style={labelStyle}>Repo-side automated checks</div>
                <span
                  style={
                    cutoverState.data.repo_checks_all_passed
                      ? passBadgeStyle
                      : warnBadgeStyle
                  }
                >
                  {cutoverState.data.repo_checks_all_passed
                    ? "ALL PASSED"
                    : "NEEDS FIX"}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                Local schema, deploy files, observability rules, publishing checks,
                and cluster manifests run inside this repository. Passing them does
                not authorize production cutover.
              </p>
              <div style={pillRowStyle}>
                {CUTOVER_REPO_CHECK_ORDER.map((checkKey) => {
                  const check = cutoverState.data.repo_checks?.[checkKey];
                  const passed = Boolean(check?.ok);
                  return (
                    <span
                      key={checkKey}
                      title={check?.summary || undefined}
                      style={passed ? passBadgeStyle : warnBadgeStyle}
                    >
                      {checkKey}: {passed ? "PASS" : "FAIL"}
                    </span>
                  );
                })}
              </div>
              <details>
                <summary style={{ fontSize: "13px" }}>
                  Inspect repo-side check summaries
                </summary>
                <ul
                  style={{
                    margin: "8px 0 0",
                    paddingLeft: "18px",
                    display: "flex",
                    flexDirection: "column",
                    gap: "4px",
                  }}
                >
                  {CUTOVER_REPO_CHECK_ORDER.map((checkKey) => {
                    const check = cutoverState.data.repo_checks?.[checkKey];
                    return (
                      <li key={checkKey} style={monoStyle}>
                        {checkKey}: {check?.summary || (check?.ok ? "passed" : "failed")}
                      </li>
                    );
                  })}
                </ul>
              </details>
            </article>

            {/* External Owner-Action Prerequisites & Enterprise Onboarding Checklist */}
            <article style={cardStyle}>
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "8px",
                }}
              >
                <div style={labelStyle}>Enterprise Onboarding Checklist</div>
                <span
                  style={
                    cutoverState.data.external_prerequisites_satisfied
                      ? passBadgeStyle
                      : warnBadgeStyle
                  }
                >
                  {cutoverState.data.external_prerequisites_satisfied
                    ? "SATISFIED"
                    : "OWNER ACTION REQUIRED"}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
                Complete these five external owner steps before moving from local
                evaluation to production cutover:
              </p>
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: "8px",
                  minWidth: 0,
                }}
              >
                {EXTERNAL_PREREQ_ORDER.map((prereqKey, idx) => {
                  const satisfied = Boolean(
                    cutoverState.data.external_owner_prerequisites?.[prereqKey],
                  );
                  const step = ENTERPRISE_ONBOARDING_STEPS[prereqKey];
                  return (
                    <div
                      key={prereqKey}
                      style={{
                        display: "flex",
                        flexDirection: "column",
                        gap: "4px",
                        padding: "10px 12px",
                        borderRadius: "6px",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-canvas)",
                        minWidth: 0,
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
                        <strong style={{ fontSize: "13px", color: "var(--ink-primary)" }}>
                          {idx + 1}. {step.title}
                        </strong>
                        <span style={satisfied ? passBadgeStyle : warnBadgeStyle}>
                          {satisfied ? "COMPLETE" : "ACTION NEEDED"}
                        </span>
                      </div>
                      <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.45, color: "var(--ink-muted)" }}>
                        {step.action}
                      </p>
                      <span style={{ ...monoStyle, color: "var(--ink-muted)" }}>
                        {prereqKey}: {String(satisfied)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </article>
          </div>
        )}
      </div>
    </div>
  );
}
