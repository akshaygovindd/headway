"""docs/STATUS.md names every public route and page, with a level, a date and live evidence."""

import re
from datetime import date
from pathlib import Path

import pytest

from headway_api.app import create_app
from headway_api.settings import Settings
from headway_mcp.tools import TOOL_NAMES

ROOT = Path(__file__).resolve().parents[2]
STATUS = ROOT / "docs" / "STATUS.md"
LEVEL = re.compile(
    r"^(built and tested locally|tested on production data|deployed|running in production"
    r"|validated over .+)$"
)


def _rows() -> list[list[str]]:
    rows = []
    for line in STATUS.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        header = cells[0] in ("Capability", "Level") or set(cells[0]) <= {"-", " "}
        if line.startswith("| ") and len(cells) == 6 and not header:
            rows.append(cells)
    return rows


def _surfaces() -> set[str]:
    return {t for row in _rows() for t in re.findall(r"`((?:web|app|api|mcp):[^`]+)`", row[1])}


def _web_routes() -> set[str]:
    routes = set()
    for page in (ROOT / "web/src/app").rglob("page.tsx"):
        rel = page.parent.relative_to(ROOT / "web/src/app").as_posix()
        routes.add("web:/" + ("" if rel == "." else rel))
    return routes


def _app_pages() -> set[str]:
    pages = {f"app:{p.stem}" for p in (ROOT / "app/pages").glob("*.py")}
    return pages | {"app:Home"}


def _api_routes() -> set[str]:
    app = create_app(Settings(data_url="file:///nonexistent"))
    return {f"api:{r.path}" for r in app.routes if r.path.startswith("/v1")}  # type: ignore[attr-defined]


def _slug(heading: str) -> str:
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", heading.strip().lower()))


def _anchors(path: Path) -> set[str]:
    found, in_code = set(), False
    for line in path.read_text().splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code and (m := re.match(r"#{1,6}\s+(.*)", line)):
            found.add(_slug(m.group(1)))
    return found


def test_every_route_and_page_has_a_status_row() -> None:
    named = _surfaces()
    expected = _web_routes() | _app_pages() | _api_routes() | {f"mcp:{t}" for t in TOOL_NAMES}
    assert expected - named == set(), f"no STATUS.md row names: {sorted(expected - named)}"


def test_status_names_no_route_that_does_not_exist() -> None:
    expected = _web_routes() | _app_pages() | _api_routes() | {f"mcp:{t}" for t in TOOL_NAMES}
    assert _surfaces() - expected == set()


@pytest.mark.parametrize("row", _rows(), ids=lambda r: r[0][:40])
def test_each_row_has_one_level_a_date_and_working_evidence(row: list[str]) -> None:
    name, _, level, detail, verified, evidence = row
    assert LEVEL.match(level), f"{name}: level {level!r}"
    assert date.fromisoformat(verified) <= date.today()
    assert detail
    links = re.findall(r"\]\(([^)]+)\)", evidence)
    assert links, f"{name}: no evidence link"
    for link in links:
        target, _, anchor = link.partition("#")
        path = (STATUS.parent / target).resolve() if target else STATUS
        assert path.exists(), f"{name}: {link} does not exist"
        if anchor and path.suffix == ".md":
            assert anchor in _anchors(path), f"{name}: no section #{anchor} in {target}"


def test_there_are_rows() -> None:
    assert len(_rows()) >= 15


def test_status_was_verified_within_the_last_7_days() -> None:
    """The header date is when someone last read production and updated the rows. A page older
    than a week fails here, so the table cannot drift from what is deployed unnoticed."""
    m = re.search(r"as of \*\*(\d{4}-\d{2}-\d{2})\*\*", STATUS.read_text())
    assert m, "docs/STATUS.md must say 'as of **YYYY-MM-DD**'"
    as_of = date.fromisoformat(m.group(1))
    age = (date.today() - as_of).days
    assert age <= 7, (
        f"STATUS.md was last verified {as_of} ({age} days ago): re-read production and update it"
    )
    newest = max(date.fromisoformat(r[4]) for r in _rows())
    assert newest <= as_of, "a row is dated after the page's own as-of date"


def test_the_readme_does_not_call_deployed_things_undeployed() -> None:
    text = (ROOT / "README.md").read_text()
    assert "_not deployed_" not in text
    live = re.search(r"\| Site \| (\S+) \|", text)
    assert live and live.group(1).startswith("https://")


def test_a_30_day_figure_says_how_many_days_it_rests_on() -> None:
    """A rolling "30-day" window shorter than 30 days is named by what it holds, with the dates
    (the site derives them from the data; the prose here must not claim a full window)."""
    for name in ("README.md", "docs/STATUS.md"):
        for n, line in enumerate((ROOT / name).read_text().splitlines(), 1):
            if re.search(r"over 30 days|\(30 days\)", line):
                assert "days of data" in line, (
                    f"{name}:{n} states a 30-day figure without its real window"
                )


def test_the_readme_model_counts_match_the_project() -> None:
    """The README says what its counts include; the model counts are held against the files."""
    text = (ROOT / "README.md").read_text()
    models = ROOT / "dbt/headway/models"
    counts = {
        d: len(list((models / d).glob("*.sql"))) for d in ("staging", "intermediate", "marts")
    }
    m = re.search(
        r"over (\d+) project models \((\d+) staging, (\d+) intermediate, (\d+) marts", text
    )
    assert m, "README must state the project model counts and what they include"
    total, stg, inter, marts = map(int, m.groups())
    assert (stg, inter, marts) == (counts["staging"], counts["intermediate"], counts["marts"])
    assert total == stg + inter + marts
    assert "Elementary" in text and "parametrized" in text


def test_no_forecast_accuracy_result_is_published_before_a_line_passes_the_gate() -> None:
    """README and STATUS carry no forecast MAE/RMSE number while no line has passed the gate."""
    for name in ("README.md", "docs/STATUS.md"):
        for n, line in enumerate((ROOT / name).read_text().splitlines(), 1):
            assert not re.search(r"\b(MAE|RMSE)\b[^|]{0,40}\d", line), (
                f"{name}:{n} states a forecast error figure"
            )
