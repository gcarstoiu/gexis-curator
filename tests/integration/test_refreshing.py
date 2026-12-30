# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh as the screens ask for it (decision 0131): its plan, its jobs put together, and each
change undone or taken. The services are stand-ins (refreshed_for_tests.py)."""

from pathlib import Path
from typing import Any

from refreshed_for_tests import picture, release, tell
from test_refresh import TIDE, Curator, Made, album, made
from world_for_tests import ident

from gexis_curator.apply import album_history
from gexis_curator.fresh import FRESH_KEY
from gexis_curator.jobs import SCHEDULER_KEY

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
    assert not any(c["stands"] for c in (await shown(curator, group))["changes"])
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
    assert (await shown(curator, group))["kept"][0]["stands"] is True
    await curator.post(f"{AT}/{group}/undo", {"id": kept["id"]})
    await curator.idle()
    assert (curator.root / "Tide" / "cover.jpg").read_bytes() == picture(5, 400)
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
    for what, expected in (("x", 422), ("cover:Gone", 409)):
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
