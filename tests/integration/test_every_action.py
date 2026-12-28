# SPDX-License-Identifier: GPL-3.0-or-later
"""Every action of Library on every sort of album, from its button to what is in the files
and back: covers were found and never written for albums whose tags were right already, and
artists passed over, while each step had tests of its own (rc.29 findings). The services are
stand-ins (world_for_tests.py); everything else is the curator's own, in its real workers."""

import asyncio
import dataclasses
import hashlib
import json
import random
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import Image, ImageType, MediaFile
from world_for_tests import KINDS, WORLD, ident, picture

from gexis_curator import writing
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.apply import APPLY_KEY
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.keys import KEYS_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[..., Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
OLD = "OLDPROGRAM"
FORMATS = ("flac", "mp3", "ogg", "opus", "m4a", "wav", "aiff", "wma", "ape", "wv", "mpc", "dsf")

# Folder, its files' formats, and what is particular about it.
ALBUMS: dict[str, dict[str, Any]] = {
    "Aldo/2001 - Own Tags": {},
    "Aldo/2002 - Second": {"formats": ("mp3", "mp3")},
    "Bea/2003 - Duets": {"artists": ["Bea", "Cyd"]},
    "Cyd/2004 - Alone": {},
    "Dora/2004 - Discs/CD1": {"disc": 1, "album": "Discs", "year": 2004},
    "Dora/2004 - Discs/CD2": {"disc": 2, "album": "Discs", "year": 2004},
    "evan stuff/number five": {"artists": ["Evan"], "album": "Five", "year": 2005},
    "Fay/2006 - Formats": {"formats": FORMATS},
    "Gil/2007 - One Bad": {"broken": "09 Broken.mp3"},
    "Hana/2008 - Has All": {"cover": True, "lyrics": True, "clean": True},
    "Ida/2009 - Not Identified": {"ids": False},
    "Ida/2010 - Identified": {},
    "jon/two of one name": {
        "artists": ["Jon"],
        "album": "Twins",
        "year": 2011,
        "same": True,
        "formats": ("mp3", "mp3"),
    },
    "Various Artists/2012 - Mix": {"artists": ["Various Artists"]},
    "Kim/2013 - Nothing Known": {"unknown": True},
}
HOSTS = (
    "musicbrainz.org",
    "coverartarchive.org",
    "webservice.fanart.tv",
    "assets.fanart.tv",
    "www.wikidata.org",
    "en.wikipedia.org",
    "lrclib.net",
)
PASSWORD = "a fairly long test passphrase"
VARIOUS = "89ad4ac3-39f7-470e-963a-56509c546377"
IN_LIBRARY = sorted(
    {f.removesuffix("/CD1").removesuffix("/CD2") for f, a in ALBUMS.items() if a.get("ids", True)}
)


async def never_breached(_password: str) -> bool:
    return False


def named(folder: str) -> tuple[list[str], str, int]:
    """An album's artists, title and year: as given, else as its folder says them."""
    of = ALBUMS[folder]
    who, _, rest = folder.partition("/")
    year, _, title = rest.partition(" - ")
    return of.get("artists") or [who], of.get("album") or title, of.get("year") or int(year)


def make_library(root: Path) -> None:
    """The made-up music: the test's silences, tagged as other programs leave them."""
    for folder, of in ALBUMS.items():
        artists, title, year = named(folder)
        (root / folder).mkdir(parents=True)
        for n, kind in enumerate(of.get("formats") or ("flac", "mp3"), 1):
            path = root / folder / f"{n:02d} Song {n}.{kind}"
            shutil.copyfile(SILENCE / f"silence.{kind}", path)
            media = MediaFile(str(path))
            media.title = "Same" if of.get("same") else f"{title} {n}"
            media.track = 1 if of.get("same") else n
            media.artist, media.album, media.year = artists[0], title, year
            media.albumartist = " & ".join(artists)
            media.disc = of.get("disc")
            if of.get("ids", True):
                ids = [VARIOUS if a == "Various Artists" else ident(a) for a in artists]
                media.mb_albumartistid = ids[0]
                if len(artists) > 1:
                    media.albumartists, media.mb_albumartistids = artists, ids
                media.mb_albumid, media.mb_releasegroupid = ident(title), ident(f"{title} group")
                media.mb_trackid = ident(f"{title} {n}")
            if of.get("cover"):
                media.images = [Image(data=picture("own"), type=ImageType.front)]
            if of.get("lyrics"):
                media.lyrics = "[00:01.00] Own"
            media.save()
            if not of.get("clean"):
                left_behind(path)
        if of.get("cover"):
            (root / folder / "cover.jpg").write_bytes(picture("own"))
        if of.get("broken"):
            (root / folder / of["broken"]).write_bytes(b"\0" * 5000)


def left_behind(path: Path) -> None:
    """A tag of another program, in the formats that hold any name."""
    import mutagen
    from mutagen.id3 import TXXX

    opened = mutagen.File(path)
    if hasattr(opened.tags, "getall"):
        opened.tags.add(TXXX(encoding=3, desc=OLD, text=["x"]))  # type: ignore[no-untyped-call]
    elif path.suffix in (".flac", ".ogg", ".opus", ".ape", ".wv", ".mpc"):
        opened.tags[OLD] = "x"
    opened.save()


def make_world(folder: Path) -> None:
    known = [f for f, a in ALBUMS.items() if not a.get("unknown")]
    titles = [named(f)[1] for f in known]
    names = sorted({a for f in known for a in named(f)[0] if a != "Various Artists"})
    lyrics = {
        f"{title} 1": {"id": 1, "syncedLyrics": "[00:00.10] Sung", "plainLyrics": "Sung"}
        for title in titles
    } | {f"{title} 2": {"id": 2, "syncedLyrics": None, "plainLyrics": "Said"} for title in titles}
    folder.mkdir()
    (folder / "world.json").write_text(
        json.dumps(
            {
                # Half the covers from the Cover Art Archive, the others from fanart.tv alone.
                "covers": [ident(t) for t in titles[::2]],
                "fanart_albums": [ident(f"{t} group") for t in titles[1::2]],
                "artists": {
                    ident(n): {"name": n, "fanart": True, "wikipedia": True} for n in names
                },
                "lyrics": lyrics,
            }
        )
    )


def snapshot(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def sounds(root: Path) -> list[str]:
    """Every file's audio, whatever its name and tags."""
    return sorted(
        writing.examine(p).digest
        for p in root.rglob("*")
        if p.suffix[1:] in FORMATS and "Broken" not in p.name
    )


class Curator:
    """The service over the made-up music, asked as its screens ask it."""

    def __init__(self, client: Client, library: int, root: Path) -> None:
        self.client, self.library, self.root = client, library, root
        self.first = 0  # the job last started here

    async def ask(self, path: str, body: dict[str, Any] | None = None) -> Any:
        address = path if path.startswith("/api") else f"/api/libraries/{self.library}/{path}"
        response = await (
            self.client.get(address) if body is None else self.client.post(address, json=body)
        )
        data = await response.json()
        assert response.status < 300, (address, response.status, data)
        return data

    async def idle(self) -> None:
        # The sound is analysed at low priority: a minute wasn't enough on a busy machine.
        for _ in range(6000):
            await asyncio.sleep(0.05)
            if not self.client.app[JOBS_KEY].runnable():
                await asyncio.sleep(0.1)
                if not self.client.app[JOBS_KEY].runnable():
                    return
        raise TimeoutError

    async def start(self, action: str, folders: list[str]) -> int:
        """An action's Start, as its sheet asks for it; the job's number."""
        if action == "lyrics" or action == "sound":
            data = await self.ask(action, {"folders": folders})
        elif action == "artists":
            data = await self.ask("artists/look-up", {"folders": folders})
        else:
            more: dict[str, Any] = {"covers": {"find_cover": True}, "rename": {"rename": True}}.get(
                action, {}
            )
            if action == "clean":
                tags = (await self.ask("old-tags", {"folders": folders}))["tags"]
                more = {"clean": [t["name"] for t in tags if OLD in t["name"].upper()], "keep": []}
            data = await self.ask("edit", {"folders": folders, "album": {}, **more})
        self.first = int(data["job"]["id"])
        return self.first

    def failures(self) -> list[Any]:
        jobs = self.client.app[JOBS_KEY]
        return [
            (job["id"], job["kind"], unit["subject"], unit["error"] or unit["result"])
            for job in jobs.all()
            for unit in jobs.results(job["id"])
            if unit["state"] == "failed" or (unit["result"] or {}).get("state") == "not applied"
        ]

    def left(self) -> list[Any]:
        """What an Undo couldn't put back."""
        jobs = self.client.app[JOBS_KEY]
        return [
            (unit["subject"], unit["result"])
            for job in jobs.all()
            if job["kind"] == "undo"
            for unit in jobs.results(job["id"])
            if (unit["result"] or {}).get("state") != "undone"
        ]


async def opened(aiohttp_client: ClientMaker, tmp_path: Path, library: int) -> Curator:
    """The service on the test's folders, as it starts; again on the same ones, as after a
    stop."""
    music = tmp_path / "music"
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    client = await aiohttp_client(
        create_app(
            config,
            cost=Scrypt(n=2**10),
            breach_check=never_breached,
            kinds=KINDS,
            intervals=dict.fromkeys(HOSTS, 0.0),  # no waiting for a turn
        )
    )
    return Curator(client, library, music / "new")


@pytest.fixture(params=["inplace", "copied"])
async def curator(
    request: pytest.FixtureRequest,
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Curator:
    """The music in place; or copied into the library from another folder first, its tags
    right already, as most of a large library is."""
    make_world(tmp_path / "world")
    monkeypatch.setenv(WORLD, str(tmp_path / "world"))
    copied = request.param == "copied"
    music = tmp_path / "music"
    make_library(music / "old" if copied else music / "new")
    (music / "new").mkdir(exist_ok=True)
    (tmp_path / "config").mkdir()
    curator = await opened(aiohttp_client, tmp_path, 2 if copied else 1)
    await curator.client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    curator.client.app[KEYS_KEY].keys.put("fanart", "made-up-key")
    body = {
        "folder": str(music / ("old" if copied else "new")),
        "mode": "copy" if copied else "inplace",
        "copy_to": str(music / "new") if copied else None,
        "players": ["lyrion"],
    }
    await curator.ask("/api/libraries", body)
    await curator.ask("/api/libraries/1/scan", {})
    await curator.idle()
    if copied:
        # With the albums that have a file that doesn't play (decision 0127): one is only zeros,
        # and those of two sorts are headers without a sound.
        await curator.ask("/api/libraries/1/damage/levels", {"level": 4, "how": "copy"})
        await curator.ask("/api/libraries/1/move", {})
        await curator.idle()
    await curator.ask("/api/lyrics?profile=1", {"on": True})
    assert curator.failures() == []
    return curator


async def folders_of(curator: Curator) -> list[str]:
    """Library's albums, as its page lists them."""
    listed = (await curator.ask("albums"))["albums"]
    return sorted(a["folder"] for a in listed if a.get("place") == "library")


def music_of(curator: Curator, folder: str) -> list[Path]:
    return sorted(
        p
        for p in (curator.root / folder).rglob("*")
        if p.suffix[1:] in FORMATS and "Broken" not in p.name
    )


def where(curator: Curator, renamed: bool = False) -> dict[str, list[Path]]:
    """Each of Library's albums by its title, and its files, wherever it is now."""
    out: dict[str, list[Path]] = {}
    for path in sorted(curator.root.rglob("*")):
        if path.suffix[1:] in FORMATS and "Broken" not in path.name:
            out.setdefault(str(MediaFile(str(path)).album), []).append(path)
    out.pop("Not Identified", None)
    return out


def check_covers(curator: Curator) -> None:
    for title, files in where(curator).items():
        has = title != "Nothing Known"
        pictured = {p.name: bool(MediaFile(str(p)).images) for p in files}
        assert set(pictured.values()) == {has}, (title, pictured)
        home = files[0].parent
        home = home.parent if home.name.startswith("CD") else home
        assert (home / "cover.jpg").is_file() == has, title


def check_clean(curator: Curator) -> None:
    import mutagen

    for files in where(curator).values():
        for path in files:
            tags = mutagen.File(path).tags
            assert not any(OLD in str(k).upper() for k in (tags.keys() if tags else ())), path


def check_lyrics(curator: Curator) -> None:
    for title, files in where(curator).items():
        for n, path in enumerate(files, 1):
            has = MediaFile(str(path)).lyrics or ""
            if title == "Has All":
                assert has == "[00:01.00] Own", path
            elif title == "Discs":
                assert has, path
            elif title in ("Nothing Known", "Twins") or n > 2:
                assert not has, path
            elif n == 1:
                assert has, path
            else:
                assert has == "Said", path


def check_sound(curator: Curator) -> None:
    for files in where(curator).values():
        for path in files:
            assert MediaFile(str(path)).bpm, path


def check_rename(curator: Curator) -> None:
    there = {
        p.relative_to(curator.root).as_posix() for files in where(curator).values() for p in files
    }
    assert {
        "Evan/2005 - Five/01 Five 1.flac",
        "Jon/2011 - Twins/01 Same.mp3",
        "Jon/2011 - Twins/01 Same (2).mp3",
        "Dora/2004 - Discs/1-01 Discs 1.flac",
        "Dora/2004 - Discs/2-01 Discs 1.flac",
        "Bea/2003 - Duets/01 Duets 1.flac",
    } <= there, sorted(there)
    assert not [p for p in there if "Song" in p], sorted(there)


def check_artists(curator: Curator) -> None:
    for name in ("Aldo", "Bea", "Cyd", "Dora", "Fay", "Gil", "Hana", "Ida"):
        for file in ("folder.jpg", "artist.jpg", "fanart.jpg", "artist.nfo"):
            assert (curator.root / name / file).is_file(), (name, file)
    evan = [p.parent for p in curator.root.glob("[eE]van*/artist.nfo")]
    assert len(evan) == 1, evan


CHECKS = {
    "covers": check_covers,
    "clean": check_clean,
    "lyrics": check_lyrics,
    "sound": check_sound,
    "rename": check_rename,
    "artists": check_artists,
}


@pytest.mark.parametrize("action", list(CHECKS))
async def test_an_action_does_what_it_says_and_can_be_undone(curator: Curator, action: str) -> None:
    folders = await folders_of(curator)
    assert len(folders) == len(IN_LIBRARY), folders
    if action == "covers":
        folders.remove("Hana/2008 - Has All")
    before, heard = snapshot(curator.root), sounds(curator.root)
    await curator.start(action, folders)
    await curator.idle()
    assert curator.failures() == []
    CHECKS[action](curator)
    assert sounds(curator.root) == heard
    listed = {a["folder"]: a["state"] for a in (await curator.ask("albums"))["albums"]}
    assert set(listed.values()) <= {None, "applied"}, listed
    # And back, as if nothing had been written.
    if action == "artists":
        await curator.ask("artists/put-back", {})
    else:
        for job in curator.client.app[JOBS_KEY].all():
            if job["id"] >= curator.first and job["outcomes"].get("applied"):
                await curator.ask(f"/api/jobs/{job['id']}/undo", {})
    await curator.idle()
    assert snapshot(curator.root) == before


async def test_all_of_them_at_once(curator: Curator) -> None:
    """Six buttons one after another, on the same albums: each does all of its own, and none
    waits for another to end. They held each other up for hours (rc.29 findings)."""
    folders = await folders_of(curator)
    heard, before = sounds(curator.root), snapshot(curator.root)
    started = [await curator.start(action, folders) for action in CHECKS]
    await curator.idle()
    assert curator.failures() == []
    jobs = curator.client.app[JOBS_KEY]
    for job in started:
        units = jobs.results(job)
        assert {u["state"] for u in units} == {"done"}, units
    for action, check in CHECKS.items():
        check(curator)
        print(action, "done")
    assert sounds(curator.root) == heard
    # Each goes back by itself, in any order, the others' changes staying: byte for byte once
    # all are gone.
    undo = curator.client.app[APPLY_KEY].undo
    order = [job for job in started[:-1] if undo.folders(job)]
    random.Random(len(before) * 7).shuffle(order)
    by_job = dict(zip(started, CHECKS, strict=True))
    for at, job in enumerate(order):
        await curator.ask(f"/api/jobs/{job}/undo", {})
        await curator.idle()
        assert curator.failures() == []
        assert curator.left() == [], by_job[job]
        for other in order[at + 1 :]:
            CHECKS[by_job[other]](curator)
        with pytest.raises(AssertionError):
            CHECKS[by_job[job]](curator)
        assert sounds(curator.root) == heard
    await curator.ask("artists/put-back", {})
    await curator.idle()
    assert snapshot(curator.root) == before


PAIRS = [
    ("rename", "covers"),
    ("covers", "rename"),
    ("lyrics", "rename"),
    ("rename", "lyrics"),
    ("clean", "covers"),
    ("covers", "sound"),
    ("sound", "clean"),
]


@pytest.mark.parametrize("curator", ["inplace"], indirect=True)
@pytest.mark.parametrize("pair", PAIRS, ids="-".join)
async def test_one_undone_under_another(curator: Curator, pair: tuple[str, str]) -> None:
    before = snapshot(curator.root)
    jobs = []
    for action in pair:
        jobs.append(await curator.start(action, await folders_of(curator)))
        await curator.idle()
    await curator.ask(f"/api/jobs/{jobs[0]}/undo", {})
    await curator.idle()
    assert curator.failures() == [] == curator.left()
    CHECKS[pair[1]](curator)
    with pytest.raises(AssertionError):
        CHECKS[pair[0]](curator)
    assert len(await folders_of(curator)) == len(IN_LIBRARY)
    await curator.ask(f"/api/jobs/{jobs[1]}/undo", {})
    await curator.idle()
    assert curator.failures() == [] == curator.left()
    assert snapshot(curator.root) == before


@pytest.mark.parametrize("curator", ["inplace"], indirect=True)
@pytest.mark.parametrize("after", [2, 9, 25])
async def test_a_stop_in_the_middle_of_all_of_them(
    curator: Curator, aiohttp_client: ClientMaker, tmp_path: Path, after: int
) -> None:
    """The service stops with six actions under way, whatever each of them is at, and carries
    on when it starts: no album left half written, held, or done twice."""
    folders = await folders_of(curator)
    heard, before = sounds(curator.root), snapshot(curator.root)
    started = [await curator.start(action, folders) for action in CHECKS]
    jobs = curator.client.app[JOBS_KEY]
    while sum(j["units"]["done"] for j in jobs.all() if j["id"] in started) < after:
        await asyncio.sleep(0.01)
    await curator.client.close()
    again = await opened(aiohttp_client, tmp_path, 1)
    await again.client.post("/api/login", json={"password": PASSWORD})
    await again.idle()
    assert again.failures() == []
    for check in CHECKS.values():
        check(again)
    assert sounds(again.root) == heard
    assert not [p for p in again.root.rglob(".*")]
    states = {a["folder"]: a["state"] for a in (await again.ask("albums"))["albums"]}
    assert set(states.values()) <= {None, "applied"}, states
    for job in reversed(started[:-1]):
        await again.ask(f"/api/jobs/{job}/undo", {})
        await again.idle()
    await again.ask("artists/put-back", {})
    await again.idle()
    assert again.left() == []
    assert snapshot(again.root) == before


@pytest.mark.parametrize("curator", ["inplace"], indirect=True)
async def test_an_artist_whose_folder_gets_another_name_as_its_files_are_written(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rename took the last album out of the artist's folder just before the picture was to go
    into it: it goes into the new one, and the artist isn't counted as one that failed."""
    root, before = curator.root, snapshot(curator.root)
    renamed = await curator.start("rename", ["evan stuff/number five"])
    await curator.idle()
    assert not (root / "evan stuff").exists()
    scheduler, asked = curator.client.app[SCHEDULER_KEY], []
    hooks = scheduler.hooks["artist-files"]
    prepare = hooks.prepare
    assert prepare is not None

    def before_it_knew(job: dict[str, Any], subject: str) -> dict[str, Any]:
        params = dict(prepare(job, subject))
        asked.append(params["folder"])
        return params | ({"folder": "evan stuff"} if len(asked) < 3 else {})

    monkeypatch.setitem(
        scheduler.hooks,
        "artist-files",
        dataclasses.replace(hooks, prepare=before_it_knew),
    )
    looked_up = await curator.start("artists", ["Evan/2005 - Five"])
    await curator.idle()
    assert asked == ["Evan"] * 3
    files = {p.name for p in (root / "Evan").iterdir() if p.is_file()}
    assert files == {"folder.jpg", "artist.jpg", "fanart.jpg", "artist.nfo"}
    results = curator.client.app[JOBS_KEY].results(looked_up)
    assert [r["result"]["state"] for r in results] == ["written"]
    await curator.ask("artists/put-back", {})
    await curator.ask(f"/api/jobs/{renamed}/undo", {})
    await curator.idle()
    assert snapshot(root) == before


@pytest.mark.parametrize("curator", ["inplace"], indirect=True)
async def test_workers_killed_under_all_of_them(curator: Curator) -> None:
    """The system stops the workers, as one short of memory does, twice while six
    actions are under way: each unit is done by another worker, and once."""
    folders = await folders_of(curator)
    heard, before = sounds(curator.root), snapshot(curator.root)
    started = [await curator.start(action, folders) for action in CHECKS]
    jobs, scheduler = curator.client.app[JOBS_KEY], curator.client.app[SCHEDULER_KEY]
    for after in (6, 25):
        while sum(j["units"]["done"] for j in jobs.all() if j["id"] in started) < after:
            await asyncio.sleep(0.01)
        for worker in list(scheduler.workers.values()):
            worker.process.kill()
    await curator.idle()
    assert curator.failures() == []
    for check in CHECKS.values():
        check(curator)
    assert sounds(curator.root) == heard
    for job in reversed(started[:-1]):
        await curator.ask(f"/api/jobs/{job}/undo", {})
        await curator.idle()
    await curator.ask("artists/put-back", {})
    await curator.idle()
    assert curator.left() == []
    assert snapshot(curator.root) == before
