import { scenario, flywheel } from "./equations.js";
import type { Params, Result, Calculation, Lab } from "./types";

export const base = import.meta.env.BASE_URL;
let offline =
  !import.meta.env.DEV && !document.querySelector('meta[name="workbench-api"]');
export const href = (path: string) =>
  offline ? base + "#" + path : base + path.slice(1);
export const doc = (file: string) =>
  base + "static-data/documents/" + encodeURIComponent(file);
async function live<T>(path: string, body?: unknown): Promise<T | undefined> {
  if (offline) return;
  let response: Response;
  try {
    response = await fetch(
      base + "api/v1/" + path,
      body
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : {},
    );
  } catch {
    offline = true;
    return;
  }
  if (
    response.status === 404 ||
    response.status >= 500 ||
    !response.headers.get("content-type")?.includes("application/json")
  ) {
    offline = true;
    return;
  }
  if (!response.ok) throw Error("Request rejected (" + response.status + ")");
  return response.json();
}
export async function read<T>(path: string): Promise<T> {
  const value = await live<T>(path);
  if (value !== undefined) return value;
  const response = await fetch(
    base + "static-data/" + path.replaceAll("/", "-") + ".json",
  );
  if (!response.ok) throw Error("Unable to load " + path);
  return response.json();
}
export const defaults = (lab: Lab): Params =>
  Object.fromEntries(
    Object.entries(lab.fields).map(([k, f]) => [k, f.default]),
  );
export async function simulate(
  id: string,
  lab: Lab,
  params: Params,
): Promise<Result> {
  const result = await live<Result>("labs/" + id + "/simulate", { params });
  if (result) return result;
  const reference = scenario(id, defaults(lab)).metrics;
  const { metrics, breakpoints } = scenario(id, params);
  return {
    series: Object.entries(metrics).map(([metric, simulated]) => ({
      metric,
      simulated,
      baseline: reference[metric],
    })),
    breakpoints,
    takeaway: lab.report.takeaway,
  };
}
export async function calculate(params: Params) {
  return (
    (await live<Calculation>("vision/flywheel-calc", params)) ??
    flywheel(params)
  );
}
