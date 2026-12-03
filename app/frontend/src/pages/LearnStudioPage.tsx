import { MmlCard } from "../components/MmlCard";
import { useState } from "react";
import type { Summary } from "../api/types";
import { Title } from "../components/shared";
export function LearnStudioPage({
  packets,
  drive,
  initial,
}: {
  packets: Summary[];
  drive: string;
  initial: string | null;
}) {
  const [open, set] = useState<string | null>(initial);
  return (
    <>
      <Title section="Learning studio" title="MML & NotebookLM">
        <p>
          Explore each explanation, test it against a transfer problem, then
          inspect its evidence.
        </p>
      </Title>
      <a href={drive}>Synced NotebookLM folder ↗</a>
      {packets.map((s) => (
        <article key={s.slug}>
          <small>
            {s.review_status} · claims_allowed: {String(s.claims_allowed)}
          </small>
          <h2>
            <button
              className="plain"
              aria-expanded={open === s.slug}
              onClick={() => set(open === s.slug ? null : s.slug)}
            >
              {s.title}
            </button>
          </h2>
          {open === s.slug && <MmlCard slug={s.slug} />}
        </article>
      ))}
    </>
  );
}
