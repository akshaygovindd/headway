"use client";

import { useSyncExternalStore } from "react";
import { ageAt, freshnessStatus, isBannerStatus, staleBannerText } from "@/lib/map";
import { hhmmET } from "@/lib/time";

const TICK_MS = 60000;
const subscribe = (cb: () => void) => {
  const id = setInterval(cb, TICK_MS);
  return () => clearInterval(id);
};
const clientTick = () => Math.floor(Date.now() / TICK_MS) * TICK_MS;
const serverTick = () => null;

/**
 * A site-wide notice when the shared freshness rule says stale or unavailable. The age is worked out in the
 * browser (like Freshness), so a cached page cannot hide or invent it.
 */
export function StaleBanner({ exportedAt }: { exportedAt: string | null | undefined }) {
  const now = useSyncExternalStore(subscribe, clientTick, serverTick);
  const age = now == null ? null : ageAt(exportedAt, now);
  if (now == null || !isBannerStatus(freshnessStatus(age))) return null;
  return (
    <div role="status" data-testid="stale-banner" className="border-b border-[#B45309] bg-[#FEF3C7] text-[#5B2A00]">
      <p className="mx-auto max-w-6xl px-4 py-2 text-sm font-medium">{staleBannerText(age, hhmmET(exportedAt))}</p>
    </div>
  );
}
