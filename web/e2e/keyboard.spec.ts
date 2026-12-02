import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 1440, height: 900 } });

test.describe("keyboard walkthrough of the home page", () => {
  test("Tab reaches the skip link, the brand, the four nav links and GitHub, in order", async ({ page }) => {
    await page.goto("/");
    const seen: string[] = [];
    for (let i = 0; i < 7; i++) {
      await page.keyboard.press("Tab");
      seen.push(await page.evaluate(() => document.activeElement?.textContent?.trim() ?? ""));
    }
    expect(seen).toEqual(["Skip to content", "Headway", "Lines", "Pipeline", "Accuracy", "Methodology", "GitHub"]);
  });

  test("the network is one tab stop per line; arrows move along it; Enter opens the panel; Escape closes it and returns focus", async ({ page }) => {
    await page.goto("/");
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
    await page.goto("/");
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
    await page.goto("/");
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
    await page.goto("/");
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
    await page.goto("/");
    await page.getByTestId("network-row").nth(2).locator("[data-seg]").nth(1).click();
    const panel = page.getByTestId("segment-panel");
    await expect(panel).toBeVisible();
    expect(await panel.evaluate((e) => getComputedStyle(e).position)).toBe("fixed");
    const box = (await panel.boundingBox())!;
    expect(Math.round(box.y + box.height)).toBe(800);
    await page.getByRole("button", { name: "Close" }).click();
    await expect(panel).toHaveCount(0);
  });
});
