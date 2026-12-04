import { expect, test } from "@playwright/test";
import { PAGES } from "./pages";

// 768 and 1024 are the widths between the phone and the desktop layouts, where a fixed grid used to overflow.
for (const width of [375, 768, 1024, 1440]) {
  test.describe(`${width}px wide`, () => {
    test.use({ viewport: { width, height: 900 } });
    for (const path of PAGES) {
      test(`${path} has no horizontal page scroll`, async ({ page }) => {
        await page.goto(path, { waitUntil: "networkidle" });
        const m = await page.evaluate(() => ({
          doc: document.documentElement.scrollWidth,
          body: document.body.scrollWidth,
          win: window.innerWidth,
        }));
        expect(m.doc, `document ${m.doc} > viewport ${m.win}`).toBeLessThanOrEqual(m.win);
        expect(m.body, `body ${m.body} > viewport ${m.win}`).toBeLessThanOrEqual(m.win);
      });
    }
  });
}

// The home page's verdict strip, at every width from a small phone to a wide screen: no line name is cut (nothing in
// the strip is wider than its cell, no ellipsis), the page does not scroll sideways, and the accuracy grid fits.
for (const width of [320, 375, 414, 700, 768, 800, 1024, 1100, 1280, 1440, 1920]) {
  test.describe(`home layout at ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test("verdict names are whole, and nothing overflows", async ({ page }) => {
      await page.goto("/", { waitUntil: "networkidle" });
      // the longest names the strip can show, whatever the fixture has
      await page.evaluate(() => {
        const names = ["Mattapan Trolley", "Green Line E", "Orange Line", "Mattapan Trolley"];
        document.querySelectorAll(".verdict-row a").forEach((a, i) => (a.textContent = names[i % names.length]!));
      });
      const m = await page.evaluate(() => {
        const cut = [...document.querySelectorAll(".verdict-row a")].filter((a) => a.scrollWidth > a.clientWidth + 1 || getComputedStyle(a).textOverflow === "ellipsis").map((a) => a.textContent);
        const wide = [...document.querySelectorAll(".verdict-cell")].filter((c) => c.scrollWidth > c.clientWidth + 1).length;
        const rows = [...document.querySelectorAll(".verdict-row")].filter((r) => r.scrollWidth > r.clientWidth + 1).length;
        const strip = document.querySelector(".verdict-strip")!.getBoundingClientRect();
        const cells = [...document.querySelectorAll(".verdict-cell")].map((c) => c.getBoundingClientRect());
        return { cut, wide, rows, doc: document.documentElement.scrollWidth, win: window.innerWidth, stripH: strip.height, inside: cells.every((c) => c.left >= strip.left - 1 && c.right <= strip.right + 1) };
      });
      expect(m.cut, "names cut").toEqual([]);
      expect(m.wide, "cells with overflow").toBe(0);
      expect(m.rows, "rows with overflow").toBe(0);
      expect(m.inside).toBe(true);
      expect(m.doc, `document ${m.doc} > viewport ${m.win}`).toBeLessThanOrEqual(m.win);
      if (width >= 1100) expect(m.stripH).toBe(88);
    });
    test("verdict labels (BEST, LOWEST, the headings) stay on one line, inside the strip", async ({ page }) => {
      await page.goto("/", { waitUntil: "networkidle" });
      const m = await page.evaluate(() => {
        const lines = (e: Element) => {
          const r = document.createRange();
          r.selectNodeContents(e);
          return new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size;
        };
        const els = [...document.querySelectorAll('[data-testid="verdict-label"], [data-testid="verdict-heading"]')];
        const strip = document.querySelector(".verdict-strip")!.getBoundingClientRect();
        return {
          n: els.length,
          words: els.map((e) => (e as HTMLElement).innerText.replace(/\s+/g, " ").trim()),
          wrapped: els.filter((e) => lines(e) > 1).map((e) => (e as HTMLElement).innerText),
          cut: els.filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => (e as HTMLElement).innerText),
          outside: els.filter((e) => e.getBoundingClientRect().bottom > strip.bottom + 1 || e.getBoundingClientRect().right > strip.right + 1).map((e) => (e as HTMLElement).innerText),
        };
      });
      expect(m.n, "labels and headings found").toBeGreaterThanOrEqual(6);
      expect(m.words).toEqual(expect.arrayContaining(["BEST", "LOWEST"].map((w) => expect.stringMatching(new RegExp(`^${w}$`, "i")))));
      expect(m.wrapped, "labels on more than one line").toEqual([]);
      expect(m.cut, "labels wider than their box").toEqual([]);
      expect(m.outside, "labels outside the strip").toEqual([]);
    });
    test("the accuracy grid fits the page", async ({ page }) => {
      await page.goto("/", { waitUntil: "networkidle" });
      const m = await page.evaluate(() => {
        const win = window.innerWidth;
        const over = [...document.querySelectorAll("#accuracy *")].filter((e) => e.getClientRects().length && e.getBoundingClientRect().right > win + 1).map((e) => e.tagName + "[" + (e.getAttribute("data-testid") ?? "") + "]");
        return { over: over.slice(0, 5), doc: document.documentElement.scrollWidth, win };
      });
      expect(m.over, `accuracy elements past ${m.win}`).toEqual([]);
      expect(m.doc).toBeLessThanOrEqual(m.win);
    });
  });
}
