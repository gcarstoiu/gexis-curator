# SPDX-License-Identifier: GPL-3.0-or-later
"""What stands of a folder in Identify whatever a look-up comes to: a release the user picked
or used and titles they typed while the folder was still ahead of a running match, fields they
corrected before a look-up that failed, and the release of a folder whose files changed since.
Over HTTP, with stand-ins for the matching units that can be held, or made to fail."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make
from mediafile import MediaFile

from gexis_curator import jobs as job_queue
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.keys import KEYS_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {"match": "kinds_for_tests:gated_match", "pick": "kinds_for_tests:busy_pick"}
OTHER = "6d3f1a2b-1c2d-4e5f-8a9b-0c1d2e3f4a5b"
ALBUMS = ("Amber", "Birch", "Cedar", "Hard", "Zinc")


async def never_breached(_password: str) -> bool:
    return False


class Curator:
    """A curator over made-up albums, and the gate its matches go through."""

    def __init__(self, client: Client, music: Path) -> None:
        self.client, self.music, self.gate = client, music, music.parent / "gate"

    async def ask(self, path: str, body: Any = None) -> tuple[int, dict[str, Any]]:
        got = await (self.client.get(path) if body is None else self.client.post(path, json=body))
        return got.status, dict(await got.json())

    async def idle(self, but: str = "") -> None:
        """Until every job is done, or every one but those on this queue."""
        jobs = self.client.app[JOBS_KEY]
        for _ in range(600):
            if not [j for j in jobs.runnable() if j["library"] != but]:
                return
            await asyncio.sleep(0.05)
        raise TimeoutError

    async def match(self, *folders: str) -> int:
        status, answer = await self.ask("/api/libraries/1/match", {"folders": list(folders)})
        assert status == 202, answer
        return int(answer["job"]["id"])

    async def scan(self) -> None:
        await self.ask("/api/libraries/1/scan", {})
        await self.idle()

    async def rows(self) -> dict[str, dict[str, Any]]:
        listed = (await self.ask("/api/libraries/1/matches"))[1]
        return {r["folder"]: r for r in listed["rows"]}

    def kept(self, folder: str) -> dict[str, Any]:
        found = self.client.app[MATCH_KEY].proposals.find(1, folder)
        assert found is not None, folder
        return found

    async def use(self, folder: str, **body: Any) -> tuple[int, dict[str, Any]]:
        return await self.ask(f"/api/proposals/{self.kept(folder)['id']}/use", body)

    async def edit(self, folder: str, title: str) -> None:
        body = {"folders": [folder], "album": {}, "tracks": {"01.mp3": {"title": title}}}
        assert (await self.ask("/api/libraries/1/edit", {**body, "write": True}))[0] == 202

    def title(self, folder: str) -> str | None:
        title: str | None = MediaFile(str(self.music / folder / "01.mp3")).title
        return title

    def looked(self) -> list[dict[str, Any]]:
        """Each look-up begun since this was last asked, with what it was given."""
        noted = self.gate / "looked"
        lines = noted.read_text(encoding="utf-8").splitlines() if noted.exists() else []
        noted.unlink(missing_ok=True)
        return [json.loads(line) for line in lines]

    async def begun(self) -> None:
        for _ in range(200):
            if (self.gate / "looked").exists():
                return
            await asyncio.sleep(0.05)
        raise TimeoutError

    def came(self, job: int) -> dict[str, str]:
        units = self.client.app[JOBS_KEY].results(job)
        return {u["subject"]: (u["result"] or {}).get("state", "failed") for u in units}


@pytest.fixture
async def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    music = tmp_path / "music"
    for album in ALBUMS:
        make(music / album / "01.mp3", title="tmp", album=album)
    (tmp_path / "config").mkdir()
    (tmp_path / "gate").mkdir()
    config = Config(
        8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,), acoustid_app_key="APPKEY"
    )
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=KINDS)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    made = Curator(client, music)
    await made.scan()
    return made


# While a match runs ------------------------------------------------------------------------


@pytest.mark.parametrize("many", [24, 2])
async def test_what_is_done_by_hand_while_a_match_runs_stands(
    curator: Curator, monkeypatch: pytest.MonkeyPatch, many: int
) -> None:
    """One folder at a time, and several at once: a pick, a release used, and one that was in
    the middle of its look-up."""
    monkeypatch.setattr(job_queue, "MANY", many)
    await curator.match(*ALBUMS)
    await curator.idle()
    curator.looked()
    (curator.gate / "hold").touch()
    job = await curator.match(*ALBUMS)
    await curator.begun()
    assert (await curator.use("Amber", release=OTHER))[0] == 202  # being looked up now
    assert (await curator.use("Zinc", release=OTHER))[0] == 202  # still to come
    assert (await curator.use("Cedar"))[0] == 202
    # Written at once, not after the match.
    await curator.idle(but="1")
    assert [curator.title(f) for f in ("Amber", "Cedar", "Zinc")] == ["Star"] * 3
    assert curator.kept("Zinc")["chosen"]["release"] == OTHER
    (curator.gate / "hold").unlink()
    await curator.idle()
    rows = await curator.rows()
    assert {f: rows[f]["place"] for f in ALBUMS} == {
        "Amber": "library",
        "Birch": "identify",
        "Cedar": "library",
        "Hard": "identify",
        "Zinc": "library",
    }
    assert [curator.kept(f)["chosen"]["release"] for f in ("Amber", "Zinc")] == [OTHER, OTHER]
    assert [rows[f]["stuck"] for f in ALBUMS] == [None] * 5
    came = curator.came(job)
    assert [came[f] for f in ALBUMS] == [
        "left alone",
        "sure",
        "left alone",
        "review",
        "left alone",
    ]
    assert "Zinc" not in {one["folder"] for one in curator.looked()} or many == 2
    # Identified again on purpose, it is looked up like any other.
    await curator.match("Zinc")
    await curator.idle()
    assert [one["folder"] for one in curator.looked()] == ["Zinc"]
    assert (await curator.rows())["Zinc"]["state"] == "sure"


async def test_what_was_taken_back_meanwhile_isn_t_written_as_the_match_ends(
    curator: Curator,
) -> None:
    [library] = (await curator.ask("/api/libraries"))[1]["libraries"]
    await curator.match("Hard", "Zinc")
    await curator.idle()
    profile = library["profile"]["id"]
    await curator.ask(f"/api/matching?profile={profile}", {"sure": "apply"})
    (curator.gate / "hold").touch()
    await curator.match("Hard", "Amber", "Zinc")
    await curator.begun()
    await curator.use("Zinc")
    await curator.idle(but="1")
    job = curator.kept("Zinc")["detail"]["applied_by"]
    await curator.ask(f"/api/jobs/{job}/undo", {})
    await curator.idle(but="1")
    (curator.gate / "hold").unlink()
    await curator.idle()
    assert [curator.title(f) for f in ("Amber", "Zinc")] == ["Star", "tmp"]
    assert curator.kept("Zinc")["state"] == "sure"


async def test_titles_typed_during_the_first_identifying_stand(curator: Curator) -> None:
    (curator.gate / "hold").touch()
    job = await curator.match(*ALBUMS)
    await curator.begun()
    await curator.edit("Zinc", "Typed by hand")
    await curator.idle(but="1")
    assert curator.title("Zinc") == "Typed by hand"
    (curator.gate / "hold").unlink()
    await curator.idle()
    row = (await curator.rows())["Zinc"]
    assert (row["state"], row["hand"], row["place"]) == ("applied", True, "identify")
    assert (curator.title("Zinc"), curator.came(job)["Zinc"]) == ("Typed by hand", "left alone")


async def test_a_pick_taken_back_leaves_the_folder_to_the_match(curator: Curator) -> None:
    await curator.match("Hard", "Zinc")
    await curator.idle()
    curator.looked()  # or the second is taken for begun by the first's
    (curator.gate / "hold").touch()
    await curator.match("Hard", "Zinc")
    await curator.begun()
    zinc = curator.kept("Zinc")["id"]
    assert (await curator.ask(f"/api/proposals/{zinc}/pick", {"release": OTHER}))[0] == 202
    await curator.idle(but="1")
    assert curator.kept("Zinc")["state"] == "picked"
    assert (await curator.ask(f"/api/proposals/{zinc}/unpick", {}))[0] == 200
    curator.looked()
    (curator.gate / "hold").unlink()
    await curator.idle()
    assert [one["folder"] for one in curator.looked()] == ["Zinc"]


async def test_an_album_something_else_works_on_is_looked_up_after_it(curator: Curator) -> None:
    """One of Library's actions has it as the match comes to it: neither takes it from the
    other."""
    await curator.match("Zinc")
    await curator.idle()
    curator.looked()
    for folder in ("Amber", "Birch"):
        (curator.gate / f"hold {folder}").touch()
    job = await curator.match("Amber", "Zinc", "Birch")
    await curator.begun()
    store = curator.client.app[MATCH_KEY].proposals
    zinc = curator.kept("Zinc")
    store.set_state(zinc["id"], "applying", {**zinc["detail"], "was": "sure", "held_by": 999})
    assert [one["folder"] for one in curator.looked()] == ["Amber"]
    (curator.gate / "hold Amber").unlink()
    # The match goes on with the next, and comes back to it before it ends.
    await curator.begun()
    assert curator.came(job)["Zinc"] == "waiting" and curator.kept("Zinc")["state"] == "applying"
    store.set_state(zinc["id"], "sure", zinc["detail"])
    (curator.gate / "hold Birch").unlink()
    await curator.idle()
    assert curator.came(job) == dict.fromkeys(("Amber", "Zinc", "Birch"), "sure")
    assert [one["folder"] for one in curator.looked()] == ["Birch", "Zinc"]


async def test_a_folder_gone_from_the_library_gets_no_result(curator: Curator) -> None:
    (curator.gate / "hold").touch()
    await curator.match("Hard", "Zinc")
    await curator.begun()
    curator.client.app[MATCH_KEY].libraries.left(1, "Zinc", [])  # as moved into the library
    (curator.gate / "hold").unlink()
    await curator.idle()
    assert curator.client.app[MATCH_KEY].proposals.find(1, "Zinc") is None


# A look-up that failed ---------------------------------------------------------------------


async def test_a_look_up_that_failed_changes_nothing(curator: Curator) -> None:
    await curator.match("Cedar", "Hard")
    await curator.idle()
    await curator.use("Cedar")
    await curator.idle()
    await curator.edit("Cedar", "Corrected by hand")
    await curator.idle()
    before = {f: curator.kept(f) for f in ("Cedar", "Hard")}
    assert before["Cedar"]["detail"]["hand"] == ["title"]
    (curator.gate / "busy").touch()
    job = await curator.match("Cedar", "Hard", "Zinc")
    await curator.idle()
    units = curator.client.app[JOBS_KEY].get(job)
    assert units is not None and units["units"]["failed"] == 3
    rows = await curator.rows()
    for folder in ("Cedar", "Hard"):
        after = curator.kept(folder)
        for key in ("state", "candidates", "chosen"):
            assert after[key] == before[folder][key], (folder, key)
        assert rows[folder]["look_failed"] == "MusicBrainz is busy"
        assert rows[folder]["error"] is None
    # In Library still, and it says there that it wasn't identified again.
    assert rows["Cedar"]["place"] == "library"
    listed = (await curator.ask("/api/libraries/1/albums"))[1]["albums"]
    assert {a["folder"]: a["state"] for a in listed}["Cedar"] == "failed"
    # One that had nothing yet is a failed one, as before. All three are to be tried again.
    assert (rows["Zinc"]["state"], rows["Zinc"]["look_failed"]) == ("failed", None)
    plan = (await curator.ask("/api/libraries/1/match/plan"))[1]
    assert plan["reasons"]["failed"] == 3
    (curator.gate / "busy").unlink()
    await curator.match("Cedar", "Hard", "Zinc")
    await curator.idle()
    rows = await curator.rows()
    assert [rows[f]["look_failed"] for f in ("Cedar", "Hard", "Zinc")] == [None] * 3
    # The correction is still the user's: the release's title isn't offered over it.
    cedar = curator.kept("Cedar")
    assert cedar["detail"]["hand"] == ["title"]
    assert [c["tags"] for c in cedar["chosen"]["changes"]] == [[]]


async def test_only_what_this_match_was_sure_of_is_written_as_it_ends(curator: Curator) -> None:
    """Zinc keeps its release where its look-up failed, and isn't written from what an earlier
    match found of it: the user asked for it to be looked at again."""
    [library] = (await curator.ask("/api/libraries"))[1]["libraries"]
    await curator.match("Hard", "Zinc")
    await curator.idle()
    profile = library["profile"]["id"]
    await curator.ask(f"/api/matching?profile={profile}", {"sure": "apply"})
    (curator.gate / "busy").touch()
    await curator.match("Zinc")
    await curator.idle()
    row = (await curator.rows())["Zinc"]
    assert (row["state"], row["place"], row["look_failed"]) == (
        "sure",
        "identify",
        "MusicBrainz is busy",
    )
    assert curator.title("Zinc") == "tmp"
    # The user can still use what was found before; and a match that goes well writes it.
    (curator.gate / "busy").unlink()
    await curator.match("Zinc")
    await curator.idle()
    assert (curator.title("Zinc"), (await curator.rows())["Zinc"]["place"]) == ("Star", "library")


async def test_words_typed_for_a_written_album_are_those_of_the_try_that_failed(
    curator: Curator,
) -> None:
    await curator.match("Hard")
    await curator.idle()
    first = {"artist": "marram", "album": "lanterns"}
    await curator.use("Hard", release="hard-b", said=first)
    await curator.idle()
    store, hard = curator.client.app[MATCH_KEY].proposals, curator.kept("Hard")
    # Without AcoustID there is nothing heard to keep for the next try.
    store.set_state(hard["id"], hard["state"], {**hard["detail"], "heard": {}})
    curator.looked()

    async def tried(**body: Any) -> dict[str, Any]:
        path = "/api/libraries/1/match"
        assert (await curator.ask(path, {"folders": ["Hard"], **body}))[0] == 202
        await curator.idle()
        [one] = curator.looked()
        return dict(one["said"])

    (curator.gate / "busy").touch()
    # It was found by those words, and says itself what it is now: also after a failure.
    assert await tried() == {}
    assert await tried() == {}
    # Those typed for a try that failed are for the next.
    assert await tried(artist="Oriole") == {"artist": "Oriole"}
    assert await tried() == {"artist": "Oriole"}
    # Undone, the folder is looked for by the words it was found by.
    used = curator.kept("Hard")["detail"]["applied_by"]
    await curator.ask(f"/api/jobs/{used}/undo", {})
    await curator.idle()
    assert await tried() == first
    await curator.use("Hard", release="hard-b", said=first)
    await curator.idle()
    assert await tried(artist="Oriole") == {"artist": "Oriole"}
    (curator.gate / "busy").unlink()
    assert await tried() == {"artist": "Oriole"}


async def test_what_acoustid_said_before_it_stayed_away_is_kept(curator: Curator) -> None:
    make(curator.music / "Hard" / "02.mp3", title="tmp", album="Hard")
    await curator.scan()
    keys = curator.client.app[KEYS_KEY]
    keys.keys.put("acoustid", "USERKEY")
    (curator.gate / "half").touch()
    await curator.match("Hard")
    await curator.idle()
    row = (await curator.rows())["Hard"]
    assert (row["state"], row["error"]) == ("failed", "AcoustID didn’t answer.")
    (curator.gate / "half").unlink()
    curator.looked()
    await curator.match("Hard")
    await curator.idle()
    # The next try has both answers, also of the file it knows nothing of.
    assert [one["heard"] for one in curator.looked()] == [{"01.mp3": ["rec-1"], "02.mp3": []}]
    # Identified again after one that went well, a file it didn't know is asked about again.
    await curator.match("Hard")
    await curator.idle()
    assert [one["heard"] for one in curator.looked()] == [{"01.mp3": ["rec-1"]}]


async def test_a_pick_that_failed_leaves_the_folder_as_it_was(curator: Curator) -> None:
    await curator.match("Hard", "Zinc")
    await curator.idle()
    before = curator.kept("Zinc")
    store = curator.client.app[MATCH_KEY].proposals
    many = [*before["candidates"], {**before["candidates"][0], "release": "busy-one"}]
    store.keep(1, "Zinc", "sure", many, before["chosen"], before["detail"], None)
    assert (await curator.use("Zinc", release="busy-one"))[0] == 202
    await curator.idle()
    row, after = (await curator.rows())["Zinc"], curator.kept("Zinc")
    assert (row["state"], row["pick_failed"], row["undo"]) == ("sure", "MusicBrainz is busy", False)
    assert (after["chosen"], after["candidates"]) == (before["chosen"], many)
    # A link to nothing says so in words; and one of an album's page isn't looked up at all.
    hard = curator.kept("Hard")["id"]
    none = "00000000-0000-4000-8000-000000000000"
    await curator.ask(f"/api/proposals/{hard}/pick", {"release": none})
    await curator.idle()
    row = (await curator.rows())["Hard"]
    assert (row["state"], row["pick_failed"]) == ("review", "there is no release by that link")
    for way in ("pick", "use"):
        link = {"release": f"https://musicbrainz.org/release-group/{OTHER}"}
        status, said = await curator.ask(f"/api/proposals/{hard}/{way}", link)
        assert (status, said["error"]) == (422, "album link")
        assert said["message"].startswith("that is the link of an album with several releases.")
    link = {"release": f"https://musicbrainz.org/recording/{OTHER}"}
    status, said = await curator.ask(f"/api/proposals/{hard}/pick", link)
    assert (status, said["error"]) == (422, "link")
    # The next release picked settles it.
    await curator.use("Zinc")
    await curator.idle()
    row = (await curator.rows())["Zinc"]
    assert (row["place"], row["pick_failed"]) == ("library", None)


# Files that changed since ------------------------------------------------------------------


async def test_use_all_leaves_out_a_folder_whose_files_changed(curator: Curator) -> None:
    await curator.match("Amber", "Cedar", "Hard", "Zinc")
    await curator.idle()
    for folder in ("Cedar", "Hard", "Zinc"):
        make(curator.music / folder / "02.mp3", title="Another track", album=folder)
    (curator.music / "Zinc" / "01.mp3").touch()
    await curator.scan()
    rows = await curator.rows()
    changed = {f: rows[f]["changed"] for f in ("Amber", "Cedar", "Hard", "Zinc")}
    assert changed == {"Amber": 0, "Cedar": 1, "Hard": 1, "Zinc": 2}
    # One that went again counts no more.
    (curator.music / "Hard" / "02.mp3").unlink()
    make(curator.music / "Hard" / "03.mp3", title="A third", album="Hard")
    await curator.scan()
    assert (await curator.rows())["Hard"]["changed"] == 1
    many = [curator.kept(f)["id"] for f in ("Amber", "Cedar", "Zinc")]
    status, said = await curator.ask("/api/libraries/1/use", {"proposals": many[1:]})
    assert (status, said["error"]) == (409, "changed")
    status, said = await curator.ask("/api/libraries/1/use", {"proposals": many})
    assert (status, said["albums"], said["left_out"]) == (202, 1, 2)
    await curator.idle()
    # The curator's own writing is no change; Cedar can still be used by itself.
    await curator.scan()
    assert (await curator.rows())["Amber"]["changed"] == 0
    assert (await curator.use("Cedar"))[0] == 202
    await curator.idle()
    rows = await curator.rows()
    assert (rows["Cedar"]["place"], rows["Cedar"]["changed"]) == ("library", 0)
    job = curator.kept("Cedar")["detail"]["applied_by"]
    assert (await curator.ask(f"/api/jobs/{job}/undo", {}))[0] == 202
    await curator.idle()
    await curator.scan()
    rows = await curator.rows()
    assert (rows["Cedar"]["state"], rows["Cedar"]["changed"]) == ("sure", 1)
    # Identified again, what it holds is known.
    await curator.match("Cedar", "Zinc")
    await curator.idle()
    rows = await curator.rows()
    assert [rows[f]["changed"] for f in ("Cedar", "Zinc")] == [0, 0]


async def test_a_track_added_to_a_disc_folder_is_one_of_its_album(curator: Curator) -> None:
    for disc in ("CD1", "CD2"):
        make(curator.music / "Tide" / disc / "01.mp3", title="tmp", album="Tide")
    await curator.scan()
    await curator.match("Tide", "Zinc")
    await curator.idle()
    make(curator.music / "Tide" / "CD2" / "02.mp3", title="Another", album="Tide")
    make(curator.music / "Zinc" / "02.mp3", title="Another", album="Zinc")
    # Used and not written: it says that, and the check finds its files as they were put back.
    zinc = curator.kept("Zinc")
    store = curator.client.app[MATCH_KEY].proposals
    store.set_state(zinc["id"], "sure", {**zinc["detail"], "apply_error": "The disk is full."})
    await curator.scan()
    rows = await curator.rows()
    assert (rows["Tide"]["changed"], rows["Zinc"]["changed"]) == (1, 0)
    assert curator.kept("Tide")["detail"]["changed"] == ["CD2/02.mp3"]
    assert rows["Zinc"]["stuck"]["why"] == "The disk is full."


async def test_names_typed_to_find_a_release_are_forgotten_once_it_is_written(
    curator: Curator,
) -> None:
    await curator.match("Hard")
    await curator.idle()
    typed = {"artist": "marram", "album": "lanterns"}
    await curator.use("Hard", release="hard-b", said=typed)
    await curator.idle()
    before = curator.client.app[MATCH_KEY].before
    assert "said" not in before(1, "Hard")
    await curator.edit("Hard", "Corrected")
    await curator.idle()
    edited = curator.kept("Hard")["detail"]["applied_by"]
    await curator.ask(f"/api/jobs/{edited}/undo", {})
    await curator.idle()
    # Only the edit is taken back: the files still say what the release is.
    assert "said" not in before(1, "Hard")
    used = min(j["id"] for j in curator.client.app[JOBS_KEY].all() if j["kind"] == "apply")
    await curator.ask(f"/api/jobs/{used}/undo", {})
    await curator.idle()
    # With the old tags, the names they were found by.
    assert before(1, "Hard")["said"] == typed
    await curator.use("Hard")
    await curator.idle()
    curator.looked()
    await curator.match("Hard")
    await curator.idle()
    assert [one["said"] for one in curator.looked()] == [{}]
    assert not curator.kept("Hard")["detail"].get("said")
