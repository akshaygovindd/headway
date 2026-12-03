import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LinesPill } from "@/components/home/LinesPill";
import { PAGES, shell, stubFixtureApi } from "./helpers";

vi.setConfig({ testTimeout: 15000 });
beforeEach(stubFixtureApi);
afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

/** GitHub's anchor for a heading: lower case, punctuation dropped, each space a hyphen. */
const slug = (h: string) => h.toLowerCase().replace(/[^\w\- ]/g, "").replace(/ /g, "-");

async function open(name: string) {
  const page = PAGES.find((p) => p.name === name)!;
  render(await shell(await page.load()));
}

describe("pipeline page links", () => {
  it("the SLO cards point at docs/SLO.md, which exists, not at a METRICS.md anchor that does not", async () => {
    await open("/pipeline");
    const links = screen.getAllByRole("link", { name: "How this is measured" }).map((a) => a.getAttribute("href") ?? "");
    expect(links.filter((h) => h.includes("release-2-slos"))).toEqual([]);
    expect(links.filter((h) => h.endsWith("docs/SLO.md")).length).toBe(2);
    expect(readFileSync("../docs/SLO.md", "utf8")).toMatch(/^# Service level objectives/m);
  });

  it("explains Not met and Too few days, and links the coverage analysis at a heading that exists", async () => {
    await open("/pipeline");
    const notes = screen.getByTestId("slo-notes");
    expect(notes).toHaveTextContent("“Not met” means the measured share is below the objective’s target.");
    expect(notes).toHaveTextContent("“Too few days to count” means");
    const href = within(notes).getByRole("link", { name: "Read the coverage analysis" }).getAttribute("href")!;
    const anchor = href.split("#")[1]!;
    const headings = [...readFileSync("../docs/MEASUREMENTS.md", "utf8").matchAll(/^#{1,4} (.*)$/gm)].map((m) => slug(m[1]!));
    expect(headings).toContain(anchor);
  });
});

describe("small things from the audit", () => {
  it("the Lines link goes to the lines on the home page and the skip link lands on a focusable main", async () => {
    await open("/");
    expect(within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "Lines" })).toHaveAttribute("href", "/#lines");
    expect(document.getElementById("lines")).not.toBeNull();
    expect(document.getElementById("main")).toHaveAttribute("tabindex", "-1");
  });

  it("standalone links are at least 24 px (link-block) on the pages that had short ones", async () => {
    await open("/pipeline");
    for (const a of screen.getAllByRole("link", { name: "How this is measured" })) expect(a.className).toContain("link-block");
    cleanup();
    await open("/how-we-measure");
    const defs = screen.getAllByRole("link", { name: /^Definition in METRICS\.md: / });
    expect(defs.length).toBeGreaterThan(5);
    expect(new Set(defs.map((a) => a.getAttribute("aria-label"))).size).toBe(defs.length); // names are unique
  });

  it("the lines pill says it counts the 50% display threshold, not the 80% coverage objective", () => {
    render(<LinesPill count={7} total={8} left={[]} />);
    const pill = screen.getByTestId("measured-pill");
    expect(pill).toHaveTextContent("7 of 8 lines above the 50% display threshold");
    const note = screen.getByTestId("measured-threshold-note");
    expect(note).toHaveTextContent("not the 80% arrival-coverage objective");
    expect(note.querySelector("a")).toHaveAttribute("href", "/pipeline");
  });

  it("the lines pill closes on a click elsewhere", () => {
    render(<div><LinesPill count={7} total={8} left={["Red Line: spacing figure withheld, 43% coverage, below 50%"]} /><p data-testid="elsewhere">x</p></div>);
    const d = screen.getByTestId("measured-pill") as HTMLDetailsElement;
    d.open = true;
    fireEvent.pointerDown(screen.getByTestId("measured-detail"));
    expect(d.open).toBe(true);
    fireEvent.pointerDown(screen.getByTestId("elsewhere"));
    expect(d.open).toBe(false);
  });
});
