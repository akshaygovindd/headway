// Full-page screenshots of the pages the redesign changes, from a built site in `dir`, served over the
// mock API (no network): node scripts/redesign-shots.mjs <label> [dir=.]  -> .local/redesign/<label>-<page>-<width>.png
import { spawn } from "node:child_process";
import { mkdirSync } from "node:fs";
import { chromium } from "@playwright/test";
import { startMockApi } from "./mock-api.mjs";

const [label = "after", dir = "."] = process.argv.slice(2);
const out = new URL("../../.local/redesign/", import.meta.url).pathname;
mkdirSync(out, { recursive: true });
const api = await startMockApi(0);
const env = { ...process.env, HEADWAY_API_URL: `http://127.0.0.1:${api.address().port}` };
const port = 3990 + Math.floor(Math.random() * 9);
const next = spawn("npx", ["next", "start", "-p", String(port), "-H", "127.0.0.1"], { cwd: dir, env, stdio: "ignore" });
await new Promise((r) => setTimeout(r, 5000));
const browser = await chromium.launch();
const pages = [["home", "/"], ["red", "/lines/Red"], ["pipeline", "/pipeline"]];
for (const width of [375, 1440]) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 } });
  const page = await ctx.newPage();
  for (const [name, path] of pages) {
    await page.goto(`http://127.0.0.1:${port}${path}`, { waitUntil: "networkidle" });
    const file = `${out}${label}-${name}-${width}.png`;
    await page.screenshot({ path: file, fullPage: true });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    console.log(file, overflow ? "HORIZONTAL SCROLL" : "ok");
  }
  await ctx.close();
}
await browser.close();
next.kill();
api.close();
process.exit(0);
