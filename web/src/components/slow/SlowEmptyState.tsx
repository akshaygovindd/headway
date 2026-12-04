import { Table, Td } from "@/components/ui";
import { covText } from "@/lib/coverage";
import { bandLabel } from "@/lib/linedata";
import { lineName } from "@/lib/lines";
import { BASELINE_DAYS, MIN_COVERAGE, MIN_TRIPS } from "@/lib/slow-zones-state";
import type { SlowSegmentRow } from "@/lib/types";

const stops = (r: { from_stop_name: string | null; to_stop_name: string | null }) => (r.from_stop_name && r.to_stop_name ? `${r.from_stop_name} to ${r.to_stop_name}` : "");

/**
 * What the slow-zones page says when it has no stretch to show: "0 stretches flagged", why, what will
 * appear here once there is one, and whether the official list is loaded. Stretches that looked slow
 * but were withheld are one table row each (no figure, the reason in words, no hatch).
 */
export function SlowEmptyState({
  heading,
  why,
  detail,
  official,
  withheld,
  testid,
  source,
}: {
  heading: string;
  why: string;
  detail?: string;
  official: { captured: boolean; snapshotDate: string | null };
  withheld: SlowSegmentRow[];
  testid: string;
  /** The source line of the page: where these figures come from and the period they cover. */
  source?: React.ReactNode;
}) {
  return (
    <section aria-labelledby="empty-h" data-testid={testid}>
      <h2 id="empty-h" className="mb-2 text-xl">{heading}</h2>
      <div className="rounded-xl bg-card p-6 shadow-[0_0_0_1px_var(--hairline)]">
        <div className="grid gap-6 sm:grid-cols-[10rem_minmax(0,1fr)]">
          <p data-testid="flagged-count">
            <span className="num block text-5xl font-bold leading-[3.25rem]">0</span>
            <span className="label-caps">stretches flagged</span>
          </p>
          <dl className="grid gap-4 text-sm">
            <div>
              <dt className="label-caps">Why</dt>
              <dd className="mt-0.5"><span>{why}</span>{detail ? <span className="mt-1 block text-muted">{detail}</span> : null}</dd>
            </div>
            <div>
              <dt className="label-caps">What will appear here</dt>
              <dd className="mt-0.5">
                A stretch that takes at least 20% and 30 seconds longer than its own {BASELINE_DAYS}-day normal, on at least {MIN_TRIPS} trips with {MIN_COVERAGE}% or more observed. It will be drawn as a tall dark bar on its line, listed with its figure, and compared with the official list.
              </dd>
            </div>
            <div data-testid="empty-official">
              <dt className="label-caps">Official list</dt>
              <dd className="mt-0.5">
                {official.captured
                  ? `A snapshot of the MBTA's list, captured ${official.snapshotDate}, is loaded: anything flagged will be compared with it.`
                  : "The MBTA's official list is not loaded yet, so a stretch flagged later can be called slow in our data only; we cannot say whether it is on the list."}
              </dd>
            </div>
          </dl>
        </div>
        {withheld.length ? (
          <div className="mt-6" data-testid="withheld-rows">
            <Table caption="Stretches that looked slow but were withheld: too little data" head={["Line", "Stretch", "Time of day", "Why there is no figure"]}>
              {withheld.map((r) => (
                <tr key={`${r.line}-${r.direction_id}-${r.from_stop_id}-${r.to_stop_id}-${r.time_band}`} data-status="withheld">
                  <Td>{lineName(r.line)}</Td>
                  <Td>{stops(r)}</Td>
                  <Td>{bandLabel(r.time_band)}</Td>
                  <Td>Not enough data: {covText(r.coverage_pct, false, "trips")}, {r.n_trips} {r.n_trips === 1 ? "trip" : "trips"} (needs {MIN_TRIPS})</Td>
                </tr>
              ))}
            </Table>
          </div>
        ) : null}
        {source}
      </div>
    </section>
  );
}
