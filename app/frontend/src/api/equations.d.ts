import type { Params, Alert, Calculation } from "./types";
export function scenario(
  id: string,
  params: Params,
): { metrics: Record<string, number>; breakpoints: Alert[] };
export function flywheel(params: Params): Calculation;
