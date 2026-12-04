import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PAGES, shell, stubFixtureApi } from "./helpers";

vi.setConfig({ testTimeout: 30000 });
beforeEach(stubFixtureApi);
afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

const MONTH = /\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b \d/;

describe("a source line under every chart and table, with the real window", () => {
  // every page that draws a table or a chart
  const WITH_DATA = ["/", "/lines/Orange", "/lines/Blue", "/pipeline", "/slow-zones", "/accessibility", "/forecast", "/lines/Red/budget (measured pair)"];
  for (const name of WITH_DATA) {
    it(`${name}: every table and chart is followed by a source line that names dates`, async () => {
      const page = PAGES.find((p) => p.name === name)!;
      render(await shell(await page.load()));
      const lines = screen.getAllByTestId("source-line");
      expect(lines.length).toBeGreaterThan(0);
      for (const l of lines) {
        expect(l.textContent).toMatch(/^Source: .+ · .+/);
        // a real date or span, a service day, or the honest "dates unknown": never a bare "last 24 hours"
        expect(l.textContent!).toMatch(new RegExp(`${MONTH.source}|service day \\d{4}-|dates unknown`));
      }
    });
  }

  it("each table sits in a section that has its own source line", async () => {
    for (const name of ["/pipeline", "/slow-zones", "/lines/Orange", "/forecast"]) {
      cleanup();
      const page = PAGES.find((p) => p.name === name)!;
      render(await shell(await page.load()));
      for (const t of screen.queryAllByRole("table", { hidden: true })) {
        // the arrivals table of a Marey chart belongs to that chart's figure, which carries the source line
        const box = (t.closest("figure") ?? t.closest("section, details, div.rounded-xl, [class*='rounded-xl']")) as HTMLElement | null;
        expect(box, `${name}: ${t.querySelector("caption")?.textContent}`).not.toBeNull();
        expect(within(box!).queryAllByTestId("source-line").length, `${name}: ${t.querySelector("caption")?.textContent}`).toBeGreaterThan(0);
      }
    }
  });
});
