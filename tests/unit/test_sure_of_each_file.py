# SPDX-License-Identifier: GPL-3.0-or-later
"""When an album is sure of its release though one of its files, or one of its names, is not
what the release has: a file that is another recording, an album of several artists, and a
track hidden before the first. With beets' own measures, and no service asked."""

import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from beets import config
from beets.autotag import match as beets_match
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.library import Item
from mediafile import MediaFile

from gexis_curator import applying, matching, several
from gexis_curator.finding import by_hand

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
WORDS = re.findall(
    r"\w+",
    "Amber Birch Cedar Dune Ember Fern Grove Harbour Iris Juniper Kestrel Lantern Meadow North"
    " Ocean Pebble Quarry River Stone Tide Umber Valley Willow Yarrow",
)


@pytest.fixture(autouse=True)
def beets_weighs() -> None:
    config.read(user=False, defaults=True)
    config["per_disc_numbering"] = True
    config["musicbrainz"]["data_source_mismatch_penalty"] = 0
    matching._weigh_fingerprints()


def release(titles: list[str], artist: str = "Marram", rid: str = "r1", **info: Any) -> Any:
    tracks = [
        TrackInfo(
            title=title,
            track_id=f"{rid}-rec-{n}",
            release_track_id=f"{rid}-track-{n}",
            index=n,
            medium=1,
            medium_index=n,
            length=200.0 + 3 * n,
            artist=artist,
        )
        for n, title in enumerate(titles, 1)
    ]
    about: dict[str, Any] = {"album": "Low Lanterns", "year": 2008, "mediums": 1, **info}
    return AlbumInfo(tracks=tracks, album_id=rid, artist=artist, **about)


def files(titles: list[str], artist: str = "Marram", **tags: Any) -> list[Any]:
    return [
        Item(
            path=f"/none/{n:02d}.flac".encode(),
            title=title,
            track=n,
            length=200.0 + 3 * n,
            artist=artist,
            albumartist=artist,
            album="Low Lanterns",
            year=2008,
            disc=1,
            disctotal=1,
            **tags,
        )
        for n, title in enumerate(titles, 1)
    ]


def set_against(items: list[Any], info: Any, heard: dict[str, Any] | None = None) -> Any:
    folder = matching._Folder(items, heard or {})
    found: dict[Any, Any] = {}
    with matching._hearing(folder.recordings, folder.items):
        beets_match._add_candidate(folder.source, found, info)
    return next(iter(found.values()))


def shown(items: list[Any], info: Any, heard: dict[str, Any] | None = None) -> dict[str, Any]:
    return matching.describe(set_against(items, info, heard), heard or {})


# A file that is another recording ---------------------------------------------------------


def with_a_memo(**memo: Any) -> list[Any]:
    """24 tracks, and a voice memo in place of the 18th."""
    items = files(WORDS)
    items[17] = Item(path=b"/none/memo.flac", length=45.0, **memo)
    return items


def test_a_voice_memo_on_a_track_keeps_an_album_from_being_sure() -> None:
    found = shown(with_a_memo(), release(WORDS))
    # It hardly moves the distance of 24 tracks, which alone decided before.
    assert found["distance"] <= 0.04 and found["odd"] == ["memo.flac"]
    assert not matching.sure(found, 0.04)
    whole = shown(files(WORDS), release(WORDS))
    assert whole["odd"] == [] and matching.sure(whole, 0.04)


def test_a_song_as_long_by_the_same_artist_is_told_by_its_title() -> None:
    items = files([*WORDS[:17], "Something Else Entirely", *WORDS[18:]])
    found = shown(items, release(WORDS))
    assert found["distance"] <= 0.04 and found["odd"] == ["18.flac"]
    assert not matching.sure(found, 0.04)


def test_its_sound_or_its_own_id_says_that_it_is_the_track_all_the_same() -> None:
    items = files([*WORDS[:17], "Something Else Entirely", *WORDS[18:]])
    heard = {"18.flac": ["r1-rec-18"]}
    assert matching.sure(shown(items, release(WORDS), heard), 0.04)
    # A title the user wrote, in a file that names the recording.
    items[17]["mb_trackid"] = "r1-rec-18"
    assert shown(items, release(WORDS))["odd"] == []


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        ("River Song (Remastered 2009)", "River Song"),
        ("river song", "River Song"),
        ("The River Song Pt. 2", "River Song, Part Two"),
        ("Rivr Sogn", "River Song"),
        ("Marram - River Song", "River Song"),
        ("I. Allegro", "Concerto no. 1 in E major: I. Allegro"),
        # Nothing said by one of the two: as long as each other, it can be it.
        ("Untitled", "River Song"),
        ("Track 18", "River Song"),
        ("A Hidden Song", "[untitled]"),
    ],
)
def test_a_title_written_differently_is_the_same_recording(ours: str, theirs: str) -> None:
    items = files([*WORDS[:17], ours, *WORDS[18:]])
    assert shown(items, release([*WORDS[:17], theirs, *WORDS[18:]]))["odd"] == []


def test_a_file_that_says_nothing_is_judged_by_its_length() -> None:
    items = files(WORDS)
    items[17] = Item(path=b"/none/18.flac", length=45.0)
    assert shown(items, release(WORDS))["odd"] == ["18.flac"]
    items[17] = Item(path=b"/none/18.flac", length=250.0)
    assert shown(items, release(WORDS))["odd"] == []


def test_an_edition_with_the_song_comes_before_a_nearer_one_without(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = [*WORDS[:17], "Something Else Entirely", *WORDS[18:]]
    items = files(other)
    near = release(WORDS, rid="near")
    # With the song, and one more the folder lacks.
    right = release([*other, "Zenith"], rid="right")
    folder = matching._Folder(items, {})
    gives = [set_against(items, near), set_against(items, right)]
    assert [round(float(m.distance), 4) <= 0.04 for m in gives] == [True, True]
    assert float(gives[0].distance) < float(gives[1].distance)
    monkeypatch.setattr(folder, "found", lambda first, release=None: gives[:1] if first else [])
    monkeypatch.setattr(matching, "_wider", lambda *_: gives[1:])
    found = matching._looked_for(folder, {}, 0.04)
    assert [m.info.album_id for m in found] == ["right", "near"]


def test_a_release_the_user_picked_keeps_its_changes_sure_or_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Matched again with a track found in another folder, a pick lost what it was to write."""
    items = files(["Ambr x", "Birch zz", "Cedar"])
    monkeypatch.setattr(matching, "setup", lambda *_: None)
    monkeypatch.setattr(matching, "_items", lambda *_: items)
    near = set_against(items, release(["Amber", "Birch", "Cedar", "Dune"]))
    monkeypatch.setattr(matching._Folder, "found", lambda *_: [near])
    given = {"root": "/none", "user_agent": "t", "threshold": 0.04, "template": "%title%"}
    slots: Any = None
    found = matching.match_album("In", {**given, "release": "r1"}, slots)
    assert found["state"] == "review" and "chosen" not in found
    found = matching.match_album("In", {**given, "release": "r1", "picked": True}, slots)
    assert found["chosen"]["release"] == "r1" and len(found["chosen"]["changes"]) == 3


# An album of several artists --------------------------------------------------------------

DUO = ["Marram", "The Oriole Quartet"]


@pytest.mark.parametrize("printed", ["Marram & The Oriole Quartet", "Marram / The Oriole Quartet"])
def test_an_album_of_two_artists_written_apart_is_as_right_as_printed(printed: str) -> None:
    info = release(WORDS[:6], printed, artists=DUO, artists_ids=["a", "b"])
    apart = files(WORDS[:6], DUO[0], albumartists=DUO, artists=DUO)
    assert shown(files(WORDS[:6], printed), info)["distance"] == 0.0
    assert shown(apart, info)["distance"] == 0.0
    # Known by their IDs, though one has another name there.
    renamed = release(WORDS[:6], printed, artists=["Marram", "Oriole"], artists_ids=["a", "b"])
    apart = files(WORDS[:6], DUO[0], albumartists=DUO, mb_albumartistids=["b", "a"])
    assert shown(apart, renamed)["distance"] == 0.0


def test_other_artists_than_the_release_s_still_count() -> None:
    info = release(WORDS[:6], "Marram & Somebody Else", artists=["Marram", "Somebody Else"])
    apart = files(WORDS[:6], DUO[0], albumartists=DUO)
    assert shown(apart, info)["distance"] > 0.04
    # And one artist's album isn't further off for a second its files name.
    alone = release(WORDS[:6], "Marram", artists=["Marram"])
    assert shown(apart, alone)["distance"] == 0.0


def test_a_track_of_two_artists_on_a_compilation() -> None:
    info = release(WORDS[:6], va=True)
    for track in info.tracks:
        track.artist, track.artists = " & ".join(DUO), DUO
    items = files(WORDS[:6], DUO[0], artists=DUO)
    assert shown(items, info)["distance"] == 0.0
    assert {i.artist for i in items} == {DUO[0]}


def test_two_artists_another_program_wrote_in_one_tag(tmp_path: Path) -> None:
    items = files(WORDS[:3], DUO[0])
    for n, item in enumerate(items, 1):
        path = tmp_path / f"{n:02d}.flac"
        shutil.copyfile(SILENCE / "silence.flac", path)
        several.write(path, {"albumartist": DUO}, False)
        item["path"] = str(path).encode()
    info = release(WORDS[:3], " & ".join(DUO), artists=DUO)
    assert shown(items, info)["distance"] == 0.0


# A track hidden before the first ----------------------------------------------------------


def with_a_hidden_track() -> Any:
    info = release(WORDS[:3])
    for track in info.tracks:
        track.index += 1
    hidden: dict[str, Any] = {"index": 1, "medium": 1, "medium_index": 0, "length": 90.0}
    info.tracks.insert(0, TrackInfo(title="Hidden", track_id="r1-rec-0", artist="Marram", **hidden))
    return info


def test_a_hidden_track_is_number_0_and_the_first_is_still_1() -> None:
    found = shown(files(WORDS[:3]), with_a_hidden_track())
    assert [(f["track"], f["title"]) for f in found["files"]] == [
        (1, "Amber"),
        (2, "Birch"),
        (3, "Cedar"),
    ]
    assert [(t["track"], t["title"]) for t in found["missing"]] == [(0, "Hidden")]


def test_a_file_is_put_on_the_hidden_track_or_on_the_first() -> None:
    pairs = by_hand({"pairs": {"01.flac": [1, 0], "02.flac": [1, 1], "03.flac": [1, 2]}})
    assert isinstance(pairs, dict)
    items = files(WORDS[:3])
    match = set_against(items, with_a_hidden_track())
    with matching._hearing({}, items):
        matching._paired(match, pairs["pairs"], matching._Folder(items, {}).source)
    on = {matching._name(i): t.title for i, t in match.mapping.items()}
    assert on == {"01.flac": "Hidden", "02.flac": "Amber", "03.flac": "Birch"}


@pytest.mark.parametrize("source", ["silence.flac", "silence.mp3", "silence.m4a", "silence.ape"])
@pytest.mark.parametrize("had", [None, 1])
def test_the_hidden_track_s_number_is_written_and_then_settled(
    tmp_path: Path, source: str, had: int | None
) -> None:
    path = tmp_path / source
    shutil.copyfile(SILENCE / source, path)
    media = MediaFile(str(path))
    media.title, media.artist = "Hidden", "Marram"
    if had:
        media.track = had
    media.save()

    def tags() -> dict[str, Any]:
        info = with_a_hidden_track()
        match = set_against([Item.from_path(str(path))], info)
        match.mapping = dict.fromkeys(match.mapping, info.tracks[0])
        [change] = matching.changes(match, "%artist%/%album%/%track% %title%", "In")
        return {t["field"]: t for t in change["tags"]}

    first = tags()
    zero = MediaFile(str(path)).mgfile  # an MP4 file has no 0: it is the same as none
    if type(zero).__name__ == "MP4" and had is None:
        assert "track" not in first
    else:
        assert first["track"] == {"field": "track", "from": had, "to": 0}
    plan = [{"source": path, "dest": path, "tags": list(first.values()), "drop": []}]
    applying._check(plan, False)
    applying._edit(list(first.values()), None, False)(path)
    assert not MediaFile(str(path)).track
    assert "track" not in tags()
