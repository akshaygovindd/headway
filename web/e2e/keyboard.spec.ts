import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 1440, height: 900 } });

test.describe("keyboard walkthrough of the home page", () => {
  test("Tab reaches the skip link, the brand, the four nav links and GitHub, in order", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const seen: string[] = [];
    for (let i = 0; i < 7; i++) {
      await page.keyboard.press("Tab");
      seen.push(await page.evaluate(() => document.activeElement?.textContent?.trim() ?? ""));
    }
    expect(seen).toEqual(["Skip to content", "Headway", "Lines", "Pipeline", "Accuracy", "Methodology", "GitHub"]);
  });

  test("the network is one tab stop per line; arrows move along it; Enter opens the panel; Escape closes it and returns focus", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const rows = page.getByTestId("network-row");
    const first = rows.nth(0).locator("[data-seg]");
    await first.nth(0).focus();
    await expect(page.getByRole("tooltip")).toBeVisible(); // focus shows what hover shows
    await page.keyboard.press("Escape");
    await expect(page.getByRole("tooltip")).toHaveCount(0);
    await page.keyboard.press("ArrowRight");
    await expect(first.nth(1)).toBeFocused();
    await page.keyboard.press("Escape");
    await page.keyboard.press("Enter");
    const panel = page.getByTestId("segment-panel");
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("link", { name: /^Explore Red Line/ })).toHaveAttribute("href", "/lines/Red");
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
    await expect(first.nth(1)).toBeFocused();
    // leaving the row: the next Tab stop is the next line's name, not another stretch of this line
    await page.keyboard.press("Tab");
    const next = await page.evaluate(() => ({ seg: document.activeElement?.hasAttribute("data-seg"), href: document.activeElement?.getAttribute("href") }));
    expect(next).toEqual({ seg: false, href: "/lines/Orange" });
  });

  test("the hover tooltip is hoverable and dismissible (WCAG 1.4.13)", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const seg = page.getByTestId("network-row").nth(1).locator("[data-seg]").nth(2);
    await seg.hover();
    const tip = page.getByRole("tooltip");
    await expect(tip).toBeVisible();
    await tip.hover(); // moving onto the tooltip keeps it
    await page.waitForTimeout(400);
    await expect(tip).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(tip).toHaveCount(0);
  });

  test("each card is one tab stop for the link and one for the measured button, which opens the sheet and Escape returns", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const card = page.getByTestId("line-card").nth(1); // Orange
    await card.getByRole("link").focus();
    await expect(card.getByRole("link")).toHaveCSS("outline-style", "none"); // the ring is on the card (:has)
    await expect(card).toHaveCSS("outline-width", "3px");
    await page.keyboard.press("Tab");
    const btn = card.getByRole("button", { name: "How this was measured" });
    await expect(btn).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(btn).toBeFocused();
  });

  test("a card hover changes only border and background", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const card = page.getByTestId("line-card").nth(2);
    const before = await card.evaluate((e) => ({ t: getComputedStyle(e).transform, o: getComputedStyle(e).boxShadow }));
    await card.hover();
    await page.waitForTimeout(300);
    const after = await card.evaluate((e) => ({ t: getComputedStyle(e).transform, o: getComputedStyle(e).boxShadow, bg: getComputedStyle(e).backgroundColor, b: getComputedStyle(e).borderTopColor }));
    expect(after.t).toBe(before.t);
    expect(after.o).toBe(before.o);
    expect(after.bg).toBe("rgb(255, 255, 255)");
    expect(after.b).not.toBe("rgba(0, 0, 0, 0)");
  });
});

test.describe("phone", () => {
  test.use({ viewport: { width: 375, height: 800 } });
  test("tapping a stretch opens a bottom sheet fixed to the bottom of the screen", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    await page.getByTestId("network-row").nth(2).locator("[data-seg]").nth(1).click();
    const panel = page.getByTestId("segment-panel");
    await expect(panel).toBeVisible();
    expect(await panel.evaluate((e) => getComputedStyle(e).position)).toBe("fixed");
    const box = (await panel.boundingBox())!;
    expect(Math.round(box.y + box.height)).toBe(800);
    await page.getByRole("button", { name: "Close" }).click();
    await expect(panel).toHaveCount(0);
  });

  test("focus returns to the tapped stretch when the sheet closes, from the list row and from the bar", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const list = page.getByTestId("segment-list").first();
    await list.locator("summary").click();
    const row = list.locator("ol button").nth(2);
    await row.click();
    await expect(page.getByTestId("segment-panel")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("segment-panel")).toHaveCount(0);
    await expect(row).toBeFocused();
    await row.click();
    await page.getByRole("button", { name: "Close" }).click();
    await expect(row).toBeFocused();
    const bar = page.getByTestId("network-row").nth(2).locator("[data-seg]").nth(1);
    await bar.click();
    await page.keyboard.press("Escape");
    await expect(bar).toBeFocused();
  });

  test("the 24 h / 7 d control shows a keyboard focus ring that is not white, on the selected and the other option", async ({ page }) => {
    await page.goto("/lines/Orange", { waitUntil: "networkidle" });
    for (const [focus, label] of [["win-24", "win-24"], ["win-7", "win-7"]]) {
      await page.locator("input#win-24").focus();
      if (focus === "win-7") await page.keyboard.press("ArrowRight");
      const ring = await page.locator(`label[for=${label}]`).evaluate((l) => {
        const cs = getComputedStyle(l);
        return { style: cs.outlineStyle, width: parseFloat(cs.outlineWidth), color: cs.outlineColor };
      });
      expect(ring.style).toBe("solid");
      expect(ring.width).toBeGreaterThanOrEqual(2);
      expect(ring.color).not.toBe("rgb(255, 255, 255)");
    }
  });

  test("the lines pill closes on Escape and returns focus to itself; the brand is a 44 px target", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const pill = page.getByTestId("measured-pill");
    const summary = pill.locator("summary");
    await summary.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("measured-detail")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("measured-detail")).toBeHidden();
    await expect(summary).toBeFocused();
    await expect(page.getByRole("link", { name: "GitHub" })).toHaveCount(1);
    const brand = (await page.getByRole("link", { name: "Headway", exact: true }).first().boundingBox())!;
    expect(brand.height).toBeGreaterThanOrEqual(43.5);
  });

  test("the header is two rows: Headway and the pill (with a status word), then five 44 px links in one row", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    const pill = page.getByTestId("data-pill");
    await expect(page.getByTestId("data-pill-word")).toHaveText(/^(fresh|delayed|stale|unknown)$/i);
    const nav = page.getByRole("navigation", { name: "Main" }).getByRole("link");
    const boxes = await nav.evaluateAll((els) => els.map((e) => e.getBoundingClientRect()).map((r) => ({ y: Math.round(r.y), w: r.width, h: r.height, right: r.right })));
    expect(boxes).toHaveLength(5);
    expect(new Set(boxes.map((b) => b.y)).size).toBe(1); // one row
    for (const b of boxes) {
      expect(b.h).toBeGreaterThanOrEqual(43.5);
      expect(b.w).toBeGreaterThanOrEqual(43.5);
      expect(b.right).toBeLessThanOrEqual(375);
    }
    const brand = (await page.getByRole("link", { name: "Headway", exact: true }).first().boundingBox())!;
    const p = (await pill.boundingBox())!;
    expect(Math.abs(brand.y + brand.height / 2 - (p.y + p.height / 2))).toBeLessThan(20); // same row
    expect(p.x + p.width).toBeLessThanOrEqual(375);
    expect((await page.locator("header").boundingBox())!.height).toBeLessThanOrEqual(100);
  });
});

test("the skip link moves focus to the main content; Lines goes to the lines on the home page", async ({ page }) => {
  await page.goto("/lines/Blue", { waitUntil: "networkidle" });
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  expect(await page.evaluate(() => document.activeElement?.id)).toBe("main");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Lines" }).click();
  await expect(page).toHaveURL(/\/#lines$/);
  await expect(page.locator("#lines")).toBeInViewport();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Lines" }).click(); // again, on the home page itself
  await expect(page.locator("#lines")).toBeInViewport();
});

test("a click outside closes the lines pill", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  await page.getByTestId("measured-pill").locator("summary").click();
  await expect(page.getByTestId("measured-detail")).toBeVisible();
  await page.getByTestId("hero").click();
  await expect(page.getByTestId("measured-detail")).toBeHidden();
});
