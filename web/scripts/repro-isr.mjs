// Phase 0a reproduction: does Next keep the last good page when the API starts failing (5xx or 429)
// during an ISR regeneration? Builds against a switchable API, serves the build, flips the API to
// failing, waits past `revalidate`, and fetches the pages again.
//   node scripts/repro-isr.mjs [503|429] [waitSeconds]
import { spawn } from "node:child_process";
import { openSync } from "node:fs";
import { createServer } from "node:http";
import { respond } from "./mock-api.mjs";

const mode = process.argv[2] ?? "503";
const waitS = Number(process.argv[3] ?? 330);
let failing = false;
const api = createServer((req, res) => {
  const url = new URL(req.url ?? "/", "http://localhost");
  if (failing) {
    res.writeHead(Number(mode), { "content-type": "application/json" });
    return res.end(JSON.stringify({ error: "boom" }));
  }
  const { status, body } = respond(url.pathname, url.search);
  res.writeHead(status, { "content-type": "application/json", "cache-control": "no-store" });
  res.end(JSON.stringify(body));
});
await new Promise((r) => api.listen(0, "127.0.0.1", r));
const apiUrl = `http://127.0.0.1:${api.address().port}`;
const env = { ...process.env, HEADWAY_API_URL: apiUrl };
const code = await new Promise((r) => spawn("npx", ["next", "build"], { env, stdio: "ignore" }).on("exit", r));
if (code !== 0) { console.log("build failed"); process.exit(1); }
const port = 3987;
const logfile = openSync(process.env.NEXT_LOG ?? "/tmp/next-start.log", "w");
const next = spawn("npx", ["next", "start", "-p", String(port), "-H", "127.0.0.1"], { env, stdio: ["ignore", logfile, logfile] });
await new Promise((r) => setTimeout(r, 4000));
const pages = ["/", "/lines/Red", "/pipeline", "/lines/Green-B"];
const snap = async (label) => {
  for (const p of pages) {
    const res = await fetch(`http://127.0.0.1:${port}${p}`);
    const html = await res.text();
    console.log(label, p, res.status, `unavailable=${/Data unavailable|data service is unavailable/i.test(html)}`, `bytes=${html.length}`, `cache=${res.headers.get("x-nextjs-cache")}`);
  }
};
await snap("good   ");
failing = true;
console.log(`API now answers ${mode}; waiting ${waitS}s`);
await new Promise((r) => setTimeout(r, waitS * 1000));
await snap("stale1 "); // triggers background regeneration, serves the cached page
await new Promise((r) => setTimeout(r, 20000));
await snap("stale2 "); // after the regeneration has run (and thrown)
await new Promise((r) => setTimeout(r, 5000));
await snap("stale3 ");
next.kill();
api.close();
process.exit(0);
