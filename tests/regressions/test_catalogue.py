"""Every regression fixture named in README.md exists, and each bug has at least one."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = (Path(__file__).parent / "README.md").read_text()

BUGS = (
    "Capture-id collision",
    "Countdown numerator and denominator",
    "Reused trip ids",
    "Median above p95",
    "Shuttle-stretch hour granularity",
    "Capture SLO window edge",
    "Empty facts partitions",
    "Timezone-rendered timestamps",
)


def _refs() -> list[str]:
    return re.findall(r"`((?:tests/[^`:]+::[^`]+)|(?:dbt:[^`]+))`", README)


def _dbt_unit_tests() -> set[str]:
    names: set[str] = set()
    for path in (ROOT / "dbt/headway/models").rglob("_unit_tests*.yml"):
        names.update(re.findall(r"^\s+- name: (\w+)$", path.read_text(), re.M))
    return names


def test_every_bug_has_a_row() -> None:
    rows = [line for line in README.splitlines() if line.startswith("| ") and "---" not in line]
    for bug in BUGS:
        assert any(row.startswith(f"| {bug}") for row in rows), bug


def test_every_named_fixture_exists() -> None:
    dbt = _dbt_unit_tests()
    missing = []
    for ref in _refs():
        if ref.startswith("dbt:"):
            if ref[4:] not in dbt:
                missing.append(ref)
            continue
        path, name = ref.split("::", 1)
        source = ROOT / path
        if not source.is_file() or not re.search(rf"^def {name}\(", source.read_text(), re.M):
            missing.append(ref)
    assert not missing, missing


def test_each_bug_row_names_a_fixture() -> None:
    for line in README.splitlines():
        if line.startswith("| ") and "---" not in line and not line.startswith("| Bug"):
            assert re.search(r"`(?:tests/[^`]+::|dbt:)", line), line[:60]
