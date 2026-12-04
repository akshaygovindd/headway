import { SLO_STATUS_TEXT, type SloStatus } from "@/lib/slo-status";

const ICON: Record<SloStatus, string> = { met: "✓", not_met: "✕", too_few_days: "…" };

/** Met, Not met or Too few days: a word and a mark as well as a tint, so the colour is never the only signal. */
export function StatusPill({ status }: { status: SloStatus }) {
  return (
    <span className={`status-pill status-${status}`} data-testid="status-pill" data-status={status}>
      <span aria-hidden="true">{ICON[status]}</span>
      {SLO_STATUS_TEXT[status]}
    </span>
  );
}
