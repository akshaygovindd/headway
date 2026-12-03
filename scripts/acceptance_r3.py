"""Report PASS / FAIL / MANUAL for the Release 3 acceptance criteria C1-C13.

Uses the repository (tests, docs, dbt and ml sources), the public gold over HTTPS and, when
credentials are available, read-only AWS (Lambda get-configuration, CloudWatch describe/get, S3
list/get). It never changes AWS and writes nothing. Run with `make acceptance-r3`.

The criteria are those of the Release 3 spec, written before the build (see docs/DEPLOY.md,
"Release 3 sign-off"):

  C1  forecast examples use only information available at prediction time (leakage test on
      shifted features passes)
  C2  all three baselines and LightGBM are scored on identical examples; MBTA's prediction shown
      as a labelled reference
  C3  time-based expanding backtests only; fold boundaries logged; no random split anywhere
  C4  MAE and RMSE by line x horizon, normal vs alert-active, with fold spread, in MLflow and gold
  C5  training gate enforced (>= 21 service days of coverage >= 70%, >= 3 of them Saturdays or
      Sundays); page shows baselines only
      until passed
  C6  result reported honestly: if LightGBM loses to the best baseline, the page and README say
      so with the margin (MANUAL until the gate passes)
  C7  incidents detected in SQL; summaries pass the blocking number check or fall back to the
      template; rejections counted
  C8  analyst uses only the five read-only tools over public gold; input validation, limits,
      timeouts and audit logging tested
  C9  eval suite (40 questions) meets thresholds: numeric >= 90%, unsupported claims <= 2%,
      refusals 100% where required, p90 <= 10 s (reads the latest docs/EVALS.md; MANUAL if never
      run with a real key)
  C10 every analyst answer shows SQL, definition, comparison period, coverage, freshness, sources
  C11 LLM spend capped; daily/session budgets enforced; cached examples work with zero LLM calls
  C12 alert classifier pilot reported with P/R/macro-F1 and confusion matrix vs the rule baseline
  C13 alert vs reality: matching rule documented, unmatched counts shown with the hand-check
      results (>= 10 of each kind recorded in MEASUREMENTS.md)

A second section, "Additional checks", is the production soak after the R3 switch-on. Exit status
is 1 if any check FAILs; MANUAL does not fail the run. `--skip-e2e` leaves out `make e2e`'s
leakage run (C1 is then MANUAL).
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acceptance as r1  # noqa: E402
import acceptance_r2 as r2  # noqa: E402

ROOT = r1.ROOT
Result = tuple[str, str]
TRANSFORM_FUNCTION = "headway-transform"
TRAIN_ALARM = "headway-train-errors"
MIN_HANDCHECK_ROWS = 10
HANDCHECK_KINDS = ("matched incident", "unmatched incident", "unmatched alert")
FEATURES = ("rolling_median_30m", "rolling_median_60m", "headway_share", "alert", "skipped_share")
# Alarm transitions since the R3 switch-on that are understood (same shape as acceptance_r2):
# an alarm with no entry here is unexplained until a commit adds its cause.
KNOWN_CAUSES: dict[str, list[r2.Cause]] = {
    "headway-arrival-coverage-low": [
        (
            datetime(2026, 12, 3, 18, 0, tzinfo=UTC),
            datetime(2026, 12, 4, 0, 0, tzinfo=UTC),
            "3 Dec 13:29 ET midday Blue and Orange dip, MBTA disruption: Blue alert 1048782 "
            "(disabled train at Airport, 10:20-13:22 ET), Orange alert 1048772 (signal problem, "
            "09:55-14:58 ET), both OTHER_EFFECT so not flagged as disruption; Blue trips cancelled "
            "in the feed (20 of 56) with ADDED replacements excluded by design, own-id trips "
            "85-94 min after the timetable dropped by the one-hour cut; capture healthy; 8 Blue "
            "trips remain unexplained (INCIDENTS.md, 'Arrival coverage alarm on 2 and 3 Dec')",
        )
    ]
}
# Transitions with a recorded investigation but no accepted cause do NOT clear X4; the detail only
# points at the record. Move an entry to KNOWN_CAUSES once the cause is accepted.
UNDER_INVESTIGATION: dict[str, tuple[datetime, datetime, str]] = {}
WRITES = r"boto3|s3://|\b(insert|update|delete|drop|create|copy)\s+(into|table|from)\b"
RANDOM_SPLIT = re.compile(
    r"train_test_split|ShuffleSplit|\bKFold\b|StratifiedKFold|shuffle\s*=\s*True|"
    r"\.sample\(\s*frac|random_split"
)


def read(path: str) -> str:
    return str((ROOT / path).read_text())


def sh(cmd: list[str], cwd: Path = ROOT, timeout: int = 1800) -> tuple[bool, str]:
    """(ok, all output); no credentials needed by anything run here."""
    env = {k: v for k, v in os.environ.items() if k not in {"VIRTUAL_ENV", "UV_PROJECT"}}
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return proc.returncode == 0, proc.stdout + proc.stderr


def ml_pytest(*args: str) -> Result:
    ok, out = sh(["uv", "run", "pytest", "-q", *args], cwd=ROOT / "ml")
    lines = [x for x in out.strip().splitlines() if not x.startswith("warning:")]
    return ("PASS" if ok else "FAIL"), (lines[-1] if lines else "")


def root_pytest(*args: str, group: str | None = None) -> Result:
    state, last = r1.pytest_result(*args, group=group)
    return state, last


def gate(results: list[Result]) -> str:
    return r2.worst(results)


def with_tests(tests: list[Result], facts: list[Result]) -> Result:
    """Static facts and test runs together: the worst state, every detail."""
    state = gate([*tests, *facts])
    return state, "; ".join(d for _, d in [*facts, *tests] if d)


# --- live gold -----------------------------------------------------------------------------


def live_gate() -> tuple[list[dict[str, Any]] | None, str]:
    """Rows of the public agg_forecast_gate_status, or None when R3 is not published."""
    try:
        t = r1.gold("agg_forecast_gate_status")
    except OSError:
        return None, "agg_forecast_gate_status is not in public gold (R3 not switched on)"
    rows = [dict(zip(t, v, strict=True)) for v in zip(*t.values(), strict=True)]
    passed = sorted(str(r["line"]) for r in rows if r.get("gate_passed"))
    days = ", ".join(f"{r['line']} {r['n_days']}" for r in rows)
    return rows, f"live gate: passed {passed or 'no line'}; service days {days or 'none'}"


# --- C checks ------------------------------------------------------------------------------


def c1(e2e: tuple[bool, str] | None) -> Result:
    yml = read("dbt/headway/models/intermediate/_unit_tests.yml")
    names = re.findall(r"- name: (forecast_\w+)", yml)
    missing = [f for f in FEATURES if not any(f in n for n in names)]
    wired = "scripts/leakage_check.py" in read("scripts/e2e.py")
    if missing or not wired:
        return "FAIL", f"features without a dbt leakage unit test: {missing}; e2e runs it: {wired}"
    fact = f"dbt unit tests for all {len(FEATURES)} features; scripts/leakage_check.py is in e2e"
    if e2e is None:
        return "MANUAL", f"{fact}; run make e2e and record 'leakage check passed' (--skip-e2e)"
    ok, out = e2e
    m = re.search(r"leakage check passed: .*", out)
    if ok and m:
        return "PASS", f"{fact}; make e2e: {m.group(0)}"
    tail = out.strip().splitlines()[-1] if out.strip() else ""
    return "FAIL", f"{fact}; make e2e failed or did not run the check: {tail}"


def c2() -> Result:
    text = read("ml/headway_ml/baselines.py")
    methods = re.search(r"METHODS = \[(.*?)\]", text)
    refs = re.search(r"REFERENCES = \{(.*?)\}", text)
    names = [x.strip() for x in methods.group(1).split(",")] if methods else []
    ref = [x.strip() for x in refs.group(1).split(",")] if refs else []
    baselines = [n for n in names if n not in ref]
    label = "reference, not a baseline" in read("app/lib/forecast.py")
    facts = [
        (
            "PASS" if len(baselines) == 3 and ref == ["MBTA"] and label else "FAIL",
            f"{len(baselines)} baselines + MBTA as labelled reference (page label: {label}); "
            "LightGBM joins the same rows",
        )
    ]
    tests = [
        ml_pytest(
            "tests/test_backtest.py", "-k", "strict or fallback or model_comparison or paired"
        )
    ]
    return with_tests(tests, facts)


def c3() -> Result:
    hits: list[str] = []
    for path in sorted((ROOT / "ml/headway_ml").glob("*.py")):
        if path.name == "alert_classifier.py":
            continue
        if RANDOM_SPLIT.search(path.read_text()):
            hits.append(path.name)
    for path in sorted((ROOT / "dbt/headway/models").rglob("*forecast*.sql")):
        if re.search(r"\brandom\s*\(", path.read_text()):
            hits.append(path.name)
    logged = all(
        "folds.describe" in read(f)
        for f in ("ml/headway_ml/backtest.py", "ml/headway_ml/train_handler.py")
    )
    classifier = bool(RANDOM_SPLIT.search(read("ml/headway_ml/alert_classifier.py")))
    facts = [
        (
            "FAIL" if hits else "PASS",
            f"random split in {hits}" if hits else "no random split in the forecast code",
        ),
        (
            "PASS" if logged else "FAIL",
            f"fold boundaries logged to MLflow by backtest and training: {logged}",
        ),
    ]
    if classifier:
        facts[0] = (
            facts[0][0],
            facts[0][1] + "; exception: alert_classifier.py (a text classifier, not a forecast) "
            "uses seeded stratified k-fold with shuffling",
        )
    tests = [
        ml_pytest("tests/test_backtest.py", "-k", "fold"),
        ml_pytest("tests/test_train_handler.py"),
    ]
    return with_tests(tests, facts)


def c4() -> Result:
    sql = read("dbt/headway/models/marts/agg_forecast_backtest.sql")
    cols = ["line", "horizon_min", "period_type", "mae", "rmse", "fold_mae_min", "fold_mae_max",
            "fold_mae_std"]  # fmt: skip
    absent = [c for c in cols if c not in sql]
    tracking = read("ml/headway_ml/tracking.py")
    mlflow_ok = all(k in tracking for k in ('"rmse"', "fold_mae_std", "period_type"))
    facts = [
        (
            "FAIL" if absent else "PASS",
            f"gold model lacks {absent}"
            if absent
            else "gold model has line, horizon, period_type, MAE, RMSE, fold spread",
        ),
        ("PASS" if mlflow_ok else "FAIL", f"MLflow logs period and fold spread: {mlflow_ok}"),
    ]
    tests = [ml_pytest("tests/test_backtest.py", "-k", "period_types or mlflow")]
    state, detail = with_tests(tests, facts)
    if state != "PASS":
        return state, detail
    try:
        live = bool(r1.gold("agg_forecast_backtest").get("line"))
    except OSError:
        live = False
    if not live:
        return "MANUAL", (
            f"{detail}; agg_forecast_backtest is not in public gold because no line has passed "
            "the gate: record MLflow run id and the gold row count after the first pass"
        )
    return "PASS", f"{detail}; agg_forecast_backtest is in public gold"


def c5(gate_note: str) -> Result:
    dbt = read("dbt/headway/dbt_project.yml")
    block = dbt[dbt.index("forecast_gate:") :][:200]
    got = {k: int(v) for k, v in re.findall(r"(min_\w+):\s*(\d+)", block)}
    ok = (
        got.get("min_days") == 21
        and got.get("min_coverage_pct") == 70
        and got.get("min_weekend_days") == 3
    )
    facts = [
        (
            "PASS" if ok else "FAIL",
            f"dbt gate {got}: 21 days, 3 of them weekend days, 70 % coverage required",
        ),
        ("PASS", gate_note),
    ]
    tests = [
        ml_pytest("tests/test_train.py", "tests/test_train_handler.py", "-k", "gate"),
        ml_pytest("tests/test_backtest.py", "-k", "gate or withheld or only_for_lines"),
        root_pytest("app/tests/test_forecast_page.py", group="app"),
    ]
    return with_tests(tests, facts)


def c6(gate_rows: list[dict[str, Any]] | None) -> Result:
    page = root_pytest(
        "app/tests/test_forecast_page.py", "-k", "honest or no_backtest", group="app"
    )
    passed = [r for r in (gate_rows or []) if r.get("gate_passed")]
    if not passed:
        return "MANUAL", (
            "no line has passed the gate, so there is no result to report; the page's win, lose "
            f"and tie banners are tested ({page[0]}). When a line passes: record the margin and "
            "check the page and README state it"
        )
    readme = read("README.md")
    stated = re.search(
        r"(?i)lightgbm[^.\n]*(loses|lost|beats|beat|no significant)[^.\n]*\d", readme
    )
    if not stated or page[0] != "PASS":
        return (
            "FAIL",
            f"a line passed the gate; README states the margin: {bool(stated)}; "
            f"page tests {page[0]}",
        )
    return "PASS", f"README: {stated.group(0)[:120]}; page tests {page[0]}"


def c7() -> Result:
    sql = (ROOT / "dbt/headway/models/marts/fct_incidents.sql").exists()
    counted = "incident_llm_rejections" in read("dbt/headway_transform/incident_summaries.py")
    facts = [
        (
            "PASS" if sql and counted else "FAIL",
            f"fct_incidents is a dbt SQL model: {sql}; rejections counted: {counted}",
        )
    ]
    tests = [
        root_pytest(
            "tests/unit/test_incident_numcheck.py",
            "tests/unit/test_incident_summaries.py",
            "tests/unit/test_incident_evidence_shape.py",
        )
    ]
    return with_tests(tests, facts)


def c8() -> Result:
    tools = read("src/headway_mcp/tools.py")
    m = re.search(r"TOOL_NAMES = \((.*?)\)", tools, re.S)
    names = re.findall(r'"(\w+)"', m.group(1)) if m else []
    bad = [
        f for f in ("runner", "tools", "analyst")
        if re.search(WRITES, read(f"src/headway_mcp/{f}.py"), re.I)
    ]  # fmt: skip
    facts = [
        (
            "PASS" if len(names) == 5 and not bad else "FAIL",
            f"{len(names)} tools {names}; no AWS or write statement in {bad or 'the analyst code'}",
        )
    ]
    tests = [root_pytest("tests/unit/test_mcp_tools.py", "tests/unit/test_analyst.py")]
    return with_tests(tests, facts)


def c9() -> Result:
    questions = len(re.findall(r"(?m)^- id:", read("evals/questions.yaml")))
    path = ROOT / "docs/EVALS.md"
    if not path.exists():
        return "MANUAL", (
            f"{questions} questions defined; docs/EVALS.md does not exist: no real-key run yet. "
            "Run OPENAI_API_KEY=... make evals and commit the report"
        )
    text = path.read_text()
    if "FAKE RUN" in text or "PARTIAL RUN" in text:
        return "MANUAL", "docs/EVALS.md is a fake or partial run; run the full eval with a real key"

    def value(label: str) -> float | None:
        m = re.search(rf"\| {label}[^|]*\| ([\d.]+)", text)
        return float(m.group(1)) if m else None

    numeric, unsupported = value("Numeric correctness"), value("Unsupported claims")
    refusal, p90 = value("Refusal correctness"), value("p90 latency")
    if None in (numeric, unsupported, refusal, p90):
        return "FAIL", "docs/EVALS.md has no readable thresholds table"
    assert (
        numeric is not None and unsupported is not None and refusal is not None and p90 is not None
    )
    detail = f"numeric {numeric} %, unsupported {unsupported} %, refusal {refusal} %, p90 {p90} s"
    ok = numeric >= 90 and unsupported <= 2 and refusal >= 100 and p90 <= 10 and questions == 40
    return ("PASS" if ok else "FAIL"), f"{questions} questions; {detail}"


def c10() -> Result:
    prov = read("src/headway_mcp/tools.py")
    keys = ("sql", "definition", "comparison_period", "coverage_pct", "freshness", "tables")
    missing = [k for k in keys if f'"{k}"' not in prov]
    facts = [
        (
            "FAIL" if missing else "PASS",
            f"provenance lacks {missing}"
            if missing
            else "provenance carries SQL, definition, period, coverage, freshness, tables",
        )
    ]
    tests = [root_pytest("app/tests/test_analyst_page.py", "-k", "provenance", group="app")]
    return with_tests(tests, facts)


def c11() -> Result:
    cap = "--max-cost" in read("evals/run.py")
    facts = [("PASS" if cap else "FAIL", f"eval spend cap (--max-cost): {cap}")]
    tests = [
        root_pytest(
            "tests/unit/test_mcp_budget_examples.py",
            "tests/unit/test_incident_summaries.py",
            "-k",
            "budget or admit or cap or examples or env",
        ),
        root_pytest(
            "app/tests/test_analyst_page.py",
            "-k",
            "without_a_key or session_limit or daily_budget",
            group="app",
        ),
    ]
    return with_tests(tests, facts)


def c12() -> Result:
    path = ROOT / "docs/ALERT_CLASSIFIER.md"
    if not path.exists():
        return (
            "MANUAL",
            "docs/ALERT_CLASSIFIER.md not generated: label alerts, make alert-classifier",
        )
    text = path.read_text()
    row = next((ln for ln in text.splitlines() if ln.startswith("| Rule baseline")), "")
    summary = re.fullmatch(r"\|[^|]*\|\s*(\d+)%\s*\|\s*(\d+)%\s*\|\s*(\d+)%\s*\|.*", row)
    confusion = text.count("Confusion matrix")
    rows = re.search(r"Rows: (\d+)", text)
    facts = [
        (
            "PASS" if summary and confusion >= 2 else "FAIL",
            f"rule baseline P/R/F1 {'/'.join(summary.groups()) + ' %' if summary else 'missing'}; "
            f"{confusion} confusion matrices; {rows.group(1) if rows else '?'} labelled alerts",
        )
    ]
    tests = [ml_pytest("tests/test_alert_classifier.py")]
    return with_tests(tests, facts)


def handcheck_rows(text: str) -> dict[str, int | None]:
    """Rows reviewed per kind from the MEASUREMENTS table (None while pending)."""
    section = text[text.index("## Alert vs reality: hand check") :]
    out: dict[str, int | None] = {}
    for kind in (*HANDCHECK_KINDS, "matched alert"):
        m = re.search(rf"(?m)^\| {kind} \| (\w+) \|", section)
        if m:
            out[kind] = int(m.group(1)) if m.group(1).isdigit() else None
    return out


def c13() -> Result:
    metrics = read("docs/METRICS.md")
    rule = "### Alert vs reality" in metrics and "widening by 30 minutes" in metrics
    daily = "agg_alert_matching_daily" in read("dbt/headway_transform/publish.py")
    rows = handcheck_rows(read("docs/MEASUREMENTS.md"))
    short = [k for k in HANDCHECK_KINDS if (rows.get(k) or 0) < MIN_HANDCHECK_ROWS]
    facts = [
        (
            "PASS" if rule and daily else "FAIL",
            f"rule documented in METRICS.md: {rule}; unmatched counts exported "
            f"(agg_alert_matching_daily): {daily}",
        )
    ]
    tests = [
        root_pytest("tests/unit/test_alert_handcheck.py"),
        root_pytest("app/tests/test_incidents_page.py", group="app"),
    ]
    state, detail = with_tests(tests, facts)
    if state != "PASS":
        return state, detail
    if short:
        return "MANUAL", (
            f"{detail}; hand check not recorded for {', '.join(short)} (need {MIN_HANDCHECK_ROWS} "
            "each): make alert-handcheck, fill the CSV, record in MEASUREMENTS.md"
        )
    return "PASS", f"{detail}; hand check recorded: {rows}"


# --- additional checks: production soak after the R3 switch-on -----------------------------


def r3_switch_on(lam: Any, since_arg: str | None) -> tuple[datetime | None, str]:
    """When R3 went on: --since, else the transform Lambda's configuration (read-only)."""
    if since_arg:
        return datetime.fromisoformat(since_arg.replace("Z", "+00:00")), "--since"
    if lam is None:
        return None, "no AWS access to read the transform configuration; pass --since"
    try:
        cfg = lam.get_function_configuration(FunctionName=TRANSFORM_FUNCTION)
    except Exception as exc:
        return None, f"cannot read {TRANSFORM_FUNCTION} configuration ({type(exc).__name__})"
    env = cfg.get("Environment", {}).get("Variables", {})
    if env.get("HEADWAY_ENABLE_R3", "").lower() != "true":
        return None, "HEADWAY_ENABLE_R3 is not true on the transform Lambda"
    stamp = cfg["LastModified"].replace("+0000", "+00:00")
    return datetime.fromisoformat(stamp).astimezone(UTC), "transform Lambda LastModified"


def x_train_alarm(cw: Any, since: datetime, now: datetime) -> Result:
    try:
        alarms = cw.describe_alarms(AlarmNames=[TRAIN_ALARM])["MetricAlarms"]
        if not alarms:
            return "FAIL", f"{TRAIN_ALARM} does not exist"
        items: list[dict[str, Any]] = []
        for page in cw.get_paginator("describe_alarm_history").paginate(
            AlarmName=TRAIN_ALARM, HistoryItemType="StateUpdate", StartDate=since, EndDate=now
        ):
            items += page["AlarmHistoryItems"]
    except Exception as exc:
        return "MANUAL", f"cannot read {TRAIN_ALARM}: {type(exc).__name__}"
    fired = r2.alarm_transitions(items)
    state = alarms[0]["StateValue"]
    if fired or state == "ALARM":
        return (
            "FAIL",
            f"{TRAIN_ALARM} went to ALARM {len(fired)} time(s) since switch-on; now {state}",
        )
    return "PASS", f"{TRAIN_ALARM} quiet since {since:%Y-%m-%d %H:%M}Z (now {state})"


def x_r3_tables(now: datetime) -> Result:
    sys.path.insert(0, str(ROOT / "dbt"))
    from headway_transform.publish import R3_GOLD_TABLES

    root = r1.gold_root(r1.base_url())
    missing = []
    for name in R3_GOLD_TABLES:
        try:
            r1.fetch(f"{root}/{name}.parquet")
        except OSError:
            missing.append(name)
    try:
        exported = json.loads(r1.fetch(f"{root}/manifest.json"))["exported_at"]
        age = (now - datetime.fromisoformat(exported.replace("Z", "+00:00"))).total_seconds() / 60
    except (OSError, KeyError, ValueError):
        return "FAIL", "gold manifest not readable"
    if missing:
        return (
            "FAIL",
            f"{len(missing)} of {len(R3_GOLD_TABLES)} R3 tables missing: {', '.join(missing)}",
        )
    detail = f"all {len(R3_GOLD_TABLES)} R3 tables present; gold {age:.0f} min old"
    return ("PASS" if age <= r2.MAX_GOLD_AGE_MIN else "FAIL"), detail


def x_alarms(cw: Any, since: datetime, now: datetime) -> Result:
    items: list[dict[str, Any]] = []
    try:
        for page in cw.get_paginator("describe_alarm_history").paginate(
            AlarmTypes=["MetricAlarm"], HistoryItemType="StateUpdate", StartDate=since, EndDate=now
        ):
            items += [i for i in page["AlarmHistoryItems"] if i["AlarmName"].startswith("headway")]
    except Exception as exc:
        return "MANUAL", f"cannot read alarm history: {type(exc).__name__}"
    transitions = r2.alarm_transitions(items)
    state, detail = r2.judge_alarms(transitions, KNOWN_CAUSES)
    notes = sorted(
        {
            note
            for name, when in transitions
            if (inv := UNDER_INVESTIGATION.get(name)) and inv[0] <= when < inv[1]
            for note in [inv[2]]
        }
    )
    return state, detail + (f" [{'; '.join(notes)}]" if notes else "")


# --- main ----------------------------------------------------------------------------------


def run_e2e() -> tuple[bool, str]:
    return sh(["uv", "run", "--project", "dbt", "python", "scripts/e2e.py"], timeout=3600)


def additional(since: datetime | None, why: str, cw: Any, now: datetime) -> dict[str, Result]:
    if since is None or cw is None:
        note = ("MANUAL", f"R3 soak not measurable yet: {why}")
        return {
            k: note
            for k in (
                "X1 train alarm quiet",
                "X2 transform budget",
                "X3 R3 tables fresh",
                "X4 no unexplained alarms",
            )
        }
    return {
        "X1 train alarm quiet": x_train_alarm(cw, since, now),
        "X2 transform budget": r2.budget(
            r2.metric_max(cw, "TransformDurationSeconds", since, now),
            r2.metric_max(cw, "TransformMemoryUsedPct", since, now),
        ),
        "X3 R3 tables fresh": x_r3_tables(now),
        "X4 no unexplained alarms": x_alarms(cw, since, now),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", help="soak start (UTC ISO), default: the R3 switch-on")
    parser.add_argument("--skip-e2e", action="store_true", help="do not run make e2e (C1 MANUAL)")
    args = parser.parse_args()

    now = datetime.now(UTC)
    s3, cw, _raw, _pub, aws_error = r2.aws_clients()
    lam = None
    if s3 is not None:
        try:
            import boto3

            lam = boto3.client("lambda", region_name=r2.REGION)
        except Exception:
            lam = None
    gate_rows, gate_note = live_gate()
    fns: dict[str, Callable[[], Result]] = {
        "C1": lambda: c1(None if args.skip_e2e else run_e2e()),
        "C2": c2, "C3": c3, "C4": c4,
        "C5": lambda: c5(gate_note), "C6": lambda: c6(gate_rows),
        "C7": c7, "C8": c8, "C9": c9, "C10": c10, "C11": c11, "C12": c12, "C13": c13,
    }  # fmt: skip
    results = {k: fn() for k, fn in fns.items()}

    since, why = r3_switch_on(lam, args.since)
    extra = additional(since, why if since is not None or aws_error is None else aws_error, cw, now)

    r2.table("Release 3 acceptance C1-C13", results, key=lambda n: int(n[1:]))
    r2.table("Additional checks (production soak after the R3 switch-on)", extra)
    if since is not None:
        print(f"\nSoak since {since:%Y-%m-%d %H:%M}Z ({why})")
    print()
    failed = 0
    for label, rows in (("Criteria C1-C13", results), ("Additional checks (not criteria)", extra)):
        counts = {s: sum(1 for r, _ in rows.values() if r == s) for s in r2.COUNT_STATES}
        failed += counts["FAIL"]
        print(f"{label}: " + ", ".join(f"{n} {s}" for s, n in counts.items()))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
