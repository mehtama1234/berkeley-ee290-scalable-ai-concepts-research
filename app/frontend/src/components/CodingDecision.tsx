import { useState } from "react";
import { href } from "../api/client";

const interventions = [
  {
    name: "Retain or evict idle KV",
    method: "Replay the serving trace",
    lab: "lab02",
    evidence:
      "Preserve arrivals, tool waits and reused prefixes. Compare memory residency, recomputation and deadline misses against observed behavior. A fixed trace assumes the agent follows the same path.",
  },
  {
    name: "Add serving capacity",
    method: "Replay the serving trace",
    lab: "lab06",
    evidence:
      "Replay the same arrival stream and queueing policy on the candidate capacity. Calibrate tail latency against measured runs and charge idle capacity. Confirm the prediction on a limited live workload.",
  },
  {
    name: "Compact context",
    method: "Rerun matched coding tasks",
    lab: "lab07",
    evidence:
      "Start from identical repository snapshots. A shorter prompt can change the patch or later tool calls. Collect fresh trajectories, executable acceptance checks and sampled human review.",
  },
  {
    name: "Change verification and retries",
    method: "Rerun matched coding tasks",
    lab: "lab07",
    evidence:
      "Record every attempt, rejected patch and human intervention. Repeat tasks to expose correlated failures and charge the time spent on retries.",
  },
];

const fields = [
  ["spend", "Total attributable spend (USD)"],
  ["submitted", "Submitted tasks"],
  ["accepted", "Accepted tasks"],
  ["onTime", "Tasks finished by deadline"],
  ["both", "Accepted and on time"],
  ["human", "Tasks needing human intervention"],
] as const;
type Key = (typeof fields)[number][0];
type Counts = Record<Key, string>;
const blank: Counts = {
  spend: "",
  submitted: "",
  accepted: "",
  onTime: "",
  both: "",
  human: "",
};
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

function Cohort({ name }: { name: string }) {
  const [input, setInput] = useState<Counts>(blank);
  const { spend, submitted, accepted, onTime, both, human } =
    Object.fromEntries(fields.map(([key]) => [key, Number(input[key])]));
  const complete = fields.every(([key]) => input[key] !== "");
  const valid =
    complete &&
    fields.every(
      ([key]) =>
        Number.isFinite(Number(input[key])) &&
        Number(input[key]) >= 0 &&
        (key === "spend" || Number.isInteger(Number(input[key]))),
    ) &&
    submitted > 0 &&
    Math.max(accepted, onTime, human) <= submitted &&
    both <= Math.min(accepted, onTime) &&
    both >= accepted + onTime - submitted;
  return (
    <fieldset>
      <legend>{name}</legend>
      {fields.map(([key, title]) => (
        <label className="cohort-field" key={key}>
          {title}
          <input
            type="number"
            min={key === "submitted" ? 1 : 0}
            step={key === "spend" ? "any" : 1}
            value={input[key]}
            onChange={(e) => setInput({ ...input, [key]: e.target.value })}
          />
        </label>
      ))}
      <div aria-live="polite">
        {!complete ? (
          "Enter measured totals for this cohort."
        ) : !valid ? (
          "Check the counts. The overlap must be possible within the submitted cohort."
        ) : (
          <>
            <strong>
              {both
                ? money.format(spend / both) + " per accepted, on-time task"
                : "Undefined cost per qualifying task: zero tasks qualified."}
            </strong>
            <p>
              {money.format(spend)} spent · {both} qualifying / {submitted}{" "}
              submitted
            </p>
            <p>
              Accepted {((100 * accepted) / submitted).toFixed(1)}% · On time{" "}
              {((100 * onTime) / submitted).toFixed(1)}% · Human intervention{" "}
              {((100 * human) / submitted).toFixed(1)}%
            </p>
          </>
        )}
      </div>
    </fieldset>
  );
}

export function CodingDecision() {
  const [choice, setChoice] = useState(0);
  const policy = interventions[choice];
  return (
    <>
      <section>
        <h2>Design a policy comparison</h2>
        <p>
          The afternoon queue is growing. Before buying capacity, decide whether
          the test needs the original traffic or new agent trajectories.
        </p>
        <label>
          Candidate intervention{" "}
          <select
            value={choice}
            onChange={(e) => setChoice(Number(e.target.value))}
          >
            {interventions.map((p, i) => (
              <option value={i} key={p.name}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <h3>{policy.method}</h3>
        <p>{policy.evidence}</p>
        <a href={href("/lab?id=" + policy.lab)}>
          Explore the underlying mechanism in {policy.lab}
        </a>
        <details>
          <summary>What would prove or kill the prediction?</summary>
          <ol>
            <li>
              Freeze the incumbent rule, the serving planner’s choice,
              acceptance criteria, deadline and minimum worthwhile gain.
            </li>
            <li>
              Calibrate on an earlier window. Record the predicted winner,
              uncertainty and reversal condition before inspecting the later
              workload.
            </li>
            <li>
              Test the matched policies. Count rejected, late and abandoned
              tasks, and inspect accepted patches for hidden quality losses.
            </li>
            <li>
              Continue if a gain clears the agreed threshold and changes a
              deployment decision. Stop expansion if simpler rules perform
              equivalently or collecting evidence costs more than the gain.
            </li>
          </ol>
        </details>
      </section>
      <section>
        <h2>Compare observed task outcomes</h2>
        <p>
          Use the same eligible tasks, deadline and accounting window for both
          policies. Include retries, failed attempts, tool execution and
          allocated idle capacity. Enter the overlap of acceptance and on-time
          delivery directly.
        </p>
        <div className="grid">
          <Cohort name="Incumbent policy" />
          <Cohort name="Candidate policy" />
        </div>
        <p>
          These totals describe the cohort. Use task-level or time-block
          comparisons to estimate uncertainty before choosing a policy.
        </p>
      </section>
    </>
  );
}
