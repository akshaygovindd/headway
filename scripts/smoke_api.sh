#!/usr/bin/env bash
# Smoke-test a deployed (or local) metric API: every endpoint, its status, its schema and its provenance.
#
#   scripts/smoke_api.sh <api base url> [--origin <site origin>] [--allow-not-available] [--timeout 20]
#
# The endpoint list comes from the API's own /openapi.json, so an endpoint added later is smoked
# without editing this file. For each GET /v1 path (a line path for Red and Green-B) it checks:
#   status        200 (with --allow-not-available a 404 `not_available` with its documented body also
#                 passes: an export that lacks a Release 4 table, shown as "not published")
#   schema        the body validates against the response schema of /openapi.json (types, required
#                 fields, enums), and the envelope has data, coverage, freshness, status, provenance
#   provenance    tables, definition, metrics_md and served_from present; exported_at, run_id and the
#                 freshness age present (a missing run_id or git_sha is a warning: an old export)
#   status field  one of fresh, delayed, stale, withheld, unavailable
#   caching       Cache-Control public, max-age on a 200; no-store on an error
# and, once: an unknown line is 422, a request over 2 KiB is 413, an unknown path is 404, /docs
# answers, and with --origin the CORS header allows exactly that origin and not a stranger's.
# Exit 0 only when nothing failed. Needs python3 (standard library only); no credentials.
set -euo pipefail
[ $# -ge 1 ] || { sed -n 2,19p "$0" | sed 's/^# \{0,1\}//'; exit 2; }
exec python3 - "$@" <<'PY'
import json
import sys
import urllib.error
import urllib.request
from urllib.parse import quote

args = sys.argv[1:]
base = args[0].rstrip("/")
origin = None
allow_missing = False
timeout = 20.0
i = 1
while i < len(args):
    if args[i] == "--origin":
        origin = args[i + 1]
        i += 2
    elif args[i] == "--allow-not-available":
        allow_missing = True
        i += 1
    elif args[i] == "--timeout":
        timeout = float(args[i + 1])
        i += 2
    else:
        sys.exit(f"unknown option {args[i]}")

STATUSES = {"fresh", "delayed", "stale", "withheld", "unavailable"}
fails = warns = passes = 0


def get(path, headers=None):
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, urllib.request.Request(base).headers, str(exc).encode()


def report(kind, name, detail=""):
    global fails, warns, passes
    if kind == "FAIL":
        fails += 1
    elif kind == "WARN":
        warns += 1
    else:
        passes += 1
    print(f"{kind:<5} {name}" + (f"  {detail}" if detail else ""))


def resolve(schema, spec):
    while "$ref" in schema:
        node = spec
        for part in schema["$ref"].removeprefix("#/").split("/"):
            node = node[part]
        schema = node
    return schema


def validate(value, schema, spec, where, errors):
    schema = resolve(schema, spec)
    if "anyOf" in schema or "oneOf" in schema:
        options = schema.get("anyOf") or schema["oneOf"]
        trials = []
        for option in options:
            e = []
            validate(value, option, spec, where, e)
            if not e:
                return
            trials.append(e)
        errors.append(trials[0][0] if trials else f"{where}: no option matched")
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: {value!r} not in {schema['enum']}")
        return
    kind = schema.get("type")
    ok = {
        None: True, "object": isinstance(value, dict), "array": isinstance(value, list),
        "string": isinstance(value, str), "boolean": isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "null": value is None,
    }.get(kind, True)
    if not ok:
        errors.append(f"{where}: {type(value).__name__} is not {kind}")
        return
    if kind == "object":
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{where}: missing {key}")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                validate(value[key], sub, spec, f"{where}.{key}", errors)
    elif kind == "array" and "items" in schema:
        for n, item in enumerate(value[:50]):
            validate(item, schema["items"], spec, f"{where}[{n}]", errors)


def check_envelope(path, status, headers, body, spec, schema):
    doc = json.loads(body)
    errors = []
    if schema:
        validate(doc, schema, spec, "$", errors)
    for key in ("data", "coverage", "freshness", "status", "provenance"):
        if key not in doc:
            errors.append(f"envelope: missing {key}")
    if doc.get("status") not in STATUSES:
        errors.append(f"status {doc.get('status')!r} is not one of {sorted(STATUSES)}")
    prov = doc.get("provenance") or {}
    about_tables = path not in ("/v1/meta", "/v1/metrics")  # these two answer from code, not tables
    for key in ("tables", "definition", "metrics_md", "served_from"):
        if key not in prov or (about_tables and not prov[key]):
            errors.append(f"provenance.{key} is {'missing' if key not in prov else 'empty'}")
    if prov.get("served_from") not in ("cache", "remote"):
        errors.append(f"provenance.served_from is {prov.get('served_from')!r}")
    if not prov.get("exported_at"):
        errors.append("provenance.exported_at is empty")
    if not isinstance(doc.get("freshness", {}).get("age_minutes"), (int, float)):
        errors.append("freshness.age_minutes is not a number")
    if not headers.get("Cache-Control", "").startswith("public, max-age="):
        errors.append(f"Cache-Control is {headers.get('Cache-Control')!r}")
    return doc, errors


status, headers, body = get("/openapi.json")
if status != 200:
    sys.exit(f"FAIL  GET /openapi.json -> {status}: cannot list the endpoints")
spec = json.loads(body)
paths = sorted(p for p, ops in spec["paths"].items() if p.startswith("/v1") and "get" in ops)
report("PASS", "/openapi.json", f"{len(paths)} /v1 endpoints")

for template in paths:
    variants = [template]
    if "{line}" in template:
        variants = [template.replace("{line}", line) for line in ("Red", "Green-B")]
    for path in variants:
        query = ""
        status, headers, body = get(path + query)
        label = f"GET {path}{query}"
        schema = (
            spec["paths"][template]["get"]["responses"].get("200", {})
            .get("content", {}).get("application/json", {}).get("schema")
        )
        if status == 404 and allow_missing:
            try:
                doc = json.loads(body)
            except ValueError:
                doc = {}
            if doc.get("error") == "not_available" and doc.get("status") == "unavailable" and "tables_in_export" in doc:
                report("PASS", label, "not published (404 not_available)")
            else:
                report("FAIL", label, f"404 without the documented body: {body[:80]!r}")
            continue
        if status != 200:
            report("FAIL", label, f"status {status}: {body[:100]!r}")
            continue
        try:
            doc, errors = check_envelope(path, status, headers, body, spec, schema)
        except ValueError:
            report("FAIL", label, "the body is not JSON")
            continue
        if errors:
            report("FAIL", label, "; ".join(errors[:3]))
            continue
        warn = [k for k in ("run_id", "git_sha") if not doc["provenance"].get(k)]
        if doc["provenance"].get("release_id") is None:
            warn.append("release_id")
        report("WARN" if warn else "PASS", label, f"status {doc['status']}" + (f"; provenance lacks {', '.join(warn)}" if warn else ""))
        if path.endswith("/trip-time-budget"):  # the stations of this line, then a pair of them
            stations = (doc.get("data") or {}).get("stations") or []
            if len(stations) >= 2:
                pair = f"?from={stations[0]['id']}&to={stations[1]['id']}"
                status, headers, body = get(path + pair)
                if status == 200:
                    _, errors = check_envelope(path, status, headers, body, spec, schema)
                    report("FAIL" if errors else "PASS", f"GET {path}{pair}", "; ".join(errors[:3]))
                else:
                    report("WARN", f"GET {path}{pair}", f"status {status} (the first two stations may not share a trip)")

# Failure behaviour of a deployed API.
status, headers, body = get("/v1/lines/Purple/reliability")
ok = status == 422 and json.loads(body).get("error") == "validation_error"
report("PASS" if ok else "FAIL", "unknown line is 422 validation_error", f"got {status}")
status, headers, body = get("/v1/slo?x=" + "a" * 2200)
report("PASS" if status == 413 else "FAIL", "a request over 2 KiB is 413", f"got {status}")
status, *_ = get("/v1/no-such-endpoint")
report("PASS" if status == 404 else "FAIL", "an unknown path is 404", f"got {status}")
status, *_ = get("/docs")
report("PASS" if status == 200 else "FAIL", "/docs answers", f"got {status}")
status, headers, _ = get("/v1/lines/Purple/reliability")
report("PASS" if headers.get("Cache-Control") == "no-store" else "FAIL", "an error is not cached", headers.get("Cache-Control", "no header"))

if origin:
    _, headers, _ = get("/v1/meta", {"Origin": origin})
    allowed = headers.get("Access-Control-Allow-Origin")
    report("PASS" if allowed == origin else "FAIL", f"CORS allows {origin}", f"Access-Control-Allow-Origin: {allowed}")
    _, headers, _ = get("/v1/meta", {"Origin": "https://not-the-site.example"})
    stranger = headers.get("Access-Control-Allow-Origin")
    report("PASS" if stranger in (None, "") else "FAIL", "CORS refuses another origin", f"Access-Control-Allow-Origin: {stranger}")

print(f"\n{passes} passed, {warns} warnings, {fails} failed ({base})")
sys.exit(1 if fails else 0)
PY
