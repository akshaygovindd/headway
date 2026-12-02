import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stubFixtureApi } from "./helpers";

vi.setConfig({ testTimeout: 15000 });
beforeEach(stubFixtureApi);
afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

async function page() {
  const el = await (await import("@/app/incidents/page")).default();
  render(el);
}

describe("incidents page", () => {
  it("has a one-line definition of an incident", async () => {
    await page();
    expect(screen.getByTestId("incident-def")).toHaveTextContent(/^An incident is a stretch of at least two hours where a line/);
  });

  it("lists measured incidents first and folds the low-coverage ones into a closed section", async () => {
    await page();
    const open = within(screen.getByTestId("incident-days"));
    expect(open.queryAllByTestId("incident-withheld")).toHaveLength(0); // nothing withheld in the main list
    const fold = screen.getByTestId("low-coverage-incidents");
    expect(fold).not.toHaveAttribute("open");
    expect(fold.querySelector("summary")).toHaveTextContent(/\d+ incidents? with too little data to measure/);
    expect(within(fold).getAllByTestId("incident-withheld").length).toBeGreaterThan(0);
    expect(fold).toHaveTextContent(/under half of the service/);
  });
});

describe("incident headings and grouping", () => {
  it("groups by day with the newest days open and the rest closed", async () => {
    await page();
    const days = screen.getAllByTestId("incident-day");
    expect(days.length).toBeGreaterThan(0);
    days.forEach((d, n) => (n < 2 ? expect(d).toHaveAttribute("open") : expect(d).not.toHaveAttribute("open")));
    for (const d of days) expect(d.querySelector("summary h2")?.textContent).toMatch(/^\w{3}, \w{3} \d+$/);
  });

  it("has a heading that is only the line and direction, with the times in text beside it", async () => {
    await page();
    const items = screen.getAllByRole("heading", { level: 3 }).filter((h) => h.closest("[data-testid=incident-days]"));
    expect(items.length).toBeGreaterThan(0);
    for (const h of items) {
      expect(h.textContent).toMatch(/^[A-Za-z-]+(, toward .+)?$/); // no times, no chips, no "Open" run into it
      expect(h.textContent).not.toMatch(/\d{4}|Open/);
    }
  });
});

describe("incidents page, clarity pass", () => {
  it("says where each incident's trains were heading, not a direction number", async () => {
    await page();
    const text = screen.getByTestId("incident-days").textContent ?? "";
    expect(text).not.toMatch(/Direction \d/);
    expect(text).toMatch(/toward [A-Z]/);
  });

  it("an open incident says its sentence is rewritten every three hours, and its chip is not the disruption chip", async () => {
    await page();
    const chips = screen.queryAllByTestId("open-chip");
    for (const c of chips) {
      expect(c).toHaveTextContent("Still open");
      expect(c.className).not.toMatch(/band-disruption/);
    }
    if (chips.length) expect(screen.getAllByTestId("open-summary-note")[0]).toHaveTextContent("rewritten every three hours");
  });

  it("the day heading and its count read as separate words", async () => {
    await page();
    const s = screen.getAllByTestId("incident-day")[0]!.querySelector("summary")!;
    expect(s.textContent).toMatch(/\d{1,2}, \d+ incidents?$/);
  });
});
