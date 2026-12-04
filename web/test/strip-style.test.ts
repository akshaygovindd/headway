import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(`${process.cwd()}/src/app/globals.css`, "utf8");
const src = readFileSync(`${process.cwd()}/src/components/home/NetworkInteractive.tsx`, "utf8");
// the last rule for the class: the first one for a zigzag is the shared repeat rule
const rule = (name: string) => decodeURIComponent([...css.matchAll(new RegExp(`\\.${name}\\s*{[^}]*}`, "g"))].at(-1)?.[0] ?? "");

describe("spacing strip style contract", () => {
  it("fine zigzag: period 12 px, amplitude 2 px, stroke 1 px", () => {
    const r = rule("zig-fine");
    expect(r).toContain("width='12'");
    expect(r).toContain("M0 3 L3 1 L9 5 L12 3"); // 3 +/- 2
    expect(r).toContain("stroke-width='1'");
  });
  it("dense zigzag: period 8 px, amplitude 2 px, stroke 1.25 px, with a darker stroke on the bar", () => {
    const r = rule("zig-dense");
    expect(r).toContain("width='8'");
    expect(r).toContain("M0 3 L2 1 L6 5 L8 3");
    expect(r).toContain("stroke-width='1.25'");
    expect(r).toContain("inset 0 0 0 1px var(--bunched-stroke)");
  });
  it("bars are 24 px with a 44 px hit area, 2 px gaps, rows 44 px apart", () => {
    expect(src).toContain("block h-6 rounded");
    expect(src).toContain('top: "-10px", bottom: "-10px"'); // 24 + 10 + 10 = 44
    expect(src).toContain('className="flex gap-0.5"');
    expect(src).toContain("sm:h-11");
  });
  it("the not-enough-data hatch is lighter than the outage hatch", () => {
    expect(rule("hatch-withheld")).toContain("#f8f9fb");
  });
});
