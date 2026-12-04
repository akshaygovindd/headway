import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { CovKey, Metric } from "@/components/trust";
import { SourceLine } from "@/components/SourceLine";
import { Card, ErrorState, ExperimentalNote, PageHeader, Table, Td } from "@/components/ui";
import { getApi } from "@/lib/api";
import { dateTimeET } from "@/lib/time";
import { towardText } from "@/lib/direction";
import { forecastStatusText, gateProgress, LINES } from "@/lib/map";
import type { ForecastData } from "@/lib/types";

export const revalidate = 300;
export const metadata: Metadata = pageMeta("Forecast", "Next-hour arrival forecasts for each MBTA subway line, compared with simple baselines and the MBTA's own predictions.", "/forecast");

const METHODS = [
  ["persistence", "Persistence"],
  ["daytype_hour", "Typical for this hour"],
  ["rolling_median_60m", "Last 60 minutes"],
  ["mbta_reference", "MBTA reference"],
] as const;

const SAME_ALL = [
  ["daytype_hour", "Typical for this hour"],
  ["rolling_median_60m", "Last 60 minutes"],
] as const;

/** The baseline's value, coverage and reason are identical in every row of the line's table. */
function sameEverywhere(rows: ForecastData["horizons"], key: (typeof SAME_ALL)[number][0]): boolean {
  const first = rows[0];
  return rows.length > 1 && !!first && rows.every((r) => r[key] === first[key] && r[`${key}_coverage_pct`] === first[`${key}_coverage_pct`] && (r.withheld_reasons[key] ?? null) === (first.withheld_reasons[key] ?? null));
}

/** "baselines_only" in words. */
function statusWords(status: string | null | undefined): string {
  if (!status) return "unknown";
  return status === "baselines_only" ? "baselines only, no model yet" : status.replaceAll("_", " ");
}

export default async function ForecastPage() {
  const results = await Promise.all(LINES.map((l) => getApi<ForecastData>(`/forecast/${l}`)));
  const live = results.flatMap((r) => (r.ok ? [r] : []));
  const gates = live.flatMap((r) => r.body.data.training_gate);
  return (
    <>
      <PageHeader
        title="Forecast"
        intro="Next-hour delay by direction, from simple baselines. The learned model is shown only after it passes a training gate."
      />
      <ExperimentalNote what="The forecast" why="no line has passed the training gate yet, so only simple baselines are shown, and no model has been trained" />
      {live.length ? (
        <p className="mb-6 rounded-lg border border-line bg-card p-4 font-medium" data-testid="gate-text">
          {forecastStatusText(gates)}
        </p>
      ) : null}
      {results.every((r) => !r.ok && r.kind === "not_available") ? (
        <ErrorState failure={results[0]!.ok ? { ok: false, kind: "unavailable", status: null, message: "" } : results[0]!} what="The forecast" />
      ) : (
      <>
      <p className="mb-4 text-sm text-muted" data-testid="forecast-key">
        Delays are in seconds: positive is later than scheduled, negative is earlier. Each row is one direction of travel, named by the end of the line the trains run to. A coverage badge here counts how many of the forecast&apos;s own rows could be computed, not how many days of history stand behind a baseline: until the gate is passed that is only a few service days, whatever the badge says.
      </p>
      <CovKey className="mb-4" />
      <div className="grid gap-4">
        {LINES.map((line, i) => {
          const r = results[i];
          if (!r) return null;
          return (
            <Card key={line} title={`${line}`}>
              {!r.ok ? (
                <ErrorState failure={r} what="The forecast" />
              ) : (
                <>
                  <p className="mb-3 text-sm text-muted">
                    Status: {statusWords(r.body.data.status)}
                    {r.body.data.training_gate[0] ? `. Gate: ${gateProgress(r.body.data.training_gate[0])}.` : "."}
                  </p>
                  {(() => {
                    const rows = r.body.data.horizons;
                    // A baseline that does not vary by direction or horizon is said once, not in every row.
                    const once = SAME_ALL.filter(([key]) => sameEverywhere(rows, key));
                    const cols = METHODS.filter(([key]) => !once.some(([k]) => k === key));
                    return (
                      <>
                        {once.length && rows[0] ? (
                          <dl className="mb-3 flex flex-wrap gap-x-8 gap-y-2 text-sm" data-testid="baselines-once">
                            {once.map(([key, label]) => (
                              <div key={key}>
                                <dt className="text-muted">{label} (the same for every direction and horizon)</dt>
                                <dd><Metric cell={{ value: rows[0]![key], coverage_pct: rows[0]![`${key}_coverage_pct`], withheld_reason: rows[0]!.withheld_reasons[key] ?? null }} unit="s" /></dd>
                              </div>
                            ))}
                          </dl>
                        ) : null}
                        <Table caption={`Forecast delay in seconds, ${line} line`} head={["Toward", "Minutes ahead", ...cols.map(([, l]) => l)]}>
                          {rows.map((h) => (
                            <tr key={`${h.direction_id}-${h.horizon_min}`}>
                              <Td>{towardText(line, h.direction_id).replace(/^toward /, "")}</Td>
                              <Td>{h.horizon_min}</Td>
                              {cols.map(([key]) => (
                                <Td key={key}>
                                  <Metric
                                    cell={{
                                      value: h[key],
                                      coverage_pct: h[`${key}_coverage_pct`],
                                      withheld_reason: h.withheld_reasons[key] ?? null,
                                    }}
                                    unit="s"
                                  />
                                </Td>
                              ))}
                            </tr>
                          ))}
                        </Table>
                        <SourceLine source={`Headway API /v1/forecast/${line}`} window={`forecast for the hour after ${dateTimeET(r.body.freshness.metrics_as_of) || "an unknown time"} ET`} />
                      </>
                    );
                  })()}
                </>
              )}
            </Card>
          );
        })}
      </div>
      </>
      )}
    </>
  );
}
