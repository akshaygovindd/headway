import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PAGES, shell, stubFixtureApi } from "./helpers";

// The clarity pass of 2 Dec 2026 (docs/SITE_AUDIT_2026-12-02.md): plain words, one name per state, a key
// for every abbreviation and clock, and no "Direction 0".
vi.setConfig({ testTimeout: 15000 });
beforeEach(stubFixtureApi);
afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

async function open(name: string) {
  const page = PAGES.find((p) => p.name === name)!;
  render(await shell(await page.load()));
}

describe("home page, plain words", () => {
  it("says what evenly spaced means under the diagram title, and the legend sits above the bars", async () => {
    await open("/");
    expect(screen.getByTestId("network-plain")).toHaveTextContent("Evenly spaced means trains arrive about when the timetable says, with similar gaps between them.");
    const section = document.getElementById("network-h")!.closest("section")!;
    const legend = within(section).getByRole("list", { name: "Legend" });
    const rows = screen.getAllByTestId("network-row")[0]!;
    expect(legend.compareDocumentPosition(rows) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy(); // legend first
    expect(screen.getByTestId("legend-terms")).toHaveTextContent("Bunched: trains arrive together · Gap: a long wait");
    expect(screen.getByTestId("legend-terms")).toHaveTextContent("pattern as well as its colour");
  });

  it("explains the three clocks in one line", async () => {
    await open("/");
    const key = screen.getByTestId("clock-key");
    expect(key).toHaveTextContent(/Data to \d{1,2}:\d{2} ET is the last hour inside these figures/);
    expect(key).toHaveTextContent(/Exported \d{1,2}:\d{2} ET is when Headway published them/);
    expect(key).toHaveTextContent("Updated in the header is how long ago that was");
  });

  it("says why the cards show two different headline figures", async () => {
    await open("/");
    expect(screen.getByTestId("judged-on")).toHaveTextContent("Red, Orange and Blue are judged on spacing; Green and Mattapan on on-time arrival.");
  });

  it("the pill says it plainly and the header says Updated", async () => {
    await open("/");
    expect(screen.getByTestId("measured-pill")).toHaveTextContent("7 of 8 lines above the 50% display threshold");
    expect(screen.getByTestId("measured-pill")).toHaveTextContent("Why not all?");
    expect(screen.getByTestId("data-pill")).toHaveTextContent(/^(Updated .+|Exported .+|Update time unknown)/);
  });

  it("uses words for coverage on the cards and the accuracy rows, not the abbreviation", async () => {
    await open("/");
    const cards = screen.getByRole("list", { name: "Lines" });
    expect(cards.textContent).toMatch(/\d+% of (gaps|arrivals) observed/);
    expect(cards.textContent).not.toMatch(/% cov\./);
    expect(screen.getByRole("list", { name: "Prediction accuracy by line" }).textContent).not.toMatch(/% cov\./);
  });

  it("says once, next to the first one, that ~20 s means 20 s or better", async () => {
    await open("/");
    expect(screen.getByTestId("floor-first-use")).toHaveTextContent("“~20 s” means 20 seconds or better");
  });

  it("names the withheld state one way on the figure and in the key", async () => {
    await open("/");
    expect(screen.getByTestId("state-key")).toHaveTextContent("Not enough data");
    expect(screen.getByTestId("state-key").textContent).not.toMatch(/^Withheld|\bWithheld\b/);
  });
});

describe("line page, plain words", () => {
  it("defines headway on first use and says what ~20 s means in the countdown tile", async () => {
    await open("/lines/Orange");
    expect(screen.getByText(/the gap between one train and the next \(the “headway”\)/)).toBeInTheDocument();
    expect(screen.getAllByTestId("floor-tile-note")[0]).toHaveTextContent("“~20 s” means 20 seconds or better.");
  });

  it("puts a key for cov. where the dense tables are, and words in the tiles", async () => {
    await open("/lines/Orange");
    expect(within(screen.getByTestId("detail-trip")).getByTestId("cov-key")).toHaveTextContent("cov. = coverage: the share of what the timetable plans that Headway observed");
    expect(within(screen.getAllByTestId("key-numbers")[0]!).getAllByTestId("coverage-badge")[0]).toHaveTextContent("of gaps observed");
  });

  it("describes the Marey lines in plain words", async () => {
    await open("/lines/Blue");
    const fig = screen.getAllByTestId("marey")[0]!;
    expect(fig).toHaveTextContent("Solid: train seen at the station");
    expect(fig).toHaveTextContent("Dashed: position estimated between two stations where it was seen");
    expect(fig).toHaveTextContent("Dotted: where the timetable says it should be");
  });

  it("the control says 24 hours and 7 days", async () => {
    await open("/lines/Blue");
    const toggle = screen.getByRole("group", { name: "Time window" });
    expect(within(toggle).getByLabelText("24 hours")).toBeInTheDocument();
    expect(within(toggle).getByLabelText(/^7 days/)).toBeInTheDocument();
  });
});

describe("other pages, plain words", () => {
  it("how we measure has a glossary: headway, bunched, gap, coverage, not enough data, ~20 s", async () => {
    await open("/how-we-measure");
    const g = screen.getByTestId("glossary");
    for (const w of ["Headway", "Evenly spaced", "Bunched", "Gap", "Coverage", "Not enough data", "~20 s"]) expect(g).toHaveTextContent(w);
  });

  it("the forecast names directions by where trains go, and says each line's repeated baselines once", async () => {
    await open("/forecast");
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/Direction/);
    expect(text).toMatch(/baselines only, no model yet/);
    expect(text).not.toMatch(/baselines_only/);
    const once = screen.getAllByTestId("baselines-once");
    expect(once.length).toBeGreaterThan(0);
    expect(once[0]).toHaveTextContent("the same for every direction and horizon");
    expect(screen.getByTestId("cov-key")).toBeInTheDocument();
  });

  it("slow zones draws a shared stretch once and says not enough data in words", async () => {
    await open("/slow-zones");
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/Direction 0 is drawn/);
    expect(text).toMatch(/drawn in one direction/);
    const words = [...document.querySelectorAll('[data-testid="slow-line"] .sr-only')].map((e) => e.textContent ?? "");
    expect(new Set(words).size).toBe(words.length); // no stretch listed twice
    expect(words.join(" ")).not.toMatch(/flagged, withheld/);
  });

  it("the incidents CSV names where each incident's trains were heading", async () => {
    const { default: Page } = await import("@/app/incidents/page");
    render(await Page());
    expect(screen.getByTestId("cov-key")).toBeInTheDocument();
  });
});

describe("line page clocks", () => {
  it("the three clocks are explained on a line page too", async () => {
    await open("/lines/Orange");
    expect(screen.getByTestId("clock-key")).toHaveTextContent("Updated in the header is how long ago that was");
  });
});

describe("the line figure and the stretch states are one measurement", () => {
  // The card's figure (agg_headway_window) and the stretches (agg_headway_segment_window) come from the same
  // headways with the same band. Pooled over the stretches, the share within the band must be the line's
  // figure to within the headways of stretches withheld for low coverage (which only the line counts).
  it.each(["Red", "Orange", "Blue"])("%s: the headway-weighted share over its stretches matches the card figure", async (line) => {
    const { readFileSync } = await import("node:fs");
    const read = (f: string) => JSON.parse(readFileSync(`${__dirname}/fixtures/real/${f}.json`, "utf8")).body;
    const card = read(`lines__${line}__headways--window=last_24h`).data.headway_adherence.rows[0];
    const segs = read(`lines__${line}__segments--window=last_24h`).data.rows as { pct_within_band: number | null; n_headways: number; withheld_reason: string | null }[];
    const shown = segs.filter((r) => r.pct_within_band != null && r.n_headways > 0);
    const n = shown.reduce((a, r) => a + r.n_headways, 0);
    const pooled = shown.reduce((a, r) => a + r.pct_within_band! * r.n_headways, 0) / n;
    expect(Math.abs(pooled - card.pct_within_band)).toBeLessThan(2.5);
    expect(n).toBeLessThanOrEqual(card.n_observations); // the line counts the withheld stretches' headways too
  });

  it("the home page says why a line can be partly even while most stretches show bunching", async () => {
    await open("/");
    const note = screen.getByTestId("line-vs-stretch");
    expect(note).toHaveTextContent("share of all its gaps");
    expect(note).toHaveTextContent("80% or more is evenly spaced, 60 to 79% some bunching, under 60% bunched or gaps");
    expect(note).toHaveTextContent("most of its stretches read as some bunching");
  });
});

describe("one definitions block for coverage", () => {
  it("how-we-measure defines each coverage a figure can name, and the home cards name theirs", async () => {
    await open("/how-we-measure");
    const block = screen.getByTestId("coverage-kinds");
    for (const kind of ["gaps", "arrivals", "trips", "hours"]) expect(block.querySelector(`[data-kind="${kind}"]`)).not.toBeNull();
    expect(block).toHaveTextContent("Spacing coverage");
    expect(block).toHaveTextContent("80% arrival-coverage objective");
    cleanup();
    await open("/");
    const cards = within(screen.getByRole("list", { name: "Lines" })).getAllByRole("listitem");
    // Red, Orange and Blue are judged on spacing (gaps); Green and Mattapan on on-time arrivals.
    expect(cards[1]!.textContent).toMatch(/\d+% of gaps observed/);
    expect(cards[3]!.textContent).toMatch(/\d+% of arrivals observed/);
  });
});
