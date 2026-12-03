// Pure mapping and formatting. The rule behind every number on the site: a value renders only
// with its coverage beside it, and a value from a row under MIN_COVERAGE_PCT never renders.

import rule from "@/data/freshness-rule.json";

export const MIN_COVERAGE_PCT = 50;

export const REPO_URL = process.env.NEXT_PUBLIC_REPO_URL ?? "https://github.com/akshaygovindd/headway";

export const HEAVY_RAIL = ["Red", "Orange", "Blue"] as const;
export const LINES = [
  "Red",
  "Orange",
  "Blue",
  "Green-B",
  "Green-C",
  "Green-D",
  "Green-E",
  "Mattapan",
] as const;
export type LineName = (typeof LINES)[number];

export function isLine(value: string): value is LineName {
  return (LINES as readonly string[]).includes(value);
}

export function isHeavyRail(line: string): boolean {
  return (HEAVY_RAIL as readonly string[]).includes(line);
}

export type Cell = {
  value: number | null | undefined;
  coverage_pct: number | null | undefined;
  withheld_reason?: string | null;
};

export type Shown =
  | { kind: "value"; value: number; coverage: number }
  /** Coverage is known and under the minimum (or the API gave a reason): withheld on purpose. */
  | { kind: "withheld"; coverage: number | null; reason: string | null }
  /** No value and no coverage figure to judge it by: missing, not low. Never called "withheld". */
  | { kind: "unavailable"; coverage: number | null; reason: null };

export const UNAVAILABLE_TEXT = "Data unavailable right now";

/**
 * Decide whether a value may be shown. Defensive: checks the coverage even if the API did not.
 * Only coverage under the minimum (or an API reason) is "withheld"; a missing value or a value
 * with no coverage figure is "unavailable".
 */
export function shown(cell: Cell): Shown {
  const cov = cell.coverage_pct ?? null;
  const hasValue = cell.value != null && Number.isFinite(cell.value);
  if (cell.withheld_reason || (cov != null && cov < MIN_COVERAGE_PCT)) {
    return { kind: "withheld", coverage: cov, reason: cell.withheld_reason ?? null };
  }
  if (hasValue && cov != null) return { kind: "value", value: cell.value as number, coverage: cov };
  return { kind: "unavailable", coverage: cov, reason: null };
}

export function round(value: number, digits: number): number {
  const f = 10 ** digits;
  const r = Math.round((value + Number.EPSILON) * f) / f;
  return Object.is(r, -0) ? 0 : r;
}

export function formatNumber(value: number, digits = 0): string {
  return round(value, digits).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export const TIMING_FLOOR_S = 20;

export type Unit = "s" | "min" | "min0" | "s20" | "pct" | "pct0" | "share" | "ratio" | "count" | "h";

export function formatValue(value: number, unit: Unit): string {
  switch (unit) {
    case "s":
      return `${formatNumber(value, 0)} s`;
    case "min":
      return `${formatNumber(value / 60, 1)} min`;
    case "min0":
      return `${formatNumber(value / 60, 0)} min`;
    case "s20":
      // Timing is about +/-20 s, so anything under that floor reads "~20 s", not a false precision.
      return value <= TIMING_FLOOR_S ? `~${TIMING_FLOOR_S} s` : `${formatNumber(value, 0)} s`;
    case "pct0":
      return `${formatNumber(value, 0)}%`;
    case "pct":
      return `${formatNumber(value, 1)}%`;
    case "share":
      return `${formatNumber(value * 100, 1)}%`;
    case "ratio":
      return formatNumber(value, 2);
    case "count":
      return formatNumber(value, 0);
    case "h":
      return `${formatNumber(value, 0)} h`;
  }
}

export function coverageText(coverage: number | null | undefined): string {
  return coverage == null ? "coverage unknown" : `coverage ${formatNumber(coverage, 1)}%`;
}

/** `noun` is what the coverage counts ("gaps", "arrivals", "trips", "service hours"); see lib/coverage.ts. */
export function withheldText(coverage: number | null | undefined, short = false, noun = "trips"): string {
  const c = coverage == null ? (short ? "cov. unknown" : "coverage unknown") : short ? `${Math.round(coverage)}% cov.` : `${Math.round(coverage)}% of ${noun} observed`;
  return `Not enough data \u00b7 ${c}`;
}

/** "updated N min ago" from the API's age_minutes. */
export function freshnessText(ageMinutes: number | null | undefined): string {
  if (ageMinutes == null || !Number.isFinite(ageMinutes) || ageMinutes < 0) {
    return "update time unknown";
  }
  const m = Math.floor(ageMinutes);
  if (m < 1) return "updated just now";
  if (m < 60) return `updated ${m} min ago`;
  const h = Math.floor(m / 60);
  if (h < 48) return `updated ${h} h ago`;
  return `updated ${Math.floor(h / 24)} days ago`;
}

/** Minutes between the export time and `nowMs`, computed when the page is viewed. Null if unparsable. */
export function ageAt(exportedAt: string | null | undefined, nowMs: number): number | null {
  const t = exportedAt ? Date.parse(exportedAt) : NaN;
  return Number.isFinite(t) ? Math.max(0, (nowMs - t) / 60000) : null;
}

/**
 * The freshness rule is the API's (headway_mcp/freshness.py), copied here as data by
 * scripts/export_freshness_rule.py: the site holds no thresholds of its own.
 */
export const FRESH_MAX_MIN = rule.fresh_max_minutes;
export const STALE_AFTER_MIN = rule.stale_after_minutes;
export type FreshnessState = "fresh" | "delayed" | "stale" | "unavailable";

/** The age states of the shared rule: fresh, delayed, stale; unavailable when the age is unknown. */
export function freshnessStatus(ageMinutes: number | null | undefined): FreshnessState {
  if (ageMinutes == null || !Number.isFinite(ageMinutes) || ageMinutes < 0) return "unavailable";
  if (ageMinutes <= FRESH_MAX_MIN) return "fresh";
  if (ageMinutes <= STALE_AFTER_MIN) return "delayed";
  return "stale";
}

/** Whether the site-wide banner shows: for the statuses the rule lists (stale, unavailable). */
export function isBannerStatus(status: FreshnessState): boolean {
  return (rule.banner_statuses as string[]).includes(status);
}

/** The banner's sentence: how old the data is, and what that means for the numbers. */
export function staleBannerText(ageMinutes: number | null, asOfClock: string | null): string {
  if (ageMinutes == null) return "Data status unavailable. The site cannot tell how old its figures are, so they may be out of date and are not a live view of the trains.";
  const h = Math.floor(ageMinutes / 60);
  const age = h >= 48 ? `${Math.floor(h / 24)} days` : `${h} hours`;
  return `The data on this site is about ${age} old${asOfClock ? ` (last updated ${asOfClock} ET)` : ""}. Headway's pipeline may be delayed, so the figures below can be out of date and are not a live view of the trains.`;
}

export type Trend =
  | { kind: "withheld" }
  | { kind: "unavailable" }
  | { kind: "flat" | "up" | "down"; delta: number };

/** Last 24 hours against the 7-day figure. Withheld unless both sides may be shown. */
export function trend(day: Cell, week: Cell, flatBelow: number): Trend {
  const d = shown(day);
  const w = shown(week);
  if (d.kind === "unavailable" || w.kind === "unavailable") return { kind: "unavailable" };
  if (d.kind !== "value" || w.kind !== "value") return { kind: "withheld" };
  const delta = round(d.value - w.value, 2);
  if (Math.abs(delta) < flatBelow) return { kind: "flat", delta };
  return { kind: delta > 0 ? "up" : "down", delta };
}

type Gate = { n_days: number; n_weekend_days: number; min_days: number; min_weekend_days: number; gate_passed: boolean };

/**
 * What the forecast page says about the model: one explicit status. It gives no date: the day the
 * gate opens depends on which later days reach 70 % coverage on each line, on when a service day
 * closes (06:00 the next morning) and on the weekly training run that counts them, none of which
 * the page can know (docs/DEPLOY.md, "Forecast gate: when it can open"). The per-line progress is
 * shown beside each line.
 */
export function forecastStatusText(gates: Gate[]): string {
  if (gates.length === 0) return "Built: the forecast gate status is not in this export yet.";
  if (gates.every((g) => g.gate_passed)) return "Model comparison is on: every line has passed the training gate.";
  const open = gates.filter((g) => !g.gate_passed);
  const soonest = open.reduce((a, g) => (g.min_days - g.n_days < a.min_days - a.n_days ? g : a));
  return `Baselines only \u2014 model comparison unlocks after a ${soonest.min_days}-day data gate (${soonest.min_weekend_days} weekend days included; checked by the weekly training run).`;
}

/** The explicit status of a part of the site whose table the export does not carry yet. */
const PENDING: Record<string, string> = {
  "The forecast": "Built \u2014 switches on with Release 3 (the forecast tables)",
  Incidents: "Built \u2014 switches on with Release 3 (the incident tables)",
  "Slow zones": "Built \u2014 switches on with Release 4 (the slow-zone tables)",
  Accessibility: "Built \u2014 switches on with Release 4 (the accessibility tables)",
  "The last-hour chart": "Built \u2014 switches on with Release 4 (the last-hour arrivals table)",
  "Spacing by hour": "Built \u2014 switches on with Release 4 (the hourly spacing table)",
  "Trip time": "Built \u2014 switches on with Release 4 (the trip-time tables)",
  "Trip-time budget": "Built \u2014 switches on with Release 4 (the trip-time budget table)",
  "Segment health": "Built \u2014 switches on with Release 4 (the segment tables)",
  SLOs: "Built \u2014 switches on with Release 2 (the SLO tables)",
};

export function pendingStatus(what: string | undefined): string {
  return (what ? PENDING[what] : undefined) ?? "Built \u2014 its table is not in this export yet";
}

export function gateProgress(g: {
  n_days: number;
  n_weekend_days: number;
  min_days: number;
  min_weekend_days: number;
  gate_passed: boolean;
}): string {
  if (g.gate_passed) return "gate passed";
  return `${g.n_days} of ${g.min_days} service days, ${g.n_weekend_days} of ${g.min_weekend_days} weekend days`;
}

export function methodologyUrl(metricsMd: string): string {
  const path = metricsMd.startsWith("docs/") ? metricsMd : `docs/METRICS.md#${metricsMd}`;
  return `${REPO_URL}/blob/main/${path}`;
}
