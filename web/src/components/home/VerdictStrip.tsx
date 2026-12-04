import Link from "next/link";
import { lineName } from "@/lib/lines";
import { formatValue } from "@/lib/map";
import type { RailVerdict, Verdict, VerdictFigure } from "@/lib/verdict";

function Row({ word, f, testid }: { word: string; f: VerdictFigure; testid: string }) {
  return (
    <p className="verdict-row" data-testid={testid}>
      <span className="caps w-14 whitespace-nowrap text-muted" data-testid="verdict-label">{word}</span>
      <Link href={`/lines/${f.line}`} className="font-semibold text-fg no-underline hover:underline">{lineName(f.line)}</Link>
      <span className="num font-semibold" data-testid="verdict-value">{formatValue(f.value, "pct0")}</span>
      <span className="text-xs text-muted">{formatValue(f.coverage, "pct0")} observed</span>
    </p>
  );
}

/** One kind of line: its own best and lowest, in its own measure. Never mixed with the other kind. */
function Rail({ title, measure, v, testid }: { title: string; measure: string; v: RailVerdict | null; testid: string }) {
  return (
    <div className="verdict-cell" data-testid={testid}>
      <p className="label-caps whitespace-nowrap" data-testid="verdict-heading">{title} <span className="font-normal normal-case tracking-normal">· {measure}</span></p>
      <div className="verdict-rows">
        {v ? (
          <>
            <Row word="Best" f={v.best} testid={`${testid}-best`} />
            {v.worst ? <Row word="Lowest" f={v.worst} testid={`${testid}-worst`} /> : <p className="text-xs text-muted" data-testid={`${testid}-only`}>Only this line has a shown figure.</p>}
          </>
        ) : (
          <p className="text-xs text-muted" data-testid={`${testid}-none`}>No line has a shown figure.</p>
        )}
      </div>
    </div>
  );
}

/**
 * The verdict strip under the subhead: heavy rail (best and lowest evenly spaced), light rail (best
 * and lowest on time), the median share of planned trips observed, and how many lines are shown.
 * 88 px tall from `sm`, compact rows on a phone. Built from published figures only.
 */
export function VerdictStrip({ verdict, children }: { verdict: Verdict; children: React.ReactNode }) {
  return (
    <section aria-label="Today at a glance" data-testid="verdict-strip" className="verdict-strip mt-4">
      <Rail title="Heavy rail" measure="evenly spaced" v={verdict.heavy} testid="verdict-heavy" />
      <Rail title="Light rail" measure="on time" v={verdict.light} testid="verdict-light" />
      <div className="verdict-cell" data-testid="verdict-coverage">
        <p className="label-caps">Median share of planned trips observed</p>
        <div className="verdict-rows">
          <p className="num text-xl font-semibold">{formatValue(verdict.medianCoverage, "pct0")}</p>
        </div>
      </div>
      <div className="verdict-cell" data-testid="verdict-shown">
        <p className="label-caps whitespace-nowrap" data-testid="verdict-heading">Lines</p>
        <div className="verdict-rows">{children}</div>
      </div>
    </section>
  );
}
