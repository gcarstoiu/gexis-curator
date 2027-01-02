# SPDX-License-Identifier: GPL-3.0-or-later
"""the screens' own modules (ui/src/lib), run in node over their source with what they import
stood in for: an answer that failed, or that a proxy gave, taken for what it isn't."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

LIB = Path(__file__).parents[2] / "ui" / "src" / "lib"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node")

IS_OK = "const isOk = (status) => status >= 200 && status < 300;\n"
# No wait takes any time, and each still comes after the other.
QUICK = "const later = globalThis.setTimeout; globalThis.setTimeout = (fn) => later(fn, 0);\n"
# What a mixed folder's Undo and Library's are told with.
HEARD = (
    "const heard = []; const say = (it) => heard.push(it); const fail = (it) => heard.push(it);\n"
)
WAIT = "const wait = (ms) => new Promise((go) => later(go, ms));\n"


def module(name: str) -> str:
    text = (LIB / name).read_text()
    text = re.sub(r"^import [^;]*;\n", "", text, flags=re.M)
    return text.replace("export ", "").replace("$state.raw", "").replace("$state", "")


def run(*parts: str) -> Any:
    done = subprocess.run(
        [NODE or "node", "--input-type=module", "-e", "\n".join(parts)],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_a_proxys_answer_is_no_sign_of_life() -> None:
    """The curator is stopped behind a proxy, which answers 502 for it: the line that says so
    stays, and nothing is read again, until the curator itself answers."""
    live = module("live.svelte.js")
    assert "SILENCE = 5000" in live and "}, 3000)" not in live and ", 3000)" in live
    live = live.replace("SILENCE = 5000", "SILENCE = 20").replace(", 3000)", ", 20)")
    said = run(
        "const go = () => {}; const session = {}; let read = 0;",
        "globalThis.fetch = async () => ({ status: 502, headers: { get: () => null }, text: async () => 'Bad Gateway' });",  # noqa: E501
        module("when.js"),
        live,
        module("api.js"),
        "whenBack(() => { read += 1; void api('/api/jobs'); });",
        "await api('/api/jobs');",
        "await new Promise((go) => setTimeout(go, 400));",
        "console.log(JSON.stringify({ back: down.back, read })); process.exit(0);",
    )
    assert said == {"back": 0, "read": 0}


def test_an_undo_says_what_it_left_though_one_ask_failed() -> None:
    """Undo of a run: once it has ended, the albums that weren't put back are named. One of the
    asks for it fails (the phone loses its network for a moment)."""
    said = run(
        QUICK, WAIT, HEARD, IS_OK,
        "const lib = { jobs: [{ id: 9, state: 'running' }] };",
        "const current = () => ({ id: 1 }); const takeJobs = () => {}; const loadProposals = async () => {};",  # noqa: E501
        "let asked = 0;",
        """const api = async (path) => {
          if (path === '/api/jobs/5/undo') return { status: 202, data: { job: { id: 9 } } };
          if (path !== '/api/jobs/9/units') return { status: 200, data: {} };
          asked += 1;
          if (asked === 1) return { status: 0, data: {} };
          if (asked === 2) return { status: 200, data: { units: [{ state: 'running', subject: 'Band/Tide', result: null }] } };
          lib.jobs[0].state = 'finished';
          return { status: 200, data: { units: [{ state: 'failed', subject: 'Band/Tide', result: null, error: 'The disk is full.' }] } };
        };""",  # noqa: E501
        module("applying.svelte.js"),
        "await undoJob(5); await wait(300);",
        "console.log(JSON.stringify(heard)); process.exit(0);",
    )  # fmt: skip
    assert said == [[{"head": "Band · Tide, put back in part:", "text": "The disk is full."}]]


def test_a_cancelled_undo_of_a_mixed_folder_puts_nothing_back() -> None:
    """Undo beside a group of a mixed folder, cancelled in Jobs before its turn came."""
    said = run(
        QUICK, WAIT, HEARD, IS_OK,
        "const folders = { rows: [] }; const none = async () => {};",
        "const loadFolders = none, loadProposals = none, pokeJobs = none, failed = none;",
        "const region = String, undoKey = (job) => `${job}`, takeJobs = none, current = () => ({ id: 1 });",  # noqa: E501
        "const asksToWait = () => [], heldBy = () => '', waitsFor = () => [];",
        "const lib = { jobs: [{ id: 9, kind: 'undo', state: 'cancelled', params: { of: 5 } }] };",
        """const api = async (path) => path === '/api/jobs/5/undo'
          ? { status: 202, data: { job: { id: 9 } } }
          : { status: 200, data: { units: [{ state: 'pending', subject: 'Mixed', result: null, error: null }] } };""",  # noqa: E501
        module("applying.svelte.js"),
        # Both modules have a name or two of the same.
        "{", module("mixed.svelte.js"), "await takeBack(5, 'Tide'); }",
        "console.log(JSON.stringify(heard)); process.exit(0);",
    )  # fmt: skip
    assert "Tide is back in this folder" not in said


def test_a_delete_is_told_of_after_the_next_login() -> None:
    """The login ends while copies are deleted; the user logs in again, and is told what came of
    it, as the module says."""
    said = run(
        QUICK, WAIT, HEARD, IS_OK,
        "const none = async () => {}; const pokeJobs = none, failed = none, startedOf = () => '';",
        "const current = () => ({ id: 1 }), size = String, andList = (all) => all.join(', ');",
        "const kept = { 'curator.deleting': JSON.stringify({ library: 1, job: 9 }) };",
        "globalThis.localStorage = { getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; }, removeItem: (k) => { delete kept[k]; } };",  # noqa: E501
        "let inside = false;",
        """const api = async (path) => !inside ? { status: 401, data: { error: 'login' } }
          : path.includes('/deleted/')
            ? { status: 200, data: { ended: true, copies: [{ folder: 'Band/Tide', keep: 'Band/Tide 2', result: { state: 'refused', reason: 'it changed meanwhile.' } }] } }
            : { status: 200, data: { releases: [], kept: [], offered: true, reason: '', why: '' } };""",  # noqa: E501
        module("duplicates.svelte.js"),
        "carryOn(); await wait(50); inside = true; carryOn(); await wait(200);",
        "console.log(JSON.stringify(heard)); process.exit(0);",
    )  # fmt: skip
    assert said == [[{"head": "Band/Tide:", "text": "not deleted: it changed meanwhile."}]]


@pytest.mark.parametrize(("seconds", "shown"), [(239.2, "3:59"), (239.7, "4:00")])
def test_a_tracks_length_as_people_say_it(seconds: float, shown: str) -> None:
    said = run(
        module("tags.js"), f"console.log(JSON.stringify(audioLine({{ length: {seconds} }})));"
    )
    assert said == shown


def test_a_browser_that_refuses_its_storage_still_opens_the_screens() -> None:
    """Private windows and full quotas make localStorage throw: kept for this visit only."""
    said = run(
        "globalThis.localStorage = { getItem() { throw new Error('no'); }, setItem() { throw new Error('no'); } };",  # noqa: E501
        module("stored.js"),
        "writeStored('a', [1]);",
        "console.log(JSON.stringify([readStored('a', 7), readList('a')]));",
    )
    assert said == [7, []]


def test_a_proxys_404_is_no_word_of_the_curators() -> None:
    """A container that is gone answers 404 from the proxy; only JSON with an error is the
    curator's."""
    said = run(
        module("live.svelte.js"),
        "console.log(JSON.stringify([isProxys(404), isCurators({}), isCurators({ error: 'gone' })]));",  # noqa: E501
    )
    assert said == [True, False, True]


def test_the_jobs_are_asked_again_though_one_read_failed() -> None:
    """A screen's callback that throws as the jobs end doesn't end the asking for good."""
    text = module("library.svelte.js")
    assert (
        "async function readJobs()" in text
        and "finally {" in text.split("async function read()")[1][:400]
    )


def test_a_list_that_wasnt_read_is_asked_for_whole_again() -> None:
    """Proposals: loaded is set only once they were read."""
    text = module("matching.svelte.js")
    body = text.split("const loadProposals")[1].split("});")[0]
    assert body.index("match.loaded = true") < body.index("Not read")


def test_times_and_dates_are_written_one_way_on_every_screen() -> None:
    """The 24-hour clock and the day as 2 January, whatever the browser's language; and no
    screen asks the browser for its own way of writing one."""
    out = run(
        module("when.js"),
        "const at = new Date(2027, 0, 2, 9, 5, 7);",
        "console.log(JSON.stringify([clockTime(at), clockSeconds(at), dayText(at),",
        "dayText(at, true),",
        "dayText(new Date(2020, 11, 30), true), dayText(new Date(2020, 11, 30)), dayAndTime(at),",
        "clockTime(new Date(2027, 0, 2, 0, 0)),",
        "clockTime(new Date(2027, 0, 2, 23, 59)), weekdayText(at)]));",
    )
    year = "2027" if out[3].endswith("2027") else ""
    assert out[:3] == ["09:05", "09:05:07", "2 January"]
    assert out[3] in {"2 January", f"2 January {year}"}
    assert out[4:] == [
        "30 December 2020",
        "30 December",
        "2 January, 09:05",
        "00:00",
        "23:59",
        "Saturday",
    ]
    asked = re.compile(
        r"toLocale(Time|Date)String|Intl\.DateTimeFormat|toLocaleString\([^)]*(hour|day|month)"
    )
    strays = [
        str(p.relative_to(LIB.parent)) for p in LIB.parent.rglob("*")
        if p.suffix in {".js", ".svelte"} and p.name != "when.js" and asked.search(p.read_text())
    ]  # fmt: skip
    assert strays == []
