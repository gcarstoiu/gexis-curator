# SPDX-License-Identifier: GPL-3.0-or-later
"""Where an ordinary album is written, continued: what stands in the way, and what
is asked twice. With the real workers, on made-up music."""

import asyncio
from pathlib import Path
from typing import Any

from mediafile import MediaFile
from test_unread import Client, ClientMaker, idle, posted, rows, said
from test_written_beside import album, service, snapshot, tree, use

from gexis_curator.app import JOBS_KEY
from gexis_curator.apply import APPLY_KEY
from gexis_curator.proposals import MATCH_KEY


async def test_a_file_where_the_artists_folder_should_be_is_told(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "Other", "rel-2")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    (new / "Band").write_text("not a folder")
    await use(client, "Other")
    stuck = (await rows(client))["Other"]["stuck"]
    assert stuck is not None
    assert stuck["why"].startswith(f"{new / 'Band'} is a file, so no folder can be made there")
    assert "put back" not in stuck["why"]
    assert (new / "Band").read_text() == "not a folder" and tree(new) == {}
    assert snapshot(old) == before


OTHER = "11111111-1111-4111-8111-111111111111"


async def same_is(client: Client, how: str) -> None:
    held = [lib["profile"] for lib in (await said(client, "/api/libraries"))["libraries"]]
    [profile] = [p["id"] for p in held if p]
    answer = await posted(client, f"/api/matching?profile={profile}", {"same": how})
    assert answer[1]["same"] == how


async def test_another_release_picked_for_a_pair_on_wait_is_written(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Both copies wait for a choice; Use, with another release for one, wrote nothing."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "A", "rel-1")
    album(old / "B", "rel-1", kind="flac")
    client = await service(aiohttp_client, tmp_path)
    await same_is(client, "wait")
    found = await rows(client)
    assert (found["A"]["pair"] or {}).get("how") == "wait"
    status, out = await posted(
        client, f"/api/proposals/{found['A']['proposal']}/use", {"release": OTHER}
    )
    assert status == 202, out
    assert sorted(tree(new)) == ["Band/2001 - Picked"]
    assert (await rows(client))["A"]["copied"] == "Band/2001 - Picked"


async def test_three_copies_kept_apart_each_get_a_folder_of_their_own(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Two of one format got the same name."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "A", "rel-1", kind="flac")
    album(old / "B", "rel-1", prefix="B ")
    album(old / "C", "rel-1", prefix="C ")
    client = await service(aiohttp_client, tmp_path)
    await same_is(client, "apart")
    found = await rows(client)
    assert [found[f]["to"] for f in "ABC"] == [
        ["Band/2001 - Tide"],
        ["Band/2001 - Tide (MP3)"],
        ["Band/2001 - Tide (MP3 2)"],
    ]
    status, out = await use(client, "A", "B", "C")
    assert status == 202 and out["albums"] == 3, out
    there = tree(new)
    assert sorted(there) == [
        "Band/2001 - Tide",
        "Band/2001 - Tide (MP3 2)",
        "Band/2001 - Tide (MP3)",
    ]
    assert all(len(files) == 2 for files in there.values())


async def test_copy_all_pressed_in_two_windows_asks_each_album_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    for n in range(6):
        album(old / f"A{n}", f"rel-{n}", title=f"Tide {n}")
    client = await service(aiohttp_client, tmp_path)
    found = await rows(client)
    ids = [found[f"A{n}"]["proposal"] for n in range(6)]
    answers = await asyncio.gather(
        *(client.post("/api/libraries/1/use", json={"proposals": ids}) for _ in range(2))
    )
    bodies = [await a.json() for a in answers]
    await idle(client)
    assert sorted(a.status for a in answers) == [202, 409], bodies
    first = next(b for a, b in zip(answers, bodies, strict=True) if a.status == 202)
    second = next(b for a, b in zip(answers, bodies, strict=True) if a.status == 409)
    assert first["albums"] == 6 and second["error"] == "going" and second["going"] == 6
    assert "on their way" in second["message"]
    applies = [j for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    assert len(applies) == 1
    assert len(tree(new)) == 6
    after = await rows(client)
    assert all(after[f"A{n}"]["copied"] and not after[f"A{n}"]["stuck"] for n in range(6))


async def test_use_of_one_album_pressed_twice_copies_it_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The second job found it written, and put it back among those to copy."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "A", "rel-1")
    client = await service(aiohttp_client, tmp_path)
    pid = (await rows(client))["A"]["proposal"]
    answers = await asyncio.gather(
        *(client.post(f"/api/proposals/{pid}/use", json={}) for _ in range(3))
    )
    await idle(client)
    assert sorted(a.status for a in answers) == [202, 409, 409]
    assert len([j for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]) == 1
    row = (await rows(client))["A"]
    assert (row["state"], row["stuck"], bool(row["copied"])) == ("applied", None, True)
    assert len(tree(new)) == 1


async def test_copy_all_of_named_albums_pressed_in_two_windows_asks_each_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    for n in range(6):
        album(old / f"A{n}", f"rel-{n}", title=f"Tide {n}", named=True)
    client = await service(aiohttp_client, tmp_path, load="load")
    answers = await asyncio.gather(
        *(client.post("/api/libraries/1/move", json={}) for _ in range(2))
    )
    bodies = [await a.json() for a in answers]
    await idle(client)
    assert sorted(a.status for a in answers) == [202, 409], bodies
    second = next(b for a, b in zip(answers, bodies, strict=True) if a.status == 409)
    assert second["error"] in ("going", "nothing")
    assert len([j for j in client.app[JOBS_KEY].all() if j["kind"] == "edit"]) == 1
    assert len(tree(new)) == 6
    assert not [r for r in (await rows(client)).values() if r["stuck"]]


async def test_the_library_has_the_release_in_a_folder_of_another_name(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(new / "Band" / "Tide (my own name)", "rel-1", prefix="Older ", named=True)
    album(old / "Same", "rel-1", kind="flac")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    found = (await rows(client))["Same"]
    await posted(client, f"/api/proposals/{found['proposal']}/use", {})
    row = (await rows(client))["Same"]
    assert row["stuck"]["code"] == "there" and row["stuck"]["at"] == "Band/Tide (my own name)"
    assert row["stuck"]["why"] == (
        "The same release is already in the library, in Band/Tide (my own name), so the album "
        "stays where it is. Nothing was written."
    )
    assert sorted(tree(new)) == ["Band/Tide (my own name)"]
    # As for one in a folder of its own name, it goes beside it when asked.
    body = {"proposals": [row["proposal"]], "beside": True}
    assert (await posted(client, "/api/libraries/1/use", body))[0] == 202
    assert sorted(tree(new)) == ["Band/2001 - Tide", "Band/Tide (my own name)"]
    assert snapshot(old) == before


async def test_what_the_library_has_already_is_said_before_the_press_and_left_out(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(new / "Band" / "Tide (my own name)", "rel-1", prefix="Older ", named=True)
    album(old / "Same", "rel-1", kind="flac")
    album(old / "Same too", "rel-1", prefix="Too ")
    album(old / "Other", "rel-2", title="Reeds")
    album(old / "Named", "rel-1", prefix="Named ", named=True)
    client = await service(aiohttp_client, tmp_path)
    found = await rows(client)
    assert {f: r["in_library"] for f, r in found.items()} == {
        "Same": "Band/Tide (my own name)",
        "Same too": "Band/Tide (my own name)",
        "Other": None,
        "Named": "Band/Tide (my own name)",
    }
    ids = [found[f]["proposal"] for f in ("Same", "Same too", "Other")]
    status, out = await posted(client, "/api/libraries/1/use", {"proposals": ids})
    assert status == 202 and (out["albums"], out["there"], out["left_out"]) == (1, 1, 0), out
    assert sorted(tree(new)) == ["Band/2001 - Reeds", "Band/Tide (my own name)"]
    # The one named already is among those held, with why, for Copy all.
    left = await said(client, "/api/libraries/2/sources")
    [source] = left["sources"]
    assert source["stuck"] >= 1
    plan = await said(client, "/api/libraries/1/move")
    assert plan["ready"] == [] and plan["stayed"] == [
        {"folder": "Named", "reason": "In your library already, in Band/Tide (my own name)"}
    ]


async def test_rename_of_two_albums_for_one_name_at_once_never_shares_a_folder(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Two folders asked for in one go, whose albums are named alike: one folder each."""
    old = tmp_path / "share" / "old"
    album(old / "Band" / "x one", "rel-1", named=True, kind="flac")
    album(old / "Band" / "x two", "rel-2", named=True, edition="deluxe edition")
    album(old / "Band" / "x three", "rel-3", named=True, prefix="Third ")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path, "inplace", load="load")
    asked: dict[str, Any] = {"folders": ["Band/x one", "Band/x two", "Band/x three"]}
    asked |= {"album": {}, "rename": True}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202, out
    there = tree(old)
    assert len(there) == 3 and all(len(files) == 2 for files in there.values()), there
    for folder in there:
        assert len({MediaFile(str(p)).mb_albumid for p in (old / folder).iterdir()}) == 1
    assert (await posted(client, f"/api/jobs/{out['job']['id']}/undo", {}))[0] == 202
    assert snapshot(old) == before


async def test_a_track_in_another_albums_folder_goes_into_the_library_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Identified, A had a track that lies in B's folder. By then B went, with that file on a
    track of its own by hand: A goes without it."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "A", "rel-1", title="Tide")
    album(old / "B", "rel-2", title="Ebb")
    client = await service(aiohttp_client, tmp_path)
    store = client.app[APPLY_KEY].proposals
    found = {f: store.find(1, f) for f in "AB"}
    a, b = found["A"], found["B"]
    assert a is not None and b is not None
    far = {**b["chosen"]["changes"][0], "folder": "B"}
    far["path"] = {"from": f"B/{far['file']}", "to": "Band/2001 - Tide/09 Far.mp3"}
    chosen = {**a["chosen"], "changes": [*a["chosen"]["changes"], far]}
    store.keep(1, "A", a["state"], a["candidates"], chosen, a["detail"], None)
    await use(client, "B")
    await use(client, "A")
    there = tree(new)
    assert {f: len(names) for f, names in there.items()} == {
        "Band/2001 - Ebb": 2,
        "Band/2001 - Tide": 2,
    }


async def test_a_release_none_of_the_files_is_on_is_refused_in_words(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Each file clearly another song than its track: there is nothing to write, and the album
    isn't taken for one that was."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "A", "rel-1")
    client = await service(aiohttp_client, tmp_path)
    store = client.app[APPLY_KEY].proposals
    found = store.find(1, "A")
    assert found is not None
    chosen = {**found["chosen"], "changes": []}
    store.keep(1, "A", found["state"], found["candidates"], chosen, found["detail"], None)
    await use(client, "A")
    row = (await rows(client))["A"]
    assert row["stuck"]["why"].startswith("None of its files looks like a track of that release")
    assert (row["copied"], tree(new)) == (None, {})


async def test_a_pick_works_out_the_pairs_of_its_own_album_alone(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    """After every pick the copies of every album were compared, on the thread every page waits
    for: a second each with 1,600 albums."""
    old = tmp_path / "share" / "old"
    for n in range(3):
        album(old / f"A{n}", f"rel-{n}", title=f"Tide {n}", kind="flac")
        album(old / f"B{n}", f"rel-{n}", title=f"Tide {n}", prefix="B ")
    client = await service(aiohttp_client, tmp_path)
    match = client.app[MATCH_KEY]
    seen: list[str] = []
    real = match._quality

    def quality(library: int, m: Any) -> Any:
        seen.append(m["folder"])
        return real(library, m)

    before = {f: (r["pair"] or {}).get("best") for f, r in (await rows(client)).items()}
    assert before == {f"{k}{n}": k == "A" for n in range(3) for k in "AB"}
    monkeypatch.setattr(match, "_quality", quality)
    match.pairs(1, {"B1"})
    assert sorted(seen) == ["A1", "B1"]
    # The same as where all are worked out.
    kept = {f: r["pair"] for f, r in (await rows(client)).items()}
    match.pairs(1)
    assert {f: r["pair"] for f, r in (await rows(client)).items()} == kept
