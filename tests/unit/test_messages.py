# SPDX-License-Identifier: GPL-3.0-or-later
"""What a notification says (messages.py): what was done, to which albums, what needs the
user, and what failed."""

from typing import Any

from gexis_curator.messages import Facts, message, shown_albums

ALBUMS = ["Copper Hills", "Salt Flats", "Low Tide", "Night Ferry", "City of Glass"]
MUSIC = {"name": "Music", "counts": {"albums": 76}}
HAS = {"lyrics": {"synced": 7, "plain": 3}, "bpm": 9, "key": 9, "mood": 8}


def units(*states: tuple[str, str], **result: Any) -> list[dict[str, Any]]:
    return [
        {
            "subject": folder,
            "state": "failed" if state == "failed" else "done",
            "result": None if state == "failed" else {"state": state, **result},
        }
        for folder, state in states
    ]


def facts(**known: Any) -> Facts:
    return Facts(named={a: {"title": a, **HAS} for a in ALBUMS}, **known)


def said(
    kind: str, done: list[dict[str, Any]], known: Facts | None = None, **params: Any
) -> tuple[str, str]:
    job = {"kind": kind, "library": "1", "params": params}
    found = message(job, MUSIC, done, known or facts())
    assert found is not None and found["library"] == "Music" and found["picture"] is None
    return found["title"], found["body"]


def written(what: str, *folders: str) -> list[dict[str, Any]]:
    return units(*((f, "applied") for f in folders), what=what)


def test_an_apply_says_what_was_written_and_to_which_albums() -> None:
    assert said("apply", written("lyrics", *ALBUMS[:3])) == (
        "Lyrics written · Music",
        "Copper Hills, Salt Flats and Low Tide: 30 tracks now have lyrics, 21 of them synced.",
    )
    assert said("apply", written("sound", *ALBUMS)) == (
        "Sound analysis written · Music",
        "5 albums now have tempo, key and moods: Copper Hills, Salt Flats, Low Tide and 2 more.",
    )
    assert said("apply", written("rename", "Copper Hills")) == (
        "Album renamed · Music",
        "Copper Hills has its new names.",
    )
    # The sure releases of a match, whose results say rename as their files move too.
    assert said("apply", written("rename", *ALBUMS[:2]), after=3) == (
        "Releases written · Music",
        "Copper Hills and Salt Flats now have their releases’ tags.",
    )
    assert said("apply", written("something new", "Low Tide"))[0] == "Changes written · Music"


def test_an_action_says_what_it_found_nothing_for_apart_from_what_failed() -> None:
    """Covers found and written in one go (0107): an album no source has a cover for isn't one
    that couldn't be written."""
    none = [
        {"subject": f, "state": "done", "result": {"state": state}}
        for f, state in (("Low Tide", "nothing"), ("Blue Hour", "already named"))
    ]
    title, body = said("apply", [*written("covers", "Copper Hills"), *none])
    assert title == "Cover written · Music"
    assert body.endswith("Nothing to write for 2 albums.") and "couldn’t" not in body
    failed = {"subject": "Salt Flats", "state": "failed", "result": None, "error": "x"}
    title, body = said("apply", [*none, failed])
    assert title == "Nothing written · Music"
    assert "Nothing to write for 2 albums. 1 album couldn’t be written: Salt Flats." in body


def test_only_values_every_album_has_are_named() -> None:
    known = Facts(
        named={
            "Copper Hills": {"title": "Copper Hills", **HAS, "mood": 0},
            "Salt Flats": {"title": "Salt Flats", **HAS},
            "Low Tide": {"title": "Low Tide", "lyrics": {"synced": 0, "plain": 1}},
        }
    )
    assert said("apply", written("sound", *ALBUMS[:2]), known)[1] == (
        "2 albums now have tempo and key: Copper Hills and Salt Flats."
    )
    assert said("apply", written("sound", *ALBUMS[:3]), known)[1] == (
        "Copper Hills, Salt Flats and Low Tide: the values found are in the files."
    )
    assert said("apply", written("lyrics", "Low Tide"), known)[1] == (
        "Low Tide: 1 track now has lyrics, not synced."
    )


def test_several_kinds_in_one_apply_are_each_said() -> None:
    mixed = [*written("lyrics", "Copper Hills"), *written("sound", *ALBUMS[1:3])]
    assert said("apply", mixed) == (
        "Lyrics and sound analysis written · Music",
        "Copper Hills: 10 tracks now have lyrics, 7 of them synced. "
        "2 albums now have tempo, key and moods: Salt Flats and Low Tide.",
    )


def test_what_failed_is_in_the_title_and_the_body() -> None:
    some = [
        *written("lyrics", "Copper Hills"),
        *units(("Salt Flats", "not applied"), ("Low Tide", "failed")),
    ]
    assert said("apply", some) == (
        "Lyrics written, 2 failed · Music",
        "Copper Hills: 10 tracks now have lyrics, 7 of them synced. 2 albums couldn’t be "
        "written: Salt Flats and Low Tide. Open the curator to see why.",
    )
    assert said("apply", units(("Salt Flats", "not applied"))) == (
        "Nothing written · Music",
        "1 album couldn’t be written: Salt Flats. Open the curator to see why.",
    )
    known = facts(whats={a: ["sound"] for a in ALBUMS})
    undone = units(("Copper Hills", "undone"), ("Salt Flats", "partly undone"))
    assert said("undo", [*undone, *units(("Low Tide", "failed"))], known) == (
        "Sound analysis undone, 1 only partly, 1 failed · Music",
        "Copper Hills is as it was before. 1 is only partly back: Salt Flats. "
        "1 album couldn’t be put back: Low Tide. Open the curator to see why.",
    )


def test_what_went_with_an_undo_is_told_also_where_the_album_stayed() -> None:
    known = facts(whats={a: ["copy"] for a in ALBUMS})
    gone = units(("Copper Hills", "undone"), also=[{"job": 3}, {"job": 2}])
    title, body = said("undo", gone, known)
    assert title == "Copies removed · Music" and body.endswith(
        "What was done to 1 album later was undone too."
    )
    stayed = units(("Salt Flats", "not undone"), also=[{"job": 3}])
    assert said("undo", stayed, known) == (
        "Later changes undone · Music",
        "1 album couldn’t be put back: Salt Flats. Open the curator to see why. "
        "What was done to 1 album later was undone too.",
    )


def test_two_actions_finds_written_together_are_both_named() -> None:
    """An album that waited with what Sound and Lyrics found is written once (0086)."""
    both = units(("Copper Hills", "applied"), what="sound", wrote=["sound", "lyrics"])
    title, body = said("apply", both)
    assert title == "Lyrics and sound analysis written · Music"
    assert body.startswith("Copper Hills now has ") and "10 tracks now have lyrics" in body
    known = facts(whats={"Copper Hills": ["sound", "lyrics"]})
    assert said("undo", units(("Copper Hills", "undone")), known) == (
        "Lyrics and sound analysis undone · Music",
        "Copper Hills is as it was before.",
    )


def test_a_match_says_what_waits_for_the_user() -> None:
    found = units(
        ("Copper Hills", "sure"),
        ("Salt Flats", "sure"),
        ("Low Tide", "review"),
        ("Night Ferry", "review"),
        ("City of Glass", "failed"),
    )
    assert said("match", found, facts(unmatched=frozenset({"Night Ferry"}))) == (
        "Identified 3 folders, 1 failed · Music",
        "2 have a match and wait for Use. 1 waits for you to pick a release: Low Tide. "
        "1 has no match: Night Ferry. 1 got no answer: City of Glass. It is tried again "
        "next time.",
    )
    assert said("match", units(("Copper Hills", "sure")), apply=True) == (
        "Identified 1 folder · Music",
        "1 has a match and is being written.",
    )
    assert said("match", units(("Copper Hills", "empty"), ("Salt Flats", "up to date"))) == (
        "Identified 1 folder · Music",
        "1 has no match: Copper Hills. 1 already has its release’s tags.",
    )
    assert said("match", []) == (
        "Nothing identified · Music",
        "There was no folder to look up.",
    )


def test_a_check_says_what_it_read_and_what_the_report_lists() -> None:
    done = units(("report", "None"), findings=12, sections=8)
    assert said("report", done)[1] == "76 albums checked. The health report lists 12 findings."
    sections = [("No tags", 0), ("No year", 3), ("No cover", 8), ("Split", 1), ("Mixed", 2)]
    assert said("report", done, facts(read=ALBUMS, sections=sections)) == (
        "Library checked · Music",
        "76 albums checked; files were read in 5: Copper Hills, Salt Flats, Low Tide and 2 "
        "more. The health report lists 14 findings: No cover (8), No year (3), Mixed (2) and "
        "1 more.",
    )
    assert said("report", done, facts(sections=[]))[1] == (
        "76 albums checked. The health report lists nothing."
    )
    # A report that failed isn't one that found nothing.
    assert said("report", units(("report", "failed"))) == (
        "Library check failed · Music",
        "76 albums checked. The health report couldn’t be written. Open the curator to see why.",
    )
    wrong = facts(unread=["Salt Flats"], sections=[], broken=["Its own check"])
    assert said("report", done, wrong) == (
        "Library checked, 2 failed · Music",
        "76 albums checked. 1 album couldn’t be read: Salt Flats. The health report lists "
        "nothing. 1 check of the report failed: Its own check.",
    )


def test_an_unknown_or_very_long_name() -> None:
    assert said("apply", written("edit", "a/Some Folder"), Facts())[1] == (
        "Some Folder has your edits."
    )
    known = Facts(named={"a": {"title": "Very\n long " * 40}, "": {}})
    body = said("apply", written("edit", "a", ""), known)[1]
    assert body.startswith("Very long Very long") and "\n" not in body
    assert body.endswith("… and the top folder have your edits.") and len(body) < 100


def test_jobs_nobody_is_told_about() -> None:
    assert message({"kind": "scan", "library": "1"}, MUSIC, []) is None
    assert message({"kind": "apply", "library": "1:you"}, MUSIC, []) is None


def test_the_picture_shows_the_albums_the_body_is_about() -> None:
    found = units(
        ("Copper Hills", "sure"), ("Low Tide", "review"), ("Night Ferry", "review"), ("X", "failed")
    )
    known = facts(unmatched=frozenset({"Night Ferry"}))
    assert shown_albums({"kind": "match"}, found, known) == ["Low Tide", "Copper Hills"]
    some = [*written("lyrics", "Copper Hills"), *units(("Salt Flats", "not applied"))]
    assert shown_albums({"kind": "apply"}, some, known) == ["Copper Hills"]
    assert shown_albums({"kind": "report"}, [], facts(read=["Low Tide"])) == ["Low Tide"]
