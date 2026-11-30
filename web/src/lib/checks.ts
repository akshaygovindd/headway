// The trust strip's checks figure, from /pipeline/checks: distinct checks whose worst status over
// the window is fail or warn. Pure.

import type { ApiResult } from "./api";
import type { ChecksData, QualityCheck } from "./types";

export type CheckLine = { check: string; status: "fail" | "warn"; title: string; why: string; hours: string };
export type ChecksSummary = { failing: number; warnings: number; hours: number; windowText: string; detail: CheckLine[] };

/** What each pipeline check is, in plain words: its name, and why a bad hour matters. */
const CHECK_WORDS: Record<string, { title: string; why: string }> = {
  missed_runs: { title: "Missed captures", why: "some of the one-minute collection runs did not happen, so minutes are missing" },
  feed_gap_min: { title: "Gap in fresh data", why: "the longest stretch without fresh MBTA data in the hour was too long" },
  duplicate_share: { title: "Repeated data", why: "too many captures repeated the previous payload, so the feed may have stopped updating" },
  duplicate_deliveries: { title: "Duplicate scheduler runs", why: "the scheduler delivered the same minute more than once (harmless, but counted)" },
  invalid_coordinate_share: { title: "Impossible vehicle positions", why: "too many vehicle positions had coordinates that cannot be right" },
  missing_trip_id_share: { title: "Vehicles with no trip", why: "too many records had no trip id, so they cannot be matched to the timetable" },
  prediction_coverage: { title: "Predictions seen", why: "too few observable trip stops had a usable MBTA prediction" },
  schedule_join_coverage: { title: "Matched to the timetable", why: "too few records matched a scheduled trip" },
  late_event_share: { title: "Late data", why: "too many records reached us more than five minutes after the event" },
  vehicle_count_drop: { title: "Fewer vehicles than usual", why: "far fewer vehicles than in the same hour a week earlier" },
  implausible_deviation_share: { title: "Impossible delays", why: "too many computed delays were implausible and were left out" },
};

function words(name: string): { title: string; why: string } {
  return CHECK_WORDS[name] ?? { title: name.replace(/_/g, " "), why: "its measured value crossed its limit" };
}

/** The failing and warning checks, failing first, each with its plain name, why, and how many hours. */
export function checkLines(checks: QualityCheck[]): CheckLine[] {
  const rank = { fail: 0, warn: 1 } as const;
  return checks
    .filter((c): c is QualityCheck & { worst_status: "fail" | "warn" } => c.worst_status === "fail" || c.worst_status === "warn")
    .map((c) => {
      const n = c.worst_status === "fail" ? c.n_fail_hours : c.n_warn_hours;
      const w = words(c.check_name);
      return {
        check: c.check_name,
        status: c.worst_status,
        title: w.title,
        why: w.why,
        hours: `${n} of ${c.n_hours_evaluated} ${c.n_hours_evaluated === 1 ? "hour" : "hours"}`,
      };
    })
    .sort((a, b) => rank[a.status] - rank[b.status] || a.title.localeCompare(b.title));
}

export function windowText(hours: number): string {
  if (hours > 48 && hours % 24 === 0) return `last ${hours / 24} days`;
  return `last ${hours} h`;
}

/** Null when the endpoint is missing or failed: the strip then says "n/a" rather than a made-up zero. */
export function checksSummary(r: ApiResult<ChecksData>): ChecksSummary | null {
  if (!r.ok) return null;
  const d = r.body.data;
  if (!Number.isFinite(d.n_failing_checks) || !Number.isFinite(d.n_warning_checks)) return null;
  return { failing: d.n_failing_checks, warnings: d.n_warning_checks, hours: d.hours, windowText: windowText(d.hours), detail: checkLines(d.checks ?? []) };
}

export function checksText(c: ChecksSummary): string {
  return `${c.failing} failing · ${c.warnings} ${c.warnings === 1 ? "warning" : "warnings"} (${c.windowText})`;
}
