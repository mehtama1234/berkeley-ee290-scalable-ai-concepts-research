import { useMemo, useState } from "react";
import { MmlCard } from "../components/MmlCard";
import type { Summary } from "../api/types";
import { LimitBadge, Title, label } from "../components/shared";

const FUNDAMENTAL_LIMITS = [
  "information",
  "waiting_or_movement",
  "feedback_or_delay",
  "sample_support",
  "boundary_constraint",
  "incentive_or_proxy_gap",
] as const;

export function LearnStudioPage({
  packets,
  drive,
  initial,
}: {
  packets: Summary[];
  drive: string;
  initial: string | null;
}) {
  const [open, setOpen] = useState<string | null>(initial);
  const [query, setQuery] = useState("");
  const [selectedLimit, setSelectedLimit] = useState<string>("all");

  const limitCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const limit of FUNDAMENTAL_LIMITS) counts[limit] = 0;
    for (const packet of packets) {
      counts[packet.fundamental_limit] =
        (counts[packet.fundamental_limit] ?? 0) + 1;
    }
    return counts;
  }, [packets]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return packets.filter((packet) => {
      if (
        selectedLimit !== "all" &&
        packet.fundamental_limit !== selectedLimit
      ) {
        return false;
      }
      if (!needle) return true;
      return (
        packet.title.toLowerCase().includes(needle) ||
        packet.slug.toLowerCase().includes(needle) ||
        packet.fundamental_limit.toLowerCase().includes(needle) ||
        label(packet.fundamental_limit).toLowerCase().includes(needle)
      );
    });
  }, [packets, query, selectedLimit]);

  return (
    <>
      <Title section="Learning studio" title="MML & NotebookLM">
        <p>
          Explore each explanation in everyday words first, test it against a
          transfer puzzle, then inspect the five-rung why-ladder and pinned
          evidence.
        </p>
      </Title>

      {drive && (
        <section
          className="sd-studio-banner"
          aria-label="NotebookLM audio and study pack"
        >
          <div className="sd-studio-banner-copy">
            <span className="sd-studio-banner-eyebrow">
              NotebookLM Audio &amp; Study Pack
            </span>
            <p>
              Synced source briefs and podcast study kits for all{" "}
              {packets.length} first-principles concept packets.
            </p>
          </div>
          <a
            className="sd-studio-banner-link"
            href={drive}
            target="_blank"
            rel="noopener noreferrer"
          >
            Synced NotebookLM folder ↗
          </a>
        </section>
      )}

      <section
        className="sd-studio-toolbar"
        aria-label="Filter MML packets"
      >
        <div className="sd-studio-search-row">
          <div className="sd-studio-search-field">
            <label htmlFor="sd-mml-search">Search packets</label>
            <input
              id="sd-mml-search"
              type="search"
              placeholder="Search by question, slug, or fundamental limit…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
          <div className="sd-studio-count" role="status" aria-live="polite">
            Showing {filtered.length} of {packets.length} packets
          </div>
        </div>

        <div
          className="sd-chip-bar"
          role="group"
          aria-label="Filter by fundamental limit"
        >
          <button
            type="button"
            className={
              selectedLimit === "all" ? "sd-chip sd-chip-active" : "sd-chip"
            }
            aria-pressed={selectedLimit === "all"}
            onClick={() => setSelectedLimit("all")}
          >
            <span>All limits</span>
            <span className="sd-chip-count">{packets.length}</span>
          </button>

          {FUNDAMENTAL_LIMITS.map((limit) => {
            const count = limitCounts[limit] ?? 0;
            const active = selectedLimit === limit;
            return (
              <button
                key={limit}
                type="button"
                className={[
                  "sd-chip",
                  active ? "sd-chip-active" : "",
                  count === 0 ? "sd-chip-muted" : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
                aria-pressed={active}
                onClick={() => setSelectedLimit(active ? "all" : limit)}
              >
                <span>{label(limit)}</span>
                <span className="sd-chip-count">{count}</span>
              </button>
            );
          })}
        </div>
      </section>

      {filtered.length === 0 ? (
        <div className="sd-studio-empty" role="status">
          <p>
            No MML packets match the current search and fundamental-limit
            filter.
          </p>
          <button
            type="button"
            onClick={() => {
              setQuery("");
              setSelectedLimit("all");
            }}
          >
            Clear filters
          </button>
        </div>
      ) : (
        <div className="sd-studio-list">
          {filtered.map((s) => {
            const isOpen = open === s.slug;
            return (
              <article
                key={s.slug}
                className={
                  isOpen
                    ? "sd-studio-card sd-studio-card-open"
                    : "sd-studio-card"
                }
              >
                <div className="sd-studio-card-meta">
                  <LimitBadge name={s.fundamental_limit} />
                  <span className="sd-studio-status">
                    {s.review_status} · claims_allowed:{" "}
                    {String(s.claims_allowed)}
                  </span>
                </div>
                <h2>
                  <button
                    type="button"
                    className="plain sd-studio-toggle"
                    aria-expanded={isOpen}
                    onClick={() => setOpen(isOpen ? null : s.slug)}
                  >
                    <span>{s.title}</span>
                    <span className="sd-studio-toggle-cue" aria-hidden="true">
                      {isOpen ? "Close −" : "Inspect +"}
                    </span>
                  </button>
                </h2>
                {isOpen && <MmlCard slug={s.slug} summary={s} />}
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}
