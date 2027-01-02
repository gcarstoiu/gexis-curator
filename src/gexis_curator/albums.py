# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library page (Phase 12, decision 0040): every album of a library as the last check
read it, one album with its tracks, its cover, and a search through track titles and file
names. Everything here is read from the index; only a cover embedded in a file is read
from the file itself.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import unicodedata
from collections import Counter, OrderedDict
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, web
from mediafile import ImageType, MediaFile, UnreadableFileError

from .alone import alone
from .answers import worked_out
from .body import NO_ALBUM, NO_LIBRARY, UNEXPECTED, read_json, refuse
from .checks import LOSSLESS, band, describe, hurt, shown, told
from .counting import COULDNT_SAYS
from .covers import COVERS_KEY, Covers
from .library import SERVICE_KEY, Libraries, lies_in
from .listing import AUDIO, cover_file
from .listing import left_out as out_of_listing
from .naming import Left, left_out, standing
from .outside import CLIENT_KEY
from .proposals import MATCH_KEY, TEMPLATE, WAITS, MatchService, place
from .tags import (
    EDIT_ALBUM,
    EDIT_TRACK,
    KEEP_OLD,
    plain_name,
    read_album,
    read_by,
    read_file,
    shown_over,
)

# Loose tracks are of every year and genre: most of them say nothing of the collection.
_NO_YEAR: dict[str, Any] = {"year": None, "genre": ""}

log = logging.getLogger(__name__)


def _service(request: web.Request) -> tuple[MatchService, dict[str, Any] | None]:
    service = request.app[MATCH_KEY]
    return service, service.libraries.found(int(request.match_info["id"]))


def _not_again(brief: Mapping[str, Any]) -> bool:
    """Whether an identified album couldn't be identified again, the last time it was asked."""
    return brief["state"] in ("applied", "up to date") and bool(brief["detail"].get("look_failed"))


def listed(
    service: MatchService,
    library: int,
    lyrics: Mapping[str, dict[str, Any]] | None = None,
    sound: Mapping[str, str] | None = None,
    asked: Mapping[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Each album as the page lists it: its kept summary, cover file, when it came in,
    what matching made of it, and, for the filters (decision 0053), what the lyrics
    look-up and the sound analysis found and when the curator last wrote it."""
    named = service.libraries.named(library)
    covers = service.libraries.covers(library)
    briefs = {p["folder"]: p for p in service.proposals.briefs(library)}
    # A disc folder joined into an album has that album's proposal (decision 0076).
    album_of = service.album_of(library)
    # Whether each album's files name a release: with its state, where it is shown (0079).
    releases = service.named_releases(library)
    lyrics, sound, asked = lyrics or {}, sound or {}, asked or {}
    # An album of disc folders is one album (decisions 0076, 0079), listed by the folder
    # holding its discs, its cover and what was found for it its first disc's.
    discs = service.libraries.discs(library)
    units = {f: s for f, s in named.items() if f not in album_of}
    whole: dict[str, tuple[Sequence[str], Mapping[str, Any]]] = {}

    def of_discs(unit: str) -> None:
        album = service.libraries.album(library, unit)
        if album and album["files"]:
            units[unit] = describe(album)
            whole[unit] = (discs[unit], album)

    def of_none(unit: str) -> Callable[[Exception], None]:
        def stand(_: Exception) -> None:
            units[unit] = {"title": unit, "files": 0}

        return stand

    for unit in discs:
        alone(
            partial(of_discs, unit),
            of_none(unit),
            log,
            "An album of disc folders couldn't be read",
            library,
            unit,
        )
    names = _names(service, library, named, briefs, whole)
    # Files that play though they are damaged (decision 0127).
    hurt = Counter(
        album_of.get(f["folder"], f["folder"])
        for f in service.libraries.wrong(library)
        if (f["wrong"] or {}).get("small") and not (f["wrong"] or {}).get("left")
    )

    def album_row(
        folder: str,
        summary: Mapping[str, Any],
        brief: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        first = (discs.get(folder) or [folder])[0]
        cover, added = covers.get(first, (None, None))
        # What Use left for Rename, whatever was written since (editing.left_by_use); its own
        # changes say it where Use wrote before that was kept.
        rest = (brief["detail"].get("for_rename") or {}) if brief else {}
        used = bool(brief and brief["state"] == "applied" and brief["detail"].get("tags_only"))
        # Of an album of disc folders, its own; one kept before rc.30 is by its first disc.
        look = lyrics.get(folder) or lyrics.get(first)
        said = look.get("tracks") if look else None
        # Lyrics proposed that nothing waits to write: a track found without lyrics in its
        # file was undone or discarded, and is to be looked up again (rc.20 findings).
        again = bool(
            look
            and look.get("state") in ("proposed", "again")
            and not (brief and brief["state"] in WAITS)
        )
        # Its tracks without lyrics, by where they stand (rc.10 findings); kept apart from
        # the summary, which lists their names.
        without = summary.get("unlyriced")
        quiet = set(summary.get("voiceless") or [])
        counts: dict[str, int] | None = None
        if isinstance(without, list):
            counts = dict.fromkeys(("instrumental", "waiting", "notfound", "notlooked"), 0)
            for name in without:
                kind = unworded(said, name, name in quiet)
                counts["notlooked" if again and kind == "waiting" else kind] += 1
        return {
            "folder": folder,
            **shown(summary),
            **(_NO_YEAR if brief and brief["detail"].get("collection") else {}),
            "words": counts,
            "cover_file": cover,
            "added": added,
            # One whose last look-up failed keeps its place, and says so.
            "state": ("failed" if _not_again(brief) else brief["state"]) if brief else None,
            "proposal": brief["id"] if brief else None,
            # Why an edit of it couldn't be written, which waits for the user (0107).
            "unwritten": brief["detail"].get("apply_error")
            if brief and brief["state"] == "edited"
            else None,
            "place": place(brief, releases.get(folder, False)),
            # Loose tracks kept together, or an artist's (decision 0097).
            "loose": bool(brief and brief["detail"].get("collection")),
            # How many of its files are damaged; and how many it has with those set aside
            # as it came into the library.
            "hurt": hurt[folder],
            "of": (brief["detail"].get("of") if brief else None) or 0,
            # Disc folders it is in, which Rename puts in one (decision 0079); and, Use
            # having written its tags only, its tracks in other albums' folders, which
            # Rename brings to it, and the other albums its folder holds, which Rename
            # puts in their own (0077, 0078).
            "discs": len(discs.get(folder) or []),
            "strays": len(
                rest.get("strays")
                or ((brief or {}).get("brief", {}).get("pulls") if used else None)
                or []
            ),
            "split": len(rest["parts"][1:])
            if rest.get("parts")
            else len((brief or {}).get("brief", {}).get("parts") or [])
            if used
            else 0,
            # Whether Rename would change its folder or any file's name (naming.py).
            **_renames(names.get(folder) or {}, brief),
            # Whether matching found any release for it: "No release found" if not.
            "found": bool(brief and brief["brief"].get("top")),
            "looked": (
                {"state": look["state"], "instrumental": look["instrumental"]} if look else None
            ),
            "analysed": sound.get(folder) or sound.get(first),
            # The actions under way that have yet to come to it.
            "asked": asked.get(folder) or [],
            "written": brief["updated"] if brief and brief["state"] == "applied" else None,
        }

    def unread(folder: str, summary: Mapping[str, Any]) -> Callable[[Exception], dict[str, Any]]:
        """Not left out of the list: the album is there, and says it couldn't be read."""

        def row(_: Exception) -> dict[str, Any]:
            files = int(summary.get("files") or 0)
            # What the screens read of every row, as of an album of which nothing is known.
            blank = {
                "title": folder,
                "files": files,
                "artist": "",
                "formats": [],
                "year": None,
                "genre": "",
                "seconds": 0,
                "matched": False,
                "embedded": 0,
                "unreadable": files,
                "wrong": 0,
                "played": False,
                "quality": "",
            }
            # Made of nothing that can fail again: the fault that brought it here may be in
            # anything album_row reads.
            return {
                "folder": folder,
                **blank,
                "words": None,
                "cover_file": None,
                "added": None,
                "state": None,
                "proposal": None,
                "unwritten": None,
                "place": "library",
                "loose": False,
                "hurt": 0,
                "of": 0,
                "discs": 0,
                "strays": 0,
                "split": 0,
                "rename": False,
                "to": None,
                "unsure": False,
                "beside": False,
                "stays": None,
                "edition": "",
                "bare": False,
                "twice": False,
                "found": False,
                "looked": None,
                "analysed": None,
                "asked": [],
                "written": None,
                "error": COULDNT_SAYS,
            }

        return row

    out = []
    for folder, summary in sorted(units.items()):
        out.append(
            alone(
                partial(album_row, folder, summary, briefs.get(folder)),
                unread(folder, summary),
                log,
                "An album couldn't be listed",
                library,
                folder,
            )
        )
    return out


def _names(
    service: MatchService,
    library: int,
    named: Mapping[str, Mapping[str, Any]],
    briefs: Mapping[str, Mapping[str, Any]],
    discs: Mapping[str, tuple[Sequence[str], Mapping[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """What Rename would make of each album (naming.standing)."""
    found = service.libraries.found(library)
    if found is None:
        return {}
    ignored = service.libraries.ignored(library)
    left = {}
    for folder in {*ignored, *briefs, *discs}:
        rest = ((briefs.get(folder) or {}).get("detail") or {}).get("for_rename") or {}
        out = left_out(ignored, folder, discs[folder][0] if folder in discs else ())
        if out or rest:
            left[folder] = Left(out, rest)
    template = service.libraries.landing(found).get("template") or TEMPLATE
    return standing(service.libraries, library, template, named, left, discs)


def _renames(name: Mapping[str, Any], brief: Mapping[str, Any] | None) -> dict[str, Any]:
    """An album's row, as far as its names go: whether Rename would change them, the folder it
    would get, or why it can't have it; which edition it is, where another album has its
    folder's name; whether one of several albums in its folder has no cover."""
    detail = (brief or {}).get("detail") or {}
    kept = detail.get("for_rename") or {}
    whole = (brief or {}).get("brief") or {}
    before = brief is not None and brief["state"] == "applied" and detail.get("tags_only")
    # Used by a version that didn't keep what Use left for Rename, of which the answer doesn't
    # know then: that a folder's files go into several folders is no reason to stay.
    of_use = whole.get("pulls") or whole.get("parts") or whole.get("extra")
    left = bool(before and not kept and of_use)
    left = left and not name.get("settled")
    why = None if left else name.get("why")
    parts = kept.get("parts") or []
    rename = left or bool(name.get("rename") and not why)
    return {
        "rename": rename and not detail.get("collection"),
        "to": name.get("to"),
        # Its names are made of what the next check reads of its files.
        "unsure": bool(name.get("unsure")),
        "beside": bool(name.get("beside")),
        "stays": why,
        "edition": name.get("edition") or "",
        "bare": bool(name.get("bare")),
        # Whether the albums its folder holds are one, twice.
        "twice": len(parts) > 1 and len({p.get("release") for p in parts}) == 1,
    }


async def list_albums(request: web.Request) -> web.Response:
    service, library = _service(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    # Imported here: both modules build on this one's neighbours.
    from .lyrics import LYRICS_KEY
    from .sound import OFFERED, SOUND_KEY

    lyrics, sound = request.app.get(LYRICS_KEY), request.app.get(SOUND_KEY)

    def gather() -> list[dict[str, Any]]:
        return listed(
            service,
            library["id"],
            lyrics.lyrics.looked(library["id"]) if lyrics else None,
            # What is to be proposed again shows as not analysed (rc.20 findings).
            {f: s for f, s in sound.states(library["id"]).items() if s not in OFFERED}
            if sound
            else None,
            service.jobs.coming(library["id"]),
        )

    return await worked_out(request, lambda: {"albums": gather()}, lasting=True)


# Letters with a stroke or two in one, which aren't a letter and an accent: as they are typed
# where a keyboard has none (ui/src/lib/search.js has the same).
_TYPED = str.maketrans(
    {"ø": "o", "ł": "l", "đ": "d", "ð": "d", "ħ": "h", "\N{LATIN SMALL LETTER DOTLESS I}": "i"}
    | {"æ": "ae", "œ": "oe", "þ": "th"}
)


def folded(text: str) -> str:
    """A text to search in or for: whatever the case, and with or without its accents, which are
    stored in two ways that look the same."""
    apart = unicodedata.normalize("NFD", text).casefold().translate(_TYPED)
    return "".join(c for c in apart if not "\u0300" <= c <= "\u036f")


def searched(service: MatchService, library: int, text: str) -> dict[str, str]:
    """Albums with a track title or file name holding the text, each with the first
    such track, as "Track 3: Neon" or "File: 03 neon.mp3"."""
    wanted = folded(text)
    found: dict[str, str] = {}
    album_of = service.album_of(library)  # disc folders joined into an album (0076)
    rows = service.libraries.conn.execute(
        "SELECT folder, name, json_extract(tags, '$.title'), json_extract(tags, '$.track')"
        " FROM files WHERE library_id = ? ORDER BY folder, name",
        (library,),
    )
    for home, name, title, track in rows:
        folder = album_of.get(home, home)
        if folder in found:
            continue
        if title and wanted in folded(str(title)):
            found[folder] = f"Track {track}: {title}" if track else f"Track: {title}"
        elif wanted in folded(name):
            found[folder] = f"File: {name}"
    return found


async def search_albums(request: web.Request) -> web.Response:
    service, library = _service(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    text = request.query.get("q", "").strip()
    if len(text) < 2:
        return web.json_response({"found": {}})
    found = await asyncio.to_thread(searched, service, library["id"], text)
    return web.json_response({"found": found})


def _within(root: Path, folder: str) -> Path | None:
    root = Path(os.path.realpath(root))
    path = Path(os.path.realpath(root / folder))
    return path if path == root or root in path.parents else None


async def show_album(request: web.Request) -> web.Response:
    """One album: its tracks as the index has them, its cover, and its proposal."""
    service, library = _service(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    folder = request.query.get("folder", "")
    album = service.libraries.album(library["id"], folder)
    if album is None:
        return refuse("not found", NO_ALBUM, 404)
    # An album of disc folders (decision 0076) has no summary of its own: worked out here.
    named = shown(service.libraries.named_one(library["id"], folder) or describe(album))
    covers = service.libraries.covers(library["id"])
    held = [covers[f] for f in album.get("pieces") or [folder] if f in covers]
    cover = next((c for c, _ in held if c), None)
    added = held[0][1] if held else None
    # A disc folder joined into an album has that album's proposal (decision 0076).
    found = service.proposals.find(
        library["id"], service.album_of(library["id"]).get(folder, folder)
    )
    left = service.left(library["id"], folder)
    # The album each track of a collection is from (decision 0097).
    of = (((found or {}).get("chosen") or {}).get("loose") or {}).get("of") or {}
    keep = ("title", "artist", "albumartist", "album", "track", "disc", "year", "genre")
    return web.json_response(
        {
            "folder": folder,
            "path": str(Path(library["folder"]) / folder),
            **named,
            **(_NO_YEAR if ((found or {}).get("detail") or {}).get("collection") else {}),
            "cover_file": cover,
            "added": added,
            "files": [
                {
                    "name": f["name"],
                    "format": f["format"],
                    "length": f["length"] if isinstance(f["length"], int | float) else None,
                    "images": f["images"],
                    "error": f["error"],
                    # What keeps it from playing (decision 0113), or is damaged in it (0125).
                    "wrong": told(f) or hurt(f) or None,
                    # Left as it is (Phase 12): matching and editing skip it.
                    "ignored": f["name"] in left,
                    "tags": {k: v for k, v in f["tags"].items() if k in keep},
                    **({"of": of[f["name"]][:2]} if f["name"] in of else {}),
                }
                for f in album["files"]
            ],
            "proposal": {
                "id": found["id"],
                "state": found["state"],
                "found": bool(found["candidates"]),
                "error": found["detail"].get("error") or found["detail"].get("pick_error"),
            }
            if found
            else None,
        }
    )


async def album_tags(request: web.Request) -> web.Response:
    """Every tag of an album's files, read from the files now (Phase 14, decision 0042), and
    which fields can be edited for the album and for each track."""
    service, library = _service(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    folder = request.query.get("folder", "")
    album = service.libraries.album(library["id"], folder)
    if album is None:
        return refuse("not found", NO_ALBUM, 404)
    names = [f["name"] for f in album["files"]]
    files = await asyncio.to_thread(read_album, Path(library["folder"]) / folder, names)
    return web.json_response(
        {"files": files, "editable": {"album": list(EDIT_ALBUM), "track": list(EDIT_TRACK)}}
    )


# Home's facts (decision 0056): tempo in steps of 20 BPM.
TEMPO_STEPS = (80, 100, 120, 140, 160, 180)


def _tempo(bpm: int) -> str:
    if bpm < TEMPO_STEPS[0]:
        return f"Under {TEMPO_STEPS[0]}"
    for low, high in pairwise(TEMPO_STEPS):
        if bpm < high:
            return f"{low} to {high - 1}"
    return f"{TEMPO_STEPS[-1]} and over"


# The twelve keys from C up to B, as Home names them (rc.10 findings).
PITCHES = ("C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")
_LETTER = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
_CAMELOT = re.compile(r"^(\d{1,2})\s*([ab])$", re.I)
_OPEN_KEY = re.compile(r"^(\d{1,2})\s*([dm])$", re.I)
_NAMED = re.compile(r"^([a-g])\s*([#b]?)\s*(.*)$", re.I)
_MAJOR = {"", "maj", "major"}
_MINOR = {"m", "min", "minor"}


def key_of(value: str) -> tuple[int, str] | None:
    """A key as written by any program, as its pitch (0 = C … 11 = B) and "major" or
    "minor": by name (Am, C#, Eb minor, F♯ maj), Camelot (8B = C major, 8A = A minor) or
    Open Key (1d = C major, 1m = A minor). None when it is none of these."""
    text = value.strip().replace("♯", "#").replace("♭", "b")
    if found := _CAMELOT.match(text):
        n = int(found[1])
        if not 1 <= n <= 12:
            return None
        major = 7 * (n - 8) % 12
        return (major, "major") if found[2].lower() == "b" else ((major + 9) % 12, "minor")
    if found := _OPEN_KEY.match(text):
        n = int(found[1])
        if not 1 <= n <= 12:
            return None
        major = 7 * (n - 1) % 12
        return (major, "major") if found[2].lower() == "d" else ((major + 9) % 12, "minor")
    if found := _NAMED.match(text):
        pitch = (_LETTER[found[1].lower()] + {"#": 1, "b": -1, "": 0}[found[2].lower()]) % 12
        mode = found[3].strip().rstrip(".").lower()
        if mode in _MAJOR:
            return pitch, "major"
        if mode in _MINOR:
            return pitch, "minor"
    return None


def _ranked(counts: Mapping[Any, int], key: str) -> list[dict[str, Any]]:
    return [{key: k, "n": n} for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


# A track by its words (rc.10 findings): lyrics in its tags or beside it; no voice, by
# the sound analysis or the lyrics look-up; found by the look-up but not written yet; looked
# up without lyrics; or not looked up yet.
WORDS = ("synced", "plain", "instrumental", "waiting", "notfound", "notlooked")


def not_waiting(conn: Any, library: int) -> set[str]:
    """Albums whose lyrics were proposed but that nothing waits to write: a track found
    without lyrics in its file is to be looked up again, not waiting (rc.20 findings)."""
    proposed = conn.execute(
        "SELECT folder FROM lyrics WHERE library_id = ? AND state IN ('proposed', 'again')",
        (library,),
    ).fetchall()
    held = conn.execute(
        "SELECT folder, state FROM proposals WHERE library_id = ?", (library,)
    ).fetchall()
    waits = {str(f) for f, state in held if state in WAITS}
    return {str(f) for (f,) in proposed} - waits


def _looked(conn: Any, library: int) -> dict[str, dict[str, str]]:
    """What the lyrics look-up found for each track of each album it looked up, by file
    name: synced, plain, instrumental, none and so on."""
    out: dict[str, dict[str, str]] = {}
    for folder, result in conn.execute(
        "SELECT folder, result FROM lyrics WHERE library_id = ?", (library,)
    ):
        tracks = json.loads(result)
        out[folder] = {
            str(name): str(t.get("state"))
            for name, t in (tracks.items() if isinstance(tracks, dict) else [])
            if isinstance(t, dict)
        }
    return out


def words(extra: Mapping[str, Any], looked: Mapping[str, str] | None, name: str) -> str:
    """Where a read track stands for lyrics: one of WORDS. A track with lyrics counts by
    them, even if it was once found instrumental."""
    if extra.get("lyrics") in ("synced", "plain"):
        return str(extra["lyrics"])
    return unworded(looked, name, voiceless(extra))


def voiceless(extra: Mapping[str, Any]) -> bool:
    """Whether the sound analysis heard no voice: its moods hold Instrumental."""
    moods = extra.get("mood")
    return isinstance(moods, list) and any(str(m).strip().lower() == "instrumental" for m in moods)


def unworded(looked: Mapping[str, str] | None, name: str, no_voice: bool) -> str:
    """Where a track without lyrics stands: instrumental, waiting, notfound or notlooked."""
    said = (looked or {}).get(name)
    if said == "instrumental" or no_voice:
        return "instrumental"
    if looked is None:
        return "notlooked"
    return "waiting" if said in ("synced", "plain") else "notfound"


def facts(
    conn: Any,
    library: int,
    discs: Mapping[str, list[str]],
    here: Collection[str],
    loose: Collection[str] = (),
) -> dict[str, Any]:
    """A library's facts from the check's index: what the files of its albums are and hold.
    Tempo, key, moods, bit rates and old tags count once a file was read since they were kept
    ("read"); the rest from every file read. Of the albums Library shows (here), as each opens
    them there, and counted as there: disc folders as one (discs, 0076), and the tracks of
    loose ones of no year."""
    covers = dict(
        conn.execute("SELECT folder, cover FROM folders WHERE library_id = ?", (library,))
    )
    album_of = {piece: album for album, pieces in discs.items() for piece in pieces}
    rows = conn.execute(
        "SELECT folder, name, format, length, size, tags, images, error, extra FROM files"
        " WHERE library_id = ?",
        (library,),
    )
    looked = _looked(conn, library)
    again = not_waiting(conn, library)
    tracks = size = read = analysed = unreadable = 0
    seconds = 0.0
    formats: dict[str, int] = {}
    rates: dict[int, int] = {}
    depths: dict[int, int] = {}
    bands: dict[str, int] = {}
    tempo: dict[str, int] = {}
    keys: dict[str, int] = {}
    moods: dict[str, int] = {}
    lyrics = dict.fromkeys(WORDS, 0)
    bpms: list[int] = []
    albums: dict[str, dict[str, Any]] = {}
    lossless = hires = old = 0

    def counted(row: tuple[Any, ...]) -> None:
        nonlocal tracks, size, read, analysed, unreadable, seconds, lossless, hires, old
        folder, name, fmt, length, bytes_, tags, images, error, extra = row
        unit = album_of.get(folder, folder)
        if unit not in here:
            return
        album = albums.setdefault(unit, {"picture": False, "years": {}})
        tracks += 1
        size += int(bytes_ or 0)
        if error:
            unreadable += 1
            return
        seconds += float(length or 0)
        # Any picture, as everywhere else: an M4A file doesn't say which is the front.
        album["picture"] = album["picture"] or bool(images)
        year = json.loads(tags).get("year")
        if year:
            album["years"][year] = album["years"].get(year, 0) + 1
        kind = str(fmt or "").upper()
        if kind:
            formats[kind] = formats.get(kind, 0) + 1
        e = json.loads(extra) if extra else {}
        rate, depth = int(e.get("samplerate") or 0), int(e.get("bitdepth") or 0)
        if rate:
            rates[rate] = rates.get(rate, 0) + 1
        if kind in LOSSLESS:
            lossless += 1
            if depth:
                depths[depth] = depths.get(depth, 0) + 1
            hires += depth > 16 or rate > 48000
        if e:
            # Apart from kind, its format, by which its bit rate is counted or not: taken for
            # it, every lossless track was in the graph of the lossy ones' bit rates.
            said, called = looked.get(folder), name
            if said is None and unit != folder:  # looked up as one album, by its discs' files
                said, called = looked.get(unit), f"{folder.rsplit('/', 1)[-1]}/{name}"
            standing = words(e, said, called)
            stands = unit if unit in again else folder
            lyrics["notlooked" if standing == "waiting" and stands in again else standing] += 1
        if "old" not in e:
            return  # read before tempo, key and moods were kept as values
        read += 1
        old += bool(e["old"])
        if kind and kind not in LOSSLESS and e.get("bitrate"):
            band_ = band(int(e["bitrate"]))
            bands[band_] = bands.get(band_, 0) + 1
        bpm = int(e.get("bpm") or 0)
        if bpm:
            bpms.append(bpm)
            label = _tempo(bpm)
            tempo[label] = tempo.get(label, 0) + 1
        key = str(e.get("key") or "").strip()
        if key:
            keys[key] = keys.get(key, 0) + 1
        for mood in e.get("mood") or []:
            # Instrumental is the voice model's answer, not a mood: it counts under Lyrics.
            called = str(mood).strip().capitalize()
            if called and called != "Instrumental":
                moods[called] = moods.get(called, 0) + 1
        analysed += bool(bpm or key or e.get("mood"))

    def unseen(_: Exception) -> None:
        """A file whose row can't be made sense of counts as one that can't be read."""
        nonlocal unreadable
        unreadable += 1

    for row in rows:
        alone(
            partial(counted, row),
            unseen,
            log,
            "A file couldn't be counted",
            row[0] or "",
            row[1] or "",
        )
    decades: dict[int, int] = {}

    def decade_of(unit: str, album: Mapping[str, Any]) -> None:
        if album["years"] and unit not in loose:
            year = max(album["years"].items(), key=lambda kv: kv[1])[0]
            decade = int(year) // 10 * 10
            decades[decade] = decades.get(decade, 0) + 1

    for unit, album in albums.items():
        # An album whose years can't be told counts in no decade, and no other.
        alone(
            partial(decade_of, unit, album), lambda _: None, log, "A decade couldn't be told", unit
        )
    # Every key from C up to B, its major and its minor, each with the spellings its files
    # use, for the Library's filter (rc.10 findings).
    grid: list[dict[str, Any]] = [
        {
            "pitch": p,
            "name": PITCHES[p],
            "major": 0,
            "minor": 0,
            "spelt": {"major": [], "minor": []},
        }
        for p in range(12)
    ]
    other = 0
    for spelt, n in sorted(keys.items()):
        known = key_of(spelt)
        if known is None:
            other += n
            continue
        cell = grid[known[0]]
        cell[known[1]] += n
        cell["spelt"][known[1]].append(spelt)
    minor = sum(c["minor"] for c in grid)
    bpms.sort()
    order = [
        "Under 80",
        *(f"{a} to {b - 1}" for a, b in pairwise(TEMPO_STEPS)),
        "180 and over",
    ]
    return {
        "albums": len(albums),
        "tracks": tracks,
        "seconds": round(seconds),
        "bytes": size,
        "read": read,
        "unreadable": unreadable,
        "formats": _ranked(formats, "format"),
        "lossless": lossless,
        "hires": hires,
        "samplerates": [{"hz": k, "n": rates[k]} for k in sorted(rates)],
        "bitdepths": [{"bits": k, "n": depths[k]} for k in sorted(depths)],
        "bitrates": [
            {"band": b, "n": bands[b]}
            for b in ("320 kbps", "256 kbps", "192 to 249 kbps", "Under 192 kbps")
            if b in bands
        ],
        "tempo": [{"band": b, "n": tempo.get(b, 0)} for b in order],
        "median_bpm": bpms[len(bpms) // 2] if bpms else None,
        "analysed": analysed,
        "keys": _ranked(keys, "key"),
        "keygrid": grid,
        "keys_other": other,
        "minor": minor,
        "major": sum(c["major"] for c in grid),
        "moods": _ranked(moods, "mood"),
        "lyrics": lyrics,
        "covers": sum(
            1 for f, a in albums.items() if a["picture"] or covers.get((discs.get(f) or [f])[0])
        ),
        "decades": [{"decade": d, "albums": decades[d]} for d in sorted(decades)],
        "old": old,
    }


async def library_facts(request: web.Request) -> web.Response:
    service, library = _service(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    return await worked_out(request, lambda: _facts_now(service, library["id"]), lasting=True)


def _facts_now(service: MatchService, library: int) -> dict[str, Any]:
    """The library's facts, read from every file's tags again only when its files, what
    waits for them or their lyrics changed since: Home asks each time it opens."""
    lyrics = service.libraries.conn.execute(
        "SELECT state, COUNT(*), MAX(looked), TOTAL(length(result)) FROM lyrics"
        " WHERE library_id = ? GROUP BY state ORDER BY state",
        (library,),
    ).fetchall()
    changed = service.proposals.counts(library)[1]
    mark = f"{service.libraries.summed(library)}#{changed}#{lyrics}"
    kept = service.facts.get(library)
    if kept is None or kept[0] != mark:
        here = {f for f, at in service.places(library).items() if at == "library"}
        briefs = service.proposals.briefs(library)
        loose = {b["folder"] for b in briefs if b["detail"].get("collection")}
        discs = service.libraries.discs(library)
        found = facts(service.libraries.conn, library, discs, here, loose)
        kept = service.facts[library] = (mark, found)
    return kept[1]


def old_in(root: Path, albums: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tags other programs left in these albums' files (decision 0056): each name, how
    many files and albums have it, a value from one of them, and what players were seen
    doing with it (Finding 014). From the index where its files were read since old tags
    were looked for, else from the files."""
    files: dict[str, int] = {}
    folders: dict[str, set[str]] = {}
    example: dict[str, str] = {}
    for album in albums:
        for f in album["files"]:
            extra = f.get("extra") or {}
            if f.get("error"):
                continue
            if "old" in extra:
                names = list(extra["old"])
                values: dict[str, str] = {}
            else:
                read = read_file(root / album["folder"] / f["name"])
                values = read.get("other") or {}
                names = list(values)
            for name in names:
                files[name] = files.get(name, 0) + 1
                folders.setdefault(name, set()).add(album["folder"])
                if name not in example and name in values:
                    example[name] = values[name]
    for name in [n for n in files if n not in example]:
        # One file read for what the tag holds.
        album = next(a for a in albums if a["folder"] in folders[name])
        for f in album["files"]:
            if name in ((f.get("extra") or {}).get("old") or []):
                value = (read_file(root / album["folder"] / f["name"]).get("other") or {}).get(name)
                if value:
                    example[name] = value
                break
    return [
        {
            "name": n,
            "files": files[n],
            "albums": len(folders[n]),
            "example": example.get(n, ""),
            "plain": plain_name(n),
            "read_by": read_by(n),
            "over": shown_over(n),
        }
        for n in sorted(files, key=lambda n: (-files[n], n.casefold()))
    ]


async def old_tags(request: web.Request) -> web.Response:
    """The old tags in chosen albums, for clearing them, with those left unticked last time."""
    service, library = _service(request)
    body = await read_json(request, {"folders": list})
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    chosen = body["folders"]
    if not chosen or not all(isinstance(f, str) for f in chosen):
        return refuse("folders", UNEXPECTED, 422)
    wanted = set(chosen)

    def gather() -> list[dict[str, Any]]:
        albums = [a for a in service.libraries.joined(library["id"]) if a["folder"] in wanted]
        return old_in(Path(library["folder"]), albums)

    found = await asyncio.to_thread(gather)
    keep = service.settings.get(KEEP_OLD, []) if service.settings is not None else []
    return web.json_response({"tags": found, "keep": keep})


def _audio_in(folder: Path) -> Iterator[Path]:
    for name in sorted(os.listdir(folder)):
        path = folder / name
        if path.suffix.lower() in AUDIO and not out_of_listing(name) and path.is_file():
            yield path


def embedded(folder: Path) -> tuple[bytes, str] | None:
    """The front cover embedded in the album's first file that has one."""
    for path in _audio_in(folder):
        try:
            images = MediaFile(str(path)).images or []
        except OSError, UnreadableFileError:
            continue
        if images:
            front = [i for i in images if i.type == ImageType.front] or images
            data = front[0].data
            kind = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
            return data, kind
    return None


def cover_version(libraries: Libraries, library: int, folder: str, cover: str | None) -> str:
    """Which cover a folder has: its cover file's name, and the picture its files carry."""
    return f"{cover}|{(libraries.named_one(library, folder) or {}).get('art') or ''}"


def _beside(path: Path, cover: str | None, folders: Sequence[Path]) -> bool:
    """Whether a folder's cover file is there, and really in one of the user's folders."""
    return bool(cover) and (path / str(cover)).is_file() and lies_in(path / str(cover), folders)


def _cover_at(root: Path, folders: Sequence[Path], folder: str, cover: str | None) -> int | None:
    """When a folder's cover file was written, or else the first of its files."""
    path = _within(root, folder)
    if path is None or not path.is_dir():
        return None
    if cover and _beside(path, cover, [root, *folders]):
        return (path / cover).stat().st_mtime_ns
    return next((p.stat().st_mtime_ns for p in _audio_in(path)), None)


def _cover_of(
    root: Path, folders: Sequence[Path], folder: str, cover: str | None
) -> tuple[bytes, int] | None:
    """A folder's cover as it is on the disk, its cover file or else the one embedded in its
    files, and when that was written."""
    path, at = _within(root, folder), _cover_at(root, folders, folder, cover)
    if path is None or at is None:
        return None
    if cover and _beside(path, cover, [root, *folders]):
        return (path / cover).read_bytes(), at
    found = embedded(path)
    return (found[0], at) if found else None


def covers_ahead(
    covers: Covers, libraries: Libraries, folders: Sequence[Path] = ()
) -> Callable[[int, str], None]:
    """Told of a folder just read or written: its small cover is made while the disk still has
    its files at hand (Covers.ahead)."""

    def told(library: int, folder: str) -> None:
        found = libraries.found(library)
        known, cover = libraries.cover_of(library, folder)
        named = libraries.named_one(library, folder) if known else None
        if found is None or not known or not (cover or (named or {}).get("embedded")):
            return
        root = Path(found["folder"])
        version = cover_version(libraries, library, folder, cover)
        where = (root, folders, folder, cover)
        covers.ahead(
            library, folder, version, partial(_cover_at, *where), partial(_cover_of, *where)
        )

    return told


async def album_cover(request: web.Request) -> web.StreamResponse:
    """The album's cover: the folder's cover file, else the one embedded in its files. With
    ?size=small, as a list shows it (decision 0096). Nothing here touches the music's disk
    but in a thread: one that sleeps takes seconds to wake."""
    service, library = _service(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number, folder = int(library["id"]), request.query.get("folder", "")
    known, cover = service.libraries.cover_of(number, folder)
    root, folders = Path(library["folder"]), request.app[SERVICE_KEY].folders
    # An album of disc folders (decision 0076): the cover file of its own folder, where the
    # curator writes one (the index holds no files for that folder), else the first disc's,
    # else an embedded one.
    if pieces := service.libraries.discs(number).get(folder):

        def own_cover() -> str | None:
            at = _within(root, folder)
            return cover_file(os.listdir(at)) if at is not None and at.is_dir() else None

        if cover := await asyncio.to_thread(own_cover):
            known = True
        else:
            covers = {p: service.libraries.cover_of(number, p)[1] for p in pieces}
            folder = next((p for p in pieces if covers[p]), pieces[0])
            known, cover = service.libraries.cover_of(number, folder)
    if not known:
        return refuse("not found", NO_ALBUM, 404)

    root, folders = Path(library["folder"]), request.app[SERVICE_KEY].folders

    def within() -> Path | None:
        path = _within(root, folder)
        return path if path is not None and path.is_dir() else None

    headers = {"Cache-Control": "private, max-age=300"}
    if request.query.get("size") == "small":
        version = cover_version(service.libraries, number, folder, cover)
        where = (root, folders, folder, cover)
        small, now = await request.app[COVERS_KEY].small(
            number, folder, version, partial(_cover_at, *where), partial(_cover_of, *where)
        )
        if small is not None:
            # The last one, while the new one is made, isn't for the browser to keep.
            kept = headers if now else {"Cache-Control": "private, no-store"}
            return web.FileResponse(small, headers=kept)
    path = await asyncio.to_thread(within)
    if path is None:
        return refuse("not found", NO_ALBUM, 404)
    if await asyncio.to_thread(_beside, path, cover, [root, *folders]):
        return web.FileResponse(path / str(cover), headers=headers)
    found = await asyncio.to_thread(embedded, path)
    if found is None:
        return refuse("no cover", "this album has no cover yet.", 404)
    data, kind = found
    return web.Response(body=data, content_type=kind, headers=headers)


# The Cover Art Archive's thumbnails come from its own hosts and the Internet Archive's;
# none other is fetched for a proposal's cover (George, 16 December 2026: the preview
# showed no covers, and the page may load images from the curator only).
COVER_HOSTS = ("coverartarchive.org", "archive.org", "assets.fanart.tv", "theaudiodb.com")
THUMBNAIL = 8 * 1024 * 1024
# Thumbnails kept in memory, so opening an album again asks nothing more.
KEPT = 64
_thumbnails: OrderedDict[str, tuple[bytes, str]] = OrderedDict()


def _cover_host(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme in ("http", "https") and any(
        host == h or host.endswith("." + h) for h in COVER_HOSTS
    )


async def _all_of(content: Any, most: int) -> bytes:
    """What a response brings, to `most` bytes: read(n) gives what has come, the first piece."""
    out = bytearray()
    while len(out) < most:
        piece = await content.read(most - len(out))
        if not piece:
            break
        out += piece
    return bytes(out)


async def fetch_thumbnail(client: ClientSession, url: str) -> tuple[bytes, str] | None:
    """A cover's thumbnail through the service's client: its turn for each host, and the
    curator named in the User-Agent. None when it can't be had."""
    try:
        async with client.get(url) as response:
            if response.status != 200 or not _cover_host(str(response.url)):
                return None
            kind = response.content_type
            if kind not in ("image/jpeg", "image/png"):
                return None
            data = await _all_of(response.content, THUMBNAIL + 1)
            return (data, kind) if len(data) <= THUMBNAIL else None
    except ClientError, TimeoutError:
        return None


async def proposal_cover(request: web.Request) -> web.StreamResponse:
    """The cover an album in the preview would get: the Cover Art Archive's thumbnail,
    fetched by the service, or the image chosen by hand."""
    service = request.app[MATCH_KEY]
    found = service.proposals.get(int(request.match_info["pid"]))
    chosen = (found or {}).get("chosen") or {}
    headers = {"Cache-Control": "private, max-age=3600"}
    cover = chosen.get("cover") or {}
    url = cover.get("thumbnail") or cover.get("url") or ""
    if url and _cover_host(url):
        if url not in _thumbnails:
            fetched = await fetch_thumbnail(request.app[CLIENT_KEY], url)
            if fetched is None:
                return refuse(
                    "unavailable",
                    "the Cover Art Archive couldn’t be reached for this cover. Try again later.",
                    502,
                )
            _thumbnails[url] = fetched
            while len(_thumbnails) > KEPT:
                _thumbnails.popitem(last=False)
        _thumbnails.move_to_end(url)
        data, kind = _thumbnails[url]
        return web.Response(body=data, content_type=kind, headers=headers)
    return refuse("no cover", "this album has no cover yet.", 404)


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/proposals/{pid:\d+}/cover", proposal_cover)
    app.router.add_get(r"/api/libraries/{id:\d+}/albums", list_albums)
    app.router.add_get(r"/api/libraries/{id:\d+}/albums/search", search_albums)
    app.router.add_get(r"/api/libraries/{id:\d+}/album", show_album)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/cover", album_cover)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/tags", album_tags)
    app.router.add_post(r"/api/libraries/{id:\d+}/old-tags", old_tags)
    app.router.add_get(r"/api/libraries/{id:\d+}/facts", library_facts)
