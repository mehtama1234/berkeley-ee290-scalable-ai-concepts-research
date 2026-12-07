import { useEffect, useState } from "react";
import type { Packet, Summary } from "../api/types";
import { doc, read } from "../api/client";
import { LimitBadge, label } from "./shared";

interface ExtendedPacket extends Packet {
  question_and_purpose?: string;
  boundary?: string;
  concepts?: { word: string; meaning: string }[];
  challenge?: string;
}

const WHY_RUNGS = [
  { key: "what_changed", step: 1, title: "What changed" },
  { key: "why_it_helps", step: 2, title: "Why it helps" },
  { key: "why_that_matters", step: 3, title: "Why that matters" },
  { key: "simple_picture", step: 4, title: "Simple picture" },
  { key: "disproof_test", step: 5, title: "Disproof test" },
] as const;

export function MmlCard({ slug, summary }: { slug: string; summary?: Summary }) {
  const [packet, setPacket] = useState<ExtendedPacket | null>(null);
  const [failed, setFailed] = useState(false);
  const [retryTick, setRetryTick] = useState(0);
  const [layer, setLayer] = useState<1 | 2 | 3>(1);
  const [showRubric, setShowRubric] = useState(false);
  const [rungIndex, setRungIndex] = useState(0);
  const [showAllRungs, setShowAllRungs] = useState(false);

  useEffect(() => {
    let active = true;
    setPacket(null);
    setFailed(false);
    setLayer(1);
    setShowRubric(false);
    setRungIndex(0);
    setShowAllRungs(false);

    read<ExtendedPacket>("mml/" + slug)
      .then((loaded) => {
        if (active) setPacket(loaded);
      })
      .catch(() => {
        if (active) setFailed(true);
      });

    return () => {
      active = false;
    };
  }, [slug, retryTick]);

  if (failed) {
    return (
      <div className="sd-studio-body">
        <div className="sd-studio-callout" role="status">
          <span className="sd-studio-callout-label">Summary fallback</span>
          <p>
            Full MML packet details could not be loaded for <code>{slug}</code>.
            {summary && (
              <>
                {" "}
                Status: {summary.review_status} · claims_allowed:{" "}
                {String(summary.claims_allowed)} · limit:{" "}
                {label(summary.fundamental_limit)}.
              </>
            )}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setRetryTick((tick) => tick + 1)}
        >
          Retry packet load
        </button>
      </div>
    );
  }

  if (!packet) {
    return (
      <div className="sd-studio-body">
        <p className="muted">Loading packet…</p>
      </div>
    );
  }

  const activeRung = WHY_RUNGS[rungIndex];
  const activeRungText = packet.why_ladder[activeRung.key] ?? "";
  const analogyExample = packet.familiar_situation.example ?? "";
  const analogyLimit =
    packet.familiar_situation.what_analogy_does_not_preserve ?? "";
  const extraFamiliarEntries = Object.entries(packet.familiar_situation).filter(
    ([key]) => key !== "example" && key !== "what_analogy_does_not_preserve",
  );
  const transferScenario = packet.transfer.scenario ?? "";
  const transferQuestion = packet.transfer.question ?? "";
  const answerChangingCondition = packet.boundary ?? "";

  return (
    <div className="sd-studio-body">
      <div
        className="sd-layer-tabs"
        role="tablist"
        aria-label="MML explanation layers"
      >
        <button
          type="button"
          role="tab"
          id={`${slug}-tab-1`}
          aria-selected={layer === 1}
          aria-controls={`${slug}-panel-1`}
          className="sd-layer-tab"
          onClick={() => setLayer(1)}
        >
          Layer 1 · Everyday words
        </button>
        <button
          type="button"
          role="tab"
          id={`${slug}-tab-2`}
          aria-selected={layer === 2}
          aria-controls={`${slug}-panel-2`}
          className="sd-layer-tab"
          onClick={() => setLayer(2)}
        >
          Layer 2 · Analogy &amp; transfer
        </button>
        <button
          type="button"
          role="tab"
          id={`${slug}-tab-3`}
          aria-selected={layer === 3}
          aria-controls={`${slug}-panel-3`}
          className="sd-layer-tab"
          onClick={() => setLayer(3)}
        >
          Layer 3 · Why-ladder &amp; evidence
        </button>
      </div>

      {/* Layer 1: Everyday Words */}
      <div
        id={`${slug}-panel-1`}
        role="tabpanel"
        aria-labelledby={`${slug}-tab-1`}
        className="sd-layer-panel"
        hidden={layer !== 1}
      >
        {packet.question_and_purpose && (
          <p className="sd-studio-question">{packet.question_and_purpose}</p>
        )}

        <div className="sd-studio-words" aria-label="Declared everyday words">
          {packet.everyday_words.map((word) => (
            <span key={word} className="sd-chip-word">
              {word}
            </span>
          ))}
        </div>

        <p className="sd-studio-lead">{packet.layer_1_plain_answer}</p>

        {answerChangingCondition && (
          <div className="sd-studio-callout">
            <span className="sd-studio-callout-label">
              Answer-changing condition
            </span>
            <p>{answerChangingCondition}</p>
          </div>
        )}

        {packet.concepts && packet.concepts.length > 0 && (
          <div className="sd-studio-concepts">
            {packet.concepts.map((concept) => (
              <div key={concept.word} className="sd-studio-concept">
                <strong>{concept.word}</strong>
                <p>{concept.meaning}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Layer 2: Analogy & Transfer Puzzle */}
      <div
        id={`${slug}-panel-2`}
        role="tabpanel"
        aria-labelledby={`${slug}-tab-2`}
        className="sd-layer-panel"
        hidden={layer !== 2}
      >
        {analogyExample && (
          <div>
            <h3>Familiar situation</h3>
            <p className="sd-studio-lead">{analogyExample}</p>
          </div>
        )}

        {extraFamiliarEntries.map(([key, value]) => (
          <div key={key}>
            <h3>{label(key)}</h3>
            <p>{value}</p>
          </div>
        ))}

        {analogyLimit && (
          <div className="sd-studio-callout">
            <span className="sd-studio-callout-label">
              What the analogy does NOT preserve
            </span>
            <p>{analogyLimit}</p>
          </div>
        )}

        <div className="sd-studio-puzzle">
          <h4>Transfer puzzle</h4>
          {transferScenario && <p>{transferScenario}</p>}
          {transferQuestion && (
            <p className="sd-studio-puzzle-question">{transferQuestion}</p>
          )}
          <button
            type="button"
            aria-expanded={showRubric}
            onClick={() => setShowRubric((open) => !open)}
          >
            {showRubric ? "Hide rubric" : "Reveal rubric"}
          </button>

          {showRubric && (
            <div className="sd-rubric-grid" aria-label="Transfer puzzle rubric">
              {packet.rubric.strong && (
                <div className="sd-rubric-item sd-rubric-strong">
                  <span className="sd-rubric-label">Strong</span>
                  <p>{packet.rubric.strong}</p>
                </div>
              )}
              {packet.rubric.partial && (
                <div className="sd-rubric-item sd-rubric-partial">
                  <span className="sd-rubric-label">Partial</span>
                  <p>{packet.rubric.partial}</p>
                </div>
              )}
              {packet.rubric.misconception && (
                <div className="sd-rubric-item sd-rubric-misconception">
                  <span className="sd-rubric-label">Misconception</span>
                  <p>{packet.rubric.misconception}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Layer 3: 5-Rung Why-Ladder, Precise Terms & Pinned Evidence */}
      <div
        id={`${slug}-panel-3`}
        role="tabpanel"
        aria-labelledby={`${slug}-tab-3`}
        className="sd-layer-panel"
        hidden={layer !== 3}
      >
        <div className="sd-why-stepper">
          <div className="sd-why-header">
            <h4>5-Rung Why-Ladder</h4>
            <button
              type="button"
              aria-pressed={showAllRungs}
              onClick={() => setShowAllRungs((all) => !all)}
            >
              {showAllRungs ? "Step one rung at a time" : "Show all 5 rungs"}
            </button>
          </div>

          {showAllRungs ? (
            <div className="sd-why-all">
              {WHY_RUNGS.map((rung) => (
                <div key={rung.key} className="sd-why-detail">
                  <div className="sd-why-detail-meta">
                    <strong>
                      {rung.step}. {rung.title}
                    </strong>
                    {rung.key === "why_that_matters" &&
                      packet.why_ladder.fundamental_limit && (
                        <LimitBadge name={packet.why_ladder.fundamental_limit} />
                      )}
                  </div>
                  <p>{packet.why_ladder[rung.key]}</p>
                </div>
              ))}
            </div>
          ) : (
            <>
              <div className="sd-why-steps" role="group" aria-label="Why-ladder rungs">
                {WHY_RUNGS.map((rung, idx) => (
                  <button
                    key={rung.key}
                    type="button"
                    className="sd-why-step-btn"
                    aria-pressed={rungIndex === idx}
                    onClick={() => setRungIndex(idx)}
                  >
                    {rung.step}. {rung.title}
                  </button>
                ))}
              </div>
              <div className="sd-why-detail">
                <div className="sd-why-detail-meta">
                  <strong>
                    Rung {activeRung.step} of {WHY_RUNGS.length} ·{" "}
                    {activeRung.title}
                  </strong>
                  <span className="sd-why-rung-tag">{activeRung.key}</span>
                </div>
                {activeRung.key === "why_that_matters" &&
                  packet.why_ladder.fundamental_limit && (
                    <p>
                      Fundamental limit:{" "}
                      <LimitBadge name={packet.why_ladder.fundamental_limit} />
                    </p>
                  )}
                <p>{activeRungText}</p>
                <div className="sd-why-nav">
                  <button
                    type="button"
                    disabled={rungIndex === 0}
                    onClick={() => setRungIndex((idx) => Math.max(0, idx - 1))}
                  >
                    ← Previous rung
                  </button>
                  <button
                    type="button"
                    disabled={rungIndex === WHY_RUNGS.length - 1}
                    onClick={() =>
                      setRungIndex((idx) =>
                        Math.min(WHY_RUNGS.length - 1, idx + 1),
                      )
                    }
                  >
                    Next rung →
                  </button>
                </div>
              </div>
            </>
          )}
        </div>

        {packet.precise_terms.length > 0 && (
          <div>
            <h3>Precise terms anchored to plain meaning</h3>
            <ul className="sd-studio-terms">
              {packet.precise_terms.map((item) => (
                <li key={item.term}>
                  <strong>{item.term}</strong> — {item.plain_anchor}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="sd-studio-evidence">
          <h3>Evidence &amp; provenance boundary</h3>
          <dl>
            {packet.evidence.source && (
              <>
                <dt>Pinned source</dt>
                <dd>
                  <code>{packet.evidence.source}</code>
                </dd>
              </>
            )}
            {packet.evidence.inspection_scope && (
              <>
                <dt>Inspection scope</dt>
                <dd>{label(packet.evidence.inspection_scope)}</dd>
              </>
            )}
            {packet.evidence.source_sha256 && (
              <>
                <dt>Source SHA-256</dt>
                <dd>
                  <code className="sd-studio-sha">
                    {packet.evidence.source_sha256}
                  </code>
                </dd>
              </>
            )}
            {packet.evidence.what_proof_does_not_establish && (
              <>
                <dt>What proof does not establish</dt>
                <dd>{packet.evidence.what_proof_does_not_establish}</dd>
              </>
            )}
          </dl>
          <a href={doc(packet.deep_survey)}>Read deep survey</a>
        </div>
      </div>

      {/* NotebookLM study kit (always accessible when packet is expanded) */}
      <details className="sd-studio-kit">
        <summary>NotebookLM kit</summary>
        <ul>
          {packet.notebooklm.map((item) => (
            <li key={item}>
              <a href={doc(item)}>{item.slice(slug.length + 1)}</a>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
