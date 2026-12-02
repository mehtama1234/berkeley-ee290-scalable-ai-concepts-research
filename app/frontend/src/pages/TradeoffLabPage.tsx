import { TradeoffChart } from "../components/TradeoffChart";
import { BreakpointBanner } from "../components/BreakpointBanner";
import { useState } from "react";
import { defaults, simulate, href, doc } from "../api/client";
import type { Params, Lab, Vision } from "../api/types";
import {
  Title,
  LimitBadge,
  label,
  pretty,
  useResult,
} from "../components/shared";

const presets: Record<string, Params> = {
  lab01: { batch_M: 1 },
  lab02: { seq_len: 262144, routing_skew: 4 },
  lab03: { tp_crosses_node: true, microbatches_M: 8 },
  lab04: { epochs: 16, serving_tokens_T: 0.1 },
  lab05: { prompt_pass_rate: 0.05, max_tail_tokens: 32768 },
  lab06: { kv_link_gbps: 10, router_cores: 1 },
  lab07: { steps_T: 50, step_reliability_p: 0.7 },
  lab08: { use_tar: false, enable_guardrails: false, enable_sandbox: false },
};
function Experiment({
  id,
  lab,
  theme,
}: {
  id: string;
  lab: Lab;
  theme: string;
}) {
  const [params, set] = useState<Params>(() => defaults(lab)),
    result = useResult(() => simulate(id, lab, params), [id, params]);
  return (
    <>
      <section>
        <LimitBadge name={lab.report.fundamental_limit} />
        <h2>{lab.report.topic}</h2>
        <div className="split">
          <div>
            {Object.entries(lab.fields).map(([k, f]) => (
              <label className="parameter" key={k}>
                {label(k)}
                {f.type === "boolean" ? (
                  <input
                    type="checkbox"
                    checked={!!params[k]}
                    onChange={(e) => set({ ...params, [k]: e.target.checked })}
                  />
                ) : (
                  <>
                    <output>{pretty(Number(params[k]))}</output>
                    <input
                      aria-label={k}
                      type="range"
                      min={f.minimum}
                      max={f.maximum}
                      step={f.step}
                      value={Number(params[k])}
                      onChange={(e) =>
                        set({ ...params, [k]: Number(e.target.value) })
                      }
                    />
                  </>
                )}
              </label>
            ))}
            <div className="controls">
              <button onClick={() => set({ ...defaults(lab), ...presets[id] })}>
                Trigger breakpoint preset
              </button>
              <button onClick={() => set(defaults(lab))}>
                Reset to verified baseline
              </button>
            </div>
          </div>
          <div>{result && <TradeoffChart series={result.series} />}</div>
        </div>
        {result && result.breakpoints.length > 0 && (
          <BreakpointBanner alerts={result.breakpoints} />
        )}
      </section>
      <section>
        <h2>Verified baseline takeaway</h2>
        <p>{lab.report.takeaway}</p>
        <a href={href("/learn?theme=" + theme)}>MML brief</a> ·{" "}
        <a href={doc(theme + ".md")}>Deep survey</a>
      </section>
    </>
  );
}
export function TradeoffLabPage({
  labs,
  vision,
  initial,
}: {
  labs: Record<string, Lab>;
  vision: Vision;
  initial: string | null;
}) {
  const [id, set] = useState(initial && initial in labs ? initial : "lab01");
  const plane = vision.planes.find((p) =>
    p.lab_ids.some((l) => l.startsWith(id)),
  )!;
  const theme =
    plane.theme_slugs[plane.lab_ids.findIndex((l) => l.startsWith(id))];
  return (
    <>
      <Title section="Simulation workspace" title="Zero-GPU tradeoff lab" />
      <div className="controls">
        {Object.keys(labs).map((k) => (
          <button key={k} aria-pressed={k === id} onClick={() => set(k)}>
            Lab {k.slice(3)}
          </button>
        ))}
      </div>
      <Experiment key={id} id={id} lab={labs[id]} theme={theme} />
    </>
  );
}
