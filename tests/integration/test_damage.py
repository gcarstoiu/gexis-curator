# SPDX-License-Identifier: GPL-3.0-or-later
"""Damaged music before it goes into a library (decisions 0125 and 0127): what the user chooses for
a level of damage, an album or a file, and that no way into the library takes what is set aside or
waits for a choice."""

import csv
import io
from pathlib import Path
from typing import Any

from sounds_for_tests import mp3
from test_health import WHOLE, track
from test_unread import Client, ClientMaker, posted, rows, said, service

from gexis_curator import damage
from gexis_curator.app import JOBS_KEY

# How much of 100 seconds is there: a hardly, a probably and a clearly heard end.
ENDS = {1: 98.6, 2: 95.0, 3: 60.0}


def cut(path: Path, grade: int) -> None:
    data = path.read_bytes()
    path.write_bytes(data[: round(len(data) * ENDS[grade] / 100)])


def music(root: Path) -> None:
    """Three albums, each with one file damaged so much; one whole; and a folder of loose tracks."""
    for grade, album in ((1, "Hardly"), (2, "Probably"), (3, "Clearly"), (0, "Whole")):
        for n in (1, 2, 3):
            path = root / "Band" / album / f"0{n}.mp3"
            track(path, n, mp3(100) if n == 2 else WHOLE, album=album, release=None)
            if n == 2 and grade:
                cut(path, grade)
    for n in range(1, 7):
        path = root / "Loose" / f"0{n}.mp3"
        track(path, n, mp3(100), album=f"Album {n}", release=None)
        if n < 4:
            cut(path, n)


async def shown(client: Client, number: int = 1) -> dict[str, Any]:
    return await said(client, f"/api/libraries/{number}/damage")


async def happens(client: Client) -> dict[str, tuple[str, list[int]]]:
    """What happens to each damaged album, and where its files that are set aside stand."""
    return {r["folder"]: (r["how"], r["aside"]) for r in (await shown(client))["rows"]}


async def files(client: Client, folder: str) -> dict[str, str | None]:
    found = (await said(client, f"/api/libraries/1/damage?folder={folder}"))["files"]
    return {f["name"]: f["how"] for f in found}


async def level(client: Client, grade: int, how: str) -> int:
    body = {"level": grade, "how": how}
    return (await posted(client, "/api/libraries/1/damage/levels", body))[0]


async def choose(client: Client, folder: str, **what: Any) -> int:
    body = {"folder": folder, **what}
    return (await posted(client, "/api/libraries/1/damage/choices", body))[0]


async def test_a_level_of_damage(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """Nothing is chosen to begin with; then an album goes by its worst file, and of loose
    tracks only the damaged ones are set aside."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    found = await shown(client)
    assert (found["levels"], found["goes"]) == ({}, "copy")
    assert found["grades"] == {"1": 2, "2": 2, "3": 2, "4": 0}
    assert found["albums"] == {"1": 1, "2": 1, "3": 2, "4": 0}
    # The worst first.
    assert [(r["folder"], r["worst"], r["at"], r["tracks"]) for r in found["rows"]] == [
        ("Band/Clearly", 3, [2], 3),
        ("Loose", 3, [1, 2, 3], 6),
        ("Band/Probably", 2, [2], 3),
        ("Band/Hardly", 1, [2], 3),
    ]
    assert {r["how"] for r in found["rows"]} == {"waits"}
    assert await files(client, "Loose") == dict.fromkeys(("01.mp3", "02.mp3", "03.mp3"))
    assert await level(client, 1, "copy") == 200
    assert await level(client, 2, "tracks") == 200
    assert await level(client, 3, "release") == 200
    assert await happens(client) == {
        "Band/Clearly": ("release", []),
        "Band/Probably": ("tracks", [2]),
        "Band/Hardly": ("copy", []),
        # File by file: the one that is hardly heard goes, as its level does.
        "Loose": ("tracks", [2, 3]),
    }
    assert (await shown(client))["levels"] == {"1": "copy", "2": "tracks", "3": "release"}
    for body in ({"level": 5, "how": "copy"}, {"level": 1, "how": "waits"}):
        assert (await posted(client, "/api/libraries/1/damage/levels", body))[0] == 422
    # Identify's rows say it too.
    row = (await rows(client))["Loose"]
    assert row["damage"] == {"files": 3, "worst": 3, "how": "tracks", "aside": 2}
    assert (await rows(client))["Band/Whole"]["damage"] is None


async def test_the_one_level_of_before(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """Release candidate 34 set aside from one level on: where the user had chosen it, it holds."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    of = client.app[damage.DAMAGE_KEY]
    of.settings.put(damage.BEFORE, {"1": 3})
    assert of.levels(1) == {1: "copy", 2: "copy", 3: "release", 4: "release"}
    of.choose_level(1, 2, "tracks")
    assert of.levels(1) == {1: "copy", 2: "tracks", 3: "release", 4: "release"}


async def test_one_album_or_one_file(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    assert await level(client, 3, "release") == 200
    assert await choose(client, "Band/Clearly", how="tracks") == 200
    assert (await happens(client))["Band/Clearly"] == ("tracks", [2])
    # Another level is chosen: what was chosen for the album stands.
    assert await level(client, 3, "copy") == 200
    assert (await happens(client))["Band/Clearly"] == ("tracks", [2])
    assert await choose(client, "Loose", how="release") == 200
    assert (await happens(client))["Loose"] == ("release", [])
    # One file of it goes: from then on it goes by its files.
    assert await choose(client, "Loose", name="03.mp3", aside=False) == 200
    assert await files(client, "Loose") == {"01.mp3": "aside", "02.mp3": "aside", "03.mp3": "copy"}
    for name in ("01.mp3", "02.mp3"):
        assert await choose(client, "Loose", name=name, aside=False) == 200
    assert (await happens(client))["Loose"] == ("copy", [])
    # By its level again.
    assert await choose(client, "Band/Clearly") == 200
    assert (await happens(client))["Band/Clearly"] == ("copy", [])
    # Of an album nothing was chosen for, the others go.
    assert await choose(client, "Band/Probably", name="02.mp3", aside=True) == 200
    assert (await happens(client))["Band/Probably"] == ("tracks", [2])
    # Only for what is damaged there is a choice.
    for body in ({"folder": "Band/Whole"}, {"folder": "Loose", "name": "05.mp3", "aside": True}):
        assert (await posted(client, "/api/libraries/1/damage/choices", body))[0] == 409
    assert await choose(client, "Loose", how="some") == 422
    assert await choose(client, "Loose", name="01.mp3") == 422
    # A whole file in its place ends it, whatever was chosen.
    path = tmp_path / "share" / "old" / "Band" / "Probably" / "02.mp3"
    track(path, 2, mp3(100), album="Probably", release=None)
    await posted(client, "/api/libraries/1/scan", {})
    assert "Band/Probably" not in await happens(client)


async def test_what_goes_into_the_library(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    for grade, album in ((1, "Hardly"), (3, "Clearly")):
        for n in (1, 2):
            path = old / "Band" / album / f"0{n}.mp3"
            track(path, n, mp3(100), album=album, release=f"release-{album}")
        cut(old / "Band" / album / "02.mp3", grade)
    client = await service(aiohttp_client, tmp_path)

    async def of() -> tuple[int, int, int]:
        [found] = (await said(client, "/api/libraries/2/sources"))["sources"]
        return found["ready"], found["aside"], found["waits"]

    def there() -> list[str]:
        return sorted(p.stem for p in new.rglob("*.mp3"))

    # Nothing goes that waits for a choice, nor what is set aside, named or not.
    assert await of() == (0, 0, 2)
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 409
    assert await level(client, 1, "copy") == 200
    assert await level(client, 3, "release") == 200
    assert await of() == (1, 1, 0)
    asked = {"folders": ["Band/Clearly"]}
    assert (await posted(client, "/api/libraries/1/move", asked))[0] == 409
    plan = await said(client, "/api/libraries/1/move")
    assert (plan["ready"], plan["hurt"]) == (["Band/Hardly"], ["Band/Hardly"])
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    assert len(there()) == 2
    # There, it says so; here, it is no more to choose about.
    albums = (await said(client, "/api/libraries/2/albums"))["albums"]
    assert [(a["hurt"], a["of"]) for a in albums] == [(1, 0)]
    assert list(await happens(client)) == ["Band/Clearly"]
    # Without its damaged file, which stays where it is, and the library says of how many.
    assert await choose(client, "Band/Clearly", how="tracks") == 200
    assert (await said(client, "/api/libraries/1/move"))["without"] == {"Band/Clearly": 1}
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    assert len(there()) == 3
    assert (old / "Band" / "Clearly" / "02.mp3").is_file()
    albums = (await said(client, "/api/libraries/2/albums"))["albums"]
    assert {(a["files"], a["hurt"], a["of"]) for a in albums} == {(2, 1, 0), (1, 0, 2)}
    left = (await said(client, "/api/libraries/1/left"))["files"]
    assert [(f["file"], f["why"], f["of"]) for f in left] == [("02.mp3", "aside", None)]


async def test_a_file_that_cant_be_opened_stays(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Nothing can be written to it: whatever is chosen, the rest of its album goes without it."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    for n in (1, 2):
        track(old / "Band" / "Tide" / f"0{n}.mp3", n, WHOLE, album="Tide")
    (old / "Band" / "Tide" / "03.mp3").write_bytes(b"\0" * 5000)
    client = await service(aiohttp_client, tmp_path)
    assert await happens(client) == {"Band/Tide": ("waits", [])}
    assert await level(client, 4, "copy") == 200
    assert await happens(client) == {"Band/Tide": ("copy", [3])}
    [found] = (await said(client, "/api/libraries/1/damage?folder=Band/Tide"))["files"]
    assert (found["how"], found["stays"]) == ("aside", True)
    # The sheet says it once: among the files left behind.
    plan = await said(client, "/api/libraries/1/move")
    assert (plan["without"], [left["file"] for left in plan["behind"]]) == ({}, ["03.mp3"])
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    assert len(list(new.rglob("*.mp3"))) == 2
    [album] = (await said(client, "/api/libraries/2/albums"))["albums"]
    assert (album["files"], album["of"]) == (2, 3)


async def test_a_release_isnt_used_for_an_album_held_back(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Using a release copies the album at once: by hand, for many, or by itself for those the
    curator is sure of."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, load="identify")
    found = {f: r["proposal"] for f, r in (await rows(client)).items() if r["state"] == "sure"}
    assert {"Band/Clearly", "Band/Whole"} <= found.keys()
    status, body = await posted(client, f"/api/proposals/{found['Band/Clearly']}/use", {})
    assert (status, body["error"]) == (409, "damaged")
    many = {"proposals": [found["Band/Clearly"]]}
    assert (await posted(client, "/api/libraries/1/use", many))[1]["error"] == "damaged"
    many = {"proposals": [found["Band/Clearly"], found["Band/Whole"]]}
    status, body = await posted(client, "/api/libraries/1/use", many)
    assert (status, body["albums"], body["held"]) == (202, 1, 1)
    assert [u["subject"] for u in client.app[JOBS_KEY].results(body["job"]["id"])] == ["Band/Whole"]
    # Chosen to go all the same, it does.
    assert await choose(client, "Band/Clearly", how="copy") == 200
    assert (await posted(client, f"/api/proposals/{found['Band/Clearly']}/use", {}))[0] == 202


async def test_a_check_of_all_that_no_check_has_played(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    assert (await shown(client))["unplayed"] == 5
    ask = {"folders": [], "which": "unplayed"}
    status, about = await posted(client, "/api/libraries/1/health/about", ask)
    assert (status, about["albums"], about["files"]) == (200, 5, 18)
    await posted(client, "/api/libraries/1/health", {"folders": ["Band/Whole"]})
    assert (await shown(client))["unplayed"] == 4
    status, body = await posted(client, "/api/libraries/1/health", ask)
    assert (status, body["albums"]) == (202, 4)
    job = client.app[JOBS_KEY].get(body["job"]["id"])
    assert job is not None and job["outcomes"] == {"hurt": 4}
    now = await shown(client)
    assert (now["unplayed"], now["played"], now["files"]) == (0, 18, 18)
    assert (await posted(client, "/api/libraries/1/health", ask))[0] == 422


async def test_the_list_of_damaged_files(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """To look for whole copies with, in any spreadsheet."""
    music(tmp_path / "share" / "old")
    odd = tmp_path / "share" / "old" / "=Sum" / "01.mp3"
    track(odd, 1, mp3(100), album="Sum", release=None)
    cut(odd, 3)
    client = await service(aiohttp_client, tmp_path)
    assert await choose(client, "Band/Clearly", how="tracks") == 200
    answer = await client.get("/api/libraries/1/damage/list")
    assert answer.headers["Content-Type"].startswith("text/csv")
    every = list(csv.DictReader(io.StringIO((await answer.text()).lstrip("\ufeff"))))
    assert len(every) == 7
    [clearly] = [r for r in every if r["Folder"] == "Band/Clearly"]
    assert clearly["File"] == "02.mp3" and clearly["What happens to it"] == "set aside"
    assert clearly["How it sounds"] == "Clearly audible"
    assert clearly["What is wrong"] == "Stops early: 1:00 of 1:40 are there."
    assert {r["What happens to it"] for r in every} == {"set aside", "not chosen yet"}
    # A name that a spreadsheet would take for a formula isn't one.
    assert [r["Folder"] for r in every if "Sum" in r["Folder"]] == ["'=Sum"]


async def test_in_a_library_of_its_own_there_is_nothing_to_choose(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Nothing goes anywhere from there: what is damaged is told, and that is all."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, "inplace")
    assert (await shown(client))["goes"] is None
    assert client.app[damage.DAMAGE_KEY].marks(1) == damage.Marks()
    assert (await rows(client))["Band/Clearly"]["damage"]["how"] is None


async def test_a_changed_proposal_reads_no_tags_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """What the files say is worked out once; a change to a proposal asks only the proposals."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    of = client.app[damage.DAMAGE_KEY]
    read = []
    shapes = of._shapes

    def counted(*args: Any) -> Any:
        read.append(args[1])
        return shapes(*args)

    of._shapes = counted  # type: ignore[method-assign,assignment]
    first = of.albums(1)
    assert len(read) == 1 and first
    # What is handed out is the asker's own (F8 point 2).
    shown = of.albums(1)
    shown.clear()
    assert of.albums(1) == first
    of.matches.proposals.told(1)
    of.matches.proposals.conn.execute("UPDATE proposals SET updated = updated || ''")
    assert of.albums(1) == first
    assert len(read) == 1
    # The files changing, they are read again.
    of.libraries.touched(1)
    assert of.albums(1) == first
    assert len(read) == 2


async def test_an_album_whose_files_are_gone_is_left_out(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """A library removed while its lists are read: its files are gone by the second statement."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    of = client.app[damage.DAMAGE_KEY]
    of._shapes = lambda *_: (frozenset(), {})  # type: ignore[method-assign]
    assert of.albums(1) == {}
