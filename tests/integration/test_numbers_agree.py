# SPDX-License-Identifier: GPL-3.0-or-later
"""One album of each kind in a library whose music comes from another folder: what Identify's
rows say, the menu's number, Home's numbers and what Copy all has to go are all one decision."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_moving import (
    RIGHT,
    ClientMaker,
    add,
    album,
    moved,
    posted,
    said,
    service,
    share,
)

from gexis_curator import counting, proposals
from gexis_curator.answers import ANSWERS_KEY
from gexis_curator.app import JOBS_KEY
from gexis_curator.library import SERVICE_KEY
from gexis_curator.proposals import MATCH_KEY

SOURCE = 1
# A kind of album each: its proposal's state, and what its detail says.
KINDS: dict[str, tuple[str, dict[str, Any]]] = {
    "Extra/Sure": ("sure", {}),
    "Extra/Review": ("review", {}),
    "Extra/Failed": ("failed", {}),
    "Extra/Working": ("working", {}),
    "Extra/Left": ("left", {}),
    "Extra/Skipped": ("skipped", {}),
    "Extra/Stuck": ("sure", {"apply_error": "No room.", "apply_code": "other"}),
    "Extra/Stuck2": ("sure", {"apply_error": "No room.", "apply_code": "other"}),
    "Extra/Writing": ("applying", {"at": "identify"}),
}


async def numbers(client: Any) -> dict[str, Any]:
    """What every screen says, from the service."""
    [home] = (await said(client, "/api/libraries/2/sources"))["sources"]
    menu = await said(client, f"/api/libraries/{SOURCE}/proposals?counts=1")
    left = await said(client, f"/api/libraries/{SOURCE}/left")
    plan = await said(client, f"/api/libraries/{SOURCE}/move")
    return {"home": home, "menu": menu["identify"], "left": left, "plan": plan}


async def test_the_numbers_are_what_the_list_shows(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = share(tmp_path) / "old"
    for folder in (*KINDS, "Extra/Kept", "Extra/Again", "Extra/Plain"):
        album(old / folder, folder.rsplit("/", 1)[1], None)
    # Names the release of one the library will have: it stays there.
    album(old / "Extra/Twin", "Twin", "rel-1")
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await moved(client, {"folders": [RIGHT]})
    store = client.app[MATCH_KEY].proposals
    folders = [*KINDS, "Extra/Kept", "Extra/Again"]
    await posted(client, f"/api/libraries/{SOURCE}/match", {"folders": folders})
    briefs = {b["folder"]: b for b in store.briefs(SOURCE)}
    for folder, (state, more) in KINDS.items():
        store.set_state(briefs[folder]["id"], state, {**briefs[folder]["detail"], **more})
    # Stuck, and left where it is by the user; a copy kept beside another.
    client.app[SERVICE_KEY].libraries.hint(SOURCE, "Extra/Stuck", "stay", True)
    client.app[MATCH_KEY].keeps = lambda _library: {"Extra/Kept"}
    store.touched(SOURCE)
    rows = (await said(client, f"/api/libraries/{SOURCE}/matches"))["rows"]
    count = counting.tally(rows)
    chips = {counting.chip(r) for r in rows}
    assert chips >= {"new", "sure", "none", "way", "kept", "stuck", "ready", "done", "pick"}
    by_folder = {r["folder"]: counting.stand(r) for r in rows}
    assert (by_folder["Extra/Stuck"], by_folder["Extra/Stuck2"]) == ("stays", "stuck")
    assert by_folder["Extra/Twin"] == "ready"
    seen = await numbers(client)
    home, plan = seen["home"], seen["plan"]
    assert seen["menu"] == count["todo"] + count["decide"] + count["aside"]
    assert (home["identify"], seen["left"]["identify"]) == (count["todo"], count["todo"])
    assert home["ready"] == count["ready"] == seen["left"]["ready"]
    assert home["stuck"] == count["stuck"] and home["waits"] == count["decide"]
    assert home["working"] == count["way"]
    # What goes: every album that is ready, but those the library has the release of.
    twins = [r["folder"] for r in rows if r["in_library"] and counting.chip(r) == "ready"]
    ready = [r["folder"] for r in rows if counting.chip(r) == "ready" and r["folder"] not in twins]
    assert sorted(plan["ready"]) == sorted(ready)
    assert twins == ["Extra/Twin"] and "Extra/Twin" in {s["folder"] for s in plan["stayed"]}
    assert home["ready"] == len(plan["ready"]) + len(twins)


async def _setup(aiohttp_client: ClientMaker, tmp_path: Path) -> Any:
    old = share(tmp_path) / "old"
    for folder in (*KINDS, "Extra/Kept"):
        album(old / folder, folder.rsplit("/", 1)[1], None)
    album(old / "Extra/Twin", "Twin", "rel-1")
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await posted(client, f"/api/libraries/{SOURCE}/match", {"folders": [*KINDS, "Extra/Kept"]})
    return client


async def _list(client: Any, fresh: bool) -> list[dict[str, Any]]:
    """Identify's list, as kept or as worked out anew."""
    if fresh:
        client.app[ANSWERS_KEY].kept.clear()
    rows = (await said(client, f"/api/libraries/{SOURCE}/matches"))["rows"]
    return list(rows)


async def test_what_the_numbers_and_the_list_are_made_of_renews_them(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each thing that the kept counts and the kept list depend on is changed, and what is read
    after is what is worked out anew."""
    client = await _setup(aiohttp_client, tmp_path)
    match, store = client.app[MATCH_KEY], client.app[MATCH_KEY].proposals
    libraries = client.app[SERVICE_KEY].libraries
    briefs = {b["folder"]: b for b in store.briefs(SOURCE)}

    async def same(what: str, change: Any) -> None:
        await _list(client, False)
        before = (match.standing(SOURCE).count.copy(), await _list(client, False))
        change()
        kept = await _list(client, False)
        count = match.standing(SOURCE).count
        assert kept == await _list(client, True), what
        assert count == counting.tally(kept), what
        assert (count, kept) != before, what

    # Its proposals.
    sure = briefs["Extra/Sure"]
    await same("a state", lambda: store.set_state(sure["id"], "failed", sure["detail"]))
    await same(
        "a detail",
        lambda: store.set_state(sure["id"], "failed", {**sure["detail"], "apply_error": "x"}),
    )
    # A hint, as the user gives it.
    await same("a hint", lambda: libraries.hint(SOURCE, "Extra/Stuck", "stay", True))

    # The copies the user keeps, told as it is.
    def keep() -> None:
        match.keeps = lambda _library: {"Extra/Kept"}
        store.touched(SOURCE)

    await same("a copy kept", keep)

    # A folder of music that comes in: nothing of a proposal changes.
    async def comes_in() -> None:
        album(tmp_path / "share" / "old" / "Extra/New", "New", None)
        await posted(client, f"/api/libraries/{SOURCE}/scan", {})

    await _list(client, False)
    before_new = (match.standing(SOURCE).count.copy(), await _list(client, False))
    await comes_in()
    now = await _list(client, False)
    assert now == await _list(client, True) and (match.standing(SOURCE).count, now) != before_new
    assert "Extra/New" in {r["folder"] for r in now}
    assert match.standing(SOURCE).count == counting.tally(now)
    # What is damaged.
    marks = {"now": "a"}
    monkeypatch.setattr(match, "damage_mark", lambda _library: marks["now"])
    await _list(client, False)

    def damaged() -> None:
        marks["now"] = "b"
        monkeypatch.setattr(
            match,
            "damaged",
            lambda _library: {
                "Extra/Twin": SimpleNamespace(files=[1], worst=2, how="waits", names=[])
            },
        )

    await same("damage", damaged)
    # The library its music goes to has the release now.
    before = (match.standing(SOURCE).count.copy(), await _list(client, False))
    status, out = await posted(client, "/api/libraries/1/move", {})
    assert status == 202, out
    after = await _list(client, False)
    assert after == await _list(client, True) and (match.standing(SOURCE).count, after) != before
    assert match.standing(SOURCE).count == counting.tally(after)


async def test_a_busy_library_is_counted_again_when_its_job_ends_or_when_it_must_be_exact(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _setup(aiohttp_client, tmp_path)
    match, store = client.app[MATCH_KEY], client.app[MATCH_KEY].proposals
    first = match.standing(SOURCE)
    briefs = {b["folder"]: b for b in store.briefs(SOURCE)}
    monkeypatch.setattr(match, "_running", lambda _library: True)
    sure = briefs["Extra/Sure"]
    store.set_state(sure["id"], "failed", sure["detail"])
    # A job that runs: the numbers aren't made again at every change, for ten times as long as
    # they took; what must be right is.
    monkeypatch.setattr(proposals, "SPARE", 1000)
    stale = match.standing(SOURCE)
    assert stale is first and match.places(SOURCE) == dict(
        (f, v["place"]) for f, v in match.standing(SOURCE, exact=True).rows.items()
    )
    assert match.standing(SOURCE, exact=True) is not first
    # The job ends: at once.
    store.set_state(sure["id"], "sure", sure["detail"])
    monkeypatch.setattr(match, "_running", lambda _library: False)
    assert match.standing(SOURCE).count == counting.tally(match.standing(SOURCE).rows.values())
    assert match.standing(SOURCE) is not first


async def test_every_part_of_the_mark_renews_the_counts(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The counts depend on the proposals, the library's folders and those of the library its
    music goes to, what is damaged, the jobs that ended and the library's threshold."""
    client = await _setup(aiohttp_client, tmp_path)
    match, libraries = client.app[MATCH_KEY], client.app[SERVICE_KEY].libraries
    home = int(libraries.landing(dict(libraries.found(SOURCE)))["id"])
    assert home != SOURCE
    seen = match.standing(SOURCE)
    assert match.standing(SOURCE) is seen
    real = libraries.summed
    changes: dict[str, Any] = {
        "its own folders": lambda: monkeypatch.setattr(
            libraries, "summed", lambda n: real(n) + ("x" if n == SOURCE else "")
        ),
        "the library's folders": lambda: monkeypatch.setattr(
            libraries, "summed", lambda n: real(n) + ("x" if n == home else "")
        ),
        "damage": lambda: monkeypatch.setattr(match, "damage_mark", lambda _library: "other"),
        "its threshold": lambda: monkeypatch.setattr(match, "threshold", lambda _library: 0.5),
        "the proposals": lambda: match.proposals.touched(SOURCE),
    }
    for what, change in changes.items():
        monkeypatch.undo()
        seen = match.standing(SOURCE)
        change()
        now = match.standing(SOURCE)
        assert now is not seen, what
        assert now.rows == seen.rows and now.count == seen.count, what
    # What the user set, and the jobs of any queue that are alive.
    monkeypatch.undo()
    seen = match.standing(SOURCE)
    libraries.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('x', '1')")
    assert match.standing(SOURCE) is not seen
    seen = match.standing(SOURCE)
    job = client.app[JOBS_KEY].add(f"{SOURCE}:held", "apply", ["Elsewhere"], {"library": SOURCE})
    assert match.standing(SOURCE) is not seen
    seen = match.standing(SOURCE)
    client.app[JOBS_KEY].set_state(job, "cancelled")
    assert match.standing(SOURCE) is not seen
    # And the jobs that ended.
    seen = match.standing(SOURCE)
    await posted(client, f"/api/libraries/{SOURCE}/scan", {})
    assert match.standing(SOURCE) is not seen


async def test_an_album_edited_by_hand_and_copied_is_counted_without_waiting_on_itself(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Whether its copy waits in the library's Identify is asked of that library's own count
    while this one is being made."""
    client = await _setup(aiohttp_client, tmp_path)
    match, store = client.app[MATCH_KEY], client.app[MATCH_KEY].proposals
    await moved(client, {"folders": [RIGHT]})
    store.keep(SOURCE, "Extra/Sure", "applied", [], None, {"copied": "Band/2001 - Right"}, None)
    count = await asyncio.wait_for(asyncio.to_thread(lambda: match.standing(SOURCE).count), 30)
    assert count["done"] >= 1


async def test_what_the_user_sets_renews_the_list(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The names a profile gives are in Identify's rows: changed, with nothing else written,
    the list was given as it had been kept."""
    client = await _setup(aiohttp_client, tmp_path)
    match = client.app[MATCH_KEY]
    seen = match.standing_mark(SOURCE)
    assert match.standing_mark(SOURCE) == seen
    match.libraries.conn.execute("UPDATE library_profiles SET template = 'other/{title}'")
    now = match.standing_mark(SOURCE)
    assert now != seen
    match.libraries.conn.execute("UPDATE libraries SET loose = 'artist' WHERE id = ?", (SOURCE,))
    assert match.standing_mark(SOURCE) != now


async def test_the_releases_the_folders_name_are_read_where_they_are_kept(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await _setup(aiohttp_client, tmp_path)
    libraries = client.app[SERVICE_KEY].libraries
    for library in (1, 2):
        named = libraries.named(library)
        assert libraries.release_by_folder(library) == {
            f: n.get("release") for f, n in named.items()
        }
    assert any(libraries.release_by_folder(SOURCE).values())
    # A folder whose summary isn't made yet is made first.
    libraries.conn.execute("UPDATE folders SET named = NULL WHERE library_id = ?", (SOURCE,))
    assert any(libraries.release_by_folder(SOURCE).values())
    assert libraries.release_by_folder(SOURCE) == {
        f: n.get("release") for f, n in libraries.named(SOURCE).items()
    }
