"""The frozen protocol of the blind ADDED-join validation (docs/ADDED_JOIN_RULE.md)."""

import csv
import hashlib
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "added_join_validation", ROOT / "scripts" / "added_join_validation.py"
)
assert spec and spec.loader
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

DOC = (ROOT / "docs" / "ADDED_JOIN_RULE.md").read_text()


def matches(line: str, n: int, day: str = "2026-12-04") -> list[dict[str, str]]:
    return [
        {
            "service_date": day,
            "line": line,
            "direction_id": str(i % 2),
            "scheduled_trip_id": f"{line}-S{i}",
            "added_trip_id": f"ADDED-{line}{i}",
            "scheduled_start_s": str(30000 + i),
        }
        for i in range(n)
    ]


def test_the_protocol_constants_are_the_frozen_ones():
    assert v.RULE_VERSION == "added-join-rule-v1"
    assert v.SEED == "headway-added-join-v1"
    assert v.LINES == ("Red", "Orange", "Blue")
    assert v.TARGET_PER_LINE == 100
    assert v.PASS_RATE == 0.98
    assert v.SHEET_COLUMNS == (
        "review_id", "line", "service_date", "direction_id", "scheduled_trip_id", "added_trip_id",
        "scheduled_start_s", "reviewer_verdict", "reviewer_note",
    )  # fmt: skip


def test_the_rule_document_states_what_the_script_fixes():
    needles = (
        "added-join-rule-v1",
        "Red, Orange and Blue",
        "SKIPPED",
        "exactly `t`",
        "One to one",
        "within 120",
        "Unclear counts as incorrect",
        "at least **98 %**",
        "100 matches per line",
        "`SEED`",
    )
    for needle in needles:
        assert needle in DOC, needle
    assert "22 Nov to 1 Dec only" in DOC  # the freeze records which LAMP files existed


def test_ranking_is_sha256_of_seed_line_and_key():
    key = "2026-12-04|Red|0|S|A"
    assert (
        v.rank("Red", key)
        == hashlib.sha256(f"headway-added-join-v1|Red|{key}".encode()).hexdigest()
    )


def test_the_sample_is_deterministic_and_independent_of_row_order():
    m = matches("Red", 300) + matches("Orange", 40) + matches("Blue", 150)
    a = v.sample(m, set(), {})
    b = v.sample(list(reversed(m)), set(), {})
    assert sorted(v.match_key(x) for x in a) == sorted(v.match_key(x) for x in b)
    per = {line: sum(1 for x in a if x["line"] == line) for line in v.LINES}
    assert per == {"Red": 100, "Orange": 40, "Blue": 100}  # a short line gets all it has


def test_a_later_draw_keeps_what_was_reviewed_and_tops_up():
    day1 = matches("Orange", 40, "2026-12-04")
    first = v.sample(day1, set(), {})
    assert len([x for x in first if x["line"] == "Orange"]) == 40
    reviewed = {v.review_id(v.match_key(x)) for x in first if x["line"] == "Orange"}
    day2 = day1 + matches("Orange", 200, "2026-12-08")
    second = v.sample(day2, reviewed, {"Orange": 40})
    drawn = [x for x in second if x["line"] == "Orange"]
    assert len(drawn) == 60  # 100 - 40 reviewed
    assert all(v.review_id(v.match_key(x)) not in reviewed for x in drawn)
    assert {x["service_date"] for x in drawn} == {"2026-12-08"}
    assert v.sample(
        day2, reviewed | {v.review_id(v.match_key(x)) for x in drawn}, {"Orange": 100}
    ) == [x for x in v.sample(day2, set(), {"Orange": 100}) if x["line"] != "Orange"]


def test_a_sample_from_a_table_with_lamp_or_reviewer_columns_is_refused():
    for col in ("lamp_ran", "LAMP_label", "reviewer_verdict", "correct", "label_ok", "verdict"):
        with pytest.raises(SystemExit, match="LAMP-derived"):
            v.check_blind(["service_date", "line", col])
    v.check_blind(list(matches("Red", 1)[0]))  # the match table's own columns pass


def test_the_sheet_is_blind_and_carries_no_machine_verdict():
    row = v.sheet_row(matches("Blue", 1)[0])
    assert tuple(row) == v.SHEET_COLUMNS
    assert row["reviewer_verdict"] == "" and row["reviewer_note"] == ""
    assert len(row["review_id"]) == 12


def _sheet(line: str, n: int, correct: int, unclear: int = 0) -> list[dict[str, str]]:
    rows = []
    for i in range(n):
        r = v.sheet_row(matches(line, n)[i])
        r["reviewer_verdict"] = (
            "correct" if i < correct else ("unclear" if i < correct + unclear else "incorrect")
        )
        rows.append(r)
    return rows


def test_a_line_below_100_is_pending_and_its_rate_is_hidden():
    res = v.verdict([_sheet("Orange", 99, 99)])
    assert res["Orange"] == {"line": "Orange", "reviewed": 99, "status": "pending", "in": False}
    assert "rate" not in res["Orange"]


def test_the_bar_is_98_percent_of_at_least_100():
    assert v.verdict([_sheet("Red", 100, 98)])["Red"]["in"] is True
    assert v.verdict([_sheet("Red", 100, 97)])["Red"]["status"] == "fail"
    assert v.verdict([_sheet("Red", 200, 196)])["Red"]["status"] == "pass"
    assert v.verdict([_sheet("Red", 200, 195)])["Red"]["status"] == "fail"


def test_unclear_counts_as_incorrect_and_sheets_combine():
    assert v.verdict([_sheet("Blue", 100, 98, unclear=2)])["Blue"]["status"] == "pass"
    assert v.verdict([_sheet("Blue", 100, 97, unclear=3)])["Blue"]["status"] == "fail"
    a, b = _sheet("Blue", 120, 120), _sheet("Blue", 120, 120)
    assert v.verdict([a[:60], b[60:]])["Blue"]["reviewed"] == 60 + 60
    assert v.verdict([a, a])["Blue"]["reviewed"] == 120  # the same review id is counted once


def test_an_unknown_verdict_word_is_an_error():
    rows = _sheet("Red", 3, 3)
    rows[0]["reviewer_verdict"] = "yes"
    with pytest.raises(SystemExit, match="not one of"):
        v.verdict([rows])


def test_wilson_lower_bound():
    assert v.wilson_lower(0, 0) == 0.0
    assert 0.929 < v.wilson_lower(98, 100) < 0.931
    assert v.wilson_lower(100, 100) < 1.0


def test_the_command_line_round_trip(tmp_path, capsys):
    mt = tmp_path / "matches.csv"
    rows = matches("Red", 130) + matches("Orange", 30) + matches("Blue", 105)
    with mt.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    out, key = tmp_path / "sheet.csv", tmp_path / "key.csv"
    assert v.main(["sample", "--matches", str(mt), "--out", str(out), "--key", str(key)]) == 0
    sheet = list(csv.DictReader(out.open()))
    assert len(sheet) == 100 + 30 + 100
    assert [r["review_id"] for r in sheet] == sorted(r["review_id"] for r in sheet)
    keys = list(csv.DictReader(key.open()))
    assert {k["rule_version"] for k in keys} == {"added-join-rule-v1"} and len(keys) == len(sheet)
    for r in sheet:
        r["reviewer_verdict"] = "correct"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=v.SHEET_COLUMNS)
        w.writeheader()
        w.writerows(sheet)
    assert v.main(["verdict", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Red: 100 of 100 correct (100.0 %" in text and "pass" in text
    assert "Orange: 30 of 100 reviewed: pending (stays out)" in text
