# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding mounted folders, walking a library and naming it, without HTTP."""

import os
import sqlite3
from pathlib import Path

from gexis_curator.db import SCHEMA, open_database
from gexis_curator.library import (
    Libraries,
    cover_file,
    disc_groups,
    library_name,
    mounted_folders,
    walk,
)


def test_mounted_folders_leave_out_the_system_and_the_curators_own(tmp_path: Path) -> None:
    music = tmp_path / "my music"
    downloads = tmp_path / "downloads"
    config = tmp_path / "config"
    for folder in (music, downloads, config, config / "plugins"):
        folder.mkdir(parents=True)
    (tmp_path / "hosts").write_text("")
    escaped = str(music).replace(" ", "\\040")
    info = tmp_path / "mountinfo"
    info.write_text(
        "\n".join(
            [
                "1 0 0:1 / / rw - overlay overlay rw",
                "2 1 0:2 / /proc rw - proc proc rw",
                "3 1 0:3 / /etc/hosts rw - ext4 /dev/sda rw",
                f"4 1 8:1 /data/music {escaped} rw - ext4 /dev/sdb rw",
                f"5 1 8:1 /data/dl {downloads} rw - ext4 /dev/sdb rw",
                f"6 1 8:1 /data/config {config} rw - ext4 /dev/sdb rw",
                f"7 1 8:1 /data/config/plugins {config / 'plugins'} rw - ext4 /dev/sdb rw",
                f"8 1 8:1 /data/hosts {tmp_path / 'hosts'} rw - ext4 /dev/sdb rw",
                "short line",
            ]
        )
    )
    # pytest's folders are under /tmp, a system path in the container, so the test names its own.
    assert mounted_folders(info, [config], system=("/proc", "/etc")) == sorted([music, downloads])
    assert mounted_folders(tmp_path / "missing", []) == []


def test_a_library_is_named_after_its_folder() -> None:
    assert library_name(Path("/music")) == "Music"
    assert library_name(Path("/data/downloads-clean")) == "Downloads-clean"


def test_cover_files_by_the_names_players_look_for() -> None:
    assert cover_file(["01.mp3", "Folder.JPG", "cover.png"]) == "cover.png"
    assert cover_file(["back.jpg", "front.webp"]) == "front.webp"
    assert cover_file(["scan.jpg", "01.mp3"]) is None


def test_walk_lists_audio_folders_and_only_audio(tmp_path: Path) -> None:
    (tmp_path / "A").mkdir()
    (tmp_path / "A" / "01.mp3").write_bytes(b"x" * 10)
    (tmp_path / "A" / "cover.jpg").write_bytes(b"jpg")
    (tmp_path / "A" / "notes.txt").write_text("hi")
    (tmp_path / "A" / ".hidden.mp3").write_bytes(b"x")
    (tmp_path / "A" / "CD 2").mkdir()
    (tmp_path / "A" / "CD 2" / "01.FLAC").write_bytes(b"y" * 5)
    (tmp_path / ".trash").mkdir()
    (tmp_path / ".trash" / "01.mp3").write_bytes(b"z")
    (tmp_path / "empty").mkdir()
    (tmp_path / "loose.ogg").write_bytes(b"o")
    os.symlink(tmp_path / "A" / "01.mp3", tmp_path / "A" / "link.mp3")
    found = walk(tmp_path)
    assert sorted(found) == ["", "A", os.path.join("A", "CD 2")]
    assert list(found["A"].files) == ["01.mp3"]
    assert found["A"].files["01.mp3"][0] == 10
    assert found["A"].cover == "cover.jpg"
    assert found[os.path.join("A", "CD 2")].cover is None


def _index(tmp_path: Path) -> tuple[Libraries, int]:
    libraries = Libraries(open_database(tmp_path / "curator.db"))
    library = libraries.add(tmp_path / "music", "inplace", None, ["lyrion"])
    libraries.conn.execute(
        "INSERT INTO folders (library_id, folder, cover) VALUES (?, 'Album', NULL)", (library,)
    )
    return libraries, library


def _file(name: str, album: str, mtime: int) -> dict[str, object]:
    return {"name": name, "size": 10, "mtime_ns": mtime, "format": "mp3", "tags": {"album": album}}


def test_an_album_s_name_is_kept_until_its_files_are_read_again(tmp_path: Path) -> None:
    libraries, library = _index(tmp_path)
    libraries.keep(library, "Album", [_file("01.mp3", "Old", 1)])
    assert libraries.named(library)["Album"]["title"] == "Old"
    kept = libraries.conn.execute("SELECT named FROM folders").fetchone()[0]
    assert kept is not None and "Old" in kept
    libraries.keep(library, "Album", [_file("01.mp3", "New", 2)])
    assert libraries.named(library)["Album"]["title"] == "New"


def test_an_album_s_checksum_changes_with_its_files(tmp_path: Path) -> None:
    libraries, library = _index(tmp_path)
    libraries.keep(library, "Album", [_file("01.mp3", "Old", 1)])
    before = libraries.signature(library, "Album")
    assert libraries.signatures(library) == {"Album": before}
    libraries.keep(library, "Album", [_file("01.mp3", "Old", 2)])
    assert libraries.signature(library, "Album") not in (None, before)


def test_albums_known_before_schema_16_take_when_their_files_were_first_read(
    tmp_path: Path,
) -> None:
    path = tmp_path / "curator.db"
    # A database as schema 15 left it.
    conn = sqlite3.connect(path, isolation_level=None)
    for statements in SCHEMA[:15]:
        for statement in statements:
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 15")
    conn.execute(
        "INSERT INTO libraries (name, folder, mode, players, created)"
        " VALUES ('M', '/m', 'inplace', '[]', 'x')"
    )
    conn.execute("INSERT INTO folders (library_id, folder) VALUES (1, 'A')")
    for name, read in (
        ("1.mp3", "2026-12-02T10:00:00+00:00"),
        ("2.mp3", "2026-12-01T09:00:00+00:00"),
    ):
        conn.execute(
            "INSERT INTO files (library_id, folder, name, size, mtime_ns, tags, images, front,"
            " read_at) VALUES (1, 'A', ?, 1, 1, '{}', 0, 0, ?)",
            (name, read),
        )
    conn.close()
    upgraded = open_database(path)
    assert (
        upgraded.execute("SELECT added FROM folders").fetchone()[0] == "2026-12-01T09:00:00+00:00"
    )


def test_files_left_as_they_are_follow_an_album_only_where_they_went(tmp_path: Path) -> None:
    libraries, library = _index(tmp_path)
    for name in ("went.mp3", "stayed.mp3"):
        libraries.ignore(library, "Album", name, True)
    libraries.moved(library, "Album", "New", [_file("went.mp3", "X", 1)], None)
    assert libraries.ignored(library) == {"New": {"went.mp3"}, "Album": {"stayed.mp3"}}
    other = libraries.add(tmp_path / "other", "inplace", None, ["lyrion"])
    libraries.carry(library, "New", other, "In", [], None)
    assert libraries.ignored(library) == {"New": {"went.mp3"}, "Album": {"stayed.mp3"}}
    libraries.carry(library, "New", other, "In", [_file("went.mp3", "X", 1)], None)
    assert libraries.ignored(other) == {"In": {"went.mp3"}}
    assert libraries.ignored(library) == {"Album": {"stayed.mp3"}}


def test_disc_folders_inside_an_album_folder_make_one_album() -> None:
    """Decision 0076, by beets' rule for disc folders: two or more folders with audio,
    inside one without, all named alike with a disc's number."""
    folders = [
        "Harbour Lights/Low Tide/CD1",
        "Harbour Lights/Low Tide/CD2",
        "Band/Box/Disc 1",
        "Band/Box/Disc 10",
        "Band/Box/Disc 2",
        "Band/Odd/CD1",
        "Band/Odd/Bonus",
        "Band/Holds/CD1",
        "Band/Holds/CD2",
        "Band/Holds",
        "Band/Single/cd1",
        "Band/Vinyl/Vinyl 1",
        "Band/Vinyl/vinyl 2",
    ]
    assert disc_groups(folders) == {
        "Harbour Lights/Low Tide": ["Harbour Lights/Low Tide/CD1", "Harbour Lights/Low Tide/CD2"],
        "Band/Box": ["Band/Box/Disc 1", "Band/Box/Disc 2", "Band/Box/Disc 10"],
        "Band/Vinyl": ["Band/Vinyl/Vinyl 1", "Band/Vinyl/vinyl 2"],
    }
    # Matched each on its own, as the user chose.
    assert "Band/Box" not in disc_groups(folders, apart=["Band/Box"])
    # Disc folders in the library's own folder stay albums of their own.
    assert disc_groups(["CD1", "CD2"]) == {}


def test_a_runs_action_comes_from_its_job_else_from_what_waits() -> None:
    """Decision 0081: a run is named after the action that found it; one found by a job
    that isn't an action, as before decision 0079, is a rename when its files move."""
    from gexis_curator.proposals import run_action

    rename = {"kind": "edit", "params": {"rename": True}}
    assert run_action(rename, {}) == ("rename", False)
    assert run_action({"kind": "sound", "params": {"now": True}}, {}) == ("sound", True)
    assert run_action({"kind": "report", "params": {}}, {"to": [["A/B", 3]]}) == ("rename", False)
    assert run_action({"kind": "report", "params": {}}, {"to": None}) == ("edit", False)
    assert run_action(None, {"lyrics": True}) == ("lyrics", False)
