import { useEffect, useState } from "react";
import { base } from "../api/client";

const directory = base + "static-data/experiments/cache-retention/";
const format = (value: number, digits = 0) =>
  value.toLocaleString("en-US", { maximumFractionDigits: digits });
const label = (seconds: number) =>
  seconds === 0
    ? "Evict immediately"
    : seconds === 300
      ? "Retain 5 minutes"
      : `Retain ${seconds} seconds`;

interface Policy {
  ttl_seconds: number;
  credited_tokens: number;
  idle_token_seconds: number;
}
interface WindowResult {
  audit: Record<string, number>;
  policies: Policy[];
  pairwise_break_even: Record<string, number>;
  session_bootstrap_95: Record<string, [number, number]>;
}
interface Replay {
  days: Record<string, WindowResult>;
  calibration_predictions: [number, number][];
}

function ranking(day: WindowResult, price: number) {
  return day.policies
    .map((p) => ({
      ...p,
      score: p.credited_tokens - (p.idle_token_seconds * price) / 1000,
    }))
    .sort((a, b) => b.score - a.score);
}

function ReplayResults({ data }: { data: Replay }) {
  const [price, setPrice] = useState(0.45);
  const [early, late] = Object.keys(data.days).sort();
  const train = data.days[early],
    test = data.days[late];
  const ranked = ranking(test, price);
  const audit = test.audit;
  return (
    <>
      <p>
        On the GitHub Copilot coding trace, longer retention preserves more
        prefix tokens but occupies cache between calls. Move the idle-memory
        price to see which policy wins on the June 7 holdout.
      </p>
      <label className="cache-price">
        Idle-memory price <strong>{format(price, 3)}</strong>
        <input
          type="range"
          min="0"
          max="10"
          step=".01"
          value={price}
          onChange={(e) => setPrice(Number(e.target.value))}
          aria-label="Idle-memory price"
          aria-describedby="cache-units"
        />
      </label>
      <p id="cache-units">
        Price is the cost of holding 1,000 KV token-seconds, expressed in
        prefill-token equivalents. It is a scenario input. A partner would
        measure it under load.
      </p>
      <div className="stats" aria-live="polite">
        <div>
          <strong>{label(ranking(train, price)[0].ttl_seconds)}</strong>June 1
          calibration winner
        </div>
        <div data-testid="holdout-winner">
          <strong>{label(ranked[0].ttl_seconds)}</strong>June 7 holdout winner
        </div>
      </div>
      <p>
        Ranked by credited prefix tokens minus the cost of idle residency. A
        positive score is modeled benefit relative to immediate eviction.
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Holdout policy</th>
              <th scope="col">Credited tokens</th>
              <th scope="col">Idle token-seconds</th>
              <th scope="col">Net token equivalents</th>
            </tr>
          </thead>
          <tbody>
            {ranked.map((p) => (
              <tr key={p.ttl_seconds}>
                <th scope="row">{label(p.ttl_seconds)}</th>
                <td>{format(p.credited_tokens)}</td>
                <td>{format(p.idle_token_seconds)}</td>
                <td>{format(p.score)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>Where the winner changes</h3>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>As idle memory gets more expensive</th>
              <th>June 1 switch</th>
              <th>June 7 switch</th>
              <th>June 7 bootstrap interval (95%)</th>
            </tr>
          </thead>
          <tbody>
            {[
              ["30-300", "5 minutes → 30 seconds"],
              ["0-30", "30 seconds → immediate eviction"],
            ].map(([key, name]) => (
              <tr key={key}>
                <th scope="row">{name}</th>
                <td>{format(1000 * train.pairwise_break_even[key], 3)}</td>
                <td>{format(1000 * test.pairwise_break_even[key], 3)}</td>
                <td>
                  {test.session_bootstrap_95[key]
                    .map((v) => format(v * 1000, 3))
                    .join(" – ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        At the three prices selected from June 1, the predicted winners matched
        the holdout. The default price of 0.45 illustrates a disagreement
        between days found after scoring. The intervals resample eligible
        sessions within June 7.
      </p>
      <h3>How much of the trace qualified?</h3>
      <p>
        <strong>
          {format(audit.included_calls)} of {format(audit.raw_calls)} calls (
          {format((100 * audit.included_calls) / audit.raw_calls, 2)}%)
        </strong>{" "}
        qualified across {audit.included_sessions} of {format(audit.records)}{" "}
        sampled holdout sessions. There were {audit.recurring_calls} returning
        calls. This narrow serial subset limits transfer to a busy fleet.
      </p>
      <details>
        <summary>Inspect sampling and exclusions</summary>
        <p>
          The replay uses the first 1,000 release records in archive order per
          date. Each session/model chain starts cold. A returning call receives
          at most its reported cached tokens, bounded by its prompt and the
          preceding state. The last idle tail is charged through expiry or
          midnight.
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Call accounting</th>
                <th>June 1</th>
                <th>June 7</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries({
                raw_calls: "Sampled calls",
                overlapping_chain_calls:
                  "Excluded · overlapping calls in chain",
                invalid_chain_calls: "Excluded · invalid chain metadata",
                cross_window_chain_calls: "Excluded · chain crossed window",
                included_calls: "Eligible calls",
              }).map(([k, v]) => (
                <tr key={k}>
                  <th scope="row">{v}</th>
                  <td>{format(train.audit[k])}</td>
                  <td>{format(audit[k])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <h3>What partner data must establish</h3>
      <ul>
        <li>
          <b>Memory price and actual reuse.</b> Measure shared KV blocks,
          routing, marginal prefill cost and what idle memory displaces at peak
          load.
        </li>
        <li>
          <b>Policy ranking under concurrency.</b> Replay parallel sessions and
          compare the proposed timeout with the incumbent and the serving
          planner. Run a prospective comparison if latency changes agent
          behavior.
        </li>
        <li>
          <b>Cost per accepted, on-time patch.</b> Join all attempts, retries,
          reviews and spend to patch acceptance and deadlines. The public trace
          supplies no patch outcomes.
        </li>
      </ul>
      <details>
        <summary>Source and reproducibility</summary>
        <p>
          Derived from Liu et al.,{" "}
          <a href="https://arxiv.org/abs/2608.00101">
            Agentic Coding in the Wild
          </a>
          , using the{" "}
          <a href="https://github.com/Azure/AzurePublicDataset/releases/tag/ghcp-coding-agent-2026">
            Microsoft public trace release
          </a>{" "}
          (CC BY 4.0).
        </p>
        <div className="controls">
          {[
            ["README.txt", "Replay method"],
            ["results.json", "Results and sample hashes"],
            ["fetch_trace.py", "Sample downloader"],
            ["replay.py", "Replay script"],
            ["plot.py", "Plot script"],
          ].map(([file, name]) => (
            <a key={file} href={directory + file} download={file}>
              {name}
            </a>
          ))}
        </div>
      </details>
    </>
  );
}

export function CacheRetention() {
  const [data, setData] = useState<Replay>(),
    [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch(directory + "results.json", { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw Error("Replay results unavailable");
        return response.json();
      })
      .then(setData)
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, []);
  return (
    <section id="cache-retention">
      <h2>Cache retention on a held-out coding trace</h2>
      {data ? (
        <ReplayResults data={data} />
      ) : (
        <p role="status">
          {error
            ? "Replay results could not be loaded. Refresh to retry."
            : "Loading replay results…"}
        </p>
      )}
    </section>
  );
}
