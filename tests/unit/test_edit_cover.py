# SPDX-License-Identifier: GPL-3.0-or-later
"""Covers for several albums (decision 0079): an edit that finds each album's front cover by
the release its files name, which then waits in the preview."""

import shutil
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import editing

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
