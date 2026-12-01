import { dayLabelET } from "./time";

/** The newest days are open; older ones are closed so the page is not a 20,000 px list. */
export const OPEN_DAYS = 2;

/** Incidents grouped by the (Eastern) day they started, newest day first; order kept inside a day. */
export function byDay<T extends { start_ts: string | null }>(list: T[]): [string, T[]][] {
  const days = new Map<string, T[]>();
  for (const i of list) {
    const day = i.start_ts ? dayLabelET(i.start_ts) : "Ongoing";
    days.set(day, [...(days.get(day) ?? []), i]);
  }
  return [...days.entries()].sort(([, a], [, b]) => Date.parse(b[0]?.start_ts ?? "") - Date.parse(a[0]?.start_ts ?? ""));
}

