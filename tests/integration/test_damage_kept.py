# SPDX-License-Identifier: GPL-3.0-or-later
"""What is damaged is kept by what is known of the damaged files and their folders (damage.py):
not made anew at every change of any folder, and anew whenever one of those changes."""

import json
from pathlib import Path
from typing import Any

from mediafile import MediaFile
from sounds_for_tests import mp3
from test_damage import cut, music
from test_unread import ClientMaker, service

from gexis_curator import damage
from gexis_curator.proposals import MATCH_KEY


def hurt(client: Any) -> dict[str, Any]:
    of = client.app[damage.DAMAGE_KEY]
    return {
        f: (a.how, sorted(a.names), a.loose, a.worst, len(a.files)) for f, a in of.albums(1).items()
    }


def anew(client: Any) -> dict[str, Any]:
    """What it comes to with nothing kept."""
    of = client.app[damage.DAMAGE_KEY]
    of._of.clear()
    of._hurt.clear()
    of._files.clear()
    of._kept.clear()
    return hurt(client)


async def test_what_is_damaged_is_made_anew_when_its_files_or_folders_change(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = tmp_path / "share" / "old"
    music(old)
    client = await service(aiohttp_client, tmp_path)
    of = client.app[damage.DAMAGE_KEY]
    libraries = of.libraries
    before = hurt(client)
    assert hurt(client) == anew(client) == before and "Band/Whole" not in before

    def changed(what: str) -> None:
        now = hurt(client)
        assert now == anew(client), what
        assert now != before_each[0], what
        before_each[0] = now

    before_each = [before]
    # A file is damaged more (what is known of the file changes).
    cut(old / "Band" / "Hardly" / "02.mp3", 3)
    libraries.conn.execute(
        "UPDATE files SET wrong = ?, played = '2026-12-30' WHERE library_id = 1 AND folder = ?"
        " AND name = '02.mp3'",
        (json.dumps({"kind": "damaged", "grade": 3, "why": "x"}), "Band/Hardly"),
    )
    libraries.touched(1, shape=False)
    changed("a file damaged more")
    # A file of the whole album is damaged: a folder comes in.
    libraries.conn.execute(
        "UPDATE files SET wrong = ?, played = '2026-12-31' WHERE library_id = 1 AND folder = ?"
        " AND name = '01.mp3'",
        (json.dumps({"kind": "damaged", "grade": 2, "why": "x"}), "Band/Whole"),
    )
    libraries.touched(1, shape=False)
    changed("a new damaged file")
    # What the tags of a folder with damaged files say.
    path = old / "Loose" / "05.mp3"
    media = MediaFile(str(path))
    media.album = "Album 1"
    media.save()
    libraries.conn.execute(
        "UPDATE files SET tags = json_set(tags, '$.album', 'Album 1'), mtime_ns = mtime_ns + 1"
        " WHERE library_id = 1 AND folder = 'Loose' AND name = '05.mp3'"
    )
    libraries.touched(1, shape=False)
    now = hurt(client)
    assert now == anew(client)
    # The user's choice.
    of.choose_album(1, "Band/Hardly", damage.RELEASE)
    changed("a choice")
    # A file left as it is.
    libraries.ignore(1, "Band/Probably", "02.mp3", True)
    changed("a file left")
    # A level.
    of.choose_level(1, 3, "release")
    changed("a level")


async def test_a_file_left_as_it_is_is_no_longer_among_the_damaged(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """One that can't be read stayed there until something else of the library changed."""
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    libraries = client.app[damage.DAMAGE_KEY].libraries
    libraries.conn.execute(
        "UPDATE files SET error = 'It can’t be read.' WHERE library_id = 1 AND folder = ?"
        " AND name = '02.mp3'",
        ("Band/Whole",),
    )
    libraries.touched(1)

    async def listed() -> set[str]:
        answer = await client.get("/api/libraries/1/damage")
        return {row["folder"] for row in (await answer.json())["rows"]}

    assert "Band/Whole" in await listed()
    given = {"folder": "Band/Whole", "name": "02.mp3"}
    for left in (True, False):
        answer = await client.post("/api/libraries/1/leave", json={**given, "ignore": left})
        assert answer.status == 200, await answer.text()
        assert ("Band/Whole" in await listed()) is not left


async def test_without_damaged_files_nothing_of_the_library_makes_it_old(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = tmp_path / "share" / "old"
    for n in range(3):
        path = old / "Band" / "Whole" / f"0{n + 1}.mp3"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mp3(30))
    client = await service(aiohttp_client, tmp_path)
    of = client.app[damage.DAMAGE_KEY]
    first = of.stamp(1)
    libraries = of.libraries
    for _ in range(3):
        libraries.touched(1)
        client.app[MATCH_KEY].proposals.touched(1)
        assert of.stamp(1) == first
    # A file that doesn't play comes in: it is damaged now.
    libraries.conn.execute(
        "UPDATE files SET wrong = ? WHERE library_id = 1 AND name = '01.mp3'",
        (json.dumps({"kind": "damaged", "grade": 2, "why": "x"}),),
    )
    libraries.touched(1, shape=False)
    assert of.stamp(1) != first and "Band/Whole" in of.albums(1)


async def test_the_tags_are_read_of_the_folders_that_hold_damaged_files_only(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    music(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path)
    of = client.app[damage.DAMAGE_KEY]
    seen: list[str] = []
    of.conn.set_trace_callback(seen.append)
    anew(client)
    of.conn.set_trace_callback(None)
    reads = [q for q in seen if "tags FROM files" in q]
    assert reads and all("json_each" in q and "Band/Whole" not in q for q in reads)
