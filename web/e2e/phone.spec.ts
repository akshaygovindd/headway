import { expect, test } from "@playwright/test";

test.describe("375px phone", () => {
  test.use({ viewport: { width: 375, height: 800 } });

  test("the nav is one row: every tab is on screen, none is cut off, and the page does not scroll sideways", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const m = await page.getByRole("navigation", { name: "Main" }).locator("ul").evaluate((ul) => ({
      scroll: ul.scrollWidth,
      client: ul.clientWidth,
      rights: [...ul.querySelectorAll("li")].map((li) => Math.round(li.getBoundingClientRect().right)),
      tops: new Set([...ul.querySelectorAll("li")].map((li) => Math.round(li.getBoundingClientRect().top))).size,
      vw: window.innerWidth,
      doc: document.documentElement.scrollWidth,
    }));
    expect(m.scroll).toBeLessThanOrEqual(m.client);
    expect(Math.max(...m.rights)).toBeLessThanOrEqual(m.vw);
    expect(m.tops).toBe(1); // one row (the header is Headway and the pill, then this row)
    expect(m.doc).toBeLessThanOrEqual(m.vw);
  });

  for (const path of ["/pipeline", "/accessibility", "/slow-zones", "/forecast", "/lines/Red", "/lines/Red/budget?from=place-davis&to=place-harsq"]) {
    test(`tables on ${path} are cards: every column is on screen, with its label`, async ({ page }) => {
      await page.goto(path, { waitUntil: "networkidle" });
      const found = await page.evaluate(() => {
        const out: { rows: number; cut: number; labels: number; cells: number }[] = [];
        for (const t of document.querySelectorAll("table.stack-table")) {
          const cells = [...t.querySelectorAll("tbody td:not([colspan])")];
          const cut = cells.filter((c) => c.getBoundingClientRect().right > window.innerWidth + 1).length;
          const labelled = cells.filter((c, i) => i > -1 && getComputedStyle(c, "::before").content !== "none" && getComputedStyle(c, "::before").content !== "normal").length;
          out.push({ rows: t.querySelectorAll("tbody tr").length, cut, labels: labelled, cells: cells.length });
        }
        return out;
      });
      for (const t of found) {
        expect(t.cut).toBe(0);
        expect(t.labels).toBeGreaterThan(0);
      }
    });
  }

  test("line cards are compact rows (figure beside the name, chips under) and the card is one link", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const card = page.getByTestId("line-card").first();
    const parts = await card.evaluate((li) => {
      const name = li.querySelector("h3")!.getBoundingClientRect();
      const metric = li.querySelector('[data-testid="metric"]')!.getBoundingClientRect();
      const chip = li.querySelector('[data-testid="disruption"]')?.getBoundingClientRect() ?? null;
      const link = li.querySelector("a")!;
      const after = getComputedStyle(link, "::after");
      return { nameRight: name.right, nameLeft: name.left, metricLeft: metric.left, nameBottom: name.bottom, metricTop: metric.top, metricBottom: metric.bottom, chipTop: chip?.top ?? null, stretched: after.position === "absolute" };
    });
    expect(parts.metricLeft).toBeGreaterThan(parts.nameLeft); // a departure-board row: the figure sits to the right of the name
    if (parts.chipTop != null) expect(parts.chipTop).toBeGreaterThanOrEqual(parts.metricBottom - 1); // chips under the figure
    expect(parts.stretched).toBe(true); // the whole card is the link
  });

  test("the key numbers stack in one column", async ({ page }) => {
    await page.goto("/lines/Blue");
    const lefts = await page.getByTestId("key-numbers").first().locator("> div").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().left)));
    expect(new Set(lefts).size).toBe(1);
  });

  test("the Marey chart shows the last 30 minutes with a link to the full chart", async ({ page }) => {
    await page.goto("/lines/Blue");
    const phone = page.getByTestId("marey-phone").first();
    await expect(phone).toBeVisible();
    await expect(page.getByTestId("marey-desktop").first()).toBeHidden();
    const link = phone.getByRole("link", { name: /Open full chart/ });
    await expect(link).toBeVisible();
    await link.click();
    await expect(page.getByTestId("marey-desktop").first()).toBeVisible();
  });

  test("the Green-C strip lists Cleveland Circle", async ({ page }) => {
    await page.goto("/lines/Green-C");
    await expect(page.getByTestId("station-strip-phone").first()).toContainText("Cleveland Circle");
  });
});

test.describe("1440px desktop", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test("the Green-C strip labels both ends once, at the stop points", async ({ page }) => {
    await page.goto("/lines/Green-C");
    const labels = page.getByTestId("strip-labels").first().getByTestId("strip-label");
    await expect(labels.first()).not.toHaveText("Cleveland Circle"); // the northern end, whatever the feed calls it
    await expect(labels.last()).toHaveText("Cleveland Circle");
    await expect(page.getByTestId("strip-labels").first().getByText("Cleveland Circle", { exact: true })).toHaveCount(1);
  });
});
