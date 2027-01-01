# SPDX-License-Identifier: GPL-3.0-or-later
"""What Copy all of many folders comes to is told to the screens once, and a folder's faults and
asked files are one write (each telling makes every open page read its lists again)."""

from pathlib import Path
from typing import Any

from loose_for_tests import ClientMaker, begun

from gexis_curator.proposals import MATCH_KEY
from gexis_curator.sorting import SORT_KEY


async def test_changes_made_together_are_told_once_to_each_library(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    store = away.client.app[MATCH_KEY].proposals
    number = (await away.row())["proposal"]
    found = store.get(number)
    assert found is not None
    told: list[Any] = []
    store.changed = told.append
    for _ in range(3):
        store.set_state(number, found["state"], found["detail"])
    assert len(told) == 3
    told.clear()
    with store.together():
        for _ in range(3):
            store.set_state(number, found["state"], found["detail"])
        with store.together():  # inside one: the outer tells
            store.set_state(number, found["state"], found["detail"])
        assert told == []
    assert told == [found["library"]]


async def test_a_folders_twins_and_asked_files_are_one_write(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    service = away.client.app[SORT_KEY]
    store = service.matches.proposals
    found = store.get((await away.row())["proposal"])
    assert found is not None
    library = service.apply.libraries.found(found["library"])
    of = service.book.folder(found, fresh=True)
    assert library is not None and of is not None
    spec = service.spec(library, of, [{"key": "Whole"}], [], "left")
    assert isinstance(spec, dict)
    writes: list[int] = []
    told: list[Any] = []
    real = store.set_state

    def counting(proposal: int, state: str, detail: Any = None) -> None:
        writes.append(proposal)
        real(proposal, state, detail)

    store.set_state = counting  # type: ignore[method-assign]
    store.changed = told.append
    twins = [
        (found["id"], key, why, ("Other", "x"))
        for key, why in (("Elsewhere", "It goes from another folder."), ("Too", "X"))
    ]
    job = service.ask(library, {found["folder"]: (found["id"], spec)}, twins)
    assert job and writes == [found["id"]] and len(told) == 1
    now = store.get(found["id"])
    assert now is not None
    assert now["detail"]["faults"] == {
        "Elsewhere": "It goes from another folder.",
        "Too": "X",
    }
    assert list(now["detail"]["asked"]) == [str(job)]
    # Told without a job to write: one write for a folder, whatever the number of its groups.
    writes.clear()
    told.clear()
    service.told_twins(
        [(found["id"], "A", "a", ("Other", "x")), (found["id"], "B", "b", ("Other", "x"))]
    )
    assert writes == [found["id"]] and len(told) == 1
    again = store.get(found["id"])
    assert again is not None and {"A", "B", "Elsewhere"} <= set(again["detail"]["faults"])


async def test_copy_all_says_how_many_albums_stay_as_they_go_from_another_folder(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    await away.choose("Whole", track=3, file="5.mp3")
    service = away.client.app[SORT_KEY]
    real = service.firsts
    pid = (await away.row())["proposal"]

    def firsts(of: Any, seen: Any, twins: Any) -> Any:
        real(of, seen, twins)
        out = [{"key": "Whole"}]
        twins.extend(
            [(pid, "Elsewhere", "It goes.", ("Other", "x")), (pid, "Too", "X", ("Other", "x"))]
        )
        return out

    monkeypatch.setattr(service, "firsts", firsts)
    answer = await away.client.post(f"/api/libraries/{away.source}/sort", json={"what": "albums"})
    body = await answer.json()
    assert answer.status == 202 and body["same"] == 2 and body["job"]["params"]["rows"] == 1
    monkeypatch.undo()
    # Nothing that stays: nothing said of it.
    again = await away.client.post(f"/api/libraries/{away.source}/sort", json={"what": "songs"})
    assert "same" not in await again.json()


async def test_copy_all_works_out_only_the_folders_that_have_something_for_it(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    """By their rows, which the button counts: with hundreds of folders each one worked out for
    nothing is waited for."""
    away = await begun(aiohttp_client, tmp_path)
    at = f"/api/libraries/{away.source}/sort"
    book = away.client.app[SORT_KEY].book
    worked: list[str] = []
    real = book.folder

    def folder(found: Any, *given: Any, **more: Any) -> Any:
        worked.append(found["folder"])
        return real(found, *given, **more)

    monkeypatch.setattr(book, "folder", folder)
    # It has songs, and no album of which every track is there.
    assert (await away.client.post(at, json={"what": "albums"})).status == 409
    assert worked == []
    assert (await away.client.post(at, json={"what": "songs"})).status == 202
    assert worked


async def test_where_files_go_is_looked_up_without_counting_the_library(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    """Asked for with every album and every mixed folder, while each album written changes what
    there is to count."""
    away = await begun(aiohttp_client, tmp_path)
    libraries = away.client.app[SORT_KEY].apply.libraries
    source = libraries.found(away.source)
    assert source is not None
    counted: list[int] = []
    monkeypatch.setattr(libraries, "_counted", lambda library: counted.append(library) or {})
    assert libraries.landing(source)["id"] == away.home
    assert counted == []
