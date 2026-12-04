import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { daysSpanText, sourceWindow } from "@/lib/windows";

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.(tsx|ts|css)$/.test(f) ? [p] : [];
  });
}
const SRC = files(`${process.cwd()}/src`).filter((f) => !f.includes("api-types"));
const text = new Map(SRC.map((f) => [f, readFileSync(f, "utf8")]));
const using = (needle: RegExp) => [...text].filter(([, t]) => needle.test(t)).map(([f]) => f.replace(`${process.cwd()}/src/`, ""));

describe("type tokens", () => {
  it("Overpass is for H1 and H2 only: no component asks for the display font, and h3 is Inter", () => {
    // layout.tsx: the font setup and the "Headway" wordmark in the nav, the one allowed exception (brand)
    expect(using(/font-display|font-overpass/)).toEqual(["app/globals.css", "app/layout.tsx"]);
    const layout = text.get(`${process.cwd()}/src/app/layout.tsx`)!;
    expect(layout.match(/font-display/g)).toHaveLength(1);
    expect(/font-display[^>]*>\s*Headway\s*</.test(layout)).toBe(true);
    const css = text.get(`${process.cwd()}/src/app/globals.css`)!;
    expect(/h1,\s*h2\s*{[^}]*var\(--font-display\)/.test(css)).toBe(true);
    expect(/h3\s*{[^}]*var\(--font-sans\)/.test(css)).toBe(true);
    expect(/h1,\s*h2,\s*h3\s*{/.test(css)).toBe(false);
  });
  it("monospace is for timestamps: only the dated labels, the as-of time and the terminus labels use it", () => {
    expect(using(/font-mono|className="mono|className="[^"]*\bmono\b/).sort()).toEqual([
      "app/globals.css", // the token and the .mono class
      "app/lines/[line]/page.tsx", // "data to 22:00 ET"
      "components/home/NetworkInteractive.tsx", // first and last station under a row (the specified 11 px mono)
      "components/line/MareyChart.tsx", // arrival time
      "components/pipeline/DayStrip.tsx", // the first and last date of a strip
    ]);
  });
  it("small uppercase labels are one class at 11 px", () => {
    expect(using(/\buppercase\b/).sort()).toEqual(["app/globals.css"]);
    const css = text.get(`${process.cwd()}/src/app/globals.css`)!;
    expect(/\.caps,\s*\.label-caps\s*{[^}]*font-size:\s*11px/.test(css)).toBe(true);
  });
});

describe("sourceWindow", () => {
  const asOf = "2026-12-04T03:00:00Z"; // 22:00 ET on 3 Dec
  it("names the real 24 hours, in Eastern time", () => {
    expect(sourceWindow("last_24h", asOf)).toBe("Dec 2, 22:00 to Dec 3, 22:00 ET");
  });
  it("names the real days of a week, and says when history is shorter than the window", () => {
    expect(sourceWindow("last_7d", asOf)).toBe("Nov 27–Dec 3 ET");
    expect(sourceWindow("last_30d", asOf, 12)).toBe("Nov 22–Dec 3 ET (12 days of data, not yet 30)");
  });
  it("never invents a date without an as-of time", () => {
    expect(sourceWindow("last_24h", null)).toBe("last 24 hours (dates unknown)");
    expect(sourceWindow("last_7d", undefined)).toBe("last 7 days (dates unknown)");
  });
  it("covers a single hour and a known span of days", () => {
    expect(sourceWindow("last_1h", asOf)).toBe("Dec 3, 21:00 to Dec 3, 22:00 ET");
    expect(daysSpanText("2026-11-22", "2026-12-03")).toBe("Nov 22–Dec 3 ET");
    expect(daysSpanText("2026-12-03", "2026-12-03")).toBe("Dec 3 ET");
    expect(daysSpanText(undefined, "2026-12-03")).toBeNull();
  });
});
