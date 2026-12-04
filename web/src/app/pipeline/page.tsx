import { docUrl } from "@/lib/definitions";
import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { SourceLine } from "@/components/SourceLine";
import { Card, ErrorState, PageHeader, Table, Td } from "@/components/ui";
import { getApi } from "@/lib/api";
import { sloTitle } from "@/lib/definitions";
import { formatNumber } from "@/lib/map";
import { OwnMetric } from "@/components/trust";
import { DayStrip } from "@/components/pipeline/DayStrip";
import { StatusPill } from "@/components/pipeline/StatusPill";
import { TransformMiss } from "@/components/pipeline/TransformMiss";
import { checksSummary } from "@/lib/checks";
import { capturePct } from "@/lib/heartbeat";
import { DAY_CHECKS, quarantineReasons } from "@/lib/health-days";
import { sloStatus, statusCounts } from "@/lib/slo-status";
import { daysSpanText, sourceWindow, windowLabel, windowPhrase } from "@/lib/windows";
import type { ChecksData, HealthData, HeartbeatData, SloData } from "@/lib/types";

/** The GitHub anchor of the heading "Arrival coverage against the 80 % target, 22 Nov to 1 Dec 2026 (measured 2 Dec)" in docs/MEASUREMENTS.md (test/pipeline-links.test.ts holds it against the file). */
const COVERAGE_ANALYSIS_ANCHOR = "arrival-coverage-against-the-80--target-22-nov-to-1-dec-2026-measured-2-dec";

export const revalidate = 300;
export const metadata: Metadata = pageMeta("Pipeline health and SLOs", "How the Headway data pipeline is doing: runs, data quality and service-level objectives.", "/pipeline");

function Summary({ label, children, note, testid }: { label: string; children: React.ReactNode; note?: React.ReactNode; testid?: string }) {
  return (
    <div className="rounded-xl bg-card p-4 shadow-[0_0_0_1px_var(--hairline)]" data-testid={testid ?? "summary-card"}>
      <p className="label-caps">{label}</p>
      <div className="num mt-1 text-3xl font-bold leading-9">{children}</div>
      {note ? <p className="mt-1 text-sm text-muted">{note}</p> : null}
    </div>
  );
}

export default async function PipelinePage() {
  const [health, slo, heartbeat, checks] = await Promise.all([
    getApi<HealthData>("/pipeline/health?days=7"),
    getApi<SloData>("/slo"),
    getApi<HeartbeatData>("/pipeline/heartbeat?hours=24"),
    getApi<ChecksData>("/pipeline/checks?hours=24"),
  ]);
  // The same figure, from the same function, as the "Captures" number on the home page.
  // The 30-day transform-success objective, when it is judged and missed: the note below says which slots and when it recovers.
  const miss = slo.ok ? slo.body.data.slos.find((s) => s.slo_name === "transform_success" && s.window === "last_30d" && s.counts_toward_slo && !s.met) : undefined;
  const asOf = slo.ok ? (slo.body.freshness.data_as_of ?? slo.body.provenance.data_as_of ?? slo.body.freshness.metrics_as_of) : null;
  const capture = heartbeat.ok ? capturePct(heartbeat.body.data.rows) : null;
  const counts = slo.ok ? statusCounts(slo.body.data.slos) : null;
  const judged = counts ? counts.met + counts.not_met : 0;
  const checkSum = checksSummary(checks);
  const days = health.ok ? health.body.data.daily : [];
  const dayWindow = daysSpanText(days[0]?.date, days[days.length - 1]?.date) ?? "last 7 days";
  const sloDays = slo.ok ? Math.max(0, ...slo.body.data.slos.filter((s) => s.window === "last_30d").map((s) => s.days_covered)) : null;
  const quarantined = days.reduce((n, d) => n + d.quarantined_records, 0);
  return (
    <>
      <PageHeader
        title="Pipeline health and SLOs"
        intro="How Headway's own data collection is doing. These figures count Headway's runs and events, not train observations, so each shows the days or events it is based on instead of a coverage badge."
      />
      <section aria-label="Summary" className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="pipeline-summary">
        <Summary
          label="Capture, last 24 hours"
          testid="capture-24h"
          note={
            <>
              of one-minute captures ran, as &ldquo;Captures&rdquo; on the home page.{" "}
              <a href={docUrl("docs/SLO.md")} className="link-block">How this is measured</a>
            </>
          }
        >
          {capture == null ? <span className="text-base font-semibold">Data unavailable right now</span> : <OwnMetric value={capture} unit="pct" size="lg" info={{ k: "capture", window: "last_24h" }} />}
        </Summary>
        <Summary label="Objectives met" note={counts ? `${counts.not_met} not met · ${counts.too_few_days} with too few days to judge` : undefined}>
          {counts ? `${counts.met} of ${judged}` : <span className="text-base font-semibold">Data unavailable right now</span>}
        </Summary>
        <Summary label="Data checks, last 24 hours" note={checkSum ? `${checkSum.failing} failing · ${checkSum.warnings} ${checkSum.warnings === 1 ? "warning" : "warnings"}` : undefined}>
          {checkSum ? (checkSum.failing === 0 && checkSum.warnings === 0 ? "All passing" : `${checkSum.failing + checkSum.warnings} to look at`) : <span className="text-base font-semibold">Data unavailable right now</span>}
        </Summary>
        <Summary label={`Records set aside, ${days.length || 7} days`} note="Quarantined with a reason, never dropped silently.">
          {health.ok ? formatNumber(quarantined) : <span className="text-base font-semibold">Data unavailable right now</span>}
        </Summary>
      </section>
      <div className="grid gap-4">
        <Card title="Service level objectives" docs="docs/SLO.md">
          {!slo.ok ? (
            <ErrorState failure={slo} what="SLOs" />
          ) : (
            <Table caption="Service level objectives" head={["Objective", "Target", "Actual", "Based on", "Status"]}>
              {slo.body.data.slos.map((s) => (
                <tr key={`${s.slo_name}-${s.window}`}>
                  <Td>
                    <span className="font-semibold" data-testid="slo-name">{sloTitle(s.slo_name)}</span>
                    <span className="block text-xs font-normal text-muted" data-testid="slo-window">{windowLabel(s.window, s.days_covered, asOf)}</span>
                  </Td>
                  <Td>{formatNumber(s.target_pct, 1)}%</Td>
                  <Td>{s.actual_pct == null ? "no data" : `${formatNumber(s.actual_pct, 2)}%`}</Td>
                  <Td>{formatNumber(s.good_events)} of {formatNumber(s.total_events)} events over {s.days_covered} {s.days_covered === 1 ? "day" : "days"}</Td>
                  <Td><StatusPill status={sloStatus(s)} /></Td>
                </tr>
              ))}
            </Table>
          )}
          {slo.ok ? <SourceLine source="Headway API /v1/slo" window={sourceWindow("last_30d", asOf, sloDays)} /> : null}
          <div className="mt-3 grid gap-1 text-sm text-muted" data-testid="slo-notes">
            <p>
              &ldquo;Not met&rdquo; means the measured share is below the objective&rsquo;s target. &ldquo;Too few days to count&rdquo; means the window does not yet hold enough days to judge the objective.
            </p>
            <p>
              Arrival coverage is the share of scheduled arrivals Headway could match to an observed train. It is the objective that is not met: the analysis found the shortfall is trips and stops the feeds never show, not how often Headway polls.{" "}
              <a href={docUrl(`docs/MEASUREMENTS.md#${COVERAGE_ANALYSIS_ANCHOR}`)}>Read the coverage analysis</a>.
            </p>
            {miss ? <TransformMiss missed={miss.total_events - miss.good_events} total={miss.total_events} window={windowPhrase(miss.window, miss.days_covered, asOf)} /> : null}
          </div>
        </Card>
        <Card title="Day by day" definition="4-freshness">
          {!health.ok ? (
            <ErrorState failure={health} what="Pipeline health" />
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2" aria-label="History of each daily check" data-testid="day-checks">
              {DAY_CHECKS.map((c) => (
                <li key={c.key} className="rounded-lg bg-tint p-4" data-testid="day-check">
                  <p className="mb-2 text-sm font-semibold">{c.title}</p>
                  <DayStrip days={days} check={c} />
                </li>
              ))}
            </ul>
          )}
          {health.ok ? <SourceLine source="Headway API /v1/pipeline/health" window={dayWindow} /> : null}
        </Card>
        <Card title="Daily pipeline runs" definition="4-freshness">
          {!health.ok ? (
            <ErrorState failure={health} what="Pipeline health" />
          ) : (
            <Table caption="Pipeline runs per day" head={["Date", "Runs", "Vehicle polls failed", "Trip update failures", "Duplicate deliveries", "Quarantined records"]}>
              {health.body.data.daily.map((d) => {
                const reasons = quarantineReasons(d);
                return (
                  <tr key={d.date}>
                    <Td>{d.date}</Td>
                    <Td>{d.runs}</Td>
                    <Td>{d.vehicle_polls_error} of {d.vehicle_polls_ok + d.vehicle_polls_error}</Td>
                    <Td>{d.trip_update_failures} of {d.runs}</Td>
                    <Td>{d.duplicate_deliveries}</Td>
                    <Td>
                      {reasons.length ? (
                        <details className="quarantine-row" data-testid="quarantine-reasons">
                          <summary className="cursor-pointer">{formatNumber(d.quarantined_records)} <span className="text-xs text-muted">by reason</span></summary>
                          <ul className="mt-1 grid gap-0.5 text-xs text-muted">{reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                        </details>
                      ) : (
                        formatNumber(d.quarantined_records)
                      )}
                    </Td>
                  </tr>
                );
              })}
            </Table>
          )}
          {health.ok ? <SourceLine source="Headway API /v1/pipeline/health" window={dayWindow} /> : null}
          <p className="mt-2 text-sm text-muted" data-testid="pipeline-notes">
            Quarantined records failed validation and are kept aside with the reason, never dropped silently. Rejecting is the pipeline working: on 30 November, 1,366 of the 1,557 were shuttle-bus positions reported in New York and Newark, far outside the Boston area, and the rest were Green Line B predictions more than six hours old. &quot;Vehicle polls failed&quot; counts polls, not runs, so its denominator follows how often vehicles were polled (once a minute at first, about three times a minute since 30 November).
          </p>
        </Card>
      </div>
    </>
  );
}
