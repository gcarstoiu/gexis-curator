# SPDX-License-Identifier: GPL-3.0-or-later
"""Covers for several albums (decision 0079): an edit that finds each album's front cover by
the release its files name, which then waits in the preview."""

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import editing
from gexis_curator.proposals import TEMPLATE

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
# An edit asks no service through the slot socket.
NO_SLOTS: Any = None


def album(root: Path) -> None:
    (root / "A").mkdir()
    shutil.copyfile(AUDIO / "silence.mp3", root / "A" / "01.mp3")


def params(root: Path, **more: Any) -> dict[str, Any]:
    return {"root": str(root), "album": {}, "tracks": {}, "find_cover": True} | more


def test_a_cover_found_waits_with_the_album(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    album(tmp_path)
    asked: list[dict[str, Any]] = []

    def found(candidate: dict[str, Any], given: dict[str, Any]) -> dict[str, str]:
        asked.append({"candidate": candidate, "order": given["cover_order"]})
        return {"source": "caa", "url": "https://coverartarchive.org/x.jpg", "thumbnail": ""}

    monkeypatch.setattr(editing, "choose_cover", found)
    wanted = {"source": "MusicBrainz", "release": "rel-1", "release_group": "group-1"}
    result = editing.edit_album(
        "A", params(tmp_path, cover_for=[wanted], cover_order=["caa"]), NO_SLOTS
    )
    assert result["state"] == "edited", result
    assert result["cover_found"]["url"] == "https://coverartarchive.org/x.jpg"
    # Every file carries it when applied: each has its change, with no tag changed.
    assert [(c["file"], c["tags"], c["path"]) for c in result["changes"]] == [("01.mp3", [], None)]
    assert asked == [{"candidate": wanted, "order": ["caa"]}]


def test_no_release_named_no_cover_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    album(tmp_path)
    monkeypatch.setattr(editing, "choose_cover", lambda *_: None)
    result = editing.edit_album("A", params(tmp_path, cover_for=[]), NO_SLOTS)
    assert result == {
        "state": "refused",
        "reason": "Its files name no MusicBrainz release, which covers are found by.",
        "code": "none",
    }
    wanted = {"source": "MusicBrainz", "release": "rel-1", "release_group": None}
    result = editing.edit_album("A", params(tmp_path, cover_for=[wanted]), NO_SLOTS)
    assert result["reason"] == "None of your cover sources has one for its release."


def test_each_album_of_a_folder_that_lacks_a_cover_is_looked_for() -> None:
    def file(name: str, release: str, group: str | None, images: int = 0) -> dict[str, Any]:
        return {"name": name, "tags": tagged(release, group), "images": images, "error": None}

    def tagged(release: str, group: str | None) -> dict[str, Any]:
        named = {"mb_albumid": release, "album": release.split()[0], "albumartist": "Band"}
        return named | ({"mb_releasegroupid": group} if group else {})

    class Service:
        libraries: Any = None

        def __init__(self, files: list[dict[str, Any]]) -> None:
            self.libraries = self
            self.files = files

        def album(self, _library: int, _folder: str) -> dict[str, Any]:
            return {"files": self.files}

        def cover_sources(self, _library: int) -> dict[str, Any]:
            return {}

    def asked(
        *files: dict[str, Any], parts: Sequence[dict[str, Any]] = ()
    ) -> list[tuple[str, list[str] | None]]:
        service: Any = Service(list(files))
        rest: dict[str, Any] = {"strays": [], "parts": parts, "left": []}
        found = editing._cover_search(service, {"id": 1}, "In", TEMPLATE, rest)
        wanted = found["cover_for"]
        return [(w["release"], w.get("files")) for w in wanted]

    tide = [file("1", "tide", "t"), file("2", "tide", None), file("3", "tide live", "t")]
    ebb = [file("4", "ebb", "e"), file("5", "ebb", "e")]
    assert asked(*tide) == [("tide", None)]  # editions of one album are one here
    assert asked(*tide, *ebb) == [("tide", ["1", "2", "3"]), ("ebb", ["4", "5"])]
    # One that has a picture keeps it; where all have, the user asked for them anew.
    covered = [{**f, "images": 1} for f in tide]
    assert asked(*covered, *ebb) == [("ebb", ["4", "5"])]
    assert len(asked(*covered, *({**f, "images": 1} for f in ebb))) == 2
    # A file or so of another makes no second album.
    assert asked(*tide, ebb[0]) == [("tide", None)]
    assert asked() == []
    # Nor do several whose names ask for the folder it has: Rename leaves them together, but
    # for those Use found to be another's.
    live = [file("6", "tide concert", "l"), file("7", "tide concert", "l")]
    assert asked(*tide, *live) == [("tide", None)]
    parts = [
        {"release": "tide", "files": ["1", "2", "3"]},
        {"release": "tide concert", "files": ["6", "7"]},
    ]
    each = [("tide", ["1", "2", "3"]), ("tide concert", ["6", "7"])]
    assert asked(*tide, *live, parts=parts) == each
