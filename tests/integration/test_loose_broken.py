# SPDX-License-Identifier: GPL-3.0-or-later
"""A mixed folder whose groups can't be worked out doesn't take the list of folders with it: it
says so on its own row, and the others are as they were."""

import json
from pathlib import Path
from typing import Any

import pytest
from loose_for_tests import SUMMARY, ClientMaker, begun, brief

from gexis_curator import counting, loose_rows
from gexis_curator.proposals import MATCH_KEY


def _break(monkeypatch: pytest.MonkeyPatch, calls: list[int]) -> None:
    def summed(*_: object) -> dict[str, object]:
        calls.append(1)
        raise AssertionError

    monkeypatch.setattr(loose_rows, "summed", summed)


async def test_a_folder_that_cannot_be_worked_out_is_listed_as_failed_and_is_not_tried_again(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    service: Any = away.client.app[MATCH_KEY]
    number = (await away.row())["proposal"]
    calls: list[int] = []
    _break(monkeypatch, calls)
    service.book.refresh(number, fresh=True)
    found = service.proposals.get(number)
    assert found["detail"]["loose"] == {"again": True, "broken": loose_rows.BROKEN}
    row = await away.row()
    assert counting.stand(row) == "failed"
    assert row["error"] == counting.BROKEN_SAYS
    # The list comes back whole, and the folder isn't worked out again for it.
    seen = len(calls)
    assert seen >= 1
    for _ in range(3):
        assert (await away.client.get(f"/api/libraries/{away.source}/matches")).status == 200
        assert (await away.client.get(f"/api/libraries/{away.source}/proposals")).status == 200
    assert len(calls) == seen
    # Another version of the curator tries it once more, and it is well again.
    monkeypatch.undo()
    detail = found["detail"]
    detail["loose"] = {"again": True, "broken": "0.0.1/1"}
    service.proposals.set_state(number, found["state"], detail)
    service.book.keep_up(service.libraries.found(away.source))
    assert brief(await away.row()) == SUMMARY


async def test_a_folder_left_by_the_last_version_without_groups_is_worked_out_by_the_list(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    service: Any = away.client.app[MATCH_KEY]
    number = (await away.row())["proposal"]
    found = service.proposals.get(number)
    detail = found["detail"]
    detail["loose"] = {"loose": None, "went": 0}  # rows without piles
    service.proposals.set_state(number, found["state"], detail)
    assert "piles" not in json.dumps(service.proposals.get(number)["detail"]["loose"])
    listed = await away.client.get(f"/api/libraries/{away.source}/matches")
    assert listed.status == 200
    assert brief(await away.row()) == SUMMARY


async def test_every_request_for_a_broken_folder_says_so_and_nothing_else(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    service: Any = away.client.app[MATCH_KEY]
    number = (await away.row())["proposal"]
    _break(monkeypatch, [])
    service.book.refresh(number, fresh=True)
    at = f"/api/proposals/{number}/sort"
    for answer in (
        await away.client.get(at, params={"row": "files"}),
        await away.client.post(at, json={"rows": [{"key": "Whole"}]}),
        await away.client.post(at + "/choose", json={"row": "x", "album": "y"}),
        await away.client.post(at + "/say", json={"files": ["3.mp3"], "as": "left"}),
        await away.client.post(at + "/songs", json={"file": "3.mp3", "title": "t", "artist": "a"}),
        await away.client.post(at + "/song", json={"file": "3.mp3", "recording": None}),
    ):
        assert answer.status == 409
        assert (await answer.json())["message"] == counting.BROKEN_SAYS
