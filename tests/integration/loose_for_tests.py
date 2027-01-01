# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of loose tracks, and what is asked of it, for the tests of sorting it out."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient
from kinds_for_tests import DISCS
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.sorting import SORT_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
# What Identify's rows of the folder say (brief): an album of its own, two single songs, and one
# no one knows.
SUMMARY = {"rows": [("Whole", "album", 3, 4)], "ready": 2, "look": 1}
# The album each song but the last is from, as the stand-in names them.
FROM = ("Whole", "Whole", "Whole", "Album 3", "Album 4")
# What the row says once all but the one no one knew went.
LEFT = {"rows": [], "look": 1, "went": 5}
WHOLE = [["release-Whole", ["0.mp3", "1.mp3", "2.mp3"]]]
PASSWORD = "a fairly long test passphrase"


async def started(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    mode: str = "inplace",
    at: str = "music",
    folder: str = "Many",
) -> Client:
    """The folder in a library cleaned where it is, or in one that goes into tmp_path/new. In
    Discs the files lie in two disc folders."""
    for n in range(6):
        path = tmp_path / at / folder / (DISCS[n] if folder == "Discs" else f"{n}.mp3")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SILENCE, path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"Song {n}", f"Album {n}", f"Artist {n}"
        media.save()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "music",))

    async def fine(_password: str) -> bool:
        return False

    fakes = {"match": "match", "songs": "songs", "song": "song", "song-tags": "song_tags"}
    fakes["versions"] = "versions"
    kinds = {**jobs.KINDS, **{k: f"kinds_for_tests:fake_{v}" for k, v in fakes.items()}}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=fine, kinds=kinds)
    )
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    body = {"folder": str(tmp_path / at), "mode": mode, "players": ["lyrion"]}
    if mode != "inplace":
        (tmp_path / "music" / "new").mkdir()
        body.update(folder=str(tmp_path / "music" / "old"), copy_to=str(tmp_path / "music" / "new"))
    await client.post("/api/libraries", json={**body, "load": "load"})
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def brief(row: Mapping[str, Any]) -> dict[str, Any]:
    """What a folder's rows say, without what is nought."""
    said = row["loose"]
    if "piles" not in said:
        return dict(said)
    counted = ("went", "already", "twice", "left", "aside", "on", "taken")
    return {
        "rows": [(p["key"], p["kind"], p["has"], p["of"]) for p in said["piles"]],
        **{k: n for k in ("ready", "look") if (n := (said["loose"] or {}).get(k))},
        **{k: said[k] for k in counted if said.get(k)},
    }


async def wrote(client: Client, number: int, **what: Any) -> tuple[int, dict[str, Any]]:
    """Some of a folder's songs written as told, whatever its rows are: albums, each a release
    with its files; singles, each with its way; and those taken along."""
    service = client.app[SORT_KEY]
    found = service.matches.proposals.get(number)
    assert found is not None
    library = service.apply.libraries.found(found["library"])
    of = service.book.folder(found)
    assert library is not None and of is not None
    singles = {f: [s["way"], s["album"]] for f, s in (what.get("singles") or {}).items()}
    spec = {"along": [], "homes": [], "twice": [], "albums": [], **what, "singles": singles}
    spec["albums"] = [[*album, None][:3] for album in spec["albums"]]
    job = service.ask(library, {str(found["folder"]): (number, spec)})
    client.app[SCHEDULER_KEY].poke()
    await idle(client)
    return job, service.apply.jobs.result(job, str(found["folder"])) or {}


async def row(client: Client) -> dict[str, Any]:
    rows = (await (await client.get("/api/libraries/1/matches")).json())["rows"]
    return next(r for r in rows if r["folder"] == "Many")


def held(folder: Path) -> dict[str, tuple[Any, ...]]:
    """Every audio file under a folder: its title, album, album artist, number and whether it
    is a collection's."""
    out = {}
    for path in sorted(folder.rglob("*.mp3")):
        m = MediaFile(str(path))
        out[path.relative_to(folder).as_posix()] = (
            m.title,
            m.album,
            m.albumartist,
            m.track,
            bool(m.comp),
            m.mb_albumid,
        )
    return out


class Away:
    """The folder in one that music is copied or moved from, and what is asked of it."""

    def __init__(self, client: Client, tmp_path: Path, folder: str = "Many") -> None:
        self.client, self.folder = client, folder
        self.old, self.new = tmp_path / "music" / "old", tmp_path / "music" / "new"
        self.home = self.source = 0
        self.before = self.on_disk()

    def on_disk(self) -> dict[str, bytes]:
        """Every file of the folder music comes from."""
        some = (p for p in self.old.rglob("*") if p.is_file())
        return {p.relative_to(self.old).as_posix(): p.read_bytes() for p in some}

    async def identified(self) -> None:
        libraries = (await (await self.client.get("/api/libraries")).json())["libraries"]
        self.home = next(lib for lib in libraries if not lib["source_for"])["id"]
        self.source = next(lib for lib in libraries if lib["source_for"])["id"]
        await self.client.post(
            f"/api/libraries/{self.source}/match", json={"folders": [self.folder]}
        )
        await idle(self.client)

    async def row(self) -> dict[str, Any]:
        listed = await self.client.get(f"/api/libraries/{self.source}/matches")
        return next(r for r in (await listed.json())["rows"] if r["folder"] == self.folder)

    async def open(self, which: str, wait: bool = True, **more: Any) -> dict[str, Any]:
        """What a group holds; wait: with all the versions of its album, which are looked for."""
        at = f"/api/proposals/{(await self.row())['proposal']}/sort"
        asked = {"row": which, **({"versions": 1} if wait else {}), **more}
        answer = await self.client.get(at, params=asked)
        assert answer.status == 200, await answer.text()
        return dict(await answer.json())

    async def choose(self, which: str, **what: Any) -> dict[str, Any]:
        """Something of a group changed; the group as it is then."""
        status, answer = await self.ask("/choose", row=which, **what)
        assert status == 200, answer
        return dict(answer["row"] or {})

    async def files(self) -> dict[str, tuple[str, str]]:
        """What each file of the folder was taken for."""
        return {f["file"]: (f["kind"], f["title"]) for f in (await self.open("files"))["files"]}

    async def went(self, **what: Any) -> int:
        """Some of it written as told; its job."""
        job, came = await wrote(self.client, (await self.row())["proposal"], **what)
        assert came.get("state") == "applied", came
        return job

    async def ask(self, what: str = "", **body: Any) -> tuple[int, dict[str, Any]]:
        at = f"/api/proposals/{(await self.row())['proposal']}/sort{what}"
        answer = await self.client.post(at, json=body)
        out = (answer.status, dict(await answer.json()))
        await idle(self.client)
        return out

    async def undo(self, job: int) -> None:
        answer = await self.client.post(f"/api/jobs/{job}/undo", json={})
        assert answer.status == 202, await answer.text()
        await idle(self.client)

    async def shelf(self) -> dict[str, dict[str, Any]]:
        """What Library shows."""
        listed = await self.client.get(f"/api/libraries/{self.home}/albums")
        return {a["folder"]: a for a in (await listed.json())["albums"]}


async def begun(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str = "copy", folder: str = "Many"
) -> Away:
    """The folder identified, and nothing of it written yet."""
    at = "music" if mode == "inplace" else "music/old"
    client = await started(aiohttp_client, tmp_path, mode, at, folder)
    away = Away(client, tmp_path, folder)
    if mode != "inplace":
        await away.identified()
        return away
    away.home, away.source, away.new = 1, 1, tmp_path / "music"
    await client.post("/api/libraries/1/match", json={"folders": [folder]})
    await idle(client)
    return away


async def to_do(away: Away) -> int:
    """How many Identify holds, as Home and the menu say."""
    said = await away.client.get(f"/api/libraries/{away.source}/proposals")
    return int((await said.json())["identify"])


def single(way: str, *songs: int) -> dict[str, dict[str, str]]:
    return {f"{n}.mp3": {"way": way, "album": FROM[n]} for n in songs}
