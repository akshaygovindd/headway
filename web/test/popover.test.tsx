import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { MetricPopover } from "@/components/MetricPopover";
import { MeasuredButton, Metric } from "@/components/trust";

// Renders whole pages: under load (prepush in a clean clone) a test can pass 5 s, so this suite
// allows 15 s. Other suites keep the default timeout (vitest.config.ts).
vi.setConfig({ testTimeout: 15000 });

function Page() {
  return (
    <>
      <a href="#x">before</a>
      <Metric
        cell={{ value: 87, coverage_pct: 77 }}
        unit="pct0"
        info={{ k: "within_band", line: "Blue", n: 412, window: "last_24h", excluded: "2 outage hours", label: "Blue Line: evenly spaced" }}
      />
      <Metric cell={{ value: 70, coverage_pct: 68 }} unit="pct0" info={{ k: "on_time", line: "Orange" }} />
      <Metric cell={{ value: 11, coverage_pct: 84 }} unit="s20" info={{ k: "accuracy", line: "Orange", label: "Orange Line: median error, 0-5 min ahead" }} />
      <Metric cell={{ value: 27, coverage_pct: 84 }} unit="s20" info={{ k: "accuracy", line: "Orange", label: "Orange Line: median error, 10-20 min ahead" }} />
      <MetricPopover />
    </>
  );
}

describe("How this was measured popover", () => {
  it("says plainly, with the real median, that a ~20 s figure is below the timing precision, and only then", async () => {
    const user = userEvent.setup();
    render(<Page />);
    await user.click(screen.getByRole("button", { name: "~20 s" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByTestId("floor-note")).toHaveTextContent("Below our ±20 s timing precision; the measured median was 11 s.");
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "27 s" }));
    expect(screen.queryByTestId("floor-note")).toBeNull();
  });

  it("opens with Enter, shows the meaning, n, coverage with its denominator, window, exclusions and links", async () => {
    const user = userEvent.setup();
    render(<Page />);
    const trigger = screen.getByRole("button", { name: "87%" });
    trigger.focus();
    await user.keyboard("{Enter}");
    const dialog = screen.getByRole("dialog", { name: /Blue Line: evenly spaced/ });
    expect(dialog).toHaveAttribute("open");
    expect(dialog).toHaveTextContent("0.5 to 1.5 times the scheduled gap");
    expect(dialog).toHaveTextContent("412");
    expect(dialog).toHaveTextContent("77%. Valid gaps between trains, over the gaps the timetable scheduled");
    expect(dialog).toHaveTextContent("last 24 hours");
    expect(dialog).toHaveTextContent("2 outage hours");
    expect(within(dialog).getByRole("link", { name: /METRICS\.md/ })).toHaveAttribute("href", expect.stringContaining("docs/METRICS.md#8-headway-adherence-release-2"));
    expect(within(dialog).getByRole("link", { name: /The SQL/ })).toHaveAttribute("href", expect.stringContaining("agg_headway_window.sql"));
    expect(dialog).toHaveTextContent("about 4 minutes behind the timetable");
    expect(within(dialog).getByRole("link", { name: "See the measurement" })).toHaveAttribute("href", expect.stringContaining("docs/MEASUREMENTS.md#blue-and-green-e"));
  });

  it("opens with Space and only Blue carries the note", async () => {
    const user = userEvent.setup();
    render(<Page />);
    screen.getByRole("button", { name: "70%" }).focus();
    await user.keyboard(" ");
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Share of arrivals");
    expect(dialog).not.toHaveTextContent("4 minutes behind");
  });

  it("moves focus into the dialog, traps Tab and Shift+Tab inside it", async () => {
    const user = userEvent.setup();
    render(<Page />);
    const trigger = screen.getByRole("button", { name: "87%" });
    await user.click(trigger);
    const dialog = screen.getByRole("dialog");
    const items = Array.from(dialog.querySelectorAll<HTMLElement>("a[href], button"));
    expect(items.length).toBeGreaterThanOrEqual(3);
    expect(dialog).toContainElement(document.activeElement as HTMLElement);
    for (let i = 0; i < items.length * 2 + 1; i++) {
      await user.tab();
      expect(dialog).toContainElement(document.activeElement as HTMLElement);
    }
    await user.tab({ shift: true });
    await user.tab({ shift: true });
    expect(dialog).toContainElement(document.activeElement as HTMLElement);
  });

  it("closes with Escape and returns focus to the number", async () => {
    const user = userEvent.setup();
    render(<Page />);
    const trigger = screen.getByRole("button", { name: "87%" });
    trigger.focus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("dialog")).toHaveAttribute("open");
    await user.keyboard("{Escape}");
    expect(document.querySelector("dialog")).not.toHaveAttribute("open");
    expect(trigger).toHaveFocus();
  });

  it("closes with the Close button and focus returns", async () => {
    const user = userEvent.setup();
    render(<Page />);
    const trigger = screen.getByRole("button", { name: "70%" });
    await user.click(trigger);
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(document.querySelector("dialog")).not.toHaveAttribute("open");
    expect(trigger).toHaveFocus();
  });
});

describe("provenance in the popover", () => {
  const prov = {
    run_id: "0123456789abcdef0123456789abcdef",
    git_sha: "a6401e9b2c3d4e5f60718293a4b5c6d7e8f90a1b",
    exported_at: "2026-11-29T17:00:00Z",
    data_as_of: "2026-11-29T16:30:00Z",
    metric_versions: { agg_headway_window: 4 },
  };

  it("shows commit (linked to GitHub), run, the metric's version, export and newest data", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Metric cell={{ value: 87, coverage_pct: 77 }} unit="pct0" info={{ k: "within_band", line: "Blue" }} />
        <MetricPopover provenance={prov} />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "87%" }));
    const p = within(screen.getByRole("dialog")).getByTestId("provenance");
    expect(p).toHaveTextContent("run 01234567");
    expect(p).toHaveTextContent("metric v4");
    expect(p).toHaveTextContent("exported 12:00 ET");
    expect(p).toHaveTextContent("newest data 11:30 ET");
    expect(within(p).getByRole("link", { name: "a6401e9" })).toHaveAttribute("href", expect.stringMatching(/\/commit\/a6401e9b2c3d4e5f60718293a4b5c6d7e8f90a1b$/));
  });

  it("names the release when the API reports one", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Metric cell={{ value: 87, coverage_pct: 77 }} unit="pct0" info={{ k: "within_band", line: "Blue" }} />
        <MetricPopover provenance={{ ...prov, release_id: "fedcba9876543210fedcba9876543210" }} />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "87%" }));
    const p = within(screen.getByRole("dialog")).getByTestId("provenance");
    expect(p).toHaveTextContent("release fedcba98");
    expect(p).not.toHaveTextContent("run 01234567");
  });

  it("leaves out what the export does not carry", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Metric cell={{ value: 87, coverage_pct: 77 }} unit="pct0" info={{ k: "within_band" }} />
        <MetricPopover provenance={{ ...prov, run_id: null, git_sha: null, metric_versions: {} }} />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "87%" }));
    const p = within(screen.getByRole("dialog")).getByTestId("provenance");
    expect(p).not.toHaveTextContent(/commit|run |metric v/);
    expect(p).toHaveTextContent("exported 12:00 ET");
  });
});


describe("popover order, coverage denominator and lineage", () => {
  const prov = {
    run_id: "0123456789abcdef0123456789abcdef",
    git_sha: "a6401e9b2c3d4e5f60718293a4b5c6d7e8f90a1b",
    exported_at: "2026-11-29T17:00:00Z",
    data_as_of: "2026-11-29T16:30:00Z",
    metric_versions: { agg_headway_window: 4, fct_headways: 3, fct_reconstructed_arrivals: 3 },
  };
  const open = async (k: string, p: typeof prov | null = prov) => {
    const user = userEvent.setup();
    render(
      <>
        <Metric cell={{ value: 87, coverage_pct: 77 }} unit="pct0" info={{ k, line: "Orange", n: 412 }} />
        <MetricPopover provenance={p ?? undefined} />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "87%" }));
    return { user, dialog: screen.getByRole("dialog") };
  };

  it("orders meaning, calculation, data (n, freshness) and coverage first; provenance and SQL after them", async () => {
    const { dialog } = await open("within_band");
    const text = dialog.textContent ?? "";
    const at = (s: string) => text.indexOf(s);
    expect(at("Meaning")).toBeGreaterThan(-1);
    expect(at("Meaning")).toBeLessThan(at("Observations (n)"));
    expect(at("Meaning")).toBeLessThan(at("How it is calculated"));
    expect(at("How it is calculated")).toBeLessThan(at("Observations (n)"));
    expect(at("Observations (n)")).toBeLessThan(at("Freshness"));
    expect(at("Freshness")).toBeLessThan(at("Coverage"));
    expect(at("Coverage")).toBeLessThan(at("Provenance and SQL"));
    expect(at("Provenance and SQL")).toBeLessThan(at("The SQL"));
    expect(at("The SQL")).toBeLessThan(at("Where this number comes from"));
  });

  it("explains each metric's own coverage denominator", async () => {
    const spacing = (await open("within_band")).dialog;
    expect(within(spacing).getByTestId("coverage-line")).toHaveTextContent(/over the gaps the timetable scheduled/);
    cleanup();
    const onTime = (await open("on_time")).dialog;
    expect(within(onTime).getByTestId("coverage-line")).toHaveTextContent(/over all scheduled trip stops/);
    cleanup();
    const trip = (await open("trip_time")).dialog;
    expect(within(trip).getByTestId("coverage-line")).toHaveTextContent(/over the scheduled trips/);
  });

  it("shows freshness from the export time with the shared status", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-29T17:20:00Z"));
    try {
      const { dialog } = await open("within_band");
      expect(within(dialog).getByTestId("freshness-line")).toHaveTextContent(/^updated 20 min ago$/);
      cleanup();
      vi.setSystemTime(new Date("2026-11-29T19:00:00Z"));
      const later = (await open("within_band")).dialog;
      expect(within(later).getByTestId("freshness-line")).toHaveTextContent("updated 2 h ago (delayed)");
    } finally {
      vi.useRealTimers();
    }
  });

  it("the lineage is collapsed by default and walks the chain from the provenance fields", async () => {
    const { user, dialog } = await open("within_band");
    const lineage = within(dialog).getByTestId("lineage");
    expect(lineage).not.toHaveAttribute("open");
    await user.click(within(lineage).getByText("Where this number comes from"));
    expect(lineage).toHaveAttribute("open");
    const steps = [...lineage.querySelectorAll("li")].map((li) => li.getAttribute("data-step"));
    expect(steps).toEqual(["mbta", "raw", "curated", "model", "published"]);
    expect(within(lineage).getByText(/Captured up to 11:30 ET/)).toBeInTheDocument();
    expect(lineage.querySelector('[data-step="model"]')).toHaveTextContent("agg_headway_window, metric version 4");
    expect(lineage.querySelector('[data-step="model"]')).toHaveTextContent("fct_headways v3, fct_reconstructed_arrivals v3");
    const published = lineage.querySelector('[data-step="published"]')!;
    expect(published).toHaveTextContent("run 01234567 · exported 12:00 ET · data as of 11:30 ET");
    expect(within(published as HTMLElement).getByRole("link", { name: "a6401e9" })).toHaveAttribute("href", expect.stringMatching(/\/commit\/a6401e9b/));
  });

  it("says what the export does not record instead of inventing it", async () => {
    const { dialog } = await open("within_band", null);
    const lineage = within(dialog).getByTestId("lineage");
    expect(lineage).toHaveTextContent("Capture window not recorded in this export.");
    expect(lineage).toHaveTextContent("metric version not recorded");
    expect(lineage).toHaveTextContent("No run recorded in this export.");
  });

  it("keeps provenance and SQL closed on a phone and open on a wide screen", async () => {
    const mm = (wide: boolean) => vi.stubGlobal("matchMedia", (q: string) => ({ matches: wide && q.includes("640"), media: q, addEventListener() {}, removeEventListener() {} }));
    mm(false);
    expect((await open("within_band")).dialog.querySelector('[data-testid="provenance-box"]')).not.toHaveAttribute("open");
    cleanup();
    mm(true);
    expect((await open("within_band")).dialog.querySelector('[data-testid="provenance-box"]')).toHaveAttribute("open");
    vi.unstubAllGlobals();
  });
});

describe("withheld figures explain themselves in the same sheet", () => {
  it("a withheld card opens the sheet with a Why withheld section and no value", async () => {
    const user = userEvent.setup();
    render(
      <>
        <MeasuredButton cell={{ value: 61, coverage_pct: 35, withheld_reason: "coverage 35% is below 50%" }} unit="pct0" info={{ k: "within_band", line: "Red", n: 12 }} />
        <MetricPopover />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "Why there is no figure" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByTestId("why-withheld")).toHaveTextContent("at least 50%");
    expect(within(dialog).getByTestId("why-withheld")).toHaveTextContent("coverage 35% is below 50%");
    expect(dialog.textContent).not.toMatch(/61\s*%/);
    expect(within(dialog).getByTestId("coverage-line")).toHaveTextContent("35%");
  });
});
