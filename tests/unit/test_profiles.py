# SPDX-License-Identifier: GPL-3.0-or-later
"""How a library's ticked players combine into the form its artist tags take (Phase 7,
criterion 3), from the built-in profiles and Finding 006's checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from gexis_curator import plugins, profiles

FAMILIES = ("id3v24", "vorbis", "mp4", "ape", "asf")


@pytest.fixture(scope="module")
def every() -> dict[str, profiles.Profile]:
    found, refused = plugins.discover(Path("/nonexistent"), plugins.BUILTIN)
    assert refused == []
    return {p.id: p.profile for p in found if p.profile}


def ticked(every: dict[str, profiles.Profile], *ids: str) -> list[profiles.Profile]:
    return profiles.resolve([every[i] for i in ids], every)


def test_gexis_player_stands_with_lyrion(every: dict[str, profiles.Profile]) -> None:
    [one] = ticked(every, "gexis-player", "lyrion")
    assert one.id == "lyrion" and one.names == ("Gexis Player", "Lyrion")


def test_lyrion_and_jellyfin_agree_where_both_show_several_values(
    every: dict[str, profiles.Profile],
) -> None:
    players = ticked(every, "lyrion", "jellyfin")
    assert profiles.conflicts(players, ("id3v24", "vorbis", "ape")) == []
    assert profiles.decide(players, None, ("id3v24", "vorbis", "ape"))["artist"] == {
        "id3v24": "values",
        "vorbis": "values",
        "ape": "values",
    }
    # M4A: Lyrion reads only the first value, Jellyfin doesn't split '; '.
    # WMA: Jellyfin reads only the first value.
    assert profiles.conflicts(players, FAMILIES) == ["mp4", "asf"]


def test_favouring_lyrion_keeps_the_others_from_losing_an_artist(
    every: dict[str, profiles.Profile],
) -> None:
    players = ticked(every, "lyrion", "jellyfin")
    forms = profiles.decide(players, "lyrion", ("mp4", "asf"))
    # '; ' shows apart in Lyrion and as one name in Jellyfin, never only the first.
    assert forms["artist"] == forms["albumartist"] == {"mp4": "semicolon", "asf": "semicolon"}
    forms = profiles.decide(players, "jellyfin", ("mp4", "asf"))
    assert forms["artist"] == {"mp4": "values", "asf": "printed"}


def test_each_tag_is_decided_for_what_the_others_show(every: dict[str, profiles.Profile]) -> None:
    # Plex shows several ID3v2.4 track artists as one name, but only the first of several
    # album artists. Favouring Lyrion, which splits '; ', track artists stay values (Plex
    # shows them as one name either way) and album artists take '; ', so Plex loses none.
    forms = profiles.decide(ticked(every, "lyrion", "plex"), "lyrion", ("id3v24",))
    assert forms == {"artist": {"id3v24": "values"}, "albumartist": {"id3v24": "semicolon"}}


def test_one_player_alone_gets_its_best_form(every: dict[str, profiles.Profile]) -> None:
    assert profiles.decide(ticked(every, "lyrion"), None, ("mp4", "id3v23"))["artist"] == {
        "mp4": "semicolon",
        "id3v23": "semicolon",
    }
    assert profiles.decide(ticked(every, "jellyfin"), None, ("mp4", "id3v23"))["artist"] == {
        "mp4": "values",
        "id3v23": "printed",
    }


@pytest.mark.parametrize(
    ("form", "to"),
    [("values", ["A", "B"]), ("semicolon", "A; B"), ("printed", "A feat. B")],
)
def test_a_credit_is_shaped_by_its_family_s_form(form: str, to: object) -> None:
    credit = {
        "kind": "FLAC",
        "artist": {"printed": "A feat. B", "values": ["A", "B"]},
        "albumartist": {"printed": "A", "values": ["A"]},
        "now": {"artist": ["Old"], "albumartist": ["A"]},
    }
    forms = {"artist": {"vorbis": form}, "albumartist": {"vorbis": form}}
    assert profiles.shape(credit, forms, v23=False) == [
        {"field": "artist", "from": "Old", "to": to}
    ]


def test_a_file_already_in_the_form_needs_no_change() -> None:
    credit = {
        "kind": "MP3",
        "artist": {"printed": "A feat. B", "values": ["A", "B"]},
        "albumartist": {"printed": "A", "values": ["A"]},
        "now": {"artist": ["A", "B"], "albumartist": ["A"]},
    }
    values = {"artist": {"id3v24": "values"}, "albumartist": {"id3v24": "values"}}
    printed = {"artist": {"id3v24": "printed"}, "albumartist": {"id3v24": "printed"}}
    assert profiles.shape(credit, values, v23=False) == []
    assert profiles.shape(credit, printed, v23=False) == [
        {"field": "artist", "from": ["A", "B"], "to": "A feat. B"}
    ]


def test_the_families_a_library_carries() -> None:
    assert profiles.families_of(["flac", "mp3", "aac", "ogg"], v23=True) == [
        "id3v23",
        "vorbis",
        "mp4",
    ]


@pytest.mark.parametrize(
    ("block", "why"),
    [
        (None, "no profile"),
        ({"several_values": {}}, "needs several_values"),
        ({"several_values": {"id3v24": "maybe"}}, "each shows apart, joined or first"),
        ({"several_values": {"id3v24": "apart"}, "splits": ";"}, "splits must be a list"),
    ],
)
def test_a_profile_that_says_too_little_is_refused(block: object, why: str) -> None:
    with pytest.raises(profiles.Invalid, match=why):
        profiles.from_manifest("x", "X", block)
