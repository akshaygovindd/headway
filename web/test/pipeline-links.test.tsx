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

  it("the lines pill says 'N of M lines shown' and, with nothing left out, no extra words", () => {
    render(<LinesPill count={8} total={8} left={[]} />);
    expect(screen.getByTestId("measured-pill").querySelector("summary")!.textContent!.replace(/\s+/g, " ").trim()).toBe("8 of 8 lines shown ▾");
    expect(screen.getByTestId("measured-pill").querySelector("summary")).not.toHaveTextContent(/All shown|Why not all/);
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

describe("the transform-success miss", () => {
  it("names the slots, links each incident at a heading that exists, and says when the budget recovers", async () => {
    const { render: r } = await import("@testing-library/react");
    const { TransformMiss, TRANSFORM_MISSES } = await import("@/components/pipeline/TransformMiss");
    r(<TransformMiss missed={3} total={216} window="the last 30 days" />);
    const box = screen.getByTestId("transform-miss");
    expect(box).toHaveTextContent("3 of 216 hourly slots");
    expect(box).toHaveTextContent("passes 99% from about 7 Dec");
    expect(box).toHaveTextContent("age out of the window on 24, 26 and 29 Dec");
    const headings = [...readFileSync("../docs/INCIDENTS.md", "utf8").matchAll(/^#{1,4} (.*)$/gm)].map((m) => slug(m[1]!));
    for (const m of TRANSFORM_MISSES) {
      expect(headings).toContain(m.anchor);
      expect(within(box).getByRole("link", { name: m.title })).toHaveAttribute("href", expect.stringContaining(`docs/INCIDENTS.md#${m.anchor}`));
    }
  });
});

describe("the transform-success note on the pipeline page", () => {
  const slo = (met: boolean) => ({
    slos: [{ slo_name: "transform_success", window: "last_30d", target_pct: 99, good_events: 213, total_events: 216, actual_pct: 98.61, met, error_budget_used: 1.39, days_covered: 10, counts_toward_slo: true }],
  });
  const withSlo = (met: boolean) => {
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: string | URL | Request) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (new URL(url).pathname.endsWith("/slo")) {
        const base = await (await real(url)).json();
        return new Response(JSON.stringify({ ...base, data: slo(met) }), { status: 200, headers: { "content-type": "application/json" } });
      }
      return real(input);
    }));
  };
  it("is on the page while the 30-day objective is missed and gone once it is met", async () => {
    withSlo(false);
    await open("/pipeline");
    expect(screen.getByTestId("transform-miss")).toHaveTextContent("3 of 216 hourly slots");
    // 10 days of events in a 30-day window: the page says so, with dates from the data's own as-of.
    expect(screen.getByTestId("transform-miss")).toHaveTextContent(/below 99% over .*10 days of data, not yet 30/);
    const row = screen.getByRole("row", { name: /Transform Success/ });
    expect(row).toHaveTextContent(/[A-Z][a-z]{2} \d+–[A-Z][a-z]{2} \d+, 10 days of data \(not yet 30\)/);
    expect(row).not.toHaveTextContent("last 30 days");
    cleanup();
    withSlo(true);
    await open("/pipeline");
    expect(screen.queryByTestId("transform-miss")).toBeNull();
  });
});

describe("the mock fixtures render the miss note", () => {
  it("the default fixtures miss the 30-day transform objective, so the axe e2e sees the note and its links", async () => {
    await open("/pipeline");
    const box = screen.getByTestId("transform-miss");
    expect(within(box).getAllByRole("link").length).toBe(3);
  });
});

describe("the pipeline page, visual pass", () => {
  it("opens with summary cards, merges the window into the objective, and shows a status pill per row", async () => {
    await open("/pipeline");
    expect(within(screen.getByTestId("pipeline-summary")).getAllByText(/./, { selector: ".label-caps" })).toHaveLength(4);
    const table = screen.getByRole("table", { name: "Service level objectives" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Objective", "Target", "Actual", "Based on", "Status"]);
    const rows = within(table).getAllByRole("row").slice(1);
    for (const r of rows) {
      expect(within(r).getByTestId("slo-window").textContent!.length).toBeGreaterThan(3); // the window is under the name
      expect(["Met", "Not met", "Too few days"]).toContain(within(r).getByTestId("status-pill").textContent!.replace(/^[✓✕…]/, ""));
    }
  });

  it("puts the quarantine breakdown in an expandable row, closed by default", async () => {
    await open("/pipeline");
    const rows = screen.getAllByTestId("quarantine-reasons");
    expect(rows.length).toBeGreaterThan(0);
    for (const d of rows) {
      expect(d.tagName).toBe("DETAILS");
      expect(d).not.toHaveAttribute("open");
      expect(d.querySelectorAll("li").length).toBeGreaterThan(0);
    }
  });

  it("has a history strip for each daily check with one bar per day of data (not a fixed number)", async () => {
    await open("/pipeline");
    const checks = screen.getAllByTestId("day-check");
    expect(checks).toHaveLength(4);
    const tableDays = within(screen.getByRole("table", { name: "Pipeline runs per day" })).getAllByRole("row").length - 1;
    for (const c of checks) {
      const strip = within(c).getByTestId("day-strip");
      expect(Number(strip.getAttribute("data-days"))).toBe(tableDays);
      expect(strip.querySelectorAll("ol > li")).toHaveLength(tableDays);
    }
    expect(tableDays).toBeLessThan(30);
  });
});

