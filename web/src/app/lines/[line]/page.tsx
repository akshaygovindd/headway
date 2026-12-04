import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";
import { ClockKey } from "@/components/ClockKey";
import { CsvButton } from "@/components/CsvButton";
import { SourceLine } from "@/components/SourceLine";
import { LineBadge } from "@/components/LineBadge";
import { HourStrip } from "@/components/line/HourStrip";
import { BudgetForm } from "@/components/line/BudgetForm";
import { TripTimeTable } from "@/components/line/TripTimeTable";
import { KeyNumbers } from "@/components/line/KeyNumbers";
import { MareyChart } from "@/components/line/MareyChart";
import { StationStrip } from "@/components/line/StationStrip";
import { RampLegend } from "@/components/home/NetworkDiagram";
import { CovKey, DisruptionChip, Metric } from "@/components/trust";
import { Card, ErrorState, Table, Td } from "@/components/ui";
import type { ApiResult } from "@/lib/api";
import type { CsvRow, CsvSpec } from "@/lib/csv";
import { headwayCell, lineSections, onTimeCell } from "@/lib/data";
import { getApi } from "@/lib/api";
import { docUrl } from "@/lib/definitions";
import { WindowHash } from "@/components/line/WindowHash";
import { towardName } from "@/lib/direction";
import { lineName, LINE_STYLE } from "@/lib/lines";
import { isHeavyRail, isLine, LINES, shown, trend, type Cell, type Trend } from "@/lib/map";
import { branchSegments, disruptionLabel, lineDisruptionHeader, markDisrupted, orderedSegments, termini } from "@/lib/network";
import { branchPaths, coveredStops, rowsForBranch } from "@/lib/marey";
import { bandLabel, countdownRowsFor, hourState, orderHours, sortBuckets } from "@/lib/linedata";
import { openIncidentsByLine, segmentsOf, thresholds } from "@/lib/site-data";
import { hhmmET, hourLabel } from "@/lib/time";
import { sourceWindow } from "@/lib/windows";
import notes from "@/data/metric-notes.json";
import type {
  AccuracyData,
  BudgetData,
  ActualRow,
  HeadwayRow,
  CoveredRow,
  HealthData,
  DisruptionsData,
  SpacingData,
  TripTimeData,
  IncidentsData,
  MareyData,
  MetaData,
  Section,
} from "@/lib/types";

export const revalidate = 300;

/** Day and week figures closer than this many points read as "steady". */
const TREND_FLAT_BELOW = 1;
// Only the eight known lines exist: anything else is a real 404 without calling the API.
export const dynamicParams = false;

export function generateStaticParams() {
  return LINES.map((line) => ({ line }));
}

export async function generateMetadata({ params }: { params: Promise<{ line: string }> }): Promise<Metadata> {
  const { line } = await params;
  if (!isLine(line)) return { title: "Line" };
  // The page's own name ("Green Line B"), as its h1 says: the raw id read "Green-B line | Headway".
  const name = lineName(line);
  return pageMeta(name, `How reliable the ${name} is right now: headway adherence, on-time share and prediction accuracy, each with its coverage.`, `/lines/${line}`);
}

const cellOf = (row: CoveredRow, value: number | null): Cell => ({
  value,
  coverage_pct: row.coverage_pct,
  withheld_reason: row.withheld_reason,
});

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function TrendText({ t, goodWhenUp, unit, flatBelow }: { t: Trend; goodWhenUp: boolean; unit: [string, string]; flatBelow: number }) {
  if (t.kind === "unavailable") return <span className="text-sm italic text-muted">Data unavailable right now</span>;
  if (t.kind === "withheld") return <span className="text-sm italic text-muted">Trend withheld: one of the two periods has too little data</span>;
  if (t.kind === "flat") return <span>Steady: last 24 hours within {plural(flatBelow, unit[0], unit[1])} of the 7-day figure</span>;
  const better = (t.kind === "up") === goodWhenUp;
  return (
    <span>
      {t.kind === "up" ? "Up" : "Down"} {plural(Math.abs(t.delta), unit[0], unit[1])} against the 7-day figure ({better ? "better" : "worse"})
    </span>
  );
}

function Missing<T>({ r, what, children }: { r: ApiResult<T>; what: string; children: (b: T) => ReactNode }) {
  return r.ok ? <>{children(r.body.data)}</> : <ErrorState failure={r} what={what} />;
}

function Rows<R extends CoveredRow>({ s, children }: { s: Section<R> | undefined; children: (r: R) => ReactNode }) {
  if (!s || s.rows.length === 0) return <p className="text-sm text-muted">No rows for this period.</p>;
  return <>{s.rows.map(children)}</>;
}

/** The rows the cards show, one per displayed number. Section names match the card titles. */
function csvRows(
  line: string,
  s: Awaited<ReturnType<typeof lineSections>>,
  stopIds: Set<string>,
  dayCell: Cell,
  weekCell: Cell,
  segments: CsvRow[],
): CsvRow[] {
  const out: CsvRow[] = [...segments];
  const add = (section: string, metric: string, key: string, cell: Cell, unit: CsvRow["unit"]) =>
    out.push({ labels: { line, section, metric, key }, cell, unit });
  if (s.h24.ok) {
    for (const r of s.h24.body.data.headway_adherence?.rows ?? []) {
      add("Headway adherence", "Within the expected spacing", "", cellOf(r, r.pct_within_band), "pct");
      add("Headway adherence", "Bunched trains", "", cellOf(r, r.pct_bunched), "pct");
      add("Headway adherence", "Gaps", "", cellOf(r, r.pct_gap), "pct");
    }
  }
  if (s.rel24.ok) {
    for (const r of s.rel24.body.data.actual_deviation?.rows ?? []) {
      add("Reliability", "Arrivals on time (last 24 hours)", "", cellOf(r, r.pct_on_time_window), "pct");
      add("Reliability", "Median deviation from the timetable", "", cellOf(r, r.median_deviation_s), "s");
      add("Reliability", "90th percentile deviation", "", cellOf(r, r.p90_deviation_s), "s");
    }
    for (const r of s.rel24.body.data.predicted_deviation?.rows ?? []) {
      add("Reliability", "Median predicted deviation", "", cellOf(r, r.median_predicted_deviation_s), "s");
      add("Reliability", "Median prediction revision", "", cellOf(r, r.median_abs_revision_s), "s");
      add("Reliability", "Skipped stops", "", cellOf(r, r.skipped_share), "share");
    }
  }
  if (s.acc.ok) {
    for (const r of sortBuckets(s.acc.body.data.prediction_accuracy?.rows ?? [])) {
      add("Accuracy of MBTA predictions", "Within 60 s", r.horizon_bucket, cellOf(r, r.pct_within_60s), "pct");
      add("Accuracy of MBTA predictions", "Within 120 s", r.horizon_bucket, cellOf(r, r.pct_within_120s), "pct");
      add("Accuracy of MBTA predictions", "Median error", r.horizon_bucket, cellOf(r, r.median_abs_error_s), "s");
    }
  }
  if (s.cd.ok) {
    for (const r of countdownRowsFor(s.cd.body.data.countdown_accuracy?.rows ?? [], line, stopIds)) {
      const key = `${r.station_name} @ ${r.countdown_min} min`;
      add("Countdown accuracy", "Within 60 s", key, cellOf(r, r.pct_within_60s), "pct");
      add("Countdown accuracy", "Within 120 s", key, cellOf(r, r.pct_within_120s), "pct");
    }
  }
  add("Trend", "Last 24 hours", "", dayCell, "pct");
  add("Trend", "Last 7 days", "", weekCell, "pct");
  return out;
}

export default async function LinePage({ params }: { params: Promise<{ line: string }> }) {
  const { line } = await params;
  if (!isLine(line)) notFound();
  const heavy = isHeavyRail(line);
  const [sections, seg24, seg7, marey, marey1, spacing, trip24, trip7, budget, disruptions, incidents, acc7, health, meta] = await Promise.all([
    lineSections(line),
    segmentsOf(line, "last_24h"),
    segmentsOf(line, "last_7d"),
    getApi<MareyData>(`/lines/${line}/marey?direction=0`),
    getApi<MareyData>(`/lines/${line}/marey?direction=1`),
    getApi<SpacingData>(`/lines/${line}/spacing-by-hour`),
    getApi<TripTimeData>(`/lines/${line}/trip-time?window=last_24h`),
    getApi<TripTimeData>(`/lines/${line}/trip-time?window=last_7d`),
    getApi<BudgetData>(`/lines/${line}/trip-time-budget`),
    getApi<DisruptionsData>(`/lines/${line}/disruptions`),
    getApi<IncidentsData>("/incidents"),
    getApi<AccuracyData>(`/lines/${line}/accuracy?window=last_7d`),
    getApi<HealthData>("/pipeline/health?days=7"),
    getApi<MetaData>("/meta"),
  ]);
  const { h24, h7, rel24, rel7, acc, cd } = sections;
  const fresh = [h24, rel24, acc].find((r) => r.ok);
  const style = LINE_STYLE[line];
  const ends = termini(seg24.segs);
  const asOfIso = meta.ok ? meta.body.freshness.metrics_as_of : null;
  const asOf = hhmmET(asOfIso);
  const daysAvailable = health.ok ? health.body.data.daily.length : null;
  const open = openIncidentsByLine(incidents)?.get(line) ?? [];
  const header = lineDisruptionHeader(disruptions.ok ? disruptions.body.data.rows : null, seg24.all);
  const disrupted = open.length > 0 || header != null || seg24.segs.some((x) => x.row.disrupted);
  const chipLabel = disruptionLabel(header, header == null && open.some((i) => thresholds(i).includes("skipped")));
  const stopIds = new Set(seg24.all.flatMap((r) => [r.from_stop_id, r.to_stop_id]));
  const leftOutOf = (s: typeof seg24) => (s.result.ok ? s.all.reduce((n, r) => n + (r.n_excluded_outage ?? 0), 0) : null);
  const note = (notes as Record<string, { text: string; href: string }>)[line];

  const accRow = (r: typeof acc) => (r.ok ? r.body.data.prediction_accuracy?.rows.find((x) => x.horizon_bucket === "0-5") : undefined);
  const hRow = (r: typeof h24): HeadwayRow | undefined => (r.ok ? r.body.data.headway_adherence?.rows[0] : undefined);
  const aRow = (r: typeof rel24): ActualRow | undefined => (r.ok ? r.body.data.actual_deviation?.rows[0] : undefined);

  const reliabilityCard = (
    <Card key="reliability" title="Reliability" definition="7-actual-schedule-deviation-release-2">
      <Missing r={rel24} what="Reliability">
        {(d) => (
          <div className="grid gap-4 sm:grid-cols-2">
            <Rows s={d.actual_deviation}>
              {(r) => (
                <dl key="a" className="grid gap-3">
                  <div><dt className="text-sm text-muted">Arrivals on time (last 24 hours)</dt><dd><Metric long cell={cellOf(r, r.pct_on_time_window)} unit="pct" info={{ k: "on_time", line, n: r.n_observations, window: "last_24h" }} /></dd></div>
                  <div><dt className="text-sm text-muted">Median deviation from the timetable</dt><dd><Metric long cell={cellOf(r, r.median_deviation_s)} unit="s" info={{ k: "deviation", line, n: r.n_observations, window: "last_24h" }} /></dd></div>
                  <div><dt className="text-sm text-muted">90th percentile deviation</dt><dd><Metric long cell={cellOf(r, r.p90_deviation_s)} unit="s" info={{ k: "deviation", line, n: r.n_observations, window: "last_24h", label: "90th percentile deviation" }} /></dd></div>
                </dl>
              )}
            </Rows>
            <Rows s={d.predicted_deviation}>
              {(r) => (
                <dl key="p" className="grid gap-3">
                  <div><dt className="text-sm text-muted">Median predicted deviation</dt><dd><Metric long cell={cellOf(r, r.median_predicted_deviation_s)} unit="s" info={{ k: "predicted", line, n: r.n_observations, window: "last_24h" }} /></dd></div>
                  <div><dt className="text-sm text-muted">Median prediction revision</dt><dd><Metric long cell={cellOf(r, r.median_abs_revision_s)} unit="s" info={{ k: "predicted", line, n: r.n_observations, window: "last_24h", label: "Prediction revision" }} /></dd></div>
                  <div><dt className="text-sm text-muted">Skipped stops</dt><dd><Metric long cell={cellOf(r, r.skipped_share)} unit="share" info={{ k: "predicted", line, n: r.n_observations, window: "last_24h", label: "Skipped stops" }} /></dd></div>
                </dl>
              )}
            </Rows>
          </div>
        )}
      </Missing>
    </Card>
  );

  const accuracyCard = (
    <Card key="accuracy" title="Accuracy of MBTA predictions" definition="release-2-metrics-shared-rules">
      <Missing r={acc} what="Prediction accuracy">
        {(d) => (
          <Table caption={`Prediction accuracy by horizon, ${lineName(line)}`} head={["Minutes ahead", "Within 60 s", "Within 120 s", "Median error"]}>
            {sortBuckets(d.prediction_accuracy?.rows ?? []).map((r) => (
              <tr key={r.horizon_bucket}>
                <Td>{r.horizon_bucket}</Td>
                <Td><Metric cell={cellOf(r, r.pct_within_60s)} unit="pct" info={{ k: "accuracy", line, n: r.n_observations, window: "last_24h", label: `Within 60 s, ${r.horizon_bucket} min ahead` }} /></Td>
                <Td><Metric cell={cellOf(r, r.pct_within_120s)} unit="pct" info={{ k: "accuracy", line, n: r.n_observations, window: "last_24h", label: `Within 120 s, ${r.horizon_bucket} min ahead` }} /></Td>
                <Td><Metric cell={cellOf(r, r.median_abs_error_s)} unit="s20" info={{ k: "accuracy", line, n: r.n_observations, window: "last_24h", label: `Median error, ${r.horizon_bucket} min ahead` }} /></Td>
              </tr>
            ))}
          </Table>
        )}
      </Missing>
      <SourceLine source={`Headway API /v1/lines/${line}/accuracy`} window={sourceWindow("last_24h", asOfIso)} />
    </Card>
  );

  const countdownCard = (
    <Card key="countdown" title="Countdown accuracy" definition="10-countdown-accuracy-release-2">
      <Missing r={cd} what="Countdown accuracy">
        {(d) => (
          <Table caption={`Countdown accuracy by station, ${lineName(line)}`} head={["Station", "Countdown", "Within 60 s", "Within 120 s"]}>
            {countdownRowsFor(d.countdown_accuracy?.rows ?? [], line, stopIds).map((r) => (
              <tr key={`${r.station_id}-${r.countdown_min}`}>
                <Td>{r.station_name}</Td>
                <Td>{r.countdown_min} min</Td>
                <Td><Metric cell={cellOf(r, r.pct_within_60s)} unit="pct" info={{ k: "countdown", line, n: r.n_observations, window: "last_24h", label: `Within 60 s at ${r.station_name}` }} /></Td>
                <Td><Metric cell={cellOf(r, r.pct_within_120s)} unit="pct" info={{ k: "countdown", line, n: r.n_observations, window: "last_24h", label: `Within 120 s at ${r.station_name}` }} /></Td>
              </tr>
            ))}
          </Table>
        )}
      </Missing>
      <SourceLine source={`Headway API /v1/lines/${line}/countdown`} window={sourceWindow("last_24h", asOfIso)} />
    </Card>
  );

  const dayCell = heavy
    ? headwayCell(h24.ok ? h24.body.data.headway_adherence?.rows[0] : undefined)
    : onTimeCell(rel24.ok ? rel24.body.data.actual_deviation?.rows[0] : undefined);
  const weekCell = heavy
    ? headwayCell(h7.ok ? h7.body.data.headway_adherence?.rows[0] : undefined)
    : onTimeCell(rel7.ok ? rel7.body.data.actual_deviation?.rows[0] : undefined);

  const segCsv: CsvRow[] = [
    ...seg24.segs.map((x) => ({ w: "last 24 hours", x })),
    ...seg7.segs.map((x) => ({ w: "last 7 days", x })),
  ].map(({ w, x }) => ({
    labels: { line, section: "Segment health", metric: `Within the band, ${w}`, key: `${x.row.from_stop_name} to ${x.row.to_stop_name}` },
    cell: { value: x.row.pct_within_band, coverage_pct: x.row.coverage_pct, withheld_reason: x.row.withheld_reason },
    unit: "pct" as const,
  }));
  const tripCsv: CsvRow[] = [
    ...(trip24.ok ? trip24.body.data.rows.map((r) => ({ w: "last 24 hours", r })) : []),
    ...(trip7.ok ? trip7.body.data.rows.map((r) => ({ w: "last 7 days", r })) : []),
  ]
    .flatMap(({ w, r }) => {
      const key = `Toward ${ends?.[r.direction_id === 0 ? 1 : 0] ?? "the end of the line"}, ${bandLabel(r.time_band)}`;
      // A band with no trips is still a row, with its reason: an empty cell never means "forgotten".
      const noTrips = r.status === "no_trips";
      const cell = (v: number | null) => ({
        value: noTrips ? null : v,
        coverage_pct: r.coverage_pct,
        withheld_reason: noTrips ? (r.no_trips_reason ?? "no trips measured in this band") : r.withheld_reason,
      });
      return ([["Median vs plan", r.median_ett_s], ["90th percentile vs plan", r.p90_ett_s], ["Planned run", r.median_scheduled_s], ["Actual run", r.median_actual_s]] as const).map(
        ([m, v]) => ({ labels: { line, section: "Trip time against the plan", metric: `${m}, ${w}`, key }, cell: cell(v), unit: "s" as const }),
      );
    });
  const spacingCsv: CsvRow[] = spacing.ok
    ? orderHours(spacing.body.data.hours).map((h) => {
        const st = hourState(h);
        const open = meta.ok && Date.parse(h.hour_start) >= Date.parse(meta.body.freshness.metrics_as_of ?? "");
        const reason =
          open ? "this hour is not finished yet, nothing is measured for it"
          : st === "outage" ? "our data gap: capture was down, hour left out of every number"
          : st === "no_headways" ? "no valid headways measured in this hour"
          : h.withheld_reason;
        return {
          labels: { line, section: "Spacing by hour", metric: "Within the expected spacing", key: `${h.service_date} ${hourLabel(h.hour_local)}` },
          cell: { value: st === "outage" || st === "no_headways" ? null : h.pct_within_band, coverage_pct: h.coverage_pct, withheld_reason: reason },
          unit: "pct" as const,
        };
      })
    : [];
  const csv: CsvSpec = {
    labelColumns: ["line", "section", "metric", "key"],
    rows: csvRows(line, sections, stopIds, dayCell, weekCell, [...segCsv, ...spacingCsv, ...tripCsv]),
    definition: "8-headway-adherence-release-2",
    freshness: fresh?.ok ? fresh.body.freshness.exported_at : null,
  };

  const mareyRows = marey.ok ? marey.body.data.rows : [];
  const mareyAll = mareyRows.filter((r) => r.direction_id === 0);
  const mareyBack = marey1.ok ? marey1.body.data.rows.filter((r) => r.direction_id === 1) : [];
  const branches = branchPaths(seg24.all, 0);
  const covered = coveredStops(disruptions.ok ? disruptions.body.data.rows : null, seg24.all, 0);
  const coveredBack = coveredStops(disruptions.ok ? disruptions.body.data.rows : null, seg24.all, 1);
  // A withheld line (under 50% coverage) shows its chart as observations only.
  const scored = shown(dayCell).kind !== "withheld";
  // The title names the end of the line the trains run to (the path's last stop), never the last stop that
  // happened to have an arrival in the hour. The other direction runs the same paths backwards.
  const mareyViews = (dir: 0 | 1) => {
    const rowsOf = dir === 0 ? mareyAll : mareyBack;
    const paths = dir === 0 ? branches : branches.map((b) => ({ ...b, stops: [...b.stops].reverse() }));
    return (paths.length > 1 ? paths : [null]).map((b) => {
      const rows = b ? rowsForBranch(rowsOf, b, paths) : rowsOf;
      const stops = b?.stops ?? paths[0]?.stops;
      const toward = stops?.[stops.length - 1]?.name ?? towardName(line, dir) ?? "the end of the line";
      return { label: b?.label ?? null, rows, path: stops, toward };
    });
  };
  const viewsOut = mareyViews(0);
  const viewsBack = mareyViews(1);
  const hourStart = marey.ok ? marey.body.data.hour_start : null;
  const marey_source = hourStart ? { line, window: sourceWindow("last_1h", new Date(Date.parse(hourStart) + 3600000).toISOString()) } : undefined;
  const hourText = hourStart ? `${hhmmET(hourStart)}\u2013${hhmmET(new Date(Date.parse(hourStart) + 3600000).toISOString())} ET` : "";

  // One strip per branch (a plain line has one): a branch's strip holds only the stretches between
  // its own consecutive stations, so "Ashmont" never opens with the Braintree stretch.
  const strips = (label: string, segs: typeof seg24) => {
    const paths = branchSegments(segs.all, 0);
    return paths.map((p) => (
      <div key={p.label ?? "all"} className="mb-4 last:mb-0" data-testid="strip-branch">
        {p.label ? <p className="mb-2 text-sm font-semibold">{p.label} branch</p> : null}
        <StationStrip segs={p.segs} label={`${lineName(line)}${p.label ? `, ${p.label} branch,` : ""} stations, ${label}, coloured by spacing`} />
      </div>
    ));
  };

  // One-line summaries for the closed sections, counted from what was loaded for them.
  // The 24-hour strip outlines every stretch an active alert covers (its own list of affected stations), not only the flagged ones.
  const alertRows = disruptions.ok ? disruptions.body.data.rows : null;
  const seg24Marked = (() => {
    const all = markDisrupted(seg24.all, alertRows);
    return { ...seg24, all, segs: orderedSegments(all, 0) };
  })();
  const nSeg = seg24.segs.length;
  const nEven = seg24.segs.filter((x) => x.state === "even").length;
  const nWithheldSeg = seg24.segs.filter((x) => x.state === "withheld").length;
  const stripSummary = nSeg ? `${plural(nSeg, "stretch", "stretches")}: ${nEven} evenly spaced, ${nWithheldSeg} with not enough data (last 24 hours).` : "Stretch-by-stretch spacing is not in the current export.";
  const nHours = spacing.ok ? spacing.body.data.hours.length : 0;
  const hoursSummary = nHours ? `${plural(nHours, "hour", "hours")} of service day ${spacing.ok ? spacing.body.data.service_date : ""}, both directions.` : "No hourly spacing rows for this service day.";
  const tripRows = trip24.ok ? trip24.body.data.rows : [];
  const tripSummary = tripRows.length ? `${plural(tripRows.length, "time band", "time bands")}, planned against actual running time (last 24 hours).` : "No scheduled trips in this window.";
  const accBuckets = acc.ok ? (acc.body.data.prediction_accuracy?.rows.length ?? 0) : 0;
  const predSummary = `Reliability against the timetable, and the MBTA's prediction accuracy at ${plural(accBuckets, "horizon", "horizons")}.`;
  const cdRows = cd.ok ? countdownRowsFor(cd.body.data.countdown_accuracy?.rows ?? [], line, stopIds).length : 0;
  const countdownSummary = cdRows ? `${plural(cdRows, "station and countdown row", "station and countdown rows")} for this line.` : "No countdown rows for this line.";

  return (
    <div className="win-root grid gap-10 sm:gap-16">
      <header className="rounded-xl bg-card p-6 shadow-[0_0_0_1px_var(--hairline)]" style={{ borderBottom: `6px solid ${style?.fill ?? "#10141A"}` }} data-testid="banner">
        <div className="flex flex-wrap items-center gap-4">
          <LineBadge line={line} size={44} />
          <div>
            <h1 className="text-[2rem] font-bold leading-9 sm:text-[2.75rem] sm:leading-[3rem]">{lineName(line)}</h1>
            <p className="mt-1 text-sm text-muted">
              {ends ? `${ends[0]} to ${ends[1]}` : heavy ? "Heavy rail" : "Light rail"}
              {asOf ? <> · data to <span className="mono">{asOf} ET</span></> : null}
            </p>
          </div>
          <fieldset className="ml-auto flex gap-1" data-testid="window-toggle">
            <legend className="sr-only">Time window</legend>
            <input type="radio" name="win" id="win-24" defaultChecked className="peer/a sr-only" />
            <label htmlFor="win-24" className="inline-flex min-h-11 cursor-pointer items-center rounded-l border border-fg px-4 text-sm font-semibold peer-checked/a:bg-fg peer-checked/a:text-white peer-focus-visible/a:outline peer-focus-visible/a:outline-[3px] peer-focus-visible/a:outline-offset-2 peer-focus-visible/a:outline-accent">24 hours</label>
            <input type="radio" name="win" id="win-7" className="peer/b sr-only" />
            <label htmlFor="win-7" className="inline-flex min-h-11 cursor-pointer items-center rounded-r border border-fg px-4 text-sm font-semibold peer-checked/b:bg-fg peer-checked/b:text-white peer-focus-visible/b:outline peer-focus-visible/b:outline-[3px] peer-focus-visible/b:outline-offset-2 peer-focus-visible/b:outline-accent">
              7 days{daysAvailable != null && daysAvailable < 7 ? ` (${daysAvailable} so far)` : ""}
            </label>
          </fieldset>
          <WindowHash />
        </div>
        {disrupted ? <p className="mt-4"><DisruptionChip open label={chipLabel.text} /></p> : null}
      </header>

      <section aria-labelledby="key-h">
        <h2 id="key-h" className="mb-1 text-xl">Key numbers</h2>
        <p className="mb-1 text-sm text-muted">{heavy ? "On this line trains come often, so what matters most is the gap between one train and the next (the \u201cheadway\u201d): spacing comes first." : "On this line (light rail) the share of trains arriving on time against the timetable comes first."} Press a number to see how it was measured.</p>
        <div className="mb-4"><ClockKey dataTo={asOf ?? null} exported={meta.ok ? hhmmET(meta.body.freshness.exported_at) : null} /></div>
        <div className="win-24"><KeyNumbers line={line} heavy={heavy} window="last_24h" h={hRow(h24)} a={aRow(rel24)} acc={accRow(acc)} leftOut={leftOutOf(seg24)} /></div>
        <div className="win-7"><KeyNumbers line={line} heavy={heavy} window="last_7d" h={hRow(h7)} a={aRow(rel7)} acc={accRow(acc7)} leftOut={leftOutOf(seg7)} /></div>
        <div className="mt-4 rounded-xl bg-tint p-4" data-testid="trend">
          <p className="mb-2 text-sm font-semibold">Trend: last 24 hours against 7 days</p>
          <div className="grid items-start gap-3 sm:grid-cols-3">
            <div><p className="text-sm text-muted">Last 24 hours</p><Metric long cell={dayCell} unit="pct" info={{ k: heavy ? "within_band" : "on_time", line, window: "last_24h" }} /></div>
            <div><p className="text-sm text-muted">Last 7 days</p><Metric long cell={weekCell} unit="pct" info={{ k: heavy ? "within_band" : "on_time", line, window: "last_7d" }} /></div>
            <p aria-live="polite" className="text-sm"><TrendText t={trend(dayCell, weekCell, TREND_FLAT_BELOW)} goodWhenUp unit={["point", "points"]} flatBelow={TREND_FLAT_BELOW} /></p>
          </div>
        </div>
        {note ? (
          <p className="mt-4 rounded-xl bg-tint p-4 text-sm" data-testid="line-note">
            {note.text} <a href={docUrl(note.href)}>See the measurement</a>
          </p>
        ) : null}
      </section>

      <section aria-labelledby="marey-h">
        <h2 id="marey-h" className="mb-1 text-xl">Trains over the last hour</h2>
        <p className="mb-4 text-sm text-muted">Each line is one train, time running across; the steeper the line, the faster the train. Press Tab to scroll the chart, or open the table under it. One direction is shown; the other is under it.</p>
        <div className="rounded-xl bg-card p-6 shadow-[0_0_0_1px_var(--hairline)]">
          {marey.ok && mareyAll.length && hourStart ? (
            <>
              {viewsOut.map((v) => (
                <div key={v.label ?? "all"} className="mb-8 last:mb-0" data-testid="marey-branch">
                  <p className="mb-3 text-sm text-muted">
                    {v.label ? <strong className="text-fg">{v.label} branch. </strong> : null}
                    Trains toward {v.toward}, {hourText}.
                  </p>
                  <MareyChart rows={v.rows} hourStart={hourStart} toward={v.toward} path={v.path} covered={covered} scored={scored} source={marey_source} />
                </div>
              ))}
              {mareyBack.length ? (
                <details className="mt-8 rounded-lg bg-tint p-4" data-testid="marey-other-direction">
                  <summary className="tap cursor-pointer font-semibold">Trains the other way, toward {viewsBack[0]?.toward}</summary>
                  <div className="mt-4">
                    {viewsBack.map((v) => (
                      <div key={v.label ?? "all"} className="mb-8 last:mb-0" data-testid="marey-branch">
                        <p className="mb-3 text-sm text-muted">
                          {v.label ? <strong className="text-fg">{v.label} branch. </strong> : null}
                          Trains toward {v.toward}, {hourText}.
                        </p>
                        <MareyChart rows={v.rows} hourStart={hourStart} toward={v.toward} path={v.path} covered={coveredBack} scored={scored} source={marey_source} />
                      </div>
                    ))}
                  </div>
                </details>
              ) : null}
            </>
          ) : marey.ok ? (
            <p className="text-sm text-muted">No arrivals were reconstructed for the last complete hour.</p>
          ) : (
            <ErrorState failure={marey} what="The last-hour chart" />
          )}
        </div>
      </section>

      <div className="grid gap-4" data-testid="more-detail">
        <Disclosure id="strip" title="Station by station" summary={stripSummary}>
          <div className="win-24">{strips("last 24 hours", seg24Marked)}<SourceLine source={`Headway API /v1/lines/${line}/segments`} window={sourceWindow("last_24h", asOfIso)} /></div>
          <div className="win-7">{strips("last 7 days", seg7)}<SourceLine source={`Headway API /v1/lines/${line}/segments`} window={sourceWindow("last_7d", asOfIso)} /></div>
          <RampLegend />
        </Disclosure>

        <Disclosure id="hours" title="Spacing by hour" summary={hoursSummary}>
          {spacing.ok ? (
            spacing.body.data.hours.length ? (
              <>
                <p className="mb-3 text-sm text-muted">Service day {spacing.body.data.service_date}, 05:00 to 01:00 Eastern, both directions combined.</p>
                <HourStrip hours={spacing.body.data.hours} date={spacing.body.data.service_date ?? undefined} asOf={meta.ok ? meta.body.freshness.metrics_as_of : null} />
                <SourceLine source={`Headway API /v1/lines/${line}/spacing-by-hour`} window={`service day ${spacing.body.data.service_date ?? "unknown"}, 05:00 to 01:00 ET`} />
              </>
            ) : (
              <p className="text-sm text-muted">No hourly spacing rows for this service day.</p>
            )
          ) : (
            <ErrorState failure={spacing} what="Spacing by hour" />
          )}
        </Disclosure>

        <Disclosure cov id="trip" title="Trip time against the plan" summary={tripSummary}>
          {[
            ["win-24", "last_24h", "last 24 hours", trip24],
            ["win-7", "last_7d", "last 7 days", trip7],
          ].map(([cls, win, label, r]) => {
            const res = r as typeof trip24;
            return (
              <div key={win as string} className={cls as string}>
                {res.ok ? (
                  res.body.data.rows.length ? (
                    <>
                      <TripTimeTable line={line} rows={res.body.data.rows} window={win as string} towards={[ends?.[0] ?? "the start of the line", ends?.[1] ?? "the end of the line"]} caption={`Trip time against the timetable, ${lineName(line)}, ${label as string}`} />
                      <SourceLine source={`Headway API /v1/lines/${line}/trip-time`} window={sourceWindow(win as string, asOfIso)} />
                    </>
                  ) : (
                    <p className="text-sm text-muted">No scheduled trips in this window.</p>
                  )
                ) : (
                  <ErrorState failure={res} what="Trip time" />
                )}
              </div>
            );
          })}
          <p className="mt-2 text-sm text-muted">Median and 90th percentile are actual running time minus the planned running time of the same trips (positive is slower). An adapted approximation, not an official measure.</p>
        </Disclosure>

        <Disclosure cov id="predictions" title="Predictions" summary={predSummary}>
          <div className="grid gap-4">{[reliabilityCard, accuracyCard]}</div>
        </Disclosure>

        <Disclosure cov id="countdown" title="Countdown table" summary={countdownSummary}>
          {countdownCard}
        </Disclosure>

        <Disclosure cov id="budget" open title="How much time should I budget?" summary="Pick two stations: the usual trip time and how long to leave to be on time 95% of the time.">
          {budget.ok ? (
            <>
              <p className="mb-3 text-sm text-muted">Pick two stations to see the usual travel time and how long to leave to arrive on time 95% of the time, from real trips on this line.</p>
              <BudgetForm line={line} stations={budget.body.data.stations ?? []} />
            </>
          ) : (
            <ErrorState failure={budget} what="Trip-time budget" />
          )}
        </Disclosure>
      </div>

      <div data-testid="downloads">
        <CsvButton spec={csv} filename={`headway-${line}.csv`} />
      </div>
    </div>
  );
}

/** A collapsed section: the heading is the summary, so the page opens on the numbers and the chart. */
function Disclosure({ id, title, summary, children, cov = false, open = false }: { id: string; title: string; /** One line on what is inside, shown while closed. */ summary: string; children: ReactNode; cov?: boolean; open?: boolean }) {
  return (
    <details className="group rounded-xl bg-tint" data-testid={`detail-${id}`} open={open || undefined}>
      <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-4 p-6 [&::-webkit-details-marker]:hidden">
        <span className="min-w-0">
          <h2 id={`${id}-h`} className="text-lg">{title}</h2>
          <span className="mt-0.5 block text-sm font-normal text-muted" data-testid="detail-summary">{summary}</span>
        </span>
        <span aria-hidden="true" className="text-xl leading-none transition-transform group-open:rotate-45">+</span>
      </summary>
      <div className="px-6 pb-6">
        {children}
        {cov ? <CovKey /> : null}
      </div>
    </details>
  );
}
