"""Gold releases: pointer switch, rollback restoring a known-good state, tag-based retention."""

import json
from pathlib import Path

import pytest

from headway import release
from headway.storage import LocalStorage

GOLD = "public/boston/gold"


def _stage(st: LocalStorage, rid: str, rows: int = 1) -> None:
    st.put_bytes(f"{GOLD}/releases/{rid}/manifest.json", json.dumps({"run_id": rid}).encode())
    st.put_bytes(f"{GOLD}/releases/{rid}/agg_x.parquet", f"{rid}:{rows}".encode())


def _live_table(st: LocalStorage) -> str:
    ptr = release.read_pointer(st, GOLD)
    assert ptr is not None
    return st.get_bytes(f"{GOLD}/{ptr.prefix}/agg_x.parquet").decode()


@pytest.fixture
def st(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path)


def test_switch_makes_only_the_pointer_visible_and_keeps_the_previous_release(
    st: LocalStorage,
) -> None:
    _stage(st, "r1")
    release.switch_to(st, GOLD, "r1")
    _stage(st, "r2")  # staged, not live
    assert _live_table(st) == "r1:1"
    release.switch_to(st, GOLD, "r2")
    assert _live_table(st) == "r2:1"
    assert release.read_pointer(st, GOLD).previous == ["r1"]  # type: ignore[union-attr]
    assert st.exists(f"{GOLD}/releases/r1/agg_x.parquet")


def test_switch_refuses_a_release_without_a_manifest(st: LocalStorage) -> None:
    st.put_bytes(f"{GOLD}/releases/half/agg_x.parquet", b"x")
    with pytest.raises(ValueError, match="no manifest"):
        release.switch_to(st, GOLD, "half")
    assert release.read_pointer(st, GOLD) is None


def test_rollback_restores_the_known_good_release_and_retires_the_bad_one(
    st: LocalStorage,
) -> None:
    for rid in ("r1", "r2", "r3"):
        _stage(st, rid)
        release.switch_to(st, GOLD, rid)
    known_good = _live_table(st)
    assert known_good == "r3:1"
    _stage(st, "r4", rows=0)  # the bad release
    release.switch_to(st, GOLD, "r4")
    assert _live_table(st) == "r4:0"

    pointer = release.rollback(st, GOLD)

    assert _live_table(st) == known_good
    assert pointer.release_id == "r3"
    assert pointer.previous == ["r2", "r1"]
    assert pointer.retired == ["r4"]
    assert st.exists(f"{GOLD}/releases/r4/agg_x.parquet")  # nothing is deleted
    assert release.rollback(st, GOLD).release_id == "r2"  # a second rollback goes further back


def test_rollback_to_a_named_release_retires_what_was_newer(st: LocalStorage) -> None:
    for rid in ("r1", "r2", "r3"):
        _stage(st, rid)
        release.switch_to(st, GOLD, rid)
    pointer = release.rollback(st, GOLD, to="r1")
    assert (pointer.release_id, pointer.previous, pointer.retired) == ("r1", [], ["r3", "r2"])


def test_rollback_errors_are_plain(st: LocalStorage) -> None:
    with pytest.raises(ValueError, match="nothing to roll back"):
        release.rollback(st, GOLD)
    _stage(st, "r1")
    release.switch_to(st, GOLD, "r1")
    with pytest.raises(ValueError, match="no previous"):
        release.rollback(st, GOLD)
    with pytest.raises(ValueError, match="already live"):
        release.rollback(st, GOLD, to="r1")


def test_resolve_uses_the_pointer_and_falls_back_to_the_old_layout() -> None:
    assert release.resolve("https://h/public/boston", lambda url: None) == (
        "https://h/public/boston/gold",
        None,
    )
    body = release.Pointer("r9", "2026-11-30T00:00:00+00:00").to_json()
    root, ptr = release.resolve("https://h/public/boston/", lambda url: body)
    assert root == "https://h/public/boston/gold/releases/r9"
    assert ptr is not None and ptr.release_id == "r9"


def _tagged(st: LocalStorage) -> set[str]:
    return {k.split("/")[-2] for k, t in st.tags.items() if t}


def test_retention_tags_only_releases_outside_the_window(st: LocalStorage) -> None:
    for n in range(1, 10):
        _stage(st, f"r{n}")
        release.switch_to(st, GOLD, f"r{n}")
        release.apply_retention(st, GOLD, keep=3)
    # live r9; protected r8 r7 r6; r5..r1 have left the window
    assert _tagged(st) == {"r1", "r2", "r3", "r4", "r5"}
    assert {"r9", "r8", "r7", "r6"}.isdisjoint(_tagged(st))
    again = release.apply_retention(st, GOLD, keep=3)
    assert again == []  # idempotent: nothing is tagged twice


def test_retention_after_a_rollback_never_tags_the_live_release_or_its_predecessors(
    st: LocalStorage,
) -> None:
    for n in range(1, 8):
        _stage(st, f"r{n}")
        release.switch_to(st, GOLD, f"r{n}")
        release.apply_retention(st, GOLD, keep=2)
    release.rollback(st, GOLD, to="r3")  # r3 is live though r7 is the newest
    release.apply_retention(st, GOLD, keep=2)
    live = release.read_pointer(st, GOLD)
    assert live is not None and live.release_id == "r3"
    # r3's predecessors r2, r1 must not be expired; the retired r7..r4 may be
    assert {"r3", "r2", "r1"}.isdisjoint(_tagged(st))
    assert {"r4", "r5", "r6", "r7"} <= _tagged(st)


def test_rolling_back_to_a_tagged_release_clears_its_tag(st: LocalStorage) -> None:
    for n in range(1, 6):
        _stage(st, f"r{n}")
        release.switch_to(st, GOLD, f"r{n}")
        release.apply_retention(st, GOLD, keep=1)
    assert "r1" in _tagged(st)
    release.rollback(st, GOLD, to="r1")
    assert "r1" not in _tagged(st)
    assert release.read_pointer(st, GOLD).tagged  # type: ignore[union-attr]
