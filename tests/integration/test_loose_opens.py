# SPDX-License-Identifier: GPL-3.0-or-later
"""A group opens at once and its versions come after (decision 0130): what is known is shown
from the first moment, the versions are asked of MusicBrainz once however many ask, and those of
the groups after it are asked for beforehand."""

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from aiohttp import web
from kinds_for_tests import _tracks
from loose_for_tests import Away, ClientMaker, begun

from gexis_curator import piles, sorting
from gexis_curator.apply import APPLY_KEY
from gexis_curator.jobs import SCHEDULER_KEY


async def counting(away: Away) -> list[str]:
    """The kinds of look-ups the service asks for from now on."""
    scheduler, asked = away.client.app[SCHEDULER_KEY], []
    first = scheduler.ask

    async def ask(key: str, kind: str, *more: Any) -> Any:
        asked.append(f"{kind}:{key.endswith(':ahead')}")
        return await first(key, kind, *more)

    scheduler.ask = ask  # type: ignore[method-assign,assignment]
    return asked


async def test_a_group_is_shown_at_once_and_its_versions_come_after(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    asked = await counting(away)
    said = await away.open("Whole", wait=False)
    # Nothing is known of its versions: its cards and its files are all there is.
    assert asked == []
    assert (said["looking"], said["version"], said["versions"], said["tracks"]) == (
        True,
        "",
        [],
        [],
    )
    assert (said["rest"], said["second"], said["names"]) == ([], 0, ["0.mp3", "1.mp3", "2.mp3"])
    assert [c["album"] for c in said["cards"]] == ["Whole"]
    waited = await away.open("Whole")
    assert asked == ["versions:False"]
    assert (waited["looking"], waited["version"]) == (False, "release-Whole")
    assert len(waited["versions"]) == 2 and len(waited["tracks"]) == 4
    assert "names" not in waited
    # Known now, it is shown so at once.
    again = await away.open("Whole", wait=False)
    assert (again["looking"], len(again["tracks"])) == (False, 4)
    assert asked == ["versions:False"]


async def test_a_group_shows_the_versions_made_of_what_identifying_read(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    store, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    each = store.found(number) or {}
    release = each["albums"]["Whole"]["releases"]["release-Whole"]
    release["official"] = True
    each["lists"] = {"release-Whole": _tracks("Whole", 4)}
    store.keep_found(number, each)
    away.client.app[APPLY_KEY].book.refresh(number)
    asked = await counting(away)
    said = await away.open("Whole", wait=False)
    assert asked == []
    assert (said["looking"], said["version"], len(said["tracks"])) == (True, "release-Whole", 4)
    assert [len(said["versions"])] == [1]
    # The others come once they are asked for.
    waited = await away.open("Whole")
    assert (waited["looking"], len(waited["versions"])) == (False, 2)


async def test_a_found_album_is_chosen_at_once(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    away = await begun(aiohttp_client, tmp_path)
    asked = await counting(away)
    said = await away.choose("Whole", album="Album 3")
    assert (asked, said["looking"], said["chosen"]) == ([], True, "Album 3")
    # One that isn't known at all is looked up first.
    unknown = "00000000-0000-4000-8000-000000000001"
    status, _ = await away.ask("/choose", row="Whole", album=unknown)
    assert (status, asked) == (200, ["versions:False"])


async def test_one_look_up_for_an_album_however_many_ask(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    asked = await counting(away)
    at = f"/api/proposals/{(await away.row())['proposal']}/sort"
    both = await asyncio.gather(
        *(away.client.get(at, params={"row": "Whole", "versions": 1}) for _ in range(2))
    )
    assert [r.status for r in both] == [200, 200]
    assert asked == ["versions:False"]
    assert (await both[0].json())["versions"] == (await both[1].json())["versions"]


async def test_a_look_up_that_fails_fails_for_all_who_wait(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    (tmp_path / "music" / "busy").touch()
    asked = await counting(away)
    at = f"/api/proposals/{(await away.row())['proposal']}/sort"
    both = await asyncio.gather(
        *(away.client.get(at, params={"row": "Whole", "versions": 1}) for _ in range(2))
    )
    answers = [await r.json() for r in both]
    assert [r.status for r in both] == [502, 502]
    assert answers[0] == answers[1] and answers[0]["error"] == "failed"
    assert asked == ["versions:False"]
    # Asked for once more, it is asked again.
    (tmp_path / "music" / "busy").unlink()
    assert (await away.client.get(at, params={"row": "Whole", "versions": 1})).status == 200
    assert asked == ["versions:False"] * 2


async def test_the_versions_of_the_next_groups_are_asked_for_beforehand(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    service = away.client.app[sorting.SORT_KEY]
    found = service.matches.proposals.get((await away.row())["proposal"])
    assert found is not None
    of = service.book.folder(found)
    library = service.apply.libraries.found(found["library"])
    assert of is not None and library is not None
    of.piles.rows = [piles.Pile(piles.ALBUM, k, []) for k in "ABCD"]
    of.piles.rows[1].album = "Whole"  # has its versions already, as it is the album of a group
    of.each["versions"] = {"Whole": {}}
    said: list[tuple[str, bool]] = []

    async def look(_r: Any, _l: Any, now: Any, key: str, ahead: bool = False) -> Any:
        said.append((key, ahead))
        if key == "C":
            return web.Response(status=502)  # refused: no matter
        raise RuntimeError("MusicBrainz is gone")

    monkeypatch.setattr(sorting, "_look", look)
    monkeypatch.setattr(sorting, "AHEAD_AFTER", 0.05)
    request = SimpleNamespace(app=away.client.app)
    service.look_ahead(request, library, of, "A")  # type: ignore[arg-type]
    # Not twice at once.
    service.look_ahead(request, library, of, "A")  # type: ignore[arg-type]
    await asyncio.gather(*service.ahead.values())
    # B has its versions: the next two that lack them are C and D; no failure is any matter.
    assert said == [("C", True), ("D", True)]
    assert service.ahead == {}
    # A folder that is done with is left alone.
    said.clear()
    service.matches.proposals.set_state(found["id"], "applied", found["detail"])
    service.look_ahead(request, library, of, "A")  # type: ignore[arg-type]
    await asyncio.gather(*service.ahead.values())
    assert said == []


async def test_the_second_look_up_for_a_group_waits_for_the_first(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Also across the user's and the one asked beforehand."""
    away = await begun(aiohttp_client, tmp_path)
    service = away.client.app[sorting.SORT_KEY]
    assert service.looking == {}
    at = f"/api/proposals/{(await away.row())['proposal']}/sort"
    await away.client.get(at, params={"row": "Whole", "versions": 1})
    assert service.looking == {}


async def test_the_versions_asked_beforehand_wait_for_the_last_request_of_the_folder(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    service = away.client.app[sorting.SORT_KEY]
    found = service.matches.proposals.get((await away.row())["proposal"])
    assert found is not None
    of = service.book.folder(found)
    library = service.apply.libraries.found(found["library"])
    assert of is not None and library is not None
    of.piles.rows = [piles.Pile(piles.ALBUM, k, []) for k in "ABC"]
    of.each["versions"] = {}
    said: list[float] = []
    refreshed: list[int] = []

    async def look(_r: Any, _l: Any, now: Any, key: str, ahead: bool = False) -> Any:
        said.append(time.monotonic())
        return None

    monkeypatch.setattr(sorting, "_look", look)
    monkeypatch.setattr(sorting, "AHEAD_AFTER", 0.3)

    def refresh(number: int, fresh: bool = False) -> dict[str, Any]:
        refreshed.append(number)
        return {}

    monkeypatch.setattr(service.book, "refresh", refresh)
    request = SimpleNamespace(app=away.client.app)
    service.look_ahead(request, library, of, "A")  # type: ignore[arg-type]
    await asyncio.sleep(0.2)
    last = time.monotonic()
    service.look_ahead(request, library, of, "A")  # type: ignore[arg-type]  # asked again
    await asyncio.gather(*service.ahead.values())
    # Nothing began before 0.3 s after the last request; both albums, one refresh.
    assert len(said) == 2 and min(said) - last >= 0.29
    assert refreshed == [found["id"]]
