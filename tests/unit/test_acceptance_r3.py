"""The Release 3 acceptance checks decide correctly on fakes: no AWS, no network, no test runs."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import acceptance_r3 as r3  # noqa: E402

T0 = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
EVALS = """# Analyst evals

| Measure | Result | Threshold | |
| --- | --- | --- | --- |
| Numeric correctness | {n}% | >= 90% | pass |
| Unsupported claims | {u}% (0 of 90) | <= 2% | pass |
| Refusal correctness (insufficient data, injection) | {r}% | 100% | pass |
| p90 latency | {p} s | <= 10 s | pass |
"""


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals/questions.yaml").write_text("".join(f"- id: q{i}\n" for i in range(40)))
    monkeypatch.setattr(r3, "ROOT", tmp_path)
    return tmp_path


def test_c9_is_manual_until_a_real_report_exists(root: Path) -> None:
    assert r3.c9()[0] == "MANUAL"
    (root / "docs/EVALS.md").write_text("> **FAKE RUN**\n" + EVALS.format(n=100, u=0, r=100, p=1))
    assert r3.c9()[0] == "MANUAL"


@pytest.mark.parametrize(
    ("n", "u", "r", "p", "state"),
    [(95, 1, 100, 6, "PASS"), (89, 1, 100, 6, "FAIL"), (95, 3, 100, 6, "FAIL"),
     (95, 1, 99, 6, "FAIL"), (95, 1, 100, 11, "FAIL")],
)  # fmt: skip
def test_c9_applies_every_threshold(
    root: Path, n: float, u: float, r: float, p: float, state: str
) -> None:
    (root / "docs/EVALS.md").write_text(EVALS.format(n=n, u=u, r=r, p=p))
    assert r3.c9()[0] == state


def test_c1_needs_the_leakage_run_to_say_it_passed() -> None:
    assert r3.c1(None)[0] == "MANUAL"
    assert (
        r3.c1((True, "leakage check passed: 3 prediction times, 9 examples compared"))[0] == "PASS"
    )
    assert r3.c1((True, "e2e passed"))[0] == "FAIL"
    assert r3.c1((False, "leakage check proved nothing"))[0] == "FAIL"


def test_handcheck_rows_pending_and_filled() -> None:
    pending = (
        "## Alert vs reality: hand check\n| matched incident | pending | | |\n"
        "| unmatched incident | pending | | |\n"
    )
    assert r3.handcheck_rows(pending) == {"matched incident": None, "unmatched incident": None}
    filled = pending.replace("pending", "12")
    assert r3.handcheck_rows(filled)["matched incident"] == 12


class FakeLambda:
    def __init__(self, env: dict[str, str]) -> None:
        self.env = env

    def get_function_configuration(self, FunctionName: str) -> dict[str, Any]:  # noqa: N803
        return {
            "Environment": {"Variables": self.env},
            "LastModified": "2026-11-29T12:00:00.000+0000",
        }


def test_switch_on_comes_from_the_lambda_flag_or_since() -> None:
    assert r3.r3_switch_on(FakeLambda({}), None)[0] is None
    assert r3.r3_switch_on(None, None)[0] is None
    assert r3.r3_switch_on(FakeLambda({"HEADWAY_ENABLE_R3": "true"}), None)[0] == T0
    assert r3.r3_switch_on(None, "2026-11-29T12:00:00Z")[0] == T0


class FakeCloudWatch:
    def __init__(self, state: str, history: list[dict[str, Any]]) -> None:
        self.state, self.history = state, history

    def describe_alarms(self, AlarmNames: list[str]) -> dict[str, Any]:  # noqa: N803
        return {"MetricAlarms": [{"StateValue": self.state}]}

    def get_paginator(self, _name: str) -> Any:
        history = self.history

        class P:
            def paginate(self, **_kw: Any) -> list[dict[str, Any]]:
                return [{"AlarmHistoryItems": history}]

        return P()


def _alarm(name: str, at: datetime = T0) -> dict[str, Any]:
    data = json.dumps({"newState": {"stateValue": "ALARM"}})
    return {"AlarmName": name, "Timestamp": at, "HistoryData": data}


def test_train_alarm_must_be_quiet() -> None:
    assert r3.x_train_alarm(FakeCloudWatch("OK", []), T0, T0)[0] == "PASS"
    assert r3.x_train_alarm(FakeCloudWatch("OK", [_alarm(r3.TRAIN_ALARM)]), T0, T0)[0] == "FAIL"
    assert r3.x_train_alarm(FakeCloudWatch("ALARM", []), T0, T0)[0] == "FAIL"


def test_any_alarm_after_switch_on_is_unexplained_until_a_cause_is_added() -> None:
    assert r3.x_alarms(FakeCloudWatch("OK", []), T0, T0)[0] == "PASS"
    assert r3.x_alarms(FakeCloudWatch("OK", [_alarm("headway-feed-errors")]), T0, T0)[0] == "FAIL"


def test_soak_checks_are_manual_before_the_switch_on() -> None:
    out = r3.additional(None, "not enabled", None, T0)
    assert {s for s, _ in out.values()} == {"MANUAL"} and len(out) == 4


def test_c6_is_manual_until_a_line_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(r3, "root_pytest", lambda *a, **k: ("PASS", "ok"))
    assert r3.c6(None)[0] == "MANUAL"
    assert r3.c6([{"line": "Red", "gate_passed": False}])[0] == "MANUAL"
    # a line passed and the README does not state the result: not acceptable
    assert r3.c6([{"line": "Red", "gate_passed": True}])[0] == "FAIL"


def _fake_gold(monkeypatch: pytest.MonkeyPatch, files: dict[str, bytes]) -> None:
    def fetch(url: str) -> bytes:
        if url not in files:
            raise OSError(f"404 {url}")
        return files[url]

    monkeypatch.setattr(r3.r1, "fetch", fetch)
    monkeypatch.setattr(r3.r1, "base_url", lambda: "https://d")


def test_x3_reads_gold_through_the_release_pointer(monkeypatch: pytest.MonkeyPatch) -> None:
    """The old root gold/ layout was last written on 1 Dec; the current release is what counts."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dbt"))
    from headway_transform.publish import R3_GOLD_TABLES

    now = datetime(2026, 12, 3, 19, 0, tzinfo=UTC)
    rel = "https://d/gold/releases/r1"
    fresh = json.dumps({"exported_at": "2026-12-03T18:50:00Z"}).encode()
    stale = json.dumps({"exported_at": "2026-12-01T14:27:00Z"}).encode()
    files = {
        "https://d/gold/current.json": json.dumps({"prefix": "releases/r1"}).encode(),
        f"{rel}/manifest.json": fresh,
        "https://d/gold/manifest.json": stale,  # the old layout, never rewritten
        **{f"{rel}/{n}.parquet": b"x" for n in R3_GOLD_TABLES},
    }
    _fake_gold(monkeypatch, files)
    state, detail = r3.x_r3_tables(now)
    assert state == "PASS", detail
    assert "10 min old" in detail


def test_x3_still_fails_when_the_current_release_is_old(monkeypatch: pytest.MonkeyPatch) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dbt"))
    from headway_transform.publish import R3_GOLD_TABLES

    now = datetime(2026, 12, 3, 19, 0, tzinfo=UTC)
    rel = "https://d/gold/releases/r1"
    files = {
        "https://d/gold/current.json": json.dumps({"prefix": "releases/r1"}).encode(),
        f"{rel}/manifest.json": json.dumps({"exported_at": "2026-12-03T10:00:00Z"}).encode(),
        **{f"{rel}/{n}.parquet": b"x" for n in R3_GOLD_TABLES},
    }
    _fake_gold(monkeypatch, files)
    assert r3.x_r3_tables(now)[0] == "FAIL"


def test_the_3_dec_coverage_alarm_is_explained_but_another_day_is_not() -> None:
    on = datetime(2026, 12, 3, 18, 29, 59, tzinfo=UTC)
    cw = FakeCloudWatch("OK", [_alarm("headway-arrival-coverage-low", on)])
    state, detail = r3.x_alarms(cw, T0, on)
    assert state == "PASS", detail
    assert "8 Blue trips remain unexplained" in detail
    later = datetime(2026, 12, 5, 18, 29, tzinfo=UTC)
    cw = FakeCloudWatch("OK", [_alarm("headway-arrival-coverage-low", later)])
    assert r3.x_alarms(cw, T0, later)[0] == "FAIL"


def test_an_alarm_under_investigation_does_not_clear_x4(monkeypatch: pytest.MonkeyPatch) -> None:
    on = datetime(2026, 12, 3, 18, 29, 59, tzinfo=UTC)
    monkeypatch.setattr(r3, "KNOWN_CAUSES", {})
    monkeypatch.setitem(
        r3.UNDER_INVESTIGATION,
        "headway-arrival-coverage-low",
        (T0, datetime(2026, 12, 4, tzinfo=UTC), "under investigation"),
    )
    cw = FakeCloudWatch("OK", [_alarm("headway-arrival-coverage-low", on)])
    state, detail = r3.x_alarms(cw, T0, on)
    assert state == "FAIL"
    assert "under investigation" in detail
