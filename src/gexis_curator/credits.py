# SPDX-License-Identifier: GPL-3.0-or-later
"""The credits mediafile has no field for (decision 0067): conductors, performers with
what they play or sing, producers, engineers and mixers; the work and its movement. Read
from and written to each tag format under Picard's names (its tag-mapping appendix):
Vorbis CONDUCTOR, PERFORMER "Name (instrument)", PRODUCER, ENGINEER, MIXER, WORK,
MOVEMENTNAME and MOVEMENT; ID3 TPE3, TMCL and TIPL (IPLS in ID3v2.3), TXXX:WORK, MVNM and
MVIN; MP4's freeform credits, ©wrk, ©mvn and ©mvi; APEv2's and ASF's names. A format with
no place for one (MP4 and ASF performers, ASF movements) goes without it. An orchestra is
also written as BAND (TXXX:BAND), the only form Lyrion showed it in (Finding 015); and an
ID3v2.3 file keeps its disc subtitle in TSST, which Lyrion reads there as Picard writes it,
though converting to v2.3 drops it."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import mutagen
import mutagen.id3 as id3
from mutagen.mp4 import MP4FreeForm

from .several import FAMILY

LISTS = ("conductors", "producers", "engineers", "mixers")
FIELDS = (*LISTS, "performers", "work", "movementname", "movement")

# The roles ID3 keeps in TIPL; any other a person has there, as ID3v2.3's IPLS read back
# holds both, is what they played or sang.
_INVOLVED = {"producers": "producer", "engineers": "engineer", "mixers": "mix"}
_OTHER_INVOLVED = {"arranger", "dj-mix", "mastering", "recording", "editor", "lyricist"}

_KEYS: dict[str, dict[str, str]] = {
    "vorbis": {
        "conductors": "CONDUCTOR",
        "producers": "PRODUCER",
        "engineers": "ENGINEER",
        "mixers": "MIXER",
        "performers": "PERFORMER",
        "work": "WORK",
        "movementname": "MOVEMENTNAME",
        "movement": "MOVEMENT",
    },
    "ape": {
        "conductors": "Conductor",
        "producers": "Producer",
        "engineers": "Engineer",
        "mixers": "Mixer",
        "performers": "Performer",
        "work": "Work",
        "movementname": "MOVEMENTNAME",
        "movement": "MOVEMENT",
    },
    "mp4": {
        "conductors": "----:com.apple.iTunes:CONDUCTOR",
        "producers": "----:com.apple.iTunes:PRODUCER",
        "engineers": "----:com.apple.iTunes:ENGINEER",
        "mixers": "----:com.apple.iTunes:MIXER",
        "work": "\xa9wrk",
        "movementname": "\xa9mvn",
        "movement": "\xa9mvi",
    },
    "asf": {
        "conductors": "WM/Conductor",
        "producers": "WM/Producer",
        "engineers": "WM/Engineer",
        "mixers": "WM/Mixer",
        "work": "WM/Work",
    },
}
# The raw keys written here, lower case, as tags.KNOWN lists what the curator reads.
KEYS = {k.lower() for keys in _KEYS.values() for k in keys.values()} | {
    "tpe3",
    "tmcl",
    "tipl",
    "ipls",
    "txxx:work",
    "mvnm",
    "mvin",
    "band",
    "txxx:band",
}
_BAND = {"vorbis": "BAND", "id3": "TXXX:BAND"}
_PLAYED = re.compile(r"^(?P<name>.*?)\s*\((?P<role>[^()]*)\)$")


def _opened(path: Path) -> tuple[Any, str]:
    opened = mutagen.File(str(path))
    if opened is None:
        raise ValueError(f"{path.name}: not a format mutagen knows")
    return opened, FAMILY[type(opened).__name__]


def _performer(text: str) -> list[str]:
    """ "Name (violin)" as [role, name]; a bare name has no role."""
    found = _PLAYED.match(text.strip())
    return [found["role"].strip(), found["name"].strip()] if found else ["", text.strip()]


def _as_text(pair: list[str]) -> str:
    role, name = pair
    return f"{name} ({role})" if role else name


def same_text(held: list[list[str]] | None, given: list[list[str]] | None) -> bool:
    """Whether performers are the same text in a file that holds them as text: "Name (US)" is
    what US by Name is written as, and a performer called just that, who has no role."""
    return [_as_text(p) for p in held or []] == [_as_text(p) for p in given or []]


def read(path: Path) -> dict[str, Any]:
    """The credits a file carries, as matching compares them: lists of names, performers
    as [role, name] pairs, the work and movement's name as text, the movement a number."""
    opened, kind = _opened(path)
    tags = opened.tags
    if tags is None:
        return {}
    if kind == "id3":
        return _read_id3(tags)
    keys = _KEYS[kind]
    out: dict[str, Any] = {}
    for field, key in keys.items():
        values = _values(tags, kind, key)
        if not values:
            continue
        if field in LISTS:
            out[field] = values
        elif field == "performers":
            out[field] = [_performer(v) for v in values]
        elif field == "movement":
            number = _number(values[0])
            if number:
                out[field] = number
        else:
            out[field] = values[0]
    return out


def _number(value: Any) -> int | None:
    found = re.match(r"\s*(\d+)", str(value))
    return int(found[1]) if found else None


def _values(tags: Any, kind: str, key: str) -> list[str]:
    found = tags.get(key)
    if found is None:
        return []
    if kind == "mp4" and key.startswith("----:"):
        return [bytes(v).decode("utf-8", "replace") for v in found if bytes(v)]
    if kind == "ape" and hasattr(found, "__iter__"):
        found = list(found)  # as text, its several values are one, joined by a null
    if not isinstance(found, list):
        found = [found]
    return [str(v) for v in found if str(v)]


def _read_id3(tags: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    conductors = [str(v) for f in tags.getall("TPE3") for v in f.text if str(v)]
    if conductors:
        out["conductors"] = conductors
    performers = [[str(r), str(n)] for f in tags.getall("TMCL") for r, n in f.people]
    for frame in [*tags.getall("TIPL"), *tags.getall("IPLS")]:
        for role, name in frame.people:
            role, name = str(role), str(name)
            field = next((f for f, r in _INVOLVED.items() if r == role.lower()), None)
            if field:
                out.setdefault(field, [])
                if name not in out[field]:
                    out[field].append(name)
            elif role.lower() not in _OTHER_INVOLVED and [role, name] not in performers:
                performers.append([role, name])
    if performers:
        out["performers"] = [["" if r == "performer" else r, n] for r, n in performers]
    for frame in tags.getall("TXXX:WORK"):
        if frame.text and str(frame.text[0]):
            out["work"] = str(frame.text[0])
    for frame in tags.getall("MVNM"):
        if frame.text and str(frame.text[0]):
            out["movementname"] = str(frame.text[0])
    for frame in tags.getall("MVIN"):
        number = _number(frame.text[0]) if frame.text else None
        if number:
            out["movement"] = number
    return out


def write(path: Path, values: dict[str, Any], v23: bool) -> None:
    """Write these credits; a field given None is taken off. The rest of the file's tags
    stay as they are, the other people of ID3's TIPL (arrangers) among them. "disctitle",
    for an ID3v2.3 file only, is its disc subtitle, kept in TSST."""
    opened, kind = _opened(path)
    if opened.tags is None:
        opened.add_tags()
    tags: Any = opened.tags
    _band(tags, kind, values)
    if kind == "id3":
        _write_id3(tags, values)
        if v23:
            # As mediafile does: back to v2.3's frames; TMCL and TIPL become IPLS.
            tags.update_to_v23()
            if values.get("disctitle"):
                tags.delall("TSST")
                tags.add(id3.TSST(encoding=1, text=[str(values["disctitle"])]))  # type: ignore[no-untyped-call]
        opened.save(v2_version=3 if v23 else 4, v23_sep="/")
        return
    keys = _KEYS[kind]
    for field, given in values.items():
        key = keys.get(field)
        if key is None:
            continue
        if not given:
            if key in tags:
                del tags[key]
            continue
        if field == "performers":
            texts = [_as_text(p) for p in given]
        elif field in LISTS:
            texts = [str(v) for v in given]
        else:
            texts = [str(given)]
        if kind == "mp4" and key.startswith("----:"):
            tags[key] = [MP4FreeForm(t.encode("utf-8")) for t in texts]  # type: ignore[no-untyped-call]
        elif kind == "mp4" and field == "movement":
            tags[key] = [int(given)]
        else:
            tags[key] = texts
    opened.save()


def _band(tags: Any, kind: str, values: dict[str, Any]) -> None:
    """The orchestras among the performers, as BAND too (Finding 015)."""
    key = _BAND.get(kind)
    if key is None or "performers" not in values:
        return
    bands = [n for r, n in values["performers"] or [] if r == "orchestra"]
    if not bands:
        return
    if kind == "id3":
        tags.delall(key)
        tags.add(id3.TXXX(encoding=3, desc="BAND", text=bands))  # type: ignore[no-untyped-call]
    else:
        tags[key] = bands


def v23_disctitle(path: Path) -> str | None:
    """An ID3v2.3 file's disc subtitle in TSST, which mediafile's saving drops."""
    opened, kind = _opened(path)
    if kind != "id3" or opened.tags is None:
        return None
    frames = opened.tags.getall("TSST")
    return str(frames[0].text[0]) if frames and frames[0].text else None


def _write_id3(tags: Any, values: dict[str, Any]) -> None:
    if "conductors" in values:
        tags.delall("TPE3")
        if values["conductors"]:
            tags.add(id3.TPE3(encoding=3, text=list(values["conductors"])))  # type: ignore[no-untyped-call]
    if "performers" in values:
        tags.delall("TMCL")
        # An ID3v2.3 file read back has its performers in TIPL (IPLS): they go too.
        kept = [
            [r, n]
            for f in tags.getall("TIPL")
            for r, n in f.people
            if str(r).lower() in _INVOLVED.values() or str(r).lower() in _OTHER_INVOLVED
        ]
        tags.delall("TIPL")
        if kept:
            tags.add(id3.TIPL(encoding=3, people=kept))  # type: ignore[no-untyped-call]
        if values["performers"]:
            people = [[r or "performer", n] for r, n in values["performers"]]
            tags.add(id3.TMCL(encoding=3, people=people))  # type: ignore[no-untyped-call]
    involved = {f: values[f] for f in _INVOLVED if f in values}
    if involved:
        people = [
            [r, n]
            for f in tags.getall("TIPL")
            for r, n in f.people
            if not any(str(r).lower() == _INVOLVED[k] for k in involved)
        ]
        for field, names in involved.items():
            people += [[_INVOLVED[field], str(n)] for n in names or []]
        tags.delall("TIPL")
        if people:
            tags.add(id3.TIPL(encoding=3, people=people))  # type: ignore[no-untyped-call]
    for field, key, frame in (
        ("work", "TXXX:WORK", None),
        ("movementname", "MVNM", id3.MVNM),
        ("movement", "MVIN", id3.MVIN),
    ):
        if field not in values:
            continue
        tags.delall(key)
        given = values[field]
        if not given:
            continue
        if frame is None:
            tags.add(id3.TXXX(encoding=3, desc="WORK", text=[str(given)]))  # type: ignore[no-untyped-call]
        else:
            tags.add(frame(encoding=3, text=[str(given)]))
