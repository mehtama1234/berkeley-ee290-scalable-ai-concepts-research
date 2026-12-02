import { href } from "../api/client";
import type { Paper } from "../api/types";
import { label, LimitBadge } from "./shared";
export function PaperCard({ p }: { p: Paper }) {
  return (
    <article key={p.id}>
      <small>
        {p.year} · {p.venue}
      </small>
      <h2>
        <a href={p.url}>{p.title}</a>
      </h2>
      <LimitBadge name={p.fundamental_limit} /> <span>{label(p.lens)}</span>
      <p>{p.what_changed}</p>
      <h3>Verified delta</h3>
      <p className="numeric">{p.verified_delta}</p>
      <h3>Breakpoint</h3>
      <p>{p.breakpoint_condition}</p>
      <a href={href("/planes/" + p.product_plane)}>Product plane ↗</a>
      <footer>
        {p.pinned_local_source}
        <code title={p.source_sha256}>
          SHA-256 · {p.source_sha256.slice(0, 16)}…
        </code>
        {label(p.inspection_scope)}
      </footer>
    </article>
  );
}
