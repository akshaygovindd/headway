"use client";

import { useSyncExternalStore } from "react";
import { ageAt, freshnessStatus, type FreshnessState } from "@/lib/map";
import { hhmmET } from "@/lib/time";

const TICK_MS = 30000;
const subscribe = (cb: () => void) => {
  const id = setInterval(cb, TICK_MS);
  return () => clearInterval(id);
};
const clientTick = () => Math.floor(Date.now() / TICK_MS) * TICK_MS;
const serverTick = () => null;

/** "Data 12 min ago": the age of the export, the one number the shared freshness rule judges. */
export function dataAgeText(age: number | null): string {
  if (age == null) return "Data time unknown";
  const m = Math.floor(age);
  if (m < 1) return "Data just now";
  if (m < 60) return `Data ${m} min ago`;
  const h = Math.floor(m / 60);
  return h < 48 ? `Data ${h} h ago` : `Data ${Math.floor(h / 24)} days ago`;
}

const DOT: Record<FreshnessState, string> = { fresh: "#1F7A3A", delayed: "#B45309", stale: "#B42318", unavailable: "#5B6472" };

/**
 * The status pill in the header. Its state is the shared freshness rule's (fresh, delayed, stale,
 * unavailable) applied to the export time; the age is worked out in the browser, so the cached page
 * carries the clock time of the export and never an age. Colour is never the only signal: the word
 * "delayed" or "stale" is in the pill.
 */
export function DataPill({ exportedAt }: { exportedAt: string | null | undefined }) {
  const now = useSyncExternalStore(subscribe, clientTick, serverTick);
  const age = now == null ? null : ageAt(exportedAt, now);
  const status: FreshnessState | null = now == null ? null : freshnessStatus(age);
  const at = hhmmET(exportedAt);
  const shown = status ?? (exportedAt ? "fresh" : "unavailable");
  return (
    <p
      data-testid="data-pill"
      data-status={status ?? undefined}
      title={at ? `Exported ${at} ET` : "Export time unknown"}
      className="inline-flex min-h-8 items-center gap-2 rounded-full bg-tint px-3 text-sm font-medium text-fg"
    >
      <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full" style={{ background: status ? DOT[status] : DOT.unavailable }} />
      <time dateTime={exportedAt ?? undefined} suppressHydrationWarning>
        {now == null ? (at ? `Data exported ${at} ET` : "Data time unknown") : dataAgeText(age)}
      </time>
      {status === "delayed" || status === "stale" ? <span className="text-xs font-semibold uppercase tracking-wide">{status}</span> : null}
      <span className="sr-only">{shown === "unavailable" ? "Data status unavailable" : ""}</span>
    </p>
  );
}
