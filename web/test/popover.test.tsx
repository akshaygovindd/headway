import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { MetricPopover } from "@/components/MetricPopover";
import { Metric } from "@/components/trust";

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
      <MetricPopover />
    </>
  );
}

describe("How this was measured popover", () => {
  it("opens with Enter, shows the definition, n, coverage, window, exclusions and links", async () => {
    const user = userEvent.setup();
    render(<Page />);
    const trigger = screen.getByRole("button", { name: "87%" });
    trigger.focus();
    await user.keyboard("{Enter}");
    const dialog = screen.getByRole("dialog", { name: /Blue Line: evenly spaced/ });
    expect(dialog).toHaveAttribute("open");
    expect(dialog).toHaveTextContent("0.5 to 1.5 times the scheduled gap");
    expect(dialog).toHaveTextContent("412");
    expect(dialog).toHaveTextContent("77% of scheduled trips observed");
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
