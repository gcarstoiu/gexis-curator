# SPDX-License-Identifier: GPL-3.0-or-later
"""Damaged music before it goes into a library (decision 0125): what marks an album, what the user
marks by hand, and that no way into the library takes what is marked."""

import csv
import io
from pathlib import Path
from typing import Any

from sounds_for_tests import mp3
from test_health import WHOLE, listed, track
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


async def marked(client: Client) -> dict[str, tuple[str, int]]:
    return {r["folder"]: (r["marked"], r["names"]) for r in (await shown(client))["rows"]}


async def names(client: Client, folder: str) -> list[str]:
    files = (await said(client, f"/api/libraries/1/damage?folder={folder}"))["files"]
    return [f["name"] for f in files if f["marked"]]


async def mark(client: Client, folder: str, **how: Any) -> int:
    body = {"folders": [folder], **how}
    return (await posted(client, "/api/libraries/1/damage/marks", body))[0]


async def test_what_is_marked_by_itself(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """An album as a whole, of loose tracks each by itself, from what is probably heard on."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    found = await shown(client)
    assert (found["from"], found["goes"]) == (2, "copy")
    assert found["grades"] == {"1": 2, "2": 2, "3": 2, "4": 0}
    # The worst first.
    assert [(r["folder"], r["worst"], r["damaged"], r["tracks"]) for r in found["rows"]] == [
        ("Band/Clearly", 3, 1, 3),
        ("Loose", 3, 3, 6),
        ("Band/Probably", 2, 1, 3),
        ("Band/Hardly", 1, 1, 3),
    ]
    assert await marked(client) == {
        "Band/Clearly": ("all", 0),
        "Band/Probably": ("all", 0),
        "Band/Hardly": ("none", 0),
        "Loose": ("tracks", 2),
    }
    assert found["marked"] == {"albums": 2, "files": 2}
    assert await names(client, "Loose") == ["02.mp3", "03.mp3"]
    # The least that marks is the user's to choose.
    for least, albums, files in ((1, 3, 3), (3, 1, 1)):
        assert (await posted(client, "/api/libraries/1/damage/from", {"from": least}))[0] == 200
        assert (await shown(client))["marked"] == {"albums": albums, "files": files}
    for wrong in (0, 4, 9):
        assert (await posted(client, "/api/libraries/1/damage/from", {"from": wrong}))[0] == 422
    # Identify's rows say it too.
    row = (await rows(client))["Band/Clearly"]
    assert row["damage"] == {"files": 1, "worst": 3, "marked": "all"}
    assert (await rows(client))["Band/Whole"]["damage"] is None


async def test_what_the_user_marks(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    assert await mark(client, "Band/Clearly", how="tracks") == 200
    assert (await marked(client))["Band/Clearly"] == ("tracks", 1)
    assert await mark(client, "Loose", how="all") == 200
    assert (await marked(client))["Loose"] == ("all", 0)
    # One file less of a folder marked whole: it is marked by its files from then on.
    assert await mark(client, "Loose", name="03.mp3", on=False) == 200
    assert await names(client, "Loose") == ["01.mp3", "02.mp3"]
    assert await mark(client, "Loose", name="03.mp3", on=True) == 200
    assert await names(client, "Loose") == ["01.mp3", "02.mp3", "03.mp3"]
    # None of it; and as it would be by itself again.
    assert await mark(client, "Loose", how="none") == 200
    assert (await marked(client))["Loose"] == ("none", 0)
    assert await mark(client, "Loose") == 200
    assert await names(client, "Loose") == ["02.mp3", "03.mp3"]
    # Only what is damaged can be marked.
    for body in ({"folders": ["Band/Whole"]}, {"folders": ["Loose"], "name": "05.mp3"}):
        assert (await posted(client, "/api/libraries/1/damage/marks", body))[0] == 409
    assert await mark(client, "Loose", how="some") == 422
    # A whole file in its place takes the mark off, though the user made it.
    assert await mark(client, "Band/Clearly", how="all") == 200
    path = tmp_path / "share" / "old" / "Band" / "Clearly" / "02.mp3"
    track(path, 2, mp3(100), album="Clearly", release=None)
    await posted(client, "/api/libraries/1/scan", {})
    assert "Band/Clearly" not in await marked(client)


async def test_nothing_marked_goes_into_the_library(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    for grade, album in ((1, "Hardly"), (3, "Clearly")):
        for n in (1, 2):
            track(old / "Band" / album / f"0{n}.mp3", n, mp3(100), album=album)
        cut(old / "Band" / album / "02.mp3", grade)
    client = await service(aiohttp_client, tmp_path)
    plan = await said(client, "/api/libraries/1/move")
    assert (plan["ready"], plan["marked"]) == (["Band/Hardly"], ["Band/Clearly"])
    assert plan["hurt"] == ["Band/Hardly"]
    [source] = (await said(client, "/api/libraries/2/sources"))["sources"]
    assert (source["ready"], source["marked"]) == (1, 1)

    def there() -> list[str]:
        return sorted(p.stem for p in new.rglob("*.mp3"))

    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    assert len(there()) == 2
    # Named by the request, it isn't taken either; nor is there anything else to take.
    asked = {"folders": ["Band/Clearly"]}
    assert (await posted(client, "/api/libraries/1/move", asked))[0] == 409
    # Marked by its damaged file alone, it goes without that one, which stays where it is.
    assert await mark(client, "Band/Clearly", how="tracks") == 200
    assert (await said(client, "/api/libraries/1/move"))["without"] == {"Band/Clearly": 1}
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    assert len(there()) == 3
    assert (old / "Band" / "Clearly" / "02.mp3").is_file()


async def test_the_user_can_have_them_go_all_the_same(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    for n in (1, 2):
        track(old / "Band" / "Clearly" / f"0{n}.mp3", n, mp3(100), album="Clearly")
    cut(old / "Band" / "Clearly" / "02.mp3", 3)
    client = await service(aiohttp_client, tmp_path)
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 409
    assert (await posted(client, "/api/libraries/1/move", {"marked": True}))[0] == 202
    assert len(list(new.rglob("*.mp3"))) == 2
    # It is as damaged there, and told of.
    assert list((await listed(client, number=2)).values()) == [
        "Stops early: 1:00 of 1:40 are there."
    ]


async def test_a_release_isnt_used_for_a_marked_album(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Using a release copies the album at once: by hand, for many, or by itself for those the
    curator is sure of."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, load="identify")
    found = {f: r["proposal"] for f, r in (await rows(client)).items() if r["state"] == "sure"}
    assert {"Band/Clearly", "Band/Whole"} <= found.keys()
    status, body = await posted(client, f"/api/proposals/{found['Band/Clearly']}/use", {})
    assert (status, body["error"]) == (409, "marked")
    assert (
        body["message"].startswith("That album is marked as damaged")
        or damage.MARKED[1:20] in (body["message"])
    )
    many = {"proposals": [found["Band/Clearly"]]}
    assert (await posted(client, "/api/libraries/1/use", many))[1]["error"] == "marked"
    many = {"proposals": [found["Band/Clearly"], found["Band/Whole"]]}
    status, body = await posted(client, "/api/libraries/1/use", many)
    assert (status, body["albums"], body["marked"]) == (202, 1, 1)
    assert [u["subject"] for u in client.app[JOBS_KEY].results(body["job"]["id"])] == ["Band/Whole"]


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

    async def table(query: str = "") -> list[dict[str, str]]:
        answer = await client.get(f"/api/libraries/1/damage/list{query}")
        assert answer.headers["Content-Type"].startswith("text/csv")
        return list(csv.DictReader(io.StringIO((await answer.text()).lstrip("\ufeff"))))

    every = await table()
    assert len(every) == 7
    [clearly] = [r for r in every if r["Folder"] == "Band/Clearly"]
    assert clearly["File"] == "02.mp3" and clearly["Marked"] == "yes"
    assert clearly["How it sounds"] == "Clearly audible"
    assert clearly["What is wrong"] == "Stops early: 1:00 of 1:40 are there."
    # A name that a spreadsheet would take for a formula isn't one.
    assert [r["Folder"] for r in every if "Sum" in r["Folder"]] == ["'=Sum"]
    assert {r["Marked"] for r in await table("?marked=1")} == {"yes"}


async def test_in_a_library_of_its_own_nothing_is_marked(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Nothing goes anywhere from there: what is damaged is told, and that is all."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, "inplace")
    assert (await shown(client))["goes"] is None
    assert client.app[damage.DAMAGE_KEY].marks(1) == damage.Marks()
    assert (await rows(client))["Band/Clearly"]["damage"]["marked"] == "none"
