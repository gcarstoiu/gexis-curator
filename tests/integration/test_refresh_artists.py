# SPDX-License-Identifier: GPL-3.0-or-later
"""Artist pictures, backgrounds and biographies refreshed (decision 0131): what is found better
takes the place of what the curator wrote, what the user chose or has there stays unless said
otherwise, and Undo gives back exactly what was there before."""

import asyncio
import io
import json
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import artists_for_tests
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make
from PIL import Image

from gexis_curator import artists, fresh, tidying
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.artists import (
    ARTISTS_KEY,
    REFRESHED,
    refresh_stands,
    refresh_undone,
    refresh_undone_all,
)
from gexis_curator.config import Config
from gexis_curator.jobs import KINDS, SCHEDULER_KEY, Hooks
from gexis_curator.keys import KEYS_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
BAND = "a1111111-0000-0000-0000-000000000000"
KITE = "b2222222-0000-0000-0000-000000000000"
SPREAD = "c3333333-0000-0000-0000-000000000000"
DUETS = "Band/2019 - Duets"
ALL = ["picture", "background", "bio"]


async def never_breached(_password: str) -> bool:
    return False


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def drawn(side: int, shade: int = 60) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (side, side), (shade, 20, 90)).save(out, "JPEG")
    return out.getvalue()


class Setup:
    def __init__(self, client: Client, tmp_path: Path) -> None:
        self.client, self.music = client, tmp_path / "music"
        self.sources = tmp_path / "sources"
        self.service = client.app[ARTISTS_KEY]
        self.store = fresh.Store(tmp_path / "config" / "fresh")
        hooks: Any = client.app[SCHEDULER_KEY].hooks
        hooks["artists"] = artists.artist_hooks(self.service, self.store)

    def has(self, mbid: str, bio: dict[str, str] | None = None, **pictures: bytes) -> None:
        """What the sources have for an artist from now on."""
        where = self.sources / mbid
        where.mkdir(parents=True, exist_ok=True)
        for old in where.iterdir():
            old.unlink()
        for topic, data in pictures.items():
            (where / f"{topic}.jpg").write_bytes(data)
        if bio:
            (where / "bio.json").write_text(json.dumps(bio))

    async def looked_up(self, *mbids: str) -> None:
        body = {"artists": [*mbids]}
        assert (await self.client.post("/api/libraries/1/artists/look-up", json=body)).status == 202
        await idle(self.client)

    async def refresh(self, mbid: str, *topics: str, mine: bool = False) -> int:
        said = {"group": "g", "mine": mine, "topics": [*topics] or ALL}
        params = {"library": 1, "names": {mbid: "Band"}, "refresh": said}
        job = self.client.app[JOBS_KEY].add("1:artists", "artists", [mbid], params)
        self.client.app[SCHEDULER_KEY].poke()
        await idle(self.client)
        return job

    async def undo(self, mbid: str, job: int, *topics: str) -> int | None:
        undone = refresh_undone(self.service, 1, mbid, job, topics or ALL)
        self.client.app[SCHEDULER_KEY].poke()
        await idle(self.client)
        return undone

    def stands(self, mbid: str, job: int) -> list[str]:
        return [t for t in ALL if refresh_stands(self.service, 1, mbid, job, t)]

    def came(self, mbid: str, job: int) -> tuple[list[str], list[str], dict[str, int]]:
        said = self.store.of(job)[mbid]
        changes, kept = ([e["topic"] for e in said[k]] for k in ("changes", "kept"))
        return changes, kept, said["same"]

    def files(self) -> dict[str, bytes]:
        every = (p for p in self.music.rglob("*") if p.is_file() and p.suffix != ".mp3")
        return {str(p.relative_to(self.music)): p.read_bytes() for p in every}

    def now(self, mbid: str) -> tuple[Any, ...]:
        """All there is of an artist: its files, state and detail, and its albums' files."""
        row = self.service.artists.one(1, mbid) or {"state": None, "detail": {}}
        detail = {k: v for k, v in row["detail"].items() if k != REFRESHED}
        return self.files(), row["state"], detail, self.service.artists.albums(1)

    async def chosen(self, mbid: str, data: bytes, more: str = "") -> None:
        sent = await self.client.post(
            f"/api/libraries/1/artists/art/upload?mbid={mbid}&topic=picture{more}",
            data=data,
            headers={"Content-Type": "image/jpeg"},
        )
        assert sent.status == 202
        await idle(self.client)


@pytest.fixture
async def of(aiohttp_client: ClientMaker, tmp_path: Path) -> Setup:
    music = tmp_path / "music"
    one: dict[str, Any] = {"title": "t", "albumartist": "Band", "mb_albumartistid": BAND}
    make(music / "Band" / "2001 - One" / "01.mp3", album="One", **one)
    both: dict[str, Any] = {"albumartists": ["Band", "Kite"], "mb_albumartistids": [BAND, KITE]}
    both |= {"albumartist": "Band & Kite", "mb_albumid": "r4444444-0000-0000-0000-000000000000"}
    make(music / DUETS / "01.mp3", title="t", album="Duets", **both)
    for n, at in enumerate(("One/A", "Two/B")):
        spread: dict[str, Any] = {"albumartist": "Spread", "mb_albumartistid": SPREAD}
        make(music / at / "01.mp3", title="t", album=str(n), **spread)
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    kinds = {**KINDS, "artists": "artists_for_tests:look_up"}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return Setup(client, tmp_path)


OLD = {"Wikipedia": "Band were a trio."}
NEW = {"Wikipedia": "Band are a trio again.", "TheAudioDB": "Another life."}


async def test_what_is_better_takes_its_place_and_undo_gives_back_what_was(
    of: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    of.has(BAND, OLD, picture=drawn(400), background=drawn(500))
    await of.looked_up(BAND)
    before = of.now(BAND)
    assert before[0]["Band/folder.jpg"] == before[0][f"{DUETS}/artist.jpg"] == drawn(400)
    # The same again: nothing is written.
    same = await of.refresh(BAND)
    assert of.came(BAND, same) == ([], [], dict.fromkeys(ALL, 1))
    assert of.now(BAND) == before and of.stands(BAND, same) == []
    assert await of.undo(BAND, same) is None
    # Better ones, but for the background, which is smaller.
    of.has(BAND, NEW, picture=drawn(900), background=drawn(300))
    job = await of.refresh(BAND)
    assert of.came(BAND, job) == (["picture", "bio"], [], {"background": 1})
    picture, bio = of.store.of(job)[BAND]["changes"]
    assert picture["rows"] == [{"field": "", "was": "400 × 400", "to": "900 × 900"}]
    assert picture["source"] == "fanart.tv"
    assert all((of.store.pictures / picture[k]).is_file() for k in ("before", "after"))
    assert bio["rows"] == [{"field": "", "was": OLD["Wikipedia"], "to": NEW["Wikipedia"]}]
    files = of.files()
    for name in ("Band/folder.jpg", "Band/artist.jpg", f"{DUETS}/artist.jpg"):
        assert files[name] == drawn(900)
    assert files["Band/fanart.jpg"] == drawn(500)
    assert (
        b"trio again" in files["Band/artist.nfo"] and b"trio again" in files[f"{DUETS}/artist.nfo"]
    )
    assert of.stands(BAND, job) == ["picture", "bio"]
    # What it needs to go back isn't what no one has any more.
    monkeypatch.setattr(tidying, "YOUNG", -60.0)
    await tidying.once(of.client.app)
    undone = await of.undo(BAND, job)
    assert undone is not None and of.stands(BAND, job) == []
    assert of.now(BAND) == before
    assert REFRESHED not in (of.service.artists.one(1, BAND) or {})["detail"]
    named = of.client.app[JOBS_KEY].get(undone) or {}
    assert named["params"]["topics"] == ["picture", "bio"]
    assert await of.undo(BAND, job) is None
    # Once more after it was undone.
    again = await of.refresh(BAND)
    assert of.stands(BAND, again) == ["picture", "bio"] and of.files() == files
    assert await of.undo(BAND, again) and of.now(BAND) == before


async def test_a_source_with_nothing_or_that_fails_leaves_what_is_there(of: Setup) -> None:
    of.has(BAND, OLD, picture=drawn(400))
    await of.looked_up(BAND)
    before = of.now(BAND)
    of.has(BAND)
    job = await of.refresh(BAND)
    assert of.came(BAND, job) == ([], [], dict.fromkeys(ALL, 1)) and of.now(BAND) == before
    # What a source after the one it is from has is no answer of that one's.
    of.client.app[KEYS_KEY].keys.put("theaudiodb", "K")
    of.has(BAND, {"TheAudioDB": "Another life."})
    job = await of.refresh(BAND)
    assert of.came(BAND, job)[0] == [] and of.now(BAND) == before
    (of.sources / BAND / "down").touch()
    job = await of.refresh(BAND)
    [unit] = of.client.app[JOBS_KEY].results(job)
    assert unit["state"] == "failed" and "HTTP 502" in unit["error"]
    files, state, detail, _ = of.now(BAND)
    assert (files, state) == before[:2] and "HTTP 502" in detail.pop("error")
    assert detail == before[2]


async def test_one_topic_alone_and_one_undone_after_the_other(of: Setup) -> None:
    of.has(BAND, OLD, picture=drawn(400))
    await of.looked_up(BAND)
    before = of.now(BAND)
    of.has(BAND, NEW, picture=drawn(900), background=drawn(500))
    job = await of.refresh(BAND, "bio")
    assert of.came(BAND, job) == (["bio"], [], {})
    files = of.files()
    assert files["Band/folder.jpg"] == drawn(400) and "Band/fanart.jpg" not in files
    assert b"trio again" in files["Band/artist.nfo"]
    assert await of.undo(BAND, job) and of.now(BAND) == before
    # All three; then the picture alone back, the biography's file with it, then the rest.
    job = await of.refresh(BAND)
    assert await of.undo(BAND, job, "picture")
    files = of.files()
    assert files["Band/folder.jpg"] == files[f"{DUETS}/artist.jpg"] == drawn(400)
    assert files["Band/fanart.jpg"] == drawn(500) and b"trio again" in files["Band/artist.nfo"]
    assert of.stands(BAND, job) == ["background", "bio"]
    assert await of.undo(BAND, job) and of.now(BAND) == before


async def test_a_refresh_after_another_is_undone_by_itself(of: Setup) -> None:
    of.has(BAND, OLD, picture=drawn(400))
    await of.looked_up(BAND)
    before = of.now(BAND)
    of.has(BAND, OLD, picture=drawn(600))
    first = await of.refresh(BAND)
    middle = of.now(BAND)
    of.has(BAND, OLD, picture=drawn(900))
    second = await of.refresh(BAND)
    assert (of.stands(BAND, first), of.stands(BAND, second)) == ([], ["picture"])
    assert await of.undo(BAND, first) is None
    assert await of.undo(BAND, second) and of.now(BAND) == middle
    assert await of.undo(BAND, first) and of.now(BAND) == before


async def test_what_was_chosen_by_hand_stays_unless_said_otherwise(of: Setup) -> None:
    of.has(BAND, NEW, picture=drawn(400))
    await of.looked_up(BAND)
    await of.chosen(BAND, drawn(500, 200))
    pick = {"mbid": BAND, "source": "TheAudioDB"}
    assert (await of.client.post("/api/libraries/1/artists/bio", json=pick)).status == 202
    await idle(of.client)
    before = of.now(BAND)
    assert b"Another life." in before[0]["Band/artist.nfo"]
    of.has(BAND, NEW, picture=drawn(900))
    job = await of.refresh(BAND)
    assert of.came(BAND, job) == ([], ["picture", "bio"], {"background": 1})
    assert of.now(BAND) == before and of.stands(BAND, job) == []
    # Used instead, one by one.
    used = await of.refresh(BAND, "picture", mine=True)
    assert of.came(BAND, used)[0] == ["picture"] and of.files()["Band/folder.jpg"] == drawn(900)
    assert (of.service.artists.one(1, BAND) or {})["detail"]["by_hand"] == []
    bio = await of.refresh(BAND, "bio", mine=True)
    assert b"trio again" in of.files()["Band/artist.nfo"]
    assert of.stands(BAND, used) == ["picture"] and of.stands(BAND, bio) == ["bio"]
    assert await of.undo(BAND, bio) and await of.undo(BAND, used)
    assert of.now(BAND) == before
    # Another chosen since: that one stands.
    job = await of.refresh(BAND, "picture", mine=True)
    await of.chosen(BAND, drawn(700, 10))
    assert of.stands(BAND, job) == [] and await of.undo(BAND, job) is None
    assert of.files()["Band/folder.jpg"] == drawn(700, 10)


OWN_NFO = b"<artist><name>Band</name><biography>The user's own words.</biography></artist>"


async def test_the_users_own_files_stay_unless_said_otherwise(of: Setup) -> None:
    band = of.music / "Band"
    for name, data in (("Folder.jpg", drawn(300, 200)), ("artist.nfo", OWN_NFO)):
        (band / name).write_bytes(data)
        os.utime(band / name, ns=(10**18, 10**18))
    never = of.now(BAND)
    of.has(BAND, NEW, picture=drawn(900))
    # Never looked up: nothing of it is kept.
    job = await of.refresh(BAND)
    assert of.came(BAND, job) == ([], ["picture", "bio"], {"background": 1})
    [picture, bio] = of.store.of(job)[BAND]["kept"]
    assert (picture["rows"][0]["was"], bio["rows"][0]["was"]) == (
        "300 × 300",
        "The user's own words.",
    )
    assert of.now(BAND) == never
    await of.looked_up(BAND)
    before = of.now(BAND)
    assert before[0]["Band/Folder.jpg"] == drawn(300, 200)
    job = await of.refresh(BAND, mine=True)
    assert of.came(BAND, job)[:2] == (["picture", "bio"], [])
    files = {k: v for k, v in of.files().items() if not k.startswith(DUETS)}
    assert set(files) == {"Band/folder.jpg", "Band/artist.jpg", "Band/artist.nfo"}
    assert files["Band/folder.jpg"] == drawn(900) and b"trio again" in files["Band/artist.nfo"]
    assert await of.undo(BAND, job) and of.now(BAND) == before
    assert (band / "Folder.jpg").stat().st_mtime_ns == 10**18
    assert not list(of.service.staging.glob("*.own"))
    # Put back brings them back too, and nothing of the refresh stands then.
    job = await of.refresh(BAND, mine=True)
    number = of.service.artists.all(1)[BAND]["id"]
    await of.client.post("/api/libraries/1/artists/put-back", json={"artists": [number]})
    await idle(of.client)
    assert of.files() == never[0]
    assert of.stands(BAND, job) == [] and await of.undo(BAND, job) is None


async def test_the_users_change_since_isnt_undone(of: Setup) -> None:
    of.has(BAND, OLD, picture=drawn(400))
    await of.looked_up(BAND)
    of.has(BAND, NEW, picture=drawn(900))
    job = await of.refresh(BAND)
    (of.music / "Band" / "folder.jpg").write_bytes(b"the user's by now")
    assert await of.undo(BAND, job)
    files = of.files()
    assert files["Band/folder.jpg"] == b"the user's by now"
    assert files["Band/artist.jpg"] == drawn(400) and b"were a trio" in files["Band/artist.nfo"]
    detail = (of.service.artists.one(1, BAND) or {})["detail"]
    assert "folder.jpg" not in [w["name"] for w in detail["written"]]


async def test_an_artist_without_a_folder_is_refreshed_in_the_curator(of: Setup) -> None:
    of.has(SPREAD, OLD, picture=drawn(400))
    await of.looked_up(SPREAD)
    before = of.now(SPREAD)
    assert before[:2] == ({}, "kept")
    of.has(SPREAD, NEW, picture=drawn(900), background=drawn(500))
    job = await of.refresh(SPREAD)
    assert of.came(SPREAD, job) == (ALL, [], {}) and of.stands(SPREAD, job) == ALL
    # No folder of its own: what is kept in the curator only says so.
    notes = {e["topic"]: e.get("note", "") for e in of.store.of(job)[SPREAD]["changes"]}
    assert notes["picture"].startswith("Kept in the curator only")
    assert notes["background"].startswith("Kept in the curator only") and notes["bio"] == ""
    files, state, detail, _ = of.now(SPREAD)
    assert (files, state) == ({}, "kept") and detail["bio"]["text"] == NEW["Wikipedia"]
    assert (of.service.staging / detail["picture"]["staged"]).read_bytes() == drawn(900)
    assert await of.undo(SPREAD, job) and of.now(SPREAD) == before


async def test_what_was_put_back_is_found_anew(of: Setup) -> None:
    of.has(BAND, OLD, picture=drawn(400))
    # Never looked up: all of it is new.
    job = await of.refresh(BAND)
    assert of.came(BAND, job) == (["picture", "bio"], [], {"background": 1})
    assert of.store.of(job)[BAND]["changes"][0]["rows"][0]["was"] == ""
    assert await of.undo(BAND, job) and of.files() == {}
    assert of.now(BAND)[1] == "undone"
    job = await of.refresh(BAND, "bio")
    assert set(of.files()) == {"Band/artist.nfo", f"{DUETS}/artist.nfo"}
    assert await of.undo(BAND, job) and of.files() == {}


async def test_a_stop_between_look_up_and_write_loses_nothing(of: Setup) -> None:
    """Stopped once what was found is kept, and once it is written but not said to be: done
    once more, what was there before is still known."""
    of.has(BAND, OLD, picture=drawn(400))
    await of.looked_up(BAND)
    before = of.now(BAND)
    of.has(BAND, NEW, picture=drawn(900))
    hooks, files = artists.artist_hooks(of.service, of.store), artists.file_hooks(of.service)
    assert hooks.prepare and hooks.record and hooks.known and hooks.then and files.prepare
    said = {"group": "g", "mine": False, "topics": ALL}
    params = {"library": 1, "names": {BAND: "Band"}, "refresh": said}
    # As the next job there is, which takes it up again.
    number = 1 + max(j["id"] for j in of.client.app[JOBS_KEY].all())
    job = {"id": number, "library": "1:artists", "kind": "artists", "params": params}
    assert hooks.known(job, BAND) is None
    given = {**params, **hooks.prepare(job, BAND)}
    found = artists_for_tests.look_up(BAND, given, None)  # type: ignore[arg-type]
    came = hooks.record(job, BAND, "done", found)
    for _ in range(2):
        [step] = hooks.then(job, BAND, came)
        write = {**step.job["params"], **files.prepare(step.job, step.subject)}
        artists.artist_files(step.subject, write, None)  # type: ignore[arg-type]
        assert of.files()["Band/folder.jpg"] == drawn(900)
        came = hooks.record(job, BAND, "done", hooks.known(job, BAND))
    assert of.came(BAND, number)[0] == ["picture", "bio"]
    # Now all of it, by the scheduler; then the same for its Undo.
    assert await of.refresh(BAND) == number
    files_now = of.files()
    assert files_now["Band/folder.jpg"] == files_now[f"{DUETS}/artist.jpg"] == drawn(900)
    assert of.stands(BAND, number) == ["picture", "bio"]
    artist = of.service.artists.all(1)[BAND]["id"]
    row = of.service.artists.get(artist) or {}
    of.service.artists.set(artist, "writing", row["detail"])
    back = {"library": 1, "action": "undo", "of": number, "topics": ALL}
    undo = {"id": 100, "library": "1:you", "kind": "artist-files", "params": back}
    work = {**back, **files.prepare(undo, str(artist))}
    artists.artist_files(str(artist), work, None)  # type: ignore[arg-type]
    of.service.artists.set(artist, "written", (of.service.artists.get(artist) or {})["detail"])
    assert await of.undo(BAND, number) and of.now(BAND) == before


async def test_a_write_that_fails_leaves_it_as_it_was(
    of: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    of.has(BAND, OLD, picture=drawn(400))
    await of.looked_up(BAND)
    before = of.now(BAND)
    of.has(BAND, NEW, picture=drawn(900))
    files = artists.file_hooks(of.service)
    real = files.prepare
    assert real is not None

    def lost(job: dict[str, Any], subject: str) -> dict[str, Any]:
        return {**real(job, subject), "picture": "0" * 64 + ".jpg"}

    hooks: Any = of.client.app[SCHEDULER_KEY].hooks
    kept = hooks["artist-files"]
    hooks["artist-files"] = Hooks(prepare=lost, record=files.record, then=files.then)
    job = await of.refresh(BAND)
    hooks["artist-files"] = kept
    now = of.now(BAND)
    assert now[:2] == before[:2] and "is gone" in now[2].pop("write_error")
    assert now[2] == {k: v for k, v in before[2].items() if k != "write_error"}
    assert of.stands(BAND, job) == []


async def test_what_a_refresh_needs_goes_with_it(
    of: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Undone no more once it isn't shown any more: the former picture isn't kept longer."""
    monkeypatch.setattr(tidying, "YOUNG", -60.0)
    of.has(BAND, picture=drawn(400))
    await of.looked_up(BAND)
    of.has(BAND, picture=drawn(900))
    await of.refresh(BAND)
    await tidying.once(of.client.app)
    kept = {p.read_bytes() for p in of.service.staging.iterdir()}
    assert kept == {drawn(400), drawn(900)}
    monkeypatch.setattr(fresh, "KEPT_FOR", -1.0)
    time.sleep(0.01)
    await tidying.once(of.client.app)
    assert [p.read_bytes() for p in of.service.staging.iterdir()] == [drawn(900)]


async def test_what_changed_while_it_looked_is_left(of: Setup) -> None:
    of.has(BAND, OLD, picture=drawn(400))
    await of.looked_up(BAND)
    of.has(BAND, NEW, picture=drawn(900))
    hooks = artists.artist_hooks(of.service, of.store)
    assert hooks.prepare is not None and hooks.record is not None
    said = {"group": "g", "mine": False, "topics": ALL}
    params = {"library": 1, "names": {BAND: "Band"}, "refresh": said}
    job = {"id": 99, "library": "1:artists", "kind": "artists", "params": params}
    given = {**params, **hooks.prepare(job, BAND)}
    found = artists_for_tests.look_up(BAND, given, None)  # type: ignore[arg-type]
    await of.chosen(BAND, drawn(500, 200))
    before = of.now(BAND)
    assert hooks.record(job, BAND, "done", found)["state"] == "not done"
    assert of.now(BAND) == before and of.store.of(99) == {}


@pytest.mark.parametrize("first", ["picture", "bio"])
async def test_the_users_files_come_back_in_either_order(of: Setup, first: str) -> None:
    """Both replaced, one refresh after the other, and each undone by itself."""
    band = of.music / "Band"
    (band / "Folder.jpg").write_bytes(drawn(300, 200))
    (band / "artist.nfo").write_bytes(OWN_NFO)
    of.has(BAND, NEW, picture=drawn(900))
    await of.looked_up(BAND)
    before = of.files()
    jobs = {t: await of.refresh(BAND, t, mine=True) for t in ("picture", "bio")}
    left = "bio" if first == "picture" else "picture"
    assert await of.undo(BAND, jobs[first])
    assert of.stands(BAND, jobs[left]) == [left]
    assert (of.files()["Band/artist.nfo"] == OWN_NFO) is (first == "bio")
    assert await of.undo(BAND, jobs[left])
    assert of.files() == before


async def test_two_undone_at_once(of: Setup) -> None:
    """The second waits for the first."""
    of.has(BAND, OLD, picture=drawn(300))
    await of.looked_up(BAND)
    before = of.files()
    of.has(BAND, NEW, picture=drawn(900))
    jobs = [await of.refresh(BAND, topic) for topic in ("picture", "bio")]
    asked = [refresh_undone(of.service, 1, BAND, job, ALL) for job in reversed(jobs)]
    assert None not in asked
    of.client.app[SCHEDULER_KEY].poke()
    await idle(of.client)
    assert of.files() == before


async def test_a_biography_file_in_an_unknown_encoding(of: Setup) -> None:
    nfo = b'<?xml version="1.0" encoding="utf8mb4"?><artist><biography>x</biography></artist>'
    (of.music / "Band" / "artist.nfo").write_bytes(nfo)
    of.has(BAND, NEW, picture=drawn(900))
    job = await of.refresh(BAND)
    assert of.stands(BAND, job) and of.files()["Band/artist.nfo"] == nfo


async def test_files_deleted_by_hand_are_written_again(of: Setup) -> None:
    """What the curator wrote and isn't in the folder any more is as good as not there: a
    refresh writes it again, as new; and so does a look-up that is asked for."""
    of.has(BAND, OLD, picture=drawn(400), background=drawn(500))
    await of.looked_up(BAND)
    before = of.now(BAND)
    here = of.music / "Band"
    for name in ("folder.jpg", "artist.jpg", "artist.nfo"):
        (here / name).unlink()
    job = await of.refresh(BAND)
    assert of.came(BAND, job) == (["picture", "bio"], [], {"background": 1})
    assert of.store.of(job)[BAND]["changes"][0]["rows"][0]["was"] == ""
    assert of.files() == before[0]
    # A third run, the files being there, writes nothing.
    assert of.came(BAND, await of.refresh(BAND)) == ([], [], dict.fromkeys(ALL, 1))
    assert of.files() == before[0]


async def test_a_look_up_asked_for_writes_files_deleted_by_hand_again(of: Setup) -> None:
    of.has(BAND, OLD, picture=drawn(400), background=drawn(500))
    await of.looked_up(BAND)
    before = of.files()
    here = of.music / "Band"
    for name in ("folder.jpg", "artist.jpg", "artist.nfo"):
        (here / name).unlink()
    sent = await of.client.post("/api/libraries/1/artists/look-up", json={"artists": [BAND]})
    asked = (await sent.json())["job"]["id"]
    await idle(of.client)
    # It says "written" because it wrote them, not before.
    assert of.files() == before
    [unit] = of.client.app[JOBS_KEY].results(asked)
    assert unit["result"]["state"] == "written"


async def renamed(of: Setup) -> int:
    """The artist's folder given another name by a Rename of its albums, once their album artist
    was changed by an edit written at once."""
    folders, jobs = ["Band/2001 - One", DUETS], of.client.app[JOBS_KEY]
    edit = {"folders": folders, "album": {"albumartist": "The Band"}, "write": True}
    assert (await of.client.post("/api/libraries/1/edit", json=edit)).status < 300
    await idle(of.client)
    for _ in range(100):
        if any(j["kind"] == "apply" for j in jobs.all()):
            break
        await asyncio.sleep(0.1)
    await idle(of.client)
    sent = await of.client.post(
        "/api/libraries/1/edit", json={"folders": folders, "album": {}, "rename": True}
    )
    assert sent.status < 300, await sent.text()
    await asyncio.sleep(0.5)
    await idle(of.client)
    applied = [int(j["id"]) for j in jobs.all() if j["kind"] == "apply"]
    return max(applied)


@pytest.mark.parametrize("first", ["refresh", "rename"])
async def test_after_a_rename_a_refresh_is_undone_in_either_order(of: Setup, first: str) -> None:
    """The refresh wrote the artist's files, a Rename moved their folder; whichever is undone
    first, the other finds nothing wrong, and the folder is the one there was."""
    of.has(BAND, NEW, picture=drawn(900))
    job = await of.refresh(BAND)
    rename = await renamed(of)
    refresh_first = first == "refresh"
    if refresh_first:
        assert await of.undo(BAND, job)
    else:
        await undo_rename(of, rename)
    if not refresh_first:
        assert await of.undo(BAND, job)
    else:
        await undo_rename(of, rename)
    jobs = of.client.app[JOBS_KEY]
    units = [jobs.results(j["id"]) for j in jobs.all() if j["kind"] == "undo"]
    assert {u["result"]["state"] for each in units for u in each} == {"undone"}
    assert not (of.music / "The Band").exists() and (of.music / "Band").is_dir()
    assert of.stands(BAND, job) == [] and not [p for p in of.files() if p.endswith(".nfo")]


async def undo_rename(of: Setup, job: int) -> None:
    sent = await of.client.post(f"/api/jobs/{job}/undo", json={})
    assert sent.status == 202, await sent.text()
    await idle(of.client)


async def test_a_refresh_of_many_artists_is_undone_by_one_job(of: Setup) -> None:
    """Not one job for each artist, which the screens listed by the hundred."""
    for mbid in (BAND, KITE):
        of.has(mbid, OLD, picture=drawn(300))
    await of.looked_up(BAND, KITE)
    before = of.files()
    for mbid in (BAND, KITE):
        of.has(mbid, NEW, picture=drawn(900))
    said = {"group": "g", "mine": False, "topics": ALL}
    params = {"library": 1, "names": {BAND: "Band", KITE: "Kite"}, "refresh": said}
    job = of.client.app[JOBS_KEY].add("1:artists", "artists", [BAND, KITE], params)
    of.client.app[SCHEDULER_KEY].poke()
    await idle(of.client)
    assert of.files() != before
    count = len(of.client.app[JOBS_KEY].all())
    wanted = [(BAND, job, ["picture", "background", "bio"]), (KITE, job, ["picture", "bio"])]
    wanted.append(("not-an-artist", job, ALL))
    made = refresh_undone_all(of.service, 1, wanted)
    # The two go back the same way for the picture and the biography: one job; the one that
    # also has a background: another, which is the same kind.
    assert len(made) <= 2 and len(of.client.app[JOBS_KEY].all()) == count + len(made)
    of.client.app[SCHEDULER_KEY].poke()
    await idle(of.client)
    assert of.files() == before
