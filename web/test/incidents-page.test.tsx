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
    const open = within(screen.getByRole("list", { name: "Incidents" }));
    expect(open.queryAllByTestId("incident-withheld")).toHaveLength(0); // nothing withheld in the main list
    const fold = screen.getByTestId("low-coverage-incidents");
    expect(fold).not.toHaveAttribute("open");
    expect(fold.querySelector("summary")).toHaveTextContent(/\d+ incidents? with too little data to measure/);
    expect(within(fold).getAllByTestId("incident-withheld").length).toBeGreaterThan(0);
    expect(fold).toHaveTextContent(/under half of the service/);
  });
});
