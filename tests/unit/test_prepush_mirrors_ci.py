"""Every CI job has a prepush equivalent, or is named here with the reason it has none.

A job that only runs on GitHub is how a red CI run gets past `make prepush` (app-test did).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# CI job -> the prepush target that runs it.
MIRRORED = {"check": "check", "e2e": "e2e", "app-test": "app-test", "web": "web"}

# CI job -> why prepush cannot run it. Adding a job to CI without adding it to one of the two
# maps fails the test below.
NOT_MIRRORED = {
    "web-e2e": "needs the Next build, Playwright browsers and a display; minutes, not seconds",
    "tf-validate": "needs the terraform binary, which a clean clone does not install",
    "secrets": "gitleaks scans the full history on GitHub",
}


def _ci_jobs() -> list[str]:
    text = (ROOT / ".github/workflows/ci.yml").read_text()
    body = text.split("\njobs:\n", 1)[1]
    return re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", body, re.MULTILINE)


def test_every_ci_job_is_mirrored_in_prepush_or_excused() -> None:
    jobs = _ci_jobs()
    assert set(jobs) >= set(MIRRORED), "a mirrored job is no longer in ci.yml"
    unknown = [j for j in jobs if j not in MIRRORED and j not in NOT_MIRRORED]
    assert not unknown, f"CI jobs with no prepush equivalent and no stated reason: {unknown}"
    assert not set(MIRRORED) & set(NOT_MIRRORED)
    assert set(NOT_MIRRORED) <= set(jobs), "an excused job is no longer in ci.yml"


def test_prepush_runs_every_mirrored_target_by_default() -> None:
    script = (ROOT / "scripts/prepush.sh").read_text()
    default = re.search(r'targets=\("\$\{@:-([^}]*)\}"\)', script)
    assert default, "prepush.sh default targets not found"
    assert set(default.group(1).split()) == set(MIRRORED.values())


def test_ci_runs_what_the_prepush_target_runs() -> None:
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    for job, target in MIRRORED.items():
        if target in {"check", "e2e", "app-test"}:
            assert f"make {target}" in ci, job
