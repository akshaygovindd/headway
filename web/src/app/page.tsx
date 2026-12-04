import Link from "next/link";
import { HOME_TITLE, pageMeta } from "@/lib/site";
import { AccuracyPlot, type AccuracyRowData } from "@/components/home/AccuracyPlot";
import { LineCards, type CardChips } from "@/components/home/LineCards";
import { ClockKey } from "@/components/ClockKey";
import { SourceLine } from "@/components/SourceLine";
import { LinesPill } from "@/components/home/LinesPill";
import { LiveSignals } from "@/components/home/LiveSignals";
import { NetworkInteractive } from "@/components/home/NetworkInteractive";
import { DisruptionBanner, RampLegend, stretchLabel } from "@/components/home/NetworkDiagram";
import { VerdictStrip } from "@/components/home/VerdictStrip";
import { StateKey } from "@/components/home/StateKey";
import { ErrorState } from "@/components/ui";
import { checksSummary } from "@/lib/checks";
import { capturePct } from "@/lib/heartbeat";
import { disruptedStretches, lineDisruptionHeader, markDisrupted, orderedSegments, stateCounts, stretchParts, termini } from "@/lib/network";
import { lineName } from "@/lib/lines";
import { bannerGroups, netSegs, type NetLine } from "@/lib/netview";
import { LINES } from "@/lib/map";
import type { SegmentState } from "@/lib/health";
import { homeData, openIncidentsByLine, segmentsOf, thresholds } from "@/lib/site-data";
import { hhmmET } from "@/lib/time";
import { sourceWindow } from "@/lib/windows";
import { reportableLines } from "@/lib/reportable";
import { verdictOf } from "@/lib/verdict";

export const revalidate = 300;
export const metadata = pageMeta(
  HOME_TITLE,
  "How reliable is the Boston subway over the last 24 hours? Computed by Headway from MBTA's public real-time feeds, with coverage and freshness shown beside every number.",
  "/",
);

export default async function Home() {
  const [d, week] = await Promise.all([homeData(), Promise.all(LINES.map((l) => segmentsOf(l, "last_7d")))]);
  if (!d.lines.ok) {
    return (
      <>
        <h1 className="text-3xl">Boston subway reliability</h1>
        <div className="mt-4"><ErrorState failure={d.lines} /></div>
      </>
    );
  }
  const open = openIncidentsByLine(d.incidents);
  const asOf = d.meta.ok ? d.meta.body.freshness.metrics_as_of : d.lines.body.freshness.metrics_as_of;
  const time = hhmmET(asOf);
  const exportedAt = d.meta.ok ? d.meta.body.freshness.exported_at : d.lines.body.freshness.exported_at;

  const headerOf = (p: (typeof d.perLine)[number]) =>
    lineDisruptionHeader(p.disruptions.ok ? p.disruptions.body.data.rows : null, p.seg.all);
  const chips = (p: (typeof d.perLine)[number]): CardChips => {
    const inc = open?.get(p.line) ?? [];
    const header = headerOf(p);
    return {
      disrupted: inc.length > 0 || p.seg.segs.some((s) => s.row.disrupted) || header != null,
      header,
      // Only a fallback: with alert text available, nothing is inferred.
      skipped: header == null && inc.some((i) => thresholds(i).includes("skipped")),
    };
  };
  // Lines with a reportable figure: the site's own rule for showing a figure (the line cards use it too).
  const reportable = reportableLines(d.perLine.map((p) => ({ line: p.line, kind: p.stat.kind, cell: p.stat.cell })));
  const verdict = verdictOf(d.perLine.map((p) => ({ line: p.line, kind: p.stat.kind, cell: p.stat.cell, label: p.stat.label })));
  // The 7-day figure of a stretch only when the API published the 7-day rows for the line.
  const netLines: NetLine[] = d.perLine.map((p) => {
    const w = week[LINES.indexOf(p.line as (typeof LINES)[number])];
    // Every stretch an active alert covers is outlined, from the alert's own list of affected stations
    // (`/disruptions`), not only the stretches the segment rows flag as disrupted.
    const marked = markDisrupted(p.seg.all, p.disruptions.ok ? p.disruptions.body.data.rows : null);
    const segs = orderedSegments(marked, 0);
    return {
      line: p.line,
      name: lineName(p.line),
      segs: netSegs(segs, w?.result.ok ? w.segs : null),
      termini: termini(segs),
      stretches: disruptedStretches(segs).map((st) => ({ start: st.start, end: st.end, label: stretchLabel(st, segs, headerOf(p)), from: st.from, to: st.to, parts: stretchParts(marked, segs, st) })),
    };
  });
  const accuracy: AccuracyRowData[] = d.perLine.map(({ line, acc }) => {
    const rows = acc.ok ? (acc.body.data.prediction_accuracy?.rows ?? []) : [];
    const cell = (bucket: string) => {
      const r = rows.find((x) => x.horizon_bucket === bucket);
      return r
        ? { value: r.median_abs_error_s, coverage_pct: r.coverage_pct, withheld_reason: r.withheld_reason }
        : { value: null, coverage_pct: null };
    };
    return { line, near: cell("0-5"), far: cell("10-20"), n: rows.find((x) => x.horizon_bucket === "0-5")?.n_observations ?? null };
  });
  const cards = d.perLine.map((p, i) => ({
    stat: p.stat,
    chips: chips(p),
    secondary: { label: "Countdown error, 10\u201320 min", cell: accuracy[i]!.far },
  }));
  const counts = d.perLine.reduce<Record<SegmentState, number>>(
    (acc, p) => {
      const c = stateCounts(p.seg.segs);
      for (const k of Object.keys(acc) as SegmentState[]) acc[k] += c[k];
      return acc;
    },
    { even: 0, some_bunching: 0, bunched_gaps: 0, withheld: 0 },
  );

  return (
    <div className="grid gap-10 max-sm:gap-6">
      <section aria-labelledby="hero-h">
        <h1 id="hero-h" data-testid="hero" className="text-[2rem] font-bold leading-9 sm:text-[2.75rem] sm:leading-[3rem]">
          Boston subway service, measured from public feeds.
        </h1>
        <p className="mt-3 max-w-[45rem] text-base leading-7 text-muted sm:text-lg sm:leading-7" data-testid="subhead">
          Every figure shows how much data it rests on. Below 50%, we withhold it.
        </p>
        {verdict ? (
          <VerdictStrip verdict={verdict}>
            <LinesPill count={reportable.count} total={reportable.total} left={reportable.left.map((l) => l.text)} />
          </VerdictStrip>
        ) : (
          <div className="mt-3"><LinesPill count={reportable.count} total={reportable.total} left={reportable.left.map((l) => l.text)} /></div>
        )}
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-0">
          <Link href="/how-we-measure" className="link-block text-sm font-medium max-sm:min-h-11">How we measure →</Link>
          <span className="text-xs text-muted lg:ml-auto" data-testid="builder">Built by Akshay Govind · data engineering &amp; analytics engineering</span>
        </div>
      </section>

      <section aria-labelledby="network-h">
        <h2 id="network-h" className="text-xl">Spacing along every line</h2>
        <p className="mt-1 text-sm text-muted" data-testid="network-plain">
          Evenly spaced means trains arrive about when the timetable says, with similar gaps between them. Last 24 hours. Each bar is one stretch between two stations, in route order. Bars are equal width — not distance or time.
        </p>
        <div className="mt-3 rounded-xl bg-card p-5 shadow-[0_0_0_1px_var(--hairline)] max-sm:p-4">
          <RampLegend className="mb-3" />
          <DisruptionBanner groups={bannerGroups(netLines)} />
          <NetworkInteractive lines={netLines} dataTime={time} />
          <SourceLine source="Headway API /v1/lines/{line}/segments" window={sourceWindow("last_24h", asOf)} />
        </div>
        <p className="mt-3 max-w-[45rem] text-sm text-muted" data-testid="line-vs-stretch">
          A line&rsquo;s card figure is the share of all its gaps between trains that were evenly spaced (within 0.5 to 1.5 times the scheduled gap). Each stretch is coloured by its own share: 80% or more is evenly spaced, 60 to 79% some bunching, under 60% bunched or gaps. So a line can be partly evenly spaced, with only some of its gaps within the band, while most of its stretches read as some bunching.
        </p>
        <div className="mt-3"><ClockKey dataTo={time} exported={hhmmET(exportedAt)} /></div>
      </section>

      <section id="lines" aria-labelledby="cards-h">
        <h2 id="cards-h" className="text-xl">Line by line</h2>
        <p className="mt-1 text-sm text-muted">Always in the same order. Each card opens the line; the button on it shows how its number was measured.</p>
        <p className="mb-5 mt-1 text-sm text-muted" data-testid="judged-on">Red, Orange and Blue are judged on spacing; Green and Mattapan on on-time arrival.</p>
        <LineCards cards={cards} />
        <details className="mt-6 max-w-3xl text-base" data-testid="how-it-works">
          <summary className="tap cursor-pointer font-semibold">How Headway works</summary>
          <p className="mt-2 text-muted">
            Headway reads the MBTA&apos;s public real-time feeds every minute, rebuilds its numbers hourly (so this page is hours-fresh, not live), and compares where trains actually were with the schedule and with the MBTA&apos;s own predictions. Every number shows how much of the service it could observe, and a number backed by under half of it is withheld rather than guessed. Hours when Headway&apos;s own collection was down are marked and never counted against the trains.{" "}
            <Link href="/how-we-measure">Read the methodology</Link>.
          </p>
        </details>
      </section>


      <LiveSignals
        capture={d.heartbeat.ok ? capturePct(d.heartbeat.body.data.rows) : null}
        checks={checksSummary(d.checks)}
        heartbeat={d.heartbeat.ok ? d.heartbeat.body.data.rows : null}
        counts={counts}
        asOf={asOf}
      />

      <section id="accuracy" aria-labelledby="accuracy-h">
        <h2 id="accuracy-h" className="text-xl">How accurate are the MBTA&rsquo;s predictions?</h2>
        <p className="mb-5 mt-1 text-sm text-muted">Median gap between the countdown and the train that arrived, last 24 hours.</p>
        <div className="rounded-xl bg-card p-6 shadow-[0_0_0_1px_var(--hairline)]"><AccuracyPlot rows={accuracy} /><SourceLine source="Headway API /v1/lines/{line}/accuracy" window={sourceWindow("last_24h", asOf)} /></div>
      </section>

      <section aria-labelledby="more-h">
        <h2 id="more-h" className="text-xl">More from the data</h2>
        <ul className="mt-3 grid gap-3 sm:grid-cols-2">
          <li className="rounded-xl bg-tint p-6"><Link href="/slow-zones" className="font-semibold">Slow zones</Link><p className="mt-1 text-sm text-muted">Stretches where trains took consistently longer than usual, next to the MBTA&apos;s official list.</p></li>
          <li className="rounded-xl bg-tint p-6"><Link href="/accessibility" className="font-semibold">Elevators</Link><p className="mt-1 text-sm text-muted">Elevator and escalator outages the MBTA has announced, and for how long.</p></li>
        </ul>
      </section>

      <section aria-labelledby="key-h">
        <h2 id="key-h" className="text-xl">How to read Headway</h2>
        <div className="mt-3 rounded-xl bg-tint p-6"><StateKey /></div>
      </section>
    </div>
  );
}
