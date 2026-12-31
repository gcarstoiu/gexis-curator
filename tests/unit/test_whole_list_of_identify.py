# SPDX-License-Identifier: GPL-3.0-or-later
"""One mixed folder's state never keeps the whole list of Identify from coming."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "integration"))

from loose_for_tests import Away, ClientMaker, begun

from gexis_curator.apply import APPLY_KEY


async def listed(away: Away) -> int:
    return (await away.client.get(f"/api/libraries/{away.source}/matches")).status


async def test_a_folder_identified_by_rc36(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """Its lists of tracks have no recordings; its rows are of that version's form."""
    away = await begun(aiohttp_client, tmp_path)
    number = (await away.row())["proposal"]
    store = away.client.app[APPLY_KEY].proposals
    each = store.found(number) or {}
    each["lists"] = {
        "release-Whole": [
            {"disc": 1, "track": n, "title": f"Song {n}", "artist": "Duo"} for n in range(1, 5)
        ]
    }
    store.keep_found(number, each)
    found = store.get(number)
    assert found is not None
    detail = found["detail"]
    detail["loose"] = {**detail["loose"], "by": [0]}
    store.set_state(number, "review", detail)
    assert await listed(away) == 200


async def test_a_song_told_to_go_to_an_album_that_is_found_no_more(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The user sent 3.mp3 to the album three others of the folder are from. Those went (moved, or
    deleted by hand) and the folder was identified again: that album is no one's now, and isn't
    kept (loose.assigned). What was said stays (piles.said_since). Both single songs are asked
    for: 4.mp3 has nothing to do with it."""
    away = await begun(aiohttp_client, tmp_path)
    number = (await away.row())["proposal"]
    store = away.client.app[APPLY_KEY].proposals
    each = store.found(number) or {}
    for release in each["albums"]["Whole"]["releases"].values():
        release["files"].append("3.mp3")
    store.keep_found(number, each)
    status, _ = await away.ask("/say", files=["3.mp3"], to=["albums", "Whole"])
    assert status == 200
    for n in range(3):
        (away.old / "Many" / f"{n}.mp3").unlink()
        del each["files"][f"{n}.mp3"]
    del each["albums"]["Whole"], each["changes"]["release-Whole"]
    store.keep_found(number, each)
    status, said = await away.ask(songs=["3.mp3", "4.mp3"], way="albums")
    assert status == 202, said
    job = said["job"]["id"]
    result = away.client.app[APPLY_KEY].jobs.result(job, "Many")
    row = await away.row()
    assert row["loose"]["went"] >= 1, result
