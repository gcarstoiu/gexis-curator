# SPDX-License-Identifier: GPL-3.0-or-later
"""Rows of a folder of loose tracks (decision 0129) while something else happens to it: another
row is written, undone or cancelled, or the library, the damage or the disk changes."""

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from loose_for_tests import (
    SILENCE,
    SUMMARY,
    Away,
    ClientMaker,
    begun,
    brief,
    held,
    idle,
    to_do,
)
from mediafile import MediaFile

from gexis_curator import finding, sorting
from gexis_curator.app import JOBS_KEY
from gexis_curator.apply import APPLY_KEY
from gexis_curator.damage import DAMAGE_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.proposals import MATCH_KEY


class Held:
    """No job that writes begins meanwhile."""

    def __init__(self, away: Away) -> None:
        self.away, self.scheduler = away, away.client.app[SCHEDULER_KEY]

    def __enter__(self) -> None:
        jobs = self.scheduler.jobs
        self.all = jobs.runnable
        jobs.runnable = lambda: [  # type: ignore[method-assign]
            j for j in self.all() if j["kind"] not in ("apply", "undo")
        ]

    def __exit__(self, *_: object) -> None:
        self.scheduler.jobs.runnable = self.all  # type: ignore[method-assign]
        self.scheduler.poke()


async def asked(away: Away, what: str = "", **body: Any) -> tuple[int, dict[str, Any]]:
    """Asked for, without waiting for it."""
    at = f"/api/proposals/{(await away.row())['proposal']}/sort{what}"
    answer = await away.client.post(at, json=body)
    return answer.status, dict(await answer.json())


def result(away: Away, answer: dict[str, Any]) -> dict[str, Any]:
    return away.client.app[JOBS_KEY].result(answer["job"]["id"], away.folder) or {}


async def also_there(away: Away, *songs: int) -> None:
    """The library gets songs from elsewhere."""
    for n in songs:
        path = away.new / "Mix" / f"{n}.mp3"
        path.parent.mkdir(exist_ok=True)
        shutil.copyfile(SILENCE, path)
        media = MediaFile(str(path))
        media.title, media.album = f"Song {n}", "Mix"
        media.mb_trackid, media.mb_albumid = f"recording-{n}", "mix"
        media.mb_releasegroupid = "mixes"
        media.save()
    await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    await idle(away.client)


async def test_a_song_put_back_as_the_rest_is_written_is_to_do(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    await away.ask("/say", files=["5.mp3"], **{"as": "left"})
    _, first = await away.ask(songs=["3.mp3"])
    await away.row()  # the library's songs are read with it there
    at = f"/api/proposals/{(await away.row())['proposal']}/sort"
    with Held(away):
        undone = await away.client.post(f"/api/jobs/{first['job']['id']}/undo", json={})
        assert undone.status == 202
        for body in ({"songs": ["4.mp3"]}, {"rows": [{"key": "Whole"}]}):
            assert (await away.client.post(at, json=body)).status == 202
    await idle(away.client)
    row = await away.row()
    assert (row["state"], brief(row)) == ("review", {"rows": [], "ready": 1, "left": 1, "went": 4})
    assert (len(held(away.new)), await to_do(away)) == (4, 1)
    # With that one written too, it is done with.
    await away.ask(songs=["3.mp3"])
    assert ((await away.row())["state"], await to_do(away)) == ("applied", 0)


async def test_a_folder_whose_last_songs_came_from_elsewhere_is_done_with(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    await away.ask(rows=[{"key": "Whole"}])
    await away.ask("/say", files=["5.mp3"], **{"as": "left"})
    await also_there(away, 3, 4)
    row = await away.row()
    assert (row["state"], bool(row["copied"]), await to_do(away)) == ("applied", True, 0)
    assert brief(row) == {"rows": [], "already": 2, "left": 1, "went": 3}
    # They went from the library again, and the folder is identified again.
    shutil.rmtree(away.new / "Mix")
    await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    await idle(away.client)
    await away.identified()
    row = await away.row()
    assert (row["state"], brief(row)["ready"], await to_do(away)) == ("review", 2, 1)


@pytest.mark.parametrize("mode", ["move", "inplace"])
async def test_a_disc_folder_that_empties_leaves_the_folder_one(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """CD1 holds songs 0, 2 and 4, and CD2 the others: with CD1's gone, CD2 is still the rest of
    the folder that was identified."""
    away = await begun(aiohttp_client, tmp_path, mode, "Discs")
    _, album = await away.ask(rows=[{"key": "Whole"}])
    with Held(away):
        _, one = await asked(away, songs=["CD1/4.mp3"])
        _, other = await asked(away, songs=["CD2/3.mp3"])
    await idle(away.client)
    assert result(away, other)["state"] == "applied"
    row = await away.row()
    assert (row["state"], brief(row)) == ("review", {"rows": [], "look": 1, "went": 5})
    for answer in (other, one, album):
        await away.undo(answer["job"]["id"])
    assert brief(await away.row()) == SUMMARY


async def test_names_taken_in_the_library_are_told_with_the_row(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    at = away.new / "Duo" / "2001 - Whole"
    at.mkdir(parents=True)
    for n in range(3):
        shutil.copyfile(SILENCE, at / f"0{n + 1} Track {n}.mp3")
    await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    await idle(away.client)
    _, answer = await away.ask(rows=[{"key": "Whole"}])
    assert (result(away, answer)["state"], result(away, answer)["code"]) == ("not applied", "there")
    [whole] = (await away.row())["loose"]["piles"]
    assert whole["fault"] == (
        "Duo/2001 - Whole is in the library already, and isn’t known to be another album."
    )
    jobs = (await (await away.client.get("/api/jobs")).json())["jobs"]
    [listed] = [j for j in jobs if j["id"] == answer["job"]["id"]]
    assert listed["outcomes"] == {"not applied": 1}


async def test_what_is_said_of_a_damaged_song_changes_the_rows(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    libraries, damage = away.client.app[APPLY_KEY].libraries, away.client.app[DAMAGE_KEY]
    damage.choose_level(away.source, 2, "tracks")
    wrong = json.dumps({"kind": "damaged", "grade": 2, "why": "x"})
    libraries.conn.execute(
        "UPDATE files SET wrong = ?, played = '2026-12-29' WHERE library_id = ? AND name = '4.mp3'",
        (wrong, away.source),
    )
    libraries.touched(away.source, shape=False)
    assert brief(await away.row()) == {**SUMMARY, "ready": 1, "aside": 1}
    choice = {"folder": "Many", "name": "4.mp3", "aside": False}
    chosen = await away.client.post(f"/api/libraries/{away.source}/damage/choices", json=choice)
    assert chosen.status == 200
    assert brief(await away.row()) == SUMMARY


async def test_a_second_file_that_goes_first_takes_no_track_from_the_album(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """4.mp3 is song 0 again, and by its tags from another album."""
    away = await begun(aiohttp_client, tmp_path)
    of, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    each = of.found(number) or {}
    each["files"]["4.mp3"] |= {"recordings": ["recording-0"], "own": "Whole", "said": True}
    for release in each["albums"]["Whole"]["releases"].values():
        release["files"].append("4.mp3")
    of.keep_found(number, each)
    away.client.app[APPLY_KEY].book.refresh(number)
    await away.ask(songs=["4.mp3"])
    # The library has that song now, though not on this album.
    [whole] = (await away.row())["loose"]["piles"]
    assert (whole["key"], whole["has"]) == ("Whole", 3)


async def test_one_of_two_cancelled_is_listed_while_the_other_waits(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    with Held(away):
        _, one = await asked(away, rows=[{"key": "Whole"}])
        _, two = await asked(away, songs=["3.mp3"])
        cancelled = await away.client.post(f"/api/jobs/{one['job']['id']}/cancel", json={})
        assert cancelled.status == 200
        assert brief(await away.row()) == {**SUMMARY, "ready": 1, "on": 1}
        found = away.client.app[MATCH_KEY].proposals.get((await away.row())["proposal"]) or {}
        assert list(found["detail"]["asked"]) == [str(two["job"]["id"])]
    await idle(away.client)


async def test_a_file_gone_since_it_was_asked_for_is_told(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    with Held(away):
        _, answer = await asked(away, rows=[{"key": "Whole"}])
        (away.old / "Many" / "1.mp3").unlink()
        await away.client.post(f"/api/libraries/{away.source}/scan", json={})
        await idle(away.client)
        await away.identified()
    await idle(away.client)
    why = result(away, answer)["reason"]
    loose = (await away.row())["loose"]
    # Two files are no group any more: they are single songs, and what came of it says why.
    assert (loose["piles"], loose["loose"]["files"]) == ([], 5)
    assert why.startswith("1.mp3 is gone") and held(away.new) == {}
    assert [(c["title"], c["went"], c["why"]) for c in loose["came"]] == [("Whole", 0, why)]


async def test_songs_kept_together_in_place_take_all_there_are(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """What was asked for after some of them would have been left in the collection."""
    away = await begun(aiohttp_client, tmp_path, "inplace")
    await away.choose("Whole", single=True)
    status, answer = await away.ask(songs=["3.mp3", "4.mp3"], way="together")
    assert (status, answer["error"]) == (409, "edition")
    every = [f"{n}.mp3" for n in range(5)]
    assert (await away.ask(songs=every, way="together"))[0] == 202


async def test_every_song_at_once_says_what_was_left_out(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """In place and kept together, songs wait until the albums of their folder are out of it."""
    away = await begun(aiohttp_client, tmp_path, "inplace")
    app = away.client.app
    await away.client.post("/api/libraries/1/loose", json={"way": "together"})
    answer = await away.client.post("/api/libraries/1/sort", json={"what": "songs"})
    said = await answer.json()
    assert (answer.status, said["error"], "albums in it first" in said["message"]) == (
        409,
        "edition",
        True,
    )
    # Another folder, with no album in it.
    proposals, libraries = app[MATCH_KEY].proposals, app[APPLY_KEY].libraries
    shutil.copytree(tmp_path / "music" / "Many", tmp_path / "music" / "Two")
    await away.client.post("/api/libraries/1/scan", json={})
    await idle(away.client)
    found = proposals.find(1, "Many") or {}
    detail = {**found["detail"], "seen": libraries.signature(1, "Two")}
    # As version 0.1.0-rc.36 kept it that an album is none.
    detail["says"] = {"loose": ["Whole"]}
    each = proposals.found(found["id"])
    proposals.keep(1, "Two", "review", [], None, detail, None, each)
    app[APPLY_KEY].book.refresh((proposals.find(1, "Two") or {})["id"])
    answer = await away.client.post("/api/libraries/1/sort", json={"what": "songs"})
    said = await answer.json()
    assert (answer.status, said["left"], said["job"]["name"]["what"]) == (202, 1, "5 single songs")
    await idle(away.client)


async def test_a_file_on_no_track_stays_and_is_a_single_song(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Said before the others go; and what an album came out in is asked for once."""
    away = await begun(aiohttp_client, tmp_path)
    asks: list[str] = []
    look_up = finding.look_up

    async def counted(*args: Any) -> Any:
        asks.append(args[3])
        return await look_up(*args)

    monkeypatch.setattr(sorting, "look_up", counted)
    away_from_it = await away.choose("Whole", track=2, file=None)
    assert away_from_it["rest"] == ["2.mp3"]
    for _ in range(2):
        said = await away.open("Whole")
        shown = [(t["track"], t["file"]) for t in said["tracks"]]
        assert shown == [(1, "0.mp3"), (2, "1.mp3"), (3, None), (4, None)]
    assert asks == ["versions"]
    status, answer = await away.ask(rows=[{"key": "Whole", "mark": said["mark"]}])
    assert status == 202
    assert brief(await away.row()) == {"rows": [], "ready": 3, "look": 1, "went": 2}
    # Put back, they are together again, as the user had them.
    await away.undo(answer["job"]["id"])
    assert brief(await away.row())["rows"] == [("Whole", "album", 2, 4)]
    assert (await away.open("Whole"))["rest"] == ["2.mp3"]


async def test_a_song_left_out_of_a_folder_done_with_can_be_listed_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    await away.ask(rows=[{"key": "Whole"}])
    await away.ask(songs=["3.mp3", "4.mp3"])
    await away.ask("/say", files=["5.mp3"], **{"as": "left"})
    row = await away.row()
    assert (row["state"], row["loose"]["left"]) == ("applied", 1)
    assert [f for f, (kind, _) in (await away.files()).items() if kind == "left"] == ["5.mp3"]
    assert (await away.ask("/say", files=["5.mp3"], **{"as": None}))[0] == 200
    assert ((await away.row())["state"], await to_do(away)) == ("review", 1)


async def test_a_library_removed_while_its_rows_are_worked_out_keeps_nothing(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    book = away.client.app[APPLY_KEY].book
    number = (await away.row())["proposal"]
    before = away.client.app[APPLY_KEY].proposals.get(number)
    assert before is not None
    folder = book.folder(before)
    assert folder is not None
    # Its folder was read; the library is gone by the time its summary is made.
    book.folder = lambda *_a, **_k: folder  # type: ignore[method-assign]
    book.libraries.found = lambda _n: None  # type: ignore[method-assign,assignment]
    assert book.summed(before) == {}
    assert book.refresh(number) == {}
    after = away.client.app[APPLY_KEY].proposals.get(number)
    assert after is not None and after["detail"] == before["detail"]


async def test_the_same_group_asked_for_twice_at_once_goes_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    at = f"/api/proposals/{(await away.row())['proposal']}/sort"
    with Held(away):
        both = await asyncio.gather(
            *(away.client.post(at, json={"rows": [{"key": "Whole"}]}) for _ in range(2))
        )
        answers = [(r.status, await r.json()) for r in both]
        assert sorted(status for status, _ in answers) == [202, 409]
        [(_, one)] = [a for a in answers if a[0] == 202]
        # The answer says what the folder's row is from now on.
        assert one["loose"] == (await away.row())["loose"]
        assert one["loose"]["on"] == 3
    await idle(away.client)
    assert len(held(away.new)) == 3
