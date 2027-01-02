# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh as the screens ask for it (decision 0131): its plan, its jobs put together, and each
change undone or taken. The services are stand-ins (refreshed_for_tests.py)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from refreshed_for_tests import picture, release, tell
from test_refresh import TIDE, Curator, Made, album, made
from world_for_tests import ident

from gexis_curator import refreshing
from gexis_curator.apply import album_history
from gexis_curator.fresh import FRESH_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.limits import INTERVALS
from gexis_curator.refreshing import REFRESH_KEY

__all__ = ["made"]
AT = "/api/libraries/1/refresh"


async def refresh(curator: Curator, **body: Any) -> tuple[str, dict[str, Any]]:
    """One asked for and ended: its name, and what it came to."""
    asked = {"of": "all", "kinds": ["covers", "tags"], "mine": False, **body}
    group = str((await curator.post(AT, asked))["group"])
    await curator.idle()
    return group, await shown(curator, group)


async def shown(curator: Curator, group: str) -> dict[str, Any]:
    answer = await curator.client.get(f"{AT}/{group}")
    assert answer.status == 200, await answer.text()
    return dict(await answer.json())


def counted(run: dict[str, Any]) -> dict[str, tuple[int, int, int]]:
    return {k["kind"]: (k["new"], k["same"], k["kept"]) for k in run["kinds"]}


async def test_a_refresh_is_put_together_from_its_jobs(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 300))
    album(tmp_path / "music", "Neap", "Neap", ["One", "Two"], cover=picture(2, 700))
    tell(
        releases={
            ident("Tide"): release("Tide", ["Ebb", "Flow"]),
            ident("Neap"): release("Neap", ["One", "Two"]),
        },
        covers={ident("Tide"): [1, 900], ident("Neap"): [2, 700]},
    )
    curator = await made()
    await curator.identified("Tide", "Neap")
    planned = await curator.post(f"{AT}/plan", {"of": "all"})
    kinds = {k["kind"]: k for k in planned["kinds"]}
    assert list(kinds) == ["covers", "pictures", "biographies", "lyrics", "tags", "sound"]
    assert [(k["n"], k["unit"]) for k in kinds.values()] == [
        *((2, "album"), (1, "artist"), (1, "artist")),
        *((4, "track"), (2, "album"), (4, "track")),
    ]
    assert kinds["covers"]["from"] == ["Cover Art Archive"]
    assert kinds["lyrics"]["off"] == "Turned off in the library’s profile"
    # About as long as the limiter keeps LRCLIB apart: its own gap, not a number of the plan's.
    assert kinds["lyrics"]["seconds"] == round(4 * INTERVALS["lrclib.net"])
    before = curator.snapshot()
    tell(
        releases={
            ident("Tide"): release("Tide", ["Ebb", "Flood"], ids=[["Ebb", "Flow"]]),
            ident("Neap"): release("Neap", ["One", "Two"]),
        },
        covers={ident("Tide"): [1, 900], ident("Neap"): [2, 700]},
    )
    group, run = await refresh(curator)
    assert (run["state"], run["name"], run["done"], run["total"]) == (
        "done",
        "the whole library",
        4,
        4,
    )
    assert counted(run) == {"covers": (1, 1, 0), "tags": (1, 1, 0)}
    cover, tags = run["changes"]
    assert (cover["title"], cover["source"], cover["stands"]) == ("Tide", "Cover Art Archive", True)
    assert tags["rows"] == [{"field": "Track 2", "was": "Flow", "to": "Flood"}]
    small = await curator.client.get(cover["after"])
    assert (small.status, small.headers["Content-Type"]) == (200, "image/jpeg")
    assert (await curator.client.get("/api/refresh/pictures/" + "0" * 64 + ".jpg")).status == 404
    [covers, _] = [c for c in album_history(curator.apply, 1, "Tide") if c.get("refresh")][:2]
    assert covers["what"] in ("covers", "tags")
    assert (await (await curator.client.get(AT)).json())["group"] == group
    # One change goes back alone, and is taken again.
    await curator.post(f"{AT}/{group}/undo", {"id": cover["id"]})
    await curator.idle()
    assert [c["stands"] for c in (await shown(curator, group))["changes"]] == [False, True]
    assert (curator.root / "Tide" / "cover.jpg").read_bytes() == picture(1, 300)
    await curator.post(f"{AT}/{group}/use", {"id": cover["id"]})
    await curator.idle()
    run = await shown(curator, group)
    assert [c["stands"] for c in run["changes"]] == [True, True]
    assert counted(run) == {"covers": (1, 1, 0), "tags": (1, 1, 0)}
    # And all of it.
    await curator.post(f"{AT}/{group}/undo", {})
    await curator.idle()
    assert curator.snapshot() == before
    run = await shown(curator, group)
    assert (run["standing"], [c["stands"] for c in run["changes"]]) == (0, [False, False])
    assert (await curator.client.post(f"{AT}/{group}/undo", json={})).status == 409


async def test_what_the_user_chose_is_listed_and_can_be_replaced(
    made: Made, tmp_path: Path
) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 300))
    tell(releases={ident("Tide"): release("Tide", TIDE)}, covers={ident("Tide"): [1, 900]})
    curator = await made()
    await curator.identified("Tide")
    await curator.pick(picture(5, 400))
    group, run = await refresh(curator, of="album", folders=["Tide"], kinds=["covers"])
    assert (run["name"], counted(run)) == ("Tide", {"covers": (0, 0, 1)})
    [kept] = run["kept"]
    assert (kept["stands"], run["changes"]) == (False, [])
    await curator.post(f"{AT}/{group}/use", {"id": kept["id"]})
    await curator.idle()
    assert (curator.root / "Tide" / "cover.jpg").read_bytes() == picture(1, 900)
    # Taken, it is new and no longer kept; put back, it is kept again.
    run = await shown(curator, group)
    assert (run["kept"], counted(run)) == ([], {"covers": (1, 0, 0)})
    assert [(c["id"], c["stands"]) for c in run["changes"]] == [(kept["id"], True)]
    await curator.post(f"{AT}/{group}/undo", {"id": kept["id"]})
    await curator.idle()
    assert (curator.root / "Tide" / "cover.jpg").read_bytes() == picture(5, 400)
    run = await shown(curator, group)
    assert (run["changes"], counted(run)) == ([], {"covers": (0, 0, 1)})
    # Said beforehand, it is replaced at once.
    _, run = await refresh(curator, kinds=["covers"], mine=True)
    assert counted(run) == {"covers": (1, 0, 0)}


async def test_what_is_asked_of_a_refresh_is_checked(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 300))
    curator = await made()
    everything = {"of": "all", "kinds": ["covers"], "mine": False}
    nothing = {"of": "some", "folders": ["Gone"]}
    assert (await curator.client.post(f"{AT}/plan", json=nothing)).status == 409
    await curator.identified("Tide")
    for body, expected in (
        ({**everything, "of": "x"}, 422),
        ({**everything, "kinds": []}, 422),
        ({**everything, "kinds": ["x"]}, 422),
        ({**everything, "kinds": [["covers"]]}, 422),
        ({**everything, "of": "some", "folders": [["Tide"]]}, 422),
        ({**everything, "of": "some", "folders": ["Gone"]}, 409),
        ({**everything, "of": "artist", "artist": "x"}, 409),
        # Turned off, and nothing else asked.
        ({**everything, "kinds": ["lyrics"]}, 409),
    ):
        assert (await curator.client.post(AT, json=body)).status == expected, body
    assert (await (await curator.client.get(AT)).json())["group"] is None
    assert (await curator.client.get(f"{AT}/{'0' * 12}")).status == 404
    assert (await curator.client.get(f"{AT}/x")).status == 404
    group, _ = await refresh(curator, kinds=["tags"])
    for what, expected in (("x", 422), ("new:x:Tide", 422), ("new:cover:Gone", 409)):
        answer = await curator.client.post(f"{AT}/{group}/undo", json={"id": what})
        assert answer.status == expected, what
    # Another library's isn't this one's.
    assert (await curator.client.get(f"/api/libraries/2/refresh/{group}")).status == 404


async def test_a_refresh_can_be_stopped_and_is_forgotten(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 300))
    tell(releases={ident("Tide"): release("Tide", TIDE)}, covers={ident("Tide"): [1, 900]})
    curator = await made()
    await curator.identified("Tide")
    scheduler = curator.client.app[SCHEDULER_KEY]
    poke, scheduler.poke = scheduler.poke, lambda: None  # type: ignore[method-assign]
    asked = {"of": "all", "kinds": ["covers", "tags"], "mine": False}
    group = (await curator.post(AT, asked))["group"]
    run = await shown(curator, group)
    assert (run["state"], {k["state"] for k in run["kinds"]}) == ("going", {"waiting"})
    # Nothing of one that goes on is undone.
    assert (await curator.client.post(f"{AT}/{group}/undo", json={})).status == 409
    scheduler.poke = poke  # type: ignore[method-assign]
    await curator.post(f"{AT}/{group}/stop", {})
    await curator.idle()
    run = await shown(curator, group)
    assert (run["state"], run["changes"]) == ("stopped", [])
    store = curator.client.app[FRESH_KEY]
    group, _ = await refresh(curator)
    assert list(store.pictures.iterdir())
    store.tidy(now=4e9)
    assert (await curator.client.get(f"{AT}/{group}")).status == 404
    assert not list(store.pictures.iterdir())


def changed(**more: Any) -> dict[str, Any]:
    """Tide, dated anew and with another label."""
    return {ident("Tide"): release("Tide", TIDE, date="2005-06-07", label="Another", **more)}


async def test_a_change_and_what_stayed_of_one_album_are_two_things(
    made: Made, tmp_path: Path
) -> None:
    """Each undone and taken by itself; and what was typed stays unless it is asked for."""
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(releases={ident("Tide"): release("Tide", TIDE)})
    curator = await made()
    await curator.identified("Tide")
    await curator.post(
        "/api/libraries/1/edit",
        {"folders": ["Tide"], "album": {"label": "Mine"}, "write": True},
    )
    await curator.idle()
    before = curator.snapshot()
    tell(releases=changed())
    group, run = await refresh(curator, kinds=["tags"])
    [new], [kept] = run["changes"], run["kept"]
    assert (new["id"], kept["id"]) == ("new:tags:Tide", "kept:tags:Tide")
    assert (new["stands"], kept["stands"], curator.tag("label")) == (True, False, ["Mine"] * 2)
    await curator.post(f"{AT}/{group}/undo", {"id": new["id"]})
    await curator.idle()
    # Taken once more: the date alone.
    await curator.post(f"{AT}/{group}/use", {"id": new["id"]})
    await curator.idle()
    assert (curator.tag("year"), curator.tag("label")) == ([2005] * 2, ["Mine"] * 2)
    await curator.post(f"{AT}/{group}/use", {"id": kept["id"]})
    await curator.idle()
    run = await shown(curator, group)
    assert [(c["id"], c["stands"]) for c in run["changes"]] == [
        (new["id"], True),
        (kept["id"], True),
    ]
    assert run["kept"] == []
    assert curator.tag("label") == ["Another"] * 2
    # The date goes back from under it, and the label stays.
    await curator.post(f"{AT}/{group}/undo", {"id": new["id"]})
    await curator.idle()
    assert (curator.tag("year"), curator.tag("label")) == ([2001] * 2, ["Another"] * 2)
    await curator.post(f"{AT}/{group}/undo", {})
    await curator.idle()
    assert curator.snapshot() == before


async def test_an_album_renamed_since_is_the_same_one(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 300))
    tell(releases={ident("Tide"): release("Tide", TIDE)}, covers={ident("Tide"): [1, 900]})
    curator = await made()
    await curator.identified("Tide")
    await curator.pick(picture(5, 400))
    group, run = await refresh(curator, kinds=["covers"])
    [kept] = run["kept"]
    asked = {"folders": ["Tide"], "album": {}, "rename": True}
    rename = (await curator.post("/api/libraries/1/edit", asked))["job"]["id"]
    await curator.idle()
    assert not (curator.root / "Tide").exists()
    [folder] = [p.name for p in (curator.root / "Aldo").iterdir()]
    run = await shown(curator, group)
    assert (run["kept"][0]["title"], run["kept"][0]["artist"]) == ("Tide", "Aldo")
    await curator.post(f"{AT}/{group}/use", {"id": kept["id"]})
    await curator.idle()
    assert (curator.root / "Aldo" / folder / "cover.jpg").read_bytes() == picture(1, 900)
    assert (await shown(curator, group))["changes"][0]["stands"] is True
    # The rename taken back from under a refresh made since: it is known by the old folder.
    group, run = await refresh(curator, kinds=["tags"])
    tell(releases=changed(), covers={ident("Tide"): [1, 900]})
    group, run = await refresh(curator, kinds=["tags"])
    assert run["changes"][0]["stands"]
    await curator.undo(rename)
    assert (curator.root / "Tide").is_dir()
    run = await shown(curator, group)
    assert [(c["title"], c["stands"], c["can"]) for c in run["changes"]] == [("Tide", True, True)]
    await curator.post(f"{AT}/{group}/undo", {"id": run["changes"][0]["id"]})
    await curator.idle()
    assert (await shown(curator, group))["changes"][0]["stands"] is False


async def test_what_cant_be_undone_any_more_still_stands(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 300))
    tell(releases={ident("Tide"): release("Tide", TIDE)}, covers={ident("Tide"): [1, 900]})
    curator = await made()
    await curator.identified("Tide")
    group, _ = await refresh(curator, kinds=["covers"])
    curator.apply.undo.clear(set())
    run = await shown(curator, group)
    assert [(c["stands"], c["can"]) for c in run["changes"]] == [(True, False)]
    assert run["standing"] == 0
    assert (await curator.client.post(f"{AT}/{group}/undo", json={})).status == 409


async def test_one_stopped_goes_on_until_the_album_at_work_is_done(
    made: Made, tmp_path: Path
) -> None:
    """Its job is cancelled at once, and what it was writing then is still to come."""
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 300))
    tell(releases={ident("Tide"): release("Tide", TIDE)}, covers={ident("Tide"): [1, 900]})
    curator = await made()
    await curator.identified("Tide")
    group, _ = await refresh(curator, kinds=["covers"])
    app = curator.client.app
    assert app is not None
    scheduler, found = app[SCHEDULER_KEY], app[REFRESH_KEY].store.run(group)
    assert found is not None
    [job] = found[1]["jobs"].values()
    scheduler.jobs.conn.execute("UPDATE jobs SET state = 'cancelled' WHERE id = ?", (job,))
    scheduler.under_way.add(job)
    assert (await shown(curator, group))["state"] == "going"
    refused = await curator.client.post(f"{AT}/{group}/undo", json={})
    assert (refused.status, (await refused.json())["error"]) == (409, "running")
    scheduler.under_way.discard(job)
    run = await shown(curator, group)
    assert (run["state"], run["standing"]) == ("stopped", 1)


async def test_several_used_at_once_are_all_kept(
    made: Made, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    curator = await made()
    app = curator.client.app
    assert app is not None
    service, group = app[REFRESH_KEY], "0" * 12
    jobs = iter(range(100, 200))
    monkeypatch.setattr(service, "start", lambda _lib, _f, _w, kinds, *_: {kinds[0]: next(jobs)})
    said = {"of": "all", "name": "", "mine": False, "kinds": ["pictures"]}
    service.store.keep_run(group, 1, {**said, "jobs": {"pictures": 1}, "uses": []})
    ids = [f"new:picture:{n}" for n in range(3)]
    await asyncio.gather(*(curator.post(f"{AT}/{group}/use", {"id": i}) for i in ids))
    found = service.store.run(group)
    assert found is not None
    assert sorted(u["id"] for u in found[1]["uses"]) == ids


async def test_each_kind_is_listed_however_many_there_are(
    made: Made, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first of each, and how many can be undone, listed or not."""
    for n in ("Tide", "Neap"):
        album(tmp_path / "music", n, n, TIDE)
    tell(releases={ident(n): release(n, TIDE) for n in ("Tide", "Neap")})
    curator = await made()
    await curator.identified("Tide", "Neap")
    before = curator.snapshot()
    tell(
        releases={ident(n): release(n, TIDE, date="2005-06-07") for n in ("Tide", "Neap")},
        covers={ident("Tide"): [1, 900], ident("Neap"): [2, 900]},
    )
    monkeypatch.setattr(refreshing, "MOST", 1)
    group, run = await refresh(curator)
    assert [c["kind"] for c in run["changes"]] == ["covers", "tags"]
    assert (run["more"], run["standing"]) == (2, 4)
    await curator.post(f"{AT}/{group}/undo", {})
    await curator.idle()
    assert (await shown(curator, group))["standing"] == 0 and curator.snapshot() == before


async def test_what_a_job_wrote_is_worked_out_once_however_many_entries(
    made: Made, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Many entries of one job must not each work out the job's records again: the sheet
    would grow with the square of the albums."""
    for n in ("Tide", "Neap", "Ebb"):
        album(tmp_path / "music", n, n, TIDE)
    tell(releases={ident(n): release(n, TIDE) for n in ("Tide", "Neap", "Ebb")})
    curator = await made()
    await curator.identified("Tide", "Neap", "Ebb")
    tell(releases={ident(n): release(n, TIDE, date="2005-06-07") for n in ("Tide", "Neap", "Ebb")})
    group, run = await refresh(curator)
    assert len(run["changes"]) >= 3
    service, calls = curator.client.app[REFRESH_KEY], list[int]()
    real = service._written

    def counting(job: int) -> Any:
        calls.append(job)
        return real(job)

    monkeypatch.setattr(service, "_written", counting)
    await shown(curator, group)
    assert len(calls) == len(set(calls)) <= 2
