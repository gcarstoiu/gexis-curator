# SPDX-License-Identifier: GPL-3.0-or-later
"""What the screens say of an item the service couldn't work out: its own words, in the look a
failed item has, and never an empty or an odd item. The screens' modules are run in node with
what they import stood in for; the markup is read from the screens' code, as the other tests of
the screens do."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

UI = Path(__file__).parents[2] / "ui" / "src"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="needs node")

COULDNT_COPY = "couldn’t be compared with its other copies. Its files are as they were."


def read(name: str) -> str:
    return (UI / name).read_text()


def module(name: str) -> str:
    text = re.sub(r"^import [^;]*;\n", "", read(f"lib/{name}"), flags=re.M)
    return text.replace("export ", "").replace("$state.raw", "").replace("$state", "")


def run(*parts: str) -> Any:
    done = subprocess.run(
        [NODE or "node", "--input-type=module", "-e", "\n".join(parts)],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


@needs_node
def test_a_list_answered_with_a_refusal_says_so_and_one_not_answered_says_that() -> None:
    """A 409, an error with its reference and no answer at all are three different things; the
    entry of a path is gone once the path is answered well, or not at all."""
    said = run(
        module("live.svelte.js"),
        "const path = '/api/libraries/1/matches'; const out = [];",
        "refusal(path, 409, { error: 'busy', message: 'a check is under way.' }); out.push(answerTo('/matches'));",  # noqa: E501
        "refusal(path, 500, { error: 'internal', ref: 'E-1', message: 'something went wrong in the curator, under reference E-1.' }); out.push(answerTo('/matches'));",  # noqa: E501
        "refusal(path, 0, {}); out.push(answerTo('/matches') ?? null);",
        "refusal(path, 502, {}); out.push(answerTo('/matches') ?? null);",
        "refusal(path, 500, {}); refusal(path, 200, {}); out.push(answerTo('/matches') ?? null);",
        "refusal('/api/libraries', 500, { message: 'x' }); out.push(answerAt('/api/libraries')?.status, answerAt('/api/libraries/1/albums') ?? null);",  # noqa: E501
        "console.log(JSON.stringify(out));",
    )  # fmt: skip
    assert said == [
        {"status": 409, "text": "a check is under way."},
        {"status": 500, "text": "something went wrong in the curator, under reference E-1."},
        None,
        None,
        None,
        500,
        None,
    ]


def test_a_list_that_wasnt_given_says_what_it_was_told() -> None:
    wait = read("screens/shared/ListWait.svelte")
    assert "answerTo(path)" in wait
    assert wait.index("The curator answered, but not with it.") < wait.index(
        "The curator didn’t answer."
    )
    # Each of the screens' lists names the path it asks.
    for screen, path in {
        "screens/Identify.svelte": 'path="/matches"',
        "screens/Library.svelte": 'path="/albums"',
        "screens/Home.svelte": 'path="/facts"',
        "screens/Jobs.svelte": 'path="/api/jobs"',
        "screens/library/DuplicatesSheet.svelte": 'path="/duplicates"',
        "screens/shared/IdentifyCopies.svelte": 'path="/duplicates"',
    }.items():
        assert path in read(screen), screen
    assert "answerTo('/damage')" in read("screens/identify/DamagedList.svelte")
    assert "answerAt('/api/libraries')" in read("screens/shared/NoLibrary.svelte")
    assert "answerAt('/api/session')" in read("App.svelte")


@needs_node
def test_an_album_that_couldnt_be_read_is_marked_so_in_its_lists_and_on_its_page() -> None:
    said = run(
        "const api = 0, isOk = 0, tagged = () => 0, single = (f) => f, sentence = String;",
        "const current = () => null, lib = {}, pokeJobs = 0, heldBy = () => '';",
        module("albums.svelte.js"),
        "const row = { error: 'It couldn’t be read.', files: 3, of: 0, hurt: 0, state: null };",
        "console.log(JSON.stringify([hurtOf(row), status(row)]));",
    )  # fmt: skip
    mark = {"tag": "Couldn’t be read", "cls": "is-warn", "line": "It couldn’t be read."}
    assert said == [mark, mark]


def test_the_album_page_offers_no_action_for_an_album_that_couldnt_be_read() -> None:
    assert "{#if !album.error}" in read("screens/Library.svelte")


def test_a_library_that_couldnt_be_read_is_said_where_libraries_are_listed_and_shown() -> None:
    assert "{#if each.error}" in read("screens/shared/LibraryPicker.svelte")
    assert "{#if library.error}" in read("screens/settings/Libraries.svelte")
    assert "library?.error}<NoLibrary" in read("App.svelte").replace("\n", "")
    assert "This library couldn’t be read" in read("screens/shared/NoLibrary.svelte")


def test_an_artist_that_couldnt_be_read_is_listed_with_its_words_and_offers_no_look_up() -> None:
    grid = read("screens/library/ArtistGrid.svelte")
    assert "who.error" in grid and "Couldn’t be read · " in grid
    page = read("screens/library/ArtistPage.svelte")
    # No MusicBrainz artist, so no link, no picture to find, no discography.
    assert "who?.error ? ''" in page
    assert 'who?.error}<p class="cq-hint cq-warn"' in page
    # Albums that couldn't be read are no one's: a tile of their own, which opens nothing.
    assert "if (a.error) {" in grid and "key === '~unread'" in grid
    sheet = read("screens/library/RunSheet.svelte")
    assert "result.data.unread ?? []" in sheet and "Nothing was looked up for them." in sheet


def test_a_source_that_couldnt_be_worked_out_is_said_beside_the_library_and_in_the_move_sheet() -> (
    None
):
    assert "s.error" in read("screens/library/MovingCard.svelte")
    assert "held?.error" in read("screens/settings/Libraries.svelte")
    sheet = read("screens/shared/MoveSheet.svelte")
    assert "plan.stayed" in sheet and "stays: ${r.held}" in sheet
    assert "plan?.unsaid" in sheet and "couldn’t be worked out for" in sheet
    assert "leftOutCouldnt(sum('couldnt'))" in sheet
    assert "leftOutCouldnt(result.data.couldnt)" in read("screens/Identify.svelte")


@needs_node
def test_albums_left_out_of_use_are_said_in_a_message_that_stays() -> None:
    said = run(
        "const lines = []; const fail = (what) => lines.push(what);",
        "const api = 0, isOk = 0, lib = 0, current = 0, takeJobs = 0, loadProposals = 0;",
        module("applying.svelte.js"),
        "leftOutCouldnt(undefined); leftOutCouldnt(0); leftOutCouldnt(1); leftOutCouldnt(3);",
        "console.log(JSON.stringify(lines));",
    )  # fmt: skip
    assert [lines[0]["head"] for lines in said] == ["1 left out:", "3 left out:"]
    assert "Its files are as they were." in said[0][0]["text"]
    assert "Their files are as they were." in said[1][0]["text"]


def _copy(folder: str, place: str, **more: Any) -> dict[str, Any]:
    return {
        "folder": folder, "place": place, "instead": None, "among": None, "beside": None,
        "formats": [], "lossless": False, "depth": 0, "rate": 0, "kbps": 0, "tracks": 0,
        "missing": [], "silent": [], "unsure": [], "how": None, "couldnt": True,
        "why": COULDNT_COPY, "unkeepable": COULDNT_COPY, **more,
    }  # fmt: skip


@needs_node
def test_copies_that_couldnt_be_compared_are_listed_and_none_of_them_can_go() -> None:
    uncompared = {
        "release": "r1", "title": "Tide", "tracks": 0,
        "copies": [
            _copy("A/Tide", "library"), _copy("A/Tide 2", "library"), _copy("B/Tide", "identify"),
        ],
    }  # fmt: skip
    ordinary = {
        "release": "r2", "title": "Calm", "tracks": 3,
        "copies": [_copy("A/Calm", "library", couldnt=False, why="", unkeepable="", tracks=3)],
    }  # fmt: skip
    said = run(
        "const api = 0, isOk = () => true, current = () => ({ id: 1 }), pokeJobs = 0;",
        "const startedOf = 0;",
        "const say = 0, fail = 0, failed = 0, size = String, andList = (all) => all.join(', '), isCurators = 0;",  # noqa: E501
        module("duplicates.svelte.js"),
        f"const releases = [{json.dumps(uncompared)}, {json.dumps(ordinary)}];",
        "const view = viewOf(releases[0]);",
        "console.log(JSON.stringify({",
        "  library: inLibrary(releases).map((r) => r.copies.map((c) => c.folder)),",
        "  identify: pairsInIdentify(releases).map((r) => r.copies.map((c) => c.folder)),",
        "  chip: foldersInIdentify(releases),",
        "  stays: view.cards.map((c) => c.stays), going: view.going.length,",
        "  items: view.items.length,",
        "  said: view.cards.map((c) => c.flags.map((f) => f.text)),",
        "}));",
    )  # fmt: skip
    assert said["library"] == [["A/Tide", "A/Tide 2"]]
    assert said["identify"] == [["A/Tide", "A/Tide 2", "B/Tide"]]
    assert said["chip"] == 1
    assert said["stays"] == [True, True, True] and said["going"] == 0 and said["items"] == 0
    assert said["said"][0] == [f"This copy {COULDNT_COPY}"]


@needs_node
def test_what_cant_be_shown_of_a_files_tags_is_said_once_in_plain_words() -> None:
    said = run(
        module("tags.js"),
        "console.log(JSON.stringify([unshownLine(undefined), unshownLine([]), unshownLine(['mood']),",  # noqa: E501
        "  unshownLine(['mood', 'bpm', 'mood'])]));",
    )  # fmt: skip
    assert said == [
        "",
        "",
        "Mood can’t be shown: kept as it is.",
        "Mood and BPM can’t be shown: kept as they are.",
    ]


def test_edit_and_every_tag_say_it_and_leave_such_a_tag_alone() -> None:
    assert "unshownLine(t.file.unshown)" in read("screens/Library.svelte")
    edit = read("screens/shared/EditSheet.svelte")
    assert "x.unshown" in edit and "Kept as it is" in edit
    assert "disabled={model === album && heldAlbum(key)}" in edit
    assert "disabled={isHeld(name, 'title')}" in edit


@needs_node
def test_what_an_analysis_or_lyrics_couldnt_say_comes_back_with_its_words() -> None:
    said = run(
        "const isOk = (s) => s >= 200 && s < 300; const current = () => null;",
        "const api = async () => ({ status: 200, data: { sound: null, lyrics: null, error: 'It couldn’t be read.' } });",  # noqa: E501
        "const pokeJobs = 0;",
        module("sound.svelte.js").split("// The memory an album at work holds")[0],
        module("lyrics.svelte.js").split("// What each track's look-up came to")[0].replace(
            "export const lyrics", "const lyrics"
        ),
        "console.log(JSON.stringify([await albumSound(1, 'A'), await albumLyrics(1, 'A')]));",
    )  # fmt: skip
    assert said == [
        {"sound": None, "error": "It couldn’t be read."},
        {"lyrics": None, "error": "It couldn’t be read."},
    ]
