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
