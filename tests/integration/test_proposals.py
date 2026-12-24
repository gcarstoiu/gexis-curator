# SPDX-License-Identifier: GPL-3.0-or-later
"""Matching jobs, the review queue and the preview's proposals over HTTP, with
stand-ins for the matching units (Phase 5, criteria 1 and 3)."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from audio_for_tests import make
from mediafile import MediaFile

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY, match_hooks, pick_hooks

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {"match": "kinds_for_tests:fake_match", "pick": "kinds_for_tests:fake_pick"}
RELEASE = "6d3f1a2b-1c2d-4e5f-8a9b-0c1d2e3f4a5b"
EAST = {"release": "east"}


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    for album in ("Sure", "Same", "Hard", "Busy"):
        make(music / album / "01.mp3", title="tmp", album=album)
    (tmp_path / "config").mkdir()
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
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def proposals(client: Client) -> dict[str, Any]:
    return dict(await (await client.get("/api/libraries/1/proposals")).json())


def by_folder(listed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {p["folder"]: p for p in listed["proposals"]}


async def test_a_match_proposes_each_album(client: Client) -> None:
    response = await client.post("/api/libraries/1/match", json={})
    assert response.status == 202
    await idle(client)
    listed = await proposals(client)
    assert listed["counts"] == {"sure": 1, "up to date": 1, "review": 1, "failed": 1}
    shown = by_folder(listed)
    assert (shown["Sure"]["release"], shown["Sure"]["changed_files"]) == ("sure", 1)
    assert shown["Hard"]["top"]["release"] == "hard-a"
    assert "503" in shown["Busy"]["error"]
    # The jobs list says what each finished unit came to (Home's latest changes).
    listed_jobs = (await (await client.get("/api/jobs")).json())["jobs"]
    [matched] = [j for j in listed_jobs if j["kind"] == "match"]
    assert matched["outcomes"] == {"sure": 1, "up to date": 1, "review": 1}
    # The next match takes only what a busy service left.
    again = await (await client.post("/api/libraries/1/match", json={})).json()
    assert again["job"]["units"]["total"] == 1


async def test_pick_a_candidate_or_a_link_or_skip(client: Client) -> None:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    hard = by_folder(await proposals(client))["Hard"]["id"]
    picking = await client.post(
        f"/api/proposals/{hard}/pick",
        json={"release": f"https://musicbrainz.org/release/{RELEASE}"},
    )
    assert (await answered(picking))["proposal"]["state"] == "working"
    await idle(client)
    detail = (await (await client.get(f"/api/proposals/{hard}")).json())["proposal"]
    assert detail["state"] == "picked"
    assert detail["chosen"]["release"] == RELEASE
    assert [c["release"] for c in detail["candidates"]] == ["hard-a", "hard-b", RELEASE]
    gone = await client.post(
        f"/api/proposals/{hard}/pick", json={"release": "00000000-0000-0000-0000-000000000000"}
    )
    assert gone.status == 202
    await idle(client)
    detail = (await (await client.get(f"/api/proposals/{hard}")).json())["proposal"]
    assert (detail["state"], detail["detail"]["pick_error"]) == ("review", "not found")
    bad = await client.post(f"/api/proposals/{hard}/pick", json={"release": "not a link"})
    assert (bad.status, await answered(bad)) == (422, {"error": "link"})
    # A candidate from any source, and another source's link, are looked up (Phase 10).
    for accepted in ("hard-b", "https://www.discogs.com/release/123"):
        response = await client.post(f"/api/proposals/{hard}/pick", json={"release": accepted})
        assert response.status == 202, accepted
        await idle(client)
    skipped = await client.post(f"/api/proposals/{hard}/skip", json={})
    assert (await answered(skipped))["proposal"]["state"] == "skipped"


async def test_picks_run_beside_the_match_on_a_worker_of_their_own(client: Client) -> None:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    hard = by_folder(await proposals(client))["Hard"]["id"]
    await client.post(f"/api/proposals/{hard}/pick", json={"release": RELEASE})
    jobs = client.app[JOBS_KEY].all()
    assert jobs[0]["kind"] == "pick" and jobs[0]["library"] == "1:you"


async def test_acoustid_only_with_the_users_key_and_keys_never_kept(client: Client) -> None:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    assert by_folder(await proposals(client))["Sure"] is not None
    conn = client.app[JOBS_KEY].conn
    details = [row[0] for row in conn.execute("SELECT detail FROM proposals")]
    assert all('"acoustid": false' in d for d in details if d and "acoustid" in d)
    assert not any("APPKEY" in (d or "") for d in details)


async def test_a_second_match_while_one_runs_says_why(client: Client) -> None:
    """A match started while the library's match runs or waits is refused in words
    (decision 0061), naming where it carries on."""
    assert (await client.post("/api/libraries/1/match", json={})).status == 202
    again = await client.post("/api/libraries/1/match", json={})
    data = await again.json()
    assert (again.status, data["error"], data["message"]) == (
        409,
        "running",
        "this library's folders are being identified already. It carries on in Jobs; start "
        "again once it ends.",
    )
    await idle(client)


async def test_matching_needs_musicbrainz_and_a_login(client: Client) -> None:
    await client.post("/api/plugins/musicbrainz/switch", json={"on": False})
    refused = await client.post("/api/libraries/1/match", json={})
    assert (refused.status, await answered(refused)) == (409, {"error": "no source"})
    client.session.cookie_jar.clear()
    assert (await client.get("/api/libraries/1/proposals")).status == 401


async def test_a_later_match_takes_only_what_changed_and_what_was_skipped(
    client: Client, tmp_path: Path
) -> None:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    hard = by_folder(await proposals(client))["Hard"]["id"]
    await client.post(f"/api/proposals/{hard}/skip", json={})
    # Sure: unchanged. Same: its file is edited, then the library is checked again.
    make(tmp_path / "music" / "Same" / "01.mp3", title="edited elsewhere", album="Same")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    again = (await (await client.post("/api/libraries/1/match", json={})).json())["job"]
    units = client.app[JOBS_KEY].results(again["id"])
    # Busy failed, Hard was skipped and Same changed; Sure is left alone.
    assert sorted(u["subject"] for u in units) == ["Busy", "Hard", "Same"]
    await idle(client)
    nothing_new = (await (await client.post("/api/libraries/1/match", json={})).json())["job"]
    assert sorted(u["subject"] for u in client.app[JOBS_KEY].results(nothing_new["id"])) == ["Busy"]


async def test_a_match_says_what_it_will_do_first(client: Client) -> None:
    """George, 16 December 2026: the plan before Match new music starts."""
    plan = await (await client.get("/api/libraries/1/match/plan")).json()
    assert plan["checked"] is True
    assert plan["albums"] == 4 and plan["reasons"] == {
        "new": 4,
        "changed": 0,
        "failed": 0,
        "skipped": 0,
        "again": 0,
    }
    assert plan["sources"] == ["MusicBrainz"] and plan["mirror"] is False
    # No match yet and no AcoustID user key: Finding 007's pace, 14.5 s an album.
    assert (plan["seconds"], plan["basis"]) == (58, "measured")
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    plan = await (await client.get("/api/libraries/1/match/plan")).json()
    # Busy failed on MusicBrainz's refusal; Hard waits for review and isn't asked again.
    assert plan["albums"] == 1 and plan["reasons"]["failed"] == 1
    assert plan["basis"] == "last" and plan["seconds"] is not None


async def test_albums_chosen_are_matched_again(client: Client) -> None:
    """Phase 12: Match again on the Library page takes exactly the albums chosen, says so
    first, and leaves out any being looked up or written."""
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    chosen = {"folders": ["Sure", "Hard", "Nowhere"]}
    plan = await (await client.post("/api/libraries/1/match/plan", json=chosen)).json()
    assert (plan["albums"], plan["reasons"]["again"], plan["reasons"]["new"]) == (2, 2, 0)
    job = (await (await client.post("/api/libraries/1/match", json=chosen)).json())["job"]
    assert sorted(u["subject"] for u in client.app[JOBS_KEY].results(job["id"])) == ["Hard", "Sure"]
    await idle(client)
    nothing = await client.post("/api/libraries/1/match", json={"folders": ["Nowhere"]})
    assert (nothing.status, await answered(nothing)) == (409, {"error": "nothing"})
    wrong = await client.post("/api/libraries/1/match/plan", json={"folders": [1]})
    assert wrong.status == 422


async def test_albums_chosen_for_the_first_time_aren_t_matched_again(client: Client) -> None:
    """Decision 0084: one artist's folders chosen in Identify, some of them looked up before."""
    chosen = {"folders": ["Sure", "Hard"]}
    plan = await (await client.post("/api/libraries/1/match/plan", json=chosen)).json()
    assert (plan["albums"], plan["reasons"]["new"], plan["reasons"]["again"]) == (2, 2, 0)
    await client.post("/api/libraries/1/match", json={"folders": ["Sure"]})
    await idle(client)
    plan = await (await client.post("/api/libraries/1/match/plan", json=chosen)).json()
    assert (plan["albums"], plan["reasons"]["new"], plan["reasons"]["again"]) == (2, 1, 1)


async def test_matching_settings_change_and_refuse_what_they_can_t_hold(client: Client) -> None:
    """Decision 0041: the threshold and what sure matches do are settings."""
    assert await (await client.get("/api/matching")).json() == {
        "threshold": 0.04,
        "sure": "preview",
        "same": "leave",
    }
    changed = await client.post("/api/matching", json={"threshold": 0.08})
    assert await answered(changed) == {"threshold": 0.08, "sure": "preview", "same": "leave"}
    changed = await client.post("/api/matching", json={"sure": "apply", "threshold": 0})
    assert await answered(changed) == {"threshold": 0.0, "sure": "apply", "same": "leave"}
    for body in (
        {"threshold": 0.26},
        {"threshold": -0.01},
        {"threshold": "0.1"},
        {"threshold": True},
        {"sure": "now"},
    ):
        response = await client.post("/api/matching", json=body)
        assert response.status == 422, body
    assert (await client.post("/api/matching", json={"other": 1})).status == 400
    assert await (await client.get("/api/matching")).json() == {
        "threshold": 0.0,
        "sure": "apply",
        "same": "leave",
    }


async def test_a_match_keeps_the_settings_it_started_with(client: Client) -> None:
    await client.post("/api/matching?profile=1", json={"threshold": 0.1})
    job = (await (await client.post("/api/libraries/1/match", json={})).json())["job"]
    assert (job["params"]["threshold"], job["params"]["apply"]) == (0.1, False)
    await idle(client)
    await client.post("/api/matching?profile=1", json={"threshold": 0.2})
    prepare = match_hooks(client.app[MATCH_KEY]).prepare
    assert prepare is not None
    assert prepare(job, "Sure")["threshold"] == 0.1
    # A match started now takes the new one.
    library = client.app[MATCH_KEY].libraries.get(1)
    assert library is not None
    assert client.app[MATCH_KEY].params(library, "Sure")["threshold"] == 0.2


async def test_sure_matches_wait_for_use_unless_set_to_be_written(
    client: Client, tmp_path: Path
) -> None:
    """Decision 0079: a sure album waits in Identify for Use; set to be written when the
    match ends (0041), its tags are, as Use writes them."""
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    jobs = client.app[JOBS_KEY]
    assert [j["kind"] for j in jobs.all()] == ["match", "report", "scan"]
    assert by_folder(await proposals(client))["Sure"]["state"] == "sure"

    # Set to be applied: the next match's sure albums are written when it ends, and only
    # those; an album waiting for review stays there.
    await client.post("/api/matching?profile=1", json={"sure": "apply"})
    plan = await (await client.get("/api/libraries/1/match/plan")).json()
    assert plan["applies"] is True
    response = await client.post("/api/libraries/1/match", json={"folders": ["Sure", "Hard"]})
    match = (await answered(response))["job"]
    assert match["params"]["apply"] is True
    await idle(client)
    [applied] = [j for j in jobs.all() if j["kind"] == "apply"]
    assert applied["params"] == {
        "library": 1,
        "albums": 1,
        "what": ["identify"],
        "after": match["id"],
        "tags_only": True,
    }
    assert applied["name"] == {"act": "Write release tags to", "what": "1 album"}
    assert [u["subject"] for u in jobs.results(applied["id"])] == ["Sure"]
    shown = by_folder(await proposals(client))
    assert shown["Hard"]["state"] == "review"
    found = client.app[MATCH_KEY].proposals.find(1, "Sure")
    assert found is not None and found["state"] == "applied"
    assert MediaFile(str(tmp_path / "music" / "Sure" / "01.mp3")).title == "Star"


async def test_a_pick_is_given_what_acoustid_told_its_match(client: Client) -> None:
    """George's diagnostics, 18 December 2026: a pick asked AcoustID again of every file.
    It is given what the match heard, while the album's files are as the match read them."""
    service = client.app[MATCH_KEY]
    service.keys.keys.put("acoustid", "USERKEY")
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    found = service.proposals.find(1, "Hard")
    assert found is not None
    heard = {"01.mp3": ["made-up-recording"]}
    seen = service.libraries.signature(1, "Hard")
    service.proposals.set_state(
        found["id"], "review", {**found["detail"], "heard": heard, "seen": seen}
    )
    job = {"params": {"library": 1}}
    prepare = pick_hooks(service).prepare
    assert prepare is not None
    params = prepare(job, "Hard")
    assert params["acoustid"] and params["heard"] == heard
    # Its files changed since: asked again.
    service.proposals.set_state(
        found["id"], "review", {**found["detail"], "heard": heard, "seen": "other"}
    )
    assert "heard" not in prepare(job, "Hard")


async def test_a_pick_that_couldn_t_ask_says_why_in_plain_words(client: Client) -> None:
    """A pick MusicBrainz didn't answer isn't a release not found: Review says which
    (decision 0061)."""
    service = client.app[MATCH_KEY]
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    record = pick_hooks(service).record
    assert record is not None
    failed = (
        "Failed: ConnectionError: HTTPSConnectionPool(host='musicbrainz.org', port=443): Max"
        " retries exceeded with url: /ws/2/release/x (Caused by ProtocolError('Connection"
        " aborted.', RemoteDisconnected('Remote end closed connection without response')))"
    )
    assert (
        record({"params": {"library": 1}, "id": 0}, "Hard", "failed", failed)["state"] == "review"
    )
    found = service.proposals.find(1, "Hard")
    assert found is not None and found["detail"]["pick_error"] == "MusicBrainz couldn’t be reached."


async def folder_rows(client: Client) -> dict[str, dict[str, Any]]:
    listed = await (await client.get("/api/libraries/1/matches")).json()
    return {r["folder"]: r for r in listed["rows"]}


async def test_the_folders_view_lists_every_album_with_where_it_goes(client: Client) -> None:
    """Library → Folders (decision 0073): each album by its folder, the release it uses or
    would use, and where its files go; one not matched yet is listed as new."""
    rows = await folder_rows(client)
    assert set(rows) == {"Busy", "Hard", "Same", "Sure"}
    assert {r["state"] for r in rows.values()} == {"new"}
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    listed = await (await client.get("/api/libraries/1/matches")).json()
    assert listed["threshold"] == 0.04
    rows = {r["folder"]: r for r in listed["rows"]}
    assert (rows["Sure"]["state"], rows["Sure"]["release"]["release"]) == ("sure", "sure")
    # Files whose names don't change stay in their folder: the row's own.
    assert rows["Sure"]["to"] == ["Sure"]
    assert (rows["Hard"]["state"], rows["Hard"]["release"]["release"], rows["Hard"]["to"]) == (
        "review",
        "hard-a",
        [],
    )
    assert "503" in rows["Busy"]["error"]
    assert not rows["Sure"]["undo"]


async def test_a_pick_from_the_folders_view_can_be_undone(client: Client) -> None:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    shown = by_folder(await proposals(client))
    sure, hard = shown["Sure"]["id"], shown["Hard"]["id"]
    # Not picked: nothing to undo.
    refused = await client.post(f"/api/proposals/{sure}/unpick", json={})
    assert refused.status == 409
    for pid, release in ((sure, RELEASE), (hard, "hard-b")):
        await client.post(f"/api/proposals/{pid}/pick", json={"release": release})
        await idle(client)
    rows = await folder_rows(client)
    assert [(rows[f]["state"], rows[f]["undo"]) for f in ("Sure", "Hard")] == [("picked", True)] * 2
    # Picked again, the first state is what Undo goes back to.
    await client.post(f"/api/proposals/{sure}/pick", json={"release": "sure"})
    await idle(client)
    back: list[tuple[int, str, str | None]] = [(sure, "sure", "sure"), (hard, "review", None)]
    for pid, state, used in back:
        undone = await answered(await client.post(f"/api/proposals/{pid}/unpick", json={}))
        found = undone["proposal"]
        assert (found["state"], (found["chosen"] or {}).get("release")) == (state, used)
        assert "before_pick" not in found["detail"]
    listed = await proposals(client)
    assert listed["counts"] == {"sure": 1, "up to date": 1, "review": 1, "failed": 1}


async def test_disc_folders_are_matched_as_one_album_unless_chosen_apart(
    client: Client,
) -> None:
    """Decision 0076: CD1 and CD2 inside one folder are one album, matched from that
    folder; matched each on its own when the user chooses, and joined again."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music = Path(library["folder"])
    for disc in ("CD1", "CD2"):
        make(music / "Low" / disc / "01.mp3", title="tmp", album="Low", disc=int(disc[-1]))
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    shown = by_folder(await proposals(client))
    assert "Low" in shown and not {"Low/CD1", "Low/CD2"} & set(shown)
    rows = await folder_rows(client)
    assert (rows["Low"]["pieces"], rows["Low"]["piece_files"]) == (["Low/CD1", "Low/CD2"], [1, 1])
    # The album list shows the album once, with its proposal (decision 0079).
    albums = {
        a["folder"]: a
        for a in (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    }
    assert albums["Low"]["proposal"] == shown["Low"]["id"]
    assert not {"Low/CD1", "Low/CD2"} & set(albums)
    # Match each folder on its own: what was found for the album goes; the discs are new.
    apart = await answered(
        await client.post(
            "/api/libraries/1/hints", json={"folder": "Low", "hint": "apart", "on": True}
        )
    )
    assert apart == {"folders": ["Low/CD1", "Low/CD2"]}
    rows = await folder_rows(client)
    assert (rows["Low/CD1"]["state"], rows["Low/CD1"]["apart"]) == ("new", "Low")
    assert "Low" not in rows
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    assert {"Low/CD1", "Low/CD2"} <= set(by_folder(await proposals(client)))
    # Joined again.
    joined = await answered(
        await client.post(
            "/api/libraries/1/hints", json={"folder": "Low", "hint": "apart", "on": False}
        )
    )
    assert joined == {"folders": ["Low"]}
    shown = by_folder(await proposals(client))
    assert not {"Low/CD1", "Low/CD2"} & set(shown)
    bad = await client.post(
        "/api/libraries/1/hints", json={"folder": "Sure", "hint": "apart", "on": True}
    )
    assert bad.status == 422


async def test_tracks_in_another_albums_folder_are_gathered_into_it(client: Client) -> None:
    """Decision 0078: after a match, a file on no track of its folder's release, heard as a
    track another album has no file for, joins that album, matched again on its release;
    both rows say so. Left there, the next match leaves it."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music = Path(library["folder"])
    make(music / "North" / "01.mp3", title="tmp", album="North")
    make(music / "Quiet" / "01.mp3", title="tmp", album="Quiet")
    make(music / "Quiet" / "n2.mp3", title="Two", album="North")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    shown = by_folder(await proposals(client))
    assert shown["North"]["state"] == "sure"
    detail = (await (await client.get(f"/api/proposals/{shown['North']['id']}")).json())["proposal"]
    assert [c["release"] for c in detail["candidates"]] == ["north", "north-b"]
    assert detail["chosen"]["changes"][-1]["folder"] == "Quiet"
    rows = await folder_rows(client)
    assert rows["North"]["pulls"] == [{"folder": "Quiet", "file": "n2.mp3", "track": 2}]
    assert rows["Quiet"]["gives"] == [
        {"to": "North", "title": "North", "file": "n2.mp3", "track": 2, "into": "North"}
    ]
    # Leave them there: the next match of North leaves them.
    left = await client.post(
        "/api/libraries/1/hints", json={"folder": "North", "hint": "leave", "on": True}
    )
    assert await answered(left) == {"folders": ["North"]}
    await client.post("/api/libraries/1/match", json={"folders": ["North"]})
    await idle(client)
    rows = await folder_rows(client)
    assert (rows["North"]["state"], rows["North"]["pulls"], rows["North"]["leave"]) == (
        "review",
        [],
        True,
    )
    assert rows["Quiet"]["gives"] == []


async def test_a_gathered_track_is_one_albums_and_comes_with_a_pick(client: Client) -> None:
    """George's rc.27 log: two albums that miss one recording each took the same file, and
    one it fitted on no track was matched with it again after every job. A track shown as an
    album's own while a release is still to be picked was left out by the pick."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music = Path(library["folder"])
    for album in ("Drift", "East", "West", "Zone"):
        make(music / album / "01.mp3", title="tmp", album=album)
    for name in ("n7.mp3", "n8.mp3"):
        make(music / "Drift" / name, title="tmp", album="Drift")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)

    def again() -> list[list[str]]:
        jobs = client.app[JOBS_KEY]
        made = [j for j in jobs.all() if j["kind"] == "match" and j["params"].get("extras")]
        return [sorted(j["params"]["extras"]) for j in made]

    assert again() == [["East", "Zone"]]
    rows = await folder_rows(client)
    pulls = [{"folder": "Drift", "file": "n7.mp3", "track": 2}]
    assert (rows["East"]["state"], rows["East"]["pulls"]) == ("review", pulls)
    assert rows["West"]["pulls"] == rows["Zone"]["pulls"] == []
    assert [g["to"] for g in rows["Drift"]["gives"]] == ["East"]
    # Nothing is left to gather, whatever is identified next.
    await client.post("/api/libraries/1/match", json={"folders": ["Sure"]})
    await idle(client)
    assert len(again()) == 1
    picked = await client.post(f"/api/proposals/{rows['East']['proposal']}/pick", json=EAST)
    assert picked.status == 202
    await idle(client)
    rows = await folder_rows(client)
    assert rows["East"]["state"] == "picked"
    assert [p["file"] for p in rows["East"]["pulls"]] == ["n7.mp3"]


async def test_a_folder_of_two_albums_shows_both_and_each_can_be_picked(client: Client) -> None:
    """Decision 0077: a folder split into two albums lists the second on its row; another
    release picked for it changes only its files; matched as one album when chosen."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music = Path(library["folder"])
    for name in ("01.mp3", "02.mp3"):
        make(music / "Mixed" / name, title="tmp", album="Mixed")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    rows = await folder_rows(client)
    mixed = rows["Mixed"]
    assert (mixed["to"], mixed["release"]["release"]) == (["A"], "mixed-a")
    assert [(p["release"]["release"], p["to"], p["mapped"]) for p in mixed["parts"]] == [
        ("mixed-b", ["B"], 1)
    ]
    picking = await client.post(
        f"/api/proposals/{mixed['proposal']}/pick", json={"release": RELEASE, "part": 1}
    )
    assert picking.status == 202
    await idle(client)
    detail = (await (await client.get(f"/api/proposals/{mixed['proposal']}")).json())["proposal"]
    chosen = detail["chosen"]
    assert detail["state"] == "picked"
    assert [p["release"] for p in chosen["parts"]] == ["mixed-a", RELEASE]
    assert {c["file"]: c["path"]["to"] for c in chosen["changes"]} == {
        "01.mp3": "A/01.mp3",
        "02.mp3": "C/02.mp3",
    }
    # A part that isn't there is refused.
    bad = await client.post(
        f"/api/proposals/{mixed['proposal']}/pick", json={"release": RELEASE, "part": 5}
    )
    assert bad.status == 422
    whole = await client.post(
        "/api/libraries/1/hints", json={"folder": "Mixed", "hint": "whole", "on": True}
    )
    assert await answered(whole) == {"folders": ["Mixed"]}
    assert (await folder_rows(client))["Mixed"]["whole"] is True


async def test_a_pick_reads_no_other_album_whole(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """George's rc.27 log: every page waited some seconds after each match and pick, while
    all of a library's proposals were read whole to find copies bound for one folder."""
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    service = client.app[MATCH_KEY]
    whole: list[int] = []
    get = service.proposals.get

    def noted(proposal: int) -> dict[str, Any] | None:
        whole.append(proposal)
        return get(proposal)

    monkeypatch.setattr(service.proposals, "get", noted)
    changes = service.proposals.changes
    service.pairs(1)
    assert (whole, service.proposals.changes) == ([], changes)


async def test_copies_bound_for_one_folder_follow_same_new_folder(client: Client) -> None:
    """Decision 0075: a FLAC and an MP3 copy of one release would be renamed into one
    folder. Left one where it is by default (the lossless copy moves); kept apart, the MP3
    copy's folder is named after its format; waiting, both are in Review until chosen for."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music, profile = Path(library["folder"]), library["profile"]["id"]
    make(music / "Lanterns" / "01.flac", title="tmp", album="Lanterns")
    make(music / "Lanterns MP3" / "01.mp3", title="tmp", album="Lanterns")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)

    async def two() -> dict[str, dict[str, Any]]:
        rows = await folder_rows(client)
        return {f: rows[f] for f in ("Lanterns", "Lanterns MP3")}

    rows = await two()
    assert [rows[f]["state"] for f in rows] == ["sure", "left"]
    assert rows["Lanterns"]["pair"] == {
        "with": ["Lanterns MP3"],
        "how": "leave",
        "best": True,
        "mode": "leave",
    }
    shown = await (await client.get(f"/api/matching?profile={profile}")).json()
    assert shown["same"] == "leave"

    async def setting(same: str) -> None:
        answer = await client.post(f"/api/matching?profile={profile}", json={"same": same})
        assert (await answered(answer))["same"] == same

    await setting("apart")
    rows = await two()
    assert [rows[f]["state"] for f in rows] == ["sure", "sure"]
    assert rows["Lanterns MP3"]["to"] == ["Duo/2012 - Lanterns (MP3)"]
    await setting("wait")
    rows = await two()
    assert [rows[f]["state"] for f in rows] == ["review", "review"]
    pid = rows["Lanterns"]["proposal"]
    chose = await client.post(f"/api/proposals/{pid}/pair", json={"how": "together"})
    assert chose.status == 200
    rows = await two()
    assert [(rows[f]["state"], rows[f]["chose"]) for f in rows] == [("sure", True)] * 2
    assert rows["Lanterns MP3"]["to"] == ["Duo/2012 - Lanterns"]
    await client.post(f"/api/proposals/{pid}/pair", json={"how": "wait"})
    assert [r["state"] for r in (await two()).values()] == ["review", "review"]
    await setting("leave")
    assert [r["state"] for r in (await two()).values()] == ["sure", "left"]
    # Looked at again with nothing new, nothing is written.
    changes = client.app[MATCH_KEY].proposals.changes
    client.app[MATCH_KEY].pairs(1)
    assert client.app[MATCH_KEY].proposals.changes == changes
    bad = await client.post(f"/api/matching?profile={profile}", json={"same": "maybe"})
    assert bad.status == 422


async def test_a_recipe_can_leave_names_out_of_a_match(client: Client) -> None:
    """Decision 0071: Tidy new music's steps; unticked, the match proposes no new names."""
    started = await client.post("/api/libraries/1/match", json={"names": False})
    job = (await answered(started))["job"]
    assert job["params"]["names"] is False
    await idle(client)
    plain = await client.post("/api/libraries/1/match", json={"folders": ["Sure"]})
    params = (await answered(plain))["job"]["params"]
    assert "names" not in params
    bad = await client.post("/api/libraries/1/match", json={"names": "no"})
    assert bad.status == 400


def tagged(path: Path, album: str, track: int, title: str) -> None:
    """A file's tags as Use writes them from its release: album, artist, year, track."""
    media = MediaFile(str(path))
    media.album, media.albumartist, media.artist = album, "A", "A"
    media.year, media.track, media.title = 2009, track, title
    media.save()


async def renamed(client: Client, folder: str) -> dict[str, Any]:
    """Library's Rename for one album, then written at once (decision 0079)."""
    started = await client.post(
        "/api/libraries/1/edit", json={"folders": [folder], "album": {}, "rename": True}
    )
    job = (await answered(started))["job"]
    await idle(client)
    [unit] = client.app[JOBS_KEY].results(job["id"])
    found = client.app[MATCH_KEY].proposals.find(1, folder)
    assert found is not None and found["state"] == "edited", unit
    applying = await client.post(f"/api/proposals/{found['id']}/apply?now=1", json={})
    assert applying.status == 202
    await idle(client)
    return found


async def test_rename_brings_an_albums_tracks_from_another_albums_folder(
    client: Client,
) -> None:
    """Decisions 0078 and 0079: Use writes North's tags where its files are, n2.mp3 in
    Quiet's folder too; Rename then brings n2.mp3 to North's folder, and Quiet's folder,
    which keeps its own track, is read again."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music = Path(library["folder"])
    make(music / "North" / "01.mp3", title="tmp", album="North")
    make(music / "Quiet" / "01.mp3", title="tmp", album="Quiet")
    make(music / "Quiet" / "n2.mp3", title="Two", album="North")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    north = by_folder(await proposals(client))["North"]
    await answered(await client.post(f"/api/proposals/{north['id']}/use", json={}))
    await idle(client)
    assert (music / "Quiet" / "n2.mp3").is_file()
    tagged(music / "North" / "01.mp3", "North", 1, "One")
    tagged(music / "Quiet" / "n2.mp3", "North", 2, "Two")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    listed = {a["folder"]: a for a in (await albums_of(client))}
    assert listed["North"]["strays"] == 1
    edited = await renamed(client, "North")
    moved = [c for c in edited["chosen"]["changes"] if c.get("folder")]
    assert [(c["file"], c["folder"]) for c in moved] == [("n2.mp3", "Quiet")]
    album = music / "A" / "2009 - North"
    assert sorted(p.name for p in album.iterdir() if p.suffix == ".mp3") == [
        "01 One.mp3",
        "02 Two.mp3",
    ]
    assert not (music / "Quiet" / "n2.mp3").exists() and (music / "Quiet" / "01.mp3").is_file()
    index = client.app[MATCH_KEY].libraries.folders(1)
    assert "A/2009 - North" in index and "Quiet" in index
    # Its Changes, newest first, followed back through the rename (decision 0081).
    history = await (
        await client.get("/api/libraries/1/album/changes", params={"folder": "A/2009 - North"})
    ).json()
    assert [(c["what"], c["folder"]) for c in history["changes"]] == [
        ("rename", "North"),
        ("identify", "North"),
    ]
    # Its files name no release here: the release Use wrote keeps it in Library.
    listed = {a["folder"]: a for a in await albums_of(client)}
    assert listed["A/2009 - North"]["place"] == "library"
    assert listed["A/2009 - North"]["strays"] == 0


async def test_rename_puts_each_album_of_a_folder_in_its_own(
    client: Client,
) -> None:
    """Decisions 0077 and 0079: Use writes each album's tags in Mixed's folder; Rename puts
    each album in its own folder, and a file that fits neither stays where it is."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music = Path(library["folder"])
    for name in ("01.mp3", "02.mp3"):
        make(music / "Mixed" / name, title="tmp", album="Mixed")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    mixed = by_folder(await proposals(client))["Mixed"]
    await answered(await client.post(f"/api/proposals/{mixed['id']}/use", json={}))
    await idle(client)
    tagged(music / "Mixed" / "01.mp3", "Mixed A", 1, "One")
    tagged(music / "Mixed" / "02.mp3", "Mixed B", 1, "Two")
    make(music / "Mixed" / "memo.mp3", title="")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert {a["folder"]: a for a in await albums_of(client)}["Mixed"]["split"] == 1
    edited = await renamed(client, "Mixed")
    assert [p["files"] for p in edited["chosen"]["parts"]] == [["01.mp3"], ["02.mp3"]]
    assert "memo.mp3" not in {c["file"] for c in edited["chosen"]["changes"]}
    assert (music / "A" / "2009 - Mixed A" / "01 One.mp3").is_file()
    assert (music / "A" / "2009 - Mixed B" / "01 Two.mp3").is_file()
    assert (music / "Mixed" / "memo.mp3").is_file()


async def albums_of(client: Client) -> list[dict[str, Any]]:
    listed: list[dict[str, Any]] = (await (await client.get("/api/libraries/1/albums")).json())[
        "albums"
    ]
    return listed


async def test_a_run_waits_grouped_by_its_job_and_can_be_discarded(client: Client) -> None:
    """Decision 0081: what one of Library's actions finds for several albums waits with
    the job and action that found it, as its sheet groups it; Discard puts all back. One
    album asked for from its panel is marked alone."""
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    music = Path(library["folder"])
    for name in ("R1", "R2"):
        make(music / name / "01.mp3", title="tmp", album=name)
        tagged(music / name / "01.mp3", name, 1, "One")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    started = await client.post(
        "/api/libraries/1/edit", json={"folders": ["R1", "R2"], "album": {}, "rename": True}
    )
    job = (await answered(started))["job"]["id"]
    await idle(client)
    rows = by_folder(await proposals(client))
    assert {f: (rows[f]["state"], rows[f]["job"], rows[f]["action"]) for f in ("R1", "R2")} == {
        "R1": ("edited", job, "rename"),
        "R2": ("edited", job, "rename"),
    }
    assert rows["R1"]["alone"] is False
    discarded = await client.post(
        "/api/libraries/1/unedit", json={"proposals": [rows["R1"]["id"], rows["R2"]["id"]]}
    )
    assert await answered(discarded) == {"discarded": 2}
    rows = by_folder(await proposals(client))
    assert "R1" not in rows and "R2" not in rows
    alone = await client.post(
        "/api/libraries/1/edit",
        json={"folders": ["R1"], "album": {}, "rename": True, "now": True},
    )
    await answered(alone)
    await idle(client)
    assert by_folder(await proposals(client))["R1"]["alone"] is True
