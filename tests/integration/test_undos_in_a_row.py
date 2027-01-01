# SPDX-License-Identifier: GPL-3.0-or-later
"""Undos pressed one right behind another, as History lists them: each follows its album to the
folder the one before it gave that back, and says so where nothing is left for it. And an album
said to stay stays, while one that can't go keeps no other from going."""

from __future__ import annotations

import asyncio
import json
from itertools import permutations
from pathlib import Path

import pytest
from loose_for_tests import begun, idle, single
from test_one_undo import ALBUMS, WHOLE, files
from test_undo import UNDONE, ClientMaker, album, snapshot
from test_undo_along import Curator, sorted_out, without

from gexis_curator import apply
from gexis_curator.apply import ALREADY, APPLY_KEY, CLEARED

GONE = {**UNDONE, "said": [ALREADY]}


@pytest.fixture
def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    return Curator(aiohttp_client, tmp_path)


async def written(curator: Curator, *names: str) -> dict[str, int]:
    """Albums copied into the library, given other names there, and edited after that."""
    for name in names:
        album(curator.music / "old" / name, name.title())
    await curator.up()
    await curator.add("copy", "old", "new")
    made = {"copy": await curator.write(1, *names, album={"genre": "Folk"})}
    made["rename"] = await curator.write(2, *names, rename=True)
    there = [f"Band/2001 - {name.title()}" for name in names]
    made["edit"] = await curator.write(2, *there, album={"comments": "typed"})
    return made


ORDERS = list(permutations(("copy", "rename", "edit")))


@pytest.mark.parametrize("stop", [None, 1, 2], ids=["", "stopped after one", "after two"])
@pytest.mark.parametrize("order", ORDERS, ids="-".join)
async def test_three_undos_in_a_row(
    curator: Curator, order: tuple[str, ...], stop: int | None
) -> None:
    made = await written(curator, "tide", "ebb")
    before_any = {k: v for k, v in snapshot(curator.music).items() if k.startswith("old/")}
    curator = await curator.again(undo="slow_undo")
    asked = {what: await curator.question(made[what]) for what in order}
    pressed: dict[str, int] = {}
    for n, what in enumerate(order, 1):
        answer = await curator.press(made[what], asked[what]["seen"])
        assert answer["stays"] == [], (what, answer)
        pressed[what] = answer["job"]["id"]
        if n == stop:
            curator = await curator.again(undo="slow_undo")
    await curator.idle()
    came = {what: curator.came(number) for what, number in pressed.items()}
    assert snapshot(curator.music) == before_any and curator.index(2) == [], came
    assert {title: without(result) for title, result in came["copy"].items()} == {
        "tide": UNDONE,
        "ebb": UNDONE,
    }
    # The copy's Undo, in the lane of the other library, took along what wasn't undone by then.
    along = [w["job"] for result in came["copy"].values() for w in result.get("also") or ()]
    for what in ("rename", "edit"):
        already = [result for result in came[what].values() if result != UNDONE]
        assert already == [GONE] * along.count(made[what]) and len(came[what]) == 2, came
    assert curator.client.app[APPLY_KEY].undo.space()["albums"] == 0


async def test_without_the_question(curator: Curator) -> None:
    """As one of an earlier version's screens asks."""
    made = await written(curator, "tide")
    curator = await curator.again(undo="slow_undo")
    began = []
    for what in ("rename", "edit"):
        answer = await curator.ask(f"/api/jobs/{made[what]}/undo", {})
        began.append(answer["job"]["id"])
    await curator.idle()
    assert [curator.came(job) for job in began] == [{"tide": UNDONE}, {"tide": UNDONE}]
    assert list(snapshot(curator.music / "new")) == ["tide/1.flac", "tide/2.flac"]


@pytest.mark.parametrize("known", [True, False], ids=["asked before", "not remembered"])
@pytest.mark.parametrize("whole", [True, False], ids=["the run", "one album"])
async def test_pressed_once_the_other_is_done(curator: Curator, whole: bool, known: bool) -> None:
    """The screen still has the folder it had."""
    made = await written(curator, "tide", "ebb")
    at = None if whole else "Band/2001 - Tide"
    asked = {what: await curator.question(made[what], at) for what in ("edit",)}
    copy = await curator.question(made["copy"], None if whole else "tide")
    await curator.ask(f"/api/jobs/{made['rename']}/undo", {})
    await curator.idle()
    if not known:
        curator.client.app[APPLY_KEY].told.clear()
    answer = await curator.press(made["edit"], asked["edit"]["seen"], at)
    await curator.idle()
    came = curator.came(answer["job"]["id"])
    assert came == ({"tide": UNDONE, "ebb": UNDONE} if whole else {"tide": UNDONE})
    if known:
        answer = await curator.press(made["copy"], copy["seen"], None if whole else "tide")
        assert answer["stays"] == []
        await curator.idle()
        came = curator.came(answer["job"]["id"])
        assert all(result["state"] == "undone" for result in came.values())
        assert len(curator.index(2)) == (0 if whole else 1)


async def test_asked_about_while_another_is_on_the_album(curator: Curator) -> None:
    """Its files are back where they were, and the records don't say yet by which folder what
    was written since is known."""
    made = await written(curator, "tide")
    before = {k: v for k, v in snapshot(curator.music).items() if k.startswith("old/")}
    curator = await curator.again(undo="lingering_undo")
    await curator.ask(f"/api/jobs/{made['rename']}/undo", {})
    async with asyncio.timeout(20):
        while not (curator.music / "new" / "tide" / "2.flac").exists():
            await asyncio.sleep(0.02)
    said = await curator.question(made["copy"])
    answer = await curator.press(made["copy"], said["seen"])
    await curator.idle()
    [came] = curator.came(answer["job"]["id"]).values()
    assert without(came) == UNDONE and [w["job"] for w in came["also"]] == [made["edit"]]
    assert snapshot(curator.music) == before


async def test_cleared_while_it_waits_is_said(curator: Curator) -> None:
    made = await written(curator, "tide")
    there = snapshot(curator.music)
    curator = await curator.again(undo="slow_undo")
    conn = curator.jobs.conn
    answer = await curator.ask(f"/api/jobs/{made['edit']}/undo", {})
    conn.execute("DELETE FROM undo WHERE job_id = ?", (made["edit"],))
    await curator.idle()
    [came] = curator.came(answer["job"]["id"]).values()
    assert came == {"state": "not undone", "left": [CLEARED]} and snapshot(curator.music) == there


async def test_written_again_while_it_waits_stays(curator: Curator) -> None:
    """What the curator wrote itself after the question isn't taken for an Undo's doing."""
    made = await written(curator, "tide")
    asked = await curator.question(made["copy"])
    await curator.write(2, "Band/2001 - Tide", album={"comments": "and once more"})
    status, answer = await curator.asked(f"/api/jobs/{made['copy']}/undo", {"along": asked["seen"]})
    assert (status, answer["message"]) == (409, apply.AGAIN_SINCE)


async def test_a_file_an_undo_brought_back_is_no_later_change(curator: Curator) -> None:
    """A cover of the other format, back once what took it away is undone, goes on from there as
    if it had been there all the while: a record that is newer than the question."""
    from copies_for_tests import picture

    album(curator.music / "old" / "tide", "Tide")
    (curator.music / "old" / "tide" / "cover.png").write_bytes(picture(80, "blue"))
    await curator.up()
    await curator.add("copy", "old", "new")
    copy = await curator.write(1, "tide", album={"genre": "Folk"})
    cover = await curator.cover(2, "tide")
    rename = await curator.write(2, "tide", rename=True)
    edit = await curator.write(2, "Band/2001 - Tide", album={"album": "High Tide"})
    again = await curator.write(2, "Band/2001 - Tide", rename=True)
    old = {k: v for k, v in snapshot(curator.music).items() if k.startswith("old/")}
    curator = await curator.again(undo="slow_undo")
    first, then = await curator.question(cover), await curator.question(copy)
    assert [w["job"] for w in then["later"][0]["writes"]] == [again, edit, rename, cover]
    await curator.press(cover, first["seen"])
    last = (await curator.press(copy, then["seen"]))["job"]["id"]
    await curator.idle()
    came = curator.came(last)["tide"]
    assert without(came) == UNDONE and [w["job"] for w in came["also"]] == [again, edit, rename]
    assert snapshot(curator.music) == old


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_albums_of_a_mixed_folder_behind_each_other(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """A Rename of one of its albums, and right behind it that album of the mixed folder, which
    was asked about by the name it had; then the rest of it."""
    away, before, job = await sorted_out(aiohttp_client, tmp_path, mode)
    jobs = away.client.app[APPLY_KEY].jobs
    renames = [j["id"] for j in jobs.all() if j["kind"] == "apply" and j["params"].get("rename")]
    at = {"library": str(away.home), "album": "Duo/2001 - Whole Again"}
    asked = {"folder": "Many", **at}
    said = await (await away.client.get(f"/api/jobs/{job}/undo", params=asked)).json()
    rest = await (await away.client.get(f"/api/jobs/{job}/undo")).json()
    rename = max(r for r in renames if ALBUMS["A"] in jobs.subjects(r)) if renames else None
    edits = [j["id"] for j in jobs.all() if j["kind"] == "apply" and j["id"] > job]
    rename = rename or next(e for e in reversed(edits) if jobs.subjects(e) == {ALBUMS["A"]})
    body = {"folder": "Many", "album": {"library": away.home, "folder": at["album"]}}
    began = []
    for number, given in (
        (rename, {}),
        (job, {**body, "along": said["seen"]}),
        (job, {"along": rest["seen"]}),
    ):
        answer = await away.client.post(f"/api/jobs/{number}/undo", json=given)
        data = await answer.json()
        assert answer.status == 202, data
        began.append(data["job"]["id"])
    await idle(away.client)
    came = [jobs.results(number)[0]["result"] for number in began]
    assert [r["state"] for r in came] == ["undone"] * 3, came
    # By the folder it got back from the Rename's.
    assert (jobs.get(began[1]) or {})["params"]["album"]["folder"] == ALBUMS["A"]
    assert files(away) == {}
    after = away.on_disk()
    assert after == before


async def test_an_artists_folder_left_to_the_next_of_two_undos(curator: Curator) -> None:
    """The folder of the artist's goes with the last album in it, though that one's Undo was
    asked for while the other album was still there."""
    for name in ("tide", "ebb"):
        album(curator.music / "old" / name, name.title())
    await curator.up()
    await curator.add("move", "old", "new")
    before, made = snapshot(curator.music), []
    for name in ("tide", "ebb"):
        await curator.ask("1/move", {"folders": [name]})
        await curator.idle()
        made.append(curator.last())
    curator = await curator.again(undo="slow_undo")
    for job, name in zip(made, ("tide", "ebb"), strict=True):
        at = (2, f"Band/2001 - {name.title()}")
        said = await curator.question(job, name, at)
        await curator.press(job, said["seen"], name, at)
    await curator.idle()
    assert list((curator.music / "new").iterdir()) == []
    assert snapshot(curator.music) == before


# ── Said to stay ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("later", [False, True], ids=["nothing later", "edited later"])
async def test_an_album_said_to_stay_does_whatever_became_possible(
    curator: Curator, later: bool
) -> None:
    for name in ("tide", "ebb"):
        album(curator.music / "old" / name, name.title())
    await curator.up()
    await curator.add("copy", "old", "new")
    job = await curator.write(1, "tide", "ebb", album={"genre": "Folk"})
    if later:
        await curator.write(2, "ebb", album={"comments": "typed"})
    there = snapshot(curator.music / "new" / "tide")
    (curator.music / "old" / "tide").rename(curator.base / "aside")
    said = await curator.question(job)
    [stays] = said["stays"]
    assert stays["title"] == "Tide" and "its original isn’t in" in stays["why"]
    (curator.base / "aside").rename(curator.music / "old" / "tide")
    answer = await curator.press(job, said["seen"])
    assert answer["stays"] == [{"folder": "tide", "why": stays["why"]}]
    await curator.idle()
    assert set(curator.came(answer["job"]["id"])) == {"ebb"}
    assert snapshot(curator.music / "new" / "tide") == there
    # Asked about alone, and refused by the same.
    (curator.music / "old" / "tide").rename(curator.base / "aside")
    status, answer = await curator.asked(f"/api/jobs/{job}/undo", {"folder": "tide"})
    assert (status, answer["message"]) == (409, stays["why"])
    (curator.base / "aside").rename(curator.music / "old" / "tide")
    assert (await curator.undo(job)) == {"tide": UNDONE}


async def test_the_old_folder_of_one_has_another_of_the_same_run(curator: Curator) -> None:
    """Two that swapped a name, by one Rename: the one is out of the other's way by then, so the
    question says nothing of it."""
    album(curator.music / "Band/2001 - Tide", "Ebb")
    album(curator.music / "zzz", "Tide")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    job = await curator.write(1, "Band/2001 - Tide", "zzz", rename=True)
    said, came = await curator.all_undone(job)
    assert (said["albums"], said["stays"]) == (2, [])
    assert came == {"zzz": UNDONE, "Band/2001 - Tide": UNDONE}
    assert snapshot(curator.music) == before
    # Nor where a file of the other's has had another name since.
    job = await curator.write(1, "Band/2001 - Tide", "zzz", rename=True)
    tracks = {"01 Song 1.flac": {"title": "Ebbing"}}
    await curator.write(1, "Band/2001 - Tide", tracks=tracks)
    await curator.write(1, "Band/2001 - Tide", rename=True)
    assert (curator.music / "Band/2001 - Tide" / "01 Ebbing.flac").exists()
    said, came = await curator.all_undone(job)
    assert said["stays"] == [] and {r["state"] for r in came.values()} == {"undone"}
    assert sorted(curator.index(1)) == ["Band/2001 - Tide", "zzz"]


async def test_an_old_folder_that_is_another_albums_then_stays_said(curator: Curator) -> None:
    album(curator.music / "Band/2001 - Tide", "Ebb")
    album(curator.music / "fog", "Fog")
    await curator.up()
    await curator.add()
    job = await curator.write(1, "Band/2001 - Tide", "fog", rename=True)
    album(curator.music / "Band/2001 - Tide", "Another")
    there = snapshot(curator.music / "Band/2001 - Ebb")
    said = await curator.question(job)
    [stays] = said["stays"]
    assert "holds another album now" in stays["why"]
    (curator.music / "Band/2001 - Tide").rename(curator.base / "aside")
    answer = await curator.press(job, said["seen"])
    await curator.idle()
    assert [s["why"] for s in answer["stays"]] == [stays["why"]]
    assert curator.came(answer["job"]["id"]) == {"fog": UNDONE}
    assert snapshot(curator.music / "Band/2001 - Ebb") == there


# ── One that can't go, of several ────────────────────────────────────────────────


@pytest.mark.parametrize("asks", [True, False], ids=["asked", "not asked"])
@pytest.mark.parametrize("which", ["BC", "A"], ids=["the last", "all but one"])
async def test_one_album_that_cant_go_keeps_no_other(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    asks: bool,
    which: str,
) -> None:
    """Of a mixed folder: one was edited since, others have lost their originals. The Undo was
    answered as refused, though the first had gone."""
    away = await begun(aiohttp_client, tmp_path, "copy")
    job = await away.went(albums=WHOLE, singles=single("albums", 3, 4))
    said = await (await away.client.get(f"/api/jobs/{job}/undo")).json()
    given = {"folders": [ALBUMS["B"]], "album": {"genre": "Folk"}, "write": True}
    assert (await away.client.post(f"/api/libraries/{away.home}/edit", json=given)).status == 202
    await idle(away.client)
    lost = {ALBUMS[key] for key in which}
    monkeypatch.setattr(
        apply,
        "_only_copy",
        lambda _s, _o, _f, part: "its original is gone." if part and part.home[1] in lost else "",
    )
    body = {"along": said["seen"]} if asks else {}
    answer = await away.client.post(f"/api/jobs/{job}/undo", json=body)
    data = await answer.json()
    assert answer.status == 202, data
    await idle(away.client)
    stays = {s["folder"]: s["why"] for s in data["stays"]}
    assert set(stays) == lost | {ALBUMS["B"]}
    assert all(stays[at] == "its original is gone." for at in lost - {ALBUMS["B"]})
    there = {name.rsplit("/", 1)[0] for name in files(away)}
    assert there == lost | {ALBUMS["B"]}
    # None of them: nothing is begun, and it is refused.
    lost |= set(ALBUMS.values())
    monkeypatch.setattr(apply, "_only_copy", lambda *_: "its original is gone.")
    was = len(away.client.app[APPLY_KEY].jobs.all())
    answer = await away.client.post(f"/api/jobs/{job}/undo", json=body)
    assert answer.status == 409 and len(away.client.app[APPLY_KEY].jobs.all()) == was


# ── What the records say of it ───────────────────────────────────────────────────


async def test_an_undo_kept_for_a_job_follows_too(curator: Curator) -> None:
    await curator.up()
    jobs = curator.jobs
    job = jobs.add("1", "apply", ["new name", "other"], {"library": 1})
    jobs.unit_finished(job, 0, "done", {"state": "applied", "to": "new name"})
    jobs.keep_undo(job, {"items": [{"folder": "new name"}, {"folder": "other"}]})
    units = jobs.units_named(job, ["new name", "other"])
    jobs.rehoused(job, "new name", "tide", "tide")
    jobs.rehoused(job, "tide", "ebb", "ebb")
    assert [i["folder"] for i in jobs.undo_asked(job)["items"]] == ["ebb", "other"]
    assert jobs.now_called(job, units) == {"new name": "ebb"}
    assert [jobs.called_since(job, f) for f in ("new name", "tide", "x")] == ["ebb", "ebb", "x"]
    assert jobs.result(job, "ebb")["was"] == ["new name", "tide"]
    jobs.set_state(job, "cancelled")
    kept = json.dumps(apply.Along(1, {"a": []}, {"b": "why"}, {"a": 1, "b": 2}).kept())
    moved = apply.Along.of(json.loads(kept)).now({"a": "c", "b": "a"})
    assert (moved.named, moved.stays) == ({"c": []}, {"a": "why"})
