"""Gold releases (ADR-027): immutable ``releases/<run_id>/`` prefixes and one small pointer.

The transform writes a release, validates it, then replaces ``<gold>/current.json``. Readers
resolve the pointer once per snapshot, so a manifest and its tables always come from one release.
The previous releases stay in place; rollback is a pointer switch. Nothing here deletes: releases
that leave the retention window are tagged, and a bucket lifecycle rule expires tagged objects.
"""

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

POINTER = "current.json"
RELEASES = "releases"
KEEP_RELEASES = 5  # the live release plus this many predecessors are never tagged
HISTORY_CAP = 20
POINTER_CACHE = "public, max-age=30"
RELEASE_CACHE = "public, max-age=300"
RETENTION_TAG = {"headway-retention": "expired"}


class ReleaseStorage(Protocol):
    def put_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str | None = None,
        cache_control: str | None = None,
    ) -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def list_keys(self, prefix: str) -> list[str]: ...
    def exists(self, key: str) -> bool: ...
    def set_tags(self, key: str, tags: dict[str, str]) -> None: ...


@dataclass(frozen=True)
class Pointer:
    release_id: str
    published_at: str
    manifest_sha: str = ""
    previous: list[str] = field(default_factory=list)  # newest first, never the live release
    retired: list[str] = field(default_factory=list)  # rolled back from; out of the chain
    tagged: list[str] = field(default_factory=list)  # releases already tagged for expiry

    @property
    def prefix(self) -> str:
        return f"{RELEASES}/{self.release_id}"

    def to_json(self) -> bytes:
        body = {
            "release_id": self.release_id,
            "prefix": self.prefix,
            "published_at": self.published_at,
            "manifest_sha": self.manifest_sha,
            "previous": self.previous,
            "retired": self.retired,
            "tagged": self.tagged,
        }
        return json.dumps(body, indent=2, sort_keys=True).encode()

    @staticmethod
    def from_json(raw: bytes | str) -> "Pointer":
        body = json.loads(raw)
        return Pointer(
            release_id=body["release_id"],
            published_at=body.get("published_at", ""),
            manifest_sha=body.get("manifest_sha", ""),
            previous=list(body.get("previous", [])),
            retired=list(body.get("retired", [])),
            tagged=list(body.get("tagged", [])),
        )


def release_dir(gold: str, release_id: str) -> str:
    return f"{gold}/{RELEASES}/{release_id}"


def pointer_key(gold: str) -> str:
    return f"{gold}/{POINTER}"


def read_pointer(storage: ReleaseStorage, gold: str) -> Pointer | None:
    key = pointer_key(gold)
    if not storage.exists(key):
        return None
    return Pointer.from_json(storage.get_bytes(key))


def list_releases(storage: ReleaseStorage, gold: str) -> list[str]:
    prefix = f"{gold}/{RELEASES}/"
    return sorted({k[len(prefix) :].split("/", 1)[0] for k in storage.list_keys(prefix)})


def _write(storage: ReleaseStorage, gold: str, pointer: Pointer) -> None:
    storage.put_bytes(
        pointer_key(gold), pointer.to_json(), "application/json", cache_control=POINTER_CACHE
    )


def _uniq(ids: list[str], drop: set[str]) -> list[str]:
    seen: list[str] = []
    for i in ids:
        if i not in seen and i not in drop:
            seen.append(i)
    return seen


def switch_to(
    storage: ReleaseStorage, gold: str, release_id: str, now: datetime | None = None
) -> Pointer:
    """Make a staged release live. The only visible change is the pointer object."""
    manifest = f"{release_dir(gold, release_id)}/manifest.json"
    if not storage.exists(manifest):
        raise ValueError(f"release {release_id} has no manifest; refusing to switch to it")
    old = read_pointer(storage, gold)
    previous = _uniq([old.release_id, *old.previous], {release_id})[:HISTORY_CAP] if old else []
    pointer = Pointer(
        release_id=release_id,
        published_at=(now or datetime.now(UTC)).isoformat(),
        manifest_sha=hashlib.sha256(storage.get_bytes(manifest)).hexdigest(),
        previous=previous,
        retired=old.retired if old else [],
        tagged=[t for t in (old.tagged if old else []) if t != release_id],
    )
    _write(storage, gold, pointer)
    return pointer


def rollback(
    storage: ReleaseStorage, gold: str, to: str | None = None, now: datetime | None = None
) -> Pointer:
    """Point at the previous good release (or ``to``); the release rolled back from is retired."""
    old = read_pointer(storage, gold)
    if old is None:
        raise ValueError("no current.json: nothing to roll back")
    target = to or (old.previous[0] if old.previous else None)
    if target is None:
        raise ValueError("no previous release to roll back to")
    if target == old.release_id:
        raise ValueError(f"{target} is already live")
    if not storage.exists(f"{release_dir(gold, target)}/manifest.json"):
        raise ValueError(f"release {target} is not in place; cannot roll back to it")
    # What was newer than the target leaves the chain (and is retired); what was older stays.
    if target in old.previous:
        at = old.previous.index(target)
        remaining, newer = old.previous[at + 1 :], old.previous[:at]
    else:
        remaining, newer = list(old.previous), []
    pointer = Pointer(
        release_id=target,
        published_at=(now or datetime.now(UTC)).isoformat(),
        manifest_sha=hashlib.sha256(
            storage.get_bytes(f"{release_dir(gold, target)}/manifest.json")
        ).hexdigest(),
        previous=remaining,
        retired=_uniq([old.release_id, *newer, *old.retired], {target})[:HISTORY_CAP],
        tagged=old.tagged,
    )
    _write(storage, gold, pointer)
    untag_protected(storage, gold, pointer)
    return pointer


def protected(pointer: Pointer, keep: int = KEEP_RELEASES) -> set[str]:
    """The live release and its ``keep`` predecessors: never tagged for expiry."""
    return {pointer.release_id, *pointer.previous[:keep]}


def to_tag(pointer: Pointer, keep: int = KEEP_RELEASES) -> list[str]:
    """Releases that have left the window (older chain tail, or retired by a rollback)."""
    out = [*pointer.previous[keep:], *pointer.retired]
    return [r for r in _uniq(out, protected(pointer, keep)) if r not in pointer.tagged]


def _objects(storage: ReleaseStorage, gold: str, release_id: str) -> list[str]:
    return storage.list_keys(f"{release_dir(gold, release_id)}/")


def apply_retention(storage: ReleaseStorage, gold: str, keep: int = KEEP_RELEASES) -> list[str]:
    """Tag releases outside the window; records them in the pointer. Returns the ids tagged."""
    pointer = read_pointer(storage, gold)
    if pointer is None:
        return []
    ids = to_tag(pointer, keep)
    for release_id in ids:
        for key in _objects(storage, gold, release_id):
            storage.set_tags(key, RETENTION_TAG)
    if ids:
        _write(
            storage,
            gold,
            Pointer(
                pointer.release_id,
                pointer.published_at,
                pointer.manifest_sha,
                pointer.previous,
                pointer.retired,
                _uniq([*pointer.tagged, *ids], set())[-50:],
            ),
        )
    return ids


def untag_protected(storage: ReleaseStorage, gold: str, pointer: Pointer) -> list[str]:
    """After a rollback to an older release, clear the expiry tag on whatever is protected again."""
    cleared = [r for r in pointer.tagged if r in protected(pointer)]
    for release_id in cleared:
        for key in _objects(storage, gold, release_id):
            storage.set_tags(key, {})
    if cleared:
        _write(
            storage,
            gold,
            Pointer(
                pointer.release_id,
                pointer.published_at,
                pointer.manifest_sha,
                pointer.previous,
                pointer.retired,
                [t for t in pointer.tagged if t not in cleared],
            ),
        )
    return cleared


def resolve(base: str, fetch: Callable[[str], bytes | None]) -> tuple[str, Pointer | None]:
    """The gold root a reader should use under ``base`` (``.../public/boston``).

    ``fetch`` returns the bytes of a URL, or None when it does not exist. Without a pointer the
    pre-release layout (``<base>/gold``) is used, so readers work before the first release.
    """
    base = base.rstrip("/")
    raw = fetch(f"{base}/gold/{POINTER}")
    if raw is None:
        return f"{base}/gold", None
    pointer = Pointer.from_json(raw)
    return f"{base}/gold/{pointer.prefix}", pointer


def _storage_from_env() -> tuple[Any, str]:
    from headway.storage import S3Storage

    bucket = os.environ["HEADWAY_PUBLIC_BUCKET"]
    city = os.environ.get("HEADWAY_CITY", "boston")
    return S3Storage(bucket), f"public/{city}/gold"


def main(argv: list[str] | None = None) -> int:
    """``python -m headway.release status|rollback [--to ID]``."""
    parser = argparse.ArgumentParser(prog="headway.release")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    rb = sub.add_parser("rollback")
    rb.add_argument("--to", default=None)
    args = parser.parse_args(argv)
    storage, gold = _storage_from_env()
    if args.cmd == "status":
        current = read_pointer(storage, gold)
        print(current.to_json().decode() if current else "no current.json (legacy layout)")
        return 0
    pointer = rollback(storage, gold, args.to)
    print(f"gold now serves release {pointer.release_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
