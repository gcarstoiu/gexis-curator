# SPDX-License-Identifier: GPL-3.0-or-later
"""What each job is called (rc.21 findings)."""

import pytest

from gexis_curator import job_names, jobs

# Units outside any job: a job that isn't there has no name.
OUTSIDE = {"notify", "listing", "find", "editions", "versions", "heard", "unread"}
OUTSIDE |= {"songs", "song", "song-tags"}
REFRESH = {"group": "g", "mine": False}


@pytest.mark.parametrize("kind", sorted(set(jobs.KINDS) - OUTSIDE))
def test_every_kind_of_job_has_a_name_of_its_own(kind: str) -> None:
    """A kind added later without one would show as work on some albums."""
    for params in ({}, {"held": True}, {"now": True}, {"action": "remove"}):
        name = job_names.named(kind, params, 2)
        said = job_names.said(name)
        assert not said.startswith("work on"), said
        assert kind in ("edit", "undo", "health") or kind not in said.split(" ")[0], said
        assert "appl" not in said and "{" not in said


@pytest.mark.parametrize(
    ("kind", "params", "total", "said"),
    [
        ("apply", {"what": ["lyrics"]}, 3, "Write lyrics to 3 albums"),
        ("health", {}, 1, "Health check of 1 album"),
        ("apply", {"what": ["sound"]}, 1, "Write sound analysis to 1 album"),
        # One job can write what several actions found, named in one order whatever the albums'.
        (
            "apply",
            {"what": ["sound", "lyrics"]},
            13,
            "Write lyrics and sound analysis to 13 albums",
        ),
        (
            "apply",
            {"what": ["rename", "covers", "lyrics"]},
            2,
            "Write new names, covers and lyrics to 2 albums",
        ),
        ("apply", {"what": ["rename"]}, 16, "Rename 16 albums"),
        ("apply", {"what": ["clean"]}, 5, "Clean up 5 albums"),
        ("apply", {"what": ["identify"]}, 1200, "Write release tags to 1,200 albums"),
        (
            "apply",
            {"what": ["identify"], "moves": True},
            2,
            "Tag and move 2 albums into the library",
        ),
        ("apply", {"cover_only": "/x"}, 1, "Write a cover to 1 album"),
        ("apply", {}, 4, "Write changes to 4 albums"),
        ("apply", {"find": "tags"}, 3, "Look up release tags for 3 albums"),
        ("apply", {"find": "covers", "refresh": REFRESH}, 3, "Refresh covers of 3 albums"),
        ("apply", {"find": "tags", "refresh": REFRESH}, 1, "Refresh release tags of 1 album"),
        ("apply", {"find": "lyrics", "refresh": REFRESH}, 2, "Refresh lyrics of 2 albums"),
        ("apply", {"find": "sound", "refresh": REFRESH}, 2, "Refresh sound analysis of 2 albums"),
        (
            "artists",
            {"refresh": {**REFRESH, "topics": ["picture", "background", "bio"]}},
            3,
            "Refresh pictures and biographies of 3 artists",
        ),
        (
            "artists",
            {"refresh": {**REFRESH, "topics": ["bio"]}},
            1,
            "Refresh biographies of 1 artist",
        ),
        ("undo", {"what": ["tags"]}, 2, "Undo release tags in 2 albums"),
        ("undo", {"what": ["lyrics"]}, 2, "Undo lyrics in 2 albums"),
        ("undo", {"what": ["rename"]}, 1, "Undo new names in 1 album"),
        # One album of a job's several; a whole job's albums, not its folders.
        ("undo", {"what": ["copy"], "album": {"folder": "x"}}, 1, "Remove the copy of 1 album"),
        ("undo", {"what": ["copy"], "groups": 3}, 1, "Remove the copies of 3 albums"),
        ("undo", {"what": ["sort"], "album": {"folder": "x"}}, 1, "Put back songs of 1 album"),
        ("undo", {"what": ["sort"], "groups": 2}, 1, "Put back songs of 2 albums"),
        ("undo", {"what": ["sort"]}, 2, "Put back songs of 2 folders"),
        ("scan", {}, 17, "Check 17 folders"),
        ("scan", {}, 0, "Check the library"),
        ("scan", {"load": True}, 212, "Load 212 folders"),
        ("report", {}, 1, "Write the health report"),
        ("match", {}, 2, "Identify 2 folders"),
        ("lyrics", {}, 13, "Look up lyrics for 13 albums"),
        ("sound", {}, 16, "Analyse the sound of 16 albums"),
        ("edit", {"rename": True}, 16, "Work out new names for 16 albums"),
        ("artist-files", {"action": "write"}, 1, "Write pictures and biographies for 1 artist"),
        ("artist-files", {"action": "remove"}, 1, "Put back the files of 1 artist"),
        ("apply", {"find": "lyrics", "refresh": {"group": "g"}}, 3, "Refresh lyrics of 3 albums"),
        (
            "apply",
            {"find": "sound", "refresh": {"group": "g"}},
            3,
            "Refresh sound analysis of 3 albums",
        ),
        (
            "apply",
            {"find": "tags", "refresh": {"group": "g"}},
            1,
            "Refresh release tags of 1 album",
        ),
        (
            "artists",
            {"refresh": {"group": "g"}},
            2,
            "Refresh pictures and biographies of 2 artists",
        ),
        (
            "artists",
            {"refresh": {"group": "g", "topics": ["picture", "background", "bio"]}},
            3,
            "Refresh pictures and biographies of 3 artists",
        ),
        (
            "artists",
            {"refresh": {"group": "g", "topics": ["picture", "background"]}},
            1,
            "Refresh pictures of 1 artist",
        ),
        (
            "artists",
            {"refresh": {"group": "g", "topics": ["bio"]}},
            2,
            "Refresh biographies of 2 artists",
        ),
        (
            "artists",
            {"refresh": {"group": "g", "topics": ["background"]}},
            2,
            "Refresh backgrounds of 2 artists",
        ),
        (
            "artist-files",
            {"action": "undo", "topics": ["bio"]},
            1,
            "Undo biographies of 1 artist",
        ),
        ("models", {}, 4, "Download the mood and style models"),
        ("apply", {"what": ["rename"], "moves": True}, 2, "Move 2 albums into the library"),
        ("apply", {"what": ["rename"]}, 2, "Rename 2 albums"),
        ("delete-copies", {}, 1, "Delete 1 folder from disk"),
        ("delete-copies", {}, 3, "Delete 3 folders from disk"),
    ],
)
def test_a_job_says_the_act_on_what_and_how_many(
    kind: str, params: dict[str, object], total: int, said: str
) -> None:
    name = job_names.named(kind, params, total)
    assert f"{name['act']} {name['what']}" == said
    assert job_names.said(name) == said[0].lower() + said[1:]


@pytest.mark.parametrize(
    ("kind", "params", "brief"),
    [
        ("apply", {"what": ["lyrics"]}, "write lyrics"),
        ("apply", {"what": ["rename"]}, "rename"),
        ("sound", {}, "analyse the sound"),
        ("lyrics", {}, "look up lyrics"),
        ("undo", {"what": ["sound"]}, "undo sound analysis"),
        ("report", {}, "write the health report"),
        ("artist-files", {"action": "remove"}, "put back the files"),
        ("match", {}, "identify"),
        ("apply", {"find": "covers", "refresh": REFRESH}, "refresh covers"),
    ],
)
def test_an_entry_about_one_album_names_the_act_alone(
    kind: str, params: dict[str, object], brief: str
) -> None:
    assert job_names.brief(job_names.named(kind, params, 3)) == brief


def test_an_album_moved_into_another_library_is_called_a_move_in_its_changes() -> None:
    from gexis_curator.apply import _moved

    assert _moved("move", ["rename"]) == ["move"]
    assert _moved("move", ["tags", "rename", "covers"]) == ["move", "tags", "covers"]
    assert _moved("move", ["sort"]) == ["sort"]
    assert _moved("inplace", ["rename"]) == ["rename"]
    assert _moved("copy", ["rename"]) == ["rename"]


def test_an_edit_is_called_edit_and_one_album_by_its_title() -> None:
    name = job_names.named("apply", {"what": ["edit"]}, 1)
    assert name == {"act": "Edit", "what": "1 album"}
    assert job_names.of_one(name, "Harbour Lights") == {"act": "Edit", "what": "Harbour Lights"}
    moved = job_names.named("apply", {"place": "move", "what": ["move"]}, 1)
    assert job_names.of_one(moved, "Corner Shop") == {
        "act": "Move",
        "what": "Corner Shop into the library",
    }
    cover = job_names.named("apply", {"cover_only": True}, 1)
    assert job_names.of_one(cover, "Kite Season") == {
        "act": "Write a cover to",
        "what": "Kite Season",
    }
    artist = job_names.named("artists", {}, 1)
    assert job_names.of_one(artist, "Marram")["what"] == "Marram"
    # Other counts stay as they are.
    assert (
        job_names.of_one(job_names.named("apply", {"what": ["clean"]}, 3), "X")["what"]
        == "3 albums"
    )
    assert job_names.of_one(job_names.named("scan", {}, 1), "X")["what"] == "1 folder"
