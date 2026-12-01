import { describe, expect, it } from "vitest";
import { WINDOW_HASH_SCRIPT } from "@/components/line/WindowHash";

/** Run the inline script against a tiny DOM: radios, a location and a history. */
function run(hash: string) {
  document.body.innerHTML = '<input type="radio" name="win" id="win-24" checked><input type="radio" name="win" id="win-7">';
  window.history.replaceState(null, "", `/lines/Red${hash}`);
  new Function(WINDOW_HASH_SCRIPT)();
  return { a: document.getElementById("win-24") as HTMLInputElement, b: document.getElementById("win-7") as HTMLInputElement };
}

describe("the 24 h / 7 d choice in the URL", () => {
  it("opens on 7 d for #7d and on 24 h otherwise", () => {
    expect(run("#7d").b.checked).toBe(true);
    expect(run("").a.checked).toBe(true);
    expect(run("#something-else").a.checked).toBe(true);
  });

  it("writes #7d when 7 d is chosen and clears it when 24 h is", () => {
    const { a, b } = run("");
    b.checked = true;
    b.dispatchEvent(new Event("change"));
    expect(window.location.hash).toBe("#7d");
    a.checked = true;
    a.dispatchEvent(new Event("change"));
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/lines/Red");
  });

  it("is rendered by the line page without making the page a client component", async () => {
    const { PAGES, shell } = await import("./helpers");
    const { stubFixtureApi } = await import("./helpers");
    stubFixtureApi();
    const { render } = await import("@testing-library/react");
    const { container } = render(await shell(await PAGES.find((p) => p.name === "/lines/Orange")!.load()));
    expect(container.innerHTML).toContain("win-7");
    expect(container.querySelector("script")?.innerHTML).toContain("#7d");
  });
});
