# SPDX-License-Identifier: GPL-3.0-or-later
"""The curator's own files belonging to another user: a backup copied back as administrator, or
another PUID (rc.31 findings). The container's start script gives them back, there only; where
it can't, the service says what is wrong and the command that puts it right."""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from gexis_curator import __main__, own_files
from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "docker" / "entrypoint.sh"


def filled(config: Path) -> None:
    """A data folder with something in each of the curator's own places."""
    for name in own_files.OWN:
        path = config / name
        if name == "password" or name in own_files.DATABASE:
            continue
        (path / "inside").mkdir(parents=True)
        (path / "inside" / "file").write_text("x")
    (config / "password").write_text("scrypt:1:1:1:00:00")


@pytest.fixture
def config(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "config"
    path.mkdir()
    filled(path)
    yield path
    for name in own_files.OWN:  # what a test shut can be tidied away again
        if (path / name).exists() and not (path / name).is_symlink():
            (path / name).chmod(0o700)


def test_what_the_curator_can_open_says_nothing(
    config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (config / "logs" / "elsewhere").symlink_to("/root/nothing-there")
    assert own_files.tell(config) == {} and capsys.readouterr().err == ""


def test_what_is_wrong_and_the_command_are_said(
    config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (config / "curator.db").write_text("x")
    (config / "curator.db").chmod(0)
    (config / "undo-images" / "inside" / "file").chmod(0)
    # A plugin placed by hand is only read.
    (config / "plugins" / "inside" / "file").chmod(0o444)
    (config / "plugins").chmod(0o500)
    assert own_files.shut(config)["plugins"] == config / "plugins"
    (config / "plugins").chmod(0o700)
    found = own_files.shut(config)
    assert list(found) == ["curator.db", "undo-images"]
    me, group = os.geteuid(), os.getegid()
    said = own_files.said(config, found)
    assert f"can't open its data in {config}: curator.db undo-images." in said
    assert "Nothing is lost." in said
    assert "\n    chmod -R u+rwX curator.db undo-images\n" in said
    # Seen by another user than the one they belong to.
    monkeypatch.setattr(os, "geteuid", lambda: me + 1)
    said = own_files.said(config, found)
    assert f"runs as user {me + 1} and these belong to user {me}" in said
    assert f"\n    chown -R {me + 1}:{group} curator.db undo-images\n" in said
    said = own_files.said(config, {".": config, **found})
    assert f"    chown {me + 1}:{group} . && chown -R {me + 1}:{group} curator.db undo" in said


@pytest.mark.parametrize("name", own_files.OWN)
def test_only_without_its_database_it_doesnt_start(
    config: Path, name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = config / name
    if not path.exists():
        path.write_text("")
    if name == "catalogue":  # one of its files alone, which it reads as it starts
        for file in ("catalogue.json", "catalogue.json.sig"):
            (path / file).write_text("{}")
            (path / file).chmod(0)
    else:
        path.chmod(0)
    ran: list[object] = []
    monkeypatch.setattr("aiohttp.web.run_app", lambda app, **_kw: ran.append(app))
    monkeypatch.setattr("gexis_curator.logs.early", lambda: None)
    monkeypatch.setattr(os, "umask", lambda _mask: 0)
    monkeypatch.setenv("CURATOR_CONFIG", str(config))
    monkeypatch.setenv("CURATOR_FOLDERS", str(config.parent))
    stops = name in own_files.DATABASE
    assert __main__.main() == (2 if stops else 0)
    assert bool(ran) is not stops
    error = capsys.readouterr().err
    assert f"    chmod -R u+rwX {name}\n" in error and "Traceback" not in error


# The start script, with stand-ins: this isn't root, and nothing here may change an owner.

STAND_INS = {
    "id": 'echo "${FAKE_UID:-0}"',
    "setpriv": 'echo "setpriv $*" >> "$RAN"; while [ "$1" != "--" ]; do shift; done; shift; "$@"',
    "chown": 'echo "chown $*" >> "$RAN"; [ -z "${CHOWN_FAILS:-}" ] || { echo no >&2; exit 1; }',
    "python": 'echo "python $*" >> "$RAN"',
}


def started(config: Path, tmp_path: Path, **env: str) -> tuple[list[str], str, int]:
    """What the start script ran, with nothing of it real but the looking."""
    stand_ins = tmp_path / "bin"
    stand_ins.mkdir(exist_ok=True)
    for name, does in STAND_INS.items():
        (stand_ins / name).write_text(f"#!/bin/sh\n{does}\n")
        (stand_ins / name).chmod(0o755)
    ran = tmp_path / "ran.txt"
    ran.write_text("")
    done = subprocess.run(
        ["/bin/sh", str(SCRIPT), "python", "-m", "gexis_curator"],
        env={
            "PATH": f"{stand_ins}:/usr/bin:/bin",
            "RAN": str(ran),
            "CURATOR_CONFIG": str(config),
            "PUID": str(os.geteuid() + 1),
            "PGID": "100",
            **env,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return ran.read_text().splitlines(), done.stderr, done.returncode


def given(ran: list[str], owner: str) -> set[str]:
    out: set[str] = set()
    for line in ran:
        if line.startswith("chown "):
            assert line.startswith(f"chown -h {owner} "), line
            out.update(line.split(" ")[3:])
    return out


def test_the_start_gives_the_curators_own_files_to_its_user_and_nothing_else(
    config: Path, tmp_path: Path
) -> None:
    music = tmp_path / "music"
    music.mkdir()
    (music / "song.mp3").write_text("x")
    # Not the curator's: a file of the user's, a folder, links, and music a link leads to.
    (config / "notes.txt").write_text("x")
    (config / "Music").mkdir()
    (config / "Music" / "song.mp3").write_text("x")
    (config / "covers" / "link").symlink_to(music)
    (config / "logs" / "song").symlink_to(music / "song.mp3")
    os.link(music / "song.mp3", config / "uploads" / "same")
    shutil.rmtree(config / "models")
    (config / "models").symlink_to(music)
    for name in own_files.DATABASE:
        (config / name).write_text("x")
    # A plugin the curator installed is its own; one placed by hand stays its owner's.
    mine = config / "plugins" / "installed"
    mine.mkdir(mode=0o700)
    (mine / "plugin.json").touch(mode=0o600)
    ran, error, code = started(config, tmp_path)
    assert (code, error) == (0, "")
    own = [name for name in own_files.OWN if name not in ("models", "plugins")]
    expected = {*(str(config / name) for name in own), str(mine), str(mine / "plugin.json")}
    # The folder plugins are in is the curator's all the same, or none could be installed.
    expected.add(str(config / "plugins"))
    for name in own:
        if (config / name / "inside").is_dir():
            expected |= {str(config / name / "inside"), str(config / name / "inside" / "file")}
    assert given(ran, f"{os.geteuid() + 1}:100") == expected
    assert ran[-1] == "python -m gexis_curator"


def test_files_that_are_right_already_are_left_and_a_refusal_doesnt_stop_the_start(
    config: Path, tmp_path: Path
) -> None:
    ran, error, code = started(config, tmp_path, PUID=str(os.geteuid()))
    assert (code, error, given(ran, "")) == (0, "", set())
    ran, error, code = started(config, tmp_path, CHOWN_FAILS="1")
    assert (code, error, ran[-1]) == (0, "", "python -m gexis_curator")
    # Started as another user, it changes nothing.
    ran, error, code = started(config, tmp_path, FAKE_UID="1000")
    assert (code, error, ran) == (0, "", ["python -m gexis_curator"])


def test_the_script_and_the_service_name_the_same_files() -> None:
    [listed] = re.findall(r"for name in ([^;]+); do", SCRIPT.read_text().replace("\\\n", " "))
    assert listed.split() == list(own_files.OWN)


def test_every_place_the_curator_keeps_something_is_its_own(tmp_path: Path) -> None:
    source = "".join(p.read_text() for p in (ROOT / "src" / "gexis_curator").glob("*.py"))
    named = set(re.findall(r'config_dir / "([^"]+)"', source))
    assert named <= set(own_files.OWN), json.dumps(sorted(named - set(own_files.OWN)))
    # And what a start makes.
    config = Config(8484, tmp_path, tmp_path / "no-ui", folders=())
    app = create_app(config, cost=Scrypt(n=2**10))
    assert {p.name for p in tmp_path.iterdir()} <= {*own_files.OWN}
    assert app and sys.version_info
