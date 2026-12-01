import type { Envelope } from "./types";

/** Gold is exported hourly (at :20) and the API caches for 300 s: revalidate in step. */
export const REVALIDATE_S = 300;

export type ApiFailure = {
  ok: false;
  kind: "not_available" | "not_found" | "invalid" | "unavailable";
  status: number | null;
  message: string;
};
export type ApiOk<T> = { ok: true; body: Envelope<T> };
export type ApiResult<T> = ApiOk<T> | ApiFailure;

export function apiBase(): string {
  return (process.env.HEADWAY_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
}

export function failureFor(status: number, body: unknown): ApiFailure {
  const b = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
  const reason = typeof b.reason === "string" ? b.reason : null;
  if (status === 404 && b.error === "not_available") {
    return { ok: false, kind: "not_available", status, message: reason ?? "Not published yet" };
  }
  if (status === 404) return { ok: false, kind: "not_found", status, message: "Not found" };
  if (status === 422 || status === 413) {
    return { ok: false, kind: "invalid", status, message: "The request was not valid" };
  }
  return {
    ok: false,
    kind: "unavailable",
    status,
    message: "The data service is unavailable",
  };
}

/**
 * At most this many requests to the API are in flight at once, per server process. A build or a
 * render fans out dozens of calls (every page, every line); the API's reserved concurrency and its
 * gateway throttle are small, so an unbounded fan-out is answered 429/5xx and pages render "Data
 * unavailable" (the launch incident of 1 Dec, INCIDENTS).
 */
export const MAX_CONCURRENT = 4;
/** One retry after this pause (plus up to as much again, so parallel callers do not retry together). */
export const RETRY_DELAY_MS = 300;

let active = 0;
const waiting: (() => void)[] = [];

async function slot<T>(work: () => Promise<T>): Promise<T> {
  if (active >= MAX_CONCURRENT) await new Promise<void>((go) => waiting.push(go));
  else active += 1;
  try {
    return await work();
  } finally {
    const next = waiting.shift();
    if (next) next(); // hands the slot over: `active` stays the same
    else active -= 1;
  }
}

/**
 * A transient failure of the API (429, 5xx, unreachable) after the one retry. In production the page
 * that asked for the data is not rendered with an error state: it throws, and Next keeps serving the
 * last good page (a regeneration that throws leaves the cached page in place) or fails the build
 * (the previous deployment stays live). Without this a burst that throttled the API baked "Data
 * unavailable" into the cached pages for five minutes (1 Dec, twice). Tests and `next dev` keep the
 * error states: HEADWAY_API_STRICT=1 or 0 overrides.
 */
export class ApiTransientError extends Error {
  constructor(public readonly path: string, public readonly status: number | null) {
    super(`The data service failed for ${path} (${status ?? "unreachable"}); not publishing a page without it`);
    this.name = "ApiTransientError";
  }
}

export function strictMode(): boolean {
  const v = process.env.HEADWAY_API_STRICT;
  if (v === "1") return true;
  if (v === "0") return false;
  return process.env.NODE_ENV === "production";
}

const pending = new Map<string, Promise<ApiResult<unknown>>>();

async function attempt<T>(path: string): Promise<ApiResult<T>> {
  let res: Response;
  try {
    res = await fetch(`${apiBase()}/v1${path}`, {
      next: { revalidate: REVALIDATE_S },
      signal: AbortSignal.timeout(8000),
      headers: { accept: "application/json" },
    });
  } catch {
    return { ok: false, kind: "unavailable", status: null, message: "The data service is unreachable" };
  }
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    if (res.ok) {
      return { ok: false, kind: "unavailable", status: res.status, message: "Unreadable response" };
    }
  }
  if (!res.ok) return failureFor(res.status, body);
  return { ok: true, body: body as Envelope<T> };
}

/** Throttled (429) or failing on the server side (5xx), or not reached at all: worth one more try. */
function retryable(r: ApiResult<unknown>): boolean {
  return !r.ok && (r.status === null || r.status === 429 || r.status >= 500);
}

/**
 * Network errors, timeouts and bad JSON come back as an ApiFailure (a transient one throws in strict
 * mode, see ApiTransientError; 404 and 422 are answers and never throw). Calls are
 * bounded (MAX_CONCURRENT in flight), a 429, 5xx or unreachable answer is retried once after a
 * short pause (the pause holds no slot), and identical requests made while one is in flight share
 * its answer, so a render asks the API for each path once.
 */
export function getApi<T>(path: string): Promise<ApiResult<T>> {
  const shared = pending.get(path);
  if (shared) return shared as Promise<ApiResult<T>>;
  const run = (async (): Promise<ApiResult<T>> => {
    let r = await slot(() => attempt<T>(path));
    if (retryable(r)) {
      await new Promise((go) => setTimeout(go, RETRY_DELAY_MS * (1 + Math.random())));
      r = await slot(() => attempt<T>(path));
    }
    if (!r.ok && retryable(r) && strictMode()) throw new ApiTransientError(path, r.status);
    return r;
  })().finally(() => pending.delete(path));
  pending.set(path, run);
  return run;
}
