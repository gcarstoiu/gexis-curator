# SPDX-License-Identifier: GPL-3.0-or-later
"""One job's changes to an album put back while later jobs' stay (decision 0107). Library's
actions run beside each other, so that a cover may be written between a clean-up and lyrics;
Undo of the clean-up must leave the other two.

A file is worked on as a copy beside it. The later changes to its tags are taken off it, the
newest first, each by its own undo record and byte for byte; then this one; then what each
later one changed is put on again, tag by tag, and its record made anew, so that every one of
them can still be undone by itself. Only then does the copy take the file's place. A file is
left as it is, and says so, when anything but the curator changed it since.

A later job's records follow a name that is taken back: what was done in the new folder was
done in the old one, as far as they know."""

from __future__ import annotations

import contextlib
import os
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from . import in_place, raw_tags, writing

Record = dict[str, Any]


class Changed(Exception):
    """A file isn't what the last record of it says: something else changed it."""


@dataclass
class _Chain:
    """What the records say of one file, oldest first: which are this job's."""

    began: str  # its path before the first of them, or where the first made it
    now: str
    records: list[tuple[Record, bool]] = field(default_factory=list)


@dataclass
class Outcome:
    results: list[dict[str, Any]] = field(default_factory=list)
    # The later records as they are from here on, and images they use that are new.
    renewed: list[Record] = field(default_factory=list)
    images: dict[str, bytes] = field(default_factory=dict)


def _path(record: Record, which: str) -> str | None:
    value = record.get(f"path_{which}")
    return str(value) if value else None


def _chains(mine: list[Record], later: list[Record]) -> list[_Chain]:
    ours = {r["id"] for r in mine}
    at: dict[str, _Chain] = {}
    out = []
    for record in sorted([*mine, *later], key=lambda r: int(r["id"])):
        if record["action"] == "folder":
            continue
        before, after = _path(record, "before"), _path(record, "after")
        start = before or after
        if start is None:
            continue
        chain = at.pop(start, None)
        if chain is None:
            chain = _Chain(start, start)
            out.append(chain)
        chain.records.append((record, record["id"] in ours))
        if record["action"] in ("move", "tags") and after:
            chain.now = after
        at[chain.now] = chain
    return out


def taken_out(
    mine: list[Record],
    later: list[Record],
    images: Mapping[str, bytes],
    told: Callable[[dict[str, Any]], None],
) -> Outcome:
    """This job's records put back under the later ones. told: given what became of a file's
    records as soon as the file is done, for the service to keep."""
    out = Outcome()
    known = dict(images)
    chains = _chains(mine, later)
    for chain in chains:
        ours = [r for r, is_mine in chain.records if is_mine]
        if not ours:
            continue
        done = Outcome()
        try:
            _one(chain, known, done)
            results = [{"id": r["id"], "outcome": "undone", "note": ""} for r in ours]
        except Changed as error:
            results = [{"id": r["id"], "outcome": "left", "note": str(error)} for r in ours]
            done = Outcome()
        except Exception as error:
            why = f"{type(error).__name__}: {error}"
            results = [{"id": r["id"], "outcome": "left", "note": why} for r in ours]
            done = Outcome()
        known.update(done.images)
        told({"results": results, "renewed": done.renewed, "images": done.images})
        out.results += results
        out.renewed += done.renewed
        out.images.update(done.images)
    if renewed := _brought_back(mine, [c for c in chains if not any(m for _, m in c.records)]):
        told({"results": [], "renewed": renewed, "images": {}})
        out.renewed += renewed
    for record in (r for r in mine if r["action"] == "folder"):
        if (made := _path(record, "after")) and record["detail"].get("made"):
            with contextlib.suppress(OSError):  # not empty: something came into it since
                Path(made).rmdir()
        told({"results": [{"id": record["id"], "outcome": "undone", "note": ""}]})
        out.results.append({"id": record["id"], "outcome": "undone", "note": ""})
    return out


def _brought_back(mine: list[Record], others: list[_Chain]) -> list[Record]:
    """An album that gets its old folder back takes with it what came into the new one since,
    such as a cover written later. The records of those files, at their new place."""
    from .applying import _has_audio

    homes: dict[Path, set[Path]] = {}
    for record in mine:
        before, after = _path(record, "before"), _path(record, "after")
        if record["action"] in ("move", "tags") and before and after:
            homes.setdefault(Path(after).parent, set()).add(Path(before).parent)
    renewed: list[Record] = []
    for new, old in homes.items():
        if len(old) != 1 or old == {new} or not new.is_dir() or _has_audio(new):
            continue
        [home] = old
        for path in sorted(p for p in new.iterdir() if p.is_file() and not p.is_symlink()):
            back = home / path.name
            if writing.is_temp(path.name) or os.path.lexists(back):
                continue
            writing.move(path, back)
            for chain in others:
                if chain.now != str(path):
                    continue
                for record, _ in chain.records:
                    new_record = dict(record)
                    for which in ("path_before", "path_after"):
                        if record.get(which):
                            new_record[which] = str(home / Path(record[which]).name)
                    renewed.append(new_record)
    return renewed


def _one(chain: _Chain, images: Mapping[str, bytes], out: Outcome) -> None:
    """One file: its content without this job's change, at the name it has without it."""
    now = Path(chain.now)
    renewed = {r["id"]: dict(r) for r, is_mine in chain.records if not is_mine}
    # Its names, one after another, as they are without this job's.
    at = chain.began
    for record, is_mine in chain.records:
        before, after = _path(record, "before"), _path(record, "after")
        if is_mine:
            continue
        new = renewed[record["id"]]
        moves = record["action"] in ("move", "tags") and after and before and after != before
        if before:
            new["path_before"] = at
        if moves:
            at = str(after)
        if after:
            new["path_after"] = at
        if new["detail"].get("to"):
            new["detail"] = {**new["detail"], "to": at}
    made = [(r, m) for r, m in chain.records if r["action"] in ("cover", "file")]
    if any(m for _, m in made):
        gone = _file_made(now, made, images, renewed)
        if gone:
            # What later jobs did with the file, such as giving it another name, is gone too.
            out.renewed += [{**r, "state": "undone"} for r in renewed.values()]
            return
    if not now.exists():
        raise Changed(f"{now.name} is gone, so what was written to it couldn’t be put back.")
    tags = [(r, m) for r, m in chain.records if r["action"] == "tags"]
    if any(m for _, m in tags):
        _tags(now, tags, images, renewed, out)
    if at != chain.now:
        if os.path.lexists(at) and not writing.itself(now, Path(at)):
            raise Changed(f"{Path(at).name} couldn’t go back: another file has its old name.")
        writing.move(now, Path(at))
    out.renewed += renewed.values()


def _file_made(
    now: Path,
    made: list[tuple[Record, bool]],
    images: Mapping[str, bytes],
    renewed: dict[int, Record],
) -> bool:
    """A cover or a lyrics file this job made or replaced: gone, or what it replaced again;
    where a later job replaced it, that one replaced what was there before instead."""
    from .applying import _sha

    index = max(i for i, (_, is_mine) in enumerate(made) if is_mine)
    record = made[index][0]
    replaced = record["detail"].get("replaced")
    if index + 1 < len(made):
        after = renewed[made[index + 1][0]["id"]]
        detail = {k: v for k, v in after["detail"].items() if k != "replaced"}
        after["detail"] = {**detail, **({"replaced": replaced} if replaced else {})}
        return False
    if not now.exists():
        return True
    if _sha(now) != record["detail"].get("sha_after"):
        raise Changed(f"{now.name} changed since it was saved, so it was left as it is.")
    if replaced:
        writing.write_new(now, images[replaced], now, over=True)
        return False
    now.unlink()
    return True


def _tags(
    now: Path,
    tags: list[tuple[Record, bool]],
    images: Mapping[str, bytes],
    renewed: dict[int, Record],
    out: Outcome,
) -> None:
    """The file's tags without this job's change, worked out on a copy of it."""
    from .applying import _ends, _sha

    temp = writing.beside(now)
    try:
        shutil.copyfile(now, temp)
        writing.takes_its_place(now, temp)
        first = next(i for i, (_, is_mine) in enumerate(tags) if is_mine)
        again: list[tuple[Record, raw_tags.Tags, int]] = []
        for record, is_mine in reversed(tags[first:]):
            version = raw_tags.version(temp)
            after = raw_tags.read(temp, version)
            head, tail = _ends(record, images)
            kept = record["detail"].get("in_place")
            if kept:
                if in_place.state_of(temp, kept) != "after":
                    raise Changed(_since(now))
                in_place.put_back(temp, kept, head, tail)
            else:
                if _sha(temp) != record["detail"].get("sha_after"):
                    raise Changed(_since(now))
                kept = record["detail"]
                writing.rebuild(temp, head, tail, kept["digest"], kept.get("odd"))
            if not is_mine:
                again.append(
                    (record, raw_tags.changed(raw_tags.read(temp, version), after), version)
                )
        for record, change, version in reversed(again):
            _written_again(temp, renewed[record["id"]], change, version, out)
        writing.settled(temp)
        os.replace(temp, now)
        writing.settled(now.parent)
    finally:
        temp.unlink(missing_ok=True)


def _since(path: Path) -> str:
    return f"{path.name} changed since it was written, so it was left as it is."


def _written_again(
    temp: Path, record: Record, change: raw_tags.Tags, version: int, out: Outcome
) -> None:
    """A later change made again on the file as it is without this job's, and its record as
    it would have been: what the file held before it, and how to know the file after it."""

    def edit(path: Path) -> None:
        raw_tags.put(path, change, version)

    held = [i.data for i in MediaFile(str(temp)).images or []]
    detail = {
        k: v
        for k, v in record["detail"].items()
        if k not in ("in_place", "digest", "sha_before", "sha_after", "cuts", "odd")
    }
    made = in_place.worked_out(temp, edit)
    if made is not None:
        packed, pieces = writing.pack(made.head, made.tail, held, made.head[:4] == b"OggS")
        in_place.written(temp, made)
        detail |= made.detail()
    else:
        before = writing.examine(temp)
        head, tail = writing.envelope(temp, before.layout)
        packed, pieces = writing.pack(head, tail, held, before.layout.ogg)
        odd = writing.odd_pages(temp, before.layout, head)
        after = writing.write_copy(temp, temp, edit, before)
        detail |= {
            "digest": before.digest,
            "sha_before": before.sha256,
            "sha_after": after.sha256,
            **odd,
        }
    record.update(
        head=packed.head,
        tail=packed.tail,
        pages=packed.pages,
        detail={**detail, "cuts": packed.cuts},
        uses=sorted(pieces),
        state="written",
    )
    out.images.update(pieces)
