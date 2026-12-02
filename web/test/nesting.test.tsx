import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PAGES, shell, stubFixtureApi } from "./helpers";

// Invalid nesting (a <div> or <details> in a <p>, an <a> in an <a>, a block in a <button>) makes the
// browser's parser re-nest the server HTML, and React then throws a hydration error (#418) on the
// live page. React's dev build names every such case when it builds the element, so any page that
// renders one fails here, before a build.
vi.setConfig({ testTimeout: 15000 });
beforeEach(stubFixtureApi);
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  cleanup();
});

describe("no page nests elements the HTML parser would move", () => {
  for (const page of PAGES) {
    it(page.name, async () => {
      const errors: string[] = [];
      vi.spyOn(console, "error").mockImplementation((...a: unknown[]) => void errors.push(a.map(String).join(" ")));
      render(await shell(await page.load()));
      expect(errors.filter((e) => /cannot be a descendant|cannot contain|validateDOMNesting|hydrat|not a valid child/i.test(e))).toEqual([]);
    });
  }
});
