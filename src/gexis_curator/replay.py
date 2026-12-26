# SPDX-License-Identifier: GPL-3.0-or-later
"""One job's changes to an album put back while later jobs' stay (decision 0107). Library's
actions run beside each other, so that a cover may be written between a clean-up and lyrics;
Undo of the clean-up must leave the other two.

A file is worked on as a copy beside it. The later changes to its tags are taken off it, the
newest first, each by its own undo record and byte for byte; then this one; then what each
later one changed is put on again, tag by tag, and its record made anew, so that every one of
them can still be undone by itself. Only once those records are kept, as to come, does the copy
take the file's place: a stop in between is made good by what they say. A file is left as it is,
and says so, when anything but the curator changed it since.

A later job's records follow a name that is taken back: what was done in the new folder was
done in the old one, as far as they know.

A folder beside the tracks, such as scans, goes along by one record. What it holds is followed
through that too: a cue sheet in it is found where the folder went (_within)."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from . import in_place, raw_tags, undoing, writing
from .undo import AGAIN

Record = dict[str, Any]
Call = Callable[[str, Any], Any]


# What changes what is in a file, and not only its name.
_WRITES = ("tags", "cover", "file")


class Changed(Exception):
    """A file isn't what the last record of it says: something else changed it."""


class Away(Exception):
    """A file isn't there, and neither is its library's folder."""


@dataclass
class _Chain:
    """What the records say of one file, oldest first: which are this job's."""

    began: str  # its path before the first of them, or where the first made it
    now: str
    records: list[tuple[Record, bool]] = field(default_factory=list)
    # Of each later record of a folder that went whole: its names without this job's.
    ends: dict[int, tuple[str, str]] = field(default_factory=dict)

    @property
    def ours(self) -> list[Record]:
        """This job's records of it; not those of a folder it lies in, which are that one's."""
        return [r for r, is_mine in self.records if is_mine and "within" not in r]

    @property
    def theirs(self) -> list[Record]:
        return [r for r, is_mine in self.records if not is_mine and "within" not in r]

    @property
    def carried(self) -> set[int]:
        """This job's records of folders that took it along."""
        return {r["within"] for r, is_mine in self.records if is_mine and "within" in r}


@dataclass
class Outcome:
    results: list[dict[str, Any]] = field(default_factory=list)
    # The later records as they are from here on, and images they use that are new.
    renewed: list[Record] = field(default_factory=list)
    images: dict[str, bytes] = field(default_factory=dict)
    made: list[Path] = field(default_factory=list)  # folders made for a file to go back to


def _path(record: Record, which: str) -> str | None:
    value = record.get(f"path_{which}")
    return str(value) if value else None


def _within(folder: Record, path: str, was: str, to: str) -> Record:
    """The record of a folder that went whole, as one of a file in it."""
    ends = {"path_before": f"{was}{path}", "path_after": f"{to}{path}"}
    return {**folder, **ends, "within": folder["id"]}


def _chains(mine: list[Record], later: list[Record]) -> list[_Chain]:
    ours = {r["id"] for r in mine}
    at: dict[str, _Chain] = {}
    out: list[_Chain] = []
    ends: dict[int, tuple[str, str]] = {}
    # What was moved so far, oldest first: a folder, if anything known lies in it.
    went: list[Record] = []

    def begun(path: str) -> _Chain:
        """The chain of a file from the first record of it. A folder it lies in may have come
        there with it, or without it: it would be in that one's old place then."""
        chain = _Chain(path, path, ends=ends)
        for folder in reversed(went):
            was, to = str(folder["path_before"]), str(folder["path_after"])
            if chain.began.startswith(f"{to}/"):
                record = _within(folder, chain.began[len(to) :], was, to)
                chain.began = record["path_before"]
                chain.records.insert(0, (record, folder["id"] in ours))
        out.append(chain)
        return chain

    # Not by the folders' records: one that others share is handed on (undo.marked).
    files = [r for r in [*mine, *later] if r["action"] != "folder"]
    ordered = sorted(files, key=lambda r: int(r["id"]))
    writes = {r["id"]: (r.get("job"), r.get("folder")) for r in ordered}
    for write in dict.fromkeys(writes.values()):
        given = [r for r in ordered if writes[r["id"]] == write]
        # The names one write gave: one file may get the name another of them had, and they
        # weren't always kept in that order.
        carried = [r for r in given if r["action"] in ("move", "tags") and _path(r, "before")]
        there = dict(at)
        moved = []
        for record in carried:
            start = str(_path(record, "before"))
            chain = there.get(start)
            if chain is None:
                chain = begun(start)
            elif at.get(start) is chain:
                at.pop(start)
            chain.records.append((record, record["id"] in ours))
            chain.now = _path(record, "after") or start
            moved.append(chain)
        at.update({chain.now: chain for chain in moved})
        for folder in (r for r in carried if r["action"] == "move" and _path(r, "after")):
            was, to = str(folder["path_before"]), str(folder["path_after"])
            for path in [p for p in at if was != to and p.startswith(f"{was}/")]:
                chain = at.pop(path)
                record = _within(folder, path[len(was) :], was, to)
                chain.records.append((record, folder["id"] in ours))
                chain.now = record["path_after"]
                at[chain.now] = chain
            went += [folder] if was != to else []
        for record in (r for r in given if not any(r is c for c in carried)):
            begins = _path(record, "before") or _path(record, "after")
            if begins is None:
                continue
            chain = at.pop(begins, None) or begun(begins)
            chain.records.append((record, record["id"] in ours))
            at[chain.now] = chain
    own = {r["id"]: (c, n) for c in out for n, (r, _) in enumerate(c.records) if "within" not in r}
    for number in sorted({r["id"] for c in out for r, m in c.records if "within" in r and not m}):
        chain, n = own[number]
        names = _names(chain)
        ends[number] = names[n], names[n + 1]
    return out


def now_of(mine: list[Record], later: list[Record]) -> Callable[[Record], str]:
    """Where the file of each of these records is, once later ones moved it on."""
    chains = _chains(mine, later)
    now = {r["id"]: c.now for c in chains for r, _ in c.records if "within" not in r}
    return lambda record: now[record["id"]]


def taken_out(
    mine: list[Record],
    later: list[Record],
    images: Mapping[str, bytes],
    call: Call,
    roots: undoing.Roots,
) -> Outcome:
    """This job's records put back under the later ones. call: tells the service what is to
    become of a file's records before it is touched ("undo.coming"), and that it was so
    ("undo.came")."""
    out = Outcome()
    known = dict(images)
    chains = _chains(mine, later)
    for record in (r for r in mine if r["action"] == "folder" and not undoing.respelt(r)):
        # Folders taken away once they were empty, with the rights they had.
        if (gone := _path(record, "before")) and not record["detail"].get("made"):
            from .applying import _folder_again

            if not Path(gone).exists() and not roots.away(Path(gone)):
                _folder_again(Path(gone), record["detail"].get("was"))
    since: list[_Chain] = []  # what later jobs did with each file, as it is without this one
    along: list[_Chain] = []  # those that go back with a folder of this job's
    turn = _in_turn(chains)
    folders = [c for c in turn if _is_folder(c)]
    # What lies in a folder goes back by itself first, where something was done to it.
    for chain in [*(c for c in turn if c not in folders), *_deepest_first(folders)]:
        ours = chain.ours
        if not ours:
            (along if chain.carried else since).append(chain)
            continue
        outcome, why = "undone", ""
        try:
            if not all(r["detail"].get("done") for r in ours):
                done = Outcome()
                if not _carried_on(chain, ours):
                    why = _one(chain, known, done, partial(_told, call, ours, chain.began), roots)
                if chain in folders:
                    _with_it(ours, along, call)
                call("undo.came", [r["id"] for r in ours])
                known.update(done.images)
                out.renewed += done.renewed
                out.images.update(done.images)
        except Changed as error:
            outcome, why = "left", str(error)
        except writing.AudioChanged:
            outcome, why = "left", _since(Path(chain.now))
        except Exception as error:
            from .applying import _why_again

            outcome, why = AGAIN, str(error) if isinstance(error, Away) else _why_again(error)
        out.results += [{"id": r["id"], "outcome": outcome, "note": why} for r in ours]
        if outcome == "undone":
            since.append(_without(chain))
        elif chain.carried:
            along.append(chain)
    _brought_back(mine, since, call)
    from .applying import _folder_gone, _not_needed

    whole = all(r["outcome"] != AGAIN for r in out.results)
    if whole:
        _capitals(mine, later, call)
        _not_needed(mine)
    for record in sorted(
        (r for r in mine if r["action"] == "folder"),
        key=lambda r: len(Path(r["path_after"] or r["path_before"]).parts),
        reverse=True,
    ):
        if _path(record, "after") and record["detail"].get("made"):
            came = _folder_gone(record, whole)
            if whole and any(_is_of(r, record) for r in later if undoing.respelt(r)):
                # A later job's now, which only gave it other capitals.
                came |= {"stays": str(record["path_after"]), "folds": True}
            out.results.append(came)
        else:
            out.results.append({"id": record["id"], "outcome": "undone", "note": ""})
    return out


def _is_of(capitals: Record, made: Record) -> bool:
    """Whether a folder one job gave other capitals is the one another made."""
    before, after = str(capitals["path_before"]), str(made["path_after"])
    return writing.alike(before) == writing.alike(after)


def _capitals(mine: list[Record], later: list[Record], call: Call) -> None:
    """The folders this job gave other capitals have the old ones back; or, where a later one
    gave them others still, that is what it changed them from."""
    from .applying import _capitals_back

    since = sorted((r for r in later if undoing.respelt(r)), key=lambda r: int(r["id"]))
    for record in sorted(filter(undoing.respelt, mine), key=lambda r: -int(r["id"])):
        before, after = Path(record["path_before"]), Path(record["path_after"])
        for other in since:
            was = Path(other["path_before"])
            if was.name == after.name and writing.alike(str(was)) == writing.alike(str(after)):
                now = {"path_before": str(was.with_name(before.name))}
                call(
                    "undo.moved_on", [{"id": other["id"], **now, "path_after": other["path_after"]}]
                )
                break
        else:
            _capitals_back(before, after)


def _is_folder(chain: _Chain) -> bool:
    return Path(chain.now).is_dir() or (
        not os.path.lexists(chain.now) and Path(_names(chain)[-1]).is_dir()
    )


def _deepest_first(chains: list[_Chain]) -> list[_Chain]:
    return sorted(chains, key=lambda c: -c.now.count("/"))


def _with_it(ours: list[Record], along: list[_Chain], call: Call) -> None:
    """A folder is back where it was, and what lies in it: the later records of those files say
    so. Before the folder's own is done with, so that a stop doesn't leave them behind."""
    numbers = {r["id"] for r in ours}
    renewed = []
    for chain in (c for c in along if c.carried & numbers):
        names = _names(chain)
        for (record, is_mine), was, to in zip(chain.records, names, names[1:], strict=False):
            if not is_mine and "within" not in record:
                renewed.append({"id": record["id"], "path_before": was, "path_after": to})
    if renewed:
        call("undo.moved_on", renewed)


def _names(chain: _Chain) -> list[str]:
    """A file's names without this job's, one after another: before each of its records, and
    after the last."""
    at = chain.began
    out = [at]
    for record, is_mine in chain.records:
        before, after = _path(record, "before"), _path(record, "after")
        if "within" in record:
            was, to = chain.ends.get(record["within"], ("", ""))
            if not is_mine and was and at.startswith(f"{was}/"):
                at = f"{to}{at[len(was) :]}"
            out.append(at)
            continue
        carries = not is_mine and record["action"] in ("move", "tags")
        if carries and before and after and before != after:
            # A name alone is given to the file in the folder it has without this job's; with
            # another folder, both are that write's: names that were right for two discs in
            # folders of their own may be one name in the same folder.
            named = Path(before).parent == Path(after).parent
            at = str(Path(at).with_name(Path(after).name)) if named else after
        out.append(at)
    return out


def _without(chain: _Chain) -> _Chain:
    """The later jobs' records of a file, with the names they give it without this one's."""
    names = _names(chain)
    first, by_this = next((r, m) for r, m in chain.records if "within" not in r)
    made = by_this and _path(first, "before") is None
    records: list[tuple[Record, bool]] = []
    for (record, is_mine), was, to in zip(chain.records, names, names[1:], strict=False):
        if not is_mine and "within" not in record:
            new = _path(record, "before") is None or (made and not records)
            paths = {"path_before": None if new else was, "path_after": to}
            records.append(({**record, **paths}, False))
    return _Chain(names[0], names[-1], records)


def _in_turn(chains: list[_Chain]) -> list[_Chain]:
    """The files so that none gets a name another of them still has."""
    pending, out = [(c, _names(c)[-1]) for c in chains], []
    while pending:
        held = {c.now for c, _ in pending}
        turn = next((i for i, (c, to) in enumerate(pending) if to == c.now or to not in held), 0)
        out.append(pending.pop(turn)[0])
    return out


def _told(call: Call, ours: list[Record], began: str, given: dict[str, Any]) -> None:
    call("undo.coming", {**given, "began": began, "mine": [r["id"] for r in ours]})


def _carried_on(chain: _Chain, ours: list[Record]) -> bool:
    """Whether a stop came after the file was touched: then the rest of what was to come is
    done, by the records kept for it."""
    from .applying import _sha

    coming = next((r["detail"]["next"] for r in ours if r["detail"].get("next")), None)
    if coming is None:
        return False
    now, at, sha = Path(chain.now), coming["at"], coming["sha"]
    if at is None:  # it was to go
        if now.exists():
            return False
    else:
        there = Path(at)
        if not (os.path.lexists(there) or os.path.lexists(now)):
            # Between two spellings of one name, on a disk that doesn't tell capitals apart.
            left = writing.hidden(there)
            if left is None or (sha and _sha(left) != sha):
                return False
            os.rename(left, there)
        if not there.exists() or (there == now and not sha):
            return False
        if _sha(there) != sha if sha else now.exists() and not undoing.twice(now, there):
            return False
        if there != now and writing.itself(now, there):
            writing.move(now, there)
        elif there != now and now.exists() and (not sha or _is_as_written(chain, now)):
            now.unlink()
    return True


def _is_as_written(chain: _Chain, path: Path) -> bool:
    """Whether a file is what the last of its records says: no one else wrote to it."""
    from .applying import _sha

    detail = next((r["detail"] for r, _ in reversed(chain.records) if r["action"] in _WRITES), None)
    if detail is None:
        return False
    if kept := detail.get("in_place"):
        return in_place.is_as_written(path, kept)
    return bool(_sha(path) == detail.get("sha_after"))


def _brought_back(mine: list[Record], others: list[_Chain], call: Call) -> None:
    """An album that gets its old folder back takes with it what came into the new one since,
    such as a cover written later. The records of those files say so then, also where a later
    rename took them on from there."""
    from .applying import _has_audio

    homes: dict[Path, set[Path]] = {}
    made = {_path(r, "after") for r in mine if r["action"] == "folder" and r["detail"].get("made")}
    for record in mine:
        # One done with before a stop says where it was.
        paths = record["detail"].get("done") or (record["path_before"], record["path_after"])
        before, after = paths
        carries = record["action"] in ("move", "tags") and before and after
        if carries and undoing.is_music(Path(after)):
            homes.setdefault(Path(after).parent, set()).add(Path(before).parent)
    told: set[int] = set()  # those renamed already, by the folder they lie in
    for new, old in sorted(homes.items(), key=lambda each: -len(each[0].parts)):
        # An album of disc folders again: what is of all of it goes beside them.
        home = min(old) if len(old) == 1 else min(old).parent
        if home == new or (len(old) > 1 and any(folder.parent != home for folder in old)):
            continue
        # Its capitals alone, on a disk that doesn't tell them apart: all that is in it.
        one = new.is_dir() and home.is_dir() and home.samefile(new)
        here = new.is_dir() and not _has_audio(new)
        # What another put there, or what was there before, is told by who made the folder.
        since = [
            c
            for c in others
            if Path(c.began).is_relative_to(new)
            and c.theirs
            and (str(new) in made or _path(c.theirs[0], "before") is None)
        ]
        known = None if str(new) in made else {c.now for c in since}
        there = {p for p in new.iterdir() if p.is_file()} if here else set()
        there = {p for p in there if known is None or str(p) in known}
        went = set()
        for path in sorted(p for p in there if not p.is_symlink() and not writing.is_temp(p.name)):
            if not os.path.lexists(home / path.name):
                writing.move(path, home / path.name)
                went.add(path)
        for chain in others:
            now = Path(chain.now)
            # One that went along just before a stop has its records still to follow it.
            left = now.parent == new and here and not now.exists()
            along = now in went or left or (one and now.is_relative_to(new))
            if id(chain) in told or (not along and not any(chain is c for c in since)):
                continue
            renewed, went_on = [], False
            for record, _ in chain.records:
                paths = {which: _path(record, which) for which in ("before", "after")}
                led = {w: p for w, p in paths.items() if p and Path(p).is_relative_to(new)}
                paths |= {w: str(home / Path(p).relative_to(new)) for w, p in led.items()}
                if led and "within" not in record:
                    path_of = {f"path_{which}": path for which, path in paths.items()}
                    renewed.append({"id": record["id"], **path_of})
                to = _path(record, "after")
                if not along and to and not Path(to).is_relative_to(new):
                    went_on = True  # a later one took it on; back in there, it was by one of those
                    break
            if renewed and (along or went_on):
                told.add(id(chain))
                call("undo.moved_on", renewed)


def _one(
    chain: _Chain,
    images: Mapping[str, bytes],
    out: Outcome,
    coming: Callable[[dict[str, Any]], None],
    roots: undoing.Roots,
) -> str:
    """One file: its content without this job's change, at the name it has without it; or a
    folder that went whole, by its name alone. coming: told what its records say then, before
    the file is touched. What there is to say of it, though it is done."""
    now = Path(chain.now)
    renewed = {r["id"]: dict(r) for r in chain.theirs}
    names = _names(chain)
    at = names[-1]
    for (record, is_mine), was, to in zip(chain.records, names, names[1:], strict=False):
        if is_mine or "within" in record:
            continue
        new = renewed[record["id"]]
        if _path(record, "before"):
            new["path_before"] = was
        if _path(record, "after"):
            new["path_after"] = to
        if new["detail"].get("to"):
            new["detail"] = {**new["detail"], "to": to}
    if _is_folder(chain):
        out.renewed += renewed.values()
        coming({"renewed": out.renewed, "at": at, "sha": None})
        _folder_back(now, Path(at), out)
        return ""
    made = [(r, m) for r, m in chain.records if r["action"] in ("cover", "file")]
    replaced = None
    if any(m for _, m in made):
        gone, replaced = _file_made(now, made, renewed)
        if gone:
            # What later jobs did with the file, such as giving it another name, is gone too.
            out.renewed += [{**r, "state": "undone"} for r in renewed.values()]
            coming({"renewed": out.renewed, "at": None})
            from .applying import not_there

            said = "" if now.exists() else not_there(now, made[-1][0])
            now.unlink(missing_ok=True)
            return said
    if not now.exists() and not replaced:
        if why := roots.away(now):
            raise Away(why)
        raise Changed(f"{now.name} is gone, so what was written to it couldn’t be put back.")
    if at != chain.now and os.path.lexists(at) and not writing.itself(now, Path(at)):
        raise Changed(f"{Path(at).name} couldn’t go back: another file has its old name.")
    tags = [(r, m) for r, m in chain.records if r["action"] == "tags"]
    changed = bool(replaced) or any(m for _, m in tags)
    # Made where it is to be, so that the file is as its records say until the one step that
    # puts the other in its place.
    there = Path(at)
    if not there.parent.is_dir():
        from .applying import _folder_again

        out.made += _folder_again(there.parent, None)
    temp = writing.beside(there)
    mark = _mark(now)
    try:
        if replaced:
            _cover_again(temp, now, there, images[replaced], made)
        elif changed:
            _tags(now, temp, tags, images, renewed, out)
        out.renewed += renewed.values()
        sha = undoing.sha_of(temp) if changed else None
        if changed:
            writing.settled(temp)
        coming({"renewed": out.renewed, "images": out.images, "at": at, "sha": sha})
        if not changed:
            if there != now:
                writing.move(now, there)
            return ""
        if _mark(now) != mark:
            raise Changed(_since(now))
        same = there == now or writing.itself(now, there)
        os.replace(temp, there)
        writing.settled(there.parent)
        if same and there != now:
            writing.move(now, there)  # its capitals, on a disk that doesn't tell them apart
        elif not same and now.exists():
            now.unlink()
            writing.settled(now.parent)
    finally:
        writing.gone(temp)
    return ""


def _folder_back(now: Path, there: Path, out: Outcome) -> None:
    """A folder back where it was; into the one there, if what went back before it made that."""
    from .applying import folder_into

    if there == now or not now.exists():
        return
    if there.is_dir() and not writing.itself(now, there):
        if there in out.made:  # with the rights the folder itself has
            writing.takes_its_place(now, there)
        if taken := folder_into(now, there):
            raise Changed(f"{taken} couldn’t go back: another file has its old name.")
    elif os.path.lexists(there) and not writing.itself(now, there):
        raise Changed(f"{there.name} couldn’t go back: another file has its old name.")
    else:
        writing.move(now, there)


def _file_made(
    now: Path, made: list[tuple[Record, bool]], renewed: dict[int, Record]
) -> tuple[bool, str | None]:
    """A cover or a lyrics file this job made or replaced: whether it is to go, and what it
    replaced, to be put back; where a later job replaced it, that one replaced what was there
    before instead."""
    from .applying import _sha

    index = max(i for i, (_, is_mine) in enumerate(made) if is_mine)
    record = made[index][0]
    replaced = record["detail"].get("replaced")
    if index + 1 < len(made):
        after = renewed[made[index + 1][0]["id"]]
        detail = {k: v for k, v in after["detail"].items() if k != "replaced"}
        after["detail"] = {**detail, **({"replaced": replaced} if replaced else {})}
        # And that is what is kept for it: named by no record, it would be tidied away.
        after["uses"] = [replaced] if replaced else []
        if not replaced:
            # There was none before the later one made it: nor one to be given other names.
            after["path_before"] = None
            for number in [n for n in renewed if record["id"] < n < after["id"]]:
                renewed[number]["state"] = "undone"
        return False, None
    if not now.exists():
        # What it replaced is there again: also where a cover of the other format took its
        # place, or the user deleted this one. Not where its folder went, nobody knows where.
        if replaced and not now.parent.is_dir():
            raise Changed(
                f"{now.name} is gone: it was deleted or moved since, so what it held before "
                "couldn’t be put back."
            )
        return not replaced, replaced
    sha = _sha(now)
    if sha == replaced:
        return False, None  # back already
    if sha != record["detail"].get("sha_after"):
        raise Changed(f"{now.name} changed since it was saved, so it was left as it is.")
    return not replaced, replaced


def _mark(path: Path) -> tuple[int, ...]:
    """What tells whether a file was written to meanwhile."""
    try:
        there = path.stat()
    except FileNotFoundError:
        return ()
    return there.st_ino, there.st_size, there.st_mtime_ns


def _cover_again(
    temp: Path, now: Path, there: Path, data: bytes, made: list[tuple[Record, bool]]
) -> None:
    """The cover this job replaced or took away, with the rights it had, or the one there has,
    or the music."""
    from .applying import _first_audio

    had = next((r["detail"].get("rights") for r, m in reversed(made) if m), None)
    temp.write_bytes(data)
    writing.with_rights(temp, now if now.exists() else _first_audio(there.parent), had)


def _tags(
    now: Path,
    temp: Path,
    tags: list[tuple[Record, bool]],
    images: Mapping[str, bytes],
    renewed: dict[int, Record],
    out: Outcome,
) -> None:
    """The file's tags without this job's change, worked out on a copy of it (temp)."""
    from .applying import _ends, _sha

    shutil.copyfile(now, temp)
    writing.takes_its_place(now, temp)
    first = next(i for i, (_, is_mine) in enumerate(tags) if is_mine)
    again: list[tuple[Record, raw_tags.Tags, int]] = []
    for record, is_mine in reversed(tags[first:]):
        version = raw_tags.version(temp)
        after = raw_tags.read(temp, version)
        head, tail = _ends(record, images)
        detail = record["detail"]
        if kept := detail.get("in_place"):
            if not in_place.is_as_written(temp, kept):
                raise Changed(_since(now))
            in_place.put_back(temp, kept, head, tail)
        else:
            if _sha(temp) != detail.get("sha_after"):
                raise Changed(_since(now))
            writing.rebuild(temp, head, tail, detail["digest"], detail.get("odd"))
        if not is_mine:
            again.append((record, raw_tags.changed(raw_tags.read(temp, version), after), version))
    for record, change, version in reversed(again):
        _written_again(temp, renewed[record["id"]], change, version, out)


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
