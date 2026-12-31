# SPDX-License-Identifier: GPL-3.0-or-later
"""What an Undo of a mixed folder's "Copied" list sends. A job written by Copy all in Identify
holds the albums of many folders, and the Undo of one folder once posted the whole job: "Undo
all 2" took back 26 albums of 9 folders. The body is made by ui/src/lib/mixedUndo.js, run here
in node."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).parents[2] / "ui" / "src"
NODE = shutil.which("node")


def run(expression: str) -> object:
    module = json.dumps((UI / "lib/mixedUndo.js").as_uri())
    code = f"import {{ undoBody, undoKey, undoLabel }} from {module};"
    code += f" console.log(JSON.stringify({expression}));"
    done = subprocess.run(
        [NODE or "node", "--input-type=module", "-e", code],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_an_undo_always_names_its_folder_and_one_of_several_its_album() -> None:
    assert run("undoBody('Old CDs 4', 2)") == {"folder": "Old CDs 4"}
    assert run("undoBody('Old CDs 4', 2, { to: 'Kome/Album' })") == {
        "folder": "Old CDs 4",
        "album": {"library": 2, "folder": "Kome/Album"},
    }
    # Single songs have no album of their own: the folder alone.
    assert run("undoBody('Old CDs 4', 2, { to: null })") == {"folder": "Old CDs 4"}


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_button_says_what_it_takes_back() -> None:
    assert run("undoLabel(1)") == "Undo"
    assert run("undoLabel(2)") == "Undo these 2"
    assert run("undoLabel(12)") == "Undo these 12"


def test_every_undo_of_a_job_in_the_mixed_screens_names_its_folder() -> None:
    """A call of takeBack without a scope is for a whole job, and only Copy all's own."""
    calls = []
    for path in (UI / "screens/identify").glob("Mixed*.svelte"):
        calls += [(path.name, m) for m in re.findall(r"takeBack\(([^;\n]*)", path.read_text())]
    assert calls
    assert all("undoBody(" in call for _, call in calls), calls
    lib = (UI / "lib/mixed.svelte.js").read_text()
    assert "takeBack(job, name, scope," in lib
    assert (
        "const [job, scope] = [result.data.job.id, out ? { folder: out.folder } : undefined]" in lib
    )


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_one_undo_has_one_key_however_often_it_is_pressed() -> None:
    """takeBack keeps the keys of the Undos under way and makes no second job for one of them."""
    assert run("undoKey(7, { folder: 'A' })") == "7/A/"
    assert run("undoKey(7, { folder: 'A', album: { library: 2, folder: 'x/y' } })") == "7/A/x/y"
    assert run("undoKey(7, { folder: 'A' }) === undoKey(7, { folder: 'A' })") is True
    assert run("undoKey(7, { folder: 'A' }) === undoKey(7, { folder: 'B' })") is False
    lib = (UI / "lib/mixed.svelte.js").read_text()
    assert "if (undoing.list.includes(key)) return;" in lib
    assert "Undo it in Jobs" not in lib
