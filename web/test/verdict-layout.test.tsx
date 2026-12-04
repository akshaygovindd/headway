import { cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it } from "vitest";
import { VerdictStrip } from "@/components/home/VerdictStrip";
import type { Verdict } from "@/lib/verdict";

afterEach(cleanup);
const fig = (line: string, value: number, coverage: number) => ({ line, value, coverage, label: "" });
const verdict: Verdict = {
  heavy: { best: fig("Orange", 83, 81), worst: fig("Red", 67, 61), n: 3 },
  light: { best: fig("Mattapan", 44, 81), worst: fig("Green-E", 42, 54), n: 2 },
  medianCoverage: 77, shown: 5, total: 8,
};

describe("verdict strip: a line's name is never cut", () => {
  it("no name, word, value or coverage text is truncated or kept from wrapping", () => {
    render(<VerdictStrip verdict={verdict}>pill</VerdictStrip>);
    const rows = screen.getAllByTestId(/^verdict-(heavy|light)-(best|worst)$/);
    expect(rows).toHaveLength(4);
    for (const r of rows) {
      expect(r.innerHTML).not.toMatch(/truncate|text-ellipsis|overflow-hidden|line-clamp/);
      expect(r.innerHTML).not.toContain("shrink-0"); // the name must be free to wrap, not the others forced rigid
    }
    expect(rows[2]!.textContent).toContain("Mattapan Trolley");
  });
  it("the row labels and headings cannot break: no-wrap, and the label column is wide enough for LOWEST", () => {
    render(<VerdictStrip verdict={verdict}>pill</VerdictStrip>);
    const labels = screen.getAllByTestId("verdict-label");
    expect(labels.map((l) => l.textContent?.toLowerCase())).toEqual(["best", "lowest", "best", "lowest"]);
    for (const l of labels) {
      expect(l.className).toContain("whitespace-nowrap");
      expect(l.className).toMatch(/\bw-14\b/);
    }
    for (const h of screen.getAllByTestId("verdict-heading")) expect(h.className).toContain("whitespace-nowrap");
  });
  it("the CSS lets a row wrap and has no ellipsis on the strip", () => {
    const css = readFileSync("src/app/globals.css", "utf8");
    const strip = css.slice(css.indexOf("/* Home verdict strip"), css.indexOf("/* A note's number"));
    expect(strip).toMatch(/\.verdict-row \{[^}]*flex-wrap: wrap/);
    expect(strip).not.toMatch(/text-overflow|white-space: nowrap/);
  });
});
