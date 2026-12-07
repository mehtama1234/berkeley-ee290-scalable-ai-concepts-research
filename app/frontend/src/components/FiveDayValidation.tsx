import { useEffect, useState } from "react";
import { base } from "../api/client";
import { RepositoryEvidenceNotice } from "./shared";

type Mode = "main" | "maximum_credit";
type Outcome = {
  winners: number[];
  switches: Record<string, number>;
  middle_on_frontier: boolean;
};
type Day = Record<Mode, Outcome> & {
  audit: { included_calls: number; raw_calls: number };
};
type Range = {
  calibration: number;
  minimum: number;
  median: number;
  maximum: number;
  min_change: number;
  max_change: number;
};
interface Validation {
  prices: number[];
  ttls: number[];
  days: Record<string, Day>;
  summary: Record<
    Mode,
    { win_counts: number[][]; switch_ranges: Record<string, Range> }
  >;
}
const folder = base + "static-data/experiments/cache-retention/";
const price = (x: number) => (1000 * x).toFixed(3);
const change = (x: number) => (x > 0 ? "+" : "") + price(x);
const ttl = (n: number) =>
  n === 0 ? "Evict" : n === 30 ? "30 seconds" : "5 minutes";
const pairs = [
  ["30-300", "5 minutes → 30 seconds"],
  ["0-30", "30 seconds → evict"],
];

export function FiveDayValidation() {
  const [mode, setMode] = useState<Mode>("main"),
    [data, setData] = useState<Validation>(),
    [failed, setFailed] = useState(false);
  useEffect(() => {
    const ctrl = new AbortController();
    fetch(folder + "five-day-results.json", { signal: ctrl.signal })
      .then((r) => {
        if (!r.ok) throw Error("Missing validation results");
        return r.json();
      })
      .then(setData)
      .catch(() => {
        if (!ctrl.signal.aborted) setFailed(true);
      });
    return () => ctrl.abort();
  }, []);
  return (
    <div data-testid="five-day-validation">
      <h3>Five unused days · June 2–6</h3>
      <RepositoryEvidenceNotice />
      {!data ? (
        <p role="status">
          {failed
            ? "Five-day results could not be loaded. Refresh to retry."
            : "Loading daily results…"}
        </p>
      ) : (
        <>
          <p>
            One vote per date at each original price. June 1 supplied the
            calibration and June 7 was previously inspected; neither date votes
            here.
          </p>
          <p>
            The trace leaves the middle-price choice unresolved. With zero credit
            for overlapping reuse, 30-second retention wins on {data.summary.main.win_counts[1][1]} of
            five days. With maximum credit, five-minute retention wins on {data.summary.maximum_credit.win_counts[1][2]}.
            Resolving the choice requires knowing which physical cache blocks survived.
          </p>
          <label className="replay-assumption">
            Overlap reuse assumption{" "}
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as Mode)}
            >
              <option value="main">Zero credit at concurrent boundaries</option>
              <option value="maximum_credit">
                Maximum proxy credit at concurrent boundaries
              </option>
            </select>
          </label>
          <div className="scroll">
            <table aria-label="Five-day policy win counts">
              <thead>
                <tr>
                  <th>Original price¹</th>
                  {data.ttls.map((t) => (
                    <th key={t}>{ttl(t)} wins</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.summary[mode].win_counts.map((counts, i) => (
                  <tr key={i}>
                    <th scope="row">{price(data.prices[i])}</th>
                    {counts.map((n, j) => (
                      <td key={j}>{n} / 5</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3>How far did the switches move?</h3>
          <div className="scroll">
            <table aria-label="Five-day switch movement">
              <thead>
                <tr>
                  <th>Switch</th>
                  <th>June 1</th>
                  <th>Five-day range</th>
                  <th>Median</th>
                  <th>Change from June 1</th>
                </tr>
              </thead>
              <tbody>
                {pairs.map(([key, name]) => {
                  const r = data.summary[mode].switch_ranges[key];
                  return (
                    <tr key={key}>
                      <th scope="row">{name}</th>
                      <td>{price(r.calibration)}</td>
                      <td>
                        {price(r.minimum)} – {price(r.maximum)}
                      </td>
                      <td>{price(r.median)}</td>
                      <td>
                        {change(r.min_change)} to {change(r.max_change)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p>
            ¹ All prices are prefill-token equivalents per 1,000 idle KV
            token-seconds. The range describes variation across dates. The five
            dates come from one week and use the same workload source.
          </p>
          <details>
            <summary>Inspect each validation day</summary>
            <div className="scroll">
              <table aria-label="Daily replay winners and switch points">
                <thead>
                  <tr>
                    <th>June date (UTC)</th>
                    <th>Qualified / sampled calls</th>
                    {data.prices.map((p) => (
                      <th key={p}>Winner at {price(p)}</th>
                    ))}
                    {pairs.map(([k, n]) => (
                      <th key={k}>{n}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.days).map(([date, d]) => (
                    <tr key={date}>
                      <th scope="row">{date}</th>
                      <td>
                        {d.audit.included_calls.toLocaleString("en-US")} /{" "}
                        {d.audit.raw_calls.toLocaleString("en-US")}
                      </td>
                      {d[mode].winners.map((t, i) => (
                        <td key={i}>{ttl(t)}</td>
                      ))}
                      {pairs.map(([k]) => (
                        <td key={k}>
                          {d[mode].middle_on_frontier
                            ? price(d[mode].switches[k])
                            : "Middle policy dominated"}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="controls">
              {[
                ["five-day-protocol.txt", "Frozen protocol"],
                ["five-day-results.json", "Daily results and sample hashes"],
                ["validate_week.py", "Validation script"],
                ["frozen-inputs.json", "Frozen input hashes"],
              ].map(([f, n]) => (
                <a href={folder + f} key={f} download={f}>
                  {n}
                </a>
              ))}
            </div>
          </details>
        </>
      )}
    </div>
  );
}
