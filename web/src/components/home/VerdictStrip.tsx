import Link from "next/link";
import { LineBadge } from "@/components/LineBadge";
import { lineName } from "@/lib/lines";
import { formatValue } from "@/lib/map";
import type { Verdict, VerdictFigure } from "@/lib/verdict";

function Figure({ title, f, testid }: { title: string; f: VerdictFigure; testid: string }) {
  return (
    <div className="verdict-cell" data-testid={testid}>
      <p className="label-caps">{title}</p>
      <p className="mt-1 flex items-baseline gap-2">
        <LineBadge line={f.line} size={20} />
        <Link href={`/lines/${f.line}`} className="font-semibold text-fg no-underline hover:underline">{lineName(f.line)}</Link>
        <span className="num text-xl font-semibold" data-testid="verdict-value">{formatValue(f.value, "pct0")}</span>
      </p>
      <p className="mt-0.5 text-xs text-muted">{f.label.toLowerCase()} · {formatValue(f.coverage, "pct0")} observed</p>
    </div>
  );
}

/**
 * The verdict strip under the subhead: best line, worst line, median coverage, and how many lines
 * are shown. 88 px tall from `sm`, one cell per row on a phone. Built from published figures only.
 */
export function VerdictStrip({ verdict, children }: { verdict: Verdict; children: React.ReactNode }) {
  return (
    <section aria-label="Today at a glance" data-testid="verdict-strip" className="verdict-strip mt-5">
      <Figure title="Best line" f={verdict.best} testid="verdict-best" />
      <Figure title="Lowest line" f={verdict.worst} testid="verdict-worst" />
      <div className="verdict-cell" data-testid="verdict-coverage">
        <p className="label-caps">Median coverage</p>
        <p className="num mt-1 text-xl font-semibold">{formatValue(verdict.medianCoverage, "pct0")}</p>
        <p className="mt-0.5 text-xs text-muted">of what the timetable plans, across shown lines</p>
      </div>
      <div className="verdict-cell" data-testid="verdict-shown">
        <p className="label-caps">Lines shown</p>
        {children}
      </div>
    </section>
  );
}
