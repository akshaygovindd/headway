// How a service-level objective reads on the pipeline page: one of three states, from the API's own
// fields (`counts_toward_slo`, `met`). Nothing is recomputed.

import type { Slo } from "./types";

export type SloStatus = "met" | "not_met" | "too_few_days";

export const SLO_STATUS_TEXT: Record<SloStatus, string> = { met: "Met", not_met: "Not met", too_few_days: "Too few days" };

export function sloStatus(s: Pick<Slo, "counts_toward_slo" | "met">): SloStatus {
  if (!s.counts_toward_slo) return "too_few_days";
  return s.met ? "met" : "not_met";
}

export function statusCounts(slos: Pick<Slo, "counts_toward_slo" | "met">[]): Record<SloStatus, number> {
  const c: Record<SloStatus, number> = { met: 0, not_met: 0, too_few_days: 0 };
  for (const s of slos) c[sloStatus(s)] += 1;
  return c;
}
