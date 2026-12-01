"""The index table of docs/ARCHITECTURE_DECISIONS.md lists every ADR section and no other."""

import re
from pathlib import Path

DOC = Path(__file__).resolve().parents[2] / "docs" / "ARCHITECTURE_DECISIONS.md"


def test_every_adr_heading_is_in_the_index() -> None:
    text = DOC.read_text()
    headings = dict(re.findall(r"^### ADR-(\d{3}): (.+)$", text, re.M))
    index = dict(re.findall(r"^\| (\d{3}) \| (.+?) \| .+ \|$", text, re.M))
    assert headings, "no ADR headings found"
    missing = sorted(set(headings) - set(index))
    assert not missing, f"ADRs missing from the index table: {missing}"
    extra = sorted(set(index) - set(headings))
    assert not extra, f"index rows without an ADR section: {extra}"


def test_the_numbers_are_consecutive() -> None:
    numbers = sorted(int(n) for n in re.findall(r"^### ADR-(\d{3}):", DOC.read_text(), re.M))
    assert numbers == list(range(1, len(numbers) + 1))
