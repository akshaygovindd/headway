import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    environment: "jsdom",
    setupFiles: ["./test/setup.ts"],
    include: ["test/**/*.test.{ts,tsx}"],
    exclude: ["e2e/**", "node_modules/**"],
    // Two workers: the page-rendering suites are CPU heavy, and with one worker per core a loaded
    // machine (prepush in a fresh clone, a shared CI runner) starves them past the timeout.
    // The default 5 s test timeout is kept; the slow page suites raise it in their own file.
    maxWorkers: 2,
  },
});
