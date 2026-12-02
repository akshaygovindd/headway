import { expect, test } from "@playwright/test";
import { PAGES } from "./pages";

// The production build (`next start`, never dev) must load every route without a console error or
// warning, an uncaught exception, or a hydration error (React #418/#423/#425 in production). The
// 1 Dec go-live check found #418 on `/` that no other test caught.
const ROUTES = [...PAGES, "/no-such-page"];

for (const width of [375, 1440]) {
  test.describe(`console at ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    for (const path of ROUTES) {
      test(path, async ({ page }) => {
        const seen: string[] = [];
        page.on("console", (m) => {
          if (m.type() !== "error" && m.type() !== "warning") return;
          // the 404 route's own document is a failed resource in Chromium's console
          if (path === "/no-such-page" && /status of 404/.test(m.text())) return;
          seen.push(`${m.type()}: ${m.text()}`);
        });
        page.on("pageerror", (e) => seen.push(`pageerror: ${e.message}`));
        page.on("requestfailed", (r) => seen.push(`requestfailed: ${r.url()}`));
        await page.goto(path, { waitUntil: "networkidle" });
        // hydration happens after load; open what is collapsed and give late effects a moment
        await page.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
        await page.waitForTimeout(400);
        expect(seen, "console output on " + path).toEqual([]);
      });
    }
  });
}
