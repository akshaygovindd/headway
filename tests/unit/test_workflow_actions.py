"""Every action a workflow uses runs on Node 24 (GitHub is retiring the Node 20 runtime for actions)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# The first major version of each action that declares `using: node24` (checked against its
# action.yml: configure-aws-credentials v5 and upload-artifact v5 are still node20).
MIN_NODE24 = {
    "actions/checkout": 6,
    "astral-sh/setup-uv": 7,
    "aws-actions/configure-aws-credentials": 6,
    "actions/setup-node": 5,
    "actions/upload-artifact": 6,
    "actions/cache": 5,
    "hashicorp/setup-terraform": 4,
    "gitleaks/gitleaks-action": 3,
}


def used() -> list[tuple[str, str, int]]:
    found = []
    for wf in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for name, major in re.findall(r"uses:\s*([\w./-]+)@v(\d+)", wf.read_text()):
            found.append((wf.name, name, int(major)))
    return found


def test_every_action_used_is_a_known_node24_version() -> None:
    assert used()
    for wf, name, major in used():
        assert name in MIN_NODE24, f"{wf}: {name} is not in the Node 24 table; add it"
        assert major >= MIN_NODE24[name], f"{wf}: {name}@v{major} runs on Node 20"
