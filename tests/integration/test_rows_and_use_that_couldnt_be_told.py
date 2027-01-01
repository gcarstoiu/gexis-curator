# SPDX-License-Identifier: GPL-3.0-or-later
"""What the service sends for an item it couldn't work out is complete, so that the screens meet
no row without the keys of the others, and Use says apart what it couldn't look at from what
changed since."""

from pathlib import Path
from typing import Any

import pytest
from test_unread import ClientMaker, album, posted, rows, said, service

from gexis_curator import albums, apply
from gexis_curator.counting import COULDNT_SAYS


async def test_an_album_row_that_couldnt_be_made_has_the_keys_of_the_others_and_says_so(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "share" / "old"
    album(old / "Band" / "Tide", "Tide", "rel-1")
    album(old / "Band" / "Calm", "Calm", "rel-2")
    client = await service(aiohttp_client, tmp_path, "inplace")
    at = "/api/libraries/1/albums"
    before = (await said(client, at))["albums"]
    assert len(before) == 2 and not any("error" in a for a in before)
    real = albums.shown  # type: ignore[attr-defined]
    calls: list[Any] = []

    def shown(summary: Any) -> Any:
        if not calls:
            calls.append(summary)
            raise AssertionError
        return real(summary)

    monkeypatch.setattr(albums, "shown", shown)
    after = (await said(client, at))["albums"]
    assert [a["folder"] for a in after] == [a["folder"] for a in before]
    [bad] = [a for a in after if "error" in a]
    assert bad["error"] == COULDNT_SAYS and bad["formats"] == [] and bad["seconds"] == 0
    # Every key the screens read of each row is there (the others are read as optional).
    needed = {"folder", "title", "artist", "files", "formats", "year", "genre", "seconds"}
    needed |= {"matched", "embedded", "unreadable", "cover_file", "added", "state", "proposal"}
    needed |= {"found", "wrong", "played"}
    assert needed <= set(bad)


async def test_albums_use_couldnt_look_at_are_counted_apart_from_those_that_changed(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "share" / "old"
    # The stand-in for matching finds a release for each of these two, so both are sure.
    album(old / "Lanterns", "Lanterns", None)
    album(old / "Lacks", "Lacks", None)
    client = await service(aiohttp_client, tmp_path, "inplace", load="identify")
    state = await rows(client)
    found = [state[f] for f in ("Lanterns", "Lacks")]
    assert all(r["proposal"] and r["state"] in ("sure", "picked") for r in found), found
    real = apply._changed

    def changed(brief: Any) -> Any:
        if brief["folder"] == "Lanterns":
            raise AssertionError
        return real(brief)

    monkeypatch.setattr(apply, "_changed", changed)
    code, out = await posted(
        client, "/api/libraries/1/use", {"proposals": [r["proposal"] for r in found]}
    )
    assert code == 202
    # One couldn't be looked at: it is said so, and not also as one whose files changed.
    assert out["couldnt"] == 1 and out["left_out"] == 0
    assert out["albums"] == 1


async def test_albums_use_couldnt_look_at_are_not_said_to_have_changed_when_none_can_be_used(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "share" / "old"
    album(old / "Lanterns", "Lanterns", None)
    client = await service(aiohttp_client, tmp_path, "inplace", load="identify")
    [row] = [r for f, r in (await rows(client)).items() if f == "Lanterns"]

    def changed(_brief: Any) -> Any:
        raise AssertionError

    monkeypatch.setattr(apply, "_changed", changed)
    code, out = await posted(client, "/api/libraries/1/use", {"proposals": [row["proposal"]]})
    assert code == 409 and out["error"] == "couldnt"
    assert "couldn’t work out" in out["message"] and "changed" not in out["message"]
