import { expect, test } from "@playwright/test";

for (const width of [375, 1440]) {
  test.describe(`${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test("tap targets are at least 44px tall: nav, line names, footer, CSV, pipeline link", async ({ page }) => {
      await page.goto("/", { waitUntil: "networkidle" });
      const targets = [
        page.getByRole("navigation", { name: "Main" }).getByRole("link"),
        page.getByRole("contentinfo").getByRole("link"),
        page.getByRole("link", { name: "Pipeline health and checks" }),
      ];
      for (const t of targets) {
        for (const el of await t.all()) {
          const box = await el.boundingBox();
          expect(box?.height ?? 0, `${await el.textContent()}`).toBeGreaterThanOrEqual(43.5);
        }
      }
      // a line card is one tap target: the whole card, not its small name
      for (const card of await page.getByTestId("line-card").all()) {
        const box = await card.boundingBox();
        expect(box?.height ?? 0).toBeGreaterThanOrEqual(43.5);
      }
      await page.goto("/lines/Blue");
      const csv = await page.getByRole("button", { name: "Download CSV" }).boundingBox();
      expect(csv?.height ?? 0).toBeGreaterThanOrEqual(43.5);
    });

    test("nav links are ink, underlined on hover, and the current page has a 2px underline", async ({ page }) => {
      await page.goto("/pipeline");
      const nav = page.getByRole("navigation", { name: "Main" });
      const current = nav.getByRole("link", { name: "Pipeline" });
      const other = nav.getByRole("link", { name: "Methodology" });
      const style = (l: typeof current) =>
        l.evaluate((a) => {
          const s = getComputedStyle(a);
          return { color: s.color, line: s.textDecorationLine, thick: s.textDecorationThickness };
        });
      expect((await style(current)).color).toBe("rgb(16, 20, 26)");
      expect(await style(current)).toMatchObject({ line: "underline", thick: "2px" });
      expect(await style(other)).toMatchObject({ color: "rgb(16, 20, 26)", line: "none" });
      await other.hover();
      expect((await style(other)).line).toBe("underline");
      await other.focus();
      await page.keyboard.press("Shift+Tab");
      await page.keyboard.press("Tab");
      expect((await style(other)).line).toBe("underline");
    });
  });
}

test("line names on the home page are ink", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  const color = await page.getByRole("list", { name: "Lines" }).getByRole("link").first().evaluate((a) => getComputedStyle(a).color);
  expect(color).toBe("rgb(16, 20, 26)");
});

test("the hero is the fixed headline at 44 px, the subhead 18 px, both within 66 characters a line", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "networkidle" });
  const hero = page.getByTestId("hero");
  await expect(hero).toHaveText("Boston subway service, measured from public feeds.");
  expect(await hero.evaluate((h) => getComputedStyle(h).fontSize)).toBe("44px");
  expect(await page.getByTestId("subhead").evaluate((h) => getComputedStyle(h).fontSize)).toBe("18px");
  expect((await page.getByTestId("subhead").boundingBox())!.width).toBeLessThanOrEqual(721);
  await page.setViewportSize({ width: 375, height: 800 });
  expect(await hero.evaluate((h) => getComputedStyle(h).fontSize)).toBe("32px");
});

test("the how-to-read key is a list with a fixed icon column", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "networkidle" });
  const widths = await page.getByTestId("state-icon").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().width)));
  expect(widths).toHaveLength(5);
  expect(new Set(widths).size).toBe(1);
  const columns = () => page.getByTestId("state-key").locator("> li").evaluateAll((els) => new Set(els.map((e) => Math.round(e.getBoundingClientRect().left))).size);
  await expect.poll(columns).toBe(2); // two columns
});

// Finding 17 of the 1 Dec site review: 4 of 14 sampled metric buttons on /lines/Red "could not be
// scrolled into view". They were the 7-day copies: both windows are rendered and the one not chosen
// is display:none. Nothing was unreachable; every button is on screen in exactly one window.
test("every metric button on a line page is reachable in exactly one window", async ({ page }) => {
  await page.goto("/lines/Red");
  // the collapsed sections hold metric buttons too: open them all, then every button is on screen or in the other window
  await page.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
  const buttons = page.locator("button.metric-btn");
  const n = await buttons.count();
  expect(n).toBeGreaterThan(0);
  const reachable = new Set<number>();
  for (const id of ["win-24", "win-7"]) {
    await page.locator(`label[for=${id}]`).click();
    for (let i = 0; i < n; i++) {
      const b = buttons.nth(i);
      if (await b.isVisible()) {
        await b.scrollIntoViewIfNeeded({ timeout: 2000 });
        reachable.add(i);
      } else {
        // not on screen means in the other window's panel, never a stranded button
        const other = id === "win-24" ? ".win-7" : ".win-24";
        expect(await b.evaluate((el, sel) => !!el.closest(sel), other), `button ${i} in ${id}`).toBe(true);
      }
    }
  }
  expect(reachable.size).toBe(n);
});

// Reported once: the Accuracy link appending "#accuracy" twice. Not reproduced (live site and a local
// build, 1440 and 375 px, from the home and a line page, several clicks); pinned so it cannot start.
test("the Accuracy link leads to the accuracy section with one #accuracy, however often it is pressed", async ({ page }) => {
  for (const start of ["/", "/lines/Red", "/pipeline"]) {
    await page.goto(start);
    const link = page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Accuracy" });
    await expect(link).toHaveAttribute("href", "/#accuracy");
    for (let i = 0; i < 3; i++) {
      await link.click();
      await expect(page).toHaveURL(/^[^#]*\/#accuracy$/);
    }
    await expect(page.getByRole("heading", { name: /How accurate are the MBTA/ })).toBeInViewport();
  }
});
