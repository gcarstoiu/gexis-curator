# SPDX-License-Identifier: GPL-3.0-or-later
"""What becomes of each group asked for of a mixed folder: its albums and its single songs are
told one by one, as asked (a job writes folders, but the user asked for albums), and again by
what went, with the reason for each file that stayed. Kept with the job's result, and with the
folder (detail["came"], by job)."""

from __future__ import annotations

import logging
import posixpath
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

log = logging.getLogger(__name__)

# The key of the row of a folder's single songs (as loose_rows.LOOSE).
SONGS = "loose"
# How many groups are told at most.
MOST = 300

# Why files of a group stayed.
NAMES = "names"
HAVE = "have"
TRACKLESS = "track"
DAMAGED = "damaged"
UNKNOWN = "unknown"
GONE = "gone"
NOT_WHOLE = "Not all of its files are on the release after all. Open it to see which."


def group(
    key: str,
    kind: str,
    title: str | None,
    artist: str | None,
    files: Collection[str],
    of: int | None,
    whole: bool,
) -> dict[str, Any]:
    """A group asked for, as the job keeps it."""
    return {
        "key": key,
        "kind": kind,
        "title": title,
        "artist": artist,
        "files": sorted(files),
        "of": of,
        "whole": whole,
    }


def going(groups: Iterable[Mapping[str, Any]], job: int) -> list[dict[str, Any]]:
    """The groups a job is still to write, as the row says: how many files each."""
    return [
        {
            "job": job,
            **{k: g[k] for k in ("key", "kind", "title", "artist")},
            "files": len(g["files"]),
        }
        for g in groups
    ]


def _files(n: int) -> str:
    return "1 file" if n == 1 else f"{n} files"


def _stayed(n: int, folder: str) -> str:
    if n == 1:
        return f"1 file stayed: a file of that name is in {folder} already."
    return f"{n} files stayed: files of these names are in {folder} already."


def _have(n: int, folder: str) -> str:
    if n == 1:
        return f"1 file stayed: that track is in {folder} already."
    return f"{n} files stayed: these tracks are in {folder} already."


def _no_track(n: int) -> str:
    return f"{_files(n)} {'is' if n == 1 else 'are'} on no track of the release, and stayed."


def _damaged(n: int) -> str:
    return f"{_files(n)} {'is' if n == 1 else 'are'} damaged, and stayed."


def missing(names: Sequence[str]) -> str:
    """Which files an album was to be of aren't there any more, by name where they are few."""
    few = sorted(posixpath.basename(n) for n in names)
    n = len(few)
    who = _files(n) if n > 3 else " and ".join(filter(None, [", ".join(few[:-1]), few[-1]]))
    return f"{who} {'is' if n == 1 else 'are'} gone since the folder was identified."


def _unknown(folder: str) -> str:
    return f"{folder} is in the library already, and isn’t known to be another album."


def twin(folder: str) -> str:
    """Why an album stays: it goes from another folder of the same press."""
    return f"The same album goes from {folder}."


def folder_of(path: str) -> str:
    """The folder a file's path in the library is in."""
    return posixpath.dirname(path)


def where(paths: Iterable[str]) -> str | None:
    """The folder a group went to: the one its files share, or the one above their disc folders."""
    folders = sorted({folder_of(p) for p in paths})
    if not folders:
        return None
    if len(folders) == 1:
        return folders[0]
    common = posixpath.commonpath(folders) if all(folders) else ""
    return common or folders[0]


def compared(
    groups: Sequence[Mapping[str, Any]],
    went: Mapping[str, str],
    stays: Mapping[str, tuple[str, str]],
    whole: Collection[str] = (),
) -> list[dict[str, Any]]:
    """Each group with what went of it. went: each file that went, with its path in the library;
    stays: each file that didn't, with why (TRACKLESS, DAMAGED, UNKNOWN or NAMES: the reason's
    code, and the folder it is about); whole: groups that weren't written at all as not all of
    their files are on their release."""
    out = []
    for each in groups:
        files = list(each["files"])
        gone = [f for f in files if f in went]
        said: list[str] = []
        if each["key"] in whole and not gone:
            said.append(NOT_WHOLE)
        else:
            by: dict[tuple[str, str], int] = {}
            for f in files:
                if f in went or f not in stays:
                    continue
                by[stays[f]] = by.get(stays[f], 0) + 1
            for (code, folder), n in sorted(by.items()):
                if code == UNKNOWN:
                    said.append(_unknown(folder))
                elif code == TRACKLESS:
                    said.append(_no_track(n))
                elif code == DAMAGED:
                    said.append(_damaged(n))
                elif code == GONE:
                    said.append(missing([f for f in files if stays.get(f) == (code, folder)]))
                elif code == HAVE:
                    said.append(_have(n, folder))
                else:
                    said.append(_stayed(n, folder))
        left = len(files) - len(gone)
        if left and not said:
            said.append(f"{_files(left)} stayed.")
        out.append(
            {
                **{k: each[k] for k in ("key", "kind", "title", "artist")},
                "asked": len(files),
                "went": len(gone),
                "to": where(went[f] for f in gone),
                "why": " ".join(said) or None,
            }
        )
    return out


def faults(before: Mapping[str, str], groups: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Why groups of a folder weren't written whole, by their keys, after a job: that of a group
    that went whole now is gone."""
    out = dict(before)
    for g in groups:
        if g["went"] >= g["asked"]:
            out.pop(str(g["key"]), None)
        elif g["why"]:
            out[str(g["key"])] = g["why"]
    return out


def told(came: Sequence[Mapping[str, Any]], job: int, proposal: int) -> None:
    """One line in the log with the counts of a job's groups of a folder; no names."""
    whole = sum(1 for c in came if c["went"] == c["asked"])
    part = sum(1 for c in came if 0 < c["went"] < c["asked"])
    none = len(came) - whole - part
    if part or none:
        log.warning(
            "Of %d groups, %d went whole, %d in part and %d not at all",
            len(came),
            whole,
            part,
            none,
            extra={"job": job, "proposal": proposal},
        )


def _folded(lines: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The lines of one group over the jobs that wrote it, oldest first, as one story: what a
    later job wrote of what stayed adds to what went before; a group that went whole later has
    no earlier line that said it didn't."""
    out: list[dict[str, Any]] = []
    for each in lines:
        last = out[-1] if out else None
        whole = each["went"] == each["asked"]
        if last is None or last["went"] == last["asked"]:
            out.append(dict(each))
        elif each["asked"] <= last["asked"] - last["went"] and each["went"]:
            # The rest of what stayed went now: the group's own line takes it in.
            went = last["went"] + each["went"]
            last.update(job=each["job"], went=went, to=each["to"] or last["to"])
            last["why"] = None if went >= last["asked"] else each["why"]
        elif whole:
            out[-1] = dict(each)
        else:
            out.append(dict(each))
    return out


def listed(detail: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What came of the jobs that wrote a folder's groups, newest job first, as a row says. Of
    what an Undo took back (a job none of whose files are among those that went) there is no
    line; a group that was written in two times is one line; the single songs of each job
    have a line of their own."""
    kept = {str(job) for job in (detail.get("done") or {}).values()}
    came = detail.get("came") or {}
    by_key: dict[str, list[dict[str, Any]]] = {}
    out: list[dict[str, Any]] = []
    for job in sorted(came, key=int):
        for c in came[job]:
            if c["went"] and job not in kept:
                continue
            each = {"job": int(job), "at": len(out) + sum(map(len, by_key.values())), **c}
            if c["key"] == SONGS:
                out.append(each)
            else:
                by_key.setdefault(str(c["key"]), []).append(each)
    for lines in by_key.values():
        out += _folded(lines)
    out.sort(key=lambda c: (-c["job"], c["at"]))
    return [{k: v for k, v in c.items() if k != "at"} for c in out][:MOST]
