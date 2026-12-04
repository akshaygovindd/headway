import { dayBars, type DayCheck } from "@/lib/health-days";
import type { HealthDay } from "@/lib/types";

const H = 32;

/**
 * One check's history: a bar per day of data the API returned (7 now, never padded to a fixed
 * number). A day with events is as tall as its share of the strip's busiest day; a day with none is
 * a thin line. Bars of a problem count are amber, a count that is the pipeline working is grey.
 * Every bar names its date and count in its title and for screen readers.
 */
export function DayStrip({ days, check }: { days: HealthDay[]; check: DayCheck }) {
  const bars = dayBars(days, check);
  if (!bars.length) return <p className="text-sm text-muted">No days of data yet.</p>;
  const first = bars[0]!.date;
  const last = bars[bars.length - 1]!.date;
  const total = bars.reduce((n, b) => n + b.value, 0);
  return (
    <div data-testid="day-strip" data-days={bars.length}>
      <ol className="flex items-end gap-0.5" style={{ height: H }} aria-label={`${check.title}, one bar per day, ${first} to ${last}`}>
        {bars.map((b) => (
          <li key={b.date} className="flex h-full min-w-0 flex-1 items-end" title={`${b.date}: ${b.value.toLocaleString("en-US")} ${check.unit}`}>
            <span
              aria-hidden="true"
              className="block w-full rounded-[1px]"
              style={{ height: b.value > 0 ? Math.max(4, Math.round(b.scale * H)) : 2, background: b.value > 0 && check.flagged ? "#B45309" : "#6B7686" }}
            />
            <span className="sr-only">{b.date}: {b.value.toLocaleString("en-US")} {check.unit}</span>
          </li>
        ))}
      </ol>
      <p className="mt-1 flex justify-between font-mono text-[11px] leading-[14px] text-muted">
        <span>{first.slice(5)}</span>
        <span className="font-sans">{bars.length} {bars.length === 1 ? "day" : "days"} · {total.toLocaleString("en-US")} {check.unit}</span>
        <span>{last.slice(5)}</span>
      </p>
    </div>
  );
}
