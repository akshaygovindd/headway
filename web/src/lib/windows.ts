// What a rolling window honestly covers. "last 30 days" is a name; when history is shorter the
// figure rests on fewer days, and the label says which ones. Everything here comes from the data's
// own numbers (days of events in the window, the export's data_as_of), never a hard-coded start.

const TZ = "America/New_York";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The local (ET) calendar date of an instant, as YYYY-MM-DD. */
function etDate(iso: string): string | null {
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return null;
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(t);
}

function shift(date: string, days: number): string {
  const [y, m, d] = date.split("-").map(Number) as [number, number, number];
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

function short(date: string): string {
  const [, m, d] = date.split("-").map(Number) as [number, number, number];
  return `${MONTHS[m - 1]} ${d}`;
}

/** "Nov 22–Dec 3" for the n days ending on the ET date of `asOf`. */
export function dateSpan(asOf: string | null | undefined, days: number): string | null {
  const end = asOf ? etDate(asOf) : null;
  if (!end || days < 1) return null;
  const start = shift(end, -(days - 1));
  return days === 1 ? short(end) : `${short(start)}–${short(end)}`;
}

/**
 * The label of a rolling window: "last 30 days" when the window is full, otherwise what it holds:
 * "Nov 22–Dec 3, 12 days of data (not yet 30)". `window` is the API's name (last_7d, last_30d, last_24h).
 */
export function windowLabel(window: string, daysCovered: number | null | undefined, asOf: string | null | undefined): string {
  const m = /^last_(\d+)d$/.exec(window);
  if (!m) return window.replace("last_", "last ");
  const n = Number(m[1]);
  if (daysCovered == null || daysCovered >= n) return `last ${n} days`;
  const span = dateSpan(asOf, daysCovered);
  const days = `${daysCovered} ${daysCovered === 1 ? "day" : "days"} of data`;
  return span ? `${span}, ${days} (not yet ${n})` : `${days} (not yet ${n})`;
}

/** A phrase for running text: "the last 30 days" or "Nov 22–Dec 3 (12 days of data, not yet 30)". */
export function windowPhrase(window: string, daysCovered: number | null | undefined, asOf: string | null | undefined): string {
  const m = /^last_(\d+)d$/.exec(window);
  if (!m) return `the ${window.replace("last_", "last ")}`;
  const n = Number(m[1]);
  if (daysCovered == null || daysCovered >= n) return `the last ${n} days`;
  const span = dateSpan(asOf, daysCovered);
  return `${span ?? "the data so far"} (${daysCovered} ${daysCovered === 1 ? "day" : "days"} of data, not yet ${n})`;
}

const stamp = new Intl.DateTimeFormat("en-US", { timeZone: TZ, month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/**
 * The real period a chart or table covers, for its source line: "Dec 3, 22:00 to Dec 4, 22:00 ET" for
 * a 24-hour window, "Nov 28\u2013Dec 4 ET" for 7 days, always ending at the export's own as-of time. When the
 * history is shorter than the window (`daysCovered`), the span is the days that exist. Without an as-of
 * time it says the window's name and that the dates are unknown, never a made-up date.
 */
export function sourceWindow(window: string, asOf: string | null | undefined, daysCovered?: number | null): string {
  const end = asOf ? new Date(asOf) : null;
  const ok = end != null && !Number.isNaN(end.getTime());
  const hours = /^last_(\d+)h$/.exec(window);
  if (hours || window === "last_24h") {
    const n = hours ? Number(hours[1]) : 24;
    if (!ok) return `last ${n} hours (dates unknown)`;
    const start = new Date(end.getTime() - n * 3600000);
    return `${stamp.format(start)} to ${stamp.format(end)} ET`;
  }
  const d = /^last_(\d+)d$/.exec(window);
  if (d) {
    const n = daysCovered != null && daysCovered < Number(d[1]) ? Math.max(1, daysCovered) : Number(d[1]);
    const span = ok ? dateSpan(asOf, n) : null;
    return span ? `${span} ET${n < Number(d[1]) ? ` (${n} ${n === 1 ? "day" : "days"} of data, not yet ${d[1]})` : ""}` : `last ${d[1]} days (dates unknown)`;
  }
  return window.replace("last_", "last ");
}

/** A span of dates already known (first and last day of a table), "Nov 22\u2013Dec 3 ET". */
export function daysSpanText(first: string | null | undefined, last: string | null | undefined): string | null {
  if (!first || !last) return null;
  return first === last ? `${short(first)} ET` : `${short(first)}\u2013${short(last)} ET`;
}
