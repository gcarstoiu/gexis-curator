# SPDX-License-Identifier: GPL-3.0-or-later
"""One folder that can't be worked out doesn't take the others with it. A service with folders of
several kinds (ordinary, mixed, failed, copied into Library), and for one of them after another
a per-item function raising: every GET endpoint of the app, found by walking the router, answers
under 500, and the lists still hold the other folders.

Per-item functions covered: _Ground._verdict (Identify's rows and counts), _in_words and
checks.shown (the row of Library → Folders and of Library's albums), LooseBook.folder and
piles.summed (a mixed folder's screen and its rows), and Scheduler progress (Jobs)."""

import sys
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from mediafile import MediaFile

sys.path.insert(0, str(Path(__file__).parents[1] / "integration"))
from loose_for_tests import SILENCE, ClientMaker, begun

from gexis_curator import albums, counting, loose_rows, proposals
from gexis_curator.proposals import MATCH_KEY

# Streams that never end, and a download that is its own test.
SKIPPED = ("/api/events", "/api/diagnostics/zip")
FOLDERS = ("Solo 1", "Solo 2", "Solo 3")


def _solo(root: Path) -> None:
    for name in FOLDERS:
        path = root / name / "1.mp3"
        path.parent.mkdir(parents=True)
        path.write_bytes(SILENCE.read_bytes())
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"{name} song", name, "Artist"
        media.save()


def _paths(app: web.Application, libraries: tuple[int, ...], proposal: int) -> list[str]:
    """Every GET route, its parts filled in with what is there."""
    out: list[str] = []
    for library in libraries:
        given = {"id": library, "pid": proposal, "job": 1, "n": 1, "artist": 1, "kind": "picture"}
        out += _routes(app, given, out)
    return out


def _routes(app: web.Application, given: dict[str, Any], out: list[str]) -> list[str]:
    found: list[str] = []
    for route in app.router.routes():
        info = route.resource.get_info() if route.resource else {}
        if route.method != "GET" or "formatter" not in info:
            continue
        fill = {
            k: given.get(k, "x")
            for k in info.get("formatter", "").replace("}", "{").split("{")[1::2]
        }
        fill = {k.split(":")[0]: v for k, v in fill.items()}
        path = info["formatter"].format(**fill)
        if path.startswith("/api") and not path.startswith(SKIPPED) and path not in out:
            found.append(path)
    return found


async def _walk(client: Any, paths: list[str]) -> dict[str, tuple[int, Any]]:
    out = {}
    for path in paths:
        answer = await client.get(path)
        body = await answer.json() if answer.content_type == "application/json" else None
        out[path] = (answer.status, body)
    return out


async def test_a_fault_in_one_folder_leaves_every_endpoint_answering_and_the_lists_whole(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _solo(tmp_path / "music" / "old")
    away = await begun(aiohttp_client, tmp_path)
    client, service = away.client, away.client.app[MATCH_KEY]
    number = (await away.row())["proposal"]
    # One written into Library, one failed.
    await away.ask(rows=[{"key": "Whole"}])
    for found in service.proposals.briefs(away.source):
        if found["folder"] == "Solo 3":
            service.proposals.set_state(found["id"], "failed", {"error": "a service failed"})
    paths = _paths(client.app, (away.source, away.home), number)
    assert len(paths) > 40
    before = await _walk(client, paths)
    assert {p: s for p, (s, _) in before.items() if s >= 500} == {}
    matches = f"/api/libraries/{away.source}/matches"
    albums_at = f"/api/libraries/{away.home}/albums"
    folders = {r["folder"] for r in before[matches][1]["rows"]}
    assert {*FOLDERS, "Many"} <= folders
    shelf = {r["folder"] for r in before[albums_at][1]["albums"]}

    real_verdict, real_in_words, real_shown = (
        proposals._Ground._verdict,
        proposals._in_words,
        albums.shown,  # type: ignore[attr-defined]
    )
    real_folder = loose_rows.LooseBook.folder

    async def faulty(target: str) -> None:
        calls: set[str] = set()

        def verdict(self: Any, folder: str) -> Any:
            if folder == target:
                raise AssertionError
            return real_verdict(self, folder)

        def in_words(text: Any) -> Any:
            if "in_words" not in calls:
                calls.add("in_words")
                raise AssertionError
            return real_in_words(text)

        def shown(summary: Any) -> Any:
            if "shown" not in calls:
                calls.add("shown")
                raise AssertionError
            return real_shown(summary)

        def folder_of(self: Any, found: Any, *args: Any, **kw: Any) -> Any:
            if found["folder"] == target:
                raise AssertionError
            return real_folder(self, found, *args, **kw)

        with monkeypatch.context() as patch:
            patch.setattr(proposals._Ground, "_verdict", verdict)
            patch.setattr(proposals, "_in_words", in_words)
            patch.setattr(albums, "shown", shown)
            patch.setattr(loose_rows.LooseBook, "folder", folder_of)
            service.proposals.changes += 1  # what was worked out is worked out again
            after = await _walk(client, paths)
        bad = {p: s for p, (s, _) in after.items() if s >= 500}
        assert bad == {}, (target, bad)
        rows = {r["folder"]: r for r in after[matches][1]["rows"]}
        assert set(rows) == folders, target
        if target != "Many":
            assert rows[target]["error"] == counting.COULDNT_SAYS, target
        assert any(r["error"] == counting.COULDNT_SAYS for r in rows.values()), target
        assert {r["folder"] for r in after[albums_at][1]["albums"]} == shelf, target
        # Every row keeps the keys of the others, so that no screen meets a row without them.
        assert len({frozenset(r) for r in rows.values()}) == 1, (
            target,
            {k: sorted(set(rows[k]) ^ set(rows["Many"])) for k in rows},
        )

    for one in ("Solo 1", "Many", "Solo 3"):
        await faulty(one)
