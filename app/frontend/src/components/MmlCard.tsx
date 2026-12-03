import type { Packet } from "../api/types";
import { doc, read } from "../api/client";
import { TextFields, useResult } from "./shared";
export function MmlCard({ slug }: { slug: string }) {
  const p = useResult(() => read<Packet>("mml/" + slug), [slug]);
  return p ? (
    <div>
      <h3>Layer 1 · Everyday words</h3>
      <small>{p.everyday_words.join(" · ")}</small>
      <p>{p.layer_1_plain_answer}</p>
      <details>
        <summary>Layer 2 · Analogy & transfer quiz</summary>
        <TextFields values={p.familiar_situation} />
        <TextFields values={p.transfer} />
        <details>
          <summary>Reveal rubric</summary>
          <TextFields values={p.rubric} />
        </details>
      </details>
      <details>
        <summary>Layer 3 · Technical terms & evidence boundaries</summary>
        {p.precise_terms.map((t) => (
          <p key={t.term}>
            <b>{t.term}</b> · {t.plain_anchor}
          </p>
        ))}
        <TextFields values={p.evidence} />
        <a href={doc(p.deep_survey)}>Read deep survey</a>
      </details>
      <details>
        <summary>Five-rung why-ladder</summary>
        <TextFields values={p.why_ladder} />
      </details>
      <details>
        <summary>NotebookLM kit</summary>
        {p.notebooklm.map((s) => (
          <p key={s}>
            <a href={doc(s)}>{s.slice(slug.length + 1)}</a>
          </p>
        ))}
      </details>
    </div>
  ) : (
    <p>Loading packet…</p>
  );
}
