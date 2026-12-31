# SPDX-License-Identifier: GPL-3.0-or-later
"""A made-up MusicBrainz for the real workers, answered over HTTP, and mixed folders of files that
name its recordings, for the tests of what becomes of each album asked for. Nothing real is
asked."""

import shutil
import uuid
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestServer
from loose_for_tests import PASSWORD, SILENCE, Away
from loose_for_tests import idle as idle
from mediafile import MediaFile

from gexis_curator import jobs, mirror
from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config


def ident(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "world " + name))


class MB:
    def __init__(self) -> None:
        self.releases: dict[str, dict[str, Any]] = {}
        self.asked: list[str] = []
        self.gone: set[str] = set()  # releases a look-up by ID doesn't give

    def add(
        self,
        name: str,
        group: str,
        title: str,
        artist: str,
        date: str,
        tracks: list[tuple[str, str]],
        kind: str = "Album",
        second: Sequence[str] = (),
        media: str = "CD",
        video: Collection[str] = frozenset(),
        listed_as: dict[str, str] | None = None,
    ) -> None:
        """tracks: (recording, title). listed_as: a recording it lists by another's ID (merged)."""
        who = {
            "id": ident("artist " + artist),
            "name": artist,
            "sort-name": artist,
            "disambiguation": "",
            "type": "Group",
            "type-id": None,
            "country": None,
        }
        credit = [{"name": artist, "joinphrase": "", "artist": who}]
        rows = []
        for n, (rec, t) in enumerate(tracks, start=1):
            rec_id = ident((listed_as or {}).get(rec, rec))
            rows.append(
                {
                    "id": ident(f"{name} {n}"),
                    "position": n,
                    "number": str(n),
                    "title": t,
                    "length": 1000,
                    "artist-credit": credit,
                    "recording": {
                        "id": rec_id,
                        "title": t,
                        "length": 1000,
                        "video": rec in video,
                        "disambiguation": "",
                        "artist-credit": credit,
                        "isrcs": [],
                        "aliases": [],
                        "relations": [],
                    },
                }
            )
        self.releases[ident(name)] = {
            "id": ident(name),
            "title": title,
            "status": "Official",
            "status-id": None,
            "date": date,
            "country": "XE",
            "disambiguation": "",
            "barcode": None,
            "asin": None,
            "quality": "normal",
            "packaging": None,
            "packaging-id": None,
            "aliases": [],
            "genres": [],
            "tags": [],
            "relations": [],
            "label-info": [],
            "release-events": [],
            "text-representation": {"language": "eng", "script": "Latn"},
            "cover-art-archive": {
                "artwork": False,
                "back": False,
                "count": 0,
                "darkened": False,
                "front": False,
            },
            "artist-credit": credit,
            "release-group": {
                "id": ident(group),
                "title": title,
                "primary-type": kind,
                "primary-type-id": None,
                "secondary-types": list(second),
                "secondary-type-ids": [],
                "first-release-date": date,
                "disambiguation": "",
                "artist-credit": credit,
                "aliases": [],
                "genres": [],
                "tags": [],
            },
            "media": [
                {
                    "id": ident(name + " medium"),
                    "format": media,
                    "format-id": None,
                    "position": 1,
                    "title": "",
                    "track-count": len(rows),
                    "track-offset": 0,
                    "tracks": rows,
                }
            ],
            "_of": {ident(rec) for rec, _ in tracks},
        }

    def _full(self, r: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in r.items() if k != "_of"}

    def _brief(self, r: dict[str, Any]) -> dict[str, Any]:
        out = self._full(r)
        out["media"] = [{k: v for k, v in m.items() if k != "tracks"} for m in r["media"]]
        return out

    async def handle(self, request: web.Request) -> web.Response:
        path, q = request.path.removeprefix("/ws/2/"), dict(request.query)
        self.asked.append(f"{path} { {k: v for k, v in q.items() if k not in ('fmt', 'inc')} }")
        if path == f"release/{mirror.KNOWN_RELEASE}":
            return web.json_response({"id": mirror.KNOWN_RELEASE, "title": mirror.KNOWN_TITLE})
        if path.startswith("release/"):
            rid = path.split("/")[1]
            if rid in self.releases and rid not in self.gone:
                return web.json_response(self._full(self.releases[rid]))
            return web.json_response({"error": "Not Found"}, status=404)
        if path == "release" and "recording" in q:
            some = [self._brief(r) for r in self.releases.values() if q["recording"] in r["_of"]]
            return web.json_response(
                {"releases": some, "release-count": len(some), "release-offset": 0}
            )
        if path == "release" and "release-group" in q:
            some = [
                self._full(r)
                for r in self.releases.values()
                if r["release-group"]["id"] == q["release-group"]
            ]
            return web.json_response(
                {"releases": some, "release-count": len(some), "release-offset": 0}
            )
        if path == "release" and mirror.KNOWN_TITLE in q.get("query", ""):
            return web.json_response({"count": 1, "releases": [{"id": mirror.KNOWN_RELEASE}]})
        kind = path.split("/")[0]
        return web.json_response({"count": 0, f"{kind}s": []})


class Song:
    """A file: its name, its recording, and what its tags say."""

    def __init__(self, name: str, rec: str, title: str, album: str, artist: str) -> None:
        self.name, self.rec, self.title, self.album, self.artist = name, rec, title, album, artist


def lay_files(folder: Path, songs: list[Song]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for s in songs:
        path = folder / s.name
        shutil.copyfile(SILENCE.with_suffix(path.suffix), path)
        m = MediaFile(str(path))
        m.title, m.album, m.artist, m.mb_trackid = s.title, s.album, s.artist, ident(s.rec)
        m.save()


async def begin(
    aiohttp_client: Any,
    tmp_path: Path,
    mb: MB,
    folders: dict[str, list[Song]],
    mode: str = "copy",
    settle: Any = None,
    there: Any = None,
) -> tuple[Away, Any]:
    server = TestServer(web.Application())
    server.app.router.add_get("/{tail:.*}", mb.handle)
    await server.start_server()
    old, new = tmp_path / "music" / "old", tmp_path / "music" / "new"
    new.mkdir(parents=True)
    for name, songs in folders.items():
        lay_files(old / name, songs)
    if there:
        there(new)
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "music",))

    async def fine(_password: str) -> bool:
        return False

    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=fine, kinds=dict(jobs.KINDS))
    )
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    said = await client.post(
        "/api/musicbrainz", json={"mirror": str(server.make_url("")).rstrip("/")}
    )
    assert said.status == 200, await said.text()
    body = {
        "folder": str(old),
        "copy_to": str(new),
        "mode": mode,
        "players": ["lyrion"],
        "load": "load",
    }
    made = await client.post("/api/libraries", json=body)
    assert made.status < 300, await made.text()
    await idle(client)
    away = Away(client, tmp_path, next(iter(folders)))
    libraries = (await (await client.get("/api/libraries")).json())["libraries"]
    away.home = next(lib for lib in libraries if not lib["source_for"])["id"]
    away.source = next(lib for lib in libraries if lib["source_for"])["id"]
    asked = await client.post(
        f"/api/libraries/{away.source}/match", json={"folders": list(folders)}
    )
    assert asked.status < 300, await asked.text()
    await idle(client)
    return away, server


def tree(folder: Path) -> list[str]:
    out = []
    for p in sorted(folder.rglob("*.mp3")):
        m = MediaFile(str(p))
        out.append(f"{p.relative_to(folder)}  [{m.album} | {m.title}]")
    return out


async def rows(away: Away) -> list[dict[str, Any]]:
    listed = await away.client.get(f"/api/libraries/{away.source}/matches")
    return list((await listed.json())["rows"])


def show(row: dict[str, Any]) -> dict[str, Any]:
    said = row["loose"] or {}
    return {
        "folder": row["folder"],
        "state": row["state"],
        "groups": [
            (p["title"], f"{p['has']}/{p['of']}", "whole" if p["whole"] else p["kind"], p["fault"])
            for p in said.get("piles") or []
        ],
        "single": {k: v for k, v in (said.get("loose") or {}).items()},
        **{
            k: said[k]
            for k in ("went", "already", "twice", "left", "aside", "on", "taken")
            if said.get(k)
        },
    }


async def press_all(away: Away, folder: str | None = None) -> tuple[int, int, dict[str, Any]]:
    """MixedScreen.takeWhole: every group that is whole, with the marks the list has. How many
    the toast says; the answer."""
    row = next(r for r in await rows(away) if r["folder"] == (folder or away.folder))
    whole = [p for p in row["loose"]["piles"] if p["whole"]]
    body = {"rows": [{"key": p["key"], "mark": p["mark"]} for p in whole]}
    answer = await away.client.post(f"/api/proposals/{row['proposal']}/sort", json=body)
    said = await answer.json()
    await idle(away.client)
    return len(whole), answer.status, said


async def job_says(away: Away, number: int) -> dict[str, Any]:
    """What Jobs has to go by: the job as listed, and its units' results."""
    listed = (await (await away.client.get("/api/jobs")).json())["jobs"]
    job = next(j for j in listed if j["id"] == number)
    units = (await (await away.client.get(f"/api/jobs/{number}/units")).json())["units"]
    came = await (await away.client.get(f"/api/jobs/{number}/came")).json()
    keep = ("state", "reason", "code", "written", "taken", "mode")
    return {
        "name": job["name"],
        "params": {
            k: job["params"].get(k) for k in ("rows", "songs", "albums", "find", "copies", "now")
        },
        "outcomes": job.get("outcomes"),
        "units": [{k: (u["result"] or {}).get(k) for k in keep} for u in units],
        "came": {k: came[k] for k in ("written", "failed", "whys")},
    }


def singles(mb: MB, *which: int) -> list[Song]:
    """Single songs, each on an album of two of which the folder has one."""
    out = []
    for n in which or (1, 2, 3):
        mb.add(
            f"r-s{n}",
            f"g-s{n}",
            f"Other {n}",
            f"Artist {n}",
            "2010",
            [(f"s{n}", f"Song {n}"), (f"s{n}x", "More")],
        )
        out.append(Song(f"s{n}.mp3", f"s{n}", f"Song {n}", f"Other {n}", f"Artist {n}"))
    return out


def album(
    mb: MB, key: str, title: str, artist: str, year: str, titles: list[str], **more: Any
) -> list[Song]:
    """An album of the made-up MusicBrainz, and the files of it."""
    mb.add(
        f"r-{key}",
        f"g-{key}",
        title,
        artist,
        year,
        [(f"{key}{n}", t) for n, t in enumerate(titles, 1)],
        **more,
    )
    return [Song(f"{key}{n}.mp3", f"{key}{n}", t, title, artist) for n, t in enumerate(titles, 1)]


def in_library(
    title: str,
    artist: str,
    year: str,
    titles: list[tuple[int, str]],
    ids: tuple[str, str | None, str] | None = None,
    folder: str | None = None,
) -> Any:
    """Files of an album that the library holds already, with the IDs of a release if given:
    (release, track prefix or None for no recording, release group); folder: where, if it isn't
    under the artist and year."""

    def there(new: Path) -> None:
        at = new / (folder or f"{artist}/{year} - {title}")
        at.mkdir(parents=True)
        for n, t in titles:
            p = at / f"{n:02d} {t}.mp3"
            shutil.copyfile(SILENCE, p)
            m = MediaFile(str(p))
            m.title, m.album, m.artist, m.albumartist, m.track = t, title, artist, artist, n
            if ids:
                m.mb_albumid, m.mb_releasegroupid = ident(ids[0]), ident(ids[2])
                if ids[1]:
                    m.mb_trackid = ident(f"{ids[1]}{n}")
            m.save()

    return there
