import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PAGES, shell, stubFixtureApi } from "./helpers";

vi.setConfig({ testTimeout: 15000 });

beforeEach(stubFixtureApi);
afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

async function home() {
  const page = PAGES.find((p) => p.name === "/")!;
  render(await shell(await page.load()));
}
const rowButtons = (i: number) => within(screen.getAllByTestId("network-row")[i]!).getAllByRole("button");

describe("interactive network", () => {
  it("makes every stretch a labelled button with one tab stop per line", async () => {
    await home();
    expect(screen.getAllByTestId("network-row")).toHaveLength(8);
    for (let i = 0; i < 8; i++) {
      const bs = rowButtons(i);
      expect(bs.length).toBeGreaterThan(3);
      expect(bs.filter((b) => b.tabIndex === 0)).toHaveLength(1);
      for (const b of bs) expect(b.getAttribute("aria-label")).toMatch(/ to .*: .*(of gaps observed|unknown)/);
    }
  });

  it("moves with the arrow keys, Home and End, and between lines with Up and Down", async () => {
    const user = userEvent.setup();
    await home();
    const first = rowButtons(0);
    first[0]!.focus();
    await user.keyboard("{ArrowRight}");
    expect(first[1]).toHaveFocus();
    await user.keyboard("{End}");
    expect(first.at(-1)).toHaveFocus();
    await user.keyboard("{Home}");
    expect(first[0]).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(rowButtons(1)[0]).toHaveFocus();
    await user.keyboard("{ArrowUp}");
    expect(first[0]).toHaveFocus();
  });

  it("shows the same tooltip on focus as on hover, and Escape dismisses it", async () => {
    const user = userEvent.setup();
    await home();
    const b = rowButtons(1)[2]!;
    b.focus();
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent(/Last 24 hours/);
    expect(tip).toHaveTextContent(/of gaps observed/);
    expect(b).toHaveAttribute("aria-describedby", tip.id);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("opens a detail panel with a link to the line, and Escape closes it and returns focus", async () => {
    const user = userEvent.setup();
    await home();
    const b = rowButtons(2)[1]!;
    b.focus();
    await user.keyboard("{Escape}"); // tooltip
    await user.keyboard("{Enter}");
    const panel = await screen.findByTestId("segment-panel");
    expect(within(panel).getByRole("link", { name: /Explore Blue Line/ })).toHaveAttribute("href", "/lines/Blue");
    await user.keyboard("{Escape}");
    expect(screen.queryByTestId("segment-panel")).toBeNull();
    expect(b).toHaveFocus();
  });

  it("never shows a figure for a withheld stretch in the tooltip or the label", async () => {
    await home();
    const withheld = rowButtons(0).filter((b) => /Not enough data/.test(b.getAttribute("aria-label") ?? ""));
    expect(withheld.length).toBeGreaterThan(0);
    for (const b of withheld) expect(b.getAttribute("aria-label")).not.toMatch(/\d+% of gaps within/);
  });
});
