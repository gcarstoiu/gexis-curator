# SPDX-License-Identifier: GPL-3.0-or-later
"""A refresh of covers and release tags (decision 0131), from the job to what is in the files
and back. The services are stand-ins (refreshed_for_tests.py)."""

import asyncio
import hashlib
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import Image, ImageType, MediaFile
from refreshed_for_tests import KINDS, picture, release, tell
from world_for_tests import WORLD, ident

from gexis_curator import one_go
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.apply import APPLY_KEY, album_history, queue_cover
from gexis_curator.config import Config
from gexis_curator.fresh import FRESH_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.keys import KEYS_KEY
from gexis_curator.library import PICKED
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[..., Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
HOSTS = ("musicbrainz.org", "coverartarchive.org", "webservice.fanart.tv", "assets.fanart.tv")
PASSWORD = "a fairly long test passphrase"
TIDE = ["Ebb", "Flow"]


async def never_breached(_password: str) -> bool:
    return False


class Curator:
    def __init__(self, client: Client, root: Path) -> None:
        self.client, self.root = client, root
        self.jobs = client.app[JOBS_KEY]
        self.apply = client.app[APPLY_KEY]
        self.proposals = client.app[MATCH_KEY].proposals

    async def post(self, path: str, body: dict[str, Any]) -> Any:
        response = await self.client.post(path, json=body)
        data = await response.json()
        assert response.status < 300, (path, data)
        return data

    async def idle(self) -> None:
        for _ in range(1200):
            await asyncio.sleep(0.05)
            if not self.jobs.runnable():
                return
        raise TimeoutError

    async def run(
        self, action: str, *folders: str, refresh: bool = True, mine: bool = False
    ) -> int:
        more: dict[str, Any] = {"covers": {"album": {}, "tracks": {}, "find_cover": True}}
        params = {
            **more.get(action, {}),
            **({"refresh": {"group": "g", "mine": mine}} if refresh else {}),
        }
        job = one_go.start(self.jobs, 1, action, folders, params)
        self.client.app[SCHEDULER_KEY].poke()
        await self.idle()
        return job

    async def undo(self, job: int) -> None:
        await self.post(f"/api/jobs/{job}/undo", {})
        await self.idle()

    async def identified(self, *folders: str) -> None:
        """Identified and used, as from Identify: their files name the release."""
        await self.post("/api/libraries/1/match", {})
        await self.idle()
        found = [self.found(f) for f in folders]
        assert [f["state"] for f in found] == ["sure"] * len(folders), found
        await self.post("/api/libraries/1/use", {"proposals": [f["id"] for f in found]})
        await self.idle()

    def came(self, job: int, folder: str = "Tide") -> dict[str, Any]:
        return self.client.app[FRESH_KEY].of(job)[folder]

    def result(self, job: int, folder: str = "Tide") -> dict[str, Any]:
        return self.jobs.result(job, folder) or {}

    def found(self, folder: str = "Tide") -> dict[str, Any]:
        found = self.proposals.find(1, folder)
        assert found is not None
        return found

    def tag(self, field: str, folder: str = "Tide") -> list[Any]:
        files = sorted((self.root / folder).rglob("0*"))
        return [getattr(MediaFile(str(f)), field) for f in files]

    def snapshot(self) -> dict[str, str]:
        return {
            p.relative_to(self.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(self.root.rglob("*"))
            if p.is_file()
        }

    async def pick(self, data: bytes, folder: str = "Tide") -> int:
        """A cover chosen by hand, written at once."""
        path = self.root.parent / "picked.jpg"
        path.write_bytes(data)
        library = self.client.app[MATCH_KEY].libraries.found(1)
        assert library is not None
        job = queue_cover(self.apply, library, folder, str(path))
        self.client.app[SCHEDULER_KEY].poke()
        await self.idle()
        return job


def album(
    root: Path,
    folder: str,
    title: str,
    tracks: list[str],
    kinds: tuple[str, ...] = ("flac", "mp3"),
    first: int = 1,
    cover: bytes | None = None,
    artist: str = "Aldo",
) -> None:
    (root / folder).mkdir(parents=True, exist_ok=True)
    for n, name in enumerate(tracks, 1):
        kind = kinds[(n - 1) % len(kinds)]
        path = root / folder / f"{first + n - 1:02d} Song.{kind}"
        shutil.copyfile(SILENCE / f"silence.{kind}", path)
        media = MediaFile(str(path))
        media.title, media.track, media.album, media.artist = name, n, title, artist
        media.albumartist, media.mb_albumid = artist, ident(title)
        media.mb_releasegroupid = ident(f"{title} group")
        if cover:
            media.images = [Image(cover, type=ImageType.front)]
        media.save()
    if cover:
        (root / folder / "cover.jpg").write_bytes(cover)


@pytest.fixture
async def made(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[], Awaitable[Curator]]:
    """The curator over what is in the folder "music" by then."""
    (tmp_path / "world").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "music").mkdir()
    monkeypatch.setenv(WORLD, str(tmp_path / "world"))
    tell(releases={ident("Tide"): release("Tide", TIDE)})

    async def make() -> Curator:
        root = tmp_path / "music"
        client = await aiohttp_client(
            create_app(
                Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(root,)),
                cost=Scrypt(n=2**10),
                breach_check=never_breached,
                kinds=KINDS,
                intervals=dict.fromkeys(HOSTS, 0.0),
            )
        )
        curator = Curator(client, root)
        await curator.post("/api/setup", {"password": PASSWORD, "again": PASSWORD})
        body = {"folder": str(root), "mode": "inplace", "players": ["lyrion"]}
        await curator.post("/api/libraries", body)
        await curator.post("/api/libraries/1/scan", {})
        await curator.idle()
        return curator

    return make


Made = Callable[[], Awaitable[Curator]]


# Covers ------------------------------------------------------------------------------------


async def test_a_larger_cover_is_written_and_undone(made: Made, tmp_path: Path) -> None:
    old = picture(1, 300)
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=old)
    tell(covers={ident("Tide"): [1, 900]})
    curator = await made()
    before = curator.snapshot()
    job = await curator.run("covers", "Tide")
    assert curator.result(job)["wrote"] == ["covers"]
    new = (curator.root / "Tide" / "cover.jpg").read_bytes()
    assert new == picture(1, 900)
    assert [i[0].data for i in curator.tag("images")] == [new, new]
    came = curator.came(job)
    [entry] = came["changes"]
    assert entry["rows"] == [{"field": "Cover", "was": "300 × 300", "to": "900 × 900"}]
    assert (entry["topic"], entry["source"], entry["n"]) == ("cover", "Cover Art Archive", 1)
    pictures = curator.client.app[FRESH_KEY].pictures
    assert (pictures / entry["before"]).is_file() and (pictures / entry["after"]).is_file()
    assert came["kept"] == [] and came["same"] == {}
    # Asked again, it is the one there is.
    again = await curator.run("covers", "Tide")
    assert curator.result(again)["state"] == "nothing", curator.result(again)
    assert curator.came(again) == {"changes": [], "kept": [], "same": {"cover": 1}}
    await curator.undo(job)
    assert curator.snapshot() == before


@pytest.mark.parametrize(
    "theirs",
    [[1, 600], [1, 640], [2, 500], None],
    ids=["the same", "the same, hardly larger", "another, smaller", "none"],
)
async def test_a_cover_that_doesnt_take_its_place_isnt_written(
    made: Made, tmp_path: Path, theirs: list[int] | None
) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 600))
    tell(covers={ident("Tide"): theirs} if theirs else {})
    curator = await made()
    before = curator.snapshot()
    job = await curator.run("covers", "Tide")
    assert curator.result(job)["state"] == "nothing"
    # What the source has is the same, or worse; where it has none, the run says that instead.
    # Smaller than the album's own, it says that its own is larger and stays; the same is the same.
    smaller = theirs is not None and theirs[1] < 600
    same = {"cover": 1} if theirs and not smaller else {}
    larger = {"larger": {"cover": 1}} if smaller else {}
    assert curator.came(job) == {"changes": [], "kept": [], "same": same, **larger}
    assert curator.result(job)["says"]["state"] == ("same" if theirs else "none")
    assert curator.snapshot() == before
    # It had no proposal, and has none.
    assert curator.proposals.find(1, "Tide") is None


async def test_each_album_of_a_folder_has_its_own_cover(made: Made, tmp_path: Path) -> None:
    """Both have one: the first's is the one its source has, the other's is smaller."""
    root = tmp_path / "music"
    album(root, "Both", "Tide", TIDE, cover=picture(1, 600))
    album(root, "Both", "Ebb", ["Shore", "Sand"], first=3, cover=picture(2, 300))
    (root / "Both" / "cover.jpg").unlink()
    tell(covers={ident("Tide"): [1, 600], ident("Ebb"): [2, 800]})
    curator = await made()
    before = curator.snapshot()
    job = await curator.run("covers", "Both")
    held = [images[0].data for images in curator.tag("images", "Both")]
    assert held == [picture(1, 600)] * 2 + [picture(2, 800)] * 2
    assert not (root / "Both" / "cover.jpg").exists()
    [entry] = curator.came(job, "Both")["changes"]
    assert entry["rows"] == [{"field": "Cover", "was": "300 × 300", "to": "800 × 800"}]
    await curator.undo(job)
    assert curator.snapshot() == before


async def test_a_source_that_fails_leaves_the_cover(made: Made, tmp_path: Path) -> None:
    """fanart.tv comes first and is busy: what the next source has doesn't take its place."""
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 600))
    tell(covers={ident("Tide"): [2, 900]}, down=["webservice.fanart.tv"])
    curator = await made()
    curator.client.app[KEYS_KEY].keys.put("fanart", "made-up-key")
    before = curator.snapshot()
    order = {
        "topic": "cover",
        "sources": [{"id": s, "on": True} for s in ("fanart", "caa", "theaudiodb")],
    }
    await curator.post("/api/sources?profile=1", order)
    job = await curator.run("covers", "Tide")
    result = curator.result(job)
    assert (result["state"], result["code"]) == ("not edited", "service"), result
    assert "fanart.tv" in result["reason"]
    assert curator.client.app[FRESH_KEY].of(job) == {}
    assert curator.snapshot() == before


@pytest.mark.parametrize("proposed", [False, True])
async def test_a_cover_chosen_by_hand_stays_unless_told_otherwise(
    made: Made, tmp_path: Path, proposed: bool
) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(covers={ident("Tide"): [2, 900]})
    curator = await made()
    if proposed:
        await curator.identified("Tide")
    first = curator.snapshot()
    picked = await curator.pick(picture(1, 400))
    assert curator.apply.picked(1, "Tide")
    before = curator.snapshot()
    job = await curator.run("covers", "Tide")
    assert curator.result(job)["state"] == "nothing"
    assert "yourself" in curator.result(job)["reason"]
    came = curator.came(job)
    assert came["changes"] == [] and came["same"] == {}
    assert came["kept"][0]["rows"] == [{"field": "Cover", "was": "400 × 400", "to": "900 × 900"}]
    assert curator.snapshot() == before
    # The user's own is replaced where that was asked for, and is the user's again undone.
    mine = await curator.run("covers", "Tide", mine=True)
    assert (curator.root / "Tide" / "cover.jpg").read_bytes() == picture(2, 900)
    assert not curator.apply.picked(1, "Tide")
    await curator.undo(mine)
    assert curator.snapshot() == before
    assert curator.apply.picked(1, "Tide")
    await curator.undo(picked)
    assert curator.snapshot() == first
    assert not curator.apply.picked(1, "Tide")


async def test_a_chosen_cover_is_known_without_its_undo_records(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(covers={ident("Tide"): [2, 900]})
    curator = await made()
    await curator.identified("Tide")
    await curator.pick(picture(1, 400))
    await curator.post("/api/undo/clear", {})
    assert album_history(curator.apply, 1, "Tide") == []
    job = await curator.run("covers", "Tide")
    assert len(curator.came(job)["kept"]) == 1
    # Nor does identifying it again forget it.
    await curator.post("/api/libraries/1/match", {"folders": ["Tide"]})
    await curator.idle()
    assert curator.apply.picked(1, "Tide")
    mine = await curator.run("covers", "Tide", mine=True)
    await curator.undo(mine)
    assert curator.apply.picked(1, "Tide")


async def test_a_chosen_cover_is_known_without_a_proposal(made: Made, tmp_path: Path) -> None:
    """By its folder, which it follows through a rename and back."""
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(covers={ident("Tide"): [2, 900]})
    curator = await made()
    await curator.pick(picture(1, 400))
    assert curator.proposals.find(1, "Tide") is None
    await curator.post("/api/undo/clear", {})
    job = await curator.run("covers", "Tide")
    assert len(curator.came(job)["kept"]) == 1
    assert (curator.root / "Tide" / "cover.jpg").read_bytes() == picture(1, 400)
    find = {"album": {}, "tracks": {}, "rename": True}
    renamed = one_go.start(curator.jobs, 1, "rename", ["Tide"], find)
    curator.client.app[SCHEDULER_KEY].poke()
    await curator.idle()
    now = curator.result(renamed)["to"]
    assert now != "Tide"
    assert curator.apply.picked(1, now) and not curator.apply.picked(1, "Tide")
    mine = await curator.run("covers", now, mine=True)
    assert curator.result(mine, now)["state"] == "applied"
    assert not curator.apply.picked(1, now)
    await curator.undo(mine)
    assert curator.apply.picked(1, now)
    await curator.undo(renamed)
    assert curator.apply.picked(1, "Tide") and not curator.apply.picked(1, now)


async def test_a_larger_cover_in_the_tracks_stays(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=picture(1, 1400))
    (tmp_path / "music" / "Tide" / "cover.jpg").write_bytes(picture(1, 300))
    tell(covers={ident("Tide"): [1, 600]})
    curator = await made()
    before = curator.snapshot()
    job = await curator.run("covers", "Tide")
    assert curator.came(job)["larger"] == {"cover": 1}
    assert curator.came(job)["same"] == {}
    assert curator.snapshot() == before


@pytest.mark.parametrize("refresh", [True, False])
async def test_a_tracks_other_pictures_stay_beside_a_new_front(
    made: Made, tmp_path: Path, refresh: bool
) -> None:
    """ID3 holds one picture by each description: a back without one was the front's place."""
    album(tmp_path / "music", "Tide", "Tide", TIDE, kinds=("mp3", "aiff"))
    others = [
        Image(picture(7, 200), desc="", type=ImageType.back),
        Image(picture(8, 200), desc="Front cover", type=ImageType.artist),
    ]
    for path in (tmp_path / "music" / "Tide").glob("0*"):
        media = MediaFile(str(path))
        media.images = [Image(picture(1, 300), desc="Cover", type=ImageType.front), *others]
        media.save()
    tell(covers={ident("Tide"): [1, 900]})
    curator = await made()
    before = curator.snapshot()
    job = await curator.run("covers", "Tide", refresh=refresh)
    for images in curator.tag("images"):
        held = {i.type: i.data for i in images}
        assert held == {
            ImageType.front: picture(1, 900),
            **{i.type: i.data for i in others},
        }
    await curator.undo(job)
    assert curator.snapshot() == before


async def test_a_cover_chosen_in_edit_is_the_users_too(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    (tmp_path / "music" / "own.jpg").write_bytes(picture(1, 400))
    tell(covers={ident("Tide"): [2, 900]})
    curator = await made()
    cover = {"path": str(tmp_path / "music" / "own.jpg")}
    body = {"folders": ["Tide"], "album": {}, "cover": cover, "write": True}
    await curator.post("/api/libraries/1/edit", body)
    await curator.idle()
    libraries = curator.apply.libraries
    assert libraries.hinted(1, PICKED) == {"Tide"}
    # One written by a version that noted nothing is known by its undo record.
    libraries.hint(1, "Tide", PICKED, False)
    assert curator.apply.picked(1, "Tide")
    job = await curator.run("covers", "Tide")
    assert len(curator.came(job)["kept"]) == 1


# Release tags --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("id3", "players"),
    [("2.4", ["lyrion"]), ("2.3", ["lyrion"]), ("2.3", ["plex"]), ("2.4", ["jellyfin", "plex"])],
)
async def test_right_after_identifying_nothing_is_new(
    made: Made, tmp_path: Path, id3: str, players: list[str]
) -> None:
    kinds = ("flac", "mp3", "m4a", "ogg", "opus", "wav", "aiff", "wma", "wv", "ape", "mpc", "dsf")
    tracks = [f"Wave {n}" for n in range(1, len(kinds) + 1)]
    album(tmp_path / "music", "Tide", "Tide", tracks, kinds, artist="Aldo & Bea")
    both = release("Tide", tracks, artists=["Aldo", "Bea"], composer="Cyd")
    tell(releases={ident("Tide"): both})
    curator = await made()
    await curator.post("/api/libraries/1/id3", {"id3": id3})
    await curator.post("/api/libraries/1/players", {"players": players, "favour": players[0]})
    await curator.identified("Tide")
    assert curator.tag("mb_trackid")[0]
    before = curator.snapshot()
    job = await curator.run("tags", "Tide")
    assert curator.came(job) == {"changes": [], "kept": [], "same": {"tags": 1}}, curator.came(job)
    assert curator.result(job)["state"] == "nothing"
    assert curator.snapshot() == before
    assert curator.found()["state"] == "applied"


async def test_what_the_release_says_now_is_written_and_undone(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    curator = await made()
    await curator.identified("Tide")
    before, was = curator.snapshot(), curator.found()
    now = release("Tide", ["Ebb", "Flood"], ids=[TIDE], first="1998-05-06", composer="Cyd")
    tell(releases={ident("Tide"): now})
    job = await curator.run("tags", "Tide")
    result = curator.result(job)
    assert (result["state"], result["what"], result["wrote"]) == ("applied", "tags", ["tags"])
    assert curator.tag("title") == ["Ebb", "Flood"]
    assert curator.tag("original_year") == [1998, 1998]
    assert curator.tag("composer") == ["Cyd", "Cyd"]
    [entry] = curator.came(job)["changes"]
    assert (entry["topic"], entry["source"]) == ("tags", "MusicBrainz")
    rows = {r["field"]: (r["was"], r["to"]) for r in entry["rows"]}
    assert rows["Track 2"] == ("Flow", "Flood")
    assert rows["First released"] == ("2000-01-02", "1998-05-06")
    assert rows["Composer"] == ("", "Cyd")
    # No file got another name, and no cover file was made.
    assert sorted(curator.snapshot()) == sorted(before)
    after = curator.found()
    assert after["state"] == "applied"
    assert after["chosen"]["release"] == was["chosen"]["release"] == ident("Tide")
    assert after["candidates"] == was["candidates"]
    libraries = curator.client.app[MATCH_KEY].libraries
    assert after["detail"]["seen"] == libraries.signature(1, "Tide")
    library = libraries.found(1)
    assert library is not None
    assert curator.client.app[MATCH_KEY].reasons(library) == {}
    assert [c["what"] for c in album_history(curator.apply, 1, "Tide")] == ["tags", "identify"]
    await curator.undo(job)
    assert curator.snapshot() == before
    assert curator.found()["chosen"]["release"] == ident("Tide")


async def test_what_was_typed_stays_unless_told_otherwise(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    curator = await made()
    await curator.identified("Tide")
    body = {
        "folders": ["Tide"],
        "album": {"label": "Mine", "original_year": 1970},
        "tracks": {"01 Song.flac": {"title": "Ebbing"}},
        "write": True,
    }
    await curator.post("/api/libraries/1/edit", body)
    await curator.idle()
    before = curator.snapshot()
    tell(releases={ident("Tide"): release("Tide", ["Ebb", "Flow"], ids=[TIDE], date="2002-03-04")})
    job = await curator.run("tags", "Tide")
    assert curator.tag("title") == ["Ebbing", "Flow"]
    assert curator.tag("label") == ["Mine", "Mine"]
    assert curator.tag("year") == [2002, 2002]
    came = curator.came(job)
    kept = {r["field"]: (r["was"], r["to"]) for r in came["kept"][0]["rows"]}
    assert kept == {
        "Track 1": ("Ebbing", "Ebb"),
        "Label": ("Mine", "A Label"),
        "First released": ("1970-01-02", "2000-01-02"),
    }
    assert [r["field"] for r in came["changes"][0]["rows"]] == ["Release date"]
    assert set(curator.found()["detail"]["hand"]) == {"label", "original_year", "title"}
    # What nothing but the typed differs in has nothing new.
    again = await curator.run("tags", "Tide")
    assert curator.result(again)["state"] == "nothing", curator.result(again)
    assert len(curator.came(again)["kept"]) == 1 and curator.came(again)["same"] == {}
    mine = await curator.run("tags", "Tide", mine=True)
    assert curator.tag("title") == ["Ebb", "Flow"]
    assert curator.tag("label") == ["A Label", "A Label"]
    assert curator.came(mine)["kept"] == []
    assert not curator.found()["detail"].get("hand")
    await curator.undo(mine)
    assert curator.tag("title") == ["Ebbing", "Flow"]
    assert set(curator.found()["detail"]["hand"]) == {"label", "original_year", "title"}
    await curator.undo(job)
    assert curator.snapshot() == before


@pytest.mark.parametrize(
    ("field", "value"),
    [("composer", "Me"), ("lyricist", "Me"), ("arranger", "Me"), ("albumtype", "live")],
)
async def test_what_was_typed_for_one_of_several_stays(
    made: Made, tmp_path: Path, field: str, value: str
) -> None:
    """Edit has one composer, a release a list of them, in the same tag."""
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    credited = release("Tide", TIDE, composer="Cyd")
    for track in credited["media"][0]["tracks"]:
        of = track["recording"]["relations"]
        for kind, among in (("lyricist", of[0]["work"]["relations"]), ("arranger", of)):
            who = {"id": ident(kind), "name": kind.title(), "sort-name": kind.title()}
            among.append({"target-type": "artist", "type": kind, "artist": who})
    tell(releases={ident("Tide"): credited})
    curator = await made()
    await curator.identified("Tide")
    first = curator.tag(field)
    typed = {field: value}
    body = {"folders": ["Tide"], "write": True, "album": {}}
    if field == "albumtype":
        body["album"] = typed
    else:
        body["tracks"] = {"01 Song.flac": typed}
    await curator.post("/api/libraries/1/edit", body)
    await curator.idle()
    before, had = curator.snapshot(), curator.tag(field)
    assert had[0] == value != first[0]
    job = await curator.run("tags", "Tide")
    assert curator.came(job)["changes"] == [] and len(curator.came(job)["kept"]) == 1
    assert curator.snapshot() == before
    mine = await curator.run("tags", "Tide", mine=True)
    assert curator.tag(field) == first
    assert not curator.found()["detail"].get("hand")
    await curator.undo(mine)
    assert curator.snapshot() == before
    assert curator.found()["detail"]["hand"] == [field]


async def test_a_track_taken_off_the_release_is_left_alone(made: Made, tmp_path: Path) -> None:
    parts = ["Sonata Part 1", "Sonata Part 2", "Sonata Part 3"]
    album(tmp_path / "music", "Tide", "Tide", parts)
    tell(releases={ident("Tide"): release("Tide", parts)})
    curator = await made()
    await curator.identified("Tide")
    second = (curator.root / "Tide" / "02 Song.mp3").read_bytes()
    left = [parts[0], parts[2]]
    tell(releases={ident("Tide"): release("Tide", left, ids=[left])})
    await curator.run("tags", "Tide")
    assert curator.tag("title") == parts and curator.tag("track") == [1, 2, 2]
    assert (curator.root / "Tide" / "02 Song.mp3").read_bytes() == second


async def test_undone_under_what_was_written_since(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(covers={ident("Tide"): [1, 700]})
    curator = await made()
    await curator.identified("Tide")
    edit = {"folders": ["Tide"], "album": {"label": "Mine"}, "write": True}
    await curator.post("/api/libraries/1/edit", edit)
    await curator.idle()
    before = curator.snapshot()
    tags = await curator.run("tags", "Tide", mine=True)
    covers = await curator.run("covers", "Tide")
    assert curator.tag("label") == ["A Label", "A Label"]
    await curator.undo(tags)
    assert curator.tag("label") == ["Mine", "Mine"] and all(curator.tag("images"))
    found = curator.found()
    assert found["detail"]["hand"] == ["label"]
    assert found["chosen"]["release"] == ident("Tide")
    await curator.undo(covers)
    assert curator.snapshot() == before
    assert curator.found()["detail"]["hand"] == ["label"]


async def test_an_artist_given_one_name_keeps_it(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    curator = await made()
    await curator.identified("Tide")
    one_go.start(
        curator.jobs,
        1,
        "names",
        ["Tide"],
        {"album": {}, "tracks": {}, "respell": {"from": ["Aldo"], "to": "ALDO"}},
    )
    curator.client.app[SCHEDULER_KEY].poke()
    await curator.idle()
    assert curator.tag("artist") == ["ALDO", "ALDO"]
    job = await curator.run("tags", "Tide")
    assert curator.tag("artist") == ["ALDO", "ALDO"]
    kept = {r["field"]: (r["was"], r["to"]) for r in curator.came(job)["kept"][0]["rows"]}
    assert kept == {"Artist": ("ALDO", "Aldo"), "Album artist": ("ALDO", "Aldo")}


async def test_disc_folders_and_two_releases_in_one_folder(made: Made, tmp_path: Path) -> None:
    root = tmp_path / "music"
    album(root, "Discs/CD1", "Discs", ["One", "Two"])
    album(root, "Discs/CD2", "Discs", ["Three", "Two"])
    for path in sorted((root / "Discs").rglob("0*")):
        media = MediaFile(str(path))
        media.disc = int(path.parent.name[2:])
        media.save()
    album(root, "Both", "Tide", TIDE)
    album(root, "Both", "Ebb", ["Shore", "Sand"], first=3)
    # A file without an ID is left alone.
    album(root, "Both", "Loose", ["Alone"], first=9)
    media = MediaFile(str(root / "Both" / "09 Song.flac"))
    media.mb_albumid = None
    media.save()
    discs = [["One", "Two"], ["Three", "Two"]]
    known = {
        ident("Tide"): release("Tide", TIDE),
        ident("Ebb"): release("Ebb", ["Shore", "Sand"]),
        ident("Discs"): release("Discs", *discs),
    }
    tell(releases=known)
    curator = await made()
    alone = (root / "Both" / "09 Song.flac").read_bytes()
    first = await curator.run("tags", "Discs", "Both")
    assert curator.result(first, "Discs")["state"] == "applied"
    assert curator.tag("mb_albumid", "Both")[:4] == [ident("Tide")] * 2 + [ident("Ebb")] * 2
    assert curator.tag("disctotal", "Discs") == [2] * 4
    before = curator.snapshot()
    known[ident("Ebb")] = release("Ebb", ["Shore", "Sands"], ids=[["Shore", "Sand"]])
    known[ident("Discs")] = release("Discs", ["One", "Too"], ["Three", "Two"], ids=discs)
    tell(releases=known)
    job = await curator.run("tags", "Discs", "Both")
    assert curator.tag("title", "Both") == [*TIDE, "Shore", "Sands", "Alone"]
    assert curator.tag("title", "Discs") == ["One", "Too", "Three", "Two"]
    [entry] = curator.came(job, "Discs")["changes"]
    assert entry["rows"] == [{"field": "Disc 1, track 2", "was": "Two", "to": "Too"}]
    assert (root / "Both" / "09 Song.flac").read_bytes() == alone
    await curator.undo(job)
    assert curator.snapshot() == before


async def test_a_release_merged_removed_or_not_answered(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    curator = await made()
    await curator.identified("Tide")
    before = curator.snapshot()
    tell(down=["musicbrainz.org"])
    busy = await curator.run("tags", "Tide")
    assert curator.result(busy)["code"] == "service"
    assert "MusicBrainz didn’t answer" in curator.result(busy)["reason"]
    tell(down=[], releases={})
    gone = await curator.run("tags", "Tide")
    assert "no longer has the release" in curator.result(gone)["reason"]
    assert curator.result(gone)["state"] == "nothing"
    assert curator.snapshot() == before
    assert curator.found()["state"] == "applied"
    other = ident("Tide, the other")
    tell(releases={ident("Tide"): release("Tide", TIDE, id=other)})
    job = await curator.run("tags", "Tide")
    assert curator.tag("mb_albumid") == [other, other]
    [entry] = curator.came(job)["changes"]
    assert entry["rows"] == [{"field": "MusicBrainz IDs", "was": ident("Tide"), "to": other}]
    found = curator.found()
    assert found["chosen"]["release"] == other
    assert found["candidates"][0]["release"] == other
    await curator.undo(job)
    assert curator.snapshot() == before
    assert curator.found()["chosen"]["release"] == ident("Tide")


async def test_an_album_another_job_has_is_come_back_to(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    curator = await made()
    tell(covers={ident("Tide"): [1, 700]})
    params = {"refresh": {"group": "g", "mine": False}}
    find = {"album": {}, "tracks": {}, "find_cover": True}
    covers = one_go.start(curator.jobs, 1, "covers", ["Tide"], {**find, **params})
    tags = one_go.start(curator.jobs, 1, "tags", ["Tide"], params)
    curator.client.app[SCHEDULER_KEY].poke()
    await curator.idle()
    assert curator.result(covers)["state"] == curator.result(tags)["state"] == "applied"
    assert curator.tag("label") == ["A Label", "A Label"] and all(curator.tag("images"))
