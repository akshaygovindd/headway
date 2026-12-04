import { Metric, Withheld } from "@/components/trust";
import { lineName } from "@/lib/lines";
import type { AccessibilityStation } from "@/lib/types";

/** "4,698 h (195 days)": the age of an open outage in words a rider can read. */
export function ageText(hours: number): string {
  if (hours < 48) return `${Math.round(hours)} hours`;
  const days = hours / 24;
  if (days < 60) return `${Math.round(days)} days`;
  const months = days / 30.4;
  return months < 24 ? `${Math.round(months)} months` : `${(days / 365.25).toFixed(1)} years`;
}

/** An outage that covered every evaluated service hour of the window: "all 22 service hours". */
export function coversWindow(s: AccessibilityStation): boolean {
  return s.evaluated_hours != null && s.evaluated_hours > 0 && s.outage_hours != null && s.outage_hours >= s.evaluated_hours - 0.05;
}

/**
 * One list row per station with an announced outage or one out now. "Out now" is the latest alerts
 * capture and is a word with a mark, not a colour; the window figures are withheld under 50% coverage.
 * Each value carries its own small label, so a row reads the same as a card on a phone.
 */
export function AccessibilityList({ rows, window }: { rows: AccessibilityStation[]; window: string }) {
  return (
    <ul className="grid gap-3" aria-label="Elevator and escalator outages announced per station" data-testid="station-list">
      {rows.map((s) => {
        const cell = { value: s.outage_hours, coverage_pct: s.coverage_pct, withheld_reason: s.withheld_reason };
        const n = s.n_outages == null ? "" : `${s.n_outages}${s.n_elevator_outages || s.n_escalator_outages ? ` (${[s.n_elevator_outages ? `${s.n_elevator_outages} elevator` : "", s.n_escalator_outages ? `${s.n_escalator_outages} escalator` : ""].filter(Boolean).join(", ")})` : ""}`;
        return (
          <li key={s.station_id} className="grid gap-x-6 gap-y-3 rounded-xl bg-tint p-4 sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1.6fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)]" data-testid="station-row" data-out={s.currently_out}>
            <div>
              <p className="font-semibold">{s.station_name}</p>
              <p className="mt-0.5 text-sm text-muted">{s.lines.map(lineName).join(", ")}</p>
            </div>
            <div>
              <p className="label-caps">Right now</p>
              {s.currently_out ? (
                <div data-testid="out-now" className="mt-0.5">
                  <span className="status-pill status-not_met"><span aria-hidden="true">!</span>Out now</span>
                  <ul className="mt-1 list-disc pl-4 text-sm">
                    {s.current_outage_text.map((t) => <li key={t}>{t}</li>)}
                  </ul>
                </div>
              ) : (
                <p className="mt-0.5 text-muted">None announced now</p>
              )}
            </div>
            <div>
              <p className="label-caps">Outage hours</p>
              <div className="mt-0.5">
                {s.outage_hours == null ? (
                  <Withheld short coverage={s.coverage_pct} reason={s.withheld_reason} />
                ) : (
                  <>
                    <Metric cell={cell} unit="h" info={{ k: "outage_hours", window, n: s.n_outages, label: `Outage hours, ${s.station_name}` }} />
                    {coversWindow(s) ? <span className="block text-xs text-muted" data-testid="whole-window">all {s.evaluated_hours} service hours</span> : null}
                  </>
                )}
              </div>
            </div>
            <div>
              <p className="label-caps">Outages</p>
              <p className="mt-0.5">{n || <span className="text-muted">none counted</span>}</p>
            </div>
            <div>
              <p className="label-caps">Longest open</p>
              <p className="num mt-0.5">{s.longest_open_outage_h != null ? ageText(s.longest_open_outage_h) : <span className="text-muted">none open</span>}</p>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
