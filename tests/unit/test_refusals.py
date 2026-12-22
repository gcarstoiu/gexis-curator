# SPDX-License-Identifier: GPL-3.0-or-later
"""Every refusal says why in words (decision 0061): none is answered without a message, each
message is the rest of a sentence the screens begin, and the reasons counted for the
look-ups say which condition failed."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from gexis_curator import body
from gexis_curator.artists import why_none
from gexis_curator.body import album_is, rest_of, why_held

SRC = Path(__file__).parents[2] / "src" / "gexis_curator"
# Messages may begin with a service's or a format's own name, whose case is its own.
NAMES = ("MusicBrainz", "AcoustID", "TheAudioDB", "LRCLIB", "JPEG")


def _calls() -> list[tuple[str, ast.Call]]:
    found = []
    for path in sorted(SRC.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                found.append((path.name, node))
    return found


def _name(call: ast.Call) -> str:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _keys(node: ast.AST) -> set[str]:
    if not isinstance(node, ast.Dict):
        return set()
    return {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}


def test_no_refusal_is_answered_without_a_message() -> None:
    bare = []
    for name, call in _calls():
        if _name(call) not in ("json_response", "dumps") or not call.args:
            continue
        keys = _keys(call.args[0])
        if "error" in keys and "message" not in keys:
            bare.append(f"{name}:{call.lineno}")
    assert bare == []


def _said(message: str) -> None:
    assert message.endswith((".", "…")), message
    first = message.split()[0]
    # Lower case, as the rest of a sentence; or a count, or a service's own name.
    assert message[0].islower() or message[0] in "0123456789" or first.startswith(NAMES), message


def test_each_message_is_the_rest_of_a_sentence() -> None:
    checked = 0
    for _file, call in _calls():
        if _name(call) != "refuse" or len(call.args) < 2:
            continue
        message = call.args[1]
        if isinstance(message, ast.Constant) and isinstance(message.value, str):
            _said(message.value)
            checked += 1
    assert checked > 50
    for constant in ("UNEXPECTED", "NO_LIBRARY", "NO_ALBUM", "NO_PROPOSAL", "NO_JOB"):
        _said(getattr(body, constant))
    for state in ("review", "applying", "editing", "working", "applied", "something new"):
        _said(album_is(state))
    assert rest_of("The catalogue doesn’t offer this plugin") == (
        "the catalogue doesn’t offer this plugin."
    )


def test_why_chosen_albums_cant_be_looked_up() -> None:
    proposals = [
        {"folder": "A/One", "state": "review"},
        {"folder": "A/Two", "state": "applying"},
        {"folder": "A/Three", "state": "sure"},
    ]
    known = {"A/One", "A/Two", "A/Three"}
    said = why_held(proposals, known, ["A/One", "A/Two", "A/Gone"])
    assert said == (
        "1 album waits in Identify: pick a release there, or skip, first; "
        "1 album is being looked up, applied or edited now: wait for that to finish; "
        "1 album isn’t in the library as the last check read it: run Check again."
    )
    # A match takes albums waiting in Review: they are no reason there.
    assert why_held(proposals, known, ["A/One", "A/Two"], review_held=False) == (
        "1 album is being looked up, applied or edited now: wait for that to finish."
    )
    two = why_held(
        [{"folder": "B/1", "state": "review"}, {"folder": "B/2", "state": "review"}],
        {"B/1", "B/2"},
        ["B/1", "B/2"],
    )
    assert two.startswith("2 albums wait in Identify")


def _artist(
    mbid: str, albums: list[str], folder: str | None, state: str | None = None
) -> dict[str, Any]:
    return {"mbid": mbid, "name": "", "albums": albums, "folder": folder, "state": state}


def test_why_no_artist_can_be_looked_up_each_condition() -> None:
    # An album without a MusicBrainz album artist: in no artist's albums.
    assert why_none([], ["Folder/Album"]) == (
        "1 album has no MusicBrainz artist yet: match and apply it first."
    )
    # An artist whose folder holds another's albums, or albums not matched yet.
    shared = [_artist("a", ["Mixed/One"], None)]
    assert why_none(shared, ["Mixed/One"]) == (
        "1 artist shares its folder with other artists’ albums or albums not identified yet, and "
        "pictures are written into a folder of the artist’s own."
    )
    # An artist whose albums are in two folders.
    spread = [_artist("b", ["X/One", "Y/Two"], None)]
    assert why_none(spread, ["X/One"]) == (
        "1 artist has its albums in more than one folder, and pictures are written into the "
        "one folder of the artist’s own."
    )
    # An artist being written now.
    writing = [_artist("c", ["C/One"], "C", "writing")]
    assert why_none(writing, ["C/One"]) == "1 artist is being written now: see Jobs."
    # Several at once, counted.
    every = [*shared, *spread, _artist("d", ["Mixed/Two"], None)]
    said = why_none(every, ["Mixed/One", "Mixed/Two", "X/One", "Loose/Album", "Loose/Other"])
    assert said.startswith("2 albums have no MusicBrainz artist yet: match and apply them first; ")
    assert "2 artists share their folders" in said
    assert "1 artist has its albums in more than one folder" in said
