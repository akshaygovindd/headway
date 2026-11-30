import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import cases from "@/data/freshness-cases.json";
import rule from "@/data/freshness-rule.json";
import { FRESH_MAX_MIN, STALE_AFTER_MIN, freshnessStatus, isBannerStatus } from "@/lib/map";

describe("the site and the API share one freshness rule", () => {
  it("classifies every age exactly as the API does (cases written by the API's rule)", () => {
    expect(cases.length).toBeGreaterThan(8);
    for (const c of cases) {
      expect(freshnessStatus(c.age_minutes), `age ${c.age_minutes}`).toBe(c.status);
    }
  });

  it("takes its thresholds from the shared file", () => {
    expect(FRESH_MAX_MIN).toBe(rule.fresh_max_minutes);
    expect(STALE_AFTER_MIN).toBe(rule.stale_after_minutes);
    expect([FRESH_MAX_MIN, STALE_AFTER_MIN]).toEqual([90, 180]);
  });

  it("shows the banner for exactly the statuses the rule lists", () => {
    expect(isBannerStatus("stale")).toBe(true);
    expect(isBannerStatus("unavailable")).toBe(true);
    expect(isBannerStatus("delayed")).toBe(false);
    expect(isBannerStatus("fresh")).toBe(false);
  });

  it("writes no freshness threshold of its own (60, 90 or 180 minutes) in the site's source", () => {
    const walk = (dir: string): string[] =>
      readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
        e.isDirectory() ? walk(join(dir, e.name)) : /\.(ts|tsx)$/.test(e.name) ? [join(dir, e.name)] : [],
      );
    const offenders = walk(join(__dirname, "../src")).filter((f) =>
      /(STALE|FRESH|BANNER)\w*\s*=\s*\d+|AFTER_MIN\s*=\s*\d+|>\s*(60|90|180)\b.*(stale|age|minutes)/i.test(readFileSync(f, "utf8")),
    );
    expect(offenders).toEqual([]);
  });
});
