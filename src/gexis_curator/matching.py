# SPDX-License-Identifier: GPL-3.0-or-later
"""Matching an album, in a library's worker (Phase 5; the wiki's Architecture page, section 1;
Finding 004).

beets finds and ranks the candidates (its tag_album). The curator decides
which are sure: the top candidate's distance is within the threshold (0.04,
decision 0007), AcoustID agrees with it on every file it has a recording
for, and no file is by its title clearly another recording. Finding 004 found
every album so chosen right on the test sample. Every other album waits for
review. Nothing is written to any file: the proposed changes are worked out on
beets' in-memory items.

Every request beets or the curator sends from here passes one hook, below
beets' threads, that names the curator in its User-Agent and asks the service
for a turn for its host.

Other metadata sources come from plugin folders (Phase 10, decision 0031): beets
loads each from its folder, and they are asked only for an album MusicBrainz has no
sure match for. Their candidates join MusicBrainz's in one list, by distance.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

import mutagen
from mediafile import TYPES, MediaFile

from . import credits, loose, mend, profiles, several, twice, wider
from .limits import retry_after
from .listing import left_out
from .slots import SlotClient
from .writing import NAME_MADE, cut, in_bytes

# The fields the curator proposes, by beets' names: M9's tags every player reads
# (MusicBrainz IDs, album artist, sort names, original year, release type, disc and
# track numbers, several artists), the compilation flag, and label and country.
FIELDS = (
    "title",
    "artist",
    "artists",
    "artist_sort",
    "album",
    "albumartist",
    "albumartists",
    "albumartist_sort",
    "track",
    "tracktotal",
    "disc",
    "disctotal",
    "year",
    "original_year",
    "albumtype",
    "albumtypes",
    "comp",
    "label",
    "country",
    "mb_trackid",
    "mb_releasetrackid",
    "mb_albumid",
    "mb_releasegroupid",
    "mb_artistid",
    "mb_artistids",
    "mb_albumartistid",
    "mb_albumartistids",
)
# More of what MusicBrainz gives (decision 0067), by beets' names, which are mediafile's:
# written where MusicBrainz has them, never removed where it hasn't. A date's month and
# day follow its year: when the year changes, they change with it.
FILLED = (
    "month",
    "day",
    "original_month",
    "original_day",
    "disctitle",
    "composers",
    "composer_sort",
    "lyricists",
    "arrangers",
    "remixers",
    "mb_workid",
    "isrc",
    "catalognum",
    "barcode",
    "asin",
    "albumstatus",
    "media",
    "script",
    "language",
    "albumdisambig",
)
_DATES = {
    "date": ("year", "month", "day"),
    "original": ("original_year", "original_month", "original_day"),
}
# What an ID3v2.3 tag can't hold: the first release's month and day (TORY is a year);
# proposed, they would never be written. Its disc subtitle is kept in TSST (credits.py).
_V23_LACKS = ("original_month", "original_day")
_ID3 = (".mp3", ".aif", ".aiff", ".wav", ".dsf")
# Credits a format has no place for (credits.py): MP4 and ASF performers, ASF movements.
_FORMAT_LACKS = {
    ".m4a": ("performers",),
    ".mp4": ("performers",),
    ".aac": ("performers",),
    ".wma": ("performers", "movementname", "movement"),
}
# The beets plugin that keeps each recording's credits (decision 0067).
_PLUGINS = Path(__file__).parent / "beets_plugins"
AUDIO = frozenset(
    {
        ".mp3",
        ".flac",
        ".ogg",
        ".oga",
        ".opus",
        ".m4a",
        ".mp4",
        ".aac",
        ".wav",
        ".aif",
        ".aiff",
        ".wma",
        ".ape",
        ".wv",
        ".mpc",
        ".dsf",
    }
)
LOOKUP = "https://api.acoustid.org/v2/lookup"
MB_SITE = "https://musicbrainz.org"
# beets' chroma plugin keeps AcoustID's best result only from this score (beetsplug/chroma.py).
MIN_SCORE = 0.5
# The source beets has always had; any other is a plugin's (Phase 10).
MUSICBRAINZ = "MusicBrainz"
_lock = threading.Lock()
_ready: dict[str, Any] = {}
# The sources beets asks, for the call in progress: one unit runs at a time in a worker.
_active: dict[str, list[Any]] = {}


class Failed(RuntimeError):
    """An outside service didn't answer; the album is tried again in a later pass."""


class Known(list[str]):
    """The recordings AcoustID knows a file's sound as, and how well (score, of 1)."""

    score: float = 0.0


class Heard(dict[str, "list[str] | None"]):
    """What AcoustID said of an album's files; scores: how well it knew each."""

    def __init__(
        self,
        heard: Mapping[str, list[str] | None] = MappingProxyType({}),
        scores: Mapping[str, float] = MappingProxyType({}),
    ) -> None:
        super().__init__(heard)
        self.scores = dict(scores)

    def __setitem__(self, name: str, known: list[str] | None) -> None:
        super().__setitem__(name, known)
        if isinstance(known, Known):
            self.scores[name] = known.score

    def kept(self) -> dict[str, Any]:
        """As the service keeps it: plain lists, as it travels there from the worker."""
        heard = {n: None if known is None else list(known) for n, known in self.items()}
        return {"heard": heard, "scores": self.scores}


class NotHeard(Failed):
    """AcoustID stayed away: what it said of the files before is kept for the next try."""

    def __init__(self, why: str, heard: Heard) -> None:
        super().__init__(why)
        self.heard = heard


def setup(
    slots: SlotClient,
    user_agent: str,
    sources: Sequence[Mapping[str, Any]] = (),
    server: Mapping[str, Any] | None = None,
) -> None:
    """Once per worker: beets with its MusicBrainz source and the switched-on sources
    from plugin folders, failures raised rather than candidates silently dropped
    (Finding 004), and the request hook. A source's settings are its beets
    configuration, under its module's name; no source is penalised for not being the
    files' own (Finding 004), as the curator weighs sources itself."""
    with _lock:
        if _ready:
            return
        os.environ.setdefault("BEETSDIR", tempfile.mkdtemp(prefix="curator-beets-"))
        from beets import config, metadata_plugins, plugins

        modules = [str(source["entry"]).partition(":")[0] for source in sources]
        config["pluginpath"] = [str(_PLUGINS), *(str(source["path"]) for source in sources)]
        config["plugins"] = ["musicbrainz", "curator_credits", *modules]
        config["raise_on_error"] = True
        # Each disc numbered from 1, as MusicBrainz and Picard do, not straight through
        # (George, rc.9 findings).
        config["per_disc_numbering"] = True
        config["musicbrainz"]["data_source_mismatch_penalty"] = 0
        if server:
            # A mirror (Phase 11): beets' own limiter would hold it to its default; the
            # curator's limiter gives the mirror's host no gap (mirror.py).
            config["musicbrainz"]["host"] = str(server["host"])
            config["musicbrainz"]["https"] = bool(server["https"])
            config["musicbrainz"]["ratelimit"] = 100
            config["musicbrainz"]["ratelimit_interval"] = 1
        for module, source in zip(modules, sources, strict=True):
            config[module].set(dict(source["settings"]))
            config[module]["data_source_mismatch_penalty"] = 0
        _patient()
        plugins.load_plugins()
        loaded = {type(p).__module__.rpartition(".")[2] for p in plugins.find_plugins()}
        for module, source in zip(modules, sources, strict=True):
            if module not in loaded:
                raise Failed(f"The plugin {source['name']} couldn't be loaded.")
        every = list(metadata_plugins.find_metadata_source_plugins())
        _ready["sources"] = every
        _active["now"] = every
        # beets asks find_metadata_source_plugins for its sources at each call; from
        # here it is the sources this call may ask (_asking).
        metadata_plugins.find_metadata_source_plugins = lambda: _active["now"]  # type: ignore[assignment]
        install_hook(slots, user_agent)
        _weigh_fingerprints()
        _ready["beets"] = True


# What AcoustID heard of each file while beets weighs this thread's unit (decision 0069).
_heard = threading.local()
_MBID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _weigh_fingerprints() -> None:
    """beets 2.15.0 leaves AcoustID out of its distance (Finding 004), so a file's old
    recording IDs could rank a release whose recordings it doesn't hold above one whose it
    does (George, rc.15). For a file AcoustID knows, a MusicBrainz track is judged by what
    AcoustID heard, in place of the recording and release-track IDs in the file's tags; a
    file it doesn't know keeps its tags' IDs. beets pairs files with tracks by the same
    measure, so the fingerprints pair them too."""
    import sys

    from beets.autotag import match as beets_match

    weighed = sys.modules["beets.autotag.distance"]
    original, album_distance = weighed.track_distance, weighed.distance
    if getattr(original, "weighs_fingerprints", False):
        return

    def distance(files: Any, album_info: Any, pairs: Any, unmatched: int) -> Any:
        credited = getattr(_heard, "credited", None)
        if credited and album_info.artist:
            names, ids = credited
            both = files["artist"], _as_printed(names, ids, album_info)
            nearest = min(both, key=lambda n: weighed.string_dist(n, album_info.artist))
            files = type(files)({**files, "artist": nearest})
        return album_distance(files, album_info, pairs, unmatched)

    def track_distance(item: Any, track_info: Any, incl_artist: bool = False) -> Any:
        if incl_artist and track_info.artist and len(names := item.get("artists") or []) > 1:
            # Of a compilation, by the names of its track, as an album is by its own.
            first = item.artist
            item.artist = _as_printed(names, item.get("mb_artistids") or [], track_info)
            try:
                return heard_distance(item, track_info, incl_artist)
            finally:
                item.artist = first
        return heard_distance(item, track_info, incl_artist)

    def heard_distance(item: Any, track_info: Any, incl_artist: bool = False) -> Any:
        heard = (getattr(_heard, "files", None) or {}).get(_name(item))
        if not heard or not _MBID.fullmatch(str(track_info.track_id or "")):
            return original(item, track_info, incl_artist)
        saved = item.mb_trackid, item.mb_releasetrackid
        item.mb_trackid, item.mb_releasetrackid = "", ""
        try:
            found = original(item, track_info, incl_artist)
        finally:
            item.mb_trackid, item.mb_releasetrackid = saved
        found.add_expr("track_id", track_info.track_id not in heard)
        return found

    track_distance.weighs_fingerprints = True  # type: ignore[attr-defined]

    def nearest(item: Any, track_info: Any, incl_artist: bool = False) -> float:
        """What a file and a track are apart, to pair them by. beets takes lengths up to 10
        seconds apart for the same, so files without titles or numbers were on any track of
        about their length: of tracks as near otherwise, the nearest in length and order."""
        apart = float(track_distance(item, track_info, incl_artist))
        if track_info.length and item.length:
            apart += min(abs(item.length - track_info.length), 10.0) / 1000
        at = (getattr(_heard, "order", None) or {}).get(_name(item))
        if at is not None and track_info.index:
            apart += min(abs(at - track_info.index), 10) / 5000
        return apart

    weighed.track_distance = track_distance  # type: ignore[attr-defined]
    beets_match.track_distance = nearest  # type: ignore[assignment, attr-defined]
    weighed.distance = beets_match.distance = distance  # type: ignore[assignment, attr-defined]


def _credited_to(items: Sequence[Any]) -> tuple[list[str], list[str]] | None:
    """The artists an album's files name one by one, and their IDs, where there are several:
    beets reads the first alone, and an album of two, its tags right, was no sure match."""
    if not items:
        return None
    each = {tuple(i.get("albumartists") or ()) for i in items}
    names = list(each.pop()) if len(each) == 1 else []
    if not names and items[0].path:
        # Written so by another program, in the one tag beets reads a single value of.
        with contextlib.suppress(mutagen.MutagenError, OSError, ValueError, KeyError):
            names = several.read(Path(os.fsdecode(items[0].path))).get("albumartist") or []
    return (names, list(items[0].get("mb_albumartistids") or [])) if len(names) > 1 else None


def _as_printed(names: Sequence[str], ids: Sequence[str], info: Any) -> str:
    """Several artists' names as one, to be compared: as the release prints them where they
    are the ones it credits, by their names or their IDs."""
    said = {loose.plain(n) for n in names}
    lists = (info.get("artists"), info.get("artists_credit"))
    if any(said == {loose.plain(n) for n in each or []} for each in lists) or (
        ids and set(ids) == set(info.get("artists_ids") or [])
    ):
        return str(info.artist)
    return " & ".join(names)


class _hearing:
    """For the length of a call, beets weighs these files' fingerprints, and what each file's
    name says where its tags give no title or track number (decision 0103)."""

    def __init__(
        self, recordings: Mapping[str, list[str] | None], items: Sequence[Any] = ()
    ) -> None:
        self.recordings = recordings
        self.bare = [i for i in items if not i.get("track") or wider.blank(i.get("title"))]
        self.names = wider.of_files([_name(i) for i in items]) if self.bare else {}
        # Where each stands among the files, for those without a track number.
        self.order = {_name(i): n for n, i in enumerate(items, 1)} if self.bare else {}
        self.credited = _credited_to(items)
        self.had: list[tuple[Any, Any, Any]] = []

    def __enter__(self) -> None:
        _heard.files, _heard.order, _heard.credited = self.recordings, {}, self.credited
        for item in self.bare:
            track, title = self.names[_name(item)]
            self.had.append((item, item.get("title"), item.get("track")))
            if title and wider.blank(item.get("title")):
                item["title"] = title
            if track and not item.get("track"):
                item["track"] = track
            if not item.get("track"):
                _heard.order[_name(item)] = self.order[_name(item)]

    def __exit__(self, *_: object) -> None:
        _heard.files = _heard.order = _heard.credited = None
        for item, title, track in self.had:
            item["title"], item["track"] = title, track
        self.had = []


class _asking:
    """For the length of a call, beets asks only MusicBrainz (first=True), or only the
    other sources (first=False), or every source (first=None)."""

    def __init__(self, first: bool | None) -> None:
        every: list[Any] = _ready["sources"]
        self.sources: list[Any]
        if first is None:
            self.sources = every
        else:
            self.sources = [s for s in every if (s.data_source == MUSICBRAINZ) == first]

    def __enter__(self) -> list[Any]:
        _active["now"] = self.sources
        for source in self.sources:
            if source.data_source == MUSICBRAINZ:
                _with_tracks(source)
        return self.sources

    def __exit__(self, *_: object) -> None:
        _active["now"] = _ready["sources"]


def _with_tracks(plugin: Any) -> None:
    """Once per source: a disc of a release that MusicBrainz leaves without its "tracks" (nobody
    listed them; the box sets of over 500 tracks have one) is a disc of none, as beets would
    read a disc whose list is empty, not a release that can't be read."""
    original = getattr(plugin, "album_info", None)
    if original is None or getattr(plugin, "_curator_discs", False):
        return

    def album_info(release: Any, *args: Any, **kwargs: Any) -> Any:
        for medium in release.get("media") or []:
            medium.setdefault("tracks", [])
        return original(release, *args, **kwargs)

    plugin.album_info = album_info
    plugin._curator_discs = True


# What a service answers one that asks it too often.
TOO_OFTEN = 429


# How long beets waits for a service to be reached, and for its answer (seconds). Its own ten for
# both are too few for a mirror that reads a big release for the first time: one took 48, and one
# more than 60 (31 December 2026).
PATIENCE = (10.0, 60.0)
# How many times beets asks again for what a service took that long over: as many requests as
# make it one that isn't answering (limits.SILENT). Its own six would be seven minutes.
AGAIN = 2


def _patient() -> None:
    from beetsplug._utils.requests import TimeoutAndRetrySession

    asked, made = TimeoutAndRetrySession.request, TimeoutAndRetrySession.setup_adapter

    def setup_adapter(self: Any) -> None:
        made(self)
        for adapter in self.adapters.values():
            adapter.max_retries = adapter.max_retries.new(read=AGAIN)

    def request(self: Any, *args: Any, **kwargs: Any) -> Any:
        kwargs.setdefault("timeout", PATIENCE)
        return asked(self, *args, **kwargs)

    TimeoutAndRetrySession.request = request  # type: ignore[method-assign]
    TimeoutAndRetrySession.setup_adapter = setup_adapter  # type: ignore[method-assign]


def install_hook(slots: SlotClient, user_agent: str) -> None:
    """Every request urllib3 sends from this worker waits its turn for its host, and
    names the curator; its answer is reported to the limiter."""
    import urllib3.connectionpool

    pool = urllib3.connectionpool.HTTPConnectionPool
    # Once per worker, whichever kind of unit comes first (a match or an artist look-up).
    if getattr(pool, "_curator_hooked", False):
        return
    pool._curator_hooked = True  # type: ignore[attr-defined]
    original = pool._make_request

    def _make_request(
        self: Any, conn: Any, method: str, url: str, *args: Any, headers: Any = None, **kwargs: Any
    ) -> Any:
        host = str(self.host)
        slots.slot(host)
        headers = dict(headers or {})
        headers["User-Agent"] = user_agent
        status, wait = 0, None
        sent = time.monotonic()
        try:
            response = original(self, conn, method, url, *args, headers=headers, **kwargs)  # type: ignore[misc]
            status = int(response.status)
            wait = retry_after(response.headers.get("Retry-After"))
            return response
        finally:
            slots.answered(host, status, wait, time.monotonic() - sent)

    pool._make_request = _make_request  # type: ignore[method-assign]
    whole = pool.urlopen

    def urlopen(self: Any, method: str, url: str, *args: Any, **kwargs: Any) -> Any:
        """Asked again where a service says it is asked too often, each time after the longer
        wait the limiter gives it then: Discogs counts what came in the last minute, and one
        refusal lost the whole folder (George's log of 29 December 2026)."""
        for left in reversed(range(loose.Asked.TRIES)):
            response = whole(self, method, url, *args, **kwargs)
            if response.status != TOO_OFTEN or method != "GET" or not left:
                break
            response.drain_conn()
            response.release_conn()
        return response

    pool.urlopen = urlopen  # type: ignore[method-assign]


def _session() -> Any:
    import requests

    return requests.Session()


def fingerprint(path: Path, again: bool = True) -> tuple[int, str] | None:
    """Chromaprint's fingerprint and the length it measured, from fpcalc."""
    try:
        # fpcalc from Chromaprint, on the path; the file is the only input.
        done = subprocess.run(  # noqa: S603
            ["fpcalc", "-json", "-length", "120", str(path)],  # noqa: S607
            capture_output=True,
            timeout=120,
            check=False,
            text=True,
            errors="replace",  # whatever fpcalc says besides, in any encoding
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    if done.returncode != 0:
        # Perhaps the decoder doesn't find where its music begins: once more, from there.
        with contextlib.suppress(OSError):
            if again and (mended := mend.look(path)) is not None:
                with mend.begins_well(path, mended) as sound:
                    return fingerprint(sound, again=False)
        return None
    import json

    try:
        data = json.loads(done.stdout)
        return int(data["duration"]), str(data["fingerprint"])
    except ValueError, KeyError, TypeError:
        return None  # no fingerprint could be made of it


def identify(path: Path, app_key: str, user_key: str, url: str = LOOKUP) -> list[str] | None:
    """AcoustID's recordings for a file: those of its best result, if that scores at least
    0.5, as beets' chroma plugin keeps them; none when AcoustID has no confident answer, and
    None when no fingerprint could be made of the file. Keys go in headers, never the URL.
    Asked a few times, each waiting its turn like any other request: one refusal lost what was
    heard of a whole folder."""
    measured = fingerprint(path)
    if measured is None:
        return None
    duration, print_ = measured
    asked = {"format": "json", "meta": "recordings", "duration": duration, "fingerprint": print_}
    keys = {"Acoustid-App-Key": app_key, "Acoustid-User-Key": user_key}
    answer: Any = None
    for _ in range(loose.Asked.TRIES):
        try:
            response = _session().post(url, data=asked, headers=keys, timeout=30)
            answer = response.json()
        except OSError, ValueError:  # requests' own errors are the first; no JSON the second
            continue
        if isinstance(answer, dict) and answer.get("status") == "ok":
            break
        if 400 <= response.status_code < 500 and response.status_code != 429:
            # It won't take the question, such as one with a key it doesn't know.
            code = (answer.get("error") or {}).get("code") if isinstance(answer, dict) else None
            why = f"HTTP {response.status_code}, error {code}"
            raise Failed(f"AcoustID refused to answer ({why}).")
    else:
        raise Failed("AcoustID didn’t answer.")
    results = sorted(answer.get("results") or [], key=lambda r: r.get("score", 0), reverse=True)
    best = results[0] if results else None
    if not best or best.get("score", 0) < MIN_SCORE:
        return []
    known = Known(r["id"] for r in best.get("recordings") or [] if r.get("id"))
    known.score = round(float(best["score"]), 3)
    return known


def _penalties(distance: Any) -> dict[str, float]:
    return {
        key: round(sum(values) * distance._weights[key], 4)
        for key, values in distance._penalties.items()
        if sum(values)
    }


def _fingerprint(recordings: Mapping[str, list[str] | None], name: str, recording: str) -> str:
    """What AcoustID said of a file, for the review (rc.13 findings: every file is
    fingerprinted; "not checked" was shown for each it had no answer for)."""
    if name not in recordings:
        return "off"  # no AcoustID key: nothing was asked
    found = recordings[name]
    if found is None:
        return "unread"  # no fingerprint could be made of the file
    if not found:
        return "unknown"  # AcoustID has no confident answer for it
    return "matches" if recording in found else "differs"


def _number_of(track: Any) -> int | None:
    """A track's number on its disc: 0 for one hidden before the first, which is no "none"."""
    number: int | None = track.index if track.medium_index is None else track.medium_index
    return number


def _ids(track: Any) -> tuple[str | None, str | None]:
    """A track's recording, and the track itself: what a file's own IDs can name."""
    return track.track_id, track.get("release_track_id")


# Two titles less alike than this are two recordings'. Of 17,383 pairs of tracks of one release
# 96% were; of 18,097 recordings 0.8% had two titles as far apart (MusicBrainz's answers to
# the folders of decision 0103, 26 December 2026).
OTHER = 0.5
# For a file or a track without a title: seconds between a recording's length and another's,
# as many as beets counts in full.
APART = 30.0
# A file that is another song's, by its title, stays out of what is written where its length
# is further than this from its track's: a title written differently is no other song.
STRANGE = 5.0


def _others(match: Any, recordings: Mapping[str, list[str] | None]) -> list[str]:
    """The files that are clearly another recording than the track they are on: by the title
    in their tags, else in their name, unless their sound or their own ID says otherwise. One
    such file among twenty hardly moves the distance."""
    from beets.autotag.distance import string_dist

    says = wider.of_files([_name(i) for i in [*match.mapping, *match.extra_items]])
    out = []
    for item, track in match.mapping.items():
        name = _name(item)
        named = item.get("mb_trackid"), item.get("mb_releasetrackid")
        heard = track.track_id in (recordings.get(name) or [])
        if heard or any(a and a == b for a, b in zip(named, _ids(track), strict=True)):
            continue
        titled = item.get("title")
        title = says[name][1] if wider.blank(titled) else str(titled)
        if any(wider.blank(t) or loose.plain(t) == "untitled" for t in (title, track.title)):
            other = bool(track.length and abs(item.length - track.length) > APART)
        else:
            near = max(wider.alike(title, track.title), 1 - string_dist(title, track.title))
            other = near < OTHER
        if other:
            out.append(name)
    return sorted(out)


def _strangers(
    match: Any,
    recordings: Mapping[str, list[str] | None],
    odd: Sequence[str],
    pairs: Mapping[str, Sequence[int] | None] | None = None,
) -> list[str]:
    """Of the files that are another recording than their track, those that don't get its
    tags and stay where they are: AcoustID knows them as another recording, or they are
    over STRANGE seconds from the track's length. Where most files are odd, as titles in
    another language make every file, only those of which both say so. Never one the user put
    on its track (pairs)."""
    most = len(odd) * 2 > len(match.mapping) + len(match.extra_items)
    by_hand = {name for name, at in (pairs or {}).items() if at is not None}
    out = []
    for item, track in match.mapping.items():
        name = _name(item)
        if name not in odd or name in by_hand:
            continue
        sound = bool(recordings.get(name))
        long = bool(track.length and item.length and abs(item.length - track.length) > STRANGE)
        if (sound and long) or ((sound or long) and not most):
            out.append(name)
    return sorted(out)


def describe(
    match: Any,
    recordings: Mapping[str, list[str] | None],
    pairs: Mapping[str, Sequence[int] | None] | None = None,
) -> dict[str, Any]:
    """A candidate as the review queue shows it, with why it ranks where it does."""
    info = match.info
    odd = _others(match, recordings)
    source = info.get("data_source") or MUSICBRAINZ
    known = [
        (item, track)
        for item, track in match.mapping.items()
        if _name(item) in recordings and recordings[_name(item)]
    ]
    return {
        # Always text: Discogs' release IDs are numbers in beets.
        "release": str(info.album_id),
        # Where it comes from: fingerprints name MusicBrainz recordings, so they can
        # confirm only a MusicBrainz release.
        "source": source,
        "release_group": info.get("releasegroup_id"),
        "title": info.get("album"),
        "artist": info.get("artist"),
        "year": info.get("year") or None,
        "country": info.get("country"),
        "label": info.get("label"),
        "media": info.get("media"),
        "disambiguation": info.get("albumdisambig"),
        "tracks": len(info.tracks),
        "distance": round(float(match.distance), 4),
        "penalties": _penalties(match.distance),
        "acoustid": {
            "files": len(known),
            "agree": sum(
                track.track_id in (recordings[_name(item)] or []) for item, track in known
            ),
        },
        "files": [
            {
                "file": _name(item),
                "track": _number_of(track),
                "disc": track.medium,
                "title": track.title,
                "length": round(float(track.length), 1) if track.length else None,
                "file_track": item.get("track") or None,
                "file_title": item.get("title") or None,
                "file_length": round(float(item.get("length") or 0), 1) or None,
                "recording": track.track_id,
                "agrees": (track.track_id in (recordings[_name(item)] or []))
                if recordings.get(_name(item))
                else None,
                "fingerprint": _fingerprint(recordings, _name(item), track.track_id),
            }
            for item, track in sorted(match.mapping.items(), key=lambda pair: pair[1].index or 0)
        ],
        "extra_files": [_name(item) for item in match.extra_items],
        # Of those, the files that are a second copy of a track another file is on: its number.
        "copies": {
            _name(extra): _number_of(track)
            for extra in match.extra_items
            for item, track in match.mapping.items()
            if _same_track(extra, item)
        },
        # Those that are another recording than the track they are on, by their title.
        "odd": odd,
        # Of those, the files that are left out of what is written and stay where they are.
        "stays": _strangers(match, recordings, odd, pairs),
        "missing_tracks": len(match.extra_tracks),
        # The release's tracks no file fits, for the folders view to name (decision 0073).
        "missing": [
            {
                "track": _number_of(track),
                "disc": track.medium,
                "title": track.title,
                "length": round(float(track.length), 1) if track.length else None,
                # Its recording, which a file elsewhere may be heard as (decision 0078).
                "recording": track.track_id,
            }
            for track in sorted(match.extra_tracks, key=lambda t: t.index or 0)
        ],
    }


def _name(item: Any) -> str:
    """A file's name in its album: in an album of disc folders, from the album's folder
    (CD1/01 Star.flac, decision 0076)."""
    named = item.get("curator_name") if hasattr(item, "get") else None
    if named:
        return str(named)
    path = item.path
    return os.path.basename(path.decode() if isinstance(path, bytes) else path)


def sure(candidate: Mapping[str, Any], threshold: float) -> bool:
    """The curator's rule (Finding 004, its last column): within the threshold, AcoustID
    agrees on every file it has a recording for, and no file is clearly another recording."""
    acoustid = candidate["acoustid"]
    heard = acoustid["agree"] == acoustid["files"]
    return bool(candidate["distance"] <= threshold and heard and not candidate.get("odd"))


_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _part(value: Any, fallback: str) -> str:
    """One folder or file name: unsafe characters replaced, and separators left over from
    missing fields trimmed, so "%year% - %album%" with neither set is the fallback. In the
    usual form of accented letters (NFC): the other looks the same, and an artist whose tags
    have both got two folders."""
    text = _UNSAFE.sub("_", unicodedata.normalize("NFC", str(value or ""))).strip(" -.")
    return text or fallback


# What a naming template can use (ph-first-release): album fields, the same on every track of an
# album, may name folders; the rest only the file. The file name needs %track% or %title%,
# so two tracks never share a name.
ALBUM_NAMING = ("albumartist", "album", "year", "original_year", "albumtype", "label", "country")
FILE_NAMING = ("artist", "title", "track", "tracktotal", "disc", "disctotal")
NAMING = ALBUM_NAMING + FILE_NAMING


def template_fault(template: str) -> str | None:
    """Why a naming template can't be used, or None."""
    if not template.strip() or template.startswith("/") or "//" in template:
        return "empty"
    used = re.findall(r"%(\w+)%", template)
    if any(name not in NAMING for name in used):
        return "unknown"
    *folders, file = template.split("/")
    if any(name not in ALBUM_NAMING for part in folders for name in re.findall(r"%(\w+)%", part)):
        return "split"
    if not re.search(r"%(track|title)%", file):
        return "clash"
    return None


def _number(raw: Any) -> int:
    try:
        return int(raw or 0)
    except TypeError, ValueError:
        return 0


def _named(values: Any) -> list[str]:
    """The names a field holds, as a list: several, one, or none."""
    if isinstance(values, (list, tuple)):
        return [str(v) for v in values if v not in (None, "")]
    return [str(values)] if values not in (None, "", 0) else []


def path_for(template: str, fields: Mapping[str, Any], extension: str) -> str:
    """A file's place in the library by the naming template, %field% replaced, each
    folder name made safe. In a folder's name, an album credited to several artists takes
    the first of them, so it is filed under that artist (George, decision 0062); the file's
    name and its tags keep the whole credit. Each name is cut to what a disk takes (NAME_MADE):
    of its longest value, so that a number stays, wherever it stands."""

    # On an album of several discs, each numbered from 1, a file name without the disc
    # number would clash with another disc's: 1-01, 2-01 (rc.9 findings).
    several = "%disc%" not in template and (
        _number(fields.get("disctotal")) > 1 or _number(fields.get("disc")) > 1
    )

    def value(match: re.Match[str], folder: bool) -> str:
        name = match.group(1)
        raw = fields.get(name)
        if name == "albumartist" and folder:
            credited = _named(fields.get("albumartists")) or _named(raw)
            if len(credited) > 1:
                return credited[0]
        if isinstance(raw, (list, tuple)):
            # Several values read from a file's tags: named together, as players print them.
            return ", ".join(_named(raw))
        if name == "track" and raw and several:
            return f"{_number(fields.get('disc')) or 1}-{int(raw):02d}"
        if name in ("track", "disc") and raw:
            return f"{int(raw):02d}"
        return str(raw) if raw not in (None, "", 0) else ""

    def filled(piece: str, folder: bool, most: int) -> str:
        values = {
            m[1]: unicodedata.normalize("NFC", value(m, folder))
            for m in re.finditer(r"%(\w+)%", piece)
        }
        for _ in range(len(values) + 1):
            name = _part(re.sub(r"%(\w+)%", lambda m: values[m[1]], piece), "Unknown")
            over = in_bytes(name) - most
            if over <= 0 or not values:
                break
            longest = max(values, key=lambda f: in_bytes(values[f]))
            values[longest] = cut(values[longest], in_bytes(values[longest]) - over).rstrip()
        return _part(cut(name, most), "Unknown")

    *folders, file = template.split("/")
    parts = [filled(piece, True, NAME_MADE) for piece in folders]
    parts.append(filled(file, False, NAME_MADE - in_bytes(extension)))
    return "/".join(parts) + extension


def changes(
    match: Any,
    template: str,
    folder: str,
    forms: Mapping[str, Mapping[str, str]] | None = None,
    v23: bool = False,
) -> list[dict[str, Any]]:
    """What applying the candidate would change on each file, worked out in memory.

    The artist and album artist take the form the library's players need (Phase 7): each
    file keeps its credit, printed and as separate names, and what the file has now, so
    a later change of players reshapes the proposal without asking again."""
    from beets import config

    config["per_disc_numbering"] = True  # as setup says; also where setup didn't run
    every = FIELDS + FILLED
    before = {
        _name(item): {**{f: item.get(f) for f in every}, **_credited(item)} for item in match.items
    }
    match.apply_metadata()
    out = []
    for item in sorted(match.items, key=lambda i: (i.get("disc") or 0, i.get("track") or 0)):
        name = _name(item)
        after = {f: item.get(f) for f in every}
        if after["track"] == 0:
            # A track hidden before the first is number 0, which beets reads for none too.
            before[name]["track"] = before[name]["track"] or _no_number(item)
        after.update({f: item.get(f) for f in credits.FIELDS})
        # The work a movement is part of, else the recording's own work (decision 0067).
        after["work"] = item.get("parentwork") or item.get("work")
        ext = os.path.splitext(name)[1].lower()
        lacks = (_V23_LACKS if v23 and ext in _ID3 else ()) + _FORMAT_LACKS.get(ext, ())
        played = after["performers"]
        if ext not in _ID3 and credits.same_text(before[name]["performers"], played):
            before[name]["performers"] = played
        tags = _tags(before[name], after, lacks, v23 and ext in _ID3)
        dates = dates_of(before[name], after, {t["field"] for t in tags})
        credit = _credit(item, after)
        if credit is not None:
            tags = profiles.reshaped({"tags": tags, "credit": credit}, forms or {}, v23, every)[
                "tags"
            ]
        # A track found in another album's folder (decision 0078): named by its folder.
        elsewhere = item.get("curator_folder")
        if elsewhere is not None:
            old_path, name = name, name.rsplit("/", 1)[-1]
        else:
            old_path = f"{folder}/{name}" if folder else name
        where = item.path.decode("utf-8", "surrogateescape") if item.path else name
        new_path = path_for(template, after, mend.ending(Path(where)))
        out.append(
            {
                "file": name,
                **({"folder": elsewhere} if elsewhere is not None else {}),
                "tags": tags,
                "path": {"from": old_path, "to": new_path} if new_path != old_path else None,
                # What its name is made from, so a new template renames it without asking.
                "names": _names_of(after),
                **({"credit": credit} if credit is not None else {}),
                **({"dates": dates} if dates else {}),
            }
        )
    return out


def _no_number(item: Any) -> int | None:
    """What a file beets read as track 0 says: 0, or none. An MP4 file has one form for both."""
    path = Path(os.fsdecode(item.path))
    if path.suffix.lower() in (".m4a", ".mp4", ".aac"):
        return 0
    try:
        return MediaFile(str(path)).track  # type: ignore[no-any-return]
    except Exception:  # an unreadable file is matched without it
        return None


def _credited(item: Any) -> dict[str, Any]:
    """The credits a file has now, for every field credits.py writes (None where none)."""
    path = item.path.decode() if isinstance(item.path, bytes) else item.path
    try:
        found = credits.read(Path(path))
    except Exception:  # an unreadable file is matched without them
        found = {}
    return {f: found.get(f) for f in credits.FIELDS}


def _tags(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    lacks: Sequence[str] = (),
    v23: bool = False,
) -> list[dict[str, Any]]:
    """A file's tag changes: FIELDS as MusicBrainz has them; FILLED only where it has a
    value, but a date's month and day with its year once the year changes. An ID3v2.3 file
    (v23) has several names in one, "Ann/Bob", which is the same."""
    # beets reads a missing number as 0 and a missing text or list as "" or []: "none".
    tags = [
        {"field": f, "from": before[f] or None, "to": after[f] or None}
        for f in FIELDS
        if (before[f] or None) != (after[f] or None)
        and not (v23 and several.is_joined(before[f], after[f]))
    ]
    if after["track"] == 0:
        tags = [t for t in tags if t["field"] != "track"]
        if before["track"] != 0:
            tags.append({"field": "track", "from": before["track"], "to": 0})
    moved = {t["field"] for t in tags}
    for f in FILLED + credits.FIELDS:
        if f in lacks:
            continue
        year = next((parts[0] for parts in _DATES.values() if f in parts[1:]), None)
        was, now = before[f] or None, after[f] or None
        if v23 and several.is_joined(was, now):
            continue
        if was != now and (now is not None or (year is not None and year in moved)):
            tags.append({"field": f, "from": was, "to": now})
    return tags


DATE_PARTS = tuple(p for parts in _DATES.values() for p in parts)


def dates_of(
    before: Mapping[str, Any], after: Mapping[str, Any], changed: set[str]
) -> dict[str, list[str | None]]:
    """Each date that changes, whole before and after ("2011-11-03"), for the preview to
    show as one value rather than its parts."""

    def number(value: Any) -> int:
        try:
            return int(str(value)) if value not in (None, "") else 0
        except ValueError:
            return 0

    def whole(values: Mapping[str, Any], parts: tuple[str, ...]) -> str | None:
        year, month, day = (number(values.get(p)) for p in parts)
        if not year:
            return None
        return f"{year:04d}" + (f"-{month:02d}" + (f"-{day:02d}" if day else "") if month else "")

    out: dict[str, list[str | None]] = {}
    for key, parts in _DATES.items():
        if changed & set(parts):
            was = whole(before, parts)
            # A part left as the file has it stays in the date after.
            now = whole({p: after.get(p) if p in changed else before.get(p) for p in parts}, parts)
            out[key] = [was, now]
    return out


def _names_of(fields: Mapping[str, Any]) -> dict[str, Any]:
    """What a file's names are made from: the naming fields, and an album's credited
    artists when there are several, which file it under the first (decision 0062)."""
    names = {f: fields[f] for f in NAMING if fields.get(f) not in (None, "", 0)}
    credited = _named(fields.get("albumartists"))
    if len(credited) > 1:
        names["albumartists"] = credited
    return names


def _credit(item: Any, after: Mapping[str, Any]) -> dict[str, Any] | None:
    """The file's artist credits as the release gives them, and its artist tags now."""
    path = Path(item.path.decode() if isinstance(item.path, bytes) else item.path)
    try:
        opened = mutagen.File(str(path))
        now = several.read(path)
    except mutagen.MutagenError, OSError, ValueError, KeyError:
        return None
    if opened is None or type(opened).__name__ not in several.FAMILY:
        return None
    return {
        "kind": type(opened).__name__,
        "artist": {"printed": after["artist"] or None, "values": list(after["artists"] or [])},
        "albumartist": {
            "printed": after["albumartist"] or None,
            "values": list(after["albumartists"] or []),
        },
        "now": now,
    }


class _Folder:
    """A folder being looked up: its files, what AcoustID heard of them, and the names it is
    looked for by. Those are its tags', its folder's and files' where the tags give none
    (decision 0103), or those the user typed (said, decision 0102)."""

    def __init__(
        self,
        items: Sequence[Any],
        recordings: Mapping[str, list[str] | None],
        subject: str = "",
        said: Mapping[str, Any] | None = None,
    ) -> None:
        from beets.autotag import Source

        self.items, self.recordings, self.subject = list(items), recordings, subject
        self.said = dict(said or {})
        # What MusicBrainz says of its recordings, kept for the whole look-up (wider.Known).
        self.keep: dict[str, wider.Known] = {}
        source = Source.from_items(self.items)
        artist, album, year = wider.of_folder(subject)
        names = {
            "artist": artist if wider.blank(source.artist) else "",
            "album": album if wider.blank(source.name) else "",
            **{k: str(v) for k, v in self.said.items() if k in ("artist", "album") and v},
        }
        data = type(source.data)({**source.data, **{k: v for k, v in names.items() if v}})
        if not data.get("year"):
            data["year"] = year
        if names["artist"] or wider.one_artist(self.items):
            source = _own(source)
        self.source = source._replace(
            artist=names["artist"] or source.artist, name=names["album"] or source.name, data=data
        )

    def by_its_name(self) -> _Folder | None:
        """The same files, looked for by what the folder's name says in place of the tags,
        where the two differ: a tag can be of no use without being empty."""
        artist, album, _ = wider.of_folder(self.subject)
        named = {"artist": artist or self.source.artist, "album": album}
        was = {"artist": self.source.artist, "album": self.source.name}
        if self.said or not album or all(wider.alike(named[k], was[k]) == 1 for k in was):
            return None
        other = _Folder(self.items, self.recordings, self.subject, named)
        other.keep = self.keep
        return other

    def found(self, first: bool | None, release: str | None = None) -> list[Any]:
        """The releases beets finds by the folder's names, or the one given, by distance."""
        from beets.autotag.match import tag_album

        with _asking(first) as sources, _hearing(self.recordings, self.items):
            if first is False and not sources:
                return []  # no source but MusicBrainz
            if release is not None:
                # As text: Discogs numbers its releases, and beets joins them for its log.
                found = list(tag_album(self.source, search_ids=[str(release)]).candidates)
            else:
                found = list(tag_album(self.source).candidates)
        for match in found:
            _better_file(match)
        return found

    def editions(self, listed: Sequence[Mapping[str, Any]]) -> list[Any]:
        """These releases, as MusicBrainz lists them with their tracks, set against the
        folder's files. They lack the credits of one looked up by itself (listed)."""
        from beets.autotag.match import _add_candidate

        out: dict[Any, Any] = {}
        with _hearing(self.recordings, self.items):
            for release in listed:
                if not wider.readable(release):
                    continue
                try:
                    match = as_listed(release)
                except Exception as error:
                    if not _its_own(error):
                        raise
                    continue  # one release beets can't read costs itself, not the album
                _add_candidate(self.source, out, match)
        for match in out.values():
            match.listed = self
        return list(out.values())


def as_listed(release: Mapping[str, Any]) -> Any:
    """A release as beets reads it, from MusicBrainz's list of an album's."""
    plugin = next(s for s in _ready["sources"] if s.data_source == MUSICBRAINZ)
    _with_tracks(plugin)
    return plugin.album_info(plugin.mb_api._normalize_data(wider.completed(dict(release))))


def _own(source: Any) -> Any:
    """A folder of one artist's album: looked for by the artist, whoever its tracks name."""
    from beets.autotag import Source

    if "own" not in _ready:
        _ready["own"] = type("Own", (Source,), {"__slots__": (), "va_likely": False})
    return _ready["own"]._make(source)


def _musicbrainz(params: Mapping[str, Any]) -> loose.Asked:
    """MusicBrainz, or the user's mirror, asked by the curator itself."""
    server = params.get("musicbrainz")
    base = f"{'https' if server.get('https') else 'http'}://{server['host']}" if server else MB_SITE
    return loose.Asked(f"{base}/ws/2/", _session(), Failed)


def _items(
    root: Path,
    folder: str,
    skip: Sequence[str] = (),
    pieces: Sequence[str] = (),
    extra: Sequence[str] = (),
    unreadable: dict[str, str] | None = None,
) -> list[Any]:
    """The album's files as beets reads them, less those left as they are (Phase 12). An
    album of disc folders (pieces, decision 0076) is read from each, every file named
    from the album's folder. Its tracks found in other folders (extra, decision 0078)
    come too, named by their place in the library. A damaged file is left out, as beets'
    own import leaves it: one of them held its whole folder back (rc.27 findings). So is a file
    the curator may not read, and one that went damaged in another folder: each is named, with why,
    in unreadable."""
    from beets.library import Item, ReadError

    found = []
    for path in extra:
        if not (root / path).is_file():
            continue  # its folder was renamed or moved meanwhile
        try:
            item = Item.from_path(str(root / path))
        except ReadError:
            if why := given(root / path):
                (unreadable if unreadable is not None else {})[path] = why
            continue
        item["curator_name"] = path
        item["curator_folder"] = path.rsplit("/", 1)[0] if "/" in path else ""
        found.append(item)
    for piece in pieces or [""]:
        here = root / folder / piece if piece else root / folder
        for name in sorted(os.listdir(here)):
            named = f"{piece}/{name}" if piece else name
            if (
                left_out(name)
                or named in skip
                or Path(name).suffix.lower() not in AUDIO
                or not (here / name).is_file()
            ):
                continue
            try:
                item = Item.from_path(str(here / name))
            except ReadError:
                # One the disk doesn't give now isn't damaged: the folder is tried again.
                if why := given(here / name):
                    (unreadable if unreadable is not None else {})[named] = why
                continue
            if piece:
                item["curator_name"] = named
            found.append(item)
    return found


def given(path: Path) -> str | None:
    """Whether the disk gives a file at all: a share that doesn't answer fails the album. None
    where it does; why, where the curator has no right to read it, which no new try changes."""
    try:
        with path.open("rb") as file:
            file.read(1)
    except PermissionError:
        return "The curator may not read it."
    except OSError as error:
        raise Failed(f"A file of it didn’t come from the disk: {error.strerror}.") from error
    return None


def _recordings(items: Sequence[Any], params: Mapping[str, Any]) -> Heard:
    """What AcoustID knows of each file. A pick is given what the album's match heard
    (params["heard"]) while its files are unchanged, and asks only of the files it lacks:
    a pick asked again of every file before (George's diagnostics, 18 December 2026)."""
    keys = params.get("acoustid")
    if not keys:
        return Heard()
    heard, scores = params.get("heard") or {}, params.get("scores") or {}
    out = Heard({}, {name: scores[name] for name in heard if name in scores})
    for item in items:
        name = _name(item)
        try:
            out[name] = heard[name] if name in heard else _identified(item, keys)
        except Failed as error:
            raise NotHeard(str(error), out) from error
    return out


def _identified(item: Any, keys: Mapping[str, str]) -> list[str] | None:
    path = Path(item.path.decode() if isinstance(item.path, bytes) else item.path)
    return identify(path, keys["app"], keys["user"])


def _listened(
    subject: str, items: Sequence[Any], params: Mapping[str, Any], slots: SlotClient
) -> Heard:
    """_recordings, with what was heard handed over where AcoustID stayed away in the middle:
    the service keeps it for the next try."""
    try:
        return _recordings(items, params)
    except NotHeard as error:
        if error.heard:
            told = {"library": params["library"], "folder": subject, **error.heard.kept()}
            slots.call("match.heard", told)
        raise


def _proposal(
    match: Any, recordings: Mapping[str, list[str] | None], params: Mapping[str, Any], subject: str
) -> dict[str, Any]:
    candidate = describe(match, recordings, params.get("pairs"))
    made = changes(match, params["template"], subject, params.get("forms"), bool(params.get("v23")))
    # A file that is another song than its track stays as it is, with no tag of that track's.
    stays = set(candidate["stays"])
    made = [
        c
        for c in made
        if (f"{c['folder']}/{c['file']}" if "folder" in c else c["file"]) not in stays
    ]
    if params.get("names") is False:
        # New names left out of a recipe (decision 0071): only the tags change.
        made = [{**c, "path": None} for c in made]
    # Covers are looked for by Library's Covers, never here (decision 0098).
    return {"release": candidate["release"], "changes": made, "cover": None}


def match_album(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A match unit: candidates for one album folder, and the curator's decision."""
    if params.get("leave"):
        return {"state": LEFT_ALONE}
    setup(slots, params["user_agent"], params.get("sources", ()), params.get("musicbrainz"))
    left: dict[str, str] = {}
    items = _items(
        Path(params["root"]),
        subject,
        params.get("skip", ()),
        params.get("pieces", ()),
        params.get("extra", ()),
        left,
    )
    # The files the curator may not read, named with why: the folder is identified by the others.
    out = {"unreadable": left} if left else {}
    if not items:
        return {"state": "empty", "candidates": [], **out}
    recordings = _listened(subject, items, params, slots)
    if (params.get("loose") or params.get("several")) and not params.get("whole"):
        # Kept together before (decision 0097), or said to hold several albums by the user:
        # no album to look for, only its tracks.
        return {
            "state": "review",
            "candidates": [],
            "acoustid": bool(params.get("acoustid")),
            "files": len(items),
            "recordings": sum(1 for r in recordings.values() if r),
            **_loose(items, recordings, params, subject),
            **recordings.kept(),
            **out,
        }
    threshold = float(params["threshold"])
    folder = _Folder(items, recordings, subject, params.get("said"))
    try:
        if params.get("release"):
            # With its tracks from other folders, on the release it was matched to (0078).
            matches = folder.found(None, params["release"])
        else:
            matches = _looked_for(folder, params, threshold)
    except Exception as error:  # raise_on_error: a source that failed fails the album
        raise Failed(f"{type(error).__name__}: {error}") from error
    candidates = [describe(m, recordings) for m in matches]
    result: dict[str, Any] = {
        "candidates": candidates,
        "acoustid": bool(params.get("acoustid")),
        "files": len(items),
        "recordings": sum(1 for r in recordings.values() if r),
        **recordings.kept(),
        **out,
    }
    by = getattr(matches[0], "listed", None) if matches else None
    if by is not None and by is not folder:
        # Its folder's name found it, not its tags: it is looked for by that from now on.
        result["said"] = by.said
    alone = not params.get("release") and not params.get("whole")
    unsure = not (candidates and sure(candidates[0], threshold))
    if alone and unsure and len(items) >= loose.SEVERAL:
        tags = [{"album": item.get("album"), "artist": item.get("artist")} for item in items]
        if loose.recognised(tags, candidates):
            # Loose tracks of many albums (decision 0097): no release is theirs.
            return {**result, "state": "review", **_loose(items, recordings, params, subject)}
    if matches and alone:
        two = _two_albums(matches[0], recordings, params, subject, threshold)
        if two is not None:
            # The first album's other releases stay among its candidates.
            first = two["candidates"][0]["release"]
            two["candidates"] += [c for c in candidates if c["release"] != first]
            return {**result, **two}
    if (
        alone
        and unsure
        and len(items) >= loose.SEVERAL
        and params.get("acoustid")
        and _mixed_by_sound(folder, candidates, recordings, params)
    ):
        # Known as several albums by its sound, where its tags say nothing of it (0097).
        return {**result, "state": "review", **_loose(items, recordings, params, subject)}
    # A release the user picked stays it, sure or not, with the tracks found for it (0078).
    if candidates and (sure(candidates[0], threshold) or params.get("picked")):
        result["state"] = "sure"
        result["chosen"] = _proposal(matches[0], recordings, params, subject)
    else:
        result["state"] = "review"
    return result


def _mixed_by_sound(
    folder: _Folder,
    candidates: Sequence[Mapping[str, Any]],
    recordings: Mapping[str, list[str] | None],
    params: Mapping[str, Any],
) -> bool:
    """Whether what AcoustID heard of a folder's files says it is several albums, which its
    tags didn't (wider.mixed): asked of a spread of them, with what is already known."""
    best = candidates[0] if candidates else None
    on: set[str] | None = None
    group = None
    if best is not None and best["source"] == MUSICBRAINZ:
        on = {f["recording"] for f in best["files"]} | {m["recording"] for m in best["missing"]}
        group = str(best["release_group"]) if best["release_group"] else None
    return wider.mixed(_known(folder, params), recordings, len(folder.items), on, group)


# What a folder comes to that a match passes over, as the user did something to it by hand
# after the match was asked for, or something else is working on it (proposals.py).
LEFT_ALONE = "left alone"

# How many releases are shown for a folder, and how many of them can be of one album: with
# every edition looked at, one album's would leave no place for another.
SHOWN, SAME = 5, 3


def _shortlist(found: Sequence[Any]) -> list[Any]:
    """The nearest releases, each once."""
    ranked = sorted(found, key=lambda m: float(m.distance))
    each: dict[Any, Any] = {}
    for match in ranked:
        each.setdefault((match.info.data_source, str(match.info.album_id)), match)
    of: dict[Any, int] = {}
    first: list[Any] = []
    rest: list[Any] = []
    for match in each.values():
        album = match.info.get("releasegroup_id") or match.info.album_id
        of[album] = of.get(album, 0) + 1
        (first if of[album] <= SAME else rest).append(match)
    return sorted((first + rest)[:SHOWN], key=lambda m: float(m.distance))


def _whole(match: Any) -> bool:
    """Whether a release has a track for each file, and a file for each track."""
    return not match.extra_items and not match.extra_tracks


def _paired(match: Any, pairs: Mapping[str, Sequence[int] | None], source: Any) -> None:
    """A release's files on the tracks the user gave them (disc and number), or on none
    (decision 0102). A file not named keeps its track, unless another has it now."""
    from beets.autotag.distance import distance

    tracks = {
        (t.medium or 1, _number_of(t)): t for t in [*match.mapping.values(), *match.extra_tracks]
    }
    asked = {name: (at[0], at[1]) for name, at in pairs.items() if at is not None}
    if not all(at in tracks for at in asked.values()):
        raise Failed("Its tracks have changed on MusicBrainz since they were listed.")
    given = {name: tracks[at] for name, at in asked.items()}
    taken = {id(track) for track in given.values()}
    mapping = {}
    items = [*match.mapping, *match.extra_items]
    for item in items:
        if _name(item) in pairs:
            track = given.get(_name(item))
        else:
            track = match.mapping.get(item)
            track = None if id(track) in taken else track
        if track is not None:
            mapping[item] = track
    if not mapping:
        raise Failed("None of its files is on a track of the release.")
    held = {id(track) for track in mapping.values()}
    match.mapping = mapping
    match.extra_items = [item for item in items if item not in mapping]
    match.extra_tracks = [track for track in tracks.values() if id(track) not in held]
    match.distance = distance(
        source.data, match.info, list(mapping.items()), len(match.extra_items)
    )


def _looked_for(folder: _Folder, params: Mapping[str, Any], threshold: float) -> list[Any]:
    """The releases a folder could be, nearest first. By its names; where those give none that
    is surely it, or one with other tracks, by what else says it (_wider); and by the other
    sources only when MusicBrainz has no sure match."""

    def certain(found: Sequence[Any]) -> bool:
        return bool(found) and sure(describe(found[0], folder.recordings), threshold)

    def fitting(found: list[Any]) -> list[Any]:
        """The nearest first, but one that is sure before a nearer one with a file that is
        another recording: the edition that has that song."""
        if found and describe(found[0], folder.recordings)["odd"]:
            found.sort(key=lambda m: not certain([m]))
        return found

    found = _shortlist(folder.found(True))
    if not (certain(found) and _whole(found[0])):
        found = fitting(_shortlist([*found, *_wider(folder, found, params)]))
        if certain(found) and (by := getattr(found[0], "listed", None)) is not None:
            # What is to be written comes from the release itself, its credits with it.
            again = by.found(True, found[0].info.album_id)
            for match in again:
                match.listed = by
            found = fitting(_shortlist([*again, *(found[1:] if again else found)]))
    if not certain(found):
        found = fitting(_shortlist([*found, *folder.found(False)]))
    return found


def _wider(folder: _Folder, found: Sequence[Any], params: Mapping[str, Any]) -> list[Any]:
    """Releases the folder's names didn't give (decision 0103): every edition of the album
    found, and where that is no near match, or not what AcoustID heard, of the albums its
    sound is on or whose names are nearly the same, by its tags and then by its folder."""
    ask = _known(folder, params)
    best = next((m for m in found if m.info.data_source == MUSICBRAINZ), None)
    groups: list[str] = []
    near = False
    if best is not None:
        known = describe(best, folder.recordings)["acoustid"]
        near = float(best.distance) <= wider.NEAR and known["agree"] * 2 >= known["files"]
        if best.info.get("releasegroup_id") and float(best.distance) <= loose.FAR:
            groups.append(str(best.info.releasegroup_id))
    heard: list[loose.Group] = []
    if not near:
        heard = wider.by_sound(ask, folder.recordings)
        groups = [str(album["group"]) for album in heard or _alike(ask, folder)] + groups
    out: list[Any] = []
    listed = {group: wider.editions(ask, group)[0] for group in dict.fromkeys(groups)}
    for releases in listed.values():
        out += _shortlist(folder.editions(releases))
    named = None if near else folder.by_its_name()
    if named is not None and heard:
        for album in heard:
            out += _shortlist(named.editions(listed[str(album["group"])]))
    elif named is not None and not any(float(m.distance) <= wider.NEAR for m in out):
        for album in _alike(ask, named):
            out += _shortlist(named.editions(wider.editions(ask, str(album["group"]))[0]))
    return out


def _known(folder: Any, params: Mapping[str, Any]) -> wider.Ask:
    """MusicBrainz, asked for a folder: what it answered is kept for the whole look-up, so
    that no recording's albums are asked twice."""
    keep = getattr(folder, "keep", None)
    if keep is None:
        return _musicbrainz(params)
    if "known" not in keep:
        keep["known"] = wider.Known(_musicbrainz(params))
    return keep["known"]  # type: ignore[no-any-return]


def _alike(ask: wider.Ask, folder: _Folder) -> list[loose.Group]:
    artist, album = folder.source.artist, folder.source.name
    if wider.blank(artist) or wider.blank(album):
        return []
    return wider.by_names(ask, artist, album, len(folder.items))


def _release_with(some: Sequence[Any], release: str) -> Any:
    """A release as beets reads it with some files, whatever fits; None where it has none."""
    from beets.autotag import Source
    from beets.autotag.match import tag_album

    why: Exception | None = None
    for _ in range(loose.Asked.TRIES):
        try:
            with _asking(first=True):
                found = tag_album(Source.from_items(some), search_ids=[release]).candidates
            return next(iter(found), None)
        except Exception as error:
            if _its_own(error):
                raise loose.Unreadable(f"{type(error).__name__}: {error}") from error
            why = error  # a busy service: asked again, as Asked does
    raise Failed(f"{type(why).__name__}: {why}") from why


def _its_own(error: Exception) -> bool:
    """Whether a release can't be read for what it holds (a key or a kind of value beets
    doesn't find in it) or because MusicBrainz has none such: asking again changes nothing."""
    from beetsplug._utils.requests import HTTPNotFoundError

    return isinstance(
        error, (LookupError, TypeError, AttributeError, AssertionError, HTTPNotFoundError)
    )


def _loose(
    items: Sequence[Any], recordings: Heard, params: Mapping[str, Any], subject: str
) -> dict[str, Any]:
    """Each track of a folder of loose tracks recognised on its own (decision 0097)."""
    from . import tracklists  # here: it reads piles, which read this module for its tag fields

    if keys := params.get("acoustid"):
        for item in items:
            # Heard by a version that didn't keep how well: which are unsure is said by that.
            if recordings.get(_name(item)) and _name(item) not in recordings.scores:
                recordings[_name(item)] = _identified(item, keys)
    limits = loose.Limits(*params.get("limits") or ())
    # The tracks of every release looked up are kept: what a group's files are called is read
    # against them (tracklists.py), and the worker asks MusicBrainz for them anyway.
    seen: dict[str, list[dict[str, Any]]] = {}
    lookup = tracklists.remembering(_release_with, seen)
    # The files as they are: working out what a release changes gives them its tags, in memory.
    as_they_are = {_name(item): item.copy() for item in items}

    def propose(match: Any) -> dict[str, Any]:
        # What AcoustID heard counts before a title does: a song it knows as the track's
        # recording is that song, whatever its tags call it.
        return _proposal(match, recordings, params, subject)

    found = loose.sorted_out(
        items,
        recordings,
        _musicbrainz(params),
        lookup,
        propose,
        _name,
        params.get("loose_of"),
        recordings.scores,
        limits.files,
    )
    found = tracklists.completed(found, as_they_are, seen, lookup, propose, limits)
    # What its rows say is worked out as it is kept, with what the library has (loose_rows.py).
    return {"loose": {"found": True}, "sorted": found}


# A folder's files a release leaves over make a second album only when there are this many:
# a voice memo or an interview alone isn't one, and each look costs a lookup (0077).
SECOND_ALBUM = 2


# A format's name in the index (scan.py), by the one beets has for it.
_KIND = {called: kind.upper() for kind, called in TYPES.items()}


def _two_albums(
    first: Any,
    recordings: Mapping[str, list[str] | None],
    params: Mapping[str, Any],
    subject: str,
    threshold: float,
) -> dict[str, Any] | None:
    """A folder holding two albums (decision 0077): the files the best release leaves over,
    matched on their own. Only when both parts are sure enough on their own is the folder
    split, each part to its own folder; files that fit neither stay where they are. Where they
    are the same release again, the folder holds one album twice: each part is a copy of it,
    the better one first (twice.py)."""
    left = list(first.extra_items)
    if len(left) < SECOND_ALBUM:
        return None
    release = first.info.album_id

    def of_it(items: Sequence[Any], partial: bool = False) -> list[Any]:
        """The release these files, or most of them, were found to be on, by themselves; with
        partial, one that has only some of its tracks will do (a copy cut short)."""
        found: list[Any] = _Folder(list(items), recordings).found(None, release)
        if found and (
            sure(describe(found[0], recordings), threshold)
            or (partial and not found[0].extra_items and _fitting(found[0], recordings, threshold))
        ):
            return found[:1]
        return []

    try:
        second = _shortlist(_Folder(left, recordings).found(True))
        again: list[Any] = []
        if second and sure(describe(second[0], recordings), threshold):
            again = second[:1] if second[0].info.album_id == release else []
            if not again and _group_of(second[0]) == _group_of(first):
                # Of two editions with the same tracks, either may come first.
                again = [m for m in of_it(left) if m.distance <= second[0].distance]
        else:
            # A second copy with some of its tracks only, or the leftovers of three copies:
            # not sure as an album, but its files are tracks of the same release.
            again = _rounds(left, release, recordings, threshold)[:1]
            if not again:
                return None
        more = _rounds(again[0].extra_items, release, recordings, threshold) if again else []
        copies = _copies(first, [again[0], *more], params, of_it) if again else []
        alone = copies[0] if copies else of_it(list(first.mapping))
    except Exception as error:
        raise Failed(f"{type(error).__name__}: {error}") from error
    if not alone:
        return None
    parts = [(alone[0], [describe(alone[0], recordings)])]
    if copies:
        parts += [(copy[0], [describe(copy[0], recordings)]) for copy in copies[1:]]
    else:
        parts.append((second[0], [describe(m, recordings) for m in second]))
    chosen: dict[str, Any] = {"release": parts[0][1][0]["release"], "changes": [], "parts": []}
    for match, candidates in parts:
        made = _proposal(match, recordings, params, subject)
        chosen["changes"] += made["changes"]
        chosen["parts"].append(
            {
                "release": made["release"],
                "cover": made["cover"],
                "files": [c["file"] for c in made["changes"]],
                "candidates": candidates,
            }
        )
    chosen["cover"] = chosen["parts"][0]["cover"]
    return {"state": "sure", "candidates": parts[0][1], "chosen": chosen}


def _group_of(match: Any) -> str:
    return str(match.info.get("releasegroup_id") or match.info.album_id)


def _quality(item: Any) -> tuple[Any, ...]:
    """How a file sounds, as twice.Track.good has it, lossless before the rest."""
    from .checks import LOSSLESS

    kind = _KIND.get(str(item.get("format")), "")
    depth, rate = int(item.get("bitdepth") or 0), int(item.get("samplerate") or 0)
    return (kind in LOSSLESS, depth, rate, round(int(item.get("bitrate") or 0) / 1000))


def _same_track(one: Any, other: Any) -> bool:
    """Whether two files say they are the same track: the same title, and where both give
    one the same number and disc."""
    titles = [loose.plain(str(i.get("title") or "")) for i in (one, other)]
    if not titles[0] or titles[0] != titles[1]:
        return False
    return all(
        not (one.get(key) and other.get(key)) or one.get(key) == other.get(key)
        for key in ("track", "disc")
    )


def _better_file(match: Any) -> None:
    """Of two files that are one track, the better one gets it: beets takes whichever it
    meets first, and a lossless file was left out for its copy in a lower rate."""
    for extra in list(match.extra_items):
        for item, track in list(match.mapping.items()):
            if _same_track(extra, item) and _quality(extra) > _quality(item):
                del match.mapping[item]
                match.mapping[extra] = track
                match.extra_items = [item if i is extra else i for i in match.extra_items]
                break


def _fitting(match: Any, recordings: Mapping[str, list[str] | None], threshold: float) -> bool:
    """Whether what a match puts on tracks fits them: sure, but for the tracks that no file is
    on and the files that are on none."""
    from beets.autotag.distance import Distance

    if not match.mapping:
        return False
    less = Distance()
    less._weights = match.distance._weights
    less._penalties = {
        key: values
        for key, values in match.distance._penalties.items()
        if key not in ("missing_tracks", "unmatched_tracks")
    }
    made = describe(match, recordings)
    return bool(
        float(less) <= threshold
        and made["acoustid"]["agree"] == made["acoustid"]["files"]
        and not made["odd"]
    )


def _rounds(
    files: Sequence[Any],
    release: str,
    recordings: Mapping[str, list[str] | None],
    threshold: float,
) -> list[Any]:
    """The matches of these files to one release, each of what the one before left over: a
    second and a third copy of an album, each on the tracks it has. Those that fit it."""
    out: list[Any] = []
    rest = list(files)
    while rest:
        found: list[Any] = _Folder(rest, recordings).found(None, release)
        if (
            not found
            or not {id(i) for i in found[0].mapping} <= {id(i) for i in rest}
            or not _fitting(found[0], recordings, threshold)
        ):
            break
        out.append(found[0])
        rest = list(found[0].extra_items)
    return out


def _copies(
    first: Any,
    again: Sequence[Any],
    params: Mapping[str, Any],
    of_it: Callable[..., list[Any]],
) -> list[list[Any]]:
    """The copies of one album that a folder holds twice or more (first, again: its release,
    with some of the files and with the rest), each matched to the release; none where one of
    them isn't sure to be it: then the folder is taken as it was found."""
    silent = set(params.get("silent") or ())
    pairs = [(item, on) for match in (first, *again) for item, on in match.mapping.items()]
    here = {_name(item): item for item, _ in pairs}

    def track(item: Any, on: Any) -> twice.Track:
        return twice.Track(
            _name(item),
            (on.medium or 1, _number_of(on)),
            _KIND.get(str(item.get("format")), ""),
            int(item.get("samplerate") or 0),
            int(item.get("bitdepth") or 0),
            round(int(item.get("bitrate") or 0) / 1000),
            _name(item) in silent,
        )

    named = twice.copies([track(item, on) for item, on in pairs])
    found = [of_it([here[name] for name in names], True) for names in named]
    return found if len(found) > 1 and all(found) else []


def pick(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A release the user chose, from the candidates or by its MusicBrainz link: its
    match to this album and what it would change."""
    setup(slots, params["user_agent"], params.get("sources", ()), params.get("musicbrainz"))
    items = _items(
        Path(params["root"]),
        subject,
        params.get("skip", ()),
        params.get("pieces", ()),
        params.get("extra", ()),
    )
    if params.get("only"):
        # One album of a folder holding two (decision 0077): its files only.
        only = set(params["only"])
        items = [item for item in items if _name(item) in only]
    if not items:
        raise Failed("None of its files can be read.")
    recordings = _listened(subject, items, params, slots)
    try:
        folder = _Folder(items, recordings, subject, params.get("said"))
        matches = folder.found(None, params["release"])
    except Exception as error:
        raise Failed(f"{type(error).__name__}: {error}") from error
    if not matches:
        return {"state": "not found", "release": params["release"]}
    if params.get("pairs"):
        with _hearing(recordings, items):
            _paired(matches[0], params["pairs"], folder.source)
    return {
        "state": "picked",
        "candidate": describe(matches[0], recordings, params.get("pairs")),
        "chosen": _proposal(matches[0], recordings, params, subject),
        **recordings.kept(),
    }
