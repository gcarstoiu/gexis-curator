# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading plugin.json against contract version 1 (the wiki's Plugin contract page)."""

import json
from pathlib import Path
from typing import Any

import pytest

from gexis_curator.limits import Limiter
from gexis_curator.plugins import Refused, discover, read_manifest

FIXTURES = Path(__file__).parents[1] / "plugins"
GOOD: dict[str, Any] = json.loads((FIXTURES / "example" / "plugin.json").read_text())


def write(root: Path, folder: str, manifest: object) -> Path:
    path = root / folder
    path.mkdir(parents=True)
    text = manifest if isinstance(manifest, str) else json.dumps(manifest)
    (path / "plugin.json").write_text(text)
    return path


def test_the_example_is_read_whole() -> None:
    plugin = read_manifest(FIXTURES / "example")
    assert (plugin.id, plugin.name, plugin.form, plugin.kinds) == (
        "example",
        "Example plugin",
        "python",
        ("notifier",),
    )
    assert plugin.hosts == (("example.org", 0.5),)
    assert [(s.key, s.type, s.default, s.scope) for s in plugin.settings] == [
        ("token", "text", "", "global"),
        ("style", "choice", "Short", "global"),
        ("limit", "number", 10, "global"),
        ("covers", "toggle", False, "library"),
    ]
    assert plugin.settings[0].secret
    assert plugin.settings[3].only_when == ("enabled", True)


@pytest.mark.parametrize(
    ("row", "default"),
    [
        ({"min": 1, "max": 50, "default": 10}, 10),
        ({"min": 0.5}, 0.5),  # none given: the nearest to 0 it takes
        ({"max": -2}, -2),
        ({"min": -5, "max": 5}, 0),
    ],
)
def test_a_number_can_say_what_it_takes(
    tmp_path: Path, row: dict[str, Any], default: float
) -> None:
    setting = {"key": "a", "type": "number", "label": "A", **row}
    [read] = read_manifest(write(tmp_path, "p", {**GOOD, "settings": [setting]})).settings
    assert (read.min, read.max, read.default) == (row.get("min"), row.get("max"), default)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"contract": 0}, "asks for contract 0. This curator knows contract 1."),
        ({"contract": 2}, "asks for contract 2. This curator knows contract 1."),
        ({"contract": True}, "asks for contract True"),
        ({"id": "Bad Id"}, "Its id, 'Bad Id', isn't allowed"),
        ({"name": ""}, "has no name"),
        ({"kinds": []}, "names no kinds"),
        ({"kinds": ["mind_reader"]}, "doesn't run from a plugin: mind_reader"),
        ({"kinds": ["artwork_source"]}, "doesn't run from a plugin: artwork_source"),
        ({"plugins": []}, "has a field this curator doesn't know: plugins"),
        ({"contacts": "x" * 61}, "at most 60 characters"),
        ({"form": "binary"}, "must be python, not 'binary'"),
        ({"form": "container"}, "must be python, not 'container'"),
        ({"licence": "AGPL-3.0-only"}, "can't run inside the curator"),
        ({"hosts": [{"host": "x.org", "per_second": 0}]}, "per_second above 0"),
        ({"hosts": [{"per_second": 1}]}, "needs a host name"),
        ({"settings": [{"key": "a", "type": "slider", "label": "A"}]}, "has the type 'slider'"),
        ({"settings": [{"key": "a", "type": "choice", "label": "A"}]}, "without a list of options"),
        (
            {"settings": [{"key": "a", "type": "number", "label": "A", "default": "ten"}]},
            "doesn't fit",
        ),
        (
            {"settings": [{"key": "a", "type": "text", "label": "A", "scope": "album"}]},
            "global or library",
        ),
        ({"settings": [{"key": "a", "type": "text", "label": "A"}] * 2}, "same key"),
        (
            {"settings": [{"key": "a", "type": "text", "label": "A", "min": 1}]},
            "says what min it takes, which only a number can",
        ),
        (
            {"settings": [{"key": "a", "type": "number", "label": "A", "max": "ten"}]},
            "has a max that isn't a number",
        ),
        (
            {"settings": [{"key": "a", "type": "number", "label": "A", "min": 5, "max": 4}]},
            "has a min above its max",
        ),
        (
            {"settings": [{"key": "a", "type": "number", "label": "A", "min": 5, "default": 4}]},
            "doesn't fit",
        ),
        (
            {"settings": [{"key": "a", "type": "text", "label": "A", "onlyWhen": ["other", 1]}]},
            "isn't one of its settings",
        ),
    ],
)
def test_refusals_say_why(tmp_path: Path, change: dict[str, Any], reason: str) -> None:
    folder = write(tmp_path, "p", {**GOOD, **change})
    with pytest.raises(Refused, match=None) as refused:
        read_manifest(folder)
    assert reason in str(refused.value)


@pytest.mark.parametrize(
    ("text", "reason"),
    [("{not json", "isn't valid JSON (line 1)"), ("[1, 2]", "isn't a JSON object")],
)
def test_unreadable_manifests(tmp_path: Path, text: str, reason: str) -> None:
    with pytest.raises(Refused) as refused:
        read_manifest(write(tmp_path, "p", text))
    assert reason in str(refused.value)


def test_the_switch_is_the_curators_own(tmp_path: Path) -> None:
    rows = [{"key": "enabled", "type": "toggle", "label": "On"}, *GOOD["settings"]]
    plugin = read_manifest(write(tmp_path, "p", {**GOOD, "settings": rows}))
    assert "enabled" not in [s.key for s in plugin.settings]


def test_one_bad_plugin_costs_no_other(tmp_path: Path) -> None:
    write(tmp_path, "a-good", GOOD)
    write(tmp_path, "b-same-id", GOOD)
    (tmp_path / "c-empty").mkdir()
    write(tmp_path, ".hidden", GOOD)
    found, refused = discover(tmp_path)
    assert [p.id for p in found] == ["example"]
    assert refused == [
        {"folder": "b-same-id", "reason": "Another plugin already has the id example."},
        {"folder": "c-empty", "reason": "There is no plugin.json in it."},
    ]
    assert discover(tmp_path / "missing") == ([], [])


def test_a_plugins_host_gets_the_lower_rate() -> None:
    limiter = Limiter({"musicbrainz.org": 2.0})
    limiter.at_most("musicbrainz.org", 0.5)  # a plugin asking for 2 a second
    limiter.at_most("example.org", 2.0)  # half a request a second, unknown host
    assert limiter.lane("musicbrainz.org").base == 2.0
    assert limiter.lane("example.org").base == 2.0
    limiter.at_most("musicbrainz.org", 4.0)  # slower than the curator's own limit
    assert limiter.lane("musicbrainz.org").base == 4.0
