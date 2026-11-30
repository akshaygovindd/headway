import Link from "next/link";
import { HOME_TITLE, pageMeta } from "@/lib/site";
import { AccuracyPlot, type AccuracyRowData } from "@/components/home/AccuracyPlot";
import { LineCards, type CardChips } from "@/components/home/LineCards";
import { NetworkDiagram, RampLegend } from "@/components/home/NetworkDiagram";
import { StateKey } from "@/components/home/StateKey";
import { TrustStrip } from "@/components/home/TrustStrip";
import { ErrorState } from "@/components/ui";
import { checksSummary } from "@/lib/checks";
import { capturePct } from "@/lib/heartbeat";
import { lineDisruptionHeader } from "@/lib/network";
import { heroRuns, heroSentence } from "@/lib/hero";
import { REPO_URL, shown } from "@/lib/map";
import { homeData, openIncidentsByLine, thresholds, withheldWhy } from "@/lib/site-data";
import { hhmmET } from "@/lib/time";

export const revalidate = 300;
export const metadata = pageMeta(
  HOME_TITLE,
  "How reliable is the Boston subway over the last 24 hours? Computed by Headway from MBTA's public real-time feeds, with coverage and freshness shown beside every number.",
  "/",
);

export default async function Home() {
  const d = await homeData();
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
  const cards = d.perLine.map((p) => ({ stat: p.stat, chips: chips(p) }));
  const hero = heroSentence(
    d.perLine.map(({ stat }, i) => {
      const s = shown(stat.cell);
      const why = s.kind === "value" ? null : withheldWhy(stat.cell, cards[i]?.chips.disrupted ?? false);
      return {
        line: stat.line,
        kind: stat.kind,
        value: s.kind === "value" ? s.value : null,
        reason: why?.text ?? null,
        // An API error is missing data even when the cell is empty.
        state: stat.ok ? why?.state : ("unavailable" as const),
      };
    }),
  );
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
  const covs = d.lines.body.data.map((l) => l.coverage_pct_last_24h).filter((c): c is number => c != null);
  const measured = covs.length ? covs.reduce((a, b) => a + b, 0) / covs.length : null;

  return (
    <>
      <p className="text-sm font-semibold uppercase tracking-wide text-muted" data-testid="eyebrow">
        Boston subway · last 24 hours{time ? ` · as of ${time} ET` : ""}
      </p>
      <h1 className="hero mt-2 text-2xl leading-snug sm:text-3xl" data-testid="hero">
        {heroRuns(hero).map((r, i) => (r.bold ? <strong key={i} className="font-bold">{r.text}</strong> : <span key={i}>{r.text}</span>))}
      </h1>

      <p className="mt-3 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm text-muted" data-testid="builder">
        <span>Built by Akshay Govind · data engineering &amp; analytics engineering</span>
        <span className="flex flex-wrap gap-x-4">
          <Link href="/data" className="tap">Explore the data</Link>
          <Link href="/how-we-measure" className="tap">How it&apos;s built</Link>
          <a href={REPO_URL} className="tap">GitHub</a>
        </span>
      </p>

      <p className="mt-4 max-w-3xl text-base text-muted" data-testid="how-it-works">
        <strong className="font-semibold text-fg">How Headway works.</strong> Headway reads the MBTA&apos;s public real-time feeds every minute and compares where trains actually were with the schedule and with the MBTA&apos;s own predictions. Every number shows how much of the service it could observe, and a number backed by under half of it is withheld rather than guessed. Hours when Headway&apos;s own collection was down are marked and never counted against the trains.{" "}
        <Link href="/how-we-measure">Read the methodology</Link>.
      </p>

      <section className="mt-8" aria-labelledby="network-h">
        <h2 id="network-h" className="text-xl">Spacing along every line</h2>
        <p className="mb-3 mt-1 text-sm text-muted">Each bar is the stretch between two stations, over the last 24 hours.</p>
        <div className="rounded-lg border border-line bg-card p-4">
          <NetworkDiagram rows={d.perLine.map((p) => ({ line: p.line, segs: p.seg.segs, header: headerOf(p) }))} />
          <RampLegend />
        </div>
      </section>

      <div className="mt-8">
        <TrustStrip
          asOf={asOf}
          capture={d.heartbeat.ok ? capturePct(d.heartbeat.body.data.rows) : null}
          measured={measured}
          checks={checksSummary(d.checks)}
          heartbeat={d.heartbeat.ok ? d.heartbeat.body.data.rows : null}
        />
      </div>

      <section className="mt-8" aria-labelledby="cards-h">
        <h2 id="cards-h" className="text-xl">Line by line</h2>
        <p className="mb-3 mt-1 text-sm text-muted">Always in the same order. Press any number to see how it was measured.</p>
        <LineCards cards={cards} />
      </section>

      <section className="mt-8" id="accuracy" aria-labelledby="accuracy-h">
        <h2 id="accuracy-h" className="text-xl">How accurate are the MBTA&rsquo;s predictions?</h2>
        <p className="mb-3 mt-1 text-sm text-muted">Median gap between the countdown and the train that arrived, last 24 hours.</p>
        <div className="rounded-lg border border-line bg-card p-4"><AccuracyPlot rows={accuracy} /></div>
      </section>

      <section className="mt-8" aria-labelledby="key-h">
        <h2 id="key-h" className="text-xl">How to read Headway</h2>
        <div className="mt-3 rounded-lg border border-line bg-card p-4"><StateKey /></div>
      </section>
    </>
  );
}
