# SPDX-License-Identifier: GPL-3.0-or-later
"""Kinds of job used by the job-queue tests. They run in real worker processes,
which import this module by its name, so it stays on the tests' import path."""

import errno
import json
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gexis_curator import laid, loose
from gexis_curator.slots import SlotClient


def _note(params: Mapping[str, Any], line: str) -> None:
    with Path(params["log"]).open("a", encoding="utf-8") as log:
        log.write(line + "\n")


def record(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, str]:
    """Notes the album, takes a while, and returns it."""
    _note(params, subject)
    time.sleep(params.get("sleep", 0))
    return {"album": subject}


def ask(subject: str, params: Mapping[str, Any], slots: SlotClient) -> int:
    """Asks for a turn for the host a few times, noting when each was given."""
    for _ in range(params["asks"]):
        slots.slot(params["host"])
        _note(params, f"{time.monotonic()} {subject}")
        slots.answered(params["host"], 200)
    return int(params["asks"])


def fussy(subject: str, _params: Mapping[str, Any], _slots: SlotClient) -> str:
    if subject == "bad":
        raise ValueError("no such album")
    return subject


def crowded(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """An album written, unless the disk is full: the file `full` says so. Notes the album."""
    _note(params, subject)
    if Path(params["full"]).exists():
        why = "01.mp3: there is no room left on the disk. What was written was put back."
        return {"state": "failed", "reason": why, "code": "room", "results": []}
    return {"state": "applied"}


def keeps(subject: str, _params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """Hands the service something to keep, as an undo record."""
    slots.call("keep", subject)
    return {"state": "applied"}


def needs(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An album (a…) that needs an outside service, whose failure to answer is told as any
    other; or one (b…) that doesn't."""
    if subject.startswith("a"):
        try:
            slots.slot(params["host"])
        except Exception as error:
            raise RuntimeError(f"it couldn't be reached ({type(error).__name__})") from None
    return {"state": "nothing"}


def slow_read(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A folder read as the scan reads it, in its own time."""
    from gexis_curator.scan import read_folder

    time.sleep(0.05)
    return read_folder(subject, params, slots)


def leaky(subject: str, params: Mapping[str, Any], slots: SlotClient) -> None:
    """Fails with all the log must never keep: a path, the album's and artist's names, a
    key; and logs some of it from the worker too (the log's leak test, decision 0061)."""
    import logging

    title = params["title"]
    logged = logging.getLogger("gexis_curator.matching")
    logged.warning("Worker saw %s/%s/01 %s.flac", params["root"], subject, title)
    logged.warning("Worker read %s by %s", subject.split(" - ")[-1], params["artist"])
    slots.slot("lrclib.net")
    slots.answered("lrclib.net", 200, None, 0.2)
    raise OSError(
        f"[Errno 13] Permission denied: '{params['root']}/{subject}/01 {title}.flac' while "
        f"reading {subject.split('/')[-1]} by {params['artist']}, key {params['secret']}"
    )


def _chosen(release: str, changed: bool) -> dict[str, Any]:
    tags = [{"field": "title", "from": "tmp", "to": "Star"}] if changed else []
    return {
        "release": release,
        "changes": [{"file": "01.mp3", "tags": tags, "path": None}],
        "cover": None,
    }


def _candidate(release: str, distance: float) -> dict[str, Any]:
    return {
        "release": release,
        "title": release.title(),
        "artist": "A",
        "year": 2009,
        "distance": distance,
        "acoustid": {"files": 1, "agree": 1},
    }


# The songs of Many's folder (decisions 0097 and 0128): three of the four tracks of one album,
# a song each of two more, and one no one knows.
_SONGS = {
    0: ("Whole", "Duo", 2001, 1, 4),
    1: ("Whole", "Duo", 2001, 2, 4),
    2: ("Whole", "Duo", 2001, 3, 4),
    3: ("Album 3", "Artist 3", 2003, 7, 9),
    4: ("Album 4", "Artist 4", 2004, 7, 9),
    5: ("Album 5", "Artist 5", 2005, 7, 9),
}
# A test may give the fifth song's album to the third's artist (the worker is another process).
if os.environ.get("KINDS_SONG_4_BY"):
    _SONGS[4] = ("Album 4", os.environ["KINDS_SONG_4_BY"], 2004, 7, 9)


# As Many's, in the disc folders of Discs.
DISCS = {n: f"CD{1 + n % 2}/{n}.mp3" for n in range(6)}


def _in_discs(said: Any) -> Any:
    """What is said of Many's files, of those of Discs."""
    if isinstance(said, dict):
        return {_in_discs(k): _in_discs(v) for k, v in said.items()}
    if isinstance(said, list):
        return [_in_discs(v) for v in said]
    return DISCS[int(said[0])] if said in {f"{n}.mp3" for n in DISCS} else said


def _change(n: int, release: str) -> dict[str, Any]:
    album, artist, year, track, _ = _SONGS[n]
    new = {
        "title": f"Track {n}",
        "artist": artist,
        "album": album,
        "albumartist": artist,
        "track": track,
        "year": year,
        "mb_albumid": release,
        "mb_trackid": f"recording-{n}",
    }
    old = {"title": f"Song {n}", "artist": f"Artist {n}", "album": f"Album {n}"}
    return {
        "file": f"{n}.mp3",
        "tags": [
            {"field": f, "from": old.get(f), "to": to} for f, to in new.items() if old.get(f) != to
        ],
        "path": None,
        "names": {k: v for k, v in new.items() if not k.startswith("mb_")},
        "own": {"album": f"Album {n}"},
        "recordings": [f"recording-{n}"],
    }


# An album none of the songs was found on, which the user looks for: it has two of Whole's.
SOUGHT = "50000000-0000-4000-8000-000000000000"


def _tracks(album: str, many: int) -> list[dict[str, Any]]:
    """The tracks of an album's release, as MusicBrainz lists them."""
    songs = {t: (k, of) for k, (of, _, _, t, _) in _SONGS.items() if of == album}
    if album == SOUGHT:
        songs = {5: (1, ""), 6: (0, "")}
    artist = next((a for of, a, *_ in _SONGS.values() if of == album), "Duo")
    return [
        {
            **{"disc": 1, "track": t, "artist": artist},
            "title": f"Track {songs[t][0]}" if t in songs else f"Other {t}",
            "recording": f"recording-{songs[t][0]}" if t in songs else f"other-{album}-{t}",
        }
        for t in range(1, many + 1)
    ]


def fake_versions(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for songs.versions; Whole has a longer one, and a second release of the first."""
    beside, group = Path(params["root"]).parent, params["group"]
    if (beside / "busy").exists():
        raise RuntimeError("Failed: MusicBrainz answered HTTP 503")
    known = {of: (artist, year, many) for of, artist, year, _, many in _SONGS.values()}
    artist, year, many = known.get(group, ("Duo", 1999, 8))
    title = "Sought" if group == SOUGHT else group
    counts = {f"release-{title}": many}
    if group == "Whole":
        counts |= {"release-Again": many, "release-Longer": 6}
    where = {"country": "XE", "media": "CD", "says": "", "official": True}
    made = [
        {"release": r, "date": f"{year + n}", **where, "tracks": _tracks(group, count)}
        for n, (r, count) in enumerate(counts.items())
    ]
    about: dict[str, Any] = {"title": title, "artist": artist, "year": year}
    about |= {"kinds": [], "second": False}
    return {"album": about, "versions": laid.versions(made)}


def _sorted(params: Mapping[str, Any], *songs: int, unknown: Any = ()) -> dict[str, Any]:
    """These songs as loose.sorted_out gives them. The files `editions` and `unsure` beside the
    library's folder give the first album a second edition, and make 4.mp3 hardly known."""
    beside = Path(params.get("root") or "/none").parent
    out: dict[str, Any] = {"files": {}, "albums": {}, "changes": {}, "unknown": list(unknown)}
    for n in songs:
        album, artist, year, _, tracks = _SONGS[n]
        release, file = f"release-{album}", f"{n}.mp3"
        out["files"][file] = {
            "recordings": [f"recording-{n}"],
            "how": "sound",
            "score": 0.61 if n == 4 and (beside / "unsure").exists() else 0.97,
            "agrees": False,
            "tagged": None,
            "of": album,
            "said": False,
            **{"title": f"Track {n}", "artist": artist, "year": year},
        }
        row = {"country": "XE", "media": "CD", "says": "", "date": str(year)}
        editions = {release: {**row, "tracks": tracks, "files": []}}
        if album == "Whole" and (beside / "editions").exists():
            editions["release-Longer"] = {**row, "tracks": 6, "says": "longer", "files": []}
        about = {"title": album, "artist": artist, "year": year, "kinds": [], "second": False}
        its = out["albums"].setdefault(album, {**about, "first": release, "releases": editions})
        for edition in its["releases"].values():
            edition["files"].append(file)
        out["changes"].setdefault(release, []).append(_change(n, release))
    return out


def _known(params: Mapping[str, Any], found: Mapping[str, Any]) -> dict[str, Any]:
    assert loose.Limits(*params["limits"]).files
    return {"loose": {"found": True}, "sorted": found}


def fake_songs(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for songs.search."""
    if params["title"] != "Song 5":
        return {"songs": []}
    about = {"title": "Track 5", "artist": params["artist"] or "Artist 5", "says": ""}
    where = {"length": 1, "album": "Album 5", "year": 2005, "albums": 1}
    return {"songs": [{"recording": f"{5:08d}-0000-4000-8000-000000000000", **about, **where}]}


def fake_song(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for songs.known_as."""
    if not params["recording"].startswith("00000005"):
        return _sorted(params, unknown=[params["file"]])
    return _sorted(params, 5)


def fake_song_tags(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for songs.tags; with the file `busy` beside the library, as when MusicBrainz is.
    A file put on a track by hand is that one."""
    if (Path(params["root"]).parent / "busy").exists():
        raise RuntimeError("Failed: MusicBrainz answered HTTP 503")
    pairs = params.get("pairs") or {}

    def change(release: str, file: str) -> dict[str, Any]:
        made = {**_change(int(file[-5]), release), "file": file}
        said = (pairs.get(release) or {}).get(file)
        if said is None:
            return made
        # Of that release's album, whatever song it is.
        given = {"disc": said[0], "track": said[1], "album": release.removeprefix("release-")}
        given |= {"albumartist": "Duo", "year": 2001}
        tags = [t for t in made["tags"] if t["field"] not in given]
        tags += [{"field": k, "from": made["own"].get(k), "to": v} for k, v in given.items()]
        return {**made, "names": {**made["names"], **given}, "tags": tags}

    return {"changes": {r: [change(r, f) for f in files] for r, files in params["wanted"].items()}}


def _kept(params: Mapping[str, Any]) -> dict[str, Any]:
    """The two tracks kept together, looked at again: every tag is as it was written."""
    assert params["loose_of"] == {"3.mp3": "release-Album 3", "4.mp3": "release-Album 4"}
    found = _sorted(params, 3, 4, unknown=["5.mp3"])
    for number, release in enumerate(("release-Album 3", "release-Album 4"), start=1):
        [change] = found["changes"][release]
        own = {
            "album": "Many",
            "albumartist": "Various Artists",
            "albumartists": ["Various Artists"],
            "albumartist_sort": "Various Artists",
            "mb_albumartistid": "89ad4ac3-39f7-470e-963a-56509c546377",
            "mb_albumartistids": ["89ad4ac3-39f7-470e-963a-56509c546377"],
            "albumtype": "compilation",
            "albumtypes": ["compilation"],
            "comp": True,
            "track": number,
        }
        tags = [t for t in change["tags"] if t["field"] in ("album", "albumartist", "track")]
        found["changes"][release] = [{**change, "tags": tags, "own": own}]
    return _known(params, found)


def fake_match(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for matching.match_album, by the album folder's name."""
    if params.get("leave"):
        return {"state": "left alone"}
    seen = {"acoustid": bool(params.get("acoustid")), "files": 1, "recordings": 0}
    if params.get("several") and not params.get("whole"):
        # Said by the user to hold several albums: its songs one by one, as Many's.
        return {**seen, "state": "review", "candidates": [], "loose": {"found": True}, "sorted": {}}
    if subject == "Busy" or (Path(params.get("root") or "/none").parent / "busy").exists():
        raise RuntimeError("Failed: MusicBrainz answered HTTP 503")
    # An album of two tracks with one of them: the other is Many's 3.mp3 (decision 0097).
    if subject == "Lacks":
        missing = [
            {"track": 2, "disc": 1, "title": "Two", "length": 1.0, "recording": "recording-3"}
        ]
        one = {**_candidate("release-Lacks", 0.01), "tracks": 2, "missing_tracks": 1}
        new = {"mb_albumid": "release-Lacks", "albumartist": "Pair", "track": 1, "tracktotal": 2}
        tags = [{"field": f, "from": None, "to": to} for f, to in new.items()]
        first = {"file": "01.mp3", "tags": tags, "path": None}
        return {
            **seen,
            "state": "sure",
            "candidates": [{**one, "title": "Lacks", "artist": "Pair", "missing": missing}],
            "chosen": {"release": "release-Lacks", "cover": None, "changes": [first]},
        }
    # Single tracks of many albums (decision 0097), until the user says it is one album.
    if subject == "Duo/Loose tracks":
        its = _known(params, _sorted(params, 0, 1, 2))

        def named(said: Any) -> Any:
            if isinstance(said, dict):
                return {named(k): named(v) for k, v in said.items()}
            if isinstance(said, list):
                return [named(v) for v in said]
            return f"Track {said}" if said in ("0.mp3", "1.mp3", "2.mp3") else said

        return dict(named({**seen, "state": "review", "candidates": [], **its}))
    if subject == "Discs":
        whole = _known(params, _sorted(params, *range(5), unknown=["5.mp3"]))
        return dict(_in_discs({**seen, "state": "review", "candidates": [], **whole}))
    if subject == "Many":
        far = {**seen, "state": "review", "candidates": [_candidate("far", 0.68)]}
        if params.get("whole"):
            return far
        if params.get("loose"):
            return {**far, "candidates": [], **_kept(params)}
        return {**far, **_known(params, _sorted(params, *range(5), unknown=["5.mp3"]))}
    if subject == "Hard":
        return {
            **seen,
            "asked": {k: params.get(k) for k in ("said", "heard")},
            "heard": {"01.mp3": ["rec-1"], "02.mp3": []},
            "state": "review",
            "candidates": [_candidate("hard-a", 0.3), _candidate("hard-b", 0.31)],
        }
    # Tracks in another album's folder (decision 0078): North lacks track 2, which sits in
    # Quiet's folder as n2.mp3; matched again with it, North is whole.
    if subject == "North" and params.get("extra"):
        whole = {**_candidate("north", 0.02), "files": [{"file": params["extra"][0], "track": 2}]}
        moved = {
            "file": "n2.mp3",
            "folder": params["extra"][0].rsplit("/", 1)[0],
            "tags": [],
            "path": {"from": params["extra"][0], "to": "North/02.mp3"},
        }
        chosen = _chosen("north", changed=True)
        return {
            **seen,
            "state": "sure",
            "candidates": [whole],
            "chosen": {**chosen, "changes": [*chosen["changes"], moved]},
        }
    if subject == "North":
        missing = [{"track": 2, "disc": 1, "title": "Two", "length": 1.0, "recording": "rec-2"}]
        lacking = {**_candidate("north", 0.2), "missing_tracks": 1, "missing": missing}
        return {**seen, "state": "review", "candidates": [lacking, _candidate("north-b", 0.3)]}
    # East and West both lack the track that sits in Drift's folder, which only one of them
    # gets; Zone lacks another there, which fits no track of it after all (rc.27 findings).
    if subject in ("East", "West", "Zone"):
        lacks = {"track": 2, "disc": 1, "title": "Two", "length": 1.0}
        lacks["recording"] = "rec-8" if subject == "Zone" else "rec-7"
        near = {**_candidate(subject.lower(), 0.2), "missing_tracks": 1, "missing": [lacks]}
        near["files"] = [{"file": "01.mp3", "track": 1}]
        if params.get("extra") and subject == "Zone":
            near["extra_files"] = list(params["extra"])
        elif params.get("extra"):
            came = [{"file": f, "track": 2} for f in params["extra"]]
            near.update(missing_tracks=0, missing=[], files=[*near["files"], *came])
        return {**seen, "state": "review", "candidates": [near], "heard": {}}
    if subject == "Drift":
        found = {**_candidate("drift", 0.01), "extra_files": ["n7.mp3", "n8.mp3"]}
        return {
            **seen,
            "state": "sure",
            "candidates": [found],
            "chosen": _chosen("drift", changed=True),
            "heard": {"n7.mp3": ["rec-7"], "n8.mp3": ["rec-8"]},
        }
    # Two copies of one release bound for one folder (decision 0075): a FLAC and an MP3.
    if subject in ("Lanterns", "Lanterns MP3"):
        ext = ".mp3" if subject.endswith("MP3") else ".flac"
        found = {**_candidate("lanterns", 0.01), "files": [{"file": f"01{ext}", "track": 1}]}
        change = {
            "file": f"01{ext}",
            "tags": [],
            "path": {"from": f"{subject}/01{ext}", "to": f"Duo/2012 - Lanterns/01 Star{ext}"},
        }
        chosen = {"release": "lanterns", "cover": None, "changes": [change]}
        return {**seen, "state": "sure", "candidates": [found], "chosen": chosen}
    # A folder holding two albums (decision 0077): Mixed's two files are two releases.
    if subject == "Mixed":
        one, two = _candidate("mixed-a", 0.01), _candidate("mixed-b", 0.02)
        chosen = {
            "release": "mixed-a",
            "cover": None,
            "changes": [
                {"file": "01.mp3", "tags": [], "path": {"from": "Mixed/01.mp3", "to": "A/01.mp3"}},
                {"file": "02.mp3", "tags": [], "path": {"from": "Mixed/02.mp3", "to": "B/02.mp3"}},
            ],
            "parts": [
                {"release": "mixed-a", "cover": None, "files": ["01.mp3"], "candidates": [one]},
                {"release": "mixed-b", "cover": None, "files": ["02.mp3"], "candidates": [two]},
            ],
        }
        return {**seen, "state": "sure", "candidates": [one], "chosen": chosen}
    if subject == "Quiet":
        found = {**_candidate("quiet", 0.01), "extra_files": ["n2.mp3"]}
        return {
            **seen,
            "state": "sure",
            "candidates": [found],
            "chosen": _chosen("quiet", changed=True),
            "heard": {"01.mp3": ["rec-q1"], "n2.mp3": ["rec-2"]},
        }
    return {
        **seen,
        "state": "sure",
        "candidates": [_candidate(subject.lower(), 0.01)],
        "chosen": _chosen(subject.lower(), changed=subject != "Same"),
    }


def fake_pick(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for matching.pick."""
    release = params["release"]
    if release.startswith("00000000"):
        return {"state": "not found", "release": release}
    chosen = _chosen(release, changed=True)
    if params.get("said") or params.get("pairs"):
        # Found by hand (decision 0102): what came with it, to be checked.
        chosen["asked"] = {"said": params.get("said"), "pairs": params.get("pairs")}
    if params.get("only"):
        # One album of a folder holding two: its files only.
        chosen["changes"] = [
            {"file": f, "tags": [], "path": {"from": f"{subject}/{f}", "to": f"C/{f}"}}
            for f in params["only"]
        ]
    for path in params.get("extra") or []:
        # Its tracks from other folders come with it (decision 0078).
        folder, _, name = path.rpartition("/")
        to = {"from": path, "to": f"{subject}/{name}"}
        chosen["changes"].append({"file": name, "folder": folder, "tags": [], "path": to})
    return {"state": "picked", "candidate": _candidate(release, 0.2), "chosen": chosen}


def given(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for finding's units (decision 0102): gives back what it was asked with, and
    by which worker."""
    if params.get("artist") == "Nobody answers":
        raise RuntimeError("Failed: MusicBrainz answered HTTP 503")
    if params.get("artist") == "Slow":
        time.sleep(0.6)
    kept = ("artist", "album", "files", "by", "group", "said", "heard", "root", "pieces")
    return {"folder": subject, "worker": os.getpid(), **{k: params.get(k) for k in kept}}


def fake_artist(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for artists.look_up: a picture staged for the first artist, nothing for
    the others; what it was given is kept in the result, to be checked."""
    from pathlib import Path

    given = {"order": params["order"], "keys": sorted(k for k, v in params["keys"].items() if v)}
    if subject.startswith("a"):
        staging = Path(params["staging"])
        staging.mkdir(parents=True, exist_ok=True)
        name = "a" * 64 + ".jpg"
        (staging / name).write_bytes(b"\xff\xd8\xff\xe0 picture")
        picture = {
            "staged": name,
            "source": "Wikimedia Commons",
            "page": "",
            "author": "A",
            "licence": "CC0",
        }
        bio = {
            "text": "Band are made up & <tested>.",
            "source": "Wikipedia",
            "page": "https://en.wikipedia.org/wiki/Band",
            "licence": "CC BY-SA 4.0",
        }
        facts = {"name": "Band", "type": "Group", "begin": "2001"}
        # Every source's biography is kept (decision 0080).
        other = {"text": "Another made-up life.", "source": "TheAudioDB", "page": "", "licence": ""}
        return {
            "state": "found",
            "facts": facts,
            "picture": picture,
            "bio": bio,
            "bios": [bio, other],
            "given": given,
        }
    return {"state": "nothing", "facts": {"name": "Other"}, "given": given}


def fake_sound(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """Stands in for Essentia in analysis.analyse_album: the same values for every track,
    then the real work of turning them into an edit; how many ran at once is noted."""
    from gexis_curator import analysis, editing

    marks = Path(params["root"]).parent / "sound-marks"
    marks.mkdir(exist_ok=True)
    (marks / f"{subject.replace('/', ' - ')}.start").write_text(str(time.monotonic()))
    time.sleep(0.3)
    names = [
        n
        for n in editing.tracks_of(Path(params["root"]) / subject, params)
        if "Broken" not in n  # the analysis leaves out a file it can't read
    ]
    track = {
        "bpm": 120.2,
        "bpm_confidence": 3.0,
        "keys": {p: ["A", "minor", 0.9] for p in analysis.PROFILES},
        "moods": {"mood_happy": 0.95, "mood_sad": 0.1},
    }
    # Other values than those, for a refresh (test_sound.py).
    other = marks.parent / "heard.json"
    heard = json.loads(other.read_text()) if other.exists() else {}
    stored = {
        "tracks": {name: {**track, **heard.get("track", {})} for name in names},
        "styles": heard.get("styles", [["Rock---Indie Rock", 0.5]]),
        "models": True,
    }
    result = analysis.analyse_album(subject, {**params, "stored": stored}, slots)
    (marks / f"{subject.replace('/', ' - ')}.end").write_text(str(time.monotonic()))
    return result


def gated_sound(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """As fake_sound, but each analysis is noted once and then waits for a file called go,
    so a test can change its album meanwhile; one proposed from what was kept doesn't."""
    from gexis_curator import analysis

    if params.get("stored"):
        return analysis.analyse_album(subject, params, slots)
    marks = Path(params["root"]).parent / "gate"
    with (marks / "analysed").open("a", encoding="utf-8") as noted:
        noted.write(subject + "\n")
    for _ in range(600):
        if (marks / "go").exists() or (marks / f"go {subject}").exists():
            break
        time.sleep(0.05)
    return fake_sound(subject, params, slots)


def watch_match(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for matching.match_album for a watched folder's album: sure of one release,
    its files titled and named by the library's names, as matching.changes does."""
    from mediafile import MediaFile

    from gexis_curator.matching import path_for

    here = Path(params["root"]) / subject
    names = sorted(n for n in os.listdir(here) if n.endswith((".mp3", ".flac")))
    changes = []
    for number, name in enumerate(names, 1):
        made = {
            "albumartist": "Band",
            "album": subject,
            "year": 2020,
            "track": number,
            "title": f"Song {number}",
        }
        now = MediaFile(str(here / name)).title
        old = f"{subject}/{name}" if subject else name
        new = path_for(params["template"], made, os.path.splitext(name)[1].lower())
        changes.append(
            {
                "file": name,
                "tags": [{"field": "title", "from": now or None, "to": made["title"]}],
                "path": {"from": old, "to": new} if new != old else None,
                "names": made,
            }
        )
    release = subject.lower().replace(" ", "-")
    return {
        "acoustid": False,
        "files": len(names),
        "recordings": 0,
        "state": "sure",
        "candidates": [_candidate(release, 0.01)],
        "chosen": {"release": release, "changes": changes, "cover": None},
    }


def fake_cover_edit(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for editing.edit_album finding a cover (decision 0079): one is found only
    when it is given the release and release group the album's files name."""
    wanted = {"source": "MusicBrainz", "release": "rel-9", "release_group": "group-9"}
    if params.get("cover_for") != wanted:
        return {"state": "refused", "reason": f"looked up by {params.get('cover_for')}"}
    return {
        "state": "edited",
        "changes": [{"file": "01.mp3", "tags": [], "path": None, "names": {}}],
        "cover_found": {
            "source": "caa",
            "url": "https://coverartarchive.org/x.jpg",
            "thumbnail": "",
        },
        "given": {"cover_for": params.get("cover_for"), "order": params.get("cover_order")},
    }


def gated_match(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """As fake_match, but each look-up is noted, with what it was given, and waits while there
    is a file called hold, or hold and the folder's name; with one called busy MusicBrainz
    refuses, and with one called half AcoustID has answered for some of the files only."""
    if params.get("leave"):
        return {"state": "left alone"}
    gate = Path(params["root"]).parent / "gate"
    given = {k: params.get(k) for k in ("heard", "said", "picked")}
    with (gate / "looked").open("a", encoding="utf-8") as noted:
        noted.write(json.dumps({"folder": subject, **given}) + "\n")
    for _ in range(600):
        if not ((gate / "hold").exists() or (gate / f"hold {subject}").exists()):
            break
        time.sleep(0.05)
    if (gate / "half").exists():
        told = {"library": params["library"], "folder": subject}
        slots.call("match.heard", {**told, "heard": {"01.mp3": ["rec-1"], "02.mp3": []}})
        raise RuntimeError("NotHeard: AcoustID didn’t answer.")
    if (gate / "busy").exists():
        raise RuntimeError("Failed: MusicBrainz answered HTTP 503")
    found = fake_match(subject, params, slots)
    if params.get("picked"):
        # A release the user picked stays it, sure or not.
        found = {**found, "state": "sure", "chosen": _chosen("north", changed=True)}
    return found


def busy_pick(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """As fake_pick, but for a release called busy, which MusicBrainz gives no answer about."""
    if params["release"].startswith("busy"):
        raise RuntimeError(
            "Failed: HTTPError: 503 Server Error: Service Temporarily Unavailable for url: "
            "http://made-up/ws/2/release/1"
        )
    return fake_pick(subject, params, slots)


def slow_match(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A look-up that takes a minute, as a busy service makes one."""
    time.sleep(60)
    return fake_match(subject, params, slots)


def slow_apply(_subject: str, _params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """An album being written: long enough to ask for something meanwhile, and refused."""
    time.sleep(2)
    return {"state": "refused", "reason": "Only a test."}


def late_apply(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The real one, over a disk that fails for good once the album is written, and a file of
    it that was another user's."""
    from gexis_curator import applying, copying

    def failing(folder: Path) -> list[dict[str, Any]]:
        raise OSError(errno.EIO, f"Input/output error: {folder.name}")

    real, waits = applying._audio, copying.WAITS
    applying._audio, copying.WAITS = failing, (0.0, 0.0)
    try:
        out = applying.apply_album(subject, params, slots)
    finally:
        applying._audio, copying.WAITS = real, waits
    return {**out, "owners": 1}


def slow_health(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """plays.play_album, each piece noted by its files' names, and taking a moment."""
    from gexis_curator import plays

    with (Path(params["root"]).parent / "pieces").open("a", encoding="utf-8") as noted:
        noted.write(" ".join(f["name"][:2] for f in params["files"]) + "\n")
    time.sleep(0.3)
    return plays.play_album(subject, params, slots)


def moody_scan(subject: str, params: Mapping[str, Any], slots: SlotClient) -> Any:
    """scan.read_folder, which waits while a file "held" is beside the library's folder, and
    fails while one named "away" is."""
    from gexis_curator import scan

    beside = Path(params["root"]).parent
    for _ in range(600):
        if not (beside / "held").exists():
            break
        time.sleep(0.05)
    if (beside / "away").exists():
        raise OSError(errno.EIO, os.strerror(errno.EIO))
    return scan.read_folder(subject, params, slots)


def piece_of_sound(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """analysis.analyse_album without Essentia: each track's styles are by its number, and its
    names are noted as it is analysed."""
    from gexis_curator import analysis

    noted = Path(params["root"]).parent / "analysed"
    if (noted.parent / "broken").exists():

        def track(path: Path, _tools: Any) -> tuple[dict[str, Any], Any]:
            raise RuntimeError("no sound")
    else:

        def track(path: Path, _tools: Any) -> tuple[dict[str, Any], Any]:
            number = int(path.name[:2])
            with noted.open("a", encoding="utf-8") as names:
                names.write(f"{path.name[:2]} ")
            time.sleep(0.1)
            keys = {p: ["A", "minor", 0.9] for p in analysis.PROFILES}
            found = {"bpm": 120.2, "bpm_confidence": 3.0, "keys": keys, "moods": {}}
            return found, [number / 10, 0.1]

    tools = {"effnet": 1, "style_names": ["Rock---Indie", "Folk"]}
    vars(analysis).update(_track=track, _essentia=lambda _models: tools, PIECE=2)
    return analysis.analyse_album(subject, params, slots)


def lookup(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An album that asks a service: nothing answers while the file `down` lies beside the log,
    the service refuses what is asked for an album called refused, never answers for one called
    heavy, and answers otherwise."""
    host = params["host"]
    if params.get("busy") and Path(params["busy"]).exists():
        for _ in range(4):  # asked again, and refused each time
            slots.slot(host)
            slots.answered(host, 503)
        raise RuntimeError("MusicBrainz answered HTTP 503")
    if Path(params["down"]).exists() or subject == "heavy":
        for _ in range(3):  # asked again, as a look-up asks
            slots.slot(host)
            slots.answered(host, 0)
        raise RuntimeError("MusicBrainz couldn't be reached (ConnectionError)")
    slots.slot(host)
    slots.answered(host, 200)
    if subject == "refused":
        raise RuntimeError("MusicBrainz answered HTTP 400")
    _note(params, subject)
    return {"state": "nothing"}


def which(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """The worker an album was done in, and the mirror it was told of."""
    time.sleep(params.get("sleep", 0))
    return {"state": "nothing", "pid": os.getpid(), "musicbrainz": params.get("musicbrainz")}


def shut(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """An album written, unless the library is read-only: the file `shut` says so."""
    _note(params, subject)
    if Path(params["shut"]).exists():
        why = "Can’t be written: the folder is read-only. What was written was put back."
        return {"state": "failed", "reason": why, "code": "readonly", "results": []}
    return {"state": "applied"}
