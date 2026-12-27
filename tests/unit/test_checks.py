# SPDX-License-Identifier: GPL-3.0-or-later
"""The health report's checks, on albums made up as the index would hold them."""

from typing import Any

from gexis_curator.checks import (
    artwork,
    credits,
    describe,
    formats,
    in_part,
    inconsistent,
    missing,
    report,
    shorter,
    split,
    tracks,
    unmatched,
    unplayable,
    untagged,
)


def file(
    name: str, images: int = 0, error: str | None = None, length: float = 200.0, **tags: Any
) -> dict[str, Any]:
    return {
        "name": name,
        "format": "mp3",
        "length": length,
        "tags": tags,
        "images": images,
        "front": bool(images),
        "error": error,
    }


def album(folder: str, *files: dict[str, Any], cover: str | None = None) -> dict[str, Any]:
    return {"folder": folder, "cover": cover, "files": list(files)}


FULL: dict[str, Any] = {"artist": "A", "album": "X", "albumartist": "A", "mb_albumid": "r1"}


def messages(found: list[dict[str, Any]]) -> dict[str, str]:
    return {f["album"]: f["message"] for f in found}


def test_untagged_and_missing() -> None:
    albums = [
        album("bare", file("1.mp3"), file("2.mp3")),
        album(
            "partly",
            file("1.mp3", title="T", artist="A", album="X", track=1),
            file("2.mp3", title="tmp"),
        ),
        album("titles", file("1.mp3", title="tmp"), file("2.mp3", title="tmp")),
        album("fine", file("1.mp3", title="T", artist="A", album="X", track=1)),
    ]
    assert messages(untagged(albums)) == {"bare": "2 files · MP3"}
    assert messages(missing(albums)) == {
        "partly": "1 of 2 without an artist; 1 of 2 without an album;"
        " 1 of 2 without a track number",
        "titles": "no file has an artist; no file has an album; no file has a track number",
    }


def test_inconsistent() -> None:
    albums = [
        album("two", file("1.mp3", album="X", year=2001), file("2.mp3", album="Y", year=2001)),
        album(
            "one",
            file("1.mp3", album="X", albumartist="A"),
            file("2.mp3", album="X", albumartist="A"),
        ),
    ]
    assert messages(inconsistent(albums)) == {"two": "2 album names: “X”, “Y”"}


def test_tracks() -> None:
    albums = [
        album("gap", *(file(f"{n}.mp3", track=n, tracktotal=5) for n in (1, 2, 4))),
        album("shared", file("a.mp3", track=2), file("b.mp3", track=2), file("c.mp3")),
        album(
            "discs",
            file("a.mp3", track=1, disc=1),
            file("b.mp3", track=1, disc=2),
            file("c.mp3", track=3, disc=2),
        ),
        album("whole", file("a.mp3", track=1), file("b.mp3", track=2)),
        # Numbered straight through its discs, as beets does by default: complete.
        album(
            "straight",
            *(file(f"{n}.mp3", track=n, tracktotal=4, disc=1, disctotal=2) for n in (1, 2)),
            *(file(f"{n}.mp3", track=n, tracktotal=4, disc=2, disctotal=2) for n in (3, 4)),
        ),
        # ... with each disc's total, and one track gone from the first disc.
        album(
            "straight-gap",
            file("1.mp3", track=1, tracktotal=3, disc=1),
            file("3.mp3", track=3, tracktotal=3, disc=1),
            *(file(f"{n}.mp3", track=n, tracktotal=3, disc=2) for n in (4, 5, 6)),
        ),
        # Each disc from 1, the totals each disc's.
        album(
            "per-disc",
            *(file(f"a{n}.mp3", track=n, tracktotal=2, disc=1) for n in (1, 2)),
            *(file(f"b{n}.mp3", track=n, tracktotal=2, disc=2) for n in (1, 2)),
        ),
    ]
    assert messages(tracks(albums)) == {
        "gap": "tracks 3, 5 missing: the files say 5 tracks, 3 are here",
        "straight-gap": "track 2 missing on disc 1",
        "shared": "2 files share track 2; track 1 missing; 1 of 3 without a track number",
        "discs": "track 2 missing on disc 2",
    }


def test_a_number_that_can_be_none_is_named_and_not_counted_up_to() -> None:
    """A date, or the highest there is, as a track's number: every number up to it was listed,
    which took all the memory there was."""
    most = 4294967295
    albums = [
        album("one", file("1.mp3", track=1, tracktotal=most), file("2.mp3", track=most)),
        album("dated", *(file(f"{n}.mp3", track=20231100 + n, disctotal=most) for n in range(9))),
        album("discs", file("a.mp3", track=1, disc=1), file("b.mp3", track=1, disc=100)),
    ]
    found = tracks(albums)
    assert [f["message"] for f in found] == [
        f"2.mp3: its track number is {most}.",
        *(f"{n}.mp3: its track number is {20231100 + n}." for n in range(5)),
        "4 more files have such a number.",
        "b.mp3: its disc number is 100.",
        "2 files share track 1",
    ]
    assert [f.get("file") for f in found][:2] == ["2.mp3", "0.mp3"]


def test_what_a_file_was_read_without() -> None:
    odd = {**file("7.ogg", **FULL), "extra": {"unread": ["a picture", "a tag"]}}
    [found] = in_part([album("one", file("1.mp3"), odd)])
    assert (found["file"], found["message"]) == (
        "7.ogg",
        "7.ogg: a picture and a tag can’t be read",
    )


def test_a_missing_disc_is_named_and_each_disc_numbered_from_one() -> None:
    albums = [
        # The first disc of two, numbered straight through as beets did before rc.10: the
        # total is the album's (rc.9 findings).
        album(
            "first-of-two",
            *(file(f"{n}.mp3", track=n, tracktotal=8, disc=1, disctotal=2) for n in (1, 2, 3)),
        ),
        # ... and matched again, each disc from 1: the total is the disc's.
        album(
            "first-of-two-per-disc",
            *(file(f"{n}.mp3", track=n, tracktotal=3, disc=1, disctotal=2) for n in (1, 2, 3)),
        ),
        album(
            "two-of-four",
            *(file(f"a{n}.mp3", track=n, disc=1, disctotal=4) for n in (1, 2)),
            *(file(f"c{n}.mp3", track=n, disc=3, disctotal=4) for n in (1, 3)),
        ),
        # A disc total without disc numbers names no disc.
        album("no-disc-numbers", *(file(f"{n}.mp3", track=n, disctotal=2) for n in (1, 2))),
        # Straight through, the last two tracks of disc 2 gone: numbered on disc 2.
        album(
            "straight-end",
            *(file(f"a{n}.mp3", track=n, tracktotal=7, disc=1) for n in (1, 2, 3)),
            *(file(f"b{n}.mp3", track=n, tracktotal=7, disc=2) for n in (4, 5)),
        ),
        # ... one gone inside disc 2, and two sharing a number there.
        album(
            "straight-inside",
            *(file(f"a{n}.mp3", track=n, disc=1) for n in (1, 2)),
            *(file(f"b{n}.mp3", track=n, disc=2) for n in (3, 5, 5)),
        ),
        # ... one gone where the discs meet: the end of disc 1 or the start of disc 2, so
        # the files' own numbers.
        album(
            "straight-seam",
            *(file(f"a{n}.mp3", track=n, disc=1) for n in (1, 2)),
            *(file(f"b{n}.mp3", track=n, disc=2) for n in (4, 5)),
        ),
    ]
    assert messages(tracks(albums)) == {
        "first-of-two": "disc 2 missing: the files say 8 tracks, 3 are here",
        "first-of-two-per-disc": "disc 2 missing",
        "two-of-four": "discs 2, 4 missing; track 2 missing on disc 3",
        "straight-end": "tracks 3, 4 missing on disc 2: the files say 7 tracks, 5 are here",
        "straight-inside": "2 files share track 3 on disc 2; track 2 missing on disc 2",
        "straight-seam": "track 3 missing",
    }


def test_split_by_release_or_by_name_but_not_disc_folders() -> None:
    albums = [
        album("A", file("1.mp3", album="Same", albumartist="Band")),
        album("B", file("1.mp3", album="same ", albumartist="band")),
        album("R1", file("1.mp3", album="One", mb_albumid="r9")),
        album("R2", file("1.mp3", album="Two", mb_albumid="r9")),
        album("Box/CD 1", file("1.mp3", album="Box", albumartist="Band")),
        album("Box/CD 2", file("1.mp3", album="Box", albumartist="Band")),
        album("untagged", file("1.mp3")),
    ]
    assert messages(split(albums)) == {
        "A": "also in B",
        "B": "also in A",
        "R1": "also in R2",
        "R2": "also in R1",
    }


def test_copies_of_an_album_are_not_a_split_one() -> None:
    """Two copies the user kept were called split, with Put together beside them, which would
    have put every track there twice (the walk before rc.23)."""

    def tracks(*numbers: int, **more: Any) -> list[dict[str, Any]]:
        return [
            file(f"{n}.mp3", track=n, title=f"Song {n}", mb_trackid=f"rec-{n}", **more)
            for n in numbers
        ]

    one: dict[str, Any] = {"album": "One", "albumartist": "Band", "mb_albumid": "r1"}
    whole, copy = album("whole", *tracks(1, 2, 3, **one)), album("copy", *tracks(1, 2, **one))
    assert split([whole, copy]) == []
    # Without recordings, the titles say so; and a kept copy in capitals is one too.
    bare: dict[str, Any] = {"album": "Two", "albumartist": "Band"}
    assert (
        split(
            [
                album("a", file("1.mp3", track=1, title="Intro", **bare)),
                album("b", file("1.mp3", track=1, title="INTRO", **bare)),
            ]
        )
        == []
    )
    # Its first half here, its second there: split, and the copy of the whole isn't part of it.
    halves = [album("first", *tracks(1, 2, **one)), album("second", *tracks(3, 4, **one))]
    assert messages(split([*halves, album("all", *tracks(1, 2, 3, 4, **one))])) == {
        "first": "also in second",
        "second": "also in first",
    }
    # Two discs whose files don't say which: other recordings, or other lengths.
    discs = [
        album("x", file("1.mp3", track=1, title="Track 1", length=180.0, **bare)),
        album("y", file("1.mp3", track=1, title="Track 1", length=240.0, **bare)),
    ]
    assert messages(split(discs)) == {"x": "also in y", "y": "also in x"}


def test_unmatched_artwork_and_what_doesnt_play() -> None:
    albums = [
        album("matched", file("1.mp3", images=1, **FULL), cover="cover.jpg"),
        album("half", file("1.mp3", mb_albumid="r"), file("2.mp3", images=1), cover="folder.jpg"),
        album("none", file("1.mp3")),
        album("embedded", file("1.mp3", images=1)),
        album("folder", file("1.mp3"), cover="front.png"),
        album("broken", file("bad.mp3", error="HeaderNotFoundError: can't sync")),
        album(
            "short",
            {**file("1.mp3", images=1, **FULL), "wrong": {"kind": "short", "why": "Stops early."}},
            {**file("2.ogg", error="no tags"), "wrong": {"plays": True, "why": "It plays."}},
            cover="cover.jpg",
        ),
    ]
    assert messages(unmatched(albums)) == {
        "half": "1 of 2 files",
        "none": "none of its files",
        "embedded": "none of its files",
        "folder": "none of its files",
    }
    assert messages(artwork(albums)) == {
        "half": "in 1 of 2 files",
        "none": "no cover in any file or in the folder",
        "embedded": "in every file, none in the folder",
        "folder": "in the folder (front.png) but in no file",
    }
    assert unplayable(albums) == [
        {
            "album": "broken",
            "file": "bad.mp3",
            "message": "bad.mp3: HeaderNotFoundError: can't sync",
        },
        {"album": "short", "file": "1.mp3", "message": "1.mp3: Stops early."},
    ]
    assert [describe(a)["wrong"] for a in albums] == [0, 0, 0, 0, 0, 0, 1]


def test_tracks_shorter_than_on_their_release_and_two_formats() -> None:
    cut = file("1.mp3", length=140.0, mb_trackid="r1", album="X")
    fades = file("2.mp3", length=190.0, mb_trackid="r2", album="X")
    known = {**file("3.mp3", length=9.0, mb_trackid="r1", album="X"), "wrong": {"why": "Stops"}}
    one = {**album("cut", cut, fades, known), "lengths": {"r1": 364.0, "r2": 204.0}}
    assert messages(shorter([one, album("unknown", cut)])) == {
        "cut": "1.mp3: 2:20, 6:04 on its release"
    }
    other = {**file("4.flac", album="X"), "format": "flac"}
    several = {**file("5.flac", album="Y"), "format": "flac"}
    assert messages(formats([one, album("two", cut, fades, other), album("a", cut, several)])) == {
        "two": "2 files MP3 · 1 file FLAC"
    }


def test_the_report_names_albums_and_counts_the_tiles() -> None:
    albums = [
        album(
            "Galaxy Sleep", file("1.mp3", images=1, title="S", track=1, **FULL), cover="cover.jpg"
        ),
        album("loose", file("1.mp3"), file("2.mp3")),
    ]
    result = report("report", {"albums": albums}, None)  # type: ignore[arg-type]
    assert result["summary"] == {
        "albums": 2,
        "files": 3,
        "complete": 1,
        "matched": 1,
        "untagged": 1,
        "no_cover": 1,
        "split": 0,
    }
    assert [s["section"] for s in result["sections"]] == [
        "untagged",
        "missing",
        "inconsistent",
        "tracks",
        "split",
        "unmatched",
        "names",
        "artwork",
        "unreadable",
        "flaws",
        "parts",
        "shorter",
        "formats",
    ]
    named = {k: result["albums"]["loose"][k] for k in ("title", "artist", "files", "formats")}
    assert list(result["albums"]) == ["loose"]
    assert named == {"title": "loose", "artist": "", "files": 2, "formats": ["MP3"]}
    assert describe(albums[0])["title"] == "X"


def test_what_the_albums_page_shows_of_an_album() -> None:
    """Phase 12: year, genre, length, matched and covers, from readable files only."""
    album: dict[str, Any] = {
        "folder": "A",
        "cover": None,
        "files": [
            {
                "name": "1.mp3",
                "length": 61.4,
                "images": 1,
                "tags": {"album": "A", "year": 2001, "genre": "Folk", "mb_albumid": "x"},
            },
            {
                "name": "2.mp3",
                "length": 60.2,
                "images": 0,
                "tags": {"album": "A", "year": 2001, "mb_albumid": "x"},
            },
            {"name": "3.mp3", "length": None, "images": 0, "tags": {}, "error": "can't sync"},
        ],
    }
    shown = describe(album)
    assert {
        k: shown[k] for k in ("year", "genre", "seconds", "matched", "embedded", "unreadable")
    } == {
        "year": 2001,
        "genre": "Folk",
        "seconds": 122,
        "matched": True,
        "embedded": 1,
        "unreadable": 1,
    }
    album["files"][1]["tags"].pop("mb_albumid")
    assert describe(album)["matched"] is False


def test_a_failing_plugin_is_shown_and_others_still_run(tmp_path: Any) -> None:
    (tmp_path / "broken_check.py").write_text(
        "class Broken:\n    def __init__(self, settings):\n        raise RuntimeError('no luck')\n"
    )
    plugins = [
        {
            "id": "broken",
            "name": "Broken",
            "path": str(tmp_path),
            "entry": "broken_check:Broken",
            "settings": {},
        }
    ]
    result = report("report", {"albums": [album("a", file("1.mp3"))], "plugins": plugins}, None)  # type: ignore[arg-type]
    last = result["sections"][-1]
    assert (last["section"], last["error"], last["findings"]) == (
        "plugin:broken",
        "RuntimeError: no luck",
        [],
    )
    assert result["sections"][0]["findings"]


def test_what_the_librarys_filters_read_of_an_album() -> None:
    """Decision 0053: quality from the formats and the files' rate and depth; lyrics, tempo,
    key and moods counted only once every file has been read with them."""

    def flac(name: str, depth: int, **extra: Any) -> dict[str, Any]:
        facts = {"samplerate": 44100, "bitdepth": depth, "lyrics": "", "bpm": False}
        return {**file(name), "format": "flac", "extra": {**facts, **extra}}

    both = album("A", flac("1.flac", 16, lyrics="synced", bpm=True), flac("2.flac", 24))
    both["files"][0]["tags"] = {"artist": "B", "mb_albumartistid": "m"}
    shown = describe(both)
    assert shown["quality"] == "hi-res" and shown["read"] is True
    assert shown["lyrics"] == {"synced": 1, "plain": 0} and shown["bpm"] == 1
    assert shown["artists"] == ["B"] and shown["mbartist"] == "m"
    assert shown["albumartists"] == []
    # Credited to several album artists by most of its files (rc.19 findings, 0062).
    both["files"][0]["tags"]["albumartists"] = ["Tin Roof", "Kite Season"]
    both["files"][1]["tags"] = {"albumartists": ["Tin Roof", "Kite Season"]}
    assert describe(both)["albumartists"] == ["Tin Roof", "Kite Season"]
    both["files"][1]["extra"]["bitdepth"] = 16
    assert describe(both)["quality"] == "lossless"
    both["files"][1] = file("2.mp3")
    assert describe(both)["quality"] == "mixed" and describe(both)["read"] is False
    assert describe(album("B", file("1.mp3")))["quality"] == "lossy"


def test_an_artist_named_twice_is_credited_once() -> None:
    """Some programs add the album artist to what is there: the same one twice stopped the
    album's page, and counted it as shared between two."""
    echo = {**FULL, "albumartist": "Echo", "mb_albumartistid": "e"}
    twice = album("A", file("1.flac", **echo, albumartists=["Echo"] * 2, mbartists=["e", "e"]))
    assert credits(twice) == [("e", "Echo")]
    shown = describe(twice)
    assert (shown["albumartists"], shown["mbartists"]) == (["Echo"], ["e"])
    assert shown["credits"] == [("e", "Echo")]
    # Of two, the one named twice; two of one name are still two.
    three: dict[str, Any] = {"albumartists": ["Echo", "Rill", "Echo"], "mbartists": ["e", "r", "e"]}
    assert credits(album("B", file("1.flac", **echo, **three))) == [("e", "Echo"), ("r", "Rill")]
    alike = album("C", file("1.flac", **echo, albumartists=["Echo"] * 2, mbartists=["e", "x"]))
    assert credits(alike) == [("e", "Echo"), ("x", "Echo")]
    assert describe(alike)["albumartists"] == ["Echo", "Echo"]
    # Without MusicBrainz artists, by the name alone.
    bare = album("D", file("1.flac", albumartist="Echo", albumartists=["Echo", "echo", "Rill"]))
    assert describe(bare)["albumartists"] == ["Echo", "Rill"]
