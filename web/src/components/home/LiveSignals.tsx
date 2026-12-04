import Link from "next/link";
import { OwnMetric } from "@/components/trust";
import { STATE_PATTERN } from "@/components/home/NetworkDiagram";
import type { ChecksSummary } from "@/lib/checks";
import { heartbeatBars, longestGapText, type HeartbeatBar } from "@/lib/heartbeat";
import { HEALTH_RAMP, STATE_LABEL, type SegmentState } from "@/lib/health";
import { SourceLine } from "@/components/SourceLine";
import { hourLabel, hourET } from "@/lib/time";
import { sourceWindow } from "@/lib/windows";

function Bars({ bars }: { bars: HeartbeatBar[] }) {
  return (
    <div className="flex h-12 items-end gap-0.5" role="img" aria-label={`Capture heartbeat for the last ${bars.length} hours. ${bars.filter((b) => b.outage).length} hours were our data gap.`} data-testid="heartbeat">
      {bars.map((b) => (
        <span
          key={b.hour_start}
          data-outage={b.outage}
          title={`${hourLabel(hourET(b.hour_start))} ET: ${b.outage ? "our data gap" : `${Math.round(b.completeness * 100)}% of captures`}`}
          className={`block flex-1 rounded-[1px] ${b.outage ? "hatch-outage" : ""}`}
          style={b.outage ? { height: "100%" } : { height: `${Math.max(8, b.completeness * 100)}%`, background: "#5B6BD6" }}
        />
      ))}
    </div>
  );
}

const ORDER: SegmentState[] = ["even", "some_bunching", "bunched_gaps", "withheld"];

/**
 * One bar of how the published segment classifications split over the network, with the count and
 * the denominator in words. The classes are the API's (`segmentState` of each segment row); this
 * only counts them.
 */
function SegmentMix({ counts, asOf }: { counts: Record<SegmentState, number>; asOf?: string | null }) {
  const total = ORDER.reduce((n, k) => n + counts[k], 0);
  if (!total) return null;
  return (
    <div data-testid="segment-mix">
      <p className="mb-1 text-sm font-medium">Stretches by spacing, last 24 hours</p>
      <div className="flex h-4 gap-0.5" role="img" aria-label={ORDER.map((k) => `${counts[k]} of ${total} ${STATE_LABEL[k].toLowerCase()}`).join(", ")}>
        {ORDER.filter((k) => counts[k] > 0).map((k) => (
          <span key={k} className={`block rounded-[2px] ${STATE_PATTERN[k]}`} style={{ flex: counts[k], backgroundColor: k === "withheld" ? undefined : HEALTH_RAMP[k as Exclude<SegmentState, "withheld">] }} />
        ))}
      </div>
      <p className="mt-1 text-sm text-muted">
        {ORDER.map((k) => `${counts[k]} ${STATE_LABEL[k].toLowerCase()}`).join(" · ")} · of {total} stretches
      </p>
      <SourceLine source="Headway API /v1/lines/{line}/segments" window={sourceWindow("last_24h", asOf)} />
    </div>
  );
}

/** Our own pipeline, not the trains: the capture heartbeat, the checks, and how the stretches split. */
export function LiveSignals({
  capture,
  checks,
  heartbeat,
  counts,
  asOf,
}: {
  capture: number | null;
  checks: ChecksSummary | null;
  heartbeat: Parameters<typeof heartbeatBars>[0] | null;
  counts: Record<SegmentState, number>;
  /** The export's metrics_as_of: the end of the 24 hours the charts cover. */
  asOf?: string | null;
}) {
  return (
    <section className="rounded-xl bg-tint p-6" aria-labelledby="trust-h">
      <h2 id="trust-h" className="text-lg">How healthy is Headway&apos;s own data?</h2>
      <div className="mt-4 grid gap-8 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div>
          {heartbeat && heartbeat.length ? (
            <>
              <p className="mb-1 text-sm">Capture heartbeat, last 24 hours</p>
              <Bars bars={heartbeatBars(heartbeat)} />
              <p className="mt-1 flex flex-wrap gap-x-4 text-xs text-muted">
                <span>Bar height: share of one-minute captures that ran</span>
                <span className="flex items-center gap-1"><span aria-hidden="true" className="hatch-outage inline-block h-2.5 w-4" /> Hatched: our data gap, not evaluated</span>
              </p>
              {longestGapText(heartbeat) ? <p className="mt-0.5 text-xs text-muted" data-testid="longest-gap">{longestGapText(heartbeat)}</p> : null}
              <SourceLine source="Headway API /v1/pipeline/heartbeat" window={sourceWindow("last_24h", asOf)} />
            </>
          ) : (
            <p className="text-sm text-muted">Capture heartbeat not published.</p>
          )}
          <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-2">
            <div>
              <dt className="text-sm text-muted">Captures that ran</dt>
              <dd>{capture == null ? "not published" : <OwnMetric value={capture} unit="pct" info={{ k: "capture", window: "last_24h" }} />}</dd>
            </div>
            <div data-testid="checks">
              <dt className="text-sm text-muted">Checks</dt>
              <dd className="flex flex-wrap items-baseline gap-x-1">
                {checks ? (
                  <>
                    <OwnMetric value={checks.failing} unit="count" info={{ k: "checks", window: `last_${checks.hours}h`, label: "Checks failing" }} /> failing ·{" "}
                    <OwnMetric value={checks.warnings} unit="count" info={{ k: "checks", window: `last_${checks.hours}h`, label: "Check warnings" }} /> {checks.warnings === 1 ? "warning" : "warnings"}
                    <span className="w-full text-xs text-muted">{checks.windowText}</span>
                  </>
                ) : (
                  "not published"
                )}
              </dd>
            </div>
          </dl>
          {checks?.detail.length ? (
            <ul className="mt-2 grid gap-1 text-sm text-muted" data-testid="checks-detail" aria-label="Which checks, and why">
              {checks.detail.map((c) => (
                <li key={c.check}>
                  <strong className="font-semibold text-fg">{c.status === "fail" ? "Failing" : "Warning"}: {c.title}.</strong> {c.why[0]!.toUpperCase() + c.why.slice(1)} ({c.hours}).
                </li>
              ))}
            </ul>
          ) : null}
        </div>
        <SegmentMix counts={counts} asOf={asOf} />
      </div>
      <p className="mt-4 text-sm"><Link href="/pipeline" className="tap">Pipeline health and checks</Link></p>
    </section>
  );
}
